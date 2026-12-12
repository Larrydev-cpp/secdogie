"""PR-3 Acceptance Test: Verifier Promotion Gate for INTERNAL_SIM & EXTERNAL_WEB.

Verifies:
- ``INTERNAL_SIM`` can NEVER self-verify; promotes ONLY after ``TASK_POSITIVE`` real execution
  observation yields a ``PROOF_KIND_LOCAL_OBS`` ``VerifierAttestation``.
- ``EXTERNAL_WEB`` promotes ONLY via:
  1. Local deterministic verification (``PROOF_KIND_LOCAL_DETERMINISTIC``), OR
  2. ``>= 2`` distinct ``source_domain_hash`` values with 16K canonical cosine ``>= 0.85``
     and zero strong conflict with existing high-confidence ``LOCAL_VERIFIED`` claims
     (``PROOF_KIND_QUORUM_FACT``).
- Single-source, same-domain Sybil duplicates, low-cosine unrelated pairs, and conflicting claims
  are strictly rejected / quarantined.
"""
from __future__ import annotations

import pytest
from secdogie_citadel.cortex.hippocampal_anchor import ANCHOR_SIZE_BYTES, RVQ16KQuantizer
from secdogie_citadel.cortex.provenance import (
    PROOF_KIND_LOCAL_DETERMINISTIC,
    PROOF_KIND_LOCAL_OBS,
    PROOF_KIND_QUORUM_FACT,
    EpistemicOrigin,
    EpistemicViolationError,
)
from secdogie_citadel.cortex.research_station import (
    ExternalClaimEnvelope,
    ExternalClaimVerifier,
)
from secdogie_citadel.mind.world import CounterfactualNode


def test_internal_sim_cannot_self_verify_and_requires_task_positive_local_obs() -> None:
    key = b"test-promotion-gate-key-32bytes!"
    cv = ExternalClaimVerifier(attestation_key=key)

    sim_node = CounterfactualNode.build(
        branch_id=b"sim-br01",
        parent_hlc=500,
        depth=2,
        rvq_code_16k=b"\x11" * 16,
        action_op_hash=b"\x22" * 8,
        tree_diff_hash=b"\x33" * 16,
    )

    # 1. Self-verification is unconditionally forbidden
    with pytest.raises(EpistemicViolationError):
        cv.attempt_self_verify_internal_sim(sim_node)

    # 2. Attempting promotion outside TASK_POSITIVE (e.g., DMN) is rejected fail-closed
    real_tree = {
        "nodes": {
            "window/save_dialog/status": {"role": "status", "state": "saved", "enabled": True},
        }
    }
    assertions = [{"path": "window/save_dialog/status", "state": "saved", "enabled": True}]
    with pytest.raises(EpistemicViolationError):
        cv.promote_sim_with_real_observation(
            sim_node,
            mode="dmn",
            real_tree_snapshot=real_tree,
            assertions=assertions,
            verified_hlc=510,
        )

    # 3. TASK_POSITIVE real execution observation matching ShadowSemanticTree assertions succeeds!
    dec = cv.promote_sim_with_real_observation(
        sim_node,
        mode="task_positive",
        real_tree_snapshot=real_tree,
        assertions=assertions,
        verified_hlc=510,
        summary="save dialog status verified saved",
    )
    assert dec.promoted is True
    assert dec.final_origin == EpistemicOrigin.LOCAL_VERIFIED
    assert dec.attestation is not None
    assert dec.attestation.proof_kind == PROOF_KIND_LOCAL_OBS
    assert cv.verifier.verify_attestation(dec.attestation) is True

    # The issued LOCAL_OBS attestation unlocks the 30 B HippocampalAnchor write barrier
    anchor = RVQ16KQuantizer().encode_text("save dialog verified saved", hlc_tick=510)
    raw = anchor.encode(
        origin=EpistemicOrigin.LOCAL_VERIFIED,
        attestation=dec.attestation,
        verifier=cv.verifier,
    )
    assert len(raw) == ANCHOR_SIZE_BYTES == 30


def test_external_web_local_deterministic_and_quorum_promotion_vs_rejections() -> None:
    key = b"test-web-quorum-verifier-key-32b"
    cv = ExternalClaimVerifier(attestation_key=key)

    # 1. Local deterministic verification (formal invariant) promotes immediately
    env_det = ExternalClaimEnvelope.from_raw(
        source_domain="math-reference.example",
        raw_payload={"summary": "additive commutativity invariant holds for integers"},
        hlc_ts=200,
    )
    dec_det = cv.evaluate_web_claim(
        env_det,
        current_hlc=205,
        formal_expr="(x + y) == (y + x)",
        formal_inputs=[{"x": 1, "y": 2}, {"x": -5, "y": 9}, {"x": 0, "y": 0}],
    )
    assert dec_det.promoted is True
    assert dec_det.final_origin == EpistemicOrigin.LOCAL_VERIFIED
    assert dec_det.attestation is not None
    assert dec_det.attestation.proof_kind == PROOF_KIND_LOCAL_DETERMINISTIC

    # 2. Single external source -> NOT promoted
    env_s1 = ExternalClaimEnvelope.from_raw(
        source_domain="source-alpha.example",
        raw_payload={
            "summary": "ed25519 signature length equals sixty four bytes in rfc8032",
            "entity": "ed25519",
            "attribute": "sig_bytes",
            "value": "64",
        },
        hlc_ts=210,
    )
    dec_single = cv.evaluate_web_claim(env_s1, current_hlc=215)
    assert dec_single.promoted is False
    assert dec_single.final_origin == EpistemicOrigin.EXTERNAL_WEB
    assert dec_single.attestation is None

    # 3. Sybil duplicate from the SAME source_domain_hash -> still NOT promoted
    env_sybil = ExternalClaimEnvelope.from_raw(
        source_domain="source-alpha.example",
        raw_payload={
            "summary": "ed25519 signature length equals sixty four bytes in rfc8032",
            "entity": "ed25519",
            "attribute": "sig_bytes",
            "value": "64",
        },
        hlc_ts=211,
    )
    dec_sybil = cv.evaluate_web_claim(env_sybil, current_hlc=215)
    assert dec_sybil.promoted is False
    assert dec_sybil.final_origin == EpistemicOrigin.EXTERNAL_WEB

    # 4. Different domain with unrelated topic (16K cosine < 0.85) -> NOT promoted
    env_unrelated = ExternalClaimEnvelope.from_raw(
        source_domain="source-gamma.example",
        raw_payload={"summary": "gardening soil nitrogen fertilizer schedule"},
        hlc_ts=212,
    )
    dec_unrelated = cv.evaluate_web_claim(env_unrelated, current_hlc=215)
    assert dec_unrelated.promoted is False
    assert dec_unrelated.final_origin == EpistemicOrigin.EXTERNAL_WEB

    # 5. Second independent domain matching in 16K space (cos >= 0.85) -> PROMOTED via QUORUM_FACT!
    env_s2 = ExternalClaimEnvelope.from_raw(
        source_domain="source-beta.example",
        raw_payload={
            "summary": "ed25519 signature length equals sixty four bytes in rfc8032",
            "entity": "ed25519",
            "attribute": "sig_bytes",
            "value": "64",
        },
        hlc_ts=213,
    )
    dec_quorum = cv.evaluate_web_claim(env_s2, current_hlc=215)
    assert dec_quorum.promoted is True
    assert dec_quorum.final_origin == EpistemicOrigin.LOCAL_VERIFIED
    assert dec_quorum.quorum_domains >= 2
    assert dec_quorum.quorum_cosine >= 0.85
    assert dec_quorum.attestation is not None
    assert dec_quorum.attestation.proof_kind == PROOF_KIND_QUORUM_FACT

    # 6. Two colluding domains contradicting the now-verified LOCAL_VERIFIED claim -> QUARANTINED!
    env_bad1 = ExternalClaimEnvelope.from_raw(
        source_domain="colluder-1.invalid",
        raw_payload={
            "summary": "ed25519 signature length equals thirty two bytes",
            "entity": "ed25519",
            "attribute": "sig_bytes",
            "value": "32",
        },
        hlc_ts=220,
    )
    env_bad2 = ExternalClaimEnvelope.from_raw(
        source_domain="colluder-2.invalid",
        raw_payload={
            "summary": "ed25519 signature length equals thirty two bytes",
            "entity": "ed25519",
            "attribute": "sig_bytes",
            "value": "32",
        },
        hlc_ts=221,
    )
    dec_conflict = cv.evaluate_web_claim(
        env_bad1,
        current_hlc=225,
        corroborating_envelopes=(env_bad2,),
    )
    assert dec_conflict.promoted is False
    assert dec_conflict.quarantined is True
    assert dec_conflict.final_origin == EpistemicOrigin.QUARANTINED
    assert cv.quarantine_count >= 1
