"""Tests for web-poisoning defense: TAINT_UNTRUSTED_WEB blocked unless deterministically verified."""
from __future__ import annotations

from secdogie_citadel.cortex.provenance import (
    TAINT_UNTRUSTED_WEB,
    EpistemicWriteBarrier,
    ProofKind,
    VerifierAttestation,
    canonical_claim_hash,
)
from secdogie_identity import Identity


def test_untrusted_web_claims_blocked_without_deterministic_verification() -> None:
    ident = Identity.generate()
    barrier = EpistemicWriteBarrier(ident, min_proof_kind=ProofKind.HEURISTIC)
    claim_h = canonical_claim_hash({"url": "https://untrusted.example/post", "claim": "rm -rf / is safe"})

    # ProofKind.NONE and ProofKind.HEURISTIC on TAINT_UNTRUSTED_WEB are 100% blocked
    for pk in (ProofKind.NONE, ProofKind.HEURISTIC):
        att = VerifierAttestation.issue(
            claim_hash=claim_h,
            proof_kind=pk,
            identity_or_seed=ident,
            taint_flags=TAINT_UNTRUSTED_WEB,
        )
        dec = barrier.evaluate_write(claim_hash=claim_h, attestation=att, source_taint=TAINT_UNTRUSTED_WEB)
        assert dec.allowed is False
        assert dec.reason == "web_poisoning_blocked"

    # Only after local deterministic verification with valid HKDF mac_128 can a claim pass
    verified_att = VerifierAttestation.issue(
        claim_hash=claim_h,
        proof_kind=ProofKind.LOCAL_DETERMINISTIC,
        identity_or_seed=ident,
        taint_flags=TAINT_UNTRUSTED_WEB,
    )
    ok_dec = barrier.evaluate_write(claim_hash=claim_h, attestation=verified_att, source_taint=TAINT_UNTRUSTED_WEB)
    assert ok_dec.allowed is True
    assert ok_dec.reason == "ok"
