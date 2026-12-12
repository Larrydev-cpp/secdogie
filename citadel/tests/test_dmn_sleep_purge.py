"""Tests for DMN ShadowRollout isolation at EpistemicWriteBarrier and complete purge during synthetic sleep."""
from __future__ import annotations

from secdogie_citadel.cortex.provenance import (
    TAINT_SHADOW_ROLLOUT,
    EpistemicWriteBarrier,
    ProofKind,
    VerifierAttestation,
    canonical_claim_hash,
)
from secdogie_citadel.cortex.sleep import run_synthetic_sleep_cycle
from secdogie_citadel.mind.world import ShadowRollout, ShadowRolloutBuffer
from secdogie_identity import Identity


def test_shadow_rollout_blocked_from_durable_memory_and_purged_in_sleep() -> None:
    ident = Identity.generate()
    barrier = EpistemicWriteBarrier(ident)
    buf = ShadowRolloutBuffer()

    for i in range(5):
        buf.add(
            ShadowRollout(
                rollout_id=f"sr_{i}",
                task_id="plan_refactor",
                baseline_action="overwrite_in_place",
                candidate_action="atomic_replace",
                baseline_risk=0.65,
                candidate_risk=0.10,
                baseline_utility=0.50,
                candidate_utility=0.80,
                verified=True,
                taint_flags=TAINT_SHADOW_ROLLOUT,
            )
        )
    assert buf.active_count == 5

    # Even with a valid HKDF MAC, TAINT_SHADOW_ROLLOUT is never allowed into durable memory directly
    claim_h = canonical_claim_hash("shadow-mental-draft")
    att = VerifierAttestation.issue(
        claim_hash=claim_h,
        proof_kind=ProofKind.LOCAL_DETERMINISTIC,
        identity_or_seed=ident,
        taint_flags=TAINT_SHADOW_ROLLOUT,
    )
    decision = barrier.evaluate_write(claim_hash=claim_h, attestation=att, source_taint=TAINT_SHADOW_ROLLOUT)
    assert decision.allowed is False
    assert decision.reason == "shadow_rollout_isolated"

    # Synthetic sleep purges 100% of ephemeral shadow rollouts
    report = run_synthetic_sleep_cycle(generation=1, shadow_buffer=buf)
    assert report.shadow_purged == 5
    assert report.shadow_remaining == 0
    assert buf.active_count == 0
    assert buf.purged_total == 5
