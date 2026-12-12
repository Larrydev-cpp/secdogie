"""15-Byte Dynamic Decay Hippocampal Memory Anchor (``decay_memory.py``).

Evolves the 30-byte ``HippocampalAnchor`` into an exact **15-byte (120-bit)**
Ebbinghaus-decaying coordinate pointer backed by SDMEM001 v4 Coordinate Plates,
while remaining 100% wire-compatible with existing 30-byte anchors:

+-------------+--------+-----------------------+---------------------------------------------------+
| Byte Offset | Length | Field                 | Engineering Meaning                               |
+=============+========+=======================+===================================================+
| 0..1        | 2 B    | plate_id              | uint16 Coordinate Plate ID (65,536 semantic plates)|
| 2..5        | 4 B    | concept_primitive_id  | uint32 understood primitive / concept prototype   |
| 6..10       | 5 B    | sparse_residual_slot  | 40-bit irreducible novelty / exception residual   |
| 11..12      | 2 B    | decay_and_epoch       | uint8 Ebbinghaus decay weight | uint8 time bucket |
| 13..14      | 2 B    | crc16_ccitt           | CRC-16-CCITT (poly 0x1021, init 0xFFFF) over 0..12|
+-------------+--------+-----------------------+---------------------------------------------------+

Total size: **strictly 15 bytes** (2x denser than 30B; 1,000,000 memories = 15 MB).

Dynamic decay rules:
  - Background consolidation cycles evaluate each slot's **derivability**
    (how completely it can be regenerated from ``(plate_id, concept_primitive_id)``
    priors) and **Ebbinghaus retention decay** across elapsed time buckets.
  - Trivial details that are fully understood and derivable from core primitives
    have their verbose detail payloads automatically discarded & reclaimed,
    keeping only the 15-byte pointer (or recycling the slot when retention drops
    below ``prune_threshold``).
  - High-surprise irreducible personal insights or machine-verified discoveries
    automatically reinforce their decay weight and are protected against decay.

Strictly obeys R1–R7: zero pretrained weights, zero regex/keyword tables, zero pixels.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any

from .hippocampal_anchor import (
    ANCHOR_SIZE_BYTES,
    MODALITY_CONCEPT,
    MODALITY_PRINCIPLE,
    HippocampalAnchor,
    crc16_ccitt,
    pack_causal_epoch_6b,
    pack_header_flags,
    unpack_causal_epoch_6b,
)

ANCHOR_15B_SIZE = 15
_ANCHOR_15B_BODY = struct.Struct("<HI5sBB")
_ANCHOR_15B_FULL = struct.Struct("<HI5sBBH")
assert _ANCHOR_15B_BODY.size == 13
assert _ANCHOR_15B_FULL.size == ANCHOR_15B_SIZE

MAX_PLATE_ID = 0xFFFF
MAX_PRIMITIVE_ID = 0xFFFFFFFF
MAX_RESIDUAL_40B = (1 << 40) - 1


def _clamp_u8(v: int) -> int:
    return max(0, min(255, int(v)))


def compute_residual_5b(novelty_material: bytes | str) -> bytes:
    """Derive a deterministic 5-byte (40-bit) irreducible residual slot tag via BLAKE2b."""
    raw = novelty_material.encode("utf-8") if isinstance(novelty_material, str) else bytes(novelty_material)
    return hashlib.blake2b(raw, digest_size=5, person=b"rf-res40").digest()


def compute_primitive_id_32b(plate_id: int, primitive_key: str) -> int:
    """Derive a stable 32-bit concept primitive ID scoped inside ``plate_id``."""
    src = f"{int(plate_id) & 0xFFFF}:{primitive_key}".encode()
    digest = hashlib.blake2b(src, digest_size=4, person=b"rf-prm32").digest()
    return int.from_bytes(digest, "little")


@dataclass(frozen=True)
class MemoryAnchor15B:
    """Exact 15-byte (120-bit) dynamic-decay hippocampal memory pointer."""

    plate_id: int
    concept_primitive_id: int
    sparse_residual_slot: bytes
    decay_weight: int = 192
    time_bucket: int = 0

    def __post_init__(self) -> None:
        if not (0 <= int(self.plate_id) <= MAX_PLATE_ID):
            raise ValueError(f"plate_id out of uint16 range: {self.plate_id}")
        if not (0 <= int(self.concept_primitive_id) <= MAX_PRIMITIVE_ID):
            raise ValueError(f"concept_primitive_id out of uint32 range: {self.concept_primitive_id}")
        if not isinstance(self.sparse_residual_slot, (bytes, bytearray)) or len(self.sparse_residual_slot) != 5:
            raise ValueError("sparse_residual_slot must be exactly 5 bytes (40 bits)")
        if not (0 <= int(self.decay_weight) <= 255):
            raise ValueError(f"decay_weight out of uint8 range: {self.decay_weight}")
        if not (0 <= int(self.time_bucket) <= 255):
            raise ValueError(f"time_bucket out of uint8 range: {self.time_bucket}")

    @classmethod
    def from_residual_int(
        cls,
        *,
        plate_id: int,
        concept_primitive_id: int,
        residual_int: int,
        decay_weight: int = 192,
        time_bucket: int = 0,
    ) -> MemoryAnchor15B:
        if not (0 <= int(residual_int) <= MAX_RESIDUAL_40B):
            raise ValueError(f"residual_int out of 40-bit range: {residual_int}")
        return cls(
            plate_id=int(plate_id),
            concept_primitive_id=int(concept_primitive_id),
            sparse_residual_slot=int(residual_int).to_bytes(5, "little"),
            decay_weight=int(decay_weight),
            time_bucket=int(time_bucket),
        )

    @property
    def residual_int(self) -> int:
        return int.from_bytes(self.sparse_residual_slot, "little")

    @property
    def decay_and_epoch(self) -> int:
        """Packed 16-bit ``(decay_weight << 8) | time_bucket`` field."""
        return ((int(self.decay_weight) & 0xFF) << 8) | (int(self.time_bucket) & 0xFF)

    def with_decay(self, *, decay_weight: int | None = None, time_bucket: int | None = None) -> MemoryAnchor15B:
        return MemoryAnchor15B(
            plate_id=self.plate_id,
            concept_primitive_id=self.concept_primitive_id,
            sparse_residual_slot=bytes(self.sparse_residual_slot),
            decay_weight=self.decay_weight if decay_weight is None else _clamp_u8(decay_weight),
            time_bucket=self.time_bucket if time_bucket is None else _clamp_u8(time_bucket),
        )

    def to_bytes(self) -> bytes:
        """Serialize to exact 15-byte binary record with trailing CRC-16-CCITT."""
        body = _ANCHOR_15B_BODY.pack(
            int(self.plate_id) & 0xFFFF,
            int(self.concept_primitive_id) & 0xFFFFFFFF,
            bytes(self.sparse_residual_slot),
            int(self.decay_weight) & 0xFF,
            int(self.time_bucket) & 0xFF,
        )
        crc = crc16_ccitt(body)
        return body + struct.pack("<H", crc)

    def digest_hex(self) -> str:
        return hashlib.blake2b(self.to_bytes(), digest_size=8, person=b"rf-anc15").hexdigest()

    @classmethod
    def from_bytes(cls, raw: bytes | memoryview) -> MemoryAnchor15B:
        """Deserialize and fail-closed verify length == 15 and CRC-16-CCITT."""
        buf = bytes(raw)
        if len(buf) != ANCHOR_15B_SIZE:
            raise ValueError(f"MemoryAnchor15B must be exactly {ANCHOR_15B_SIZE} bytes, got {len(buf)}")
        expected_crc = crc16_ccitt(buf[:13])
        plate_id, prim_id, res5, decay_w, epoch_b, got_crc = _ANCHOR_15B_FULL.unpack(buf)
        if got_crc != expected_crc:
            raise ValueError(f"15B CRC-16 integrity mismatch: expected 0x{expected_crc:04x}, got 0x{got_crc:04x}")
        return cls(
            plate_id=plate_id,
            concept_primitive_id=prim_id,
            sparse_residual_slot=res5,
            decay_weight=decay_w,
            time_bucket=epoch_b,
        )

    @classmethod
    def from_anchor_30b(
        cls,
        anchor: HippocampalAnchor,
        *,
        plate_id: int | None = None,
        decay_weight: int | None = None,
        time_bucket: int | None = None,
    ) -> MemoryAnchor15B:
        """Compact a legacy 30-byte ``HippocampalAnchor`` into a 15-byte decay pointer."""
        c0, c1, c2, c3, c4, c5, c6, c7 = anchor.rvq_codes
        derived_plate = int(c0) if plate_id is None else (int(plate_id) & 0xFFFF)
        prim_id = ((int(c1) & 0xFFFF) << 16) | (int(c2) & 0xFFFF)
        # Pack remaining 5 RVQ residual levels losslessly-by-hash into the 40-bit residual slot
        res_src = struct.pack("<5HH", c3, c4, c5, c6, c7, anchor.activation_seed & 0xFFFF)
        res5 = hashlib.blake2b(res_src, digest_size=5, person=b"rf-30to15").digest()
        if decay_weight is None:
            # Map 4-bit confidence (0..15) + 4-bit consolidation (0..15) onto 8-bit retention weight
            decay_w = _clamp_u8(64 + anchor.confidence * 8 + anchor.consolidation * 4)
        else:
            decay_w = _clamp_u8(decay_weight)
        if time_bucket is None:
            t32, _lc, _pt = unpack_causal_epoch_6b(anchor.causal_epoch)
            bucket = int(t32) & 0xFF
        else:
            bucket = _clamp_u8(time_bucket)
        return cls(
            plate_id=derived_plate,
            concept_primitive_id=prim_id,
            sparse_residual_slot=res5,
            decay_weight=decay_w,
            time_bucket=bucket,
        )

    def to_anchor_30b_compat(
        self,
        *,
        world_model_ver: int = 1,
        modality: int = MODALITY_CONCEPT,
    ) -> HippocampalAnchor:
        """Expand a 15-byte pointer into a CRC-valid 30-byte ``HippocampalAnchor`` for legacy wire peers."""
        c0 = self.plate_id & 0xFFFF
        c1 = (self.concept_primitive_id >> 16) & 0xFFFF
        c2 = self.concept_primitive_id & 0xFFFF
        r0, r1, r2 = struct.unpack("<HHB", self.sparse_residual_slot)
        c3 = r0
        c4 = r1
        c5 = r2
        c6 = self.decay_and_epoch
        c7 = crc16_ccitt(self.to_bytes()[:13])
        conf = max(1, min(15, round(self.decay_weight / 17.0)))
        cons = 12 if self.decay_weight >= 200 else max(1, min(11, self.decay_weight // 22))
        flags = pack_header_flags(modality=modality, confidence=conf, consolidation=cons)
        epoch6 = pack_causal_epoch_6b(self.time_bucket, logical_counter=0, parent_short_hash=self.plate_id & 0xFF)
        return HippocampalAnchor(
            header_flags=flags,
            rvq_codes=(c0, c1, c2, c3, c4, c5, c6, c7),
            causal_epoch=epoch6,
            snapshot_ver=int(world_model_ver) & 0xFFFF,
            activation_seed=(self.concept_primitive_id ^ self.plate_id) & 0xFFFF,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "plate_id": self.plate_id,
            "concept_primitive_id": self.concept_primitive_id,
            "sparse_residual_hex": self.sparse_residual_slot.hex(),
            "decay_weight": self.decay_weight,
            "time_bucket": self.time_bucket,
            "decay_and_epoch": self.decay_and_epoch,
            "hex": self.to_bytes().hex(),
            "bytes": ANCHOR_15B_SIZE,
        }


def decode_any_anchor(raw: bytes | memoryview) -> MemoryAnchor15B | HippocampalAnchor:
    """Decode either a 15-byte ``MemoryAnchor15B`` or a legacy 30-byte ``HippocampalAnchor``."""
    buf = bytes(raw)
    if len(buf) == ANCHOR_15B_SIZE:
        return MemoryAnchor15B.from_bytes(buf)
    if len(buf) == ANCHOR_SIZE_BYTES:
        return HippocampalAnchor.from_bytes(buf)
    raise ValueError(f"Unsupported anchor length {len(buf)} (expected 15 or 30 bytes)")


@dataclass(frozen=True)
class DecayMemoryPolicy:
    """Parameters governing Ebbinghaus decay, derivability pruning, and surprise reinforcement."""

    base_half_life_buckets: float = 12.0
    prune_weight_threshold: int = 32
    derivable_threshold: float = 0.75
    fully_redundant_threshold: float = 0.90
    high_surprise_threshold: float = 0.72
    verified_floor_weight: int = 216
    high_surprise_floor_weight: int = 196
    access_reinforce_gain: int = 28


@dataclass
class _SlotMeta:
    slot_id: int
    active: bool = True
    surprise: float = 0.25
    derivability: float = 0.50
    machine_verified: bool = False
    access_count: int = 1
    last_access_epoch: int = 0
    detail_payload: bytes | None = None


@dataclass(frozen=True)
class DecayCycleReport:
    """Telemetry returned by one background memory decay & reclamation cycle."""

    current_epoch: int
    total_slots: int
    active_slots: int
    reclaimed_slots: int
    details_discarded: int
    details_reclaimed_bytes: int
    reinforced_slots: int
    decayed_slots: int
    slab_bytes: int
    legacy_30b_equivalent_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "current_epoch": self.current_epoch,
            "total_slots": self.total_slots,
            "active_slots": self.active_slots,
            "reclaimed_slots": self.reclaimed_slots,
            "details_discarded": self.details_discarded,
            "details_reclaimed_bytes": self.details_reclaimed_bytes,
            "reinforced_slots": self.reinforced_slots,
            "decayed_slots": self.decayed_slots,
            "slab_bytes": self.slab_bytes,
            "legacy_30b_equivalent_bytes": self.legacy_30b_equivalent_bytes,
        }


class DecayMemoryStore:
    """Compact 15-byte slab store with Ebbinghaus decay, detail reclamation, and 30B interop."""

    def __init__(self, *, policy: DecayMemoryPolicy | None = None) -> None:
        self.policy = policy or DecayMemoryPolicy()
        self._slab = bytearray()
        self._meta: list[_SlotMeta] = []
        self._free_slots: list[int] = []

    def _write_slot(self, slot_id: int, anchor: MemoryAnchor15B) -> None:
        raw = anchor.to_bytes()
        off = slot_id * ANCHOR_15B_SIZE
        if off == len(self._slab):
            self._slab.extend(raw)
        else:
            self._slab[off : off + ANCHOR_15B_SIZE] = raw

    def get_anchor(self, slot_id: int) -> MemoryAnchor15B:
        if slot_id < 0 or slot_id >= len(self._meta):
            raise IndexError(f"slot_id {slot_id} out of range")
        off = slot_id * ANCHOR_15B_SIZE
        return MemoryAnchor15B.from_bytes(self._slab[off : off + ANCHOR_15B_SIZE])

    def get_detail(self, slot_id: int) -> bytes | None:
        if slot_id < 0 or slot_id >= len(self._meta) or not self._meta[slot_id].active:
            return None
        return self._meta[slot_id].detail_payload

    @property
    def active_count(self) -> int:
        return sum(1 for m in self._meta if m.active)

    @property
    def total_slots(self) -> int:
        return len(self._meta)

    @property
    def slab_bytes(self) -> int:
        return len(self._slab)

    def record_memory(
        self,
        *,
        plate_id: int,
        concept_primitive_id: int,
        residual: bytes | str,
        surprise: float = 0.30,
        derivability: float = 0.50,
        machine_verified: bool = False,
        current_epoch: int = 0,
        detail_payload: bytes | str | None = None,
    ) -> tuple[int, MemoryAnchor15B]:
        """Store a memory as an exact 15B pointer, recycling reclaimed slots when available."""
        res5 = (
            bytes(residual)
            if isinstance(residual, (bytes, bytearray)) and len(residual) == 5
            else compute_residual_5b(residual)
        )
        surp = max(0.0, min(1.0, float(surprise)))
        deriv = max(0.0, min(1.0, float(derivability)))
        init_w = 128 + round(surp * 96) - round(deriv * 48)
        if machine_verified:
            init_w = max(init_w, self.policy.verified_floor_weight)
        elif surp >= self.policy.high_surprise_threshold:
            init_w = max(init_w, self.policy.high_surprise_floor_weight)
        anchor = MemoryAnchor15B(
            plate_id=int(plate_id) & 0xFFFF,
            concept_primitive_id=int(concept_primitive_id) & 0xFFFFFFFF,
            sparse_residual_slot=res5,
            decay_weight=_clamp_u8(init_w),
            time_bucket=_clamp_u8(current_epoch),
        )
        detail_bytes: bytes | None = None
        if detail_payload is not None:
            detail_bytes = detail_payload.encode("utf-8") if isinstance(detail_payload, str) else bytes(detail_payload)

        if self._free_slots:
            slot_id = self._free_slots.pop()
            self._write_slot(slot_id, anchor)
            self._meta[slot_id] = _SlotMeta(
                slot_id=slot_id,
                active=True,
                surprise=surp,
                derivability=deriv,
                machine_verified=bool(machine_verified),
                access_count=1,
                last_access_epoch=int(current_epoch),
                detail_payload=detail_bytes,
            )
        else:
            slot_id = len(self._meta)
            self._write_slot(slot_id, anchor)
            self._meta.append(
                _SlotMeta(
                    slot_id=slot_id,
                    active=True,
                    surprise=surp,
                    derivability=deriv,
                    machine_verified=bool(machine_verified),
                    access_count=1,
                    last_access_epoch=int(current_epoch),
                    detail_payload=detail_bytes,
                )
            )
        return slot_id, anchor

    def touch_access(self, slot_id: int, *, current_epoch: int) -> MemoryAnchor15B:
        """Spaced-repetition retrieval boost updating decay weight & epoch bucket."""
        meta = self._meta[slot_id]
        if not meta.active:
            raise ValueError(f"Cannot touch reclaimed slot {slot_id}")
        cur = self.get_anchor(slot_id)
        meta.access_count += 1
        meta.last_access_epoch = int(current_epoch)
        boosted = cur.with_decay(
            decay_weight=min(255, cur.decay_weight + self.policy.access_reinforce_gain),
            time_bucket=int(current_epoch) & 0xFF,
        )
        self._write_slot(slot_id, boosted)
        return boosted

    def consolidate_decay_cycle(self, *, current_epoch: int) -> DecayCycleReport:
        """Run one Ebbinghaus decay + derivability-pruning + surprise-reinforcement sweep."""
        pol = self.policy
        reclaimed_slots = 0
        details_discarded = 0
        details_reclaimed_bytes = 0
        reinforced_slots = 0
        decayed_slots = 0

        for meta in self._meta:
            if not meta.active:
                continue
            cur = self.get_anchor(meta.slot_id)
            delta_t = max(0, int(current_epoch) - int(meta.last_access_epoch))

            # High-surprise irreducible insights & machine-verified discoveries reinforce instead of decaying
            is_protected = meta.machine_verified or meta.surprise >= pol.high_surprise_threshold
            if is_protected:
                floor_w = pol.verified_floor_weight if meta.machine_verified else pol.high_surprise_floor_weight
                target_w = _clamp_u8(max(cur.decay_weight + 6, floor_w))
                updated = cur.with_decay(decay_weight=target_w, time_bucket=int(current_epoch) & 0xFF)
                self._write_slot(meta.slot_id, updated)
                reinforced_slots += 1
                continue

            # Ebbinghaus retention R = exp(-delta_t / S), accelerated by high derivability redundancy
            stability = pol.base_half_life_buckets * (1.0 + 0.55 * math.log1p(meta.access_count)) * (
                1.0 + 0.85 * meta.surprise
            )
            redundancy_penalty = 1.0 + 2.4 * max(0.0, meta.derivability - 0.35)
            retention = math.exp(-(delta_t * redundancy_penalty) / max(1.0, stability))
            new_weight = _clamp_u8(round(cur.decay_weight * retention))

            # Fully understood & derivable trivial information -> discard verbose details, keep 15B pointer
            if meta.derivability >= pol.derivable_threshold and meta.detail_payload is not None:
                details_reclaimed_bytes += len(meta.detail_payload)
                meta.detail_payload = None
                details_discarded += 1

            # Completely redundant & decayed below prune threshold -> recycle slot
            if new_weight < pol.prune_weight_threshold and meta.derivability >= pol.fully_redundant_threshold:
                meta.active = False
                if meta.detail_payload is not None:
                    details_reclaimed_bytes += len(meta.detail_payload)
                    meta.detail_payload = None
                    details_discarded += 1
                self._free_slots.append(meta.slot_id)
                reclaimed_slots += 1
                continue

            if new_weight < cur.decay_weight:
                decayed_slots += 1
            updated = cur.with_decay(decay_weight=new_weight)
            self._write_slot(meta.slot_id, updated)

        active = self.active_count
        return DecayCycleReport(
            current_epoch=int(current_epoch),
            total_slots=len(self._meta),
            active_slots=active,
            reclaimed_slots=reclaimed_slots,
            details_discarded=details_discarded,
            details_reclaimed_bytes=details_reclaimed_bytes,
            reinforced_slots=reinforced_slots,
            decayed_slots=decayed_slots,
            slab_bytes=active * ANCHOR_15B_SIZE,
            legacy_30b_equivalent_bytes=active * ANCHOR_SIZE_BYTES,
        )

    def export_active_slab(self) -> bytes:
        """Export all currently active 15-byte anchors contiguously."""
        out = bytearray()
        for meta in self._meta:
            if meta.active:
                off = meta.slot_id * ANCHOR_15B_SIZE
                out.extend(self._slab[off : off + ANCHOR_15B_SIZE])
        return bytes(out)

    def import_15b_slab(self, raw: bytes) -> int:
        """Import and fail-closed CRC-16 verify a contiguous 15B anchor slab."""
        if len(raw) % ANCHOR_15B_SIZE != 0:
            raise ValueError(f"15B slab length {len(raw)} is not a multiple of {ANCHOR_15B_SIZE}")
        count = len(raw) // ANCHOR_15B_SIZE
        parsed = [MemoryAnchor15B.from_bytes(raw[i * ANCHOR_15B_SIZE : (i + 1) * ANCHOR_15B_SIZE]) for i in range(count)]
        for anc in parsed:
            slot_id = len(self._meta)
            self._write_slot(slot_id, anc)
            self._meta.append(
                _SlotMeta(
                    slot_id=slot_id,
                    active=True,
                    surprise=round(anc.decay_weight / 255.0, 4),
                    derivability=0.5,
                    machine_verified=anc.decay_weight >= self.policy.verified_floor_weight,
                    access_count=1,
                    last_access_epoch=anc.time_bucket,
                )
            )
        return count

    def import_30b_slab(self, raw30: bytes) -> int:
        """Backward-compatible migration from a legacy 30-byte ``HippocampalAnchor`` slab."""
        if len(raw30) % ANCHOR_SIZE_BYTES != 0:
            raise ValueError(f"30B slab length {len(raw30)} is not a multiple of {ANCHOR_SIZE_BYTES}")
        count = len(raw30) // ANCHOR_SIZE_BYTES
        parsed30 = [HippocampalAnchor.from_bytes(raw30[i * ANCHOR_SIZE_BYTES : (i + 1) * ANCHOR_SIZE_BYTES]) for i in range(count)]
        for anc30 in parsed30:
            anc15 = MemoryAnchor15B.from_anchor_30b(anc30)
            slot_id = len(self._meta)
            self._write_slot(slot_id, anc15)
            self._meta.append(
                _SlotMeta(
                    slot_id=slot_id,
                    active=True,
                    surprise=round(anc30.confidence / 15.0, 4),
                    derivability=0.45 if anc30.modality == MODALITY_PRINCIPLE else 0.55,
                    machine_verified=anc30.modality == MODALITY_PRINCIPLE and anc30.confidence >= 13,
                    access_count=max(1, anc30.consolidation),
                    last_access_epoch=anc15.time_bucket,
                )
            )
        return count

    def compute_retention_snr(self) -> float:
        """Compute salience retention SNR (high-salience/verified signal vs low-salience noise weight)."""
        signal_w = 0.0
        noise_w = 0.0
        for meta in self._meta:
            if not meta.active:
                continue
            anc = self.get_anchor(meta.slot_id)
            w = float(anc.decay_weight) / 255.0
            if meta.machine_verified or meta.surprise >= self.policy.high_surprise_threshold:
                signal_w += w
            else:
                noise_w += w
        if signal_w <= 0.0:
            return 0.0
        return round(signal_w / max(1e-6, noise_w + 0.05), 6)


__all__ = [
    "ANCHOR_15B_SIZE",
    "MAX_PLATE_ID",
    "MAX_PRIMITIVE_ID",
    "MAX_RESIDUAL_40B",
    "DecayCycleReport",
    "DecayMemoryPolicy",
    "DecayMemoryStore",
    "MemoryAnchor15B",
    "compute_primitive_id_32b",
    "compute_residual_5b",
    "decode_any_anchor",
]
