"""Tests for DMN counterfactual rollout gain evaluation and optimal candidate selection."""
from __future__ import annotations

from secdogie_citadel.mind.world import ShadowRollout, ShadowRolloutBuffer


def test_counterfactual_rollout_gain_and_best_selection() -> None:
    buf = ShadowRolloutBuffer()
    buf.add(
        ShadowRollout(
            rollout_id="r_neutral",
            task_id="deploy",
            baseline_action="direct_push",
            candidate_action="direct_push_retry",
            baseline_risk=0.60,
            candidate_risk=0.55,
            baseline_utility=0.50,
            candidate_utility=0.52,
            verified=False,
        )
    )
    buf.add(
        ShadowRollout(
            rollout_id="r_safe_atomic",
            task_id="deploy",
            baseline_action="direct_push",
            candidate_action="staged_verify_atomic_swap",
            baseline_risk=0.60,
            candidate_risk=0.05,
            baseline_utility=0.50,
            candidate_utility=0.85,
            verified=True,
        )
    )

    overall_gain = buf.evaluate_counterfactual_gain(verified_only=False)
    verified_gain = buf.evaluate_counterfactual_gain(verified_only=True)
    assert overall_gain > 0.0
    assert verified_gain > overall_gain

    best = buf.best_rollout()
    assert best is not None
    assert best.rollout_id == "r_safe_atomic"
    assert best.counterfactual_gain > 0.85
