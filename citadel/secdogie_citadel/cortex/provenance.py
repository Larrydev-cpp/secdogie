"""Epistemic Provenance, Cryptographic Verifier Attestation & Zero-Pixel Guard.

Establishes a fail-closed trust boundary between:
- ``LOCAL_VERIFIED`` (0x00): locally observed or deterministically verified facts;
- ``INTERNAL_SIM`` (0x01): offline counterfactual rollout hypotheses (never self-verifying);
- ``EXTERNAL_WEB`` (0x02): read-only external claims pending local verification or quorum;
- ``QUARANTINED`` (0x03): anomalous, contradictory, or poisoned claims isolated from writes.

Every write to long-term ``HippocampalAnchor`` slabs or ``SDMEM001`` shards through the
hard write barrier MUST supply ``origin == EpistemicOrigin.LOCAL_VERIFIED`` together with
a valid HMAC-BLAKE2s ``VerifierAttestation``.

Zero regular expressions (passes ``test_no_text.py``), zero third-party weights (R1),
zero pixel capture or image processing libraries (R3).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Any

# Process-scoped fallback HMAC-BLAKE2s key used ONLY when no persistent Ed25519 Identity or
# explicit key is supplied (production nodes MUST derive via ``derive_verifier_attestation_key``).
DEFAULT_VERIFIER_ATTESTATION_KEY: bytes = os.urandom(32)

VERIFIER_HKDF_SALT: bytes = b"secdogie.verifier.attestation.v1"
VERIFIER_HKDF_INFO_PREFIX: bytes = b"sd-vat1-hmac-blake2s|"

ATTESTATION_DOMAIN_PREFIX: bytes = b"sd-vat1"
ATTESTATION_SIZE_BYTES: int = 33
_ATTESTATION_STRUCT = struct.Struct("<8s6sBH16s")
assert _ATTESTATION_STRUCT.size == ATTESTATION_SIZE_BYTES


def hkdf_sha256(
    ikm: bytes,
    *,
    salt: bytes = VERIFIER_HKDF_SALT,
    info: bytes = b"",
    length: int = 32,
) -> bytes:
    """RFC 5869 HKDF-SHA256 (stdlib only, zero regex, zero third-party deps)."""
    if not isinstance(ikm, (bytes, bytearray)) or len(ikm) < 16:
        raise ValueError("HKDF input keying material must be at least 16 bytes")
    out_len = int(length)
    if out_len <= 0 or out_len > 255 * 32:
        raise ValueError(f"invalid HKDF output length: {out_len}")
    eff_salt = bytes(salt) if salt else (b"\x00" * 32)
    prk = hmac.new(eff_salt, bytes(ikm), hashlib.sha256).digest()
    okm = bytearray()
    t = b""
    counter = 1
    while len(okm) < out_len:
        t = hmac.new(prk, t + bytes(info) + bytes([counter]), hashlib.sha256).digest()
        okm.extend(t)
        counter += 1
    return bytes(okm[:out_len])


def derive_verifier_attestation_key(
    identity_or_seed: Any,
    *,
    salt: bytes = VERIFIER_HKDF_SALT,
    domain_context: str = "",
) -> bytes:
    """Derive a deterministic 32-byte verifier HMAC key via HKDF-SHA256 from a persistent Ed25519 Identity.

    Accepts:
    - ``secdogie_identity.Identity`` (uses private 32 B Ed25519 seed + binds ``identity.did``),
    - ``Path`` / ``os.PathLike`` to an on-disk ``Identity`` keyfile (loaded via ``Identity.load``),
    - raw secret seed ``bytes`` (len >= 16).

    Fails closed on ``PublicIdentity`` (no private seed) so verify-only keys can never mint MACs.
    """
    source = identity_or_seed
    if isinstance(source, (str, os.PathLike)):
        from secdogie_identity import Identity

        source = Identity.load(Path(source))

    did_tag = ""
    if isinstance(source, (bytes, bytearray)):
        seed_bytes = bytes(source)
    else:
        seed_b64 = getattr(source, "seed_b64", None)
        if not isinstance(seed_b64, str) or not seed_b64.strip():
            raise TypeError(
                "derive_verifier_attestation_key requires a private Ed25519 Identity (with seed_b64), "
                "keyfile Path, or >=16B seed bytes — PublicIdentity is rejected fail-closed"
            )
        seed_bytes = base64.b64decode(seed_b64)
        did_tag = str(getattr(source, "did", "") or "").strip()

    if len(seed_bytes) < 16:
        raise ValueError(f"Ed25519 seed must be at least 16 bytes, got {len(seed_bytes)}")

    ctx = str(domain_context or "").strip()
    info = VERIFIER_HKDF_INFO_PREFIX + did_tag.encode("utf-8") + b"|" + ctx.encode("utf-8")
    return hkdf_sha256(seed_bytes, salt=salt, info=info, length=32)

# Exact normalized keys forbidden under R3 (zero pixels / screenshots / image buffers).
FORBIDDEN_PIXEL_KEYS: frozenset[str] = frozenset(
    {
        "bitmap",
        "canvas",
        "data_url",
        "frame_rgb",
        "frame_rgba",
        "framebuffer",
        "image",
        "image_base64",
        "image_bytes",
        "image_data",
        "jpeg",
        "jpg",
        "pixel",
        "pixel_buffer",
        "pixel_data",
        "pixels",
        "png",
        "rgb",
        "rgba",
        "screen_capture",
        "screenshot",
        "screenshot_b64",
        "thumbnail",
        "webp",
    }
)


class EpistemicOrigin(IntEnum):
    """Source-monitoring tag attached to every claim, slot, and rollout node."""

    LOCAL_VERIFIED = 0x00
    INTERNAL_SIM = 0x01
    EXTERNAL_WEB = 0x02
    QUARANTINED = 0x03


class ProofKind(IntEnum):
    """Deterministic proof kind attested inside ``VerifierAttestation``."""

    LOCAL_OBS = 0
    LOCAL_DETERMINISTIC = 1
    QUORUM_FACT = 2


PROOF_KIND_LOCAL_OBS: int = int(ProofKind.LOCAL_OBS)
PROOF_KIND_LOCAL_DETERMINISTIC: int = int(ProofKind.LOCAL_DETERMINISTIC)
PROOF_KIND_QUORUM_FACT: int = int(ProofKind.QUORUM_FACT)
VALID_PROOF_KINDS: frozenset[int] = frozenset(
    {PROOF_KIND_LOCAL_OBS, PROOF_KIND_LOCAL_DETERMINISTIC, PROOF_KIND_QUORUM_FACT}
)


class EpistemicViolationError(PermissionError):
    """Raised fail-closed whenever an unverified, non-local, or forged write crosses a barrier."""


def compute_claim_id(payload: bytes | str) -> bytes:
    """Derive canonical 8-byte claim identifier via BLAKE2s."""
    raw = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)
    return hashlib.blake2s(raw, digest_size=8, person=b"sd-clm8").digest()


def _signing_bytes(
    *,
    claim_id: bytes,
    verified_hlc: int,
    proof_kind: int,
    residual_err_q8: int,
) -> bytes:
    if not isinstance(claim_id, (bytes, bytearray)) or len(claim_id) != 8:
        raise ValueError("claim_id must be exactly 8 bytes")
    hlc_int = int(verified_hlc)
    if hlc_int < 0 or hlc_int >= (1 << 48):
        raise ValueError(f"verified_hlc must fit in 48 bits, got {hlc_int}")
    pk = int(proof_kind)
    if pk not in VALID_PROOF_KINDS:
        raise ValueError(f"proof_kind must be in {sorted(VALID_PROOF_KINDS)}, got {pk}")
    err_q8 = int(residual_err_q8)
    if err_q8 < 0 or err_q8 > 0xFFFF:
        raise ValueError(f"residual_err_q8 must be uint16 (0..65535), got {err_q8}")
    hlc_6b = hlc_int.to_bytes(6, "big")
    return ATTESTATION_DOMAIN_PREFIX + bytes(claim_id) + hlc_6b + struct.pack("<BH", pk, err_q8)


def compute_attestation_mac(
    key: bytes,
    *,
    claim_id: bytes,
    verified_hlc: int,
    proof_kind: int,
    residual_err_q8: int,
) -> bytes:
    """Compute 16-byte HMAC-BLAKE2s authentication tag over attestation fields."""
    if not isinstance(key, (bytes, bytearray)) or len(key) < 16:
        raise ValueError("attestation HMAC key must be at least 16 bytes")
    msg = _signing_bytes(
        claim_id=claim_id,
        verified_hlc=verified_hlc,
        proof_kind=proof_kind,
        residual_err_q8=residual_err_q8,
    )
    return hmac.new(bytes(key), msg, hashlib.blake2s).digest()[:16]


@dataclass(frozen=True)
class VerifierAttestation:
    """Cryptographically authenticated proof record (33 bytes wire size).

    Fields:
    - ``claim_id`` (8 B): BLAKE2s-64 identifier of the attested claim or anchor payload.
    - ``verified_hlc`` (6 B): 48-bit Hybrid Logical Clock tick at verification time.
    - ``proof_kind`` (1 B): ``0=LOCAL_OBS``, ``1=LOCAL_DETERMINISTIC``, ``2=QUORUM_FACT``.
    - ``residual_err_q8`` (2 B): fixed-point residual error scaled by 256 (0..65535).
    - ``mac_128`` (16 B): HMAC-BLAKE2s truncated to 128 bits.
    """

    claim_id: bytes
    verified_hlc: int
    proof_kind: int
    residual_err_q8: int
    mac_128: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.claim_id, bytes) or len(self.claim_id) != 8:
            raise ValueError(f"claim_id must be 8 bytes, got {type(self.claim_id).__name__} len={len(self.claim_id) if isinstance(self.claim_id, (bytes, bytearray)) else 'n/a'}")
        if not isinstance(self.verified_hlc, int) or isinstance(self.verified_hlc, bool) or not (0 <= self.verified_hlc < (1 << 48)):
            raise ValueError(f"verified_hlc must be a 48-bit unsigned int, got {self.verified_hlc!r}")
        if not isinstance(self.proof_kind, int) or isinstance(self.proof_kind, bool) or self.proof_kind not in VALID_PROOF_KINDS:
            raise ValueError(f"proof_kind must be in (0, 1, 2), got {self.proof_kind!r}")
        if not isinstance(self.residual_err_q8, int) or isinstance(self.residual_err_q8, bool) or not (0 <= self.residual_err_q8 <= 0xFFFF):
            raise ValueError(f"residual_err_q8 must be uint16, got {self.residual_err_q8!r}")
        if not isinstance(self.mac_128, bytes) or len(self.mac_128) != 16:
            raise ValueError("mac_128 must be exactly 16 bytes")

    def signing_payload(self) -> bytes:
        return _signing_bytes(
            claim_id=self.claim_id,
            verified_hlc=self.verified_hlc,
            proof_kind=self.proof_kind,
            residual_err_q8=self.residual_err_q8,
        )

    def to_bytes(self) -> bytes:
        hlc_6b = self.verified_hlc.to_bytes(6, "big")
        return _ATTESTATION_STRUCT.pack(
            self.claim_id,
            hlc_6b,
            self.proof_kind,
            self.residual_err_q8,
            self.mac_128,
        )

    @classmethod
    def from_bytes(cls, raw: bytes | memoryview) -> VerifierAttestation:
        buf = bytes(raw)
        if len(buf) != ATTESTATION_SIZE_BYTES:
            raise ValueError(f"VerifierAttestation must be {ATTESTATION_SIZE_BYTES} bytes, got {len(buf)}")
        claim_id, hlc_6b, proof_kind, residual_err_q8, mac_128 = _ATTESTATION_STRUCT.unpack(buf)
        return cls(
            claim_id=claim_id,
            verified_hlc=int.from_bytes(hlc_6b, "big"),
            proof_kind=int(proof_kind),
            residual_err_q8=int(residual_err_q8),
            mac_128=mac_128,
        )


def issue_attestation(
    claim_id: bytes | str,
    *,
    verified_hlc: int = 0,
    proof_kind: int = PROOF_KIND_LOCAL_DETERMINISTIC,
    residual_err: float = 0.0,
    residual_err_q8: int | None = None,
    key: bytes | None = None,
) -> VerifierAttestation:
    """Mint a signed HMAC-BLAKE2s ``VerifierAttestation`` for a verified claim."""
    cid = claim_id if isinstance(claim_id, bytes) and len(claim_id) == 8 else compute_claim_id(claim_id)
    err_q8 = (
        int(residual_err_q8)
        if residual_err_q8 is not None
        else max(0, min(0xFFFF, int(round(max(0.0, float(residual_err)) * 256.0))))
    )
    use_key = DEFAULT_VERIFIER_ATTESTATION_KEY if key is None else bytes(key)
    mac = compute_attestation_mac(
        use_key,
        claim_id=cid,
        verified_hlc=int(verified_hlc),
        proof_kind=int(proof_kind),
        residual_err_q8=err_q8,
    )
    return VerifierAttestation(
        claim_id=cid,
        verified_hlc=int(verified_hlc),
        proof_kind=int(proof_kind),
        residual_err_q8=err_q8,
        mac_128=mac,
    )


def verify_attestation(
    attestation: VerifierAttestation | None,
    *,
    key: bytes | None = None,
    expected_claim_id: bytes | None = None,
    allowed_proof_kinds: frozenset[int] | None = None,
    max_residual_err_q8: int | None = None,
) -> bool:
    """Fail-closed constant-time verification of a ``VerifierAttestation``."""
    if not isinstance(attestation, VerifierAttestation):
        return False
    if attestation.proof_kind not in VALID_PROOF_KINDS:
        return False
    if allowed_proof_kinds is not None and attestation.proof_kind not in allowed_proof_kinds:
        return False
    if expected_claim_id is not None:
        if not isinstance(expected_claim_id, bytes) or len(expected_claim_id) != 8:
            return False
        if not hmac.compare_digest(attestation.claim_id, expected_claim_id):
            return False
    if max_residual_err_q8 is not None and attestation.residual_err_q8 > int(max_residual_err_q8):
        return False
    use_key = DEFAULT_VERIFIER_ATTESTATION_KEY if key is None else bytes(key)
    try:
        expected_mac = compute_attestation_mac(
            use_key,
            claim_id=attestation.claim_id,
            verified_hlc=attestation.verified_hlc,
            proof_kind=attestation.proof_kind,
            residual_err_q8=attestation.residual_err_q8,
        )
    except ValueError:
        return False
    return hmac.compare_digest(attestation.mac_128, expected_mac)


def require_local_verified_origin(
    origin: EpistemicOrigin | int,
    *,
    context: str = "write",
) -> EpistemicOrigin:
    """Fail-closed guard requiring strictly ``EpistemicOrigin.LOCAL_VERIFIED``."""
    if isinstance(origin, bool):
        raise EpistemicViolationError(f"{context}: invalid boolean epistemic origin")
    try:
        parsed = EpistemicOrigin(int(origin))
    except (TypeError, ValueError) as exc:
        raise EpistemicViolationError(f"{context}: unknown epistemic origin {origin!r}") from exc
    if parsed != EpistemicOrigin.LOCAL_VERIFIED:
        raise EpistemicViolationError(
            f"{context}: epistemic barrier rejected origin={parsed.name} (only LOCAL_VERIFIED permitted)"
        )
    return parsed


def enforce_epistemic_write_barrier(
    *,
    origin: EpistemicOrigin | int,
    attestation: VerifierAttestation | None,
    verifier: Any = None,
    attestation_key: bytes | None = None,
    expected_claim_id: bytes | None = None,
    allowed_proof_kinds: frozenset[int] | None = None,
    max_residual_err_q8: int | None = None,
    context: str = "memory_write",
) -> VerifierAttestation:
    """Enforce the dual write barrier: ``origin == LOCAL_VERIFIED`` AND verified attestation."""
    require_local_verified_origin(origin, context=context)
    if attestation is None or not isinstance(attestation, VerifierAttestation):
        raise EpistemicViolationError(f"{context}: missing VerifierAttestation")

    if verifier is not None and hasattr(verifier, "verify_attestation"):
        ok = bool(
            verifier.verify_attestation(
                attestation,
                expected_claim_id=expected_claim_id,
                allowed_proof_kinds=allowed_proof_kinds,
                max_residual_err_q8=max_residual_err_q8,
            )
        )
    else:
        ok = verify_attestation(
            attestation,
            key=attestation_key,
            expected_claim_id=expected_claim_id,
            allowed_proof_kinds=allowed_proof_kinds,
            max_residual_err_q8=max_residual_err_q8,
        )

    if not ok:
        raise EpistemicViolationError(f"{context}: VerifierAttestation failed cryptographic verification")
    return attestation


def _is_forbidden_pixel_key(key: Any) -> bool:
    norm = str(key).strip().lower().replace("-", "_")
    if norm in FORBIDDEN_PIXEL_KEYS:
        return True
    for marker in ("pixel", "screenshot", "framebuffer", "image_bytes", "frame_rgb"):
        if marker in norm:
            return True
    return False


def strip_pixel_fields(obj: Any) -> Any:
    """Recursively strip any pixel, screenshot, or inline image payload fields (R3, zero regex)."""
    if isinstance(obj, Mapping):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if _is_forbidden_pixel_key(k):
                continue
            if isinstance(v, str) and v.lstrip().lower().startswith("data:image/"):
                continue
            out[str(k)] = strip_pixel_fields(v)
        return out
    if isinstance(obj, list):
        return [
            strip_pixel_fields(item)
            for item in obj
            if not (isinstance(item, str) and item.lstrip().lower().startswith("data:image/"))
        ]
    if isinstance(obj, tuple):
        return tuple(
            strip_pixel_fields(item)
            for item in obj
            if not (isinstance(item, str) and item.lstrip().lower().startswith("data:image/"))
        )
    if isinstance(obj, str) and obj.lstrip().lower().startswith("data:image/"):
        return ""
    return obj


__all__ = [
    "ATTESTATION_DOMAIN_PREFIX",
    "ATTESTATION_SIZE_BYTES",
    "DEFAULT_VERIFIER_ATTESTATION_KEY",
    "FORBIDDEN_PIXEL_KEYS",
    "PROOF_KIND_LOCAL_DETERMINISTIC",
    "PROOF_KIND_LOCAL_OBS",
    "PROOF_KIND_QUORUM_FACT",
    "VALID_PROOF_KINDS",
    "VERIFIER_HKDF_INFO_PREFIX",
    "VERIFIER_HKDF_SALT",
    "EpistemicOrigin",
    "EpistemicViolationError",
    "ProofKind",
    "VerifierAttestation",
    "compute_attestation_mac",
    "compute_claim_id",
    "derive_verifier_attestation_key",
    "enforce_epistemic_write_barrier",
    "hkdf_sha256",
    "issue_attestation",
    "require_local_verified_origin",
    "strip_pixel_fields",
    "verify_attestation",
]
