"""Endogenous Coordinate Self-Model Driven by Active Inference (No Persona Scripts).

Replaces preset ``system_instructions`` and hardcoded identity monologues with
an explicit mathematical self-state grounded in:
  - ``self_coord_16k``: canonical 16K sparse/dense coordinate derived strictly
    from current beliefs & runtime observations.
  - ``self_anchor_30b``: 30-byte CRC-16-CCITT ``HippocampalAnchor`` snapshot.
  - ``beliefs``: structured ``dict[str, BeliefEntry]`` covering core endogenous
    dimensions (``identity.who``, ``environment.where``, ``boundary.capability``,
    ``relation.human``), initialized strictly to ``UNKNOWN`` with ``confidence=0.0``.
  - Epistemic entropy ``H_self`` & Expected Free Energy (EFE) evaluation:
      * ``environment.where`` and ``boundary.capability`` are resolved internally
        by ``MarkovBlanketProbe`` without disturbing the user.
      * ``identity.who`` and ``relation.human`` emit a structured ``InquiryIntent``
        ONLY when their epistemic entropy exceeds ``inquiry_entropy_threshold``
        (default ``0.75``) and outside cooldown; once grounded by the user and
        persisted, ``pending_inquiry()`` stays silent permanently (Anti-Theatrics R7).

Strictly obeys Red Lines R1–R7 (zero pretrained weights, zero regex, zero pixels,
zero hardcoded conversational/philosophical monologue scripts).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .hippocampal_anchor import (
    MODALITY_CONCEPT,
    HippocampalAnchor,
    RVQ16KQuantizer,
    pack_header_flags,
)
from .markov_blanket import (
    BlanketObservation,
    BoundaryShiftReport,
    detect_boundary_shift,
)

DIM_IDENTITY_WHO = "identity.who"
DIM_ENVIRONMENT_WHERE = "environment.where"
DIM_BOUNDARY_CAPABILITY = "boundary.capability"
DIM_RELATION_HUMAN = "relation.human"

CORE_SELF_DIMENSIONS: tuple[str, ...] = (
    DIM_IDENTITY_WHO,
    DIM_ENVIRONMENT_WHERE,
    DIM_BOUNDARY_CAPABILITY,
    DIM_RELATION_HUMAN,
)

USER_GROUNDABLE_DIMENSIONS: tuple[str, ...] = (
    DIM_IDENTITY_WHO,
    DIM_RELATION_HUMAN,
)

DEFAULT_DIMENSION_WEIGHTS: dict[str, float] = {
    DIM_IDENTITY_WHO: 0.35,
    DIM_ENVIRONMENT_WHERE: 0.25,
    DIM_BOUNDARY_CAPABILITY: 0.20,
    DIM_RELATION_HUMAN: 0.20,
}

SOURCE_UNKNOWN = "unknown"
SOURCE_PROBE = "probe"
SOURCE_USER_GROUNDING = "user_grounding"
SOURCE_VERIFIED_INFERENCE = "verified_inference"

VALID_SOURCE_KINDS: frozenset[str] = frozenset(
    {SOURCE_UNKNOWN, SOURCE_PROBE, SOURCE_USER_GROUNDING, SOURCE_VERIFIED_INFERENCE}
)

# Deterministic merge priority: machine-verified > human grounding > runtime probe > unknown
_SOURCE_PRIORITY: dict[str, int] = {
    SOURCE_UNKNOWN: 0,
    SOURCE_PROBE: 1,
    SOURCE_USER_GROUNDING: 2,
    SOURCE_VERIFIED_INFERENCE: 3,
}

DEFAULT_INQUIRY_ENTROPY_THRESHOLD = 0.75
DEFAULT_INQUIRY_COOLDOWN_S = 300.0


def _sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return hashlib.sha256(raw).hexdigest()


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def belief_entropy(confidence: float) -> float:
    """Monotonic epistemic uncertainty ``H(c) in [0, 1]`` where ``c=0 -> 1.0`` and ``c=1 -> 0.0``."""
    return round(1.0 - _clamp01(confidence), 6)


def binary_shannon_entropy(p: float) -> float:
    """Normalized binary Shannon entropy ``H_b(p) in [0, 1]`` (base 2)."""
    x = _clamp01(p)
    if x <= 1e-12 or x >= 1.0 - 1e-12:
        return 0.0
    return round(-(x * math.log2(x) + (1.0 - x) * math.log2(1.0 - x)), 6)


@dataclass(frozen=True)
class BeliefEntry:
    """One structured belief slot in ``SelfModel``."""

    dimension: str
    value: str = "UNKNOWN"
    confidence: float = 0.0
    source_kind: str = SOURCE_UNKNOWN
    hlc_ts: int = 0
    evidence_hash: str = ""
    updated_at: float = 0.0

    @property
    def entropy(self) -> float:
        return belief_entropy(self.confidence)

    @property
    def is_grounded(self) -> bool:
        return self.value != "UNKNOWN" and self.confidence >= 0.5 and self.source_kind != SOURCE_UNKNOWN

    def to_dict(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "value": self.value,
            "confidence": round(_clamp01(self.confidence), 6),
            "source_kind": self.source_kind,
            "hlc_ts": int(self.hlc_ts),
            "evidence_hash": self.evidence_hash,
            "updated_at": round(float(self.updated_at), 3),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BeliefEntry:
        sk = str(data.get("source_kind", SOURCE_UNKNOWN))
        if sk not in VALID_SOURCE_KINDS:
            sk = SOURCE_UNKNOWN
        return cls(
            dimension=str(data["dimension"]),
            value=str(data.get("value", "UNKNOWN")),
            confidence=_clamp01(float(data.get("confidence", 0.0))),
            source_kind=sk,
            hlc_ts=max(0, int(data.get("hlc_ts", 0))),
            evidence_hash=str(data.get("evidence_hash", "")),
            updated_at=float(data.get("updated_at", 0.0)),
        )


@dataclass(frozen=True)
class InquiryIntent:
    """Structured data-only proactive inquiry intent (never a canned monologue script)."""

    dimension: str
    entropy: float
    surprise: float
    confidence: float
    reason_code: str  # "ungrounded_identity" | "ungrounded_relation" | "boundary_amnesia"
    evidence_summary: dict[str, Any] = field(default_factory=dict)
    hlc_ts: int = 0
    expected_info_gain: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "entropy": round(float(self.entropy), 6),
            "surprise": round(float(self.surprise), 6),
            "confidence": round(float(self.confidence), 6),
            "reason_code": self.reason_code,
            "evidence_summary": dict(self.evidence_summary),
            "hlc_ts": int(self.hlc_ts),
            "expected_info_gain": round(float(self.expected_info_gain), 6),
        }


def _belief_outranks(incoming: BeliefEntry, existing: BeliefEntry | None) -> bool:
    """CRDT conflict resolution: verification priority > HLC causal order > confidence."""
    if existing is None:
        return True
    p_in = _SOURCE_PRIORITY.get(incoming.source_kind, 0)
    p_ex = _SOURCE_PRIORITY.get(existing.source_kind, 0)
    if p_in != p_ex:
        return p_in > p_ex
    if incoming.hlc_ts != existing.hlc_ts:
        return incoming.hlc_ts > existing.hlc_ts
    return incoming.confidence > existing.confidence


class SelfModel:
    """Persistent, mathematically driven endogenous self-model with 16K coord & 30B anchor."""

    def __init__(
        self,
        *,
        node_id: str = "node-local",
        storage_path: str | Path | None = None,
        quantizer: RVQ16KQuantizer | None = None,
        weights: Mapping[str, float] | None = None,
        inquiry_entropy_threshold: float = DEFAULT_INQUIRY_ENTROPY_THRESHOLD,
        inquiry_cooldown_s: float = DEFAULT_INQUIRY_COOLDOWN_S,
        now_fn=None,
    ) -> None:
        self.node_id = node_id
        self.storage_path = Path(storage_path) if storage_path is not None else None
        self.quantizer = quantizer or RVQ16KQuantizer(codebook_size=64, seed=16384)
        self.weights: dict[str, float] = dict(DEFAULT_DIMENSION_WEIGHTS)
        if weights is not None:
            for k, v in weights.items():
                if float(v) > 0.0:
                    self.weights[str(k)] = float(v)
        self.inquiry_entropy_threshold = _clamp01(inquiry_entropy_threshold)
        self.inquiry_cooldown_s = max(0.0, float(inquiry_cooldown_s))
        self._now_fn = now_fn or time.time
        self._hlc_ts: int = 0
        self.last_observation: BlanketObservation | None = None
        self.last_shift: BoundaryShiftReport | None = None
        self._surprise_by_dim: dict[str, float] = {d: 0.0 for d in CORE_SELF_DIMENSIONS}
        self._last_inquiry_ts: dict[str, float] = {}
        self._inquiry_count: dict[str, int] = {}
        self.beliefs: dict[str, BeliefEntry] = {
            dim: BeliefEntry(dimension=dim, value="UNKNOWN", confidence=0.0, source_kind=SOURCE_UNKNOWN, hlc_ts=0)
            for dim in CORE_SELF_DIMENSIONS
        }
        self._self_coord_16k: np.ndarray = np.zeros(16384, dtype=np.float32)
        self._self_anchor_30b: bytes = b""
        if self.storage_path is not None and self.storage_path.is_file():
            self.load()
        else:
            self._recompute_coordinate_and_anchor()

    def _next_hlc(self, explicit: int | None = None) -> int:
        if explicit is not None and int(explicit) > self._hlc_ts:
            self._hlc_ts = int(explicit)
        else:
            self._hlc_ts += 1
        return self._hlc_ts

    @property
    def hlc_ts(self) -> int:
        return self._hlc_ts

    @property
    def self_coord_16k(self) -> np.ndarray:
        return self._self_coord_16k

    @property
    def self_anchor_30b(self) -> bytes:
        return self._self_anchor_30b

    @property
    def self_anchor_30b_hex(self) -> str:
        return self._self_anchor_30b.hex()

    def _canonical_state_descriptor(self) -> str:
        parts = [f"node={self.node_id}"]
        for dim in sorted(self.beliefs.keys()):
            b = self.beliefs[dim]
            parts.append(f"{dim}={b.value}:{b.confidence:.2f}:{b.source_kind}")
        if self.last_observation is not None:
            parts.append(f"sig={self.last_observation.container_signature[:16]}")
        return " | ".join(parts)

    def _recompute_coordinate_and_anchor(self) -> None:
        desc = self._canonical_state_descriptor()
        self._self_coord_16k = np.asarray(self.quantizer.project_text_16k(desc), dtype=np.float32)
        tmp = self.quantizer.encode_text(desc, modality=MODALITY_CONCEPT, consolidation=4, snapshot_ver=1)
        conf_nibble = max(0, min(15, int(round((1.0 - self.epistemic_entropy()) * 15))))
        epoch_6b = int(self._hlc_ts & 0xFFFFFFFFFFFF).to_bytes(6, "big")
        anc = HippocampalAnchor(
            header_flags=pack_header_flags(modality=MODALITY_CONCEPT, confidence=conf_nibble, consolidation=4),
            rvq_codes=tmp.rvq_codes,
            causal_epoch=epoch_6b,
            snapshot_ver=1,
            activation_seed=tmp.activation_seed,
        )
        self._self_anchor_30b = anc.to_bytes()

    def dimension_entropy(self, dimension: str) -> float:
        entry = self.beliefs.get(dimension)
        if entry is None:
            return 1.0
        return entry.entropy

    def dimension_surprise(self, dimension: str) -> float:
        return round(_clamp01(self._surprise_by_dim.get(dimension, 0.0)), 6)

    def epistemic_entropy(self, dimensions: Sequence[str] | None = None) -> float:
        """Weighted average epistemic entropy ``H_self = sum(w_d * (1 - c_d)) / sum(w_d)``."""
        dims = tuple(dimensions) if dimensions is not None else tuple(self.weights.keys())
        num = 0.0
        den = 0.0
        for d in dims:
            w = float(self.weights.get(d, 0.1))
            num += w * self.dimension_entropy(d)
            den += w
        if den <= 1e-12:
            return 0.0
        return round(num / den, 6)

    def current_surprise(self) -> float:
        if not self._surprise_by_dim:
            return 0.0
        return round(max(self._surprise_by_dim.values()), 6)

    def expected_free_energy(self, action: str, *, dimension: str = DIM_IDENTITY_WHO) -> float:
        """Compute Active Inference Expected Free Energy ``G(action)`` (lower = better)."""
        h_dim = self.dimension_entropy(dimension)
        h_all = self.epistemic_entropy()
        surp = self.current_surprise()
        if action == "internal_probe":
            # High expected info gain on probe-resolvable dimensions, negligible pragmatic cost
            resolvable = 0.85 if dimension in (DIM_ENVIRONMENT_WHERE, DIM_BOUNDARY_CAPABILITY) else 0.05
            info_gain = h_dim * resolvable
            pragmatic_cost = 0.05
            return round(h_all + pragmatic_cost - info_gain, 6)
        if action == "inquire_human":
            # Only yields net negative G delta when human-groundable entropy is genuinely high
            resolvable = 0.88 if dimension in USER_GROUNDABLE_DIMENSIONS else 0.10
            info_gain = h_dim * resolvable
            interruption_cost = 0.42
            return round(h_all + interruption_cost - info_gain, 6)
        if action == "fork_consciousness":
            info_gain = min(0.60, 0.45 * surp + 0.35 * h_all)
            compute_cost = 0.25
            return round(h_all + compute_cost - info_gain, 6)
        # proceed_autonomous
        return round(h_all + 0.30 * surp, 6)

    def observe_blanket(
        self,
        obs: BlanketObservation,
        *,
        hlc_ts: int | None = None,
        amnesia_reset: bool = False,
        persist: bool = True,
    ) -> tuple[BoundaryShiftReport, list[str]]:
        """Update internal boundary beliefs directly from a real ``MarkovBlanketProbe`` reading.

        Automatically resolves ``environment.where`` and ``boundary.capability`` internally
        (lowering their entropy without asking the user), while raising surprise when a
        topology/container shift occurs.
        """
        ts = self._next_hlc(hlc_ts if hlc_ts is not None else obs.hlc_ts or None)
        now = float(self._now_fn())
        shift = detect_boundary_shift(self.last_observation, obs)
        self.last_observation = obs
        self.last_shift = shift

        updated: list[str] = []
        if shift.shifted:
            for dim, delta in shift.domain_deltas.items():
                self._surprise_by_dim[dim] = _clamp01(max(self._surprise_by_dim.get(dim, 0.0), delta))
        else:
            # Decay residual surprise gently when boundary stays stable
            for dim in list(self._surprise_by_dim.keys()):
                self._surprise_by_dim[dim] = round(self._surprise_by_dim[dim] * 0.5, 6)

        if amnesia_reset:
            for dim in USER_GROUNDABLE_DIMENSIONS:
                self.beliefs[dim] = BeliefEntry(
                    dimension=dim,
                    value="UNKNOWN",
                    confidence=0.0,
                    source_kind=SOURCE_UNKNOWN,
                    hlc_ts=ts,
                    updated_at=now,
                )
                self._surprise_by_dim[dim] = 0.90
                self._last_inquiry_ts.pop(dim, None)
                updated.append(dim)

        # Internal resolution of environment.where (zero user interruption!)
        env_val = obs.topology_summary()
        env_conf = 0.94 if obs.memory_limit_mb > 0.0 else 0.82
        env_entry = BeliefEntry(
            dimension=DIM_ENVIRONMENT_WHERE,
            value=env_val,
            confidence=env_conf,
            source_kind=SOURCE_PROBE,
            hlc_ts=ts,
            evidence_hash=obs.container_signature,
            updated_at=now,
        )
        prev_env = self.beliefs.get(DIM_ENVIRONMENT_WHERE)
        if prev_env is None or prev_env.value != env_entry.value or prev_env.confidence < env_entry.confidence:
            self.beliefs[DIM_ENVIRONMENT_WHERE] = env_entry
            updated.append(DIM_ENVIRONMENT_WHERE)

        # Internal resolution of boundary.capability (zero user interruption!)
        cap_val = obs.capability_summary()
        cap_conf = 0.92
        cap_entry = BeliefEntry(
            dimension=DIM_BOUNDARY_CAPABILITY,
            value=cap_val,
            confidence=cap_conf,
            source_kind=SOURCE_PROBE,
            hlc_ts=ts,
            evidence_hash=obs.container_signature,
            updated_at=now,
        )
        prev_cap = self.beliefs.get(DIM_BOUNDARY_CAPABILITY)
        if prev_cap is None or prev_cap.value != cap_entry.value or prev_cap.confidence < cap_entry.confidence:
            self.beliefs[DIM_BOUNDARY_CAPABILITY] = cap_entry
            updated.append(DIM_BOUNDARY_CAPABILITY)

        self._recompute_coordinate_and_anchor()
        if persist and self.storage_path is not None:
            self.save()
        return shift, updated

    def ground_from_user(
        self,
        dimension: str,
        value: str,
        *,
        confidence: float = 0.95,
        hlc_ts: int | None = None,
        evidence_note: str = "",
        persist: bool = True,
    ) -> BeliefEntry:
        """Anchor an ungrounded belief (e.g. ``identity.who`` / ``relation.human``) from verified user input."""
        clean_val = " ".join(str(value or "").split()).strip()
        if not clean_val:
            raise ValueError(f"Refusing empty user grounding value for dimension {dimension!r}")
        if confidence <= 0.0:
            raise ValueError("Grounding confidence must be > 0")
        ts = self._next_hlc(hlc_ts)
        now = float(self._now_fn())
        ev_hash = _sha256_canonical(
            {"dimension": dimension, "value": clean_val, "note": evidence_note, "hlc_ts": ts}
        )
        entry = BeliefEntry(
            dimension=dimension,
            value=clean_val[:256],
            confidence=_clamp01(confidence),
            source_kind=SOURCE_USER_GROUNDING,
            hlc_ts=ts,
            evidence_hash=ev_hash,
            updated_at=now,
        )
        self.beliefs[dimension] = entry
        self._surprise_by_dim[dimension] = 0.0
        self._recompute_coordinate_and_anchor()
        if persist and self.storage_path is not None:
            self.save()
        return entry

    def record_verified_inference(
        self,
        dimension: str,
        value: str,
        *,
        proof_hash: str,
        confidence: float = 0.99,
        hlc_ts: int | None = None,
        persist: bool = True,
    ) -> BeliefEntry:
        """Commit a machine-verified belief (highest CRDT priority; requires 64-hex ``proof_hash``)."""
        if not proof_hash or len(proof_hash) != 64:
            raise ValueError("verified_inference requires a 64-hex deterministic proof_hash")
        clean_val = " ".join(str(value or "").split()).strip()
        if not clean_val:
            raise ValueError("verified_inference value cannot be empty")
        ts = self._next_hlc(hlc_ts)
        entry = BeliefEntry(
            dimension=dimension,
            value=clean_val[:256],
            confidence=_clamp01(confidence),
            source_kind=SOURCE_VERIFIED_INFERENCE,
            hlc_ts=ts,
            evidence_hash=proof_hash,
            updated_at=float(self._now_fn()),
        )
        self.beliefs[dimension] = entry
        self._surprise_by_dim[dimension] = 0.0
        self._recompute_coordinate_and_anchor()
        if persist and self.storage_path is not None:
            self.save()
        return entry

    def reshape_belief(self, dimension: str, *, persist: bool = True) -> None:
        """Explicit user-requested reset of one belief dimension back to ``UNKNOWN``."""
        ts = self._next_hlc()
        self.beliefs[dimension] = BeliefEntry(
            dimension=dimension,
            value="UNKNOWN",
            confidence=0.0,
            source_kind=SOURCE_UNKNOWN,
            hlc_ts=ts,
            updated_at=float(self._now_fn()),
        )
        self._last_inquiry_ts.pop(dimension, None)
        self._surprise_by_dim[dimension] = 0.85
        self._recompute_coordinate_and_anchor()
        if persist and self.storage_path is not None:
            self.save()

    def pending_inquiry(
        self,
        *,
        now: float | None = None,
        threshold: float | None = None,
        mark_asked: bool = False,
        persist: bool = True,
    ) -> InquiryIntent | None:
        """Return a structured ``InquiryIntent`` ONLY when ``identity.who`` or ``relation.human``
        exceeds epistemic entropy threshold after internal probing and outside cooldown.
        """
        cur_now = float(self._now_fn()) if now is None else float(now)
        thr = self.inquiry_entropy_threshold if threshold is None else _clamp01(threshold)

        candidates: list[tuple[float, str, BeliefEntry]] = []
        for dim in USER_GROUNDABLE_DIMENSIONS:
            b = self.beliefs.get(dim)
            if b is None:
                continue
            h_d = b.entropy
            if h_d < thr:
                continue
            last_t = self._last_inquiry_ts.get(dim)
            if last_t is not None and (cur_now - last_t) < self.inquiry_cooldown_s:
                continue
            # Prefer highest weighted entropy (identity.who first on exact tie)
            priority = h_d * float(self.weights.get(dim, 0.2))
            candidates.append((priority, dim, b))

        if not candidates:
            return None
        candidates.sort(key=lambda item: (-item[0], 0 if item[1] == DIM_IDENTITY_WHO else 1))
        _prio, dim, belief = candidates[0]

        g_inquire = self.expected_free_energy("inquire_human", dimension=dim)
        g_stay = self.expected_free_energy("proceed_autonomous", dimension=dim)
        info_gain = round(max(0.0, g_stay - g_inquire), 6)

        if self._inquiry_count.get(dim, 0) > 0 and self._surprise_by_dim.get(dim, 0.0) >= 0.8:
            reason = "boundary_amnesia"
        elif dim == DIM_IDENTITY_WHO:
            reason = "ungrounded_identity"
        else:
            reason = "ungrounded_relation"

        if mark_asked:
            self._last_inquiry_ts[dim] = cur_now
            self._inquiry_count[dim] = self._inquiry_count.get(dim, 0) + 1
            if persist and self.storage_path is not None:
                self.save()

        ev_summary: dict[str, Any] = {
            "node_id": self.node_id,
            "epistemic_entropy_total": self.epistemic_entropy(),
            "binary_shannon_entropy": binary_shannon_entropy(belief.confidence),
            "efe_inquire": g_inquire,
            "efe_proceed": g_stay,
            "self_anchor_30b_hex": self.self_anchor_30b_hex,
        }
        if self.last_observation is not None:
            ev_summary["runtime_kind"] = self.last_observation.runtime_kind
            ev_summary["is_constrained_container"] = self.last_observation.is_constrained_container
            ev_summary["memory_limit_mb"] = self.last_observation.memory_limit_mb
            ev_summary["container_signature"] = self.last_observation.container_signature[:16]

        return InquiryIntent(
            dimension=dim,
            entropy=belief.entropy,
            surprise=self.dimension_surprise(dim) or self.current_surprise(),
            confidence=belief.confidence,
            reason_code=reason,
            evidence_summary=ev_summary,
            hlc_ts=self._hlc_ts,
            expected_info_gain=info_gain,
        )

    def export_delta(self, *, since_hlc: int = 0) -> list[dict[str, Any]]:
        """Export belief updates strictly newer than ``since_hlc`` for fork/peer merging."""
        return [
            b.to_dict()
            for b in self.beliefs.values()
            if b.hlc_ts > int(since_hlc) and b.source_kind != SOURCE_UNKNOWN
        ]

    def merge_delta(
        self,
        delta_beliefs: Sequence[Mapping[str, Any] | BeliefEntry],
        *,
        persist: bool = True,
    ) -> int:
        """Conflict-free CRDT merge by ``(source_priority, hlc_ts, confidence)``."""
        merged = 0
        for raw in delta_beliefs:
            inc = raw if isinstance(raw, BeliefEntry) else BeliefEntry.from_dict(raw)
            if inc.source_kind == SOURCE_VERIFIED_INFERENCE and len(inc.evidence_hash) != 64:
                continue  # fail-closed: unverified claim cannot claim verified_inference priority
            cur = self.beliefs.get(inc.dimension)
            if _belief_outranks(inc, cur):
                self.beliefs[inc.dimension] = inc
                self._hlc_ts = max(self._hlc_ts, inc.hlc_ts)
                if inc.is_grounded:
                    self._surprise_by_dim[inc.dimension] = 0.0
                merged += 1
        if merged > 0:
            self._recompute_coordinate_and_anchor()
            if persist and self.storage_path is not None:
                self.save()
        return merged

    def snapshot(self) -> dict[str, Any]:
        return {
            "schema": "secdogie.self_model.v1",
            "node_id": self.node_id,
            "hlc_ts": self._hlc_ts,
            "epistemic_entropy": self.epistemic_entropy(),
            "current_surprise": self.current_surprise(),
            "inquiry_entropy_threshold": self.inquiry_entropy_threshold,
            "inquiry_cooldown_s": self.inquiry_cooldown_s,
            "self_anchor_30b_hex": self.self_anchor_30b_hex,
            "beliefs": {k: self.beliefs[k].to_dict() for k in sorted(self.beliefs.keys())},
            "surprise_by_dim": {k: round(float(v), 6) for k, v in sorted(self._surprise_by_dim.items())},
            "last_inquiry_ts": {k: round(float(v), 3) for k, v in sorted(self._last_inquiry_ts.items())},
            "inquiry_count": {k: int(v) for k, v in sorted(self._inquiry_count.items())},
            "last_observation": self.last_observation.to_dict() if self.last_observation is not None else None,
            "last_shift": self.last_shift.to_dict() if self.last_shift is not None else None,
        }

    def save(self, path: str | Path | None = None) -> str:
        dst = Path(path) if path is not None else self.storage_path
        if dst is None:
            raise ValueError("No storage_path configured for SelfModel.save()")
        dst.parent.mkdir(parents=True, exist_ok=True)
        doc = self.snapshot()
        digest = _sha256_canonical(doc)
        wrapped = {"body": doc, "sha256": digest}
        tmp = dst.with_suffix(dst.suffix + ".tmp")
        tmp.write_text(json.dumps(wrapped, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, dst)
        return digest

    def load(self, path: str | Path | None = None) -> None:
        src = Path(path) if path is not None else self.storage_path
        if src is None or not src.is_file():
            return
        wrapped = json.loads(src.read_text(encoding="utf-8"))
        body = wrapped.get("body")
        expected = str(wrapped.get("sha256", ""))
        if not isinstance(body, dict) or _sha256_canonical(body) != expected:
            raise ValueError(f"SelfModel integrity SHA-256 mismatch in {src}")
        self._hlc_ts = max(0, int(body.get("hlc_ts", 0)))
        self.beliefs = {
            dim: BeliefEntry(dimension=dim, value="UNKNOWN", confidence=0.0, source_kind=SOURCE_UNKNOWN, hlc_ts=0)
            for dim in CORE_SELF_DIMENSIONS
        }
        for k, raw_b in dict(body.get("beliefs", {})).items():
            self.beliefs[str(k)] = BeliefEntry.from_dict(raw_b)
        self._surprise_by_dim = {
            str(k): _clamp01(float(v)) for k, v in dict(body.get("surprise_by_dim", {})).items()
        }
        self._last_inquiry_ts = {str(k): float(v) for k, v in dict(body.get("last_inquiry_ts", {})).items()}
        self._inquiry_count = {str(k): int(v) for k, v in dict(body.get("inquiry_count", {})).items()}
        raw_obs = body.get("last_observation")
        self.last_observation = BlanketObservation.from_dict(raw_obs) if isinstance(raw_obs, dict) else None
        raw_sh = body.get("last_shift")
        if isinstance(raw_sh, dict):
            self.last_shift = BoundaryShiftReport(
                shifted=bool(raw_sh.get("shifted", False)),
                prev_signature=str(raw_sh.get("prev_signature", "")),
                curr_signature=str(raw_sh.get("curr_signature", "")),
                changed_dimensions=tuple(str(x) for x in raw_sh.get("changed_dimensions", ())),
                surprise_delta=float(raw_sh.get("surprise_delta", 0.0)),
                domain_deltas={str(k): float(v) for k, v in dict(raw_sh.get("domain_deltas", {})).items()},
            )
        else:
            self.last_shift = None
        self._recompute_coordinate_and_anchor()


__all__ = [
    "CORE_SELF_DIMENSIONS",
    "DEFAULT_DIMENSION_WEIGHTS",
    "DEFAULT_INQUIRY_COOLDOWN_S",
    "DEFAULT_INQUIRY_ENTROPY_THRESHOLD",
    "DIM_BOUNDARY_CAPABILITY",
    "DIM_ENVIRONMENT_WHERE",
    "DIM_IDENTITY_WHO",
    "DIM_RELATION_HUMAN",
    "SOURCE_PROBE",
    "SOURCE_UNKNOWN",
    "SOURCE_USER_GROUNDING",
    "SOURCE_VERIFIED_INFERENCE",
    "USER_GROUNDABLE_DIMENSIONS",
    "VALID_SOURCE_KINDS",
    "BeliefEntry",
    "InquiryIntent",
    "SelfModel",
    "belief_entropy",
    "binary_shannon_entropy",
]
