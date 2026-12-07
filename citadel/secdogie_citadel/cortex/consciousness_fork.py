"""Consciousness Forking & Lossless Zero-Trust Merging Protocol (Milestone 101-B).

Enables lightweight cellular splitting of SecDogie's continuous stream into
role-specialized concurrent forks (``PRIMARY_SELF``, ``DEEP_REASONER``,
``ADVERSARIAL_CRITIC``, ``EXTERNAL_INDEXER``, ``AMBIENT_OBSERVER``):
  - **``fork()``**: clones ONLY a compact ``< 4 KB`` ``ForkSeedPacket`` (30B
    CRC-16 ``HippocampalAnchor``, top-K compact 16K basis indices, task boundary,
    and HLC clock — zero multi-GB shard copying) plus an isolated ``Agentic-TTT``
    fast-weight sandbox (``MuPCNetwork`` snapshot copy) so concurrent forks never
    contaminate one another or the primary consciousness stream.
  - **``merge()``**: verifies every incoming ``ForkDeltaEnvelope`` via Ed25519
    signature against an **explicit non-empty ``Allowlist``** (fail-closed R6),
    validates payload SHA-256 and 30B anchor CRC-16-CCITT, enforces deterministic
    priority merging (``verified_inference > user_grounding > probe > unknown``
    + HLC causal order), accepts ONLY machine-verified discoveries (``verified=True``,
    64-hex ``proof_hash``, ``cases_verified >= 1``), and keeps ONLY negative
    constraints from refuted/failed forks before cleanly recycling them.

Strictly obeys Red Lines R1–R7 (zero regex, zero pixels, zero pretrained weights).
"""
from __future__ import annotations

import copy
import hashlib
import json
import struct
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np

from .hippocampal_anchor import HippocampalAnchor
from .mupc_ttt import MuPCNetwork
from .self_model import SelfModel
from .socratic_arc import find_forbidden_pixel_key

try:
    from secdogie_identity import Allowlist, sign_payload, verify_payload
except ImportError:  # pragma: no cover - isolated import fallback
    Allowlist = None  # type: ignore[assignment,misc]
    sign_payload = None  # type: ignore[assignment]
    verify_payload = None  # type: ignore[assignment]

MAX_FORK_SEED_BYTES = 4096
_TOP_K_COMPACT_INDICES = 64  # 64 * (u16 idx + i8 quant val) = 192 bytes (<< 4 KB)


def _sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return hashlib.sha256(raw).hexdigest()


def _pack_compact_coord_16k(vec: np.ndarray, *, top_k: int = _TOP_K_COMPACT_INDICES) -> str:
    """Compress a 16K float32 coordinate into ``top_k`` sparse ``(u16, i8)`` entries (<= 192 B)."""
    arr = np.asarray(vec, dtype=np.float32).ravel()
    if arr.size == 0:
        return ""
    k = min(max(1, int(top_k)), arr.size)
    abs_a = np.abs(arr)
    if float(abs_a.max()) <= 1e-8:
        return ""
    idxs = np.argpartition(-abs_a, k - 1)[:k]
    idxs = idxs[np.argsort(-abs_a[idxs])]
    scale = float(abs_a[idxs[0]])
    buf = bytearray()
    for idx in idxs:
        v = float(arr[int(idx)]) / scale
        qv = max(-127, min(127, int(round(v * 127.0))))
        if qv == 0:
            continue
        buf.extend(struct.pack("<Hb", int(idx) & 0xFFFF, qv))
    return bytes(buf).hex()


class ConsciousnessRole(str, Enum):
    """Specialized concurrent consciousness fork roles."""

    PRIMARY_SELF = "primary_self"
    DEEP_REASONER = "deep_reasoner"
    ADVERSARIAL_CRITIC = "adversarial_critic"
    EXTERNAL_INDEXER = "external_indexer"
    AMBIENT_OBSERVER = "ambient_observer"


@dataclass(frozen=True)
class ForkSeedPacket:
    """Compact ``< 4 KB`` fork initialization payload (never copies GB-scale shards)."""

    fork_id: str
    parent_node_id: str
    role: ConsciousnessRole
    self_anchor_30b_hex: str
    coord_16k_compact_hex: str
    task_boundary: dict[str, Any]
    hlc_ts: int
    created_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "secdogie.fork_seed.v1",
            "fork_id": self.fork_id,
            "parent_node_id": self.parent_node_id,
            "role": self.role.value,
            "self_anchor_30b_hex": self.self_anchor_30b_hex,
            "coord_16k_compact_hex": self.coord_16k_compact_hex,
            "task_boundary": dict(self.task_boundary),
            "hlc_ts": int(self.hlc_ts),
            "created_at": round(float(self.created_at), 3),
        }

    def wire_bytes(self) -> int:
        return len(json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=True).encode())


@dataclass
class ConsciousnessFork:
    """Isolated runtime fork with its own ``fork_id`` and fast-weight ``Agentic-TTT`` sandbox."""

    fork_id: str
    role: ConsciousnessRole
    seed: ForkSeedPacket
    fast_net: MuPCNetwork | None = None
    active: bool = True
    created_at: float = field(default_factory=time.time)

    def recycle(self) -> None:
        self.active = False
        self.fast_net = None


@dataclass(frozen=True)
class ForkDeltaEnvelope:
    """Signed delta returned by a finished or refuted fork for zero-trust merging."""

    fork_id: str
    role: str
    origin_node_id: str
    origin_did: str
    hlc_ts: int
    status: str  # "verified" | "refuted" | "aborted" | "partial"
    verified_discoveries: tuple[dict[str, Any], ...] = ()
    negative_constraints: tuple[dict[str, Any], ...] = ()
    belief_deltas: tuple[dict[str, Any], ...] = ()
    anchor_30b_hexes: tuple[str, ...] = ()
    payload_sha256: str = ""
    signature_envelope: dict[str, Any] | None = None

    def core_body(self) -> dict[str, Any]:
        return {
            "schema": "secdogie.fork_delta.v1",
            "fork_id": self.fork_id,
            "role": self.role,
            "origin_node_id": self.origin_node_id,
            "origin_did": self.origin_did,
            "hlc_ts": int(self.hlc_ts),
            "status": self.status,
            "verified_discoveries": [dict(d) for d in self.verified_discoveries],
            "negative_constraints": [dict(n) for n in self.negative_constraints],
            "belief_deltas": [dict(b) for b in self.belief_deltas],
            "anchor_30b_hexes": list(self.anchor_30b_hexes),
        }

    def signing_body(self) -> dict[str, Any]:
        digest = self.payload_sha256 or _sha256_canonical(self.core_body())
        return {
            "kind": "fork_delta_envelope_v1",
            "fork_id": self.fork_id,
            "role": self.role,
            "origin_node_id": self.origin_node_id,
            "hlc_ts": int(self.hlc_ts),
            "status": self.status,
            "payload_sha256": digest,
        }

    def to_dict(self) -> dict[str, Any]:
        d = self.core_body()
        d["payload_sha256"] = self.payload_sha256
        d["signature_envelope"] = dict(self.signature_envelope) if self.signature_envelope is not None else None
        return d

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ForkDeltaEnvelope:
        raw_sig = data.get("signature_envelope")
        return cls(
            fork_id=str(data["fork_id"]),
            role=str(data["role"]),
            origin_node_id=str(data.get("origin_node_id", "")),
            origin_did=str(data.get("origin_did", "")),
            hlc_ts=int(data.get("hlc_ts", 0)),
            status=str(data.get("status", "partial")),
            verified_discoveries=tuple(dict(x) for x in data.get("verified_discoveries", ())),
            negative_constraints=tuple(dict(x) for x in data.get("negative_constraints", ())),
            belief_deltas=tuple(dict(x) for x in data.get("belief_deltas", ())),
            anchor_30b_hexes=tuple(str(x) for x in data.get("anchor_30b_hexes", ())),
            payload_sha256=str(data.get("payload_sha256", "")),
            signature_envelope=dict(raw_sig) if isinstance(raw_sig, Mapping) else None,
        )


@dataclass(frozen=True)
class ForkMergeReport:
    accepted: bool
    reason: str
    fork_id: str
    signer_did: str = ""
    added_discoveries: int = 0
    rejected_discoveries: int = 0
    added_negatives: int = 0
    merged_beliefs: int = 0
    added_anchors: int = 0
    recycled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "reason": self.reason,
            "fork_id": self.fork_id,
            "signer_did": self.signer_did,
            "added_discoveries": self.added_discoveries,
            "rejected_discoveries": self.rejected_discoveries,
            "added_negatives": self.added_negatives,
            "merged_beliefs": self.merged_beliefs,
            "added_anchors": self.added_anchors,
            "recycled": self.recycled,
        }


def _is_machine_verified_discovery(item: Mapping[str, Any]) -> bool:
    if not bool(item.get("verified", False)):
        return False
    ph = str(item.get("proof_hash", "")).strip().lower()
    if len(ph) != 64:
        return False
    if any(ch not in "0123456789abcdef" for ch in ph):
        return False
    return int(item.get("cases_verified", 0)) >= 1


class ConsciousnessForkManager:
    """Manages lifecycle, isolated fast weights, and zero-trust merging of consciousness forks."""

    def __init__(
        self,
        *,
        node_id: str = "node-local",
        self_model: SelfModel | None = None,
        primary_mupc: MuPCNetwork | None = None,
        max_active_forks: int = 16,
    ) -> None:
        self.node_id = node_id
        self.self_model = self_model or SelfModel(node_id=node_id)
        self.primary_mupc = primary_mupc
        self.max_active_forks = max(1, int(max_active_forks))
        self._lock = threading.RLock()
        self._seq = 0
        self._hlc_ts = self.self_model.hlc_ts
        self._active_forks: dict[str, ConsciousnessFork] = {}
        self._verified_discoveries: dict[str, dict[str, Any]] = {}
        self._negative_constraints: dict[str, dict[str, Any]] = {}
        self._merged_anchors: dict[str, bytes] = {}
        self._recycled_count = 0

    @property
    def active_fork_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._active_forks.keys())

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active_forks)

    @property
    def recycled_count(self) -> int:
        return self._recycled_count

    def verified_discoveries(self) -> tuple[dict[str, Any], ...]:
        with self._lock:
            return tuple(dict(v) for v in self._verified_discoveries.values())

    def negative_constraints(self) -> tuple[dict[str, Any], ...]:
        with self._lock:
            return tuple(dict(v) for v in self._negative_constraints.values())

    def merged_anchor_hexes(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._merged_anchors.keys())

    def fork(
        self,
        role: ConsciousnessRole | str,
        *,
        task_boundary: Mapping[str, Any] | None = None,
        hlc_ts: int | None = None,
    ) -> ConsciousnessFork:
        """Spawn a lightweight ``< 4 KB`` fork with an independent fast-weight sandbox."""
        role_enum = role if isinstance(role, ConsciousnessRole) else ConsciousnessRole(str(role))
        boundary = dict(task_boundary or {})
        bad_px = find_forbidden_pixel_key(boundary)
        if bad_px is not None:
            raise ValueError(f"R3 violation: pixel field {bad_px!r} disallowed in task_boundary")

        with self._lock:
            if len(self._active_forks) >= self.max_active_forks:
                raise RuntimeError(f"max_active_forks ({self.max_active_forks}) reached")
            self._seq += 1
            ts = max(self._hlc_ts + 1, self.self_model.hlc_ts, int(hlc_ts or 0))
            self._hlc_ts = ts
            fid = (
                f"fork-{role_enum.value[:4]}-"
                f"{hashlib.blake2b(f'{self.node_id}:{role_enum.value}:{self._seq}:{ts}'.encode(), digest_size=6).hexdigest()}"
            )
            compact_hex = _pack_compact_coord_16k(self.self_model.self_coord_16k)
            seed = ForkSeedPacket(
                fork_id=fid,
                parent_node_id=self.node_id,
                role=role_enum,
                self_anchor_30b_hex=self.self_model.self_anchor_30b_hex,
                coord_16k_compact_hex=compact_hex,
                task_boundary=boundary,
                hlc_ts=ts,
                created_at=time.time(),
            )
            if seed.wire_bytes() >= MAX_FORK_SEED_BYTES:
                raise ValueError(
                    f"ForkSeedPacket exceeds {MAX_FORK_SEED_BYTES}B limit ({seed.wire_bytes()}B); trim task_boundary"
                )
            isolated_net = copy.deepcopy(self.primary_mupc) if self.primary_mupc is not None else None
            fk = ConsciousnessFork(fork_id=fid, role=role_enum, seed=seed, fast_net=isolated_net)
            self._active_forks[fid] = fk
            return fk

    def build_delta(
        self,
        fork: ConsciousnessFork,
        *,
        identity: Any | None = None,
        status: str = "verified",
        verified_discoveries: Sequence[Mapping[str, Any]] = (),
        negative_constraints: Sequence[Mapping[str, Any]] = (),
        belief_deltas: Sequence[Mapping[str, Any]] = (),
        anchor_30b_hexes: Sequence[str] = (),
        hlc_ts: int | None = None,
    ) -> ForkDeltaEnvelope:
        """Build and optionally Ed25519-sign a ``ForkDeltaEnvelope`` for ``fork``."""
        ts = max(fork.seed.hlc_ts + 1, int(hlc_ts or 0))
        origin_did = str(getattr(identity, "did", "")) if identity is not None else ""
        draft = ForkDeltaEnvelope(
            fork_id=fork.fork_id,
            role=fork.role.value,
            origin_node_id=self.node_id,
            origin_did=origin_did,
            hlc_ts=ts,
            status=status,
            verified_discoveries=tuple(dict(d) for d in verified_discoveries),
            negative_constraints=tuple(dict(n) for n in negative_constraints),
            belief_deltas=tuple(dict(b) for b in belief_deltas),
            anchor_30b_hexes=tuple(str(h).lower() for h in anchor_30b_hexes),
        )
        digest = _sha256_canonical(draft.core_body())
        signed_env = None
        if identity is not None and sign_payload is not None:
            body = {**draft.signing_body(), "payload_sha256": digest}
            signed_env = sign_payload(identity, body)
        return ForkDeltaEnvelope(
            fork_id=draft.fork_id,
            role=draft.role,
            origin_node_id=draft.origin_node_id,
            origin_did=draft.origin_did,
            hlc_ts=draft.hlc_ts,
            status=draft.status,
            verified_discoveries=draft.verified_discoveries,
            negative_constraints=draft.negative_constraints,
            belief_deltas=draft.belief_deltas,
            anchor_30b_hexes=draft.anchor_30b_hexes,
            payload_sha256=digest,
            signature_envelope=signed_env,
        )

    def merge(
        self,
        envelope: ForkDeltaEnvelope | Mapping[str, Any],
        *,
        allowed_dids: set[str] | None,
        require_signature: bool = True,
    ) -> ForkMergeReport:
        """Verify explicit ``Allowlist`` signature and merge fork deltas without loss or poisoning."""
        env = envelope if isinstance(envelope, ForkDeltaEnvelope) else ForkDeltaEnvelope.from_dict(envelope)

        # R3 pixel field rejection
        bad_px = find_forbidden_pixel_key(env.core_body())
        if bad_px is not None:
            return ForkMergeReport(False, f"r3_pixel_field_blocked:{bad_px}", env.fork_id)

        # Integrity digest check
        expected_digest = _sha256_canonical(env.core_body())
        if env.payload_sha256 != expected_digest:
            return ForkMergeReport(False, "payload_sha256_mismatch", env.fork_id)

        # Zero-trust Ed25519 verification with explicit non-empty Allowlist (R6)
        signer_did = ""
        if require_signature:
            if not allowed_dids:
                return ForkMergeReport(False, "empty_allowlist", env.fork_id)
            if env.signature_envelope is None:
                return ForkMergeReport(False, "missing_signature", env.fork_id)
            if verify_payload is None or Allowlist is None:
                return ForkMergeReport(False, "identity_module_unavailable", env.fork_id)
            ok, signer = verify_payload(env.signature_envelope, allowlist=Allowlist(allowed_dids))
            if not ok or not signer:
                return ForkMergeReport(False, "untrusted_or_invalid_signature", env.fork_id)
            expected_sig_body = env.signing_body()
            for k, v in expected_sig_body.items():
                if env.signature_envelope.get(k) != v:
                    return ForkMergeReport(False, f"signed_body_mismatch:{k}", env.fork_id)
            signer_did = signer

        # Validate every 30B CRC-16-CCITT HippocampalAnchor before mutating state
        parsed_anchors: list[tuple[str, bytes]] = []
        for hx in env.anchor_30b_hexes:
            try:
                raw = bytes.fromhex(hx)
                if len(raw) != 30:
                    return ForkMergeReport(False, "invalid_anchor_length", env.fork_id, signer_did=signer_did)
                HippocampalAnchor.from_bytes(raw)
                parsed_anchors.append((hx.lower(), raw))
            except ValueError:
                return ForkMergeReport(False, "invalid_anchor_crc16", env.fork_id, signer_did=signer_did)

        with self._lock:
            self._hlc_ts = max(self._hlc_ts, env.hlc_ts)
            added_neg = 0
            for neg in env.negative_constraints:
                sig = str(neg.get("ast_signature") or neg.get("signature") or _sha256_canonical(neg)[:24])
                if sig not in self._negative_constraints:
                    self._negative_constraints[sig] = dict(neg)
                    added_neg += 1

            added_disc = 0
            rejected_disc = 0
            merged_beliefs = 0
            added_anchors = 0

            # Refuted/aborted forks contribute ONLY negative constraints, never discoveries/beliefs!
            if env.status not in ("refuted", "aborted"):
                for disc in env.verified_discoveries:
                    if not _is_machine_verified_discovery(disc):
                        rejected_disc += 1
                        sig = str(disc.get("ast_signature") or _sha256_canonical(disc)[:24])
                        if sig not in self._negative_constraints:
                            self._negative_constraints[sig] = {
                                "ast_signature": sig,
                                "reason": "unverified_fork_claim_rejected",
                                "fork_id": env.fork_id,
                            }
                            added_neg += 1
                        continue
                    did = str(disc.get("discovery_id") or disc["proof_hash"][:16])
                    sig = str(disc.get("ast_signature") or "")
                    if sig and sig in self._negative_constraints:
                        rejected_disc += 1
                        continue
                    if did not in self._verified_discoveries:
                        self._verified_discoveries[did] = dict(disc)
                        added_disc += 1

                if env.belief_deltas:
                    merged_beliefs = self.self_model.merge_delta(env.belief_deltas, persist=True)

                for hx, raw in parsed_anchors:
                    if hx not in self._merged_anchors:
                        self._merged_anchors[hx] = raw
                        added_anchors += 1
            else:
                rejected_disc = len(env.verified_discoveries)

            recycled = False
            fk = self._active_forks.pop(env.fork_id, None)
            if fk is not None:
                fk.recycle()
                self._recycled_count += 1
                recycled = True

            return ForkMergeReport(
                accepted=True,
                reason="merged_negatives_only" if env.status in ("refuted", "aborted") else "merged_verified",
                fork_id=env.fork_id,
                signer_did=signer_did,
                added_discoveries=added_disc,
                rejected_discoveries=rejected_disc,
                added_negatives=added_neg,
                merged_beliefs=merged_beliefs,
                added_anchors=added_anchors,
                recycled=recycled,
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "node_id": self.node_id,
                "hlc_ts": self._hlc_ts,
                "active_forks": [
                    {"fork_id": f.fork_id, "role": f.role.value, "seed_bytes": f.seed.wire_bytes(), "hlc_ts": f.seed.hlc_ts}
                    for f in self._active_forks.values()
                ],
                "recycled_count": self._recycled_count,
                "verified_discoveries": len(self._verified_discoveries),
                "negative_constraints": len(self._negative_constraints),
                "merged_anchors": len(self._merged_anchors),
            }


__all__ = [
    "MAX_FORK_SEED_BYTES",
    "ConsciousnessFork",
    "ConsciousnessForkManager",
    "ConsciousnessRole",
    "ForkDeltaEnvelope",
    "ForkMergeReport",
    "ForkSeedPacket",
]
