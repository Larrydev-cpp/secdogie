"""Hybrid Logical Clock (48-bit) + Content-Addressed Merkle-DAG for 30-Byte HippocampalAnchor Sync.

Guarantees **commutative, idempotent, zero-conflict offline relay convergence**:
When Node 4 runs completely offline from ``Last Record`` (continuing tasks and Synthetic Sleep),
each new memory is recorded as a 30-byte ``HippocampalAnchor`` tagged with a 48-bit HLC.
Upon reconnection to Nodes 1–3, peers exchange compact 8-byte Merkle roots / anchor IDs and
transfer ONLY the missing 30-byte anchors (zero full-state overwrite, zero merge conflicts).
"""
from __future__ import annotations

import hashlib
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from secdogie_citadel.cortex import (
    ANCHOR_SIZE_BYTES,
    HippocampalAnchor,
    pack_causal_epoch_6b,
    unpack_causal_epoch_6b,
)


class HybridLogicalClock:
    """Monotonic 48-bit Hybrid Logical Clock packed into 6 bytes for ``HippocampalAnchor.causal_epoch``."""

    def __init__(self, *, node_tag: int = 0, now_sec_fn=None) -> None:
        self._physical: int = 0
        self._logical: int = 0
        self.node_tag: int = int(node_tag) & 0xFF
        self._now = now_sec_fn or (lambda: int(time.time()))

    @property
    def physical(self) -> int:
        return self._physical

    @property
    def logical(self) -> int:
        return self._logical

    def tick(self, *, parent_tag: int | None = None) -> bytes:
        """Advance local clock monotonically and return a 6-byte causal_epoch."""
        wall = int(self._now()) & 0xFFFFFFFF
        if wall > self._physical:
            self._physical = wall
            self._logical = 0
        else:
            self._logical = (self._logical + 1) & 0xFF
            if self._logical == 0:
                self._physical = (self._physical + 1) & 0xFFFFFFFF
        tag = self.node_tag if parent_tag is None else (int(parent_tag) & 0xFF)
        return pack_causal_epoch_6b(self._physical, self._logical, tag)

    def observe(self, remote_epoch_6b: bytes) -> tuple[int, int]:
        """Merge a remote 6-byte HLC timestamp so causal ordering is strictly preserved."""
        r_phys, r_log, _ = unpack_causal_epoch_6b(remote_epoch_6b)
        wall = int(self._now()) & 0xFFFFFFFF
        best_phys = max(wall, self._physical, r_phys)
        if best_phys == self._physical and best_phys == r_phys:
            self._logical = (max(self._logical, r_log) + 1) & 0xFF
        elif best_phys == self._physical:
            self._logical = (self._logical + 1) & 0xFF
        elif best_phys == r_phys:
            self._logical = (r_log + 1) & 0xFF
        else:
            self._logical = 0
        self._physical = best_phys
        return self._physical, self._logical


@dataclass(frozen=True)
class MergeReport:
    """Summary of one zero-conflict Merkle-DAG delta sync."""

    added: int
    duplicates_skipped: int
    corrupted_rejected: int
    total_anchors: int
    merkle_root_hex: str


class MerkleAnchorDAG:
    """Content-addressed, CRDT-convergent Merkle-DAG of 30-byte ``HippocampalAnchor`` records."""

    def __init__(self, *, clock: HybridLogicalClock | None = None) -> None:
        self.clock = clock or HybridLogicalClock()
        # Maps 16-hex anchor_id -> exact 30-byte verified wire payload
        self._anchors: dict[str, bytes] = {}
        # Causal order key: anchor_id -> (physical_32b, logical_8b, anchor_id)
        self._order: dict[str, tuple[int, int, str]] = {}

    def __len__(self) -> int:
        return len(self._anchors)

    @property
    def total_bytes(self) -> int:
        return len(self._anchors) * ANCHOR_SIZE_BYTES

    def anchor_ids(self) -> frozenset[str]:
        return frozenset(self._anchors.keys())

    def add_anchor(self, anchor: HippocampalAnchor) -> tuple[str, bool]:
        """Insert a verified 30-byte anchor; returns ``(anchor_id, is_new)``."""
        raw = anchor.to_bytes()
        aid = anchor.digest_hex()
        if aid in self._anchors:
            return aid, False
        phys, log_c, _ = unpack_causal_epoch_6b(anchor.causal_epoch)
        self._anchors[aid] = raw
        self._order[aid] = (phys, log_c, aid)
        self.clock.observe(anchor.causal_epoch)
        return aid, True

    def add_raw_anchor(self, raw_30b: bytes) -> tuple[str, bool]:
        """Validate CRC-16 fail-closed and insert raw 30-byte anchor bytes."""
        anc = HippocampalAnchor.from_bytes(raw_30b)
        return self.add_anchor(anc)

    def ordered_anchors(self) -> list[HippocampalAnchor]:
        """Deterministic total causal order across all synced devices."""
        ids = sorted(self._anchors.keys(), key=lambda k: self._order[k])
        return [HippocampalAnchor.from_bytes(self._anchors[k]) for k in ids]

    def root_hash_bytes(self) -> bytes:
        """Compact 8-byte deterministic Merkle root (order-independent across peers)."""
        if not self._anchors:
            return bytes(8)
        h = hashlib.blake2b(digest_size=8, person=b"sd-mdag1")
        for aid in sorted(self._anchors.keys()):
            h.update(self._anchors[aid])
        return h.digest()

    def root_hash_hex(self) -> str:
        return self.root_hash_bytes().hex()

    def delta_for_peer(self, peer_known_ids: Iterable[str]) -> list[bytes]:
        """Return ONLY the missing 30-byte anchors a peer does not yet have."""
        known = set(peer_known_ids)
        missing_ids = sorted((k for k in self._anchors if k not in known), key=lambda k: self._order[k])
        return [self._anchors[k] for k in missing_ids]

    def merge_raw_anchors(self, incoming: Sequence[bytes]) -> MergeReport:
        """Merge remote 30-byte anchors commutatively & idempotently (fail-closed on bad CRC)."""
        added = 0
        dups = 0
        bad = 0
        for raw in incoming:
            try:
                _aid, is_new = self.add_raw_anchor(raw)
                if is_new:
                    added += 1
                else:
                    dups += 1
            except ValueError:
                bad += 1
        return MergeReport(
            added=added,
            duplicates_skipped=dups,
            corrupted_rejected=bad,
            total_anchors=len(self._anchors),
            merkle_root_hex=self.root_hash_hex(),
        )

    def export_slab(self) -> bytes:
        """Concatenate all anchors in causal order into a raw 30B-per-entry binary slab."""
        ids = sorted(self._anchors.keys(), key=lambda k: self._order[k])
        return b"".join(self._anchors[k] for k in ids)

    @classmethod
    def from_slab(cls, raw_slab: bytes, *, clock: HybridLogicalClock | None = None) -> MerkleAnchorDAG:
        if len(raw_slab) % ANCHOR_SIZE_BYTES != 0:
            raise ValueError(f"invalid slab length {len(raw_slab)}")
        dag = cls(clock=clock)
        for off in range(0, len(raw_slab), ANCHOR_SIZE_BYTES):
            dag.add_raw_anchor(raw_slab[off : off + ANCHOR_SIZE_BYTES])
        return dag


__all__ = ["HybridLogicalClock", "MergeReport", "MerkleAnchorDAG"]
