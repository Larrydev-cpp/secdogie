"""Tests for MetacognitiveCalibrator ECE, Brier score, and temperature scaling calibration."""
from __future__ import annotations

from secdogie_life.pulse import MetacognitiveCalibrator


def test_metacognitive_calibrator_reduces_ece_and_brier_on_overconfident_model() -> None:
    cal = MetacognitiveCalibrator(num_bins=10)
    # Overconfident predictions: predicts 0.92 confidence on 20 samples that are only 60% accurate
    for i in range(20):
        cal.record(0.92, correct=(i < 12))
    # Also 20 samples at 0.85 confidence that are 55% accurate
    for i in range(20):
        cal.record(0.85, correct=(i < 11))

    before = cal.report(calibrated=False)
    assert before.count == 40
    assert before.ece > 0.25
    assert before.brier_score > 0.28

    fitted_temp = cal.fit_temperature()
    assert fitted_temp > 1.0

    after = cal.report(calibrated=True)
    assert after.ece < before.ece
    assert after.brier_score < before.brier_score
    assert after.ece < 0.08
