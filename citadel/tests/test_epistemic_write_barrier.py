"""Tests for HKDF-derived VerifierAttestation.mac_128 persistence across reloads and EpistemicWriteBarrier."""
from __future__ import annotations

from pathlib import Path

from secdogie_citadel.cortex.provenance import (
    ATTESTATION_HKDF_DOMAIN,
    TAINT_NONE,
    EpistemicWriteBarrier,
    ProofKind,
    VerifierAttestation,
    canonical_claim_hash,
    derive_attestation_key,
    load_or_create_persistent_identity,
)


def test_hkdf_attestation_key_persists_across_identity_reload(tmp_path: Path) -> None:
    keyfile = tmp_path / "node_identity.json"
    ident_1 = load_or_create_persistent_identity(keyfile)
    claim_h = canonical_claim_hash({"fact": "2+2==4"})

    att = VerifierAttestation.issue(
        claim_hash=claim_h,
        proof_kind=ProofKind.LOCAL_DETERMINISTIC,
        identity_or_seed=ident_1,
        taint_flags=TAINT_NONE,
        taint_local_private=0,
    )
    assert len(att.mac_128) == 16

    # Simulate process restart: reload persistent Identity from disk and re-verify
    ident_reloaded = load_or_create_persistent_identity(keyfile)
    assert ident_reloaded.did == ident_1.did
    assert derive_attestation_key(ident_reloaded) == derive_attestation_key(ident_1)
    assert derive_attestation_key(ident_reloaded, domain=b"other.domain.v1") != derive_attestation_key(
        ident_reloaded, domain=ATTESTATION_HKDF_DOMAIN
    )

    barrier = EpistemicWriteBarrier(ident_reloaded)
    ok_dec = barrier.evaluate_write(claim_hash=claim_h, attestation=att)
    assert ok_dec.allowed is True
    assert ok_dec.reason == "ok"

    # Tampered MAC or wrong claim hash or wrong domain must be rejected fail-closed
    tampered = VerifierAttestation(
        claim_hash=att.claim_hash,
        proof_kind=att.proof_kind,
        taint_flags=att.taint_flags,
        taint_local_private=att.taint_local_private,
        issuer_did=att.issuer_did,
        hlc_ts=att.hlc_ts,
        mac_128=bytes([att.mac_128[0] ^ 0xFF]) + att.mac_128[1:],
        verifier_id=att.verifier_id,
    )
    assert barrier.evaluate_write(claim_hash=claim_h, attestation=tampered).allowed is False
    assert barrier.evaluate_write(claim_hash=canonical_claim_hash("other"), attestation=att).allowed is False
    assert barrier.evaluate_write(claim_hash=claim_h, attestation=None).allowed is False

    wrong_domain_barrier = EpistemicWriteBarrier(ident_reloaded, domain=b"secdogie.wrong.domain.v1")
    assert wrong_domain_barrier.evaluate_write(claim_hash=claim_h, attestation=att).allowed is False
