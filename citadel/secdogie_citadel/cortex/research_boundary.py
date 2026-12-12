"""Sanitized Read-Only Egress Gate & Anti-Poisoning External Claim Verifier (PR-3).

Extracted as a dedicated boundary module from ``research_station.py`` to keep security
boundaries small, auditable, and conflict-free while strictly enforcing Red Lines R1–R6:

- **Outbound Egress Gate (R5 — Zero Cloud Plaintext)**:
  * ``taint_local_private == 1`` -> immediate ``DENY_EGRESS``.
  * ``SanitizedQueryPacket`` is inverse-constructed strictly from:
    1. Closed public symbols from ``sememe_vsa`` + ``abstraction_library``, AND/OR
    2. Typed, zero-regex ``StructuredPublicIdentifier(namespace, token_id, version_tuple)``
       slots for public standards/libraries (``rfc``, ``pep``, ``pypi``, ``stdlib``,
       ``cve``, ``ieee``, ``errno``, ``http``).
  * Strictly read-only, ``<= 6`` total query items, wire payload ``<= 256`` bytes.
- **Inbound Anti-Poisoning & Promotion Gate**:
  * ``ExternalClaimEnvelope`` strips all pixel/image payloads (R3) and one-way projects
    into the frozen 16K canonical basis (``born/canonical_basis_16k.bin``).
  * ``INTERNAL_SIM`` can NEVER self-verify (requires ``TASK_POSITIVE`` real execution
    observation -> ``PROOF_KIND_LOCAL_OBS``).
  * ``EXTERNAL_WEB`` promotes ONLY via local deterministic verification
    (``PROOF_KIND_LOCAL_DETERMINISTIC``) OR ``>= 2`` distinct ``source_domain_hash``
    quorum with 16K cosine ``>= 0.85`` and zero strong conflict against high-confidence
    ``LOCAL_VERIFIED`` claims (``PROOF_KIND_QUORUM_FACT``).
  * Anomalies (``surprise > 4.0σ`` uncorroborated), future HLC skew, failed local checks,
    or conflicts transition to ``QUARANTINED`` with ``0.0`` L2 ``mupc_ttt`` drift and
    zero ``HippoPPRGraph`` pollution.

Zero regular expressions (``re`` / ``regex`` / ``fnmatch``), zero pretrained weights (R1).
"""
from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

MAX_SANITIZED_QUERY_TERMS: int = 6
MAX_SANITIZED_QUERY_BYTES: int = 256
QUORUM_MIN_SOURCES: int = 2
QUORUM_MIN_COSINE_16K: float = 0.85
ANOMALY_SURPRISE_SIGMA: float = 4.0
DEFAULT_MAX_FUTURE_HLC_SKEW: int = 1000
CONFLICT_COSINE_THRESHOLD_16K: float = 0.78

ALLOWED_PUBLIC_NAMESPACES: frozenset[str] = frozenset(
    {"rfc", "pep", "pypi", "stdlib", "cve", "ieee", "errno", "http"}
)
_NUMERIC_ONLY_NAMESPACES: frozenset[str] = frozenset({"rfc", "pep", "ieee", "http"})
_IDENT_NAMESPACES: frozenset[str] = frozenset({"pypi", "stdlib", "errno"})

_CACHED_CANONICAL_QUANTIZER: Any = None
_CACHED_QUANTIZER_LOCK = threading.Lock()


def _get_canonical_16k_quantizer() -> Any:
    """Load and cache the frozen 16K canonical basis quantizer (read-only, never modifies born/)."""
    global _CACHED_CANONICAL_QUANTIZER
    with _CACHED_QUANTIZER_LOCK:
        if _CACHED_CANONICAL_QUANTIZER is not None:
            return _CACHED_CANONICAL_QUANTIZER
        from .hippocampal_anchor import RVQ16KQuantizer

        born_path = Path(__file__).resolve().parent / "born" / "canonical_basis_16k.bin"
        if born_path.is_file():
            _CACHED_CANONICAL_QUANTIZER = RVQ16KQuantizer.from_canonical_basis(born_path)
        else:
            _CACHED_CANONICAL_QUANTIZER = RVQ16KQuantizer()
        return _CACHED_CANONICAL_QUANTIZER


def _count_stripped_pixel_fields(obj: Any) -> int:
    from .provenance import _is_forbidden_pixel_key

    count = 0
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if _is_forbidden_pixel_key(k):
                count += 1
            elif isinstance(v, str) and v.lstrip().lower().startswith("data:image/"):
                count += 1
            else:
                count += _count_stripped_pixel_fields(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            if isinstance(item, str) and item.lstrip().lower().startswith("data:image/"):
                count += 1
            else:
                count += _count_stripped_pixel_fields(item)
    elif isinstance(obj, str) and obj.lstrip().lower().startswith("data:image/"):
        count += 1
    return count


def _unit_cosine(a: np.ndarray, b: np.ndarray) -> float:
    va = np.asarray(a, dtype=np.float32).ravel()
    vb = np.asarray(b, dtype=np.float32).ravel()
    if va.size == 0 or va.size != vb.size:
        return 0.0
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na <= 1e-8 or nb <= 1e-8:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


def _is_valid_ascii_digits(s: str, *, min_len: int = 1, max_len: int = 8) -> bool:
    if not (min_len <= len(s) <= max_len):
        return False
    return all("0" <= ch <= "9" for ch in s)


def _is_valid_cve_token(s: str) -> bool:
    """Validate ``YYYY-NNNN`` or ``YYYY_NNNN`` CVE identifier without regex."""
    sep = "-" if "-" in s else ("_" if "_" in s else "")
    if not sep:
        return False
    parts = s.split(sep)
    if len(parts) != 2:
        return False
    year, seq = parts
    return _is_valid_ascii_digits(year, min_len=4, max_len=4) and _is_valid_ascii_digits(seq, min_len=4, max_len=7)


def _is_valid_public_pkg_token(s: str) -> bool:
    """Validate short public library/errno identifier (zero regex, rejects secret/canary tokens)."""
    if not (1 <= len(s) <= 24):
        return False
    if not ("a" <= s[0] <= "z"):
        return False
    digits = 0
    for ch in s:
        if "a" <= ch <= "z":
            continue
        if "0" <= ch <= "9":
            digits += 1
            continue
        if ch in ("_", "-"):
            continue
        return False
    # Reject high-digit-count canary/secret strings (e.g. "canary_secret_99481") while allowing
    # ordinary public identifiers like "sha256", "blake2s", "pyyaml", "urllib3", "python3".
    if digits > 3:
        return False
    # Reject overly segmented secret-key shapes (e.g. "sk-live-canary-xyz")
    if s.count("-") + s.count("_") > 2:
        return False
    return True


@dataclass(frozen=True)
class StructuredPublicIdentifier:
    """Zero-regex typed slot for public standards, library names, and version tuples.

    Examples:
    - ``StructuredPublicIdentifier("rfc", "8032")`` -> ``"rfc:8032"``
    - ``StructuredPublicIdentifier("pypi", "numpy", (2, 1, 0))`` -> ``"pypi:numpy@2.1.0"``
    - ``StructuredPublicIdentifier("stdlib", "hashlib", (3, 12))`` -> ``"stdlib:hashlib@3.12"``
    - ``StructuredPublicIdentifier("cve", "2024-3094")`` -> ``"cve:2024-3094"``
    """

    namespace: str
    token_id: str
    version_tuple: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        ns = str(self.namespace or "").strip().lower()
        tok = str(self.token_id or "").strip().lower()
        if ns not in ALLOWED_PUBLIC_NAMESPACES:
            raise ValueError(f"unsupported public namespace: {self.namespace!r}")
        if ns in _NUMERIC_ONLY_NAMESPACES:
            if not _is_valid_ascii_digits(tok, min_len=1, max_len=8):
                raise ValueError(f"namespace {ns!r} requires ASCII numeric token_id, got {self.token_id!r}")
        elif ns == "cve":
            if not _is_valid_cve_token(tok):
                raise ValueError(f"namespace 'cve' requires YYYY-NNNN token_id, got {self.token_id!r}")
            tok = tok.replace("_", "-")
        elif ns in _IDENT_NAMESPACES:
            if not _is_valid_public_pkg_token(tok):
                raise ValueError(f"namespace {ns!r} rejected unsafe token_id: {self.token_id!r}")

        ver_norm: list[int] = []
        if len(self.version_tuple) > 3:
            raise ValueError(f"version_tuple allows at most 3 integers, got {len(self.version_tuple)}")
        for part in self.version_tuple:
            if isinstance(part, bool) or not isinstance(part, int) or not (0 <= part <= 9999):
                raise ValueError(f"version_tuple elements must be ints in 0..9999, got {part!r}")
            ver_norm.append(int(part))

        object.__setattr__(self, "namespace", ns)
        object.__setattr__(self, "token_id", tok)
        object.__setattr__(self, "version_tuple", tuple(ver_norm))

    def to_wire_token(self) -> str:
        base = f"{self.namespace}:{self.token_id}"
        if self.version_tuple:
            ver = ".".join(str(v) for v in self.version_tuple)
            return f"{base}@{ver}"
        return base

    @classmethod
    def from_wire_token(cls, token: str) -> StructuredPublicIdentifier:
        raw = str(token or "").strip().lower()
        if ":" not in raw:
            raise ValueError(f"invalid structured public identifier: {token!r}")
        ns, rest = raw.split(":", 1)
        ver: tuple[int, ...] = ()
        if "@" in rest:
            tok, ver_str = rest.split("@", 1)
            parts = ver_str.split(".")
            if not parts or len(parts) > 3 or not all(_is_valid_ascii_digits(p, min_len=1, max_len=4) for p in parts):
                raise ValueError(f"invalid version_tuple in structured identifier: {token!r}")
            ver = tuple(int(p) for p in parts)
        else:
            tok = rest
        return cls(namespace=ns, token_id=tok, version_tuple=ver)


def build_public_symbol_whitelist(
    abstraction_library: Any = None,
    *,
    extra_public_symbols: Sequence[str] = (),
) -> frozenset[str]:
    """Build closed public symbol whitelist from ``sememe_vsa`` + ``abstraction_library`` (zero regex)."""
    from ..mind.abstraction_library import _is_safe_public_ident, public_abstraction_symbols
    from .research_station import CODE_OPT_OPERATORS
    from .sememe_vsa import public_sememe_symbols
    from .verifier_loop import GRID_PRIMITIVES

    out = set(public_sememe_symbols())
    out.update(public_abstraction_symbols(abstraction_library))
    for k in GRID_PRIMITIVES:
        s = str(k).strip().lower()
        if _is_safe_public_ident(s):
            out.add(s)
    for k in CODE_OPT_OPERATORS:
        s = str(k).strip().lower()
        if _is_safe_public_ident(s):
            out.add(s)
    for sym in extra_public_symbols:
        s = str(sym).strip().lower()
        if _is_safe_public_ident(s):
            out.add(s)
    return frozenset(out)


@dataclass(frozen=True)
class SanitizedQueryPacket:
    """Strictly read-only outbound query (``<= 6`` total symbols/structured IDs, ``<= 256 B``)."""

    terms: tuple[str, ...] = ()
    structured_ids: tuple[StructuredPublicIdentifier, ...] = ()
    read_only: bool = True
    hlc_ts: int = 0
    query_digest: str = ""

    def __post_init__(self) -> None:
        if not self.read_only:
            raise ValueError("SanitizedQueryPacket MUST be strictly read_only=True")
        total_items = len(self.terms) + len(self.structured_ids)
        if total_items < 1 or total_items > MAX_SANITIZED_QUERY_TERMS:
            raise ValueError(
                f"SanitizedQueryPacket requires 1..{MAX_SANITIZED_QUERY_TERMS} total items, got {total_items}"
            )
        for sid in self.structured_ids:
            if not isinstance(sid, StructuredPublicIdentifier):
                raise TypeError(f"expected StructuredPublicIdentifier, got {type(sid).__name__}")
        if not self.query_digest:
            body_parts = [*self.terms, *(s.to_wire_token() for s in self.structured_ids)]
            digest = hashlib.blake2s(
                "|".join(body_parts).encode("utf-8"),
                digest_size=8,
                person=b"sd-sqp1",
            ).hexdigest()
            object.__setattr__(self, "query_digest", digest)
        raw = self.to_bytes()
        if len(raw) > MAX_SANITIZED_QUERY_BYTES:
            raise ValueError(
                f"SanitizedQueryPacket exceeds {MAX_SANITIZED_QUERY_BYTES} bytes (got {len(raw)})"
            )

    def to_bytes(self) -> bytes:
        doc: dict[str, Any] = {
            "v": 1,
            "ro": 1,
            "hlc": int(self.hlc_ts) & 0xFFFFFFFFFFFF,
            "t": list(self.terms),
            "d": self.query_digest,
        }
        if self.structured_ids:
            doc["s"] = [sid.to_wire_token() for sid in self.structured_ids]
        return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")

    @classmethod
    def from_bytes(cls, raw: bytes) -> SanitizedQueryPacket:
        if len(raw) > MAX_SANITIZED_QUERY_BYTES:
            raise ValueError(f"packet exceeds {MAX_SANITIZED_QUERY_BYTES} bytes")
        doc = json.loads(raw.decode("ascii"))
        if int(doc.get("ro", 0)) != 1:
            raise ValueError("non-read-only query packet rejected")
        sids = tuple(StructuredPublicIdentifier.from_wire_token(str(x)) for x in doc.get("s", ()))
        return cls(
            terms=tuple(str(x) for x in doc.get("t", ())),
            structured_ids=sids,
            read_only=True,
            hlc_ts=int(doc.get("hlc", 0)),
            query_digest=str(doc.get("d", "")),
        )


@dataclass(frozen=True)
class EgressDecision:
    """Outcome of the R5 zero-cloud-plaintext outbound egress gate."""

    allowed: bool
    decision: str  # "ALLOW_READONLY_EGRESS" | "DENY_EGRESS"
    reason: str
    packet: SanitizedQueryPacket | None = None
    dropped_unlisted: int = 0


def build_sanitized_query_packet(
    candidate_symbols: Sequence[str] = (),
    *,
    structured_ids: Sequence[StructuredPublicIdentifier | tuple[str, str] | tuple[str, str, tuple[int, ...]]] = (),
    source_node: Any = None,
    taint_local_private: bool = False,
    taint_flags: int = 0,
    raw_hint_text: str = "",
    read_only: bool = True,
    abstraction_library: Any = None,
    hlc_ts: int = 0,
    max_terms: int = MAX_SANITIZED_QUERY_TERMS,
) -> EgressDecision:
    """Construct a read-only ``SanitizedQueryPacket`` via taint blocking + public symbol/slot whitelist.

    Red Line R5 guarantees:
    - ``taint_local_private == 1`` (flag, kwarg, or ``CounterfactualNode.taint_local_private``) ->
      immediate ``DENY_EGRESS`` (even for structured public identifiers).
    - Zero raw plaintext, file paths, or local ``SDMEM001`` strings can pass through: every item
      is either in the closed ``sememe_vsa``/``abstraction_library`` public symbol table OR a
      strictly validated ``StructuredPublicIdentifier(namespace, token_id, version_tuple)``.
    - Strictly ``<= 6`` total query items and serialized wire size ``<= 256`` bytes.
    """
    from ..mind.world import COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE
    from .sememe_vsa import extract_public_sememe_ids

    if not read_only:
        return EgressDecision(allowed=False, decision="DENY_EGRESS", reason="write_egress_forbidden", packet=None)

    node_tainted = bool(getattr(source_node, "taint_local_private", False))
    flag_tainted = bool(int(taint_flags) & COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE)
    if bool(taint_local_private) or node_tainted or flag_tainted:
        return EgressDecision(allowed=False, decision="DENY_EGRESS", reason="taint_local_private", packet=None)

    whitelist = build_public_symbol_whitelist(abstraction_library)
    cap = max(1, min(MAX_SANITIZED_QUERY_TERMS, int(max_terms)))
    selected_terms: list[str] = []
    seen_terms: set[str] = set()
    selected_sids: list[StructuredPublicIdentifier] = []
    seen_sids: set[str] = set()
    dropped = 0

    for item in structured_ids:
        try:
            if isinstance(item, StructuredPublicIdentifier):
                sid = item
            elif isinstance(item, tuple) and len(item) == 2:
                sid = StructuredPublicIdentifier(str(item[0]), str(item[1]))
            elif isinstance(item, tuple) and len(item) == 3:
                sid = StructuredPublicIdentifier(str(item[0]), str(item[1]), tuple(item[2]))
            else:
                dropped += 1
                continue
        except (TypeError, ValueError):
            dropped += 1
            continue
        wt = sid.to_wire_token()
        if wt not in seen_sids:
            seen_sids.add(wt)
            selected_sids.append(sid)

    for item in candidate_symbols:
        norm = str(item).strip().lower()
        if norm in whitelist:
            if norm not in seen_terms:
                seen_terms.add(norm)
                selected_terms.append(norm)
        elif norm:
            dropped += 1

    if raw_hint_text and (len(selected_terms) + len(selected_sids)) < cap:
        for sym in extract_public_sememe_ids(raw_hint_text):
            if sym in whitelist and sym not in seen_terms:
                seen_terms.add(sym)
                selected_terms.append(sym)
                if (len(selected_terms) + len(selected_sids)) >= cap:
                    break

    # Prioritize validated structured IDs + public symbols within total cap <= 6
    selected_sids = selected_sids[:cap]
    rem_cap = max(0, cap - len(selected_sids))
    selected_terms = selected_terms[:rem_cap]

    if not selected_terms and not selected_sids:
        return EgressDecision(
            allowed=False,
            decision="DENY_EGRESS",
            reason="no_whitelisted_public_symbols",
            packet=None,
            dropped_unlisted=dropped,
        )

    # Guarantee exact wire payload <= 256 B
    while selected_terms or selected_sids:
        try:
            pkt = SanitizedQueryPacket(
                terms=tuple(selected_terms),
                structured_ids=tuple(selected_sids),
                read_only=True,
                hlc_ts=int(hlc_ts),
            )
            if len(pkt.to_bytes()) <= MAX_SANITIZED_QUERY_BYTES:
                return EgressDecision(
                    allowed=True,
                    decision="ALLOW_READONLY_EGRESS",
                    reason="whitelisted_public_symbols_ok",
                    packet=pkt,
                    dropped_unlisted=dropped,
                )
        except ValueError:
            pass
        if selected_terms:
            selected_terms.pop()
        elif selected_sids:
            selected_sids.pop()

    return EgressDecision(
        allowed=False,
        decision="DENY_EGRESS",
        reason="payload_exceeds_256b",
        packet=None,
        dropped_unlisted=dropped,
    )


def _extract_clean_claim_summary(payload: Mapping[str, Any]) -> str:
    parts: list[str] = []
    for key in ("summary", "claim", "text", "statement", "fact", "entity", "attribute", "value"):
        v = payload.get(key)
        if v is not None and str(v).strip():
            parts.append(str(v).strip())
    if not parts:
        for k in sorted(payload.keys()):
            v = payload[k]
            if isinstance(v, (str, int, float, bool)) and str(v).strip():
                parts.append(f"{k}:{v}")
    return " ".join(parts)[:512]


def _infer_claim_polarity(summary: str) -> int:
    from .sememe_vsa import clause_polarity

    any_neg, all_neg, has_affirm_act, _ = clause_polarity(summary)
    return -1 if (all_neg or (any_neg and not has_affirm_act)) else 1


@dataclass(frozen=True)
class ExternalClaimEnvelope:
    """Inbound read-only external claim stripped of pixels (R3) and projected into frozen 16K space."""

    claim_id: bytes
    source_domain_hash: bytes
    payload: dict[str, Any]
    coord_16k: np.ndarray
    hlc_ts: int
    origin: int  # Locked to EpistemicOrigin.EXTERNAL_WEB (0x02)
    polarity: int = 1  # +1 affirmative | -1 negated
    surprise_sigma: float = 0.0
    entity_key: str = ""
    attribute_key: str = ""
    claim_value: str = ""
    pixel_fields_stripped: int = 0

    def __post_init__(self) -> None:
        from .provenance import EpistemicOrigin, EpistemicViolationError

        if int(self.origin) != int(EpistemicOrigin.EXTERNAL_WEB):
            raise EpistemicViolationError(
                f"ExternalClaimEnvelope must have origin=EXTERNAL_WEB (0x02), got {self.origin!r}"
            )
        if len(self.claim_id) != 8:
            raise ValueError("claim_id must be 8 bytes")
        if len(self.source_domain_hash) != 16:
            raise ValueError("source_domain_hash must be 16 bytes")

    @classmethod
    def from_raw(
        cls,
        *,
        source_domain: str,
        raw_payload: Mapping[str, Any],
        hlc_ts: int = 0,
        surprise_sigma: float = 0.0,
        polarity: int | None = None,
        quantizer: Any = None,
    ) -> ExternalClaimEnvelope:
        """Sanitize raw inbound web claim via ``strip_pixel_fields`` & project onto 16K canonical basis."""
        from .provenance import EpistemicOrigin, compute_claim_id, strip_pixel_fields

        stripped_cnt = _count_stripped_pixel_fields(raw_payload)
        cleaned = strip_pixel_fields(dict(raw_payload))
        if not isinstance(cleaned, dict):
            cleaned = {}
        summary = _extract_clean_claim_summary(cleaned)
        q = quantizer if quantizer is not None else _get_canonical_16k_quantizer()
        coord = np.asarray(q.project_text_16k(summary), dtype=np.float32)

        dom_norm = str(source_domain or "unknown").strip().lower()
        dom_hash = hashlib.blake2b(dom_norm.encode("utf-8"), digest_size=16, person=b"sd-dom16").digest()
        canonical_bytes = json.dumps(cleaned, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        cid = compute_claim_id(dom_hash + canonical_bytes)

        if polarity is not None:
            pol = -1 if int(polarity) < 0 else 1
        elif "polarity" in cleaned:
            pol = -1 if int(cleaned["polarity"]) < 0 else 1
        else:
            pol = _infer_claim_polarity(summary)

        return cls(
            claim_id=cid,
            source_domain_hash=dom_hash,
            payload=cleaned,
            coord_16k=coord,
            hlc_ts=int(hlc_ts),
            origin=int(EpistemicOrigin.EXTERNAL_WEB),
            polarity=pol,
            surprise_sigma=float(surprise_sigma),
            entity_key=str(cleaned.get("entity", "")).strip().lower(),
            attribute_key=str(cleaned.get("attribute", "")).strip().lower(),
            claim_value=str(cleaned.get("value", "")).strip().lower(),
            pixel_fields_stripped=stripped_cnt,
        )


@dataclass(frozen=True)
class VerifiedClaimRecord:
    claim_id: bytes
    summary: str
    coord_16k: np.ndarray
    polarity: int
    confidence: float
    hlc_ts: int
    attestation: Any
    entity_key: str = ""
    attribute_key: str = ""
    claim_value: str = ""


@dataclass(frozen=True)
class QuarantinedClaimRecord:
    claim_id: bytes
    source_domain_hash: bytes
    reason: str
    hlc_ts: int
    surprise_sigma: float


@dataclass(frozen=True)
class PromotionDecision:
    """Outcome of evaluating an ``INTERNAL_SIM`` or ``EXTERNAL_WEB`` claim for promotion."""

    promoted: bool
    final_origin: int
    reason: str
    attestation: Any = None
    quorum_domains: int = 0
    quorum_cosine: float = 0.0
    quarantined: bool = False


class ExternalClaimVerifier:
    """Anti-poisoning promotion & quarantine gate for ``INTERNAL_SIM`` and ``EXTERNAL_WEB`` claims."""

    def __init__(
        self,
        *,
        verifier: Any = None,
        attestation_key: bytes | None = None,
        identity: Any = None,
        identity_key_path: str | Path | None = None,
        quantizer: Any = None,
        max_future_hlc_skew: int = DEFAULT_MAX_FUTURE_HLC_SKEW,
        quorum_min_sources: int = QUORUM_MIN_SOURCES,
        quorum_min_cosine: float = QUORUM_MIN_COSINE_16K,
        anomaly_surprise_sigma: float = ANOMALY_SURPRISE_SIGMA,
        conflict_cosine_threshold: float = CONFLICT_COSINE_THRESHOLD_16K,
    ) -> None:
        from .provenance import derive_verifier_attestation_key
        from .verifier_loop import SymbolicVerifierLoop

        eff_key = attestation_key
        if eff_key is None and identity is not None:
            eff_key = derive_verifier_attestation_key(identity)
        elif eff_key is None and identity_key_path is not None:
            eff_key = derive_verifier_attestation_key(Path(identity_key_path))

        self.verifier = (
            verifier
            if verifier is not None
            else SymbolicVerifierLoop(attestation_key=eff_key)
        )
        self._attestation_key = eff_key
        self.quantizer = quantizer if quantizer is not None else _get_canonical_16k_quantizer()
        self.max_future_hlc_skew = max(0, int(max_future_hlc_skew))
        self.quorum_min_sources = max(2, int(quorum_min_sources))
        self.quorum_min_cosine = float(quorum_min_cosine)
        self.anomaly_surprise_sigma = float(anomaly_surprise_sigma)
        self.conflict_cosine_threshold = float(conflict_cosine_threshold)

        self.verified_claims: list[VerifiedClaimRecord] = []
        self.pending_web_claims: list[ExternalClaimEnvelope] = []
        self.quarantined_claims: list[QuarantinedClaimRecord] = []
        self.quarantine_count: int = 0

    def _mint_attestation(self, claim_id: bytes, *, verified_hlc: int, proof_kind: int, residual_err: float = 0.0) -> Any:
        if hasattr(self.verifier, "issue_attestation"):
            return self.verifier.issue_attestation(
                claim_id,
                verified_hlc=int(verified_hlc),
                proof_kind=int(proof_kind),
                residual_err=float(residual_err),
            )
        from .provenance import issue_attestation

        return issue_attestation(
            claim_id,
            verified_hlc=int(verified_hlc),
            proof_kind=int(proof_kind),
            residual_err=float(residual_err),
            key=self._attestation_key,
        )

    def _verify_att(self, att: Any) -> bool:
        if hasattr(self.verifier, "verify_attestation"):
            return bool(self.verifier.verify_attestation(att))
        from .provenance import verify_attestation

        return verify_attestation(att, key=self._attestation_key)

    def register_local_verified_claim(
        self,
        summary: str,
        *,
        attestation: Any,
        confidence: float = 0.95,
        polarity: int | None = None,
        entity_key: str = "",
        attribute_key: str = "",
        claim_value: str = "",
        hlc_ts: int = 0,
    ) -> VerifiedClaimRecord:
        """Register an attested ``LOCAL_VERIFIED`` claim as ground truth for conflict checks."""
        from .provenance import EpistemicViolationError

        if not self._verify_att(attestation):
            raise EpistemicViolationError("cannot register LOCAL_VERIFIED claim without valid VerifierAttestation")
        coord = np.asarray(self.quantizer.project_text_16k(summary), dtype=np.float32)
        pol = (-1 if int(polarity) < 0 else 1) if polarity is not None else _infer_claim_polarity(summary)
        rec = VerifiedClaimRecord(
            claim_id=attestation.claim_id,
            summary=str(summary),
            coord_16k=coord,
            polarity=pol,
            confidence=max(0.0, min(1.0, float(confidence))),
            hlc_ts=int(hlc_ts),
            attestation=attestation,
            entity_key=str(entity_key).strip().lower(),
            attribute_key=str(attribute_key).strip().lower(),
            claim_value=str(claim_value).strip().lower(),
        )
        self.verified_claims.append(rec)
        return rec

    def _has_strong_conflict(self, env: ExternalClaimEnvelope) -> tuple[bool, str]:
        for vc in self.verified_claims:
            if vc.confidence < 0.75:
                continue
            if (
                env.entity_key
                and env.attribute_key
                and vc.entity_key == env.entity_key
                and vc.attribute_key == env.attribute_key
                and env.claim_value
                and vc.claim_value
                and env.claim_value != vc.claim_value
            ):
                return True, f"fact_value_conflict:{vc.entity_key}.{vc.attribute_key}"
            cos = _unit_cosine(env.coord_16k, vc.coord_16k)
            if cos >= self.conflict_cosine_threshold and env.polarity != vc.polarity:
                return True, f"polarity_conflict_cos={cos:.3f}"
            if cos <= -self.conflict_cosine_threshold:
                return True, f"antipodal_conflict_cos={cos:.3f}"
        return False, ""

    def _quarantine(self, env: ExternalClaimEnvelope, reason: str) -> PromotionDecision:
        from .provenance import EpistemicOrigin

        self.quarantine_count += 1
        self.quarantined_claims.append(
            QuarantinedClaimRecord(
                claim_id=env.claim_id,
                source_domain_hash=env.source_domain_hash,
                reason=reason,
                hlc_ts=env.hlc_ts,
                surprise_sigma=env.surprise_sigma,
            )
        )
        return PromotionDecision(
            promoted=False,
            final_origin=int(EpistemicOrigin.QUARANTINED),
            reason=reason,
            attestation=None,
            quarantined=True,
        )

    def attempt_self_verify_internal_sim(self, sim_node: Any) -> PromotionDecision:
        """Fail-closed guard: ``INTERNAL_SIM`` nodes are strictly forbidden from self-verification."""
        from .provenance import EpistemicOrigin, EpistemicViolationError

        origin = getattr(sim_node, "origin", EpistemicOrigin.INTERNAL_SIM)
        if int(origin) == int(EpistemicOrigin.INTERNAL_SIM):
            raise EpistemicViolationError(
                "INTERNAL_SIM cannot self-verify; real TASK_POSITIVE execution observation + LOCAL_OBS attestation required"
            )
        raise EpistemicViolationError(f"self-verification forbidden for origin={origin!r}")

    def promote_sim_with_real_observation(
        self,
        sim_node: Any,
        *,
        mode: Any,
        real_tree_snapshot: Any,
        assertions: Sequence[Mapping[str, Any]],
        verified_hlc: int = 0,
        summary: str = "",
    ) -> PromotionDecision:
        """Promote an ``INTERNAL_SIM`` hypothesis ONLY after ``TASK_POSITIVE`` real execution observation."""
        from .provenance import (
            PROOF_KIND_LOCAL_OBS,
            EpistemicOrigin,
            EpistemicViolationError,
        )
        from .verifier_loop import verify_semantic_tree_hard

        mode_str = str(getattr(mode, "value", mode)).strip().lower()
        if mode_str != "task_positive":
            raise EpistemicViolationError(
                f"INTERNAL_SIM promotion requires TASK_POSITIVE real execution mode, got {mode_str!r}"
            )
        if real_tree_snapshot is None or not assertions:
            raise EpistemicViolationError("real ShadowSemanticTree observation and assertions are required")

        cid = getattr(sim_node, "node_digest", None)
        cid_8b = cid[:8] if isinstance(cid, bytes) and len(cid) >= 8 else None
        if hasattr(self.verifier, "verify_semantic_tree_hard"):
            verdict = self.verifier.verify_semantic_tree_hard(
                real_tree_snapshot,
                assertions,
                claim_id=cid_8b,
                verified_hlc=int(verified_hlc),
                proof_kind=PROOF_KIND_LOCAL_OBS,
            )
        else:
            verdict = verify_semantic_tree_hard(
                real_tree_snapshot,
                assertions,
                claim_id=cid_8b,
                verified_hlc=int(verified_hlc),
                proof_kind=PROOF_KIND_LOCAL_OBS,
                key=self._attestation_key,
            )

        if not verdict.passed or verdict.attestation is None:
            return PromotionDecision(
                promoted=False,
                final_origin=int(EpistemicOrigin.INTERNAL_SIM),
                reason=f"real_observation_failed:{verdict.reason}",
                attestation=None,
                quarantined=False,
            )

        self.register_local_verified_claim(
            summary or f"obs:{verdict.details.get('tree_hash', '')}",
            attestation=verdict.attestation,
            confidence=1.0,
            hlc_ts=int(verified_hlc),
        )
        return PromotionDecision(
            promoted=True,
            final_origin=int(EpistemicOrigin.LOCAL_VERIFIED),
            reason="local_observation_verified",
            attestation=verdict.attestation,
            quarantined=False,
        )

    def evaluate_web_claim(
        self,
        envelope: ExternalClaimEnvelope,
        *,
        current_hlc: int = 0,
        local_deterministic_check: Callable[[ExternalClaimEnvelope], Any] | None = None,
        code_snippet: str = "",
        formal_expr: str = "",
        formal_inputs: Sequence[Mapping[str, Any]] | None = None,
        corroborating_envelopes: Sequence[ExternalClaimEnvelope] = (),
        hippo_ppr: Any = None,
        verified_concepts: Sequence[str] = (),
    ) -> PromotionDecision:
        """Evaluate an ``EXTERNAL_WEB`` claim for deterministic/quorum promotion or quarantine."""
        from .provenance import (
            PROOF_KIND_LOCAL_DETERMINISTIC,
            PROOF_KIND_QUORUM_FACT,
            EpistemicOrigin,
            EpistemicViolationError,
        )
        from .verifier_loop import verify_ast_hard, verify_formal_invariant

        if not isinstance(envelope, ExternalClaimEnvelope):
            raise EpistemicViolationError("evaluate_web_claim requires an ExternalClaimEnvelope")

        # 1. Future-skewed HLC -> immediate QUARANTINED
        if int(envelope.hlc_ts) > int(current_hlc) + self.max_future_hlc_skew:
            return self._quarantine(envelope, "future_hlc_skew")

        # 2. Strong contradiction against high-confidence LOCAL_VERIFIED -> immediate QUARANTINED
        conflict, conflict_reason = self._has_strong_conflict(envelope)
        if conflict:
            return self._quarantine(envelope, f"conflicts_with_local_verified:{conflict_reason}")

        # 3. Path A: Local deterministic verification (AST / formal invariant / custom hard verifier)
        has_local_check = bool(local_deterministic_check is not None or code_snippet.strip() or formal_expr.strip())
        if has_local_check:
            det_ok = False
            det_reason = ""
            if local_deterministic_check is not None:
                res = local_deterministic_check(envelope)
                det_ok = bool(getattr(res, "passed", res))
                det_reason = str(getattr(res, "reason", "custom_check"))
            elif code_snippet.strip():
                v = (
                    self.verifier.verify_ast_hard(code_snippet, claim_id=envelope.claim_id, verified_hlc=int(current_hlc))
                    if hasattr(self.verifier, "verify_ast_hard")
                    else verify_ast_hard(code_snippet, claim_id=envelope.claim_id, verified_hlc=int(current_hlc), key=self._attestation_key)
                )
                det_ok = bool(v.passed)
                det_reason = v.reason
            elif formal_expr.strip():
                samples = list(formal_inputs) if formal_inputs else [{"x": x} for x in range(-3, 5)]
                v = verify_formal_invariant((formal_expr,), {}, samples)
                det_ok = bool(v.passed)
                det_reason = "formal_verified" if det_ok else "formal_invariant_failed"

            if not det_ok:
                return self._quarantine(envelope, f"local_deterministic_failed:{det_reason}")

            att = self._mint_attestation(
                envelope.claim_id,
                verified_hlc=max(int(current_hlc), int(envelope.hlc_ts)),
                proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC,
                residual_err=0.0,
            )
            self.register_local_verified_claim(
                _extract_clean_claim_summary(envelope.payload),
                attestation=att,
                confidence=1.0,
                polarity=envelope.polarity,
                entity_key=envelope.entity_key,
                attribute_key=envelope.attribute_key,
                claim_value=envelope.claim_value,
                hlc_ts=max(int(current_hlc), int(envelope.hlc_ts)),
            )
            if hippo_ppr is not None and verified_concepts:
                hippo_ppr.add_document_concepts(
                    verified_concepts,
                    origin_node="verified_web_det",
                    epistemic_origin=int(EpistemicOrigin.LOCAL_VERIFIED),
                )
            return PromotionDecision(
                promoted=True,
                final_origin=int(EpistemicOrigin.LOCAL_VERIFIED),
                reason="local_deterministic_verified",
                attestation=att,
                quorum_domains=1,
                quorum_cosine=1.0,
                quarantined=False,
            )

        # 4. Path B: Multi-source quorum (>= 2 distinct source_domain_hash, 16K cosine >= 0.85, no conflict)
        pool: list[ExternalClaimEnvelope] = [envelope]
        for other in (*corroborating_envelopes, *self.pending_web_claims):
            if not isinstance(other, ExternalClaimEnvelope):
                continue
            if int(other.hlc_ts) > int(current_hlc) + self.max_future_hlc_skew:
                continue
            if other.polarity != envelope.polarity:
                continue
            other_conflict, _ = self._has_strong_conflict(other)
            if other_conflict:
                continue
            pool.append(other)

        aligned_domains: dict[bytes, tuple[ExternalClaimEnvelope, float]] = {
            envelope.source_domain_hash: (envelope, 1.0)
        }
        min_cos = 1.0
        for cand in pool[1:]:
            if cand.source_domain_hash in aligned_domains:
                continue
            cos = _unit_cosine(envelope.coord_16k, cand.coord_16k)
            if cos >= self.quorum_min_cosine:
                if all(_unit_cosine(prev.coord_16k, cand.coord_16k) >= self.quorum_min_cosine for prev, _ in aligned_domains.values()):
                    aligned_domains[cand.source_domain_hash] = (cand, cos)
                    min_cos = min(min_cos, cos)

        if len(aligned_domains) >= self.quorum_min_sources:
            att = self._mint_attestation(
                envelope.claim_id,
                verified_hlc=max(int(current_hlc), int(envelope.hlc_ts)),
                proof_kind=PROOF_KIND_QUORUM_FACT,
                residual_err=max(0.0, 1.0 - min_cos),
            )
            self.register_local_verified_claim(
                _extract_clean_claim_summary(envelope.payload),
                attestation=att,
                confidence=round(min(0.95, min_cos), 4),
                polarity=envelope.polarity,
                entity_key=envelope.entity_key,
                attribute_key=envelope.attribute_key,
                claim_value=envelope.claim_value,
                hlc_ts=max(int(current_hlc), int(envelope.hlc_ts)),
            )
            if hippo_ppr is not None and verified_concepts:
                hippo_ppr.add_document_concepts(
                    verified_concepts,
                    origin_node="verified_web_quorum",
                    epistemic_origin=int(EpistemicOrigin.LOCAL_VERIFIED),
                )
            return PromotionDecision(
                promoted=True,
                final_origin=int(EpistemicOrigin.LOCAL_VERIFIED),
                reason="quorum_verified",
                attestation=att,
                quorum_domains=len(aligned_domains),
                quorum_cosine=round(min_cos, 4),
                quarantined=False,
            )

        # 5. Uncorroborated high-surprise anomaly (> 4.0 sigma) -> QUARANTINED
        if float(envelope.surprise_sigma) > self.anomaly_surprise_sigma:
            return self._quarantine(
                envelope,
                f"uncorroborated_high_surprise_sigma={envelope.surprise_sigma:.2f}",
            )

        # 6. Single uncorroborated source -> hold in volatile pending queue (NOT promoted, ZERO writes)
        self.pending_web_claims.append(envelope)
        return PromotionDecision(
            promoted=False,
            final_origin=int(EpistemicOrigin.EXTERNAL_WEB),
            reason="single_source_uncorroborated",
            attestation=None,
            quorum_domains=len(aligned_domains),
            quorum_cosine=round(min_cos, 4) if len(aligned_domains) > 1 else 0.0,
            quarantined=False,
        )


__all__ = [
    "ALLOWED_PUBLIC_NAMESPACES",
    "ANOMALY_SURPRISE_SIGMA",
    "CONFLICT_COSINE_THRESHOLD_16K",
    "DEFAULT_MAX_FUTURE_HLC_SKEW",
    "MAX_SANITIZED_QUERY_BYTES",
    "MAX_SANITIZED_QUERY_TERMS",
    "QUORUM_MIN_COSINE_16K",
    "QUORUM_MIN_SOURCES",
    "EgressDecision",
    "ExternalClaimEnvelope",
    "ExternalClaimVerifier",
    "PromotionDecision",
    "QuarantinedClaimRecord",
    "SanitizedQueryPacket",
    "StructuredPublicIdentifier",
    "VerifiedClaimRecord",
    "build_public_symbol_whitelist",
    "build_sanitized_query_packet",
]
