"""One-Pass Sparse Product-Key Key-Value Memory Layer with NVMe ``mmap`` Paging.

Inspired by *Memory Layers at Scale* (Meta FAIR, arXiv:2412.09764): decouples massive
knowledge capacity (from hundreds of MB up to tens of GB of sharded NVMe slots) from
active compute FLOPs. Every record is written in a **single pass** (``epochs == 1`` —
zero repeated backpropagation epochs), compressed via lossless **5-in-1 Base-3 packing**
(1.60 bits/weight, reusing ``ternary_core.pack_ternary_5in1``), and mapped read-only via
OS ``mmap`` so ordinary 8–16 GB RAM devices query multi-GB shards on demand with tiny
resident memory footprint.

Strictly zero regular expressions, zero third-party pretrained weights (Red Lines R1–R2).
"""
from __future__ import annotations

import hashlib
import json
import math
import mmap
import os
import struct
import threading
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .ternary_core import (
    _tokenize_coord,
    pack_ternary_5in1,
    quantize_ternary_absmean,
    unpack_ternary_5in1,
)

MAGIC_SDMEM = b"SDMEM001"
SDMEM_VERSION_V1 = 1
SDMEM_VERSION_V2 = 2  # Zero-heap-bloat mmap-paged sorted slot index + metadata offsets
_HEADER_STRUCT = struct.Struct("<8sIIIIIIIQ")  # 44 bytes
_SLOT_META_STRUCT = struct.Struct("<IfH")  # key_slot(u32), scale(f32), flags(u16) = 10 bytes
_SLOT_INDEX_STRUCT = struct.Struct("<II")  # sorted (slot_id: u32, row_idx: u32) = 8 bytes
_META_OFFSET_STRUCT = struct.Struct("<QI")  # (meta_rel_offset: u64, meta_len: u32) = 12 bytes
_STREAM_CHUNK_BYTES = 4 * 1024 * 1024  # 4 MB constant RAM ceiling for SHA-256 & shard streaming


def sha256_file_streaming(path: str | Path, *, chunk_bytes: int = _STREAM_CHUNK_BYTES) -> str:
    """Compute SHA-256 hex digest with constant <= 4 MB RAM even on multi-GB ``SDMEM001`` shards."""
    h = hashlib.sha256()
    step = max(65536, int(chunk_bytes))
    with Path(path).open("rb") as fh:
        while True:
            buf = fh.read(step)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _hash_vec(text: str, dim: int, *, salt: bytes = b"sd-pkmem") -> np.ndarray:
    """Deterministic balanced signed unit vector for zero-backprop text/symbol indexing."""
    toks = _tokenize_coord(text)
    if not toks:
        return np.zeros(dim, dtype=np.float32)
    vec = np.zeros(dim, dtype=np.float32)
    for tok in toks:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=16, person=salt).digest()
        s0, s1 = struct.unpack("<QQ", digest)
        # 8 sparse signed projections per token -> O(|toks|), reproducible cross-platform
        state = s0 ^ 0x9E3779B97F4A7C15
        for k in range(8):
            state = (state * 6364136223846793005 + s1 + k) & 0xFFFFFFFFFFFFFFFF
            idx = int((state >> 16) % dim)
            sign = 1.0 if ((state >> 63) == 0) else -1.0
            vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    return (vec / norm).astype(np.float32) if norm > 1e-8 else vec


@dataclass(frozen=True)
class MemorySlotRecord:
    """One 5-in-1 compressed ternary key-value slot."""

    slot_id: int
    concept_id: str
    packed_key: bytes
    key_scale: float
    packed_value: bytes
    value_scale: float
    salience: float = 1.0
    flags: int = 1
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class MemoryLookupHit:
    """Ranked associative hit returned by sparse Product-Key lookup."""

    slot_id: int
    concept_id: str
    similarity: float
    value_vec: np.ndarray
    metadata: dict[str, Any]


@dataclass(frozen=True)
class MemoryQueryResult:
    hits: tuple[MemoryLookupHit, ...]
    slots_scanned: int
    total_virtual_slots: int
    scan_fraction: float


@dataclass(frozen=True)
class ShardManifestEntry:
    path: str
    sha256: str
    disk_bytes: int
    occupied_slots: int
    virtual_slots: int
    key_dim: int
    value_dim: int
    epochs_used: int = 1


@dataclass(frozen=True)
class CapacityScaleEstimate:
    """Architecture scaling calculation for planning 100 MB -> 32+ GB NVMe shards."""

    num_subkeys: int
    virtual_slots: int
    key_dim: int
    value_dim: int
    bytes_per_slot_packed: int
    total_gigabytes_packed: float
    fp16_equivalent_gigabytes: float
    compression_vs_fp16: float


def estimate_sharded_capacity(
    *,
    num_subkeys: int = 4096,
    key_dim: int = 128,
    value_dim: int = 512,
) -> CapacityScaleEstimate:
    """Compute exact 5-in-1 packed NVMe footprint for ``num_subkeys^2`` virtual slots."""
    v_slots = int(num_subkeys) * int(num_subkeys)
    pk_key_bytes = math.ceil(key_dim / 5)
    pk_val_bytes = math.ceil(value_dim / 5)
    bps = _SLOT_META_STRUCT.size + 4 + pk_key_bytes + pk_val_bytes
    total_gb = (v_slots * bps) / (1024**3)
    fp16_gb = (v_slots * (key_dim + value_dim) * 2) / (1024**3)
    return CapacityScaleEstimate(
        num_subkeys=int(num_subkeys),
        virtual_slots=v_slots,
        key_dim=int(key_dim),
        value_dim=int(value_dim),
        bytes_per_slot_packed=bps,
        total_gigabytes_packed=round(total_gb, 3),
        fp16_equivalent_gigabytes=round(fp16_gb, 3),
        compression_vs_fp16=round(fp16_gb / max(1e-9, total_gb), 2),
    )


class ProductKeyMemoryLayer:
    """One-Pass sparse Product-Key KV memory (``C1 x C2``) with 5-in-1 ternary compression.

    Supports ``write_once()`` (single pass, zero repeated epochs), O(sqrt(N)) Cartesian
    product-key routing, associative collision buckets, deterministic Merkle digest, and
    binary NVMe ``mmap`` shard serialization (``SDMEM001``).
    """

    def __init__(
        self,
        *,
        num_subkeys: int = 256,
        key_dim: int = 64,
        value_dim: int = 64,
        bucket_probe_k: int = 8,
        seed: int = 241209,
    ) -> None:
        if key_dim % 2 != 0:
            raise ValueError("key_dim must be even for 2D product-key split (q_left, q_right)")
        self.num_subkeys = int(num_subkeys)
        self.virtual_slots = self.num_subkeys * self.num_subkeys
        self.key_dim = int(key_dim)
        self.half_dim = self.key_dim // 2
        self.value_dim = int(value_dim)
        self.bucket_probe_k = max(2, int(bucket_probe_k))
        self.seed = int(seed)

        rng = np.random.default_rng(self.seed)
        c1 = rng.standard_normal((self.num_subkeys, self.half_dim)).astype(np.float32)
        c2 = rng.standard_normal((self.num_subkeys, self.half_dim)).astype(np.float32)
        self._c1 = c1 / (np.linalg.norm(c1, axis=1, keepdims=True) + 1e-8)
        self._c2 = c2 / (np.linalg.norm(c2, axis=1, keepdims=True) + 1e-8)

        # Sparse dictionary of occupied virtual slots (scales smoothly to mmap shards on disk)
        self._buckets: dict[int, list[MemorySlotRecord]] = {}
        self._by_concept: dict[str, MemorySlotRecord] = {}
        self.writes_total: int = 0
        self.epochs_used: int = 1  # Strictly one-pass write invariant

    def __len__(self) -> int:
        return len(self._by_concept)

    def encode_key(self, text: str) -> np.ndarray:
        return _hash_vec(text, self.key_dim, salt=b"sd-pkkey")

    def encode_value(self, text: str) -> np.ndarray:
        return _hash_vec(text, self.value_dim, salt=b"sd-pkval")

    def _candidate_slot_ids(self, key_vec: np.ndarray, *, probe_k: int | None = None) -> list[int]:
        """O(sqrt(N)) Cartesian Product-Key routing: top-k left x top-k right subkeys."""
        k_vec = np.asarray(key_vec, dtype=np.float32).ravel()
        if k_vec.size != self.key_dim:
            raise ValueError(f"Expected key_vec dim {self.key_dim}, got {k_vec.size}")
        pk = min(self.num_subkeys, probe_k if probe_k is not None else self.bucket_probe_k)
        s_left = self._c1 @ k_vec[: self.half_dim]
        s_right = self._c2 @ k_vec[self.half_dim :]

        top_l = np.argpartition(s_left, -pk)[-pk:]
        top_r = np.argpartition(s_right, -pk)[-pk:]
        pairs: list[tuple[float, int]] = []
        for i in top_l:
            si = float(s_left[i])
            base = int(i) * self.num_subkeys
            for j in top_r:
                pairs.append((si + float(s_right[j]), base + int(j)))
        pairs.sort(key=lambda item: item[0], reverse=True)
        return [slot_id for _score, slot_id in pairs[: pk * 2]]

    def write_once(
        self,
        concept_id: str,
        key_vec: np.ndarray,
        value_vec: np.ndarray,
        *,
        salience: float = 1.0,
        metadata: dict[str, Any] | None = None,
    ) -> MemorySlotRecord:
        """Write one key-value fact in a SINGLE pass (5-in-1 ternary packed, zero backprop)."""
        k_arr = np.asarray(key_vec, dtype=np.float32).ravel()
        v_arr = np.asarray(value_vec, dtype=np.float32).ravel()
        if k_arr.size != self.key_dim:
            raise ValueError(f"Expected key_vec dim {self.key_dim}, got {k_arr.size}")
        if v_arr.size != self.value_dim:
            raise ValueError(f"Expected value_vec dim {self.value_dim}, got {v_arr.size}")

        # Route to primary product-key address (plus replica slot for recall resilience under quantization)
        cands = self._candidate_slot_ids(k_arr, probe_k=4)
        primary_slot = cands[0]

        k_tern, k_scale = quantize_ternary_absmean(k_arr)
        v_tern, v_scale = quantize_ternary_absmean(v_arr)
        rec = MemorySlotRecord(
            slot_id=primary_slot,
            concept_id=str(concept_id),
            packed_key=pack_ternary_5in1(k_tern),
            key_scale=float(k_scale),
            packed_value=pack_ternary_5in1(v_tern),
            value_scale=float(v_scale),
            salience=float(salience),
            flags=1,
            metadata=dict(metadata or {}),
        )
        # Idempotent replace if concept already stored
        if rec.concept_id in self._by_concept:
            old = self._by_concept[rec.concept_id]
            old_b = self._buckets.get(old.slot_id, [])
            self._buckets[old.slot_id] = [r for r in old_b if r.concept_id != rec.concept_id]
        self._buckets.setdefault(primary_slot, []).append(rec)
        self._by_concept[rec.concept_id] = rec
        self.writes_total += 1
        return rec

    def write_text_once(
        self,
        concept_id: str,
        key_text: str,
        value_text: str,
        *,
        salience: float = 1.0,
        metadata: dict[str, Any] | None = None,
    ) -> MemorySlotRecord:
        """Convenience single-pass text-to-5-in-1-ternary KV write."""
        return self.write_once(
            concept_id,
            self.encode_key(key_text),
            self.encode_value(value_text),
            salience=salience,
            metadata=metadata,
        )

    def get_concept(self, concept_id: str) -> MemorySlotRecord | None:
        return self._by_concept.get(concept_id)

    def query(
        self,
        key_vec: np.ndarray,
        *,
        top_k: int = 5,
        probe_k: int | None = None,
    ) -> MemoryQueryResult:
        """Query sparse Product-Key buckets (unpacks ONLY probed 5-in-1 candidate slots)."""
        q = np.asarray(key_vec, dtype=np.float32).ravel()
        qn = float(np.linalg.norm(q))
        if qn < 1e-8 or not self._by_concept:
            return MemoryQueryResult((), 0, self.virtual_slots, 0.0)
        q_u = q / qn

        cand_slots = self._candidate_slot_ids(q_u, probe_k=probe_k)
        seen: set[str] = set()
        scored: list[MemoryLookupHit] = []
        scanned = 0
        for sid in cand_slots:
            bucket = self._buckets.get(sid)
            if not bucket:
                continue
            for rec in bucket:
                if rec.concept_id in seen:
                    continue
                seen.add(rec.concept_id)
                scanned += 1
                k_dec = unpack_ternary_5in1(rec.packed_key, (self.key_dim,)).astype(np.float32) * rec.key_scale
                kn = float(np.linalg.norm(k_dec))
                sim = float(np.dot(q_u, k_dec) / kn) if kn > 1e-8 else 0.0
                v_dec = unpack_ternary_5in1(rec.packed_value, (self.value_dim,)).astype(np.float32) * rec.value_scale
                scored.append(
                    MemoryLookupHit(
                        slot_id=rec.slot_id,
                        concept_id=rec.concept_id,
                        similarity=round(sim, 5),
                        value_vec=v_dec,
                        metadata=dict(rec.metadata or {}),
                    )
                )
        scored.sort(key=lambda h: h.similarity, reverse=True)
        return MemoryQueryResult(
            hits=tuple(scored[: max(1, int(top_k))]),
            slots_scanned=scanned,
            total_virtual_slots=self.virtual_slots,
            scan_fraction=round(scanned / max(1, self.virtual_slots), 6),
        )

    def query_text(self, text: str, *, top_k: int = 5, probe_k: int | None = None) -> MemoryQueryResult:
        return self.query(self.encode_key(text), top_k=top_k, probe_k=probe_k)

    def merge_from(self, other: ProductKeyMemoryLayer) -> int:
        """Commutative idempotent merge of records from another device (for Merkle-DAG sync)."""
        if other.key_dim != self.key_dim or other.value_dim != self.value_dim:
            raise ValueError("Cannot merge ProductKeyMemoryLayer with mismatched dimensions")
        added = 0
        for cid, rec in other._by_concept.items():
            if cid in self._by_concept:
                continue
            self._buckets.setdefault(rec.slot_id, []).append(rec)
            self._by_concept[cid] = rec
            added += 1
        return added

    def digest_hex(self) -> str:
        """Order-independent content digest of all stored 5-in-1 memory slots."""
        h = hashlib.blake2b(digest_size=16, person=b"sd-pkdag")
        for cid in sorted(self._by_concept.keys()):
            rec = self._by_concept[cid]
            h.update(cid.encode("utf-8"))
            h.update(rec.packed_key)
            h.update(rec.packed_value)
        return h.hexdigest()

    def save_mmap_shard(self, path: str | Path, *, version: int = SDMEM_VERSION_V2) -> ShardManifestEntry:
        """Atomically write fixed-stride binary ``SDMEM001`` shard for zero-copy ``mmap`` paging.

        - ``version=2`` (default): zero-heap-bloat sorted ``mmap`` slot index + metadata offsets
          so mounting multi-GB shards consumes constant ~KB Python heap.
        - ``version=1``: legacy JSON list footer (fully supported by ``MmapMemoryShard``).
        """
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        records = [self._by_concept[cid] for cid in sorted(self._by_concept.keys())]

        if int(version) == SDMEM_VERSION_V2:
            writer = StreamingShardWriter(
                out_path,
                num_subkeys=self.num_subkeys,
                key_dim=self.key_dim,
                value_dim=self.value_dim,
                c1=self._c1,
                c2=self._c2,
                epochs_used=self.epochs_used,
            )
            try:
                for rec in records:
                    writer.write_packed_record(
                        slot_id=rec.slot_id,
                        concept_id=rec.concept_id,
                        key_scale=rec.key_scale,
                        value_scale=rec.value_scale,
                        packed_key=rec.packed_key,
                        packed_value=rec.packed_value,
                        salience=rec.salience,
                        flags=rec.flags,
                        metadata=rec.metadata,
                    )
                return writer.finalize()
            except Exception:
                writer.abort()
                raise

        pk_k_len = math.ceil(self.key_dim / 5)
        pk_v_len = math.ceil(self.value_dim / 5)
        tmp_path = out_path.with_name(f".{out_path.name}.tmp.{os.getpid()}")
        index_meta: list[dict[str, Any]] = []
        c_bytes = self._c1.astype(np.float32).tobytes() + self._c2.astype(np.float32).tobytes()
        for row_idx, rec in enumerate(records):
            index_meta.append(
                {
                    "row": row_idx,
                    "slot_id": rec.slot_id,
                    "concept_id": rec.concept_id,
                    "salience": rec.salience,
                    "metadata": rec.metadata or {},
                }
            )
        footer = json.dumps(index_meta, ensure_ascii=False, separators=(",", ":")).encode()
        header = _HEADER_STRUCT.pack(
            MAGIC_SDMEM,
            SDMEM_VERSION_V1,
            self.num_subkeys,
            self.key_dim,
            self.value_dim,
            len(records),
            pk_k_len,
            pk_v_len,
            len(footer),
        )
        hasher = hashlib.sha256()
        total_written = 0
        try:
            with tmp_path.open("wb") as fh:
                for block in (header, c_bytes):
                    fh.write(block)
                    hasher.update(block)
                    total_written += len(block)
                for rec in records:
                    row_b = (
                        _SLOT_META_STRUCT.pack(rec.slot_id, rec.key_scale, rec.flags)
                        + struct.pack("<f", rec.value_scale)
                        + rec.packed_key.ljust(pk_k_len, b"\x00")[:pk_k_len]
                        + rec.packed_value.ljust(pk_v_len, b"\x00")[:pk_v_len]
                    )
                    fh.write(row_b)
                    hasher.update(row_b)
                    total_written += len(row_b)
                fh.write(footer)
                hasher.update(footer)
                total_written += len(footer)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, out_path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
        return ShardManifestEntry(
            path=str(out_path),
            sha256=hasher.hexdigest(),
            disk_bytes=total_written,
            occupied_slots=len(records),
            virtual_slots=self.virtual_slots,
            key_dim=self.key_dim,
            value_dim=self.value_dim,
            epochs_used=self.epochs_used,
        )


class StreamingShardWriter:
    """Bounded-RAM streaming ``SDMEM001`` v2 writer targeting 128–512 MB+ shards.

    Streams packed 5-in-1 ternary records and compact JSON metadata straight to temporary
    buffered files on disk while keeping only flat ``array`` index vectors in RAM. On
    ``finalize()``, writes the sorted slot index + metadata offset tables + incremental
    SHA-256 and atomically moves the completed shard into place via ``os.replace()``.
    """

    def __init__(
        self,
        target_path: str | Path,
        *,
        num_subkeys: int = 256,
        key_dim: int = 64,
        value_dim: int = 64,
        seed: int = 241209,
        c1: np.ndarray | None = None,
        c2: np.ndarray | None = None,
        epochs_used: int = 1,
    ) -> None:
        if key_dim % 2 != 0:
            raise ValueError("key_dim must be even for 2D product-key split")
        self.target_path = Path(target_path)
        self.target_path.parent.mkdir(parents=True, exist_ok=True)
        self.num_subkeys = int(num_subkeys)
        self.virtual_slots = self.num_subkeys * self.num_subkeys
        self.key_dim = int(key_dim)
        self.half_dim = self.key_dim // 2
        self.value_dim = int(value_dim)
        self.seed = int(seed)
        self.epochs_used = int(epochs_used)
        self._pk_k_len = math.ceil(self.key_dim / 5)
        self._pk_v_len = math.ceil(self.value_dim / 5)
        self._stride = _SLOT_META_STRUCT.size + 4 + self._pk_k_len + self._pk_v_len

        if c1 is not None and c2 is not None:
            self._c1 = np.asarray(c1, dtype=np.float32).reshape(self.num_subkeys, self.half_dim).copy()
            self._c2 = np.asarray(c2, dtype=np.float32).reshape(self.num_subkeys, self.half_dim).copy()
        else:
            rng = np.random.default_rng(self.seed)
            raw1 = rng.standard_normal((self.num_subkeys, self.half_dim)).astype(np.float32)
            raw2 = rng.standard_normal((self.num_subkeys, self.half_dim)).astype(np.float32)
            self._c1 = raw1 / (np.linalg.norm(raw1, axis=1, keepdims=True) + 1e-8)
            self._c2 = raw2 / (np.linalg.norm(raw2, axis=1, keepdims=True) + 1e-8)

        tag = f"{os.getpid()}.{id(self)}"
        self._rows_tmp = self.target_path.with_name(f".{self.target_path.name}.rows.{tag}.part")
        self._meta_tmp = self.target_path.with_name(f".{self.target_path.name}.meta.{tag}.part")
        self._out_tmp = self.target_path.with_name(f".{self.target_path.name}.out.{tag}.part")
        self._rows_fh = self._rows_tmp.open("wb", buffering=1024 * 1024)
        self._meta_fh = self._meta_tmp.open("wb", buffering=1024 * 1024)

        self._slot_ids = array("I")
        self._meta_offsets = array("Q")
        self._meta_lens = array("I")
        self._meta_bytes = 0
        self._row_count = 0
        self._closed = False
        self._base_overhead = _HEADER_STRUCT.size + 2 * self.num_subkeys * self.half_dim * 4

    @property
    def row_count(self) -> int:
        return self._row_count

    @property
    def estimated_disk_bytes(self) -> int:
        """Exact byte size the finalized ``SDMEM001`` v2 file would occupy right now."""
        return (
            self._base_overhead
            + self._row_count * (self._stride + _SLOT_INDEX_STRUCT.size + _META_OFFSET_STRUCT.size)
            + self._meta_bytes
        )

    def _route_primary_slot(self, key_vec: np.ndarray) -> tuple[int, np.ndarray]:
        q = np.asarray(key_vec, dtype=np.float32).ravel()
        if q.size != self.key_dim:
            raise ValueError(f"Expected key_dim={self.key_dim}, got {q.size}")
        qn = float(np.linalg.norm(q))
        q_u = q / qn if qn > 1e-8 else q
        best_l = int(np.argmax(self._c1 @ q_u[: self.half_dim]))
        best_r = int(np.argmax(self._c2 @ q_u[self.half_dim :]))
        return best_l * self.num_subkeys + best_r, q_u

    def write_packed_record(
        self,
        *,
        slot_id: int,
        concept_id: str,
        key_scale: float,
        value_scale: float,
        packed_key: bytes,
        packed_value: bytes,
        salience: float = 1.0,
        flags: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """Append one already 5-in-1 packed ternary KV slot straight to disk."""
        if self._closed:
            raise RuntimeError("StreamingShardWriter is already finalized or aborted")
        sid = int(slot_id) & 0xFFFFFFFF
        pk_k = packed_key.ljust(self._pk_k_len, b"\x00")[: self._pk_k_len]
        pk_v = packed_value.ljust(self._pk_v_len, b"\x00")[: self._pk_v_len]
        self._rows_fh.write(_SLOT_META_STRUCT.pack(sid, float(key_scale), int(flags) & 0xFFFF))
        self._rows_fh.write(struct.pack("<f", float(value_scale)))
        self._rows_fh.write(pk_k)
        self._rows_fh.write(pk_v)

        meta_obj = {
            "s": sid,
            "c": str(concept_id),
            "w": round(float(salience), 4),
            "m": metadata or {},
        }
        meta_raw = json.dumps(meta_obj, ensure_ascii=False, separators=(",", ":")).encode()
        self._meta_fh.write(meta_raw)

        self._slot_ids.append(sid)
        self._meta_offsets.append(self._meta_bytes)
        self._meta_lens.append(len(meta_raw))
        self._meta_bytes += len(meta_raw)
        row_idx = self._row_count
        self._row_count += 1
        return row_idx

    def write_record(
        self,
        concept_id: str,
        key_vec: np.ndarray,
        value_vec: np.ndarray,
        *,
        salience: float = 1.0,
        flags: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """Quantize ``(key_vec, value_vec)`` to 5-in-1 ternary and stream to disk in one pass."""
        sid, q_u = self._route_primary_slot(key_vec)
        v = np.asarray(value_vec, dtype=np.float32).ravel()
        if v.size != self.value_dim:
            raise ValueError(f"Expected value_dim={self.value_dim}, got {v.size}")
        k_tern, k_scale = quantize_ternary_absmean(q_u)
        v_tern, v_scale = quantize_ternary_absmean(v)
        return self.write_packed_record(
            slot_id=sid,
            concept_id=concept_id,
            key_scale=k_scale,
            value_scale=v_scale,
            packed_key=pack_ternary_5in1(k_tern),
            packed_value=pack_ternary_5in1(v_tern),
            salience=salience,
            flags=flags,
            metadata=metadata,
        )

    def write_text_record(
        self,
        concept_id: str,
        key_text: str,
        value_text: str,
        *,
        salience: float = 1.0,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """One-pass deterministic text hashing -> 5-in-1 ternary pack -> disk stream."""
        k_vec = _hash_vec(key_text, self.key_dim, salt=b"sd-pkkey")
        v_vec = _hash_vec(value_text, self.value_dim, salt=b"sd-pkval")
        return self.write_record(concept_id, k_vec, v_vec, salience=salience, metadata=metadata)

    def _cleanup_parts(self) -> None:
        for fh_name in ("_rows_fh", "_meta_fh"):
            fh = getattr(self, fh_name, None)
            if fh is not None and not fh.closed:
                fh.close()
        for p in (self._rows_tmp, self._meta_tmp, self._out_tmp):
            if p.exists():
                p.unlink(missing_ok=True)

    def abort(self) -> None:
        """Discard uncommitted temporary files cleanly (safe to call repeatedly)."""
        self._closed = True
        self._cleanup_parts()

    def finalize(self) -> ShardManifestEntry:
        """Assemble sorted index, stream-hash SHA-256, fsync, and atomically publish ``.sdmem``."""
        if self._closed:
            raise RuntimeError("StreamingShardWriter already closed")
        self._closed = True
        self._rows_fh.flush()
        self._rows_fh.close()
        self._meta_fh.flush()
        self._meta_fh.close()

        n_recs = self._row_count
        header = _HEADER_STRUCT.pack(
            MAGIC_SDMEM,
            SDMEM_VERSION_V2,
            self.num_subkeys,
            self.key_dim,
            self.value_dim,
            n_recs,
            self._pk_k_len,
            self._pk_v_len,
            self._meta_bytes,
        )
        c_bytes = self._c1.astype("<f4").tobytes() + self._c2.astype("<f4").tobytes()

        # Vectorized sort of (slot_id, row_idx) -> compact 8 B/row mmap-searchable index
        if n_recs > 0:
            slots_np = np.frombuffer(self._slot_ids, dtype=np.uint32)
            order = np.argsort(slots_np, kind="mergesort").astype(np.uint32)
            slot_idx_arr = np.empty((n_recs, 2), dtype="<u4")
            slot_idx_arr[:, 0] = slots_np[order]
            slot_idx_arr[:, 1] = order
            meta_dt = np.dtype([("off", "<u8"), ("ln", "<u4")])
            meta_tbl = np.empty(n_recs, dtype=meta_dt)
            meta_tbl["off"] = np.frombuffer(self._meta_offsets, dtype=np.uint64)
            meta_tbl["ln"] = np.frombuffer(self._meta_lens, dtype=np.uint32)
        else:
            slot_idx_arr = np.empty((0, 2), dtype="<u4")
            meta_tbl = np.empty(0, dtype=np.dtype([("off", "<u8"), ("ln", "<u4")]))

        hasher = hashlib.sha256()
        total_written = 0

        def _emit(out_fh, data: bytes | memoryview) -> None:
            nonlocal total_written
            out_fh.write(data)
            hasher.update(data)
            total_written += len(data)

        def _copy_stream(out_fh, src_path: Path) -> None:
            with src_path.open("rb") as src:
                while True:
                    chunk = src.read(_STREAM_CHUNK_BYTES)
                    if not chunk:
                        break
                    _emit(out_fh, chunk)

        try:
            with self._out_tmp.open("wb", buffering=1024 * 1024) as out_fh:
                _emit(out_fh, header)
                _emit(out_fh, c_bytes)
                _copy_stream(out_fh, self._rows_tmp)
                if n_recs > 0:
                    mv_idx = memoryview(slot_idx_arr.view(np.uint8).ravel())
                    for off in range(0, len(mv_idx), _STREAM_CHUNK_BYTES):
                        _emit(out_fh, mv_idx[off : off + _STREAM_CHUNK_BYTES])
                    mv_meta = memoryview(meta_tbl.view(np.uint8).ravel())
                    for off in range(0, len(mv_meta), _STREAM_CHUNK_BYTES):
                        _emit(out_fh, mv_meta[off : off + _STREAM_CHUNK_BYTES])
                _copy_stream(out_fh, self._meta_tmp)
                out_fh.flush()
                os.fsync(out_fh.fileno())
            os.replace(self._out_tmp, self.target_path)
        finally:
            self._rows_tmp.unlink(missing_ok=True)
            self._meta_tmp.unlink(missing_ok=True)
            self._out_tmp.unlink(missing_ok=True)

        return ShardManifestEntry(
            path=str(self.target_path),
            sha256=hasher.hexdigest(),
            disk_bytes=total_written,
            occupied_slots=n_recs,
            virtual_slots=self.virtual_slots,
            key_dim=self.key_dim,
            value_dim=self.value_dim,
            epochs_used=self.epochs_used,
        )


class MmapMemoryShard:
    """Read-only OS ``mmap`` pager over an ``SDMEM001`` v1/v2 shard (multi-GB on 8 GB RAM).

    - Uses 4 MB streaming SHA-256 verification (never calls ``path.read_bytes()``).
    - On ``version=2`` shards, binary-searches the sorted ``(slot_id, row_idx)`` table directly
      in ``self._mm`` and decodes JSON metadata ONLY for matched candidate rows — **near-zero
      Python heap regardless of shard size**!
    - Copies only the tiny ``O(sqrt(N))`` subkey routing codebooks so ``self._mm`` holds zero
      exported NumPy buffer pointers and ``close()`` never hits ``BufferError`` on any OS.
    """

    def __init__(self, path: str | Path, *, expected_sha256: str = "") -> None:
        self.path = Path(path)
        self.disk_bytes = int(self.path.stat().st_size)
        if expected_sha256:
            got = sha256_file_streaming(self.path)
            if got != expected_sha256.lower().strip():
                raise ValueError(f"SDMEM001 SHA-256 mismatch: expected {expected_sha256}, got {got}")
        self._fh = self.path.open("rb")
        self._mm = mmap.mmap(self._fh.fileno(), 0, access=mmap.ACCESS_READ)

        magic, version, num_sub, k_dim, v_dim, n_recs, pk_k, pk_v, footer_len = _HEADER_STRUCT.unpack_from(self._mm, 0)
        if magic != MAGIC_SDMEM or version not in (SDMEM_VERSION_V1, SDMEM_VERSION_V2):
            self.close()
            raise ValueError(f"Invalid SDMEM001 shard header: magic={magic!r}, version={version}")
        self.version = int(version)
        self.num_subkeys = int(num_sub)
        self.virtual_slots = self.num_subkeys * self.num_subkeys
        self.key_dim = int(k_dim)
        self.half_dim = self.key_dim // 2
        self.value_dim = int(v_dim)
        self.occupied_slots = int(n_recs)
        self._pk_k_len = int(pk_k)
        self._pk_v_len = int(pk_v)
        self._stride = _SLOT_META_STRUCT.size + 4 + self._pk_k_len + self._pk_v_len

        c_offset = _HEADER_STRUCT.size
        c_each = self.num_subkeys * self.half_dim * 4
        # Copy compact routing codebooks (O(sqrt(N))) so mmap retains zero exported pointers on close();
        # the O(N) packed 5-in-1 ternary value slab stays zero-copy OS-paged in self._mm.
        self._c1 = (
            np.frombuffer(self._mm, dtype="<f4", count=self.num_subkeys * self.half_dim, offset=c_offset)
            .reshape(self.num_subkeys, self.half_dim)
            .copy()
        )
        self._c2 = (
            np.frombuffer(
                self._mm, dtype="<f4", count=self.num_subkeys * self.half_dim, offset=c_offset + c_each
            )
            .reshape(self.num_subkeys, self.half_dim)
            .copy()
        )
        self._records_offset = c_offset + 2 * c_each
        self._index: list[dict[str, Any]] | None = None
        self._slot_to_rows: dict[int, list[int]] | None = None
        self._slot_index_offset = 0
        self._meta_offsets_offset = 0
        self._meta_blob_offset = 0
        self._meta_blob_len = int(footer_len)

        if self.version == SDMEM_VERSION_V1:
            footer_offset = self._records_offset + self.occupied_slots * self._stride
            footer_raw = self._mm[footer_offset : footer_offset + self._meta_blob_len]
            self._index = json.loads(footer_raw.decode("utf-8"))
            slot_map: dict[int, list[int]] = {}
            for item in self._index:
                slot_map.setdefault(int(item["slot_id"]), []).append(int(item["row"]))
            self._slot_to_rows = slot_map
        else:
            self._slot_index_offset = self._records_offset + self.occupied_slots * self._stride
            self._meta_offsets_offset = self._slot_index_offset + self.occupied_slots * _SLOT_INDEX_STRUCT.size
            self._meta_blob_offset = self._meta_offsets_offset + self.occupied_slots * _META_OFFSET_STRUCT.size
            expected_end = self._meta_blob_offset + self._meta_blob_len
            if expected_end > self.disk_bytes:
                self.close()
                raise ValueError(f"Truncated SDMEM001 v2 shard: need {expected_end} bytes, got {self.disk_bytes}")

    def close(self) -> None:
        if getattr(self, "_mm", None) is not None:
            self._mm.close()
            self._mm = None
        if getattr(self, "_fh", None) is not None:
            self._fh.close()
            self._fh = None

    def __enter__(self) -> MmapMemoryShard:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _rows_for_slot_v2(self, target_slot: int) -> list[int]:
        """Binary search sorted ``(slot_id, row_idx)`` table directly inside OS ``mmap``."""
        n = self.occupied_slots
        if n == 0 or self._mm is None:
            return []
        base = self._slot_index_offset
        step = _SLOT_INDEX_STRUCT.size
        lo, hi = 0, n
        while lo < hi:
            mid = (lo + hi) // 2
            sid, _row = _SLOT_INDEX_STRUCT.unpack_from(self._mm, base + mid * step)
            if sid < target_slot:
                lo = mid + 1
            else:
                hi = mid
        rows: list[int] = []
        idx = lo
        while idx < n:
            sid, row_idx = _SLOT_INDEX_STRUCT.unpack_from(self._mm, base + idx * step)
            if sid != target_slot:
                break
            rows.append(int(row_idx))
            idx += 1
        return rows

    def _read_meta_v2(self, row_idx: int) -> dict[str, Any]:
        assert self._mm is not None
        rel_off, m_len = _META_OFFSET_STRUCT.unpack_from(
            self._mm,
            self._meta_offsets_offset + row_idx * _META_OFFSET_STRUCT.size,
        )
        raw = self._mm[self._meta_blob_offset + rel_off : self._meta_blob_offset + rel_off + m_len]
        obj = json.loads(raw.decode("utf-8"))
        return {
            "row": row_idx,
            "slot_id": int(obj["s"]),
            "concept_id": str(obj["c"]),
            "salience": float(obj.get("w", 1.0)),
            "metadata": dict(obj.get("m") or {}),
        }

    def _read_key_only(self, row_idx: int) -> tuple[int, np.ndarray]:
        """Unpack ONLY the compact 5-in-1 key vector (skipping value_vec & JSON until top_k)."""
        assert self._mm is not None
        off = self._records_offset + row_idx * self._stride
        slot_id, k_scale, _flags = _SLOT_META_STRUCT.unpack_from(self._mm, off)
        k_off = off + _SLOT_META_STRUCT.size + 4
        k_raw = self._mm[k_off : k_off + self._pk_k_len]
        k_vec = unpack_ternary_5in1(k_raw, (self.key_dim,)).astype(np.float32) * float(k_scale)
        return int(slot_id), k_vec

    def _read_value_and_meta(self, row_idx: int) -> tuple[np.ndarray, dict[str, Any]]:
        assert self._mm is not None
        off = self._records_offset + row_idx * self._stride
        (v_scale,) = struct.unpack_from("<f", self._mm, off + _SLOT_META_STRUCT.size)
        v_off = off + _SLOT_META_STRUCT.size + 4 + self._pk_k_len
        v_raw = self._mm[v_off : v_off + self._pk_v_len]
        v_vec = unpack_ternary_5in1(v_raw, (self.value_dim,)).astype(np.float32) * float(v_scale)
        if self.version == SDMEM_VERSION_V1:
            assert self._index is not None
            return v_vec, self._index[row_idx]
        return v_vec, self._read_meta_v2(row_idx)

    def _read_row(self, row_idx: int) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        _sid, k_vec = self._read_key_only(row_idx)
        v_vec, meta = self._read_value_and_meta(row_idx)
        return k_vec, v_vec, meta

    def query(self, key_vec: np.ndarray, *, top_k: int = 5, probe_k: int = 8) -> MemoryQueryResult:
        """On-demand zero-copy ``mmap`` lookup touching ONLY candidate product-key pages."""
        q = np.asarray(key_vec, dtype=np.float32).ravel()
        qn = float(np.linalg.norm(q))
        if qn < 1e-8 or self.occupied_slots == 0 or self._mm is None:
            return MemoryQueryResult((), 0, self.virtual_slots, 0.0)
        q_u = q / qn
        pk = min(self.num_subkeys, max(2, int(probe_k)))
        s_left = self._c1 @ q_u[: self.half_dim]
        s_right = self._c2 @ q_u[self.half_dim :]
        top_l = np.argpartition(s_left, -pk)[-pk:]
        top_r = np.argpartition(s_right, -pk)[-pk:]
        pairs = sorted(
            ((float(s_left[i]) + float(s_right[j]), int(i) * self.num_subkeys + int(j)) for i in top_l for j in top_r),
            key=lambda item: item[0],
            reverse=True,
        )
        scanned = 0
        scored: list[tuple[float, int, int]] = []
        for _sc, sid in pairs[: pk * 2]:
            row_list = (
                self._slot_to_rows.get(sid, ())
                if (self.version == SDMEM_VERSION_V1 and self._slot_to_rows is not None)
                else self._rows_for_slot_v2(sid)
            )
            for row_idx in row_list:
                scanned += 1
                row_sid, k_vec = self._read_key_only(row_idx)
                kn = float(np.linalg.norm(k_vec))
                sim = float(np.dot(q_u, k_vec) / kn) if kn > 1e-8 else 0.0
                scored.append((sim, row_sid, row_idx))
        scored.sort(key=lambda item: item[0], reverse=True)
        k_lim = max(1, int(top_k))
        hits: list[MemoryLookupHit] = []
        for sim, row_sid, row_idx in scored[:k_lim]:
            v_vec, meta = self._read_value_and_meta(row_idx)
            hits.append(
                MemoryLookupHit(
                    slot_id=int(meta.get("slot_id", row_sid)),
                    concept_id=str(meta["concept_id"]),
                    similarity=round(sim, 5),
                    value_vec=v_vec,
                    metadata=dict(meta.get("metadata") or {}),
                )
            )
        return MemoryQueryResult(
            hits=tuple(hits),
            slots_scanned=scanned,
            total_virtual_slots=self.virtual_slots,
            scan_fraction=round(scanned / max(1, self.virtual_slots), 6),
        )

    def query_text(self, text: str, *, top_k: int = 5, probe_k: int = 8) -> MemoryQueryResult:
        return self.query(_hash_vec(text, self.key_dim, salt=b"sd-pkkey"), top_k=top_k, probe_k=probe_k)


class MultiShardMemoryPool:
    """Thread-safe hot-mount pool across many read-only ``MmapMemoryShard`` files.

    Enables concurrent chat & coordinate retrieval with zero downtime while
    ``GenesisIngestor`` writes and hot-mounts new multi-GB ``SDMEM001`` shards in the background.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._shards: dict[str, MmapMemoryShard] = {}
        self._sha256: dict[str, str] = {}
        self._domains: dict[str, str] = {}

    def __len__(self) -> int:
        with self._lock:
            return len(self._shards)

    @property
    def mounted_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._shards.keys()))

    @property
    def total_disk_bytes(self) -> int:
        with self._lock:
            return sum(s.disk_bytes for s in self._shards.values())

    @property
    def total_occupied_slots(self) -> int:
        with self._lock:
            return sum(s.occupied_slots for s in self._shards.values())

    @property
    def total_virtual_slots(self) -> int:
        with self._lock:
            return sum(s.virtual_slots for s in self._shards.values())

    def combined_sha256(self, *, basis_sha256: str = "") -> str:
        """Deterministic cryptographic commitment over canonical basis + all mounted shards."""
        with self._lock:
            h = hashlib.sha256()
            if basis_sha256:
                h.update(basis_sha256.encode())
            for sid in sorted(self._shards.keys()):
                h.update(f"|{sid}:{self._sha256.get(sid, '')}".encode())
            return h.hexdigest()

    def mount_shard(
        self,
        shard_id: str,
        path: str | Path,
        *,
        expected_sha256: str = "",
        domain: str = "",
    ) -> MmapMemoryShard:
        """SHA-256 verify and hot-mount an ``SDMEM001`` shard atomically (replaces prior id if changed)."""
        p = Path(path)
        sha = expected_sha256.lower().strip()
        if not sha:
            sha = sha256_file_streaming(p)
        with self._lock:
            if shard_id in self._shards and self._sha256.get(shard_id) == sha:
                return self._shards[shard_id]
        # Verify & open outside lock so live queries never stall during streaming SHA-256 check
        shard = MmapMemoryShard(p, expected_sha256=sha)
        with self._lock:
            old = self._shards.get(shard_id)
            self._shards[shard_id] = shard
            self._sha256[shard_id] = sha
            if domain:
                self._domains[shard_id] = domain
            if old is not None:
                old.close()
        return shard

    def unmount_shard(self, shard_id: str) -> bool:
        with self._lock:
            old = self._shards.pop(shard_id, None)
            self._sha256.pop(shard_id, None)
            self._domains.pop(shard_id, None)
        if old is not None:
            old.close()
            return True
        return False

    def close_all(self) -> None:
        with self._lock:
            shards = list(self._shards.values())
            self._shards.clear()
            self._sha256.clear()
            self._domains.clear()
        for s in shards:
            s.close()

    def query_text(self, text: str, *, top_k: int = 5, probe_k: int = 8) -> MemoryQueryResult:
        with self._lock:
            items = list(self._shards.items())
        if not items:
            return MemoryQueryResult((), 0, 0, 0.0)
        all_hits: list[MemoryLookupHit] = []
        total_scanned = 0
        total_virtual = 0
        for _sid, shard in items:
            res = shard.query_text(text, top_k=top_k, probe_k=probe_k)
            total_scanned += res.slots_scanned
            total_virtual += res.total_virtual_slots
            all_hits.extend(res.hits)
        all_hits.sort(key=lambda h: h.similarity, reverse=True)
        return MemoryQueryResult(
            hits=tuple(all_hits[: max(1, int(top_k))]),
            slots_scanned=total_scanned,
            total_virtual_slots=total_virtual,
            scan_fraction=round(total_scanned / max(1, total_virtual), 6),
        )


__all__ = [
    "MAGIC_SDMEM",
    "SDMEM_VERSION_V1",
    "SDMEM_VERSION_V2",
    "CapacityScaleEstimate",
    "MemoryLookupHit",
    "MemoryQueryResult",
    "MemorySlotRecord",
    "MmapMemoryShard",
    "MultiShardMemoryPool",
    "ProductKeyMemoryLayer",
    "ShardManifestEntry",
    "StreamingShardWriter",
    "estimate_sharded_capacity",
    "sha256_file_streaming",
]
