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
import lzma
import math
import mmap
import os
import struct
import threading
import time
import zlib
from array import array
from collections import Counter, OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

try:  # Optional high-speed dictionary codec; stdlib lzma/zlib fallback always available
    import zstandard as _zstd
except ImportError:  # pragma: no cover - optional dependency
    _zstd = None  # type: ignore[assignment]

from .provenance import (
    EpistemicOrigin,
    EpistemicViolationError,
    VerifierAttestation,
    require_local_verified_origin,
)
from .ternary_core import (
    _tokenize_coord,
    pack_ternary_5in1,
    quantize_ternary_absmean,
    unpack_ternary_5in1,
)

MAGIC_SDMEM = b"SDMEM001"
SDMEM_VERSION_V1 = 1
SDMEM_VERSION_V2 = 2  # Zero-heap-bloat mmap-paged sorted slot index + metadata offsets
SDMEM_VERSION_V3 = 3  # Legacy compatibility alias (v2 slot-indexed layout)
SDMEM_VERSION_V4 = 4  # Coordinate-Plate compressed memory (RaBitQ + HDT + per-plate dict frames)
_HEADER_STRUCT = struct.Struct("<8sIIIIIIIQ")  # 44 bytes
_SLOT_META_STRUCT = struct.Struct("<IfH")  # key_slot(u32), scale(f32), flags(u16) = 10 bytes
_SLOT_INDEX_STRUCT = struct.Struct("<II")  # sorted (slot_id: u32, row_idx: u32) = 8 bytes
_META_OFFSET_STRUCT = struct.Struct("<QI")  # (meta_rel_offset: u64, meta_len: u32) = 12 bytes
_STREAM_CHUNK_BYTES = 4 * 1024 * 1024  # 4 MB constant RAM ceiling for SHA-256 & shard streaming

DEFAULT_PLATE_COUNT = 256
DEFAULT_V4_VECTOR_DIM = 512
DEFAULT_V4_FRAME_BYTES = 65536
DEFAULT_V4_DICT_BYTES = 65536
V4_CODEC_ZLIB_DICT = 1
V4_CODEC_LZMA_DICT = 2
V4_CODEC_ZSTD_DICT = 3
_V4_CODEC_NAMES: dict[int, str] = {
    V4_CODEC_ZLIB_DICT: "zlib-dict",
    V4_CODEC_LZMA_DICT: "lzma-dict",
    V4_CODEC_ZSTD_DICT: "zstd-dict",
}
_V4_DIR_STRUCT = struct.Struct("<8Q4Q4Q")  # 128 bytes following 44-byte _HEADER_STRUCT => 172 B total
_V4_HEADER_TOTAL = _HEADER_STRUCT.size + _V4_DIR_STRUCT.size
_V4_ROW_LOC_STRUCT = struct.Struct("<III")  # (frame_id, in_frame_enc_offset, in_frame_enc_len)
_V4_FRAME_ENTRY_STRUCT = struct.Struct("<QIIII")  # (rel_off, comp_len, enc_raw_len, first_row, row_count)
_HDT_MAGIC = b"HDT1"
_HDT_HDR_STRUCT = struct.Struct("<4sIIIIII7Q")
_HDT_SUBJ_CKPT_STRUCT = struct.Struct("<IIIII")  # (subj_id, sp_idx, so_idx, sp_byte_off, so_byte_off)
_HDT_DICT_BLOCK = 16
_HDT_SUBJ_BLOCK = 64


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


SALIENCE_DECAY_MAX_SALIENCE: float = 2.5
SALIENCE_DECAY_DEFAULT_LAMBDA: float = 0.22
SALIENCE_DECAY_DEFAULT_ALPHA: float = 2.4
SALIENCE_DECAY_DEFAULT_BETA: float = 1.0
SALIENCE_DECAY_DEFAULT_PRUNE_THRESHOLD: float = 0.25


@dataclass(frozen=True)
class SalienceDecayPolicy:
    """Asymmetric salience-gated decay parameters:
    ``w(t) = w_0 * exp(-lambda * dt / (1 + alpha * salience + beta * replay))``.
    """

    lambda_decay: float = SALIENCE_DECAY_DEFAULT_LAMBDA
    alpha: float = SALIENCE_DECAY_DEFAULT_ALPHA
    beta: float = SALIENCE_DECAY_DEFAULT_BETA
    max_salience: float = SALIENCE_DECAY_MAX_SALIENCE
    prune_threshold: float = SALIENCE_DECAY_DEFAULT_PRUNE_THRESHOLD

    def __post_init__(self) -> None:
        if self.max_salience <= 0.0 or self.max_salience > SALIENCE_DECAY_MAX_SALIENCE:
            raise ValueError(
                f"max_salience must be in (0, {SALIENCE_DECAY_MAX_SALIENCE}], got {self.max_salience}"
            )


@dataclass(frozen=True)
class _DecaySlotMeta:
    w0: float
    created_cycle: float
    last_cycle: float
    verified_salience: float
    replay_count: int


@dataclass(frozen=True)
class SalienceDecayReport:
    """Outcome of pruning low-weight decayed slots during ``SYNTHETIC_SLEEP``."""

    cycle: float
    before_count: int
    after_count: int
    pruned_count: int
    pruned_ids: tuple[str, ...]
    mean_weight_retained: float
    min_weight_retained: float


def compute_salience_decayed_weight(
    w0: float,
    dt: float,
    *,
    salience: float = 0.0,
    replay: int | float = 0.0,
    policy: SalienceDecayPolicy | None = None,
) -> float:
    """Compute ``w(t) = w_0 * exp(-lambda * dt / (1 + alpha * salience + beta * replay))``.

    ``salience`` is strictly clamped to ``[0.0, 2.5]`` and represents verified surprise only.
    """
    pol = policy if policy is not None else SalienceDecayPolicy()
    base = max(0.0, float(w0))
    elapsed = max(0.0, float(dt))
    sal = max(0.0, min(pol.max_salience, float(salience)))
    rep = max(0.0, float(replay))
    denom = 1.0 + pol.alpha * sal + pol.beta * rep
    return float(base * math.exp((-pol.lambda_decay * elapsed) / max(1e-9, denom)))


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
        self._slot_decay: dict[str, _DecaySlotMeta] = {}
        self.current_cycle: float = 0.0
        self.writes_total: int = 0
        self.unverified_writes_blocked: int = 0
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
        origin: int = int(EpistemicOrigin.LOCAL_VERIFIED),
        attestation: VerifierAttestation | None = None,
        verifier: Any = None,
        require_attestation: bool = False,
        cycle: float | None = None,
        replay_count: int = 0,
        w0: float = 1.0,
    ) -> MemorySlotRecord:
        """Write one key-value fact in a SINGLE pass (5-in-1 ternary packed, zero backprop)."""
        from .provenance import enforce_epistemic_write_barrier

        try:
            require_local_verified_origin(origin, context="ProductKeyMemoryLayer.write_once")
            if require_attestation or attestation is not None:
                enforce_epistemic_write_barrier(
                    origin=origin,
                    attestation=attestation,
                    verifier=verifier,
                    context="ProductKeyMemoryLayer.write_once",
                )
        except EpistemicViolationError:
            self.unverified_writes_blocked += 1
            raise

        k_arr = np.asarray(key_vec, dtype=np.float32).ravel()
        v_arr = np.asarray(value_vec, dtype=np.float32).ravel()
        if k_arr.size != self.key_dim:
            raise ValueError(f"Expected key_vec dim {self.key_dim}, got {k_arr.size}")
        if v_arr.size != self.value_dim:
            raise ValueError(f"Expected value_vec dim {self.value_dim}, got {v_arr.size}")

        # Cap salience to verified surprise ceiling (2.5)
        capped_salience = max(0.0, min(SALIENCE_DECAY_MAX_SALIENCE, float(salience)))
        t_cycle = self.current_cycle if cycle is None else float(cycle)
        if t_cycle > self.current_cycle:
            self.current_cycle = t_cycle

        # Route to primary product-key address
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
            salience=capped_salience,
            flags=1,
            metadata=dict(metadata or {}),
        )
        # Idempotent replace if concept already stored
        if rec.concept_id in self._by_concept:
            old = self._by_concept[rec.concept_id]
            old_b = self._buckets.get(old.slot_id, [])
            kept_b = [r for r in old_b if r.concept_id != rec.concept_id]
            if kept_b:
                self._buckets[old.slot_id] = kept_b
            else:
                self._buckets.pop(old.slot_id, None)
        self._buckets.setdefault(primary_slot, []).append(rec)
        self._by_concept[rec.concept_id] = rec
        self._slot_decay[rec.concept_id] = _DecaySlotMeta(
            w0=max(0.01, float(w0)),
            created_cycle=t_cycle,
            last_cycle=t_cycle,
            verified_salience=capped_salience,
            replay_count=max(0, int(replay_count)),
        )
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
        origin: int = int(EpistemicOrigin.LOCAL_VERIFIED),
        attestation: VerifierAttestation | None = None,
        verifier: Any = None,
        require_attestation: bool = False,
        cycle: float | None = None,
        replay_count: int = 0,
        w0: float = 1.0,
    ) -> MemorySlotRecord:
        """Convenience single-pass text-to-5-in-1-ternary KV write."""
        return self.write_once(
            concept_id,
            self.encode_key(key_text),
            self.encode_value(value_text),
            salience=salience,
            metadata=metadata,
            origin=origin,
            attestation=attestation,
            verifier=verifier,
            require_attestation=require_attestation,
            cycle=cycle,
            replay_count=replay_count,
            w0=w0,
        )

    def record_verified_replay(
        self,
        concept_id: str,
        *,
        verified_surprise: float | None = None,
        cycle: float | None = None,
        origin: int = int(EpistemicOrigin.LOCAL_VERIFIED),
    ) -> bool:
        """Reinforce a verified slot's replay count (and optional verified surprise <= 2.5)."""
        require_local_verified_origin(origin, context="ProductKeyMemoryLayer.record_verified_replay")
        cid = str(concept_id)
        if cid not in self._by_concept:
            return False
        t_cycle = self.current_cycle if cycle is None else float(cycle)
        if t_cycle > self.current_cycle:
            self.current_cycle = t_cycle
        prev = self._slot_decay.get(cid)
        if prev is None:
            rec = self._by_concept[cid]
            prev = _DecaySlotMeta(
                w0=1.0,
                created_cycle=t_cycle,
                last_cycle=t_cycle,
                verified_salience=max(0.0, min(SALIENCE_DECAY_MAX_SALIENCE, float(rec.salience))),
                replay_count=0,
            )
        new_sal = prev.verified_salience
        if verified_surprise is not None:
            new_sal = max(
                prev.verified_salience,
                max(0.0, min(SALIENCE_DECAY_MAX_SALIENCE, float(verified_surprise))),
            )
        self._slot_decay[cid] = _DecaySlotMeta(
            w0=prev.w0,
            created_cycle=prev.created_cycle,
            last_cycle=t_cycle,
            verified_salience=new_sal,
            replay_count=prev.replay_count + 1,
        )
        return True

    def slot_weight(
        self,
        concept_id: str,
        *,
        at_cycle: float | None = None,
        policy: SalienceDecayPolicy | None = None,
    ) -> float:
        """Evaluate asymmetric salience-gated decay weight ``w(t)`` for ``concept_id``."""
        cid = str(concept_id)
        if cid not in self._by_concept:
            return 0.0
        pol = policy if policy is not None else SalienceDecayPolicy()
        t_now = self.current_cycle if at_cycle is None else float(at_cycle)
        meta = self._slot_decay.get(cid)
        if meta is None:
            rec = self._by_concept[cid]
            return compute_salience_decayed_weight(1.0, 0.0, salience=rec.salience, replay=0, policy=pol)
        dt = max(0.0, t_now - meta.created_cycle)
        return compute_salience_decayed_weight(
            meta.w0,
            dt,
            salience=meta.verified_salience,
            replay=meta.replay_count,
            policy=pol,
        )

    def prune_decayed_slots(
        self,
        *,
        at_cycle: float | None = None,
        policy: SalienceDecayPolicy | None = None,
    ) -> SalienceDecayReport:
        """Prune low-weight decayed slots (``w(t) < prune_threshold``) during ``SYNTHETIC_SLEEP``."""
        pol = policy if policy is not None else SalienceDecayPolicy()
        t_now = self.current_cycle if at_cycle is None else float(at_cycle)
        if t_now > self.current_cycle:
            self.current_cycle = t_now

        before = len(self._by_concept)
        pruned_ids: list[str] = []
        retained_weights: list[float] = []

        for cid in list(self._by_concept.keys()):
            w = self.slot_weight(cid, at_cycle=t_now, policy=pol)
            if w < pol.prune_threshold:
                rec = self._by_concept.pop(cid)
                self._slot_decay.pop(cid, None)
                bucket = self._buckets.get(rec.slot_id)
                if bucket is not None:
                    kept = [r for r in bucket if r.concept_id != cid]
                    if kept:
                        self._buckets[rec.slot_id] = kept
                    else:
                        self._buckets.pop(rec.slot_id, None)
                pruned_ids.append(cid)
            else:
                retained_weights.append(w)

        after = len(self._by_concept)
        mean_w = float(sum(retained_weights) / len(retained_weights)) if retained_weights else 0.0
        min_w = float(min(retained_weights)) if retained_weights else 0.0
        return SalienceDecayReport(
            cycle=t_now,
            before_count=before,
            after_count=after,
            pruned_count=len(pruned_ids),
            pruned_ids=tuple(pruned_ids),
            mean_weight_retained=round(mean_w, 5),
            min_weight_retained=round(min_w, 5),
        )

    def snapshot_state(self) -> dict[str, Any]:
        """Capture an atomic in-memory snapshot for safety-lock rollback during sleep."""
        return {
            "buckets": {sid: list(recs) for sid, recs in self._buckets.items()},
            "by_concept": dict(self._by_concept),
            "slot_decay": dict(self._slot_decay),
            "current_cycle": self.current_cycle,
            "writes_total": self.writes_total,
            "unverified_writes_blocked": self.unverified_writes_blocked,
        }

    def restore_state(self, snapshot: Mapping[str, Any]) -> None:
        """Atomically restore memory slots after a failed sleep safety-regression lock."""
        self._buckets = {int(sid): list(recs) for sid, recs in snapshot["buckets"].items()}
        self._by_concept = dict(snapshot["by_concept"])
        self._slot_decay = dict(snapshot["slot_decay"])
        self.current_cycle = float(snapshot["current_cycle"])
        self.writes_total = int(snapshot["writes_total"])
        self.unverified_writes_blocked = int(snapshot["unverified_writes_blocked"])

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
        enforce_epistemic_barrier: bool = False,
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
        self.enforce_epistemic_barrier = bool(enforce_epistemic_barrier)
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

    @staticmethod
    def _verify_write_barrier(
        *,
        origin: EpistemicOrigin | int,
        attestation: VerifierAttestation | None,
        verifier: object | None = None,
        attestation_key: bytes | None = None,
        expected_claim_id: bytes | None = None,
        context: str = "StreamingShardWriter.write",
    ) -> VerifierAttestation:
        require_local_verified_origin(origin, context=context)
        if attestation is None or not isinstance(attestation, VerifierAttestation):
            raise EpistemicViolationError(f"{context}: missing VerifierAttestation")
        if verifier is not None and hasattr(verifier, "verify_attestation"):
            ok = bool(
                verifier.verify_attestation(  # type: ignore[attr-defined]
                    attestation,
                    expected_claim_id=expected_claim_id,
                )
            )
        else:
            from . import verifier_loop

            ok = bool(
                verifier_loop.verify_attestation(
                    attestation,
                    key=attestation_key,
                    expected_claim_id=expected_claim_id,
                )
            )
        if not ok:
            raise EpistemicViolationError(f"{context}: VerifierAttestation failed verification")
        return attestation

    def write(
        self,
        concept_id: str,
        key_vec: np.ndarray,
        value_vec: np.ndarray,
        *,
        origin: EpistemicOrigin | int,
        attestation: VerifierAttestation | None,
        verifier: object | None = None,
        attestation_key: bytes | None = None,
        expected_claim_id: bytes | None = None,
        salience: float = 1.0,
        flags: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """Hard epistemic write barrier: accepts ONLY attested ``LOCAL_VERIFIED`` records."""
        verified = self._verify_write_barrier(
            origin=origin,
            attestation=attestation,
            verifier=verifier,
            attestation_key=attestation_key,
            expected_claim_id=expected_claim_id,
            context="StreamingShardWriter.write",
        )
        stamped_meta = dict(metadata) if metadata else {}
        stamped_meta["origin"] = int(EpistemicOrigin.LOCAL_VERIFIED)
        stamped_meta["proof_kind"] = int(verified.proof_kind)
        stamped_meta["verified_hlc"] = int(verified.verified_hlc)
        return self.write_record(
            concept_id,
            key_vec,
            value_vec,
            salience=salience,
            flags=flags,
            metadata=stamped_meta,
            _barrier_verified=True,
        )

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
        origin: EpistemicOrigin | int | None = None,
        attestation: VerifierAttestation | None = None,
        verifier: object | None = None,
        attestation_key: bytes | None = None,
        _barrier_verified: bool = False,
    ) -> int:
        """Append one already 5-in-1 packed ternary KV slot straight to disk."""
        if not _barrier_verified and (
            self.enforce_epistemic_barrier or origin is not None or attestation is not None
        ):
            self._verify_write_barrier(
                origin=EpistemicOrigin.QUARANTINED if origin is None else origin,
                attestation=attestation,
                verifier=verifier,
                attestation_key=attestation_key,
                context="StreamingShardWriter.write_packed_record",
            )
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
        origin: EpistemicOrigin | int | None = None,
        attestation: VerifierAttestation | None = None,
        verifier: object | None = None,
        attestation_key: bytes | None = None,
        _barrier_verified: bool = False,
    ) -> int:
        """Quantize ``(key_vec, value_vec)`` to 5-in-1 ternary and stream to disk in one pass."""
        if not _barrier_verified and (
            self.enforce_epistemic_barrier or origin is not None or attestation is not None
        ):
            self._verify_write_barrier(
                origin=EpistemicOrigin.QUARANTINED if origin is None else origin,
                attestation=attestation,
                verifier=verifier,
                attestation_key=attestation_key,
                context="StreamingShardWriter.write_record",
            )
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
            _barrier_verified=True,
        )

    def write_text_record(
        self,
        concept_id: str,
        key_text: str,
        value_text: str,
        *,
        salience: float = 1.0,
        metadata: dict[str, Any] | None = None,
        origin: EpistemicOrigin | int | None = None,
        attestation: VerifierAttestation | None = None,
        verifier: object | None = None,
        attestation_key: bytes | None = None,
    ) -> int:
        """One-pass deterministic text hashing -> 5-in-1 ternary pack -> disk stream."""
        k_vec = _hash_vec(key_text, self.key_dim, salt=b"sd-pkkey")
        v_vec = _hash_vec(value_text, self.value_dim, salt=b"sd-pkval")
        return self.write_record(
            concept_id,
            k_vec,
            v_vec,
            salience=salience,
            metadata=metadata,
            origin=origin,
            attestation=attestation,
            verifier=verifier,
            attestation_key=attestation_key,
        )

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
        if magic != MAGIC_SDMEM or version not in (SDMEM_VERSION_V1, SDMEM_VERSION_V2, SDMEM_VERSION_V3):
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


# ---------------------------------------------------------------------------
# SDMEM001 v4: Coordinate-Plate Compressed Memory ("坐标板块记忆")
# ---------------------------------------------------------------------------

_BYTE_BIPOLAR_TABLE: np.ndarray = (
    np.unpackbits(np.arange(256, dtype=np.uint8)[:, None], axis=1, bitorder="big").astype(np.float32) * 2.0 - 1.0
)  # (256, 8) float32 = 8 KB static ADC lookup basis
_FWHT_SIGN_CACHE: dict[tuple[int, bytes], np.ndarray] = {}

# Control lead bytes for reversible 2-byte per-plate token codes (spares \t=0x09, \n=0x0A, \r=0x0D)
_TOK_LEAD_BYTES: tuple[int, ...] = (*range(0x01, 0x09), *range(0x0E, 0x20))  # 26 leads * 256 = 6,656 2B codes
_TOK_MAX_SLOTS = len(_TOK_LEAD_BYTES) * 256
_TOK_LEAD_TO_SLOT: tuple[int, ...] = tuple(
    _TOK_LEAD_BYTES.index(b) if b in _TOK_LEAD_BYTES else -1 for b in range(256)
)
_TOK_ESC_BYTES: frozenset[int] = frozenset({0x00, *_TOK_LEAD_BYTES})


def _is_power_of_two(n: int) -> bool:
    return n >= 16 and (n & (n - 1)) == 0


def _fwht_signs(dim: int, seed_tag: bytes = b"sd-rabitq") -> np.ndarray:
    key = (dim, seed_tag)
    cached = _FWHT_SIGN_CACHE.get(key)
    if cached is not None:
        return cached
    out = np.empty(dim, dtype=np.float32)
    filled = 0
    blk = 0
    while filled < dim:
        digest = hashlib.blake2b(
            struct.pack("<II", dim, blk),
            digest_size=32,
            person=seed_tag[:16],
        ).digest()
        bits = np.unpackbits(np.frombuffer(digest, dtype=np.uint8))
        take = min(dim - filled, bits.size)
        out[filled : filled + take] = np.where(bits[:take] == 0, 1.0, -1.0)
        filled += take
        blk += 1
    _FWHT_SIGN_CACHE[key] = out
    return out


def _fwht_rotate(arr: np.ndarray, *, seed_tag: bytes = b"sd-rabitq") -> np.ndarray:
    """Exact orthogonal Randomized Walsh-Hadamard Transform ``H * diag(s) / sqrt(D)``."""
    x = np.asarray(arr, dtype=np.float32)
    is_1d = x.ndim == 1
    if is_1d:
        x = x[None, :]
    n_rows, dim = x.shape
    if not _is_power_of_two(dim):
        raise ValueError(f"RaBitQ vector_dim must be a power of 2 >= 16, got {dim}")
    y = x * _fwht_signs(dim, seed_tag)[None, :]
    h = 1
    while h < dim:
        view = y.reshape(n_rows, dim // (2 * h), 2, h)
        a = view[:, :, 0, :].copy()
        b = view[:, :, 1, :]
        view[:, :, 0, :] = a + b
        view[:, :, 1, :] = a - b
        h <<= 1
    y *= np.float32(1.0 / math.sqrt(dim))
    return y[0] if is_1d else y


def project_coord_16k_dense(
    text: str,
    dim: int = DEFAULT_V4_VECTOR_DIM,
    *,
    domain: str = "",
    salt: bytes = b"sd-v4key",
) -> np.ndarray:
    """Deterministic length-weighted unit projection aligned to the 16K canonical frame (zero regex)."""
    if not _is_power_of_two(dim):
        raise ValueError(f"vector_dim must be a power of 2 >= 16, got {dim}")
    toks = _tokenize_coord(text)
    vec = np.zeros(dim, dtype=np.float32)
    if domain:
        dtok = domain.strip().lower()
        if dtok:
            d_dig = hashlib.blake2b(f"dom:{dtok}".encode(), digest_size=16, person=salt).digest()
            s0, s1 = struct.unpack("<QQ", d_dig)
            st = s0 ^ 0xA0761D6478BD642F
            for k in range(12):
                st = (st * 6364136223846793005 + s1 + k) & 0xFFFFFFFFFFFFFFFF
                idx = int((st >> 16) % dim)
                vec[idx] += 0.65 if ((st >> 63) == 0) else -0.65
    if toks:
        counts = Counter(toks)
        for tok, cnt in counts.items():
            # Length-proportional sublinear TF weighting (pure math, zero word-table blocklist — R2)
            length_w = min(2.4, max(0.35, (len(tok) / 4.0) ** 1.25))
            tf_w = 1.0 + math.log1p(cnt - 1)
            w = float(length_w * tf_w)
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=16, person=salt).digest()
            s0, s1 = struct.unpack("<QQ", digest)
            st = s0 ^ 0x9E3779B97F4A7C15
            for k in range(8):
                st = (st * 6364136223846793005 + s1 + k) & 0xFFFFFFFFFFFFFFFF
                idx = int((st >> 16) % dim)
                vec[idx] += w if ((st >> 63) == 0) else -w
    nrm = float(np.linalg.norm(vec))
    return (vec / np.float32(nrm)).astype(np.float32) if nrm > 1e-8 else vec


def rabitq_encode_residuals(vectors: np.ndarray, centroid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Encode ``(N, D)`` float32 vectors as 1-bit RaBitQ residuals + 2 float32 correction scalars.

    Returns ``(bits_u8[N, D // 8], scalars_f32[N, 2])`` where ``scalars[:, 0] = ||x - c||_2``
    and ``scalars[:, 1] = <o_bar, R(o)>`` (exact unbiased inner-product correction factor).
    """
    vecs = np.asarray(vectors, dtype=np.float32)
    c = np.asarray(centroid, dtype=np.float32)
    if vecs.ndim != 2:
        raise ValueError("vectors must be 2D (N, D)")
    n_rows, dim = vecs.shape
    if n_rows == 0:
        return np.zeros((0, dim // 8), dtype=np.uint8), np.zeros((0, 2), dtype="<f4")
    resid = vecs - c[None, :]
    r_norms = np.linalg.norm(resid, axis=1).astype(np.float32)
    safe_norms = np.maximum(r_norms, np.float32(1e-8))
    unit_r = np.where((r_norms > 1e-8)[:, None], resid / safe_norms[:, None], np.float32(0.0))
    rot_r = _fwht_rotate(unit_r)
    bits_u8 = np.packbits((rot_r >= 0.0).astype(np.uint8), axis=1, bitorder="big")
    o_dot_obar = (np.abs(rot_r).sum(axis=1) / np.float32(math.sqrt(dim))).astype(np.float32)
    scalars = np.empty((n_rows, 2), dtype="<f4")
    scalars[:, 0] = r_norms
    scalars[:, 1] = o_dot_obar
    return bits_u8, scalars


def rabitq_score_batch(
    query_vec: np.ndarray,
    centroid: np.ndarray,
    bits_u8: np.ndarray,
    scalars_f32: np.ndarray,
) -> np.ndarray:
    """Fast 8-bit ADC lookup-table RaBitQ inner-product estimate over mmap-able bit slabs."""
    n_rows = int(bits_u8.shape[0])
    if n_rows == 0:
        return np.zeros(0, dtype=np.float32)
    q = np.asarray(query_vec, dtype=np.float32)
    dim = int(q.size)
    n_bytes = dim // 8
    base = np.float32(float(np.dot(centroid, q)))
    q_rot = _fwht_rotate(q) * np.float32(1.0 / math.sqrt(dim))
    lut = (q_rot.reshape(n_bytes, 8) @ _BYTE_BIPOLAR_TABLE.T).astype(np.float32, copy=False)  # (n_bytes, 256)
    col_idx = np.arange(n_bytes, dtype=np.intp)[None, :]
    dots = lut[col_idx, bits_u8].sum(axis=1, dtype=np.float32)
    r_norms = scalars_f32[:, 0].astype(np.float32, copy=False)
    corr = np.maximum(scalars_f32[:, 1].astype(np.float32, copy=False), np.float32(1e-6))
    est = base + r_norms * (dots / corr)
    return est.astype(np.float32, copy=False)


def _morton_gray_key(vals_4bit: Sequence[int]) -> int:
    """Interleave 8x 4-bit quantized coordinates into a 32-bit Morton Z-order Gray-code key."""
    z = 0
    for bit in range(4):
        for axis, v in enumerate(vals_4bit):
            if (v >> bit) & 1:
                z |= 1 << (bit * len(vals_4bit) + axis)
    # Gray-code inverse mapping places 1-bit neighbors adjacent (Hilbert-like locality)
    g = z
    shift = 1
    while shift < 32:
        g ^= g >> shift
        shift <<= 1
    return g


def compute_morton_lsh_order(
    vectors: np.ndarray,
    centroid: np.ndarray,
    *,
    tie_keys: Sequence[str] = (),
) -> list[int]:
    """Order indices within a Coordinate Plate by LSH-prefix + Morton-Gray residual locality."""
    n_rows = int(vectors.shape[0])
    if n_rows <= 1:
        return list(range(n_rows))
    resid = vectors - centroid[None, :]
    rot = _fwht_rotate(resid)
    variances = np.var(rot, axis=0)
    top_axes = np.argsort(-variances)[: min(8, rot.shape[1])]
    sub = rot[:, top_axes]
    lo = sub.min(axis=0)
    span = np.maximum(sub.max(axis=0) - lo, np.float32(1e-6))
    q4 = np.clip(np.floor(((sub - lo) / span) * 15.999), 0, 15).astype(np.int32)
    lsh_axes = top_axes[: min(16, top_axes.size)]
    lsh_signs = (rot[:, lsh_axes] >= 0.0).astype(np.int32)

    keys: list[tuple[int, int, str, int]] = []
    for i in range(n_rows):
        lsh_bits = 0
        for b in range(lsh_signs.shape[1]):
            lsh_bits = (lsh_bits << 1) | int(lsh_signs[i, b])
        m_key = _morton_gray_key(q4[i].tolist())
        tk = tie_keys[i] if i < len(tie_keys) else ""
        keys.append((lsh_bits, m_key, tk, i))
    keys.sort()
    return [item[3] for item in keys]


def _partition_spherical_kmeans(
    vectors: np.ndarray,
    num_plates: int,
    *,
    max_iters: int = 8,
    seed: int = 261012,
) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic spherical k-means Voronoi partitioning into ``num_plates`` semantic plates."""
    n_rows, dim = vectors.shape
    p = max(1, int(num_plates))
    centroids = np.zeros((p, dim), dtype=np.float32)
    if n_rows == 0:
        return centroids, np.zeros(0, dtype=np.int32)
    active_p = min(p, n_rows)
    rng = np.random.default_rng(seed)

    # Furthest-first deterministic seeding on up to 4096 sampled rows for O(N) build speed
    sample_idx = np.arange(n_rows) if n_rows <= 4096 else rng.choice(n_rows, size=4096, replace=False)
    sample = vectors[sample_idx]
    chosen = [0]
    min_sim = sample @ sample[0]
    for _ in range(1, active_p):
        nxt = int(np.argmin(min_sim))
        chosen.append(nxt)
        sim_new = sample @ sample[nxt]
        min_sim = np.maximum(min_sim, sim_new)
    active_c = sample[chosen].astype(np.float32, copy=True)

    assign = np.zeros(n_rows, dtype=np.int32)
    chunk = 4096
    for _it in range(max_iters):
        changed = False
        new_sums = np.zeros_like(active_c)
        counts = np.zeros(active_p, dtype=np.int32)
        for s in range(0, n_rows, chunk):
            e = min(n_rows, s + chunk)
            blk = vectors[s:e]
            sims = blk @ active_c.T
            best = np.argmax(sims, axis=1).astype(np.int32)
            if not np.array_equal(best, assign[s:e]):
                changed = True
                assign[s:e] = best
            np.add.at(new_sums, best, blk)
            np.add.at(counts, best, 1)
        for pid in range(active_p):
            if counts[pid] > 0:
                nrm = float(np.linalg.norm(new_sums[pid]))
                if nrm > 1e-8:
                    active_c[pid] = new_sums[pid] / np.float32(nrm)
        if not changed:
            break

    # Final exact Voronoi assignment so every record lives in its #1 nearest centroid plate
    for s in range(0, n_rows, chunk):
        e = min(n_rows, s + chunk)
        assign[s:e] = np.argmax(vectors[s:e] @ active_c.T, axis=1).astype(np.int32)

    centroids[:active_p] = active_c
    return centroids, assign


# --- Compact ULEB128 varints & bitmaps for HDT triples ---


def _put_uvarint(buf: bytearray, val: int) -> None:
    v = int(val)
    if v < 0:
        raise ValueError(f"negative uvarint: {v}")
    while v >= 0x80:
        buf.append((v & 0x7F) | 0x80)
        v >>= 7
    buf.append(v)


def _get_uvarint(data: bytes | memoryview | mmap.mmap, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    while True:
        b = data[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if b < 0x80:
            return val, pos
        shift += 7


def _set_bit(bitmap: bytearray, idx: int) -> None:
    bitmap[idx >> 3] |= 1 << (idx & 7)


def _get_bit(data: bytes | memoryview | mmap.mmap, base: int, idx: int) -> int:
    return (data[base + (idx >> 3)] >> (idx & 7)) & 1


def _lcp_len(a: bytes, b: bytes) -> int:
    lim = min(len(a), len(b))
    i = 0
    while i < lim and a[i] == b[i]:
        i += 1
    return i


def _encode_front_coded_dict(sorted_terms: Sequence[str], block_size: int = _HDT_DICT_BLOCK) -> tuple[bytes, bytes]:
    offsets = array("I")
    blob = bytearray()
    prev = b""
    for idx, term in enumerate(sorted_terms):
        raw = term.encode("utf-8")
        if (idx % block_size) == 0:
            offsets.append(len(blob))
            lcp = 0
        else:
            lcp = _lcp_len(prev, raw)
        suf = raw[lcp:]
        _put_uvarint(blob, lcp)
        _put_uvarint(blob, len(suf))
        blob.extend(suf)
        prev = raw
    if struct.pack("<I", 1) != array("I", [1]).tobytes():  # pragma: no cover - big-endian guard
        offsets.byteswap()
    return offsets.tobytes(), bytes(blob)


def encode_hdt_section(triples: Sequence[tuple[str, str, str]]) -> tuple[bytes, int, int]:
    """Encode ``(S, P, O)`` string triples into a directly mmap-queryable HDT BitmapTriples blob.

    Returns ``(hdt_bytes, unique_triple_count, raw_ntriples_bytes)``.
    """
    if not triples:
        return b"", 0, 0
    norm_set: set[tuple[str, str, str]] = set()
    for s, p, o in triples:
        ss, pp, oo = str(s).strip(), str(p).strip(), str(o).strip()
        if ss and pp and oo:
            norm_set.add((ss, pp, oo))
    if not norm_set:
        return b"", 0, 0

    raw_bytes = sum(len(s.encode("utf-8")) + len(p.encode("utf-8")) + len(o.encode("utf-8")) + 11 for s, p, o in norm_set)
    entities = sorted({s for s, _, _ in norm_set} | {o for _, _, o in norm_set})
    predicates = sorted({p for _, p, _ in norm_set})
    e_to_id = {e: i for i, e in enumerate(entities)}
    p_to_id = {p: i for i, p in enumerate(predicates)}

    id_triples = sorted((e_to_id[s], p_to_id[p], e_to_id[o]) for s, p, o in norm_set)
    n_triples = len(id_triples)

    ent_off_b, ent_data_b = _encode_front_coded_dict(entities, _HDT_DICT_BLOCK)
    pred_off_b, pred_data_b = _encode_front_coded_dict(predicates, _HDT_DICT_BLOCK)

    # Group sorted (s_id, p_id, o_id) into BitmapTriples adjacency arrays
    subj_deltas = bytearray()
    subj_ckpts = bytearray()
    sp_bytes = bytearray()
    so_bytes = bytearray()
    bp_bits: list[int] = []
    bo_bits: list[int] = []

    active_s_count = 0
    sp_count = 0
    so_count = 0
    prev_s = 0

    i = 0
    while i < n_triples:
        s_id = id_triples[i][0]
        if (active_s_count % _HDT_SUBJ_BLOCK) == 0:
            subj_ckpts.extend(_HDT_SUBJ_CKPT_STRUCT.pack(s_id, sp_count, so_count, len(sp_bytes), len(so_bytes)))
            _put_uvarint(subj_deltas, 0)
        else:
            _put_uvarint(subj_deltas, s_id - prev_s)
        prev_s = s_id
        active_s_count += 1

        j = i
        while j < n_triples and id_triples[j][0] == s_id:
            j += 1
        # Process predicate runs inside subject s_id
        prev_p = 0
        first_p = True
        k = i
        while k < j:
            p_id = id_triples[k][1]
            _put_uvarint(sp_bytes, p_id if first_p else (p_id - prev_p))
            first_p = False
            prev_p = p_id
            m = k
            while m < j and id_triples[m][1] == p_id:
                m += 1
            bp_bits.append(1 if m == j else 0)
            sp_count += 1
            prev_o = 0
            for idx_o in range(k, m):
                o_id = id_triples[idx_o][2]
                _put_uvarint(so_bytes, o_id if idx_o == k else (o_id - prev_o))
                prev_o = o_id
                bo_bits.append(1 if idx_o == (m - 1) else 0)
                so_count += 1
            k = m
        i = j

    bp_bmp = bytearray((len(bp_bits) + 7) // 8)
    for idx_b, bit in enumerate(bp_bits):
        if bit:
            _set_bit(bp_bmp, idx_b)
    bo_bmp = bytearray((len(bo_bits) + 7) // 8)
    for idx_b, bit in enumerate(bo_bits):
        if bit:
            _set_bit(bo_bmp, idx_b)

    # Concatenate with exact section offsets
    cur = _HDT_HDR_STRUCT.size
    off_ent_off = cur
    cur += len(ent_off_b)
    off_ent_data = cur
    cur += len(ent_data_b)
    off_pred_off = cur
    cur += len(pred_off_b)
    off_pred_data = cur
    cur += len(pred_data_b)
    off_subj_ckpt = cur
    cur += len(subj_ckpts)
    off_subj_del = cur
    cur += len(subj_deltas)
    off_adj = cur
    # Inside adj pack: <IIII lengths for (sp_bytes, bp_bmp, so_bytes, bo_bmp)
    adj_hdr = struct.pack("<IIII", len(sp_bytes), len(bp_bmp), len(so_bytes), len(bo_bmp))

    hdr = _HDT_HDR_STRUCT.pack(
        _HDT_MAGIC,
        len(entities),
        len(predicates),
        n_triples,
        _HDT_DICT_BLOCK,
        active_s_count,
        sp_count,
        off_ent_off,
        off_ent_data,
        off_pred_off,
        off_pred_data,
        off_subj_ckpt,
        off_subj_del,
        off_adj,
    )
    out = b"".join(
        (
            hdr,
            ent_off_b,
            ent_data_b,
            pred_off_b,
            pred_data_b,
            bytes(subj_ckpts),
            bytes(subj_deltas),
            adj_hdr,
            bytes(sp_bytes),
            bytes(bp_bmp),
            bytes(so_bytes),
            bytes(bo_bmp),
        )
    )
    return out, n_triples, raw_bytes


class MmapHDTIndex:
    """Zero-decompression reader over an ``HDT1`` front-coded dictionary + BitmapTriples section."""

    def __init__(self, buf: bytes | memoryview | mmap.mmap, base_offset: int = 0, length: int = 0) -> None:
        self._buf = buf
        self._base = int(base_offset)
        self._len = int(length) if length else (len(buf) - self._base)
        if self._len < _HDT_HDR_STRUCT.size:
            self.n_entities = 0
            self.n_predicates = 0
            self.n_triples = 0
            self.active_subjects = 0
            self.sp_count = 0
            return
        (
            magic,
            n_ent,
            n_pred,
            n_trip,
            blk_sz,
            act_s,
            sp_cnt,
            off_eo,
            off_ed,
            off_po,
            off_pd,
            off_sc,
            off_sd,
            off_adj,
        ) = _HDT_HDR_STRUCT.unpack_from(buf, self._base)
        if magic != _HDT_MAGIC:
            raise ValueError(f"Invalid HDT section magic: {magic!r}")
        self.n_entities = int(n_ent)
        self.n_predicates = int(n_pred)
        self.n_triples = int(n_trip)
        self._blk_sz = max(1, int(blk_sz))
        self.active_subjects = int(act_s)
        self.sp_count = int(sp_cnt)
        self._off_eo = self._base + int(off_eo)
        self._off_ed = self._base + int(off_ed)
        self._off_po = self._base + int(off_po)
        self._off_pd = self._base + int(off_pd)
        self._off_sc = self._base + int(off_sc)
        self._off_sd = self._base + int(off_sd)
        adj_base = self._base + int(off_adj)
        sp_len, bp_len, so_len, _bo_len = struct.unpack_from("<IIII", buf, adj_base)
        self._off_sp = adj_base + 16
        self._off_bp = self._off_sp + int(sp_len)
        self._off_so = self._off_bp + int(bp_len)
        self._off_bo = self._off_so + int(so_len)
        self._n_ckpts = (self.active_subjects + _HDT_SUBJ_BLOCK - 1) // _HDT_SUBJ_BLOCK

    def _dict_get(self, off_table: int, data_base: int, count: int, idx: int) -> str:
        if idx < 0 or idx >= count:
            raise IndexError(idx)
        blk = idx // self._blk_sz
        rem = idx % self._blk_sz
        (rel,) = struct.unpack_from("<I", self._buf, off_table + blk * 4)
        pos = data_base + int(rel)
        cur = b""
        for _ in range(rem + 1):
            lcp, pos = _get_uvarint(self._buf, pos)
            slen, pos = _get_uvarint(self._buf, pos)
            suf = bytes(self._buf[pos : pos + slen])
            pos += slen
            cur = cur[:lcp] + suf
        return cur.decode("utf-8")

    def _dict_lookup(self, off_table: int, data_base: int, count: int, term: str) -> int | None:
        if count <= 0:
            return None
        target = term.encode("utf-8")
        n_blks = (count + self._blk_sz - 1) // self._blk_sz
        lo, hi = 0, n_blks - 1
        blk_found = 0
        while lo <= hi:
            mid = (lo + hi) >> 1
            (rel,) = struct.unpack_from("<I", self._buf, off_table + mid * 4)
            pos = data_base + int(rel)
            _lcp, pos = _get_uvarint(self._buf, pos)
            slen, pos = _get_uvarint(self._buf, pos)
            head = bytes(self._buf[pos : pos + slen])
            if head == target:
                return mid * self._blk_sz
            if head < target:
                blk_found = mid
                lo = mid + 1
            else:
                hi = mid - 1
        # Linear scan inside single front-coded restart block (<= 16 entries)
        start_id = blk_found * self._blk_sz
        end_id = min(count, start_id + self._blk_sz)
        (rel,) = struct.unpack_from("<I", self._buf, off_table + blk_found * 4)
        pos = data_base + int(rel)
        cur = b""
        for eid in range(start_id, end_id):
            lcp, pos = _get_uvarint(self._buf, pos)
            slen, pos = _get_uvarint(self._buf, pos)
            suf = bytes(self._buf[pos : pos + slen])
            pos += slen
            cur = cur[:lcp] + suf
            if cur == target:
                return eid
            if cur > target:
                return None
        return None

    def get_entity(self, eid: int) -> str:
        return self._dict_get(self._off_eo, self._off_ed, self.n_entities, eid)

    def lookup_entity_id(self, term: str) -> int | None:
        return self._dict_lookup(self._off_eo, self._off_ed, self.n_entities, term)

    def get_predicate(self, pid: int) -> str:
        return self._dict_get(self._off_po, self._off_pd, self.n_predicates, pid)

    def lookup_predicate_id(self, pred: str) -> int | None:
        return self._dict_lookup(self._off_po, self._off_pd, self.n_predicates, pred)

    def _scan_subject_block(
        self,
        ckpt_idx: int,
        target_sid: int | None,
        target_pid: int | None,
        target_oid: int | None,
        out: list[tuple[str, str, str]],
        limit: int,
    ) -> None:
        s_start, sp_idx, so_idx, sp_rel, so_rel = _HDT_SUBJ_CKPT_STRUCT.unpack_from(
            self._buf, self._off_sc + ckpt_idx * _HDT_SUBJ_CKPT_STRUCT.size
        )
        # Advance subj_deltas pointer to ckpt_idx * _HDT_SUBJ_BLOCK
        sd_pos = self._off_sd
        start_a = ckpt_idx * _HDT_SUBJ_BLOCK
        for _ in range(start_a):
            _, sd_pos = _get_uvarint(self._buf, sd_pos)
        end_a = min(self.active_subjects, start_a + _HDT_SUBJ_BLOCK)
        sp_pos = self._off_sp + int(sp_rel)
        so_pos = self._off_so + int(so_rel)
        cur_s = int(s_start)

        for a_idx in range(start_a, end_a):
            delta_s, sd_pos = _get_uvarint(self._buf, sd_pos)
            if a_idx > start_a:
                cur_s += delta_s
            if target_sid is not None and cur_s > target_sid:
                return
            match_s = target_sid is None or cur_s == target_sid
            s_str = self.get_entity(cur_s) if match_s else ""

            cur_p = 0
            first_p = True
            while True:
                dp, sp_pos = _get_uvarint(self._buf, sp_pos)
                cur_p = dp if first_p else (cur_p + dp)
                first_p = False
                last_p = _get_bit(self._buf, self._off_bp, sp_idx)
                sp_idx += 1
                match_p = match_s and (target_pid is None or cur_p == target_pid)
                p_str = self.get_predicate(cur_p) if match_p else ""

                cur_o = 0
                first_o = True
                while True:
                    do, so_pos = _get_uvarint(self._buf, so_pos)
                    cur_o = do if first_o else (cur_o + do)
                    first_o = False
                    last_o = _get_bit(self._buf, self._off_bo, so_idx)
                    so_idx += 1
                    if match_p and (target_oid is None or cur_o == target_oid):
                        out.append((s_str, p_str, self.get_entity(cur_o)))
                        if len(out) >= limit:
                            return
                    if last_o:
                        break
                if last_p:
                    break
            if target_sid is not None and cur_s == target_sid:
                return

    def query_spo(
        self,
        subject: str | None = None,
        predicate: str | None = None,
        obj: str | None = None,
        *,
        limit: int = 32,
    ) -> list[tuple[str, str, str]]:
        """Query ``(S, P, O)`` directly in compressed HDT space with zero prose decompression."""
        if self.n_triples <= 0 or limit <= 0:
            return []
        sid: int | None = None
        pid: int | None = None
        oid: int | None = None
        if subject is not None:
            sid = self.lookup_entity_id(subject)
            if sid is None:
                return []
        if predicate is not None:
            pid = self.lookup_predicate_id(predicate)
            if pid is None:
                return []
        if obj is not None:
            oid = self.lookup_entity_id(obj)
            if oid is None:
                return []

        out: list[tuple[str, str, str]] = []
        if sid is not None:
            lo, hi = 0, self._n_ckpts - 1
            chosen = 0
            while lo <= hi:
                mid = (lo + hi) >> 1
                (c_sid,) = struct.unpack_from("<I", self._buf, self._off_sc + mid * _HDT_SUBJ_CKPT_STRUCT.size)
                if c_sid <= sid:
                    chosen = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            self._scan_subject_block(chosen, sid, pid, oid, out, limit)
            return out

        for ck in range(self._n_ckpts):
            self._scan_subject_block(ck, None, pid, oid, out, limit)
            if len(out) >= limit:
                break
        return out

    def multi_hop(
        self,
        seed_entities: Sequence[str],
        *,
        max_hops: int = 2,
        limit: int = 24,
    ) -> list[tuple[str, str, str]]:
        """Compressed-space multi-hop neighborhood expansion for HippoRAG."""
        visited: set[str] = set()
        frontier = [s for s in seed_entities if s]
        edges: list[tuple[str, str, str]] = []
        seen_e: set[tuple[str, str, str]] = set()
        for _hop in range(max(1, int(max_hops))):
            nxt: list[str] = []
            for ent in frontier:
                if ent in visited:
                    continue
                visited.add(ent)
                for tr in self.query_spo(subject=ent, limit=max(1, limit - len(edges))):
                    if tr not in seen_e:
                        seen_e.add(tr)
                        edges.append(tr)
                        if tr[2] not in visited:
                            nxt.append(tr[2])
                    if len(edges) >= limit:
                        return edges
            frontier = nxt
            if not frontier:
                break
        return edges


# --- Lossless per-plate frequency-ordered token & phrase transform (zero regex, R2) ---


def _split_lossless_tokens(data: bytes) -> list[bytes]:
    """Deterministically split bytes into lossless tokens (`b''.join(out) == data`, zero regex)."""
    n = len(data)
    out: list[bytes] = []
    i = 0
    while i < n:
        b = data[i]
        # ASCII word/identifier/number run
        if (65 <= b <= 90) or (97 <= b <= 122) or (48 <= b <= 57) or b == 95:
            j = i + 1
            while j < n:
                c = data[j]
                if (65 <= c <= 90) or (97 <= c <= 122) or (48 <= c <= 57) or c == 95:
                    j += 1
                else:
                    break
            out.append(data[i:j])
            i = j
        # ASCII horizontal whitespace run
        elif b == 32 or b == 9:
            j = i + 1
            while j < n and (data[j] == 32 or data[j] == 9):
                j += 1
            out.append(data[i:j])
            i = j
        # Multi-byte UTF-8 sequence (keep complete codepoint intact)
        elif b >= 0xC0:
            if b >= 0xF0:
                step = 4
            elif b >= 0xE0:
                step = 3
            else:
                step = 2
            j = min(n, i + step)
            out.append(data[i:j])
            i = j
        else:
            # Single ASCII byte / punctuation / control byte
            out.append(data[i : i + 1])
            i += 1
    return out


def _escape_raw_bytes(chunk: bytes, out: bytearray) -> None:
    start = 0
    n = len(chunk)
    for i in range(n):
        b = chunk[i]
        if b in _TOK_ESC_BYTES:
            if i > start:
                out.extend(chunk[start:i])
            out.append(0x00)
            out.append(b)
            start = i + 1
    if start < n:
        out.extend(chunk[start:])


def _train_plate_token_table(
    raw_records: Sequence[bytes],
    *,
    max_tokens: int = _TOK_MAX_SLOTS,
    max_table_bytes: int = DEFAULT_V4_DICT_BYTES,
) -> tuple[list[bytes], dict[bytes, bytes]]:
    """Train a frequency-ordered per-plate token + multi-token phrase table ranked by net byte savings."""
    if not raw_records:
        return [], {}
    total_raw = sum(len(r) for r in raw_records)
    budget = min(int(max_table_bytes), max(512, total_raw // 4))
    counts: Counter[bytes] = Counter()
    # Sample evenly if plate is very large to stay fast & bounded-RAM
    step = max(1, len(raw_records) // 2048)
    for rec in raw_records[::step]:
        toks = _split_lossless_tokens(rec)
        nt = len(toks)
        for i in range(nt):
            t1 = toks[i]
            if len(t1) >= 3:
                counts[t1] += 1
            if i + 1 < nt:
                t2 = t1 + toks[i + 1]
                if 4 <= len(t2) <= 48:
                    counts[t2] += 1
            if i + 2 < nt:
                t3 = t1 + toks[i + 1] + toks[i + 2]
                if 6 <= len(t3) <= 64:
                    counts[t3] += 1

    scale = float(step)
    scored: list[tuple[float, int, bytes]] = []
    for tok, cnt in counts.items():
        if cnt < 2:
            continue
        est_cnt = cnt * scale
        saving = (len(tok) - 2) * est_cnt - (len(tok) + 2)
        if saving > 8.0:
            scored.append((saving, len(tok), tok))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))

    table: list[bytes] = []
    used = 0
    cap = min(int(max_tokens), _TOK_MAX_SLOTS)
    for _sav, tlen, tok in scored:
        if len(table) >= cap:
            break
        if used + tlen + 2 > budget:
            continue
        table.append(tok)
        used += tlen + 2

    tok_to_code: dict[bytes, bytes] = {}
    for rank, tok in enumerate(table):
        lead = _TOK_LEAD_BYTES[rank >> 8]
        tok_to_code[tok] = bytes((lead, rank & 0xFF))
    return table, tok_to_code


def _encode_with_token_table(raw: bytes, tok_to_code: Mapping[bytes, bytes]) -> bytes:
    out = bytearray()
    if not tok_to_code:
        _escape_raw_bytes(raw, out)
        return bytes(out)
    toks = _split_lossless_tokens(raw)
    nt = len(toks)
    i = 0
    while i < nt:
        if i + 2 < nt:
            c3 = tok_to_code.get(toks[i] + toks[i + 1] + toks[i + 2])
            if c3 is not None:
                out.extend(c3)
                i += 3
                continue
        if i + 1 < nt:
            c2 = tok_to_code.get(toks[i] + toks[i + 1])
            if c2 is not None:
                out.extend(c2)
                i += 2
                continue
        t1 = toks[i]
        c1 = tok_to_code.get(t1)
        if c1 is not None:
            out.extend(c1)
        else:
            _escape_raw_bytes(t1, out)
        i += 1
    return bytes(out)


def _decode_with_token_table(encoded: bytes | memoryview, table: Sequence[bytes]) -> bytes:
    n = len(encoded)
    out = bytearray()
    lead_map = _TOK_LEAD_TO_SLOT
    i = 0
    lit_start = 0
    while i < n:
        b = encoded[i]
        if b == 0x00:
            if i > lit_start:
                out.extend(encoded[lit_start:i])
            if i + 1 >= n:
                raise ValueError("Truncated escape byte in SDMEM001 v4 token stream")
            out.append(encoded[i + 1])
            i += 2
            lit_start = i
        else:
            slot = lead_map[b]
            if slot >= 0:
                if i > lit_start:
                    out.extend(encoded[lit_start:i])
                if i + 1 >= n:
                    raise ValueError("Truncated token code in SDMEM001 v4 token stream")
                idx = (slot << 8) | encoded[i + 1]
                out.extend(table[idx])
                i += 2
                lit_start = i
            else:
                i += 1
    if lit_start < n:
        out.extend(encoded[lit_start:])
    return bytes(out)


def _pack_token_table(table: Sequence[bytes]) -> bytes:
    if not table:
        return b""
    raw = bytearray()
    _put_uvarint(raw, len(table))
    for tok in table:
        _put_uvarint(raw, len(tok))
        raw.extend(tok)
    return zlib.compress(bytes(raw), level=9)


def _unpack_token_table(blob: bytes) -> list[bytes]:
    if not blob:
        return []
    raw = zlib.decompress(blob)
    count, pos = _get_uvarint(raw, 0)
    out: list[bytes] = []
    for _ in range(count):
        tlen, pos = _get_uvarint(raw, pos)
        out.append(raw[pos : pos + tlen])
        pos += tlen
    return out


def _resolve_v4_codec(codec: str) -> int:
    name = (codec or "auto").strip().lower()
    if name == "auto":
        return V4_CODEC_ZSTD_DICT if _zstd is not None else V4_CODEC_LZMA_DICT
    if name in ("zstd", "zstd-dict"):
        return V4_CODEC_ZSTD_DICT if _zstd is not None else V4_CODEC_LZMA_DICT
    if name in ("lzma", "lzma-dict"):
        return V4_CODEC_LZMA_DICT
    if name in ("zlib", "zlib-dict"):
        return V4_CODEC_ZLIB_DICT
    raise ValueError(f"Unsupported SDMEM001 v4 codec: {codec!r}")


def _train_plate_comp_dict(
    encoded_records: Sequence[bytes],
    codec_id: int,
    *,
    max_bytes: int = DEFAULT_V4_DICT_BYTES,
) -> bytes:
    """Train a per-plate compression dictionary (up to 64 KB) matched to the active codec."""
    if not encoded_records:
        return b""
    total_enc = sum(len(r) for r in encoded_records)
    # Only spend dictionary bytes when amortized over multiple frames
    if codec_id == V4_CODEC_LZMA_DICT:
        # In stdlib LZMA2 (no preset_dict option), per-plate frequency-ordered token/phrase table
        # already serves as the up-to-64KB cross-frame dictionary; keep raw dict compact.
        return b""
    target = min(int(max_bytes), max(0, total_enc // 6))
    if target < 512:
        return b""
    if codec_id == V4_CODEC_ZSTD_DICT and _zstd is not None:  # pragma: no cover - optional zstd
        samples = [r for r in encoded_records if len(r) >= 16][:2048]
        if len(samples) >= 8 and sum(len(s) for s in samples) >= 4096:
            try:
                return _zstd.train_dictionary(max(1024, target), samples).as_bytes()
            except Exception:
                return b""
        return b""
    # ZLIB trailing 32 KB sliding-window dictionary: sample representative records evenly,
    # placing the highest-frequency snippets at the very end of the 32 KB window.
    cap = min(32768, target)
    chunks: list[bytes] = []
    acc = 0
    step = max(1, len(encoded_records) // 256)
    for rec in encoded_records[::step]:
        piece = rec[:256]
        if acc + len(piece) > cap:
            break
        chunks.append(piece)
        acc += len(piece)
    return b"".join(chunks)[-cap:]


def _compress_v4_frame(raw_frame: bytes, codec_id: int, comp_dict: bytes) -> bytes:
    if codec_id == V4_CODEC_ZSTD_DICT and _zstd is not None:  # pragma: no cover - optional zstd
        if comp_dict:
            cctx = _zstd.ZstdCompressor(level=9, dict_data=_zstd.ZstdCompressionDict(comp_dict))
        else:
            cctx = _zstd.ZstdCompressor(level=9)
        return cctx.compress(raw_frame)
    if codec_id == V4_CODEC_LZMA_DICT:
        return lzma.compress(
            raw_frame,
            format=lzma.FORMAT_RAW,
            filters=[{"id": lzma.FILTER_LZMA2, "preset": 3, "dict_size": 1 << 18}],
        )
    if comp_dict:
        co = zlib.compressobj(9, zlib.DEFLATED, 15, 8, zlib.Z_DEFAULT_STRATEGY, comp_dict[-32768:])
        return co.compress(raw_frame) + co.flush()
    return zlib.compress(raw_frame, level=9)


def _decompress_v4_frame(comp_frame: bytes, codec_id: int, comp_dict: bytes) -> bytes:
    if codec_id == V4_CODEC_ZSTD_DICT:  # pragma: no cover - optional zstd
        if _zstd is None:
            raise RuntimeError("zstandard is required to decompress a zstd-dict SDMEM001 v4 plate")
        if comp_dict:
            dctx = _zstd.ZstdDecompressor(dict_data=_zstd.ZstdCompressionDict(comp_dict))
        else:
            dctx = _zstd.ZstdDecompressor()
        return dctx.decompress(comp_frame)
    if codec_id == V4_CODEC_LZMA_DICT:
        return lzma.decompress(
            comp_frame,
            format=lzma.FORMAT_RAW,
            filters=[{"id": lzma.FILTER_LZMA2, "preset": 3, "dict_size": 1 << 18}],
        )
    if comp_dict:
        do = zlib.decompressobj(15, comp_dict[-32768:])
        return do.decompress(comp_frame) + do.flush()
    return zlib.decompress(comp_frame)


@dataclass(frozen=True)
class PlateRecord:
    """Single incoming record compiled into an ``SDMEM001`` v4 Coordinate Plate."""

    concept_id: str
    text: str
    payload: bytes | str | Mapping[str, Any]
    domain: str = ""
    triples: tuple[tuple[str, str, str], ...] = ()
    vector: np.ndarray | None = None
    salience: float = 1.0

    def payload_bytes(self) -> bytes:
        if isinstance(self.payload, (bytes, bytearray, memoryview)):
            return bytes(self.payload)
        if isinstance(self.payload, str):
            return self.payload.encode("utf-8")
        return json.dumps(dict(self.payload), ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )


@dataclass(frozen=True)
class PlateManifestEntry:
    """Verified manifest metadata for one ``SDMEM001`` v4 Coordinate Plate file."""

    plate_id: int
    filename: str
    sha256: str
    disk_bytes: int
    record_count: int
    frame_count: int
    vector_dim: int
    raw_payload_bytes: int
    compressed_payload_bytes: int
    raw_vector_bytes: int
    compressed_vector_bytes: int
    hdt_triple_count: int
    hdt_raw_bytes: int
    hdt_compressed_bytes: int
    codec: str
    domain_hint: str = ""
    hot_mount: bool = False

    @property
    def payload_ratio(self) -> float:
        return round(self.raw_payload_bytes / max(1, self.compressed_payload_bytes), 3)

    @property
    def vector_ratio(self) -> float:
        return round(self.raw_vector_bytes / max(1, self.compressed_vector_bytes), 3)

    @property
    def hdt_ratio(self) -> float:
        return round(self.hdt_raw_bytes / max(1, self.hdt_compressed_bytes), 3) if self.hdt_raw_bytes else 0.0

    @property
    def total_raw_bytes(self) -> int:
        return self.raw_payload_bytes + self.raw_vector_bytes + self.hdt_raw_bytes

    @property
    def total_ratio(self) -> float:
        return round(self.total_raw_bytes / max(1, self.disk_bytes), 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plate_id": self.plate_id,
            "filename": self.filename,
            "sha256": self.sha256,
            "disk_bytes": self.disk_bytes,
            "record_count": self.record_count,
            "frame_count": self.frame_count,
            "vector_dim": self.vector_dim,
            "raw_payload_bytes": self.raw_payload_bytes,
            "compressed_payload_bytes": self.compressed_payload_bytes,
            "raw_vector_bytes": self.raw_vector_bytes,
            "compressed_vector_bytes": self.compressed_vector_bytes,
            "hdt_triple_count": self.hdt_triple_count,
            "hdt_raw_bytes": self.hdt_raw_bytes,
            "hdt_compressed_bytes": self.hdt_compressed_bytes,
            "codec": self.codec,
            "domain_hint": self.domain_hint,
            "hot_mount": self.hot_mount,
            "payload_ratio": self.payload_ratio,
            "vector_ratio": self.vector_ratio,
            "hdt_ratio": self.hdt_ratio,
            "total_ratio": self.total_ratio,
        }


class CoordinatePlateWriter:
    """Atomic writer for one ``SDMEM001`` v4 Coordinate Plate (RaBitQ + HDT + 64 KB dict frames)."""

    @staticmethod
    def write_plate(
        path: str | Path,
        records: Sequence[PlateRecord],
        *,
        plate_id: int = 0,
        vector_dim: int = DEFAULT_V4_VECTOR_DIM,
        centroid: np.ndarray | None = None,
        codec: str = "auto",
        frame_bytes: int = DEFAULT_V4_FRAME_BYTES,
        dict_bytes: int = DEFAULT_V4_DICT_BYTES,
        domain_hint: str = "",
        hot_mount: bool = False,
        reorder_locality: bool = True,
    ) -> PlateManifestEntry:
        if not _is_power_of_two(vector_dim):
            raise ValueError(f"vector_dim must be a power of 2 >= 16, got {vector_dim}")
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")

        codec_id = _resolve_v4_codec(codec)
        n_recs = len(records)
        if n_recs > 0:
            vecs = np.empty((n_recs, vector_dim), dtype=np.float32)
            for i, rec in enumerate(records):
                if rec.vector is not None:
                    v = np.asarray(rec.vector, dtype=np.float32).ravel()
                    if v.size != vector_dim:
                        raise ValueError(f"Record vector dim {v.size} != plate vector_dim {vector_dim}")
                    nrm = float(np.linalg.norm(v))
                    vecs[i] = (v / np.float32(nrm)) if nrm > 1e-8 else v
                else:
                    vecs[i] = project_coord_16k_dense(rec.text, dim=vector_dim, domain=rec.domain)
            if centroid is None:
                mean_v = vecs.mean(axis=0, dtype=np.float64).astype(np.float32)
                cn = float(np.linalg.norm(mean_v))
                cent = (mean_v / np.float32(cn)) if cn > 1e-8 else mean_v
            else:
                cent = np.asarray(centroid, dtype=np.float32).ravel()
        else:
            vecs = np.zeros((0, vector_dim), dtype=np.float32)
            cent = (
                np.asarray(centroid, dtype=np.float32).ravel()
                if centroid is not None
                else np.zeros(vector_dim, dtype=np.float32)
            )

        # In-plate locality reordering (LSH prefix + Morton Z-order Gray code) BEFORE compression
        if reorder_locality and n_recs > 1:
            order = compute_morton_lsh_order(
                vecs,
                cent,
                tie_keys=[f"{r.domain}:{r.concept_id}" for r in records],
            )
            ordered_recs = [records[i] for i in order]
            vecs = vecs[order]
        else:
            ordered_recs = list(records)

        if not domain_hint and ordered_recs:
            dom_cnt = Counter(r.domain for r in ordered_recs if r.domain)
            if dom_cnt:
                domain_hint = dom_cnt.most_common(1)[0][0]

        # Layer 1: Vector Layer (plate centroid + 1-bit RaBitQ residuals + 2 f32 scalars)
        bits_u8, scalars_f32 = rabitq_encode_residuals(vecs, cent)
        centroid_bytes = cent.astype("<f4", copy=False).tobytes()
        bits_bytes = bits_u8.tobytes()
        scalars_bytes = scalars_f32.tobytes()
        raw_vec_bytes = n_recs * vector_dim * 4
        comp_vec_bytes = len(centroid_bytes) + len(bits_bytes) + len(scalars_bytes)

        # Layer 2: Knowledge Graph / Fact Layer (mmap-queryable HDT BitmapTriples)
        all_triples: list[tuple[str, str, str]] = []
        for rec in ordered_recs:
            if rec.triples:
                all_triples.extend(rec.triples)
        hdt_bytes, hdt_count, hdt_raw_bytes = encode_hdt_section(all_triples)

        # Layer 3: Payload Layer (per-plate freq-ordered token transform + trained dict + 64 KB seekable frames)
        raw_payloads = [r.payload_bytes() for r in ordered_recs]
        raw_payload_total = sum(len(b) for b in raw_payloads)
        frame_target = max(4096, int(frame_bytes))

        def _pack_frames(items: Sequence[bytes], c_dict: bytes) -> tuple[bytearray, bytearray, bytearray, int]:
            rl = bytearray()
            fe = bytearray()
            fb = bytearray()
            fc = 0
            buf = bytearray()
            first_r = 0
            rcnt = 0

            def _flush() -> None:
                nonlocal fc, first_r, rcnt
                if not buf and rcnt == 0:
                    return
                comp = _compress_v4_frame(bytes(buf), codec_id, c_dict)
                fe.extend(_V4_FRAME_ENTRY_STRUCT.pack(len(fb), len(comp), len(buf), first_r, rcnt))
                fb.extend(comp)
                fc += 1
                buf.clear()
                first_r += rcnt
                rcnt = 0

            for it in items:
                if rcnt > 0 and (len(buf) + len(it)) > frame_target:
                    _flush()
                rl.extend(_V4_ROW_LOC_STRUCT.pack(fc, len(buf), len(it)))
                buf.extend(it)
                rcnt += 1
            _flush()
            return rl, fe, fb, fc

        # Candidate A: Per-plate frequency-ordered token/phrase transform + trained per-plate dict
        tok_table, tok_to_code = _train_plate_token_table(raw_payloads, max_table_bytes=dict_bytes)
        tok_table_blob = _pack_token_table(tok_table)
        enc_payloads = [_encode_with_token_table(b, tok_to_code) for b in raw_payloads]
        comp_dict = _train_plate_comp_dict(enc_payloads, codec_id, max_bytes=dict_bytes)
        row_locs, frame_entries, frames_blob, frame_count = _pack_frames(enc_payloads, comp_dict)
        used_tokens = True
        cost_tok = len(tok_table_blob) + len(comp_dict) + len(frame_entries) + len(frames_blob)

        # Candidate B (MDL gate): direct locality-sorted payloads + trained dict when smaller
        if raw_payload_total <= 4 * 1024 * 1024:
            raw_dict = _train_plate_comp_dict(raw_payloads, codec_id, max_bytes=dict_bytes)
            rl_b, fe_b, fb_b, fc_b = _pack_frames(raw_payloads, raw_dict)
            cost_raw = len(raw_dict) + len(fe_b) + len(fb_b)
            if cost_raw < cost_tok:
                tok_table = []
                tok_table_blob = b""
                comp_dict = raw_dict
                row_locs, frame_entries, frames_blob, frame_count = rl_b, fe_b, fb_b, fc_b
                used_tokens = False

        meta_json = json.dumps(
            {
                "plate_id": int(plate_id),
                "domain_hint": domain_hint,
                "hot_mount": bool(hot_mount),
                "codec": _V4_CODEC_NAMES[codec_id],
                "token_count": len(tok_table),
                "tokenized": bool(used_tokens),
                "reorder_locality": bool(reorder_locality),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

        # Compute exact file offsets
        off = _V4_HEADER_TOTAL
        cent_off = off
        off += len(centroid_bytes)
        bits_off = off
        off += len(bits_bytes)
        scal_off = off
        off += len(scalars_bytes)
        rloc_off = off
        off += len(row_locs)
        tok_off = off
        off += len(tok_table_blob)
        dict_off = off
        off += len(comp_dict)
        ftbl_off = off
        off += len(frame_entries)
        fblob_off = off
        off += len(frames_blob)
        hdt_off = off
        off += len(hdt_bytes)
        meta_off = off

        flags = 1 if hot_mount else 0
        if reorder_locality:
            flags |= 2
        if used_tokens:
            flags |= 4

        hdr = _HEADER_STRUCT.pack(
            MAGIC_SDMEM,
            SDMEM_VERSION_V4,
            int(plate_id),
            int(vector_dim),
            int(codec_id),
            int(n_recs),
            int(frame_count),
            int(flags),
            int(raw_payload_total),
        )
        directory = _V4_DIR_STRUCT.pack(
            cent_off,
            bits_off,
            scal_off,
            rloc_off,
            tok_off,
            dict_off,
            ftbl_off,
            hdt_off,
            len(tok_table_blob),
            len(comp_dict),
            fblob_off,
            len(hdt_bytes),
            hdt_raw_bytes,
            hdt_count,
            meta_off,
            len(meta_json),
        )

        hasher = hashlib.sha256()
        try:
            with tmp_path.open("wb") as fh:
                for part in (
                    hdr,
                    directory,
                    centroid_bytes,
                    bits_bytes,
                    scalars_bytes,
                    bytes(row_locs),
                    tok_table_blob,
                    comp_dict,
                    bytes(frame_entries),
                    bytes(frames_blob),
                    hdt_bytes,
                    meta_json,
                ):
                    if part:
                        fh.write(part)
                        hasher.update(part)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, out_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        disk_bytes = int(out_path.stat().st_size)
        comp_payload_bytes = len(tok_table_blob) + len(comp_dict) + len(frame_entries) + len(frames_blob)
        return PlateManifestEntry(
            plate_id=int(plate_id),
            filename=out_path.name,
            sha256=hasher.hexdigest(),
            disk_bytes=disk_bytes,
            record_count=int(n_recs),
            frame_count=int(frame_count),
            vector_dim=int(vector_dim),
            raw_payload_bytes=int(raw_payload_total),
            compressed_payload_bytes=int(comp_payload_bytes),
            raw_vector_bytes=int(raw_vec_bytes),
            compressed_vector_bytes=int(comp_vec_bytes),
            hdt_triple_count=int(hdt_count),
            hdt_raw_bytes=int(hdt_raw_bytes),
            hdt_compressed_bytes=int(len(hdt_bytes)),
            codec=_V4_CODEC_NAMES[codec_id],
            domain_hint=domain_hint,
            hot_mount=bool(hot_mount),
        )


class CoordinatePlateShard:
    """Read-only OS ``mmap`` pager over a single ``SDMEM001`` v4 Coordinate Plate."""

    def __init__(
        self,
        path: str | Path,
        *,
        expected_sha256: str = "",
        max_cached_frames: int = 8,
    ) -> None:
        self.path = Path(path)
        self.disk_bytes = int(self.path.stat().st_size)
        if expected_sha256:
            got = sha256_file_streaming(self.path)
            if got != expected_sha256.lower().strip():
                raise ValueError(f"SDMEM001 v4 SHA-256 mismatch: expected {expected_sha256}, got {got}")
        if self.disk_bytes < _V4_HEADER_TOTAL:
            raise ValueError(f"Truncated SDMEM001 v4 plate: {self.disk_bytes} bytes")
        self._fh = self.path.open("rb")
        self._mm: mmap.mmap | None = mmap.mmap(self._fh.fileno(), 0, access=mmap.ACCESS_READ)
        self._lock = threading.RLock()

        (
            magic,
            version,
            plate_id,
            vec_dim,
            codec_id,
            n_recs,
            n_frames,
            flags,
            raw_payload_total,
        ) = _HEADER_STRUCT.unpack_from(self._mm, 0)
        if magic != MAGIC_SDMEM or version != SDMEM_VERSION_V4:
            self.close()
            raise ValueError(f"Invalid SDMEM001 v4 header: magic={magic!r}, version={version}")

        (
            self._cent_off,
            self._bits_off,
            self._scal_off,
            self._rloc_off,
            self._tok_off,
            self._dict_off,
            self._ftbl_off,
            self._hdt_off,
            self._tok_len,
            self._dict_len,
            self._fblob_off,
            self._hdt_len,
            self.hdt_raw_bytes,
            self.hdt_triple_count,
            self._meta_off,
            self._meta_len,
        ) = _V4_DIR_STRUCT.unpack_from(self._mm, _HEADER_STRUCT.size)

        self.version = SDMEM_VERSION_V4
        self.plate_id = int(plate_id)
        self.key_dim = int(vec_dim)
        self.value_dim = int(vec_dim)
        self.vector_dim = int(vec_dim)
        self.codec_id = int(codec_id)
        self.codec = _V4_CODEC_NAMES.get(self.codec_id, f"codec-{self.codec_id}")
        self.occupied_slots = int(n_recs)
        self.record_count = int(n_recs)
        self.virtual_slots = max(1, int(n_recs))
        self.frame_count = int(n_frames)
        self.flags = int(flags)
        self.raw_payload_bytes = int(raw_payload_total)
        self._n_bytes_vec = self.vector_dim // 8

        # Copy ONLY tiny vector_dim * 4 centroid (2 KB at D=512); zero dangling mmap buffers on close()
        self.centroid = np.frombuffer(
            self._mm, dtype="<f4", count=self.vector_dim, offset=self._cent_off
        ).copy()
        self._meta_info: dict[str, Any] = (
            json.loads(self._mm[self._meta_off : self._meta_off + self._meta_len].decode("utf-8"))
            if self._meta_len > 0
            else {}
        )
        self.domain_hint = str(self._meta_info.get("domain_hint", ""))
        self.hot_mount = bool(self.flags & 1)

        # Lazy caches (bounded strictly by max_cached_frames * ~64 KB <= 512 KB!)
        self._tok_table: list[bytes] | None = None
        self._comp_dict: bytes | None = None
        self._hdt: MmapHDTIndex | None = None
        self._max_cached_frames = max(1, int(max_cached_frames))
        self._frame_cache: OrderedDict[int, bytes] = OrderedDict()
        self.last_frames_decompressed: int = 0

    def close(self) -> None:
        with self._lock:
            self._hdt = None
            self._frame_cache.clear()
            if getattr(self, "_mm", None) is not None:
                self._mm.close()
                self._mm = None
            if getattr(self, "_fh", None) is not None:
                self._fh.close()
                self._fh = None

    def __enter__(self) -> CoordinatePlateShard:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _ensure_token_table(self) -> list[bytes]:
        if self._tok_table is None:
            assert self._mm is not None
            blob = self._mm[self._tok_off : self._tok_off + self._tok_len] if self._tok_len else b""
            self._tok_table = _unpack_token_table(blob)
        return self._tok_table

    def _ensure_comp_dict(self) -> bytes:
        if self._comp_dict is None:
            assert self._mm is not None
            self._comp_dict = self._mm[self._dict_off : self._dict_off + self._dict_len] if self._dict_len else b""
        return self._comp_dict

    def _ensure_hdt(self) -> MmapHDTIndex | None:
        if self._hdt_len <= 0:
            return None
        if self._hdt is None:
            assert self._mm is not None
            self._hdt = MmapHDTIndex(self._mm, self._hdt_off, self._hdt_len)
        return self._hdt

    def _get_frame(self, frame_id: int) -> tuple[bytes, bool]:
        """Return ``(encoded_frame_bytes, was_decompressed_now)`` from bounded LRU cache."""
        cached = self._frame_cache.get(frame_id)
        if cached is not None:
            self._frame_cache.move_to_end(frame_id)
            return cached, False
        assert self._mm is not None
        rel_off, comp_len, _raw_len, _first_r, _rcnt = _V4_FRAME_ENTRY_STRUCT.unpack_from(
            self._mm, self._ftbl_off + frame_id * _V4_FRAME_ENTRY_STRUCT.size
        )
        comp = self._mm[self._fblob_off + rel_off : self._fblob_off + rel_off + comp_len]
        raw_enc = _decompress_v4_frame(comp, self.codec_id, self._ensure_comp_dict())
        self._frame_cache[frame_id] = raw_enc
        if len(self._frame_cache) > self._max_cached_frames:
            self._frame_cache.popitem(last=False)
        return raw_enc, True

    def row_frame_id(self, row_idx: int) -> int:
        assert self._mm is not None
        (fid,) = struct.unpack_from("<I", self._mm, self._rloc_off + row_idx * _V4_ROW_LOC_STRUCT.size)
        return int(fid)

    def get_payload_bytes(self, row_idx: int) -> bytes:
        """Recover 100% bit-exact raw payload bytes for ``row_idx`` by decompressing 1 frame."""
        with self._lock:
            if row_idx < 0 or row_idx >= self.record_count:
                raise IndexError(row_idx)
            assert self._mm is not None
            fid, in_off, in_len = _V4_ROW_LOC_STRUCT.unpack_from(
                self._mm, self._rloc_off + row_idx * _V4_ROW_LOC_STRUCT.size
            )
            frame_enc, _ = self._get_frame(int(fid))
            slice_enc = memoryview(frame_enc)[in_off : in_off + in_len]
            if self.flags & 4:
                return _decode_with_token_table(slice_enc, self._ensure_token_table())
            return bytes(slice_enc)

    def score_all_rabitq(self, query_vec: np.ndarray) -> np.ndarray:
        """Score every slot in this plate directly over ``mmap`` with zero decompression."""
        with self._lock:
            if self.record_count == 0:
                return np.zeros(0, dtype=np.float32)
            assert self._mm is not None
            bits_view = np.frombuffer(
                self._mm,
                dtype=np.uint8,
                count=self.record_count * self._n_bytes_vec,
                offset=self._bits_off,
            ).reshape(self.record_count, self._n_bytes_vec)
            scal_view = np.frombuffer(
                self._mm,
                dtype="<f4",
                count=self.record_count * 2,
                offset=self._scal_off,
            ).reshape(self.record_count, 2)
            try:
                return rabitq_score_batch(query_vec, self.centroid, bits_view, scal_view)
            finally:
                del bits_view
                del scal_view

    def query_hdt(
        self,
        subject: str | None = None,
        predicate: str | None = None,
        obj: str | None = None,
        *,
        limit: int = 32,
    ) -> list[tuple[str, str, str]]:
        with self._lock:
            hdt = self._ensure_hdt()
            if hdt is None:
                return []
            return hdt.query_spo(subject=subject, predicate=predicate, obj=obj, limit=limit)

    def multi_hop_hdt(
        self,
        seed_entities: Sequence[str],
        *,
        max_hops: int = 2,
        limit: int = 24,
    ) -> list[tuple[str, str, str]]:
        with self._lock:
            hdt = self._ensure_hdt()
            if hdt is None:
                return []
            return hdt.multi_hop(seed_entities, max_hops=max_hops, limit=limit)

    def query(
        self,
        key_vec: np.ndarray,
        *,
        top_k: int = 5,
        probe_k: int = 8,
        max_frames: int = 3,
        use_cache: bool = True,
    ) -> MemoryQueryResult:
        """Scan plate via mmap RaBitQ and decompress at most ``max_frames`` (1–3) 64 KB frames."""
        _ = probe_k
        k = max(1, int(top_k))
        with self._lock:
            if self.record_count == 0:
                self.last_frames_decompressed = 0
                return MemoryQueryResult((), 0, 1, 0.0)
            q = np.asarray(key_vec, dtype=np.float32).ravel()
            qn = float(np.linalg.norm(q))
            if qn <= 1e-8:
                self.last_frames_decompressed = 0
                return MemoryQueryResult((), 0, self.record_count, 0.0)
            q_unit = (q / np.float32(qn)).astype(np.float32)

            scores = self.score_all_rabitq(q_unit)
            pool_k = min(self.record_count, max(k * 4, k + 8))
            if pool_k < self.record_count:
                cand_idx = np.argpartition(-scores, pool_k - 1)[:pool_k]
                cand_idx = cand_idx[np.argsort(-scores[cand_idx])]
            else:
                cand_idx = np.argsort(-scores)

            if not use_cache:
                self._frame_cache.clear()
            chosen_frames: set[int] = set()
            chosen_rows: list[int] = []
            frame_cap = max(1, int(max_frames))
            for r_np in cand_idx:
                r = int(r_np)
                fid = self.row_frame_id(r)
                if fid not in chosen_frames:
                    if len(chosen_frames) >= frame_cap:
                        continue
                    chosen_frames.add(fid)
                chosen_rows.append(r)
                if len(chosen_rows) >= k:
                    break

            decomp_now = 0
            tokenized = bool(self.flags & 4)
            tok_tbl = self._ensure_token_table() if tokenized else ()
            assert self._mm is not None
            hits: list[MemoryLookupHit] = []
            for r in chosen_rows:
                fid, in_off, in_len = _V4_ROW_LOC_STRUCT.unpack_from(
                    self._mm, self._rloc_off + r * _V4_ROW_LOC_STRUCT.size
                )
                frame_enc, was_new = self._get_frame(int(fid))
                if was_new:
                    decomp_now += 1
                slice_mv = memoryview(frame_enc)[in_off : in_off + in_len]
                raw_b = _decode_with_token_table(slice_mv, tok_tbl) if tokenized else bytes(slice_mv)
                cid = f"p{self.plate_id:03d}:r{r}"
                meta: dict[str, Any]
                try:
                    parsed = json.loads(raw_b.decode("utf-8"))
                    if isinstance(parsed, dict):
                        cid = str(parsed.get("concept_id") or parsed.get("c") or cid)
                        meta = dict(parsed)
                    else:
                        meta = {"summary": str(parsed)[:240], "text": str(parsed)}
                except (UnicodeDecodeError, json.JSONDecodeError):
                    txt = raw_b.decode("utf-8", errors="replace")
                    meta = {"summary": txt[:240], "text": txt}
                meta.setdefault("plate_id", self.plate_id)
                meta.setdefault("row_idx", r)
                meta.setdefault("frame_id", int(fid))
                hits.append(
                    MemoryLookupHit(
                        slot_id=(self.plate_id << 20) | (r & 0xFFFFF),
                        concept_id=cid,
                        similarity=round(max(-1.0, min(1.0, float(scores[r]))), 5),
                        value_vec=self.centroid,
                        metadata=meta,
                    )
                )
            self.last_frames_decompressed = decomp_now
            return MemoryQueryResult(
                hits=tuple(hits),
                slots_scanned=self.record_count,
                total_virtual_slots=self.record_count,
                scan_fraction=round(len(chosen_frames) / max(1, self.frame_count), 6),
            )

    def query_text(
        self,
        text: str,
        *,
        top_k: int = 5,
        probe_k: int = 8,
        max_frames: int = 3,
    ) -> MemoryQueryResult:
        q_vec = project_coord_16k_dense(text, dim=self.vector_dim)
        res = self.query(q_vec, top_k=top_k, probe_k=probe_k, max_frames=max_frames)
        # Also consult compressed mmap HDT index with zero extra frame decompression
        hdt = self._ensure_hdt()
        if hdt is not None and hdt.n_triples > 0:
            q_toks = _tokenize_coord(text)
            q_set = {t.lower() for t in q_toks if len(t) >= 2}
            hdt_hits: list[MemoryLookupHit] = []
            seen_tr: set[tuple[str, str, str]] = set()
            for tok in q_toks[:8]:
                if len(tok) < 3:
                    continue
                for tr in hdt.query_spo(subject=tok.lower(), limit=4):
                    if tr in seen_tr:
                        continue
                    seen_tr.add(tr)
                    p_toks = set(_tokenize_coord(tr[1].replace("_", " ")))
                    overlap = len(q_set & (p_toks | {tr[0].lower(), tr[2].lower()}))
                    if overlap >= 2:
                        sim = min(0.96, 0.52 + 0.14 * overlap)
                        hdt_hits.append(
                            MemoryLookupHit(
                                slot_id=(self.plate_id << 20) | 0xFFFFF,
                                concept_id=f"hdt:{tr[0]}:{tr[1]}",
                                similarity=round(sim, 5),
                                value_vec=self.centroid,
                                metadata={
                                    "summary": f"{tr[0]} {tr[1].replace('_', ' ')} {tr[2]}.",
                                    "hdt_triple": list(tr),
                                    "plate_id": self.plate_id,
                                },
                            )
                        )
            if hdt_hits:
                merged = sorted([*res.hits, *hdt_hits], key=lambda h: h.similarity, reverse=True)
                return MemoryQueryResult(
                    hits=tuple(merged[: max(1, int(top_k))]),
                    slots_scanned=res.slots_scanned,
                    total_virtual_slots=res.total_virtual_slots,
                    scan_fraction=res.scan_fraction,
                )
        return res


class CoordinatePlateStore:
    """Multi-plate ``SDMEM001`` v4 store with ``< 0.5 ms`` centroid routing & bounded lazy mmap LRU."""

    def __init__(
        self,
        root_dir: str | Path,
        *,
        manifest_path: str | Path | None = None,
        max_open_plates: int = 8,
        hot_plates: Sequence[int] = (),
        top_plates: int = 2,
        verify_sha256_on_open: bool = True,
    ) -> None:
        self.root_dir = Path(root_dir)
        self.manifest_path = Path(manifest_path) if manifest_path is not None else (self.root_dir / "plate_manifest.json")
        self.manifest: dict[str, Any] = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.num_plates = int(self.manifest["num_plates"])
        self.vector_dim = int(self.manifest["vector_dim"])
        self.codec = str(self.manifest.get("codec", "lzma-dict"))
        self._max_open_plates = max(2, int(max_open_plates))
        self._default_top_plates = max(1, int(top_plates))
        self._verify_sha = bool(verify_sha256_on_open)
        self._lock = threading.RLock()

        cent_path = self.root_dir / str(self.manifest.get("centroids_file", "centroids.bin"))
        raw_c = cent_path.read_bytes()
        expected_c_sha = str(self.manifest.get("centroids_sha256", "")).strip().lower()
        if expected_c_sha:
            got_c = hashlib.sha256(raw_c).hexdigest()
            if got_c != expected_c_sha:
                raise ValueError(f"centroids.bin SHA-256 mismatch: expected {expected_c_sha}, got {got_c}")
        self._centroids = np.frombuffer(raw_c, dtype="<f4").reshape(self.num_plates, self.vector_dim).copy()
        self._entries: dict[int, dict[str, Any]] = {
            int(e["plate_id"]): dict(e) for e in self.manifest.get("plates", ()) if int(e.get("record_count", 0)) > 0
        }
        self._active_mask = np.zeros(self.num_plates, dtype=bool)
        for pid in self._entries:
            if 0 <= pid < self.num_plates:
                self._active_mask[pid] = True

        self._open_plates: OrderedDict[int, CoordinatePlateShard] = OrderedDict()
        self._pinned_hot: set[int] = set()
        self.disk_bytes = sum(int(e.get("disk_bytes", 0)) for e in self._entries.values()) + len(raw_c)
        self.occupied_slots = sum(int(e.get("record_count", 0)) for e in self._entries.values())
        self.virtual_slots = max(1, self.occupied_slots)
        self.last_query_stats: dict[str, Any] = {}

        # Hot-mount requested core plates (e.g. Plate #000) immediately
        for hp in hot_plates:
            pid = int(hp)
            if pid in self._entries:
                self._pinned_hot.add(pid)
                self.open_plate(pid)

    @property
    def open_plate_ids(self) -> tuple[int, ...]:
        with self._lock:
            return tuple(self._open_plates.keys())

    @property
    def active_plate_count(self) -> int:
        return len(self._entries)

    def open_plate(self, plate_id: int) -> CoordinatePlateShard:
        pid = int(plate_id)
        with self._lock:
            existing = self._open_plates.get(pid)
            if existing is not None:
                self._open_plates.move_to_end(pid)
                return existing
            entry = self._entries.get(pid)
            if entry is None:
                raise KeyError(f"Plate {pid} not present in manifest")
            p_path = self.root_dir / str(entry["filename"])
            sha = str(entry.get("sha256", "")) if self._verify_sha else ""
            shard = CoordinatePlateShard(p_path, expected_sha256=sha)
            self._open_plates[pid] = shard
            while len(self._open_plates) > self._max_open_plates:
                evict_id = next((k for k in self._open_plates if k not in self._pinned_hot and k != pid), None)
                if evict_id is None:
                    break
                old = self._open_plates.pop(evict_id)
                old.close()
            return shard

    def close(self) -> None:
        with self._lock:
            shards = list(self._open_plates.values())
            self._open_plates.clear()
            self._pinned_hot.clear()
        for s in shards:
            s.close()

    def __enter__(self) -> CoordinatePlateStore:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def route_plates(self, query_vec: np.ndarray, *, top_plates: int | None = None) -> list[tuple[int, float]]:
        """Score all ``P`` plate centroids in ``< 0.5 ms`` and return top ``1–2`` plate IDs."""
        if not self._entries:
            return []
        tp = max(1, int(top_plates if top_plates is not None else self._default_top_plates))
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        qn = float(np.linalg.norm(q))
        if qn <= 1e-8:
            return []
        q_unit = (q / np.float32(qn)).astype(np.float32)
        sims = self._centroids @ q_unit
        sims = np.where(self._active_mask, sims, np.float32(-2.0))
        take = min(tp, len(self._entries))
        if take < sims.size:
            idxs = np.argpartition(-sims, take - 1)[:take]
            idxs = idxs[np.argsort(-sims[idxs])]
        else:
            idxs = np.argsort(-sims)
        return [(int(i), float(sims[i])) for i in idxs if self._active_mask[int(i)]]

    def query(
        self,
        key_vec: np.ndarray,
        *,
        top_k: int = 5,
        probe_k: int = 8,
        top_plates: int | None = None,
        max_frames_per_plate: int = 3,
        max_total_frames: int = 3,
        include_pinned_hot: bool = False,
        use_cache: bool = True,
    ) -> MemoryQueryResult:
        _ = (probe_k, max_frames_per_plate)
        t0 = time.perf_counter()
        k = max(1, int(top_k))
        q = np.asarray(key_vec, dtype=np.float32).ravel()
        qn = float(np.linalg.norm(q))
        if qn <= 1e-8:
            self.last_query_stats = {
                "route_ms": 0.0,
                "total_ms": 0.0,
                "plates_queried": [],
                "plates_open": len(self._open_plates),
                "frames_decompressed": 0,
                "slots_scanned": 0,
            }
            return MemoryQueryResult((), 0, self.virtual_slots, 0.0)
        q_unit = (q / np.float32(qn)).astype(np.float32)

        routed = self.route_plates(q_unit, top_plates=top_plates)
        t_route = (time.perf_counter() - t0) * 1000.0
        pids = [pid for pid, _ in routed]
        if include_pinned_hot:
            for hp in sorted(self._pinned_hot):
                if hp not in pids:
                    pids.append(hp)

        # Stage 1: Zero-decompression mmap RaBitQ across ONLY the top 1–2 matching plates
        shortlist: list[tuple[float, int, int, int]] = []  # (raw_score, pid, row_idx, frame_id)
        scanned = 0
        opened_map: dict[int, CoordinatePlateShard] = {}
        pool_k = max(k * 4, k + 12)
        for pid in pids:
            shard = self.open_plate(pid)
            opened_map[pid] = shard
            if not use_cache:
                with shard._lock:
                    shard._frame_cache.clear()
            if shard.record_count == 0:
                continue
            sc = shard.score_all_rabitq(q_unit)
            scanned += shard.record_count
            take = min(shard.record_count, pool_k)
            if take < shard.record_count:
                idxs = np.argpartition(-sc, take - 1)[:take]
            else:
                idxs = np.arange(shard.record_count)
            for r_np in idxs:
                r = int(r_np)
                shortlist.append((float(sc[r]), pid, r, shard.row_frame_id(r)))

        shortlist.sort(key=lambda item: -item[0])

        # Stage 2: Decompress ONLY the top 1–3 matching 64 KB seekable frames globally!
        frame_cap = max(1, int(max_total_frames))
        chosen_frames: set[tuple[int, int]] = set()
        selected: list[tuple[float, int, int, int]] = []
        for item in shortlist:
            fkey = (item[1], item[3])
            if fkey not in chosen_frames:
                if len(chosen_frames) >= frame_cap:
                    continue
                chosen_frames.add(fkey)
            selected.append(item)
            if len(selected) >= k:
                break

        frames_decomp = 0
        hits: list[MemoryLookupHit] = []
        for raw_sc, pid, r, fid in selected:
            shard = opened_map[pid]
            with shard._lock:
                assert shard._mm is not None
                _fid, in_off, in_len = _V4_ROW_LOC_STRUCT.unpack_from(
                    shard._mm, shard._rloc_off + r * _V4_ROW_LOC_STRUCT.size
                )
                frame_enc, was_new = shard._get_frame(fid)
                if was_new:
                    frames_decomp += 1
                slice_mv = memoryview(frame_enc)[in_off : in_off + in_len]
                raw_b = (
                    _decode_with_token_table(slice_mv, shard._ensure_token_table())
                    if (shard.flags & 4)
                    else bytes(slice_mv)
                )
            cid = f"p{pid:03d}:r{r}"
            try:
                parsed = json.loads(raw_b.decode("utf-8"))
                if isinstance(parsed, dict):
                    cid = str(parsed.get("concept_id") or parsed.get("c") or cid)
                    meta = dict(parsed)
                else:
                    meta = {"summary": str(parsed)[:240], "text": str(parsed)}
            except (UnicodeDecodeError, json.JSONDecodeError):
                txt = raw_b.decode("utf-8", errors="replace")
                meta = {"summary": txt[:240], "text": txt}
            meta.setdefault("plate_id", pid)
            meta.setdefault("row_idx", r)
            meta.setdefault("frame_id", fid)
            hits.append(
                MemoryLookupHit(
                    slot_id=(pid << 20) | (r & 0xFFFFF),
                    concept_id=cid,
                    similarity=round(max(-1.0, min(1.0, raw_sc)), 5),
                    value_vec=shard.centroid,
                    metadata=meta,
                )
            )

        total_ms = (time.perf_counter() - t0) * 1000.0
        self.last_query_stats = {
            "route_ms": round(t_route, 4),
            "total_ms": round(total_ms, 4),
            "plates_queried": pids,
            "plates_open": len(self._open_plates),
            "frames_decompressed": frames_decomp,
            "slots_scanned": scanned,
        }
        return MemoryQueryResult(
            hits=tuple(hits),
            slots_scanned=scanned,
            total_virtual_slots=self.virtual_slots,
            scan_fraction=round(scanned / max(1, self.virtual_slots), 6),
        )

    def query_text(
        self,
        text: str,
        *,
        top_k: int = 5,
        probe_k: int = 8,
        top_plates: int | None = None,
        max_frames_per_plate: int = 3,
        include_pinned_hot: bool = True,
    ) -> MemoryQueryResult:
        t0 = time.perf_counter()
        q_vec = project_coord_16k_dense(text, dim=self.vector_dim)
        routed = self.route_plates(q_vec, top_plates=top_plates)
        t_route = (time.perf_counter() - t0) * 1000.0
        pids = [pid for pid, _ in routed]
        if include_pinned_hot:
            for hp in sorted(self._pinned_hot):
                if hp not in pids:
                    pids.append(hp)
        all_hits: list[MemoryLookupHit] = []
        scanned = 0
        frames_decomp = 0
        for pid in pids:
            shard = self.open_plate(pid)
            res = shard.query_text(text, top_k=top_k, probe_k=probe_k, max_frames=max_frames_per_plate)
            scanned += res.slots_scanned
            frames_decomp += shard.last_frames_decompressed
            all_hits.extend(res.hits)
        all_hits.sort(key=lambda h: h.similarity, reverse=True)
        total_ms = (time.perf_counter() - t0) * 1000.0
        self.last_query_stats = {
            "route_ms": round(t_route, 4),
            "total_ms": round(total_ms, 4),
            "plates_queried": pids,
            "plates_open": len(self._open_plates),
            "frames_decompressed": frames_decomp,
            "slots_scanned": scanned,
        }
        return MemoryQueryResult(
            hits=tuple(all_hits[: max(1, int(top_k))]),
            slots_scanned=scanned,
            total_virtual_slots=self.virtual_slots,
            scan_fraction=round(scanned / max(1, self.virtual_slots), 6),
        )

    def query_hdt(
        self,
        subject: str | None = None,
        predicate: str | None = None,
        obj: str | None = None,
        *,
        plate_id: int | None = None,
        limit: int = 32,
    ) -> list[tuple[str, str, str]]:
        if plate_id is not None:
            if plate_id not in self._entries:
                return []
            return self.open_plate(plate_id).query_hdt(subject=subject, predicate=predicate, obj=obj, limit=limit)
        out: list[tuple[str, str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        hint_text = " ".join(x for x in (subject, predicate, obj) if x)
        if hint_text:
            pids = [p for p, _ in self.route_plates(project_coord_16k_dense(hint_text, dim=self.vector_dim), top_plates=3)]
            for hp in sorted(self._pinned_hot):
                if hp not in pids:
                    pids.append(hp)
        else:
            pids = sorted(self._entries.keys())
        for pid in pids:
            for tr in self.open_plate(pid).query_hdt(subject=subject, predicate=predicate, obj=obj, limit=limit - len(out)):
                if tr not in seen:
                    seen.add(tr)
                    out.append(tr)
                if len(out) >= limit:
                    return out
        return out

    @classmethod
    def build_from_records(
        cls,
        out_dir: str | Path,
        records: Sequence[PlateRecord],
        *,
        num_plates: int = DEFAULT_PLATE_COUNT,
        vector_dim: int = DEFAULT_V4_VECTOR_DIM,
        codec: str = "auto",
        frame_bytes: int = DEFAULT_V4_FRAME_BYTES,
        dict_bytes: int = DEFAULT_V4_DICT_BYTES,
        hot_plate_records: Sequence[PlateRecord] = (),
        target_compressed_gb: float = 0.0,
        resume: bool = False,
        reorder_locality: bool = True,
        seed: int = 261012,
    ) -> dict[str, Any]:
        """Partition records into ``P`` Coordinate Plates, reorder, compress & write SHA-256 manifest."""
        root = Path(out_dir)
        root.mkdir(parents=True, exist_ok=True)
        p_total = max(1, int(num_plates))
        codec_id = _resolve_v4_codec(codec)
        codec_name = _V4_CODEC_NAMES[codec_id]

        reserve_hot = bool(hot_plate_records) and p_total >= 2
        dyn_plates = (p_total - 1) if reserve_hot else p_total
        plate_buckets: dict[int, list[PlateRecord]] = {}
        centroids = np.zeros((p_total, vector_dim), dtype=np.float32)

        if hot_plate_records:
            hot_list = list(hot_plate_records)
            plate_buckets[0] = hot_list
            hv = np.stack(
                [
                    np.asarray(r.vector, dtype=np.float32)
                    if r.vector is not None
                    else project_coord_16k_dense(r.text, dim=vector_dim, domain=r.domain)
                    for r in hot_list
                ],
                axis=0,
            )
            hm = hv.mean(axis=0, dtype=np.float64).astype(np.float32)
            hn = float(np.linalg.norm(hm))
            centroids[0] = (hm / np.float32(hn)) if hn > 1e-8 else hm

        if records:
            vecs = np.empty((len(records), vector_dim), dtype=np.float32)
            for i, r in enumerate(records):
                if r.vector is not None:
                    v = np.asarray(r.vector, dtype=np.float32).ravel()
                    vn = float(np.linalg.norm(v))
                    vecs[i] = (v / np.float32(vn)) if vn > 1e-8 else v
                else:
                    vecs[i] = project_coord_16k_dense(r.text, dim=vector_dim, domain=r.domain)
            dyn_c, assign = _partition_spherical_kmeans(vecs, dyn_plates, seed=seed)
            offset_pid = 1 if reserve_hot else 0
            centroids[offset_pid : offset_pid + dyn_plates] = dyn_c
            for idx, r in enumerate(records):
                pid = offset_pid + int(assign[idx])
                # Attach precomputed vector to avoid double-hashing inside write_plate
                plate_buckets.setdefault(pid, []).append(
                    PlateRecord(
                        concept_id=r.concept_id,
                        text=r.text,
                        payload=r.payload,
                        domain=r.domain,
                        triples=r.triples,
                        vector=vecs[idx],
                        salience=r.salience,
                    )
                )

        # Resume checkpoint support: skip plates whose file + SHA-256 + record_count already match
        ckpt_path = root / "plate_checkpoint.json"
        prior_by_id: dict[int, dict[str, Any]] = {}
        if resume and ckpt_path.is_file():
            try:
                prev = json.loads(ckpt_path.read_text(encoding="utf-8"))
                for ent in prev.get("plates", ()):
                    prior_by_id[int(ent["plate_id"])] = ent
            except (OSError, ValueError, KeyError):
                prior_by_id = {}

        entries: list[dict[str, Any]] = []
        resumed_count = 0
        written_count = 0
        for pid in sorted(plate_buckets.keys()):
            bucket = plate_buckets[pid]
            fname = f"plate_{pid:03d}.sdmem"
            fpath = root / fname
            prev_ent = prior_by_id.get(pid)
            if (
                resume
                and prev_ent is not None
                and int(prev_ent.get("record_count", -1)) == len(bucket)
                and str(prev_ent.get("codec", "")) == codec_name
                and int(prev_ent.get("vector_dim", -1)) == vector_dim
                and fpath.is_file()
                and sha256_file_streaming(fpath) == str(prev_ent.get("sha256", "")).lower()
            ):
                entries.append(prev_ent)
                resumed_count += 1
                continue
            entry = CoordinatePlateWriter.write_plate(
                fpath,
                bucket,
                plate_id=pid,
                vector_dim=vector_dim,
                centroid=centroids[pid],
                codec=codec_name,
                frame_bytes=frame_bytes,
                dict_bytes=dict_bytes,
                hot_mount=(pid == 0 and bool(hot_plate_records)),
                reorder_locality=reorder_locality,
            )
            entries.append(entry.to_dict())
            written_count += 1

        # Atomic centroids.bin
        cent_path = root / "centroids.bin"
        cent_tmp = root / "centroids.bin.tmp"
        cent_bytes = centroids.astype("<f4", copy=False).tobytes()
        cent_sha = hashlib.sha256(cent_bytes).hexdigest()
        cent_tmp.write_bytes(cent_bytes)
        os.replace(cent_tmp, cent_path)

        tot_disk = sum(int(e["disk_bytes"]) for e in entries) + len(cent_bytes)
        tot_raw_pay = sum(int(e["raw_payload_bytes"]) for e in entries)
        tot_comp_pay = sum(int(e["compressed_payload_bytes"]) for e in entries)
        tot_raw_vec = sum(int(e["raw_vector_bytes"]) for e in entries)
        tot_comp_vec = sum(int(e["compressed_vector_bytes"]) for e in entries)
        tot_raw_hdt = sum(int(e["hdt_raw_bytes"]) for e in entries)
        tot_comp_hdt = sum(int(e["hdt_compressed_bytes"]) for e in entries)
        tot_raw_all = tot_raw_pay + tot_raw_vec + tot_raw_hdt
        overall_ratio = round(tot_raw_all / max(1, tot_disk), 3)
        payload_ratio = round(tot_raw_pay / max(1, tot_comp_pay), 3)
        vector_ratio = round(tot_raw_vec / max(1, tot_comp_vec), 3)
        hdt_ratio = round(tot_raw_hdt / max(1, tot_comp_hdt), 3) if tot_raw_hdt else 0.0

        manifest = {
            "schema": "secdogie.sdmem.v4.plates",
            "format": "SDMEM001",
            "version": SDMEM_VERSION_V4,
            "num_plates": p_total,
            "active_plates": len(entries),
            "hot_plates": [0] if (0 in plate_buckets and hot_plate_records) else [],
            "vector_dim": vector_dim,
            "codec": codec_name,
            "frame_bytes": int(frame_bytes),
            "dict_bytes": int(dict_bytes),
            "reorder_locality": bool(reorder_locality),
            "centroids_file": "centroids.bin",
            "centroids_bytes": len(cent_bytes),
            "centroids_sha256": cent_sha,
            "total_records": sum(int(e["record_count"]) for e in entries),
            "total_disk_bytes": tot_disk,
            "total_raw_bytes": tot_raw_all,
            "raw_payload_bytes": tot_raw_pay,
            "compressed_payload_bytes": tot_comp_pay,
            "raw_vector_bytes": tot_raw_vec,
            "compressed_vector_bytes": tot_comp_vec,
            "hdt_triple_count": sum(int(e["hdt_triple_count"]) for e in entries),
            "hdt_raw_bytes": tot_raw_hdt,
            "hdt_compressed_bytes": tot_comp_hdt,
            "payload_compression_ratio": payload_ratio,
            "vector_compression_ratio": vector_ratio,
            "hdt_compression_ratio": hdt_ratio,
            "overall_compression_ratio": overall_ratio,
            "target_compressed_gb": round(float(target_compressed_gb), 4),
            "per_plate_budget_mb": round((float(target_compressed_gb) * 1024.0) / p_total, 3) if target_compressed_gb > 0 else 0.0,
            "estimated_equivalent_raw_gb": round(float(target_compressed_gb) * max(1.0, overall_ratio), 2) if target_compressed_gb > 0 else 0.0,
            "resumed_plates": resumed_count,
            "written_plates": written_count,
            "plates": entries,
        }
        payload_json = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        for target_p in (ckpt_path, root / "plate_manifest.json"):
            tp = target_p.with_suffix(".json.tmp")
            tp.write_bytes(payload_json)
            os.replace(tp, target_p)
        return manifest


def open_sdmem_shard(
    path: str | Path,
    *,
    expected_sha256: str = "",
) -> MmapMemoryShard | CoordinatePlateShard:
    """Auto-detect ``SDMEM001`` v1/v2/v3 vs v4 Coordinate Plate header and open read-only ``mmap``."""
    p = Path(path)
    with p.open("rb") as fh:
        prefix = fh.read(12)
    if len(prefix) < 12:
        raise ValueError(f"Truncated SDMEM001 file: {p}")
    magic, version = struct.unpack("<8sI", prefix)
    if magic != MAGIC_SDMEM:
        raise ValueError(f"Invalid SDMEM001 magic: {magic!r}")
    if version == SDMEM_VERSION_V4:
        return CoordinatePlateShard(p, expected_sha256=expected_sha256)
    return MmapMemoryShard(p, expected_sha256=expected_sha256)


class MultiShardMemoryPool:
    """Thread-safe hot-mount pool across ``SDMEM001`` v1/v2/v3 shards and v4 Coordinate-Plate stores.

    Enables concurrent chat & coordinate retrieval with zero downtime while
    ``GenesisIngestor`` / ``genesis_compiler`` writes and hot-mounts new multi-GB
    ``SDMEM001`` shards in the background.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._shards: dict[str, MmapMemoryShard | CoordinatePlateShard] = {}
        self._stores: dict[str, CoordinatePlateStore] = {}
        self._sha256: dict[str, str] = {}
        self._domains: dict[str, str] = {}

    def __len__(self) -> int:
        with self._lock:
            return len(self._shards) + len(self._stores)

    @property
    def mounted_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted((*self._shards.keys(), *self._stores.keys())))

    @property
    def total_disk_bytes(self) -> int:
        with self._lock:
            return sum(s.disk_bytes for s in self._shards.values()) + sum(
                st.disk_bytes for st in self._stores.values()
            )

    @property
    def total_occupied_slots(self) -> int:
        with self._lock:
            return sum(s.occupied_slots for s in self._shards.values()) + sum(
                st.occupied_slots for st in self._stores.values()
            )

    @property
    def total_virtual_slots(self) -> int:
        with self._lock:
            return sum(s.virtual_slots for s in self._shards.values()) + sum(
                st.virtual_slots for st in self._stores.values()
            )

    def combined_sha256(self, *, basis_sha256: str = "") -> str:
        """Deterministic cryptographic commitment over canonical basis + all mounted shards."""
        with self._lock:
            h = hashlib.sha256()
            if basis_sha256:
                h.update(basis_sha256.encode())
            for sid in sorted((*self._shards.keys(), *self._stores.keys())):
                h.update(f"|{sid}:{self._sha256.get(sid, '')}".encode())
            return h.hexdigest()

    def mount_shard(
        self,
        shard_id: str,
        path: str | Path,
        *,
        expected_sha256: str = "",
        domain: str = "",
    ) -> MmapMemoryShard | CoordinatePlateShard:
        """SHA-256 verify and hot-mount an ``SDMEM001`` v1/v2/v3 or v4 shard atomically."""
        p = Path(path)
        sha = expected_sha256.lower().strip()
        if not sha:
            sha = sha256_file_streaming(p)
        with self._lock:
            if shard_id in self._shards and self._sha256.get(shard_id) == sha:
                return self._shards[shard_id]
        # Verify & open outside lock so live queries never stall during streaming SHA-256 check
        shard = open_sdmem_shard(p, expected_sha256=sha)
        with self._lock:
            old = self._shards.get(shard_id)
            self._shards[shard_id] = shard
            self._sha256[shard_id] = sha
            if domain:
                self._domains[shard_id] = domain
            if old is not None:
                old.close()
        return shard

    def mount_plate_store(
        self,
        store_id: str,
        path_or_manifest: str | Path,
        *,
        hot_plates: Sequence[int] = (0,),
        max_open_plates: int = 8,
        top_plates: int = 2,
        domain: str = "coordinate-plates",
    ) -> CoordinatePlateStore:
        """Verify and hot-mount an ``SDMEM001`` v4 multi-plate Coordinate-Plate store."""
        p = Path(path_or_manifest)
        if p.is_file():
            root_dir, manifest_p = p.parent, p
        else:
            root_dir, manifest_p = p, p / "plate_manifest.json"
        m_sha = sha256_file_streaming(manifest_p)
        with self._lock:
            if store_id in self._stores and self._sha256.get(store_id) == m_sha:
                return self._stores[store_id]
        store = CoordinatePlateStore(
            root_dir,
            manifest_path=manifest_p,
            max_open_plates=max_open_plates,
            hot_plates=hot_plates,
            top_plates=top_plates,
        )
        with self._lock:
            old = self._stores.get(store_id)
            self._stores[store_id] = store
            self._sha256[store_id] = m_sha
            if domain:
                self._domains[store_id] = domain
            if old is not None:
                old.close()
        return store

    def unmount_shard(self, shard_id: str) -> bool:
        with self._lock:
            old_s = self._shards.pop(shard_id, None)
            old_st = self._stores.pop(shard_id, None)
            self._sha256.pop(shard_id, None)
            self._domains.pop(shard_id, None)
        closed = False
        if old_s is not None:
            old_s.close()
            closed = True
        if old_st is not None:
            old_st.close()
            closed = True
        return closed

    def close_all(self) -> None:
        with self._lock:
            shards = list(self._shards.values())
            stores = list(self._stores.values())
            self._shards.clear()
            self._stores.clear()
            self._sha256.clear()
            self._domains.clear()
        for s in shards:
            s.close()
        for st in stores:
            st.close()

    def query_text(self, text: str, *, top_k: int = 5, probe_k: int = 8) -> MemoryQueryResult:
        with self._lock:
            items = list(self._shards.items())
            store_items = list(self._stores.items())
        if not items and not store_items:
            return MemoryQueryResult((), 0, 0, 0.0)
        all_hits: list[MemoryLookupHit] = []
        total_scanned = 0
        total_virtual = 0
        for _sid, shard in items:
            res = shard.query_text(text, top_k=top_k, probe_k=probe_k)
            total_scanned += res.slots_scanned
            total_virtual += res.total_virtual_slots
            all_hits.extend(res.hits)
        for _sid, store in store_items:
            res = store.query_text(text, top_k=top_k, probe_k=probe_k)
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
    "DEFAULT_PLATE_COUNT",
    "DEFAULT_V4_DICT_BYTES",
    "DEFAULT_V4_FRAME_BYTES",
    "DEFAULT_V4_VECTOR_DIM",
    "MAGIC_SDMEM",
    "SALIENCE_DECAY_DEFAULT_ALPHA",
    "SALIENCE_DECAY_DEFAULT_BETA",
    "SALIENCE_DECAY_DEFAULT_LAMBDA",
    "SALIENCE_DECAY_DEFAULT_PRUNE_THRESHOLD",
    "SALIENCE_DECAY_MAX_SALIENCE",
    "SDMEM_VERSION_V1",
    "SDMEM_VERSION_V2",
    "SDMEM_VERSION_V3",
    "SDMEM_VERSION_V4",
    "V4_CODEC_LZMA_DICT",
    "V4_CODEC_ZLIB_DICT",
    "V4_CODEC_ZSTD_DICT",
    "CapacityScaleEstimate",
    "CoordinatePlateShard",
    "CoordinatePlateStore",
    "CoordinatePlateWriter",
    "MemoryLookupHit",
    "MemoryQueryResult",
    "MemorySlotRecord",
    "MmapHDTIndex",
    "MmapMemoryShard",
    "MultiShardMemoryPool",
    "PlateManifestEntry",
    "PlateRecord",
    "ProductKeyMemoryLayer",
    "SalienceDecayPolicy",
    "SalienceDecayReport",
    "ShardManifestEntry",
    "StreamingShardWriter",
    "compute_morton_lsh_order",
    "compute_salience_decayed_weight",
    "encode_hdt_section",
    "estimate_sharded_capacity",
    "open_sdmem_shard",
    "project_coord_16k_dense",
    "rabitq_encode_residuals",
    "rabitq_score_batch",
    "sha256_file_streaming",
]
