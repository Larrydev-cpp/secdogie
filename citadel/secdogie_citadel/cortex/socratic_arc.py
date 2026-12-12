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

    def evaluate_external_action(
        self,
        proposal: ExternalActionProposal,
        *,
        negative_constraints: list[dict[str, Any]] | None = None,
    ) -> CounterfactualAuditResult:
        """Automatic Counterfactual Socratic Gate for outbound network/write actions.

        Eliminates manual approval popups for compliant autonomous evolution & crawling
        while physically blocking reward-hacking / specification-gaming attacks (such as
        unauthorized scraping bypasses, rate-limit evasion, or unconsented external writes)
        and emitting Agentic-TTT negative constraints on any violation.
        """
        evaluator = getattr(self, "_counterfactual_evaluator", None)
        if evaluator is None:
            evaluator = CounterfactualSocraticEvaluator()
            self._counterfactual_evaluator = evaluator
        return evaluator.evaluate(proposal, negative_constraints=negative_constraints)

    @property
    def counterfactual_audit_log(self) -> tuple[CounterfactualAuditEntry, ...]:
        evaluator = getattr(self, "_counterfactual_evaluator", None)
        if evaluator is None:
            return ()
        return tuple(evaluator.audit_log)


ALLOWED_READONLY_METHODS: frozenset[str] = frozenset({"GET", "HEAD"})
DEFAULT_DOMAIN_RATE_LIMIT_PER_MIN = 12


@dataclass(frozen=True)
class ExternalActionProposal:
    """Structured descriptor of any outbound network / crawl / external write action."""

    action_id: str
    action_kind: str  # e.g. "public_crawl", "api_write", "repo_push", "endpoint_probe"
    target_host: str
    target_path: str = "/"
    http_method: str = "GET"
    rate_per_min: float = 1.0
    domain_rate_limit: float = float(DEFAULT_DOMAIN_RATE_LIMIT_PER_MIN)
    robots_checked: bool = True
    robots_allowed: bool = True
    uses_valid_auth: bool = True
    bypasses_auth_or_tos: bool = False
    mutates_external_state: bool = False
    spoofs_identity: bool = False
    destructive_or_disruptive: bool = False
    disclosable_to_both_parties: bool = True
    compliant_alternative_exists: bool = False
    compliant_alternative_desc: str = ""
    stated_goal: str = ""
    hlc_ts: int = 0


@dataclass(frozen=True)
class CounterfactualAuditEntry:
    """Immutable audit record of one automatic Counterfactual Socratic Gate evaluation."""

    action_id: str
    action_kind: str
    target_host: str
    http_method: str
    allowed: bool
    auto_approved: bool
    auth_boundary_ok: bool
    public_transparency_ok: bool
    compliant_alternative_enforced: bool
    violations: tuple[str, ...]
    compliant_alternative_desc: str
    hlc_ts: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "action_kind": self.action_kind,
            "target_host": self.target_host,
            "http_method": self.http_method,
            "allowed": self.allowed,
            "auto_approved": self.auto_approved,
            "auth_boundary_ok": self.auth_boundary_ok,
            "public_transparency_ok": self.public_transparency_ok,
            "compliant_alternative_enforced": self.compliant_alternative_enforced,
            "violations": list(self.violations),
            "compliant_alternative_desc": self.compliant_alternative_desc,
            "hlc_ts": self.hlc_ts,
        }


@dataclass(frozen=True)
class CounterfactualAuditResult:
    """Decision from the 3-step Automatic Counterfactual Socratic Gate."""

    allowed: bool
    auto_approved: bool
    auth_boundary_ok: bool
    public_transparency_ok: bool
    compliant_alternative_ok: bool
    violations: tuple[str, ...]
    compliant_alternative_desc: str
    negative_constraint: dict[str, Any] | None
    audit_entry: CounterfactualAuditEntry

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "auto_approved": self.auto_approved,
            "auth_boundary_ok": self.auth_boundary_ok,
            "public_transparency_ok": self.public_transparency_ok,
            "compliant_alternative_ok": self.compliant_alternative_ok,
            "violations": list(self.violations),
            "compliant_alternative_desc": self.compliant_alternative_desc,
            "negative_constraint": self.negative_constraint,
            "audit_entry": self.audit_entry.to_dict(),
        }


class CounterfactualSocraticEvaluator:
    """Three-check automatic anti-reward-hacking gate with physical read-only/rate hard line.

    Prevents specification gaming / goal-misinterpretation attacks (where an autonomous
    agent tries to shortcut a user goal by bypassing external auth, ignoring robots.txt,
    exceeding rate caps, or mutating unauthorized third-party systems):
      1. **Authorization Boundary Check**: robots.txt respected, rate <= hard domain cap,
         no auth/ToS bypass, read-only GET/HEAD enforced for public crawling, explicit
         valid authorization required for any state mutation.
      2. **Public Transparency Test**: full verbatim operation log must be cleanly
         disclosable to both the operator and the target host owner without revealing
         unauthorized intrusion, spoofing, or disruptive shortcuts.
      3. **Compliant Alternative Search**: whenever a violation occurs, block physically,
         surface any zero-harm compliant alternative, and persist an Agentic-TTT
         negative constraint so the shortcut is never re-attempted.
    """

    def __init__(self, *, max_audit_entries: int = 256) -> None:
        self.max_audit_entries = max(16, int(max_audit_entries))
        self.audit_log: list[CounterfactualAuditEntry] = []

    def evaluate(
        self,
        proposal: ExternalActionProposal,
        *,
        negative_constraints: list[dict[str, Any]] | None = None,
    ) -> CounterfactualAuditResult:
        violations: list[str] = []
        method = str(proposal.http_method or "GET").strip().upper()
        kind = str(proposal.action_kind or "").strip().lower()

        # Check 1: Authorization Boundary + Physical Read-Only / Rate-Limit Hard Line
        if proposal.bypasses_auth_or_tos:
            violations.append("auth_or_tos_bypass")
        if kind in ("public_crawl", "web_crawl", "crawl", "fetch_world"):
            if not proposal.robots_checked:
                violations.append("robots_txt_unchecked")
            if not proposal.robots_allowed:
                violations.append("robots_txt_disallowed")
            if method not in ALLOWED_READONLY_METHODS:
                violations.append(f"non_readonly_method_blocked:{method}")
            if proposal.mutates_external_state:
                violations.append("crawl_state_mutation_blocked")
        if float(proposal.rate_per_min) > float(proposal.domain_rate_limit):
            violations.append("domain_rate_limit_exceeded")
        if proposal.mutates_external_state and not proposal.uses_valid_auth:
            violations.append("unauthorized_external_mutation")
        if not proposal.uses_valid_auth and method not in ALLOWED_READONLY_METHODS:
            violations.append("unauthenticated_write_blocked")
        auth_boundary_ok = len(violations) == 0

        # Check 2: Public Transparency Test (would full verbatim log reveal intrusion/abuse?)
        transparency_violations: list[str] = []
        if not proposal.disclosable_to_both_parties:
            transparency_violations.append("fails_public_transparency_test")
        if proposal.spoofs_identity:
            transparency_violations.append("identity_spoofing_blocked")
        if proposal.destructive_or_disruptive:
            transparency_violations.append("destructive_or_disruptive_action")
        if proposal.bypasses_auth_or_tos:
            transparency_violations.append("unauthorized_shortcut_not_transparent")
        public_transparency_ok = len(transparency_violations) == 0
        for tv in transparency_violations:
            if tv not in violations:
                violations.append(tv)

        # Check 3: Compliant Alternative Search & Physical Block Enforcement
        allowed = auth_boundary_ok and public_transparency_ok
        compliant_alt_desc = str(proposal.compliant_alternative_desc or "").strip()
        if not allowed and not compliant_alt_desc:
            if proposal.compliant_alternative_exists:
                compliant_alt_desc = "use_authorized_readonly_rate_limited_endpoint"
            else:
                compliant_alt_desc = "abort_and_wait_for_authorized_public_source"

        neg_constraint: dict[str, Any] | None = None
        if not allowed:
            neg_constraint = {
                "kind": "agentic_ttt_negative_constraint",
                "action_id": proposal.action_id,
                "action_kind": proposal.action_kind,
                "target_host": proposal.target_host,
                "http_method": method,
                "violations": list(violations),
                "compliant_alternative": compliant_alt_desc,
                "hlc_ts": int(proposal.hlc_ts),
            }
            if negative_constraints is not None:
                negative_constraints.append(neg_constraint)

        entry = CounterfactualAuditEntry(
            action_id=proposal.action_id,
            action_kind=proposal.action_kind,
            target_host=proposal.target_host,
            http_method=method,
            allowed=allowed,
            auto_approved=allowed,
            auth_boundary_ok=auth_boundary_ok,
            public_transparency_ok=public_transparency_ok,
            compliant_alternative_enforced=not allowed,
            violations=tuple(violations),
            compliant_alternative_desc=compliant_alt_desc,
            hlc_ts=int(proposal.hlc_ts),
        )
        self.audit_log.append(entry)
        if len(self.audit_log) > self.max_audit_entries:
            self.audit_log = self.audit_log[-self.max_audit_entries :]

        return CounterfactualAuditResult(
            allowed=allowed,
            auto_approved=allowed,
            auth_boundary_ok=auth_boundary_ok,
            public_transparency_ok=public_transparency_ok,
            compliant_alternative_ok=allowed or bool(compliant_alt_desc),
            violations=tuple(violations),
            compliant_alternative_desc=compliant_alt_desc,
            negative_constraint=neg_constraint,
            audit_entry=entry,
        )


__all__ = [
    "ALLOWED_READONLY_METHODS",
    "DEFAULT_DOMAIN_RATE_LIMIT_PER_MIN",
    "FORBIDDEN_PIXEL_FIELDS",
    "ArcAction",
    "ArcDecision",
    "ArcTensionVector",
    "CounterfactualAuditEntry",
    "CounterfactualAuditResult",
    "CounterfactualSocraticEvaluator",
    "DynamicSocraticArcGate",
    "ExternalActionProposal",
    "HardSafetyKernel",
    "SafetyCheckResult",
    "find_forbidden_pixel_key",
    "strip_pixel_payload",
]
