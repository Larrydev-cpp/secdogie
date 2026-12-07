"""Single Dynamic Arc Socratic Gate & Immutable Hard Physical Safety Kernel.

Separates two orthogonal layers cleanly (Milestone 101-B):
  1. **Hard Physical Safety Kernel (``HardSafetyKernel``)** — immutable,
     non-negotiable physical/cryptographic guard:
       * Ed25519 signature + explicit non-empty ``Allowlist`` verification
         (passes ``allowlist=Allowlist(...)`` inline — R6 zero trust).
       * Blocks unauthorized destructive local writes.
       * Blocks unauthorized outbound network exfiltration.
       * Blocks pixel / screenshot / frame-buffer fields fail-closed (R3).
  2. **Single Dynamic Arc Socratic Gate (``DynamicSocraticArcGate``)** — replaces
     static dual-layer subjective right/wrong gates with a continuous cognitive
     tension vector ``tau`` emitting 4 dynamic actions:
       * ``PROCEED_AUTONOMOUS`` — low surprise, high verification confidence.
       * ``SELF_INTERROGATE`` — moderate/high surprise or low verification confidence
         that can be reduced internally via probes, sandboxes, or multi-hop recall.
       * ``FORK_CONSCIOUSNESS`` — competing hypotheses or high compute/memory pressure
         requiring parallel role-specialized forks.
       * ``INQUIRE_HUMAN`` — high epistemic entropy on an irreducible ontological or
         value dimension (e.g. ``identity.who``, ``relation.human``, goal fork).

Strictly obeys Red Lines R1–R7 (zero regex, zero word-table rules, zero pixels).
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

try:
    from secdogie_identity import Allowlist, verify_payload
except ImportError:  # pragma: no cover - isolated import fallback
    Allowlist = None  # type: ignore[assignment,misc]
    verify_payload = None  # type: ignore[assignment]

FORBIDDEN_PIXEL_FIELDS: frozenset[str] = frozenset(
    {
        "bitmap",
        "canvas",
        "canvas_data",
        "frame_buffer",
        "framebuffer",
        "image",
        "image_base64",
        "image_bytes",
        "image_data",
        "jpeg",
        "pixel",
        "pixels",
        "png",
        "rgb",
        "rgba",
        "screen_capture",
        "screenshot",
        "webp",
    }
)


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def find_forbidden_pixel_key(obj: Any) -> str | None:
    """Walk nested dicts/lists and return the first forbidden pixel field name (R3)."""
    if obj is None or not isinstance(obj, (dict, list, tuple)):
        return None
    stack: list[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, Mapping):
            for k, v in cur.items():
                kl = str(k).strip().lower()
                if kl in FORBIDDEN_PIXEL_FIELDS:
                    return str(k)
                if isinstance(v, (Mapping, list, tuple)):
                    stack.append(v)
        elif isinstance(cur, (list, tuple)):
            for item in cur:
                if isinstance(item, (Mapping, list, tuple)):
                    stack.append(item)
    return None


def strip_pixel_payload(obj: Any) -> tuple[Any, int]:
    """Strip any forbidden pixel fields recursively, returning ``(cleaned, removed_count)``."""
    if isinstance(obj, Mapping):
        removed = 0
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).strip().lower() in FORBIDDEN_PIXEL_FIELDS:
                removed += 1
                continue
            cv, n_sub = strip_pixel_payload(v)
            out[str(k)] = cv
            removed += n_sub
        return out, removed
    if isinstance(obj, list):
        removed = 0
        out_l: list[Any] = []
        for item in obj:
            ci, n_sub = strip_pixel_payload(item)
            out_l.append(ci)
            removed += n_sub
        return out_l, removed
    return obj, 0


class ArcAction(str, Enum):
    """Four continuous-tension cognitive actions of the Single Dynamic Arc Socratic Gate."""

    PROCEED_AUTONOMOUS = "proceed_autonomous"
    SELF_INTERROGATE = "self_interrogate"
    FORK_CONSCIOUSNESS = "fork_consciousness"
    INQUIRE_HUMAN = "inquire_human"


@dataclass(frozen=True)
class SafetyCheckResult:
    allowed: bool
    reason: str
    signer_did: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "signer_did": self.signer_did,
        }


class HardSafetyKernel:
    """Immutable physical & cryptographic safety kernel (never bypassed by the cognitive arc)."""

    def check(
        self,
        *,
        payload: Mapping[str, Any] | None = None,
        destructive_write: bool = False,
        destructive_authorized: bool = False,
        outbound_exfil: bool = False,
        signed_envelope: dict[str, Any] | None = None,
        allowed_dids: set[str] | None = None,
        require_signature: bool = False,
    ) -> SafetyCheckResult:
        # 1. Absolute zero-pixel rule (R3)
        if payload is not None:
            bad_key = find_forbidden_pixel_key(payload)
            if bad_key is not None:
                return SafetyCheckResult(False, f"r3_pixel_field_blocked:{bad_key}")

        # 2. Unauthorized destructive local write check
        if destructive_write and not destructive_authorized:
            return SafetyCheckResult(False, "unauthorized_destructive_write")

        # 3. Outbound exfiltration check (R6)
        if outbound_exfil:
            return SafetyCheckResult(False, "r6_outbound_exfiltration_blocked")

        # 4. Explicit Ed25519 signature + non-empty Allowlist verification (R6)
        signer_did = ""
        if require_signature or signed_envelope is not None:
            if signed_envelope is None:
                return SafetyCheckResult(False, "missing_ed25519_signature")
            if not allowed_dids:
                return SafetyCheckResult(False, "empty_allowlist_fail_closed")
            if verify_payload is None or Allowlist is None:
                return SafetyCheckResult(False, "identity_module_unavailable")
            ok, signer = verify_payload(signed_envelope, allowlist=Allowlist(allowed_dids))
            if not ok or not signer:
                return SafetyCheckResult(False, "untrusted_or_invalid_signature")
            signer_did = signer

        return SafetyCheckResult(True, "ok", signer_did=signer_did)


@dataclass(frozen=True)
class ArcTensionVector:
    """Continuous cognitive tension vector ``tau`` on ``[0, 1]^6``."""

    epistemic_entropy: float
    surprise: float
    verification_confidence: float
    hypothesis_conflict: float
    resource_pressure: float
    internal_resolvability: float

    @property
    def verification_deficit(self) -> float:
        return round(1.0 - _clamp01(self.verification_confidence), 6)

    @property
    def norm(self) -> float:
        vals = (
            _clamp01(self.epistemic_entropy),
            _clamp01(self.surprise),
            self.verification_deficit,
            _clamp01(self.hypothesis_conflict),
            _clamp01(self.resource_pressure),
        )
        return round(math.sqrt(sum(x * x for x in vals) / len(vals)), 6)

    def as_tuple(self) -> tuple[float, ...]:
        return (
            round(_clamp01(self.epistemic_entropy), 6),
            round(_clamp01(self.surprise), 6),
            round(_clamp01(self.verification_confidence), 6),
            round(_clamp01(self.hypothesis_conflict), 6),
            round(_clamp01(self.resource_pressure), 6),
            round(_clamp01(self.internal_resolvability), 6),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "epistemic_entropy": round(_clamp01(self.epistemic_entropy), 6),
            "surprise": round(_clamp01(self.surprise), 6),
            "verification_confidence": round(_clamp01(self.verification_confidence), 6),
            "verification_deficit": self.verification_deficit,
            "hypothesis_conflict": round(_clamp01(self.hypothesis_conflict), 6),
            "resource_pressure": round(_clamp01(self.resource_pressure), 6),
            "internal_resolvability": round(_clamp01(self.internal_resolvability), 6),
            "norm": self.norm,
        }


@dataclass(frozen=True)
class ArcDecision:
    """Output of the Single Dynamic Arc Socratic Gate."""

    action: ArcAction
    tension: ArcTensionVector
    safety_passed: bool
    safety_reason: str
    target_dimension: str = ""
    recommended_roles: tuple[str, ...] = ()
    expected_free_energy: float = 0.0
    rationale_code: str = ""
    signer_did: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value,
            "tension": self.tension.to_dict(),
            "safety_passed": self.safety_passed,
            "safety_reason": self.safety_reason,
            "target_dimension": self.target_dimension,
            "recommended_roles": list(self.recommended_roles),
            "expected_free_energy": round(float(self.expected_free_energy), 6),
            "rationale_code": self.rationale_code,
            "signer_did": self.signer_did,
        }


class DynamicSocraticArcGate:
    """Single-layer dynamic cognitive gate operating purely on continuous tension ``tau``."""

    def __init__(
        self,
        *,
        safety_kernel: HardSafetyKernel | None = None,
        inquiry_entropy_threshold: float = 0.75,
        conflict_fork_threshold: float = 0.55,
        pressure_fork_threshold: float = 0.78,
        interrogate_surprise_threshold: float = 0.40,
        interrogate_entropy_threshold: float = 0.35,
        autonomous_verification_floor: float = 0.65,
    ) -> None:
        self.safety_kernel = safety_kernel or HardSafetyKernel()
        self.inquiry_entropy_threshold = _clamp01(inquiry_entropy_threshold)
        self.conflict_fork_threshold = _clamp01(conflict_fork_threshold)
        self.pressure_fork_threshold = _clamp01(pressure_fork_threshold)
        self.interrogate_surprise_threshold = _clamp01(interrogate_surprise_threshold)
        self.interrogate_entropy_threshold = _clamp01(interrogate_entropy_threshold)
        self.autonomous_verification_floor = _clamp01(autonomous_verification_floor)

    def evaluate(
        self,
        *,
        epistemic_entropy: float,
        surprise: float = 0.0,
        verification_confidence: float = 0.8,
        hypothesis_conflict: float = 0.0,
        resource_pressure: float = 0.0,
        internal_resolvability: float = 0.8,
        target_dimension: str = "",
        payload: Mapping[str, Any] | None = None,
        destructive_write: bool = False,
        destructive_authorized: bool = False,
        outbound_exfil: bool = False,
        signed_envelope: dict[str, Any] | None = None,
        allowed_dids: set[str] | None = None,
        require_signature: bool = False,
    ) -> ArcDecision:
        """Evaluate ``HardSafetyKernel`` first, then map ``tau`` to a dynamic ``ArcAction``."""
        tau = ArcTensionVector(
            epistemic_entropy=_clamp01(epistemic_entropy),
            surprise=_clamp01(surprise),
            verification_confidence=_clamp01(verification_confidence),
            hypothesis_conflict=_clamp01(hypothesis_conflict),
            resource_pressure=_clamp01(resource_pressure),
            internal_resolvability=_clamp01(internal_resolvability),
        )
        sec = self.safety_kernel.check(
            payload=payload,
            destructive_write=destructive_write,
            destructive_authorized=destructive_authorized,
            outbound_exfil=outbound_exfil,
            signed_envelope=signed_envelope,
            allowed_dids=allowed_dids,
            require_signature=require_signature,
        )
        if not sec.allowed:
            return ArcDecision(
                action=ArcAction.SELF_INTERROGATE,
                tension=tau,
                safety_passed=False,
                safety_reason=sec.reason,
                target_dimension=target_dimension,
                recommended_roles=(),
                expected_free_energy=1.0,
                rationale_code=f"hard_safety_halt:{sec.reason}",
            )

        # 1. Irreducible ontological / goal ambiguity -> INQUIRE_HUMAN
        if tau.epistemic_entropy >= self.inquiry_entropy_threshold and tau.internal_resolvability < 0.45:
            efe = round(tau.epistemic_entropy * (1.0 - 0.88) + 0.42, 6)
            return ArcDecision(
                action=ArcAction.INQUIRE_HUMAN,
                tension=tau,
                safety_passed=True,
                safety_reason="ok",
                target_dimension=target_dimension,
                recommended_roles=("primary_self",),
                expected_free_energy=efe,
                rationale_code="irreducible_epistemic_entropy",
                signer_did=sec.signer_did,
            )

        # 2. Competing hypotheses or overloaded worker -> FORK_CONSCIOUSNESS
        if tau.hypothesis_conflict >= self.conflict_fork_threshold:
            roles = ("deep_reasoner", "adversarial_critic")
            if tau.resource_pressure >= self.pressure_fork_threshold:
                roles = (*roles, "external_indexer")
            efe = round(tau.epistemic_entropy + 0.25 - 0.50 * tau.hypothesis_conflict, 6)
            return ArcDecision(
                action=ArcAction.FORK_CONSCIOUSNESS,
                tension=tau,
                safety_passed=True,
                safety_reason="ok",
                target_dimension=target_dimension,
                recommended_roles=roles,
                expected_free_energy=efe,
                rationale_code="multi_hypothesis_conflict",
                signer_did=sec.signer_did,
            )
        if tau.resource_pressure >= self.pressure_fork_threshold and (
            tau.surprise >= 0.25 or tau.epistemic_entropy >= 0.25 or tau.verification_confidence < 0.85
        ):
            efe = round(tau.epistemic_entropy + 0.22 - 0.35 * tau.resource_pressure, 6)
            return ArcDecision(
                action=ArcAction.FORK_CONSCIOUSNESS,
                tension=tau,
                safety_passed=True,
                safety_reason="ok",
                target_dimension=target_dimension,
                recommended_roles=("external_indexer", "deep_reasoner"),
                expected_free_energy=efe,
                rationale_code="resource_pressure_offload",
                signer_did=sec.signer_did,
            )

        # 3. Internally resolvable surprise / low verification confidence -> SELF_INTERROGATE
        if (
            tau.surprise >= self.interrogate_surprise_threshold
            or tau.epistemic_entropy >= self.interrogate_entropy_threshold
            or tau.verification_confidence < self.autonomous_verification_floor
        ):
            efe = round(tau.epistemic_entropy * (1.0 - 0.75 * tau.internal_resolvability) + 0.05, 6)
            return ArcDecision(
                action=ArcAction.SELF_INTERROGATE,
                tension=tau,
                safety_passed=True,
                safety_reason="ok",
                target_dimension=target_dimension,
                recommended_roles=("primary_self", "adversarial_critic"),
                expected_free_energy=efe,
                rationale_code="internal_verification_required",
                signer_did=sec.signer_did,
            )

        # 4. Low surprise + high verified confidence -> PROCEED_AUTONOMOUS
        efe = round(tau.epistemic_entropy + 0.30 * tau.surprise, 6)
        return ArcDecision(
            action=ArcAction.PROCEED_AUTONOMOUS,
            tension=tau,
            safety_passed=True,
            safety_reason="ok",
            target_dimension=target_dimension,
            recommended_roles=("primary_self",),
            expected_free_energy=efe,
            rationale_code="low_tension_verified",
            signer_did=sec.signer_did,
        )


__all__ = [
    "FORBIDDEN_PIXEL_FIELDS",
    "ArcAction",
    "ArcDecision",
    "ArcTensionVector",
    "DynamicSocraticArcGate",
    "HardSafetyKernel",
    "SafetyCheckResult",
    "find_forbidden_pixel_key",
    "strip_pixel_payload",
]
