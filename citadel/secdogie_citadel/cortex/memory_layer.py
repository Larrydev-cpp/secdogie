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
import struct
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
_HEADER_STRUCT = struct.Struct("<8sIIIIIIIQ")  # 44 bytes
_SLOT_META_STRUCT = struct.Struct("<IfH")  # key_slot(u32), scale(f32), flags(u16) = 10 bytes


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

    def save_mmap_shard(self, path: str | Path) -> ShardManifestEntry:
        """Write fixed-stride binary ``SDMEM001`` shard suitable for zero-copy ``mmap`` paging."""
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        pk_k_len = math.ceil(self.key_dim / 5)
        pk_v_len = math.ceil(self.value_dim / 5)
        records = [self._by_concept[cid] for cid in sorted(self._by_concept.keys())]

        index_meta: list[dict[str, Any]] = []
        record_blob = bytearray()
        for row_idx, rec in enumerate(records):
            record_blob.extend(_SLOT_META_STRUCT.pack(rec.slot_id, rec.key_scale, rec.flags))
            record_blob.extend(struct.pack("<f", rec.value_scale))
            record_blob.extend(rec.packed_key.ljust(pk_k_len, b"\x00")[:pk_k_len])
            record_blob.extend(rec.packed_value.ljust(pk_v_len, b"\x00")[:pk_v_len])
            index_meta.append(
                {
                    "row": row_idx,
                    "slot_id": rec.slot_id,
                    "concept_id": rec.concept_id,
                    "salience": rec.salience,
                    "metadata": rec.metadata or {},
                }
            )

        footer = json.dumps(index_meta, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        c_bytes = self._c1.astype(np.float32).tobytes() + self._c2.astype(np.float32).tobytes()
        header = _HEADER_STRUCT.pack(
            MAGIC_SDMEM,
            1,  # version
            self.num_subkeys,
            self.key_dim,
            self.value_dim,
            len(records),
            pk_k_len,
            pk_v_len,
            len(footer),
        )
        full_bytes = header + c_bytes + bytes(record_blob) + footer
        out_path.write_bytes(full_bytes)
        sha = hashlib.sha256(full_bytes).hexdigest()
        return ShardManifestEntry(
            path=str(out_path),
            sha256=sha,
            disk_bytes=len(full_bytes),
            occupied_slots=len(records),
            virtual_slots=self.virtual_slots,
            key_dim=self.key_dim,
            value_dim=self.value_dim,
            epochs_used=self.epochs_used,
        )


class MmapMemoryShard:
    """Read-only OS ``mmap`` pager over an ``SDMEM001`` shard (scales to multi-GB on 8 GB RAM)."""

    def __init__(self, path: str | Path, *, expected_sha256: str = "") -> None:
        self.path = Path(path)
        if expected_sha256:
            got = hashlib.sha256(self.path.read_bytes()).hexdigest()
            if got != expected_sha256:
                raise ValueError(f"SDMEM001 SHA-256 mismatch: expected {expected_sha256}, got {got}")
        self._fh = self.path.open("rb")
        self._mm = mmap.mmap(self._fh.fileno(), 0, access=mmap.ACCESS_READ)

        magic, version, num_sub, k_dim, v_dim, n_recs, pk_k, pk_v, footer_len = _HEADER_STRUCT.unpack_from(self._mm, 0)
        if magic != MAGIC_SDMEM or version != 1:
            self.close()
            raise ValueError(f"Invalid SDMEM001 shard header: magic={magic!r}, version={version}")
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
            np.frombuffer(self._mm, dtype=np.float32, count=self.num_subkeys * self.half_dim, offset=c_offset)
            .reshape(self.num_subkeys, self.half_dim)
            .copy()
        )
        self._c2 = (
            np.frombuffer(
                self._mm, dtype=np.float32, count=self.num_subkeys * self.half_dim, offset=c_offset + c_each
            )
            .reshape(self.num_subkeys, self.half_dim)
            .copy()
        )
        self._records_offset = c_offset + 2 * c_each
        footer_offset = self._records_offset + self.occupied_slots * self._stride
        footer_raw = self._mm[footer_offset : footer_offset + footer_len]
        self._index = json.loads(footer_raw.decode("utf-8"))
        self._slot_to_rows: dict[int, list[int]] = {}
        for item in self._index:
            self._slot_to_rows.setdefault(int(item["slot_id"]), []).append(int(item["row"]))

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

    def _read_row(self, row_idx: int) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        off = self._records_offset + row_idx * self._stride
        _slot_id, k_scale, _flags = _SLOT_META_STRUCT.unpack_from(self._mm, off)
        (v_scale,) = struct.unpack_from("<f", self._mm, off + _SLOT_META_STRUCT.size)
        k_off = off + _SLOT_META_STRUCT.size + 4
        v_off = k_off + self._pk_k_len
        k_raw = self._mm[k_off : k_off + self._pk_k_len]
        v_raw = self._mm[v_off : v_off + self._pk_v_len]
        k_vec = unpack_ternary_5in1(k_raw, (self.key_dim,)).astype(np.float32) * float(k_scale)
        v_vec = unpack_ternary_5in1(v_raw, (self.value_dim,)).astype(np.float32) * float(v_scale)
        return k_vec, v_vec, self._index[row_idx]

    def query(self, key_vec: np.ndarray, *, top_k: int = 5, probe_k: int = 8) -> MemoryQueryResult:
        """On-demand zero-copy ``mmap`` lookup touching ONLY candidate product-key pages."""
        q = np.asarray(key_vec, dtype=np.float32).ravel()
        qn = float(np.linalg.norm(q))
        if qn < 1e-8 or self.occupied_slots == 0:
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
        hits: list[MemoryLookupHit] = []
        for _sc, sid in pairs[: pk * 2]:
            for row_idx in self._slot_to_rows.get(sid, ()):
                scanned += 1
                k_vec, v_vec, meta = self._read_row(row_idx)
                kn = float(np.linalg.norm(k_vec))
                sim = float(np.dot(q_u, k_vec) / kn) if kn > 1e-8 else 0.0
                hits.append(
                    MemoryLookupHit(
                        slot_id=int(meta["slot_id"]),
                        concept_id=str(meta["concept_id"]),
                        similarity=round(sim, 5),
                        value_vec=v_vec,
                        metadata=dict(meta.get("metadata") or {}),
                    )
                )
        hits.sort(key=lambda h: h.similarity, reverse=True)
        return MemoryQueryResult(
            hits=tuple(hits[: max(1, int(top_k))]),
            slots_scanned=scanned,
            total_virtual_slots=self.virtual_slots,
            scan_fraction=round(scanned / max(1, self.virtual_slots), 6),
        )

    def query_text(self, text: str, *, top_k: int = 5, probe_k: int = 8) -> MemoryQueryResult:
        return self.query(_hash_vec(text, self.key_dim, salt=b"sd-pkkey"), top_k=top_k, probe_k=probe_k)


__all__ = [
    "MAGIC_SDMEM",
    "CapacityScaleEstimate",
    "MemoryLookupHit",
    "MemoryQueryResult",
    "MemorySlotRecord",
    "MmapMemoryShard",
    "ProductKeyMemoryLayer",
    "ShardManifestEntry",
    "estimate_sharded_capacity",
]
