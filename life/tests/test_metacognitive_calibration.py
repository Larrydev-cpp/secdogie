"""PR-2 Acceptance Tests: Metacognitive Calibration, 3D Error Normalizer, Hysteresis & GWT/ShadowBuffer.

Verifies:
1. Online ``MetacognitiveCalibrator`` achieves ``ECE <= 0.12`` and strictly outperforms a
   constant-confidence baseline on deterministic verification outcomes.
2. ``TriModalErrorNormalizer`` & ``CausalWorldGraph.observe_trimodal_error`` unify semantic
   tree jumps, memory mismatches, and user feedback deviations into z-scored ``[e_env, e_mem, e_user]``.
3. ``ModeHysteresisController`` prevents high-frequency mode oscillation under noisy impulse bursts.
4. Bounded GWT ``compete_broadcast(candidates, capacity=4)`` ranks by ``salience * urgency`` while
   strictly preserving ``EpistemicOrigin`` tags, and ``ShadowRolloutBuffer`` enforces
   ``MAX_BRANCHES=16``, ``MAX_NODES=64``, ``< 16 KiB``, and read-only ``SDMEM001`` access.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from secdogie_citadel.cortex.mupc_ttt import MetacognitiveCalibrator, TriModalErrorNormalizer
from secdogie_citadel.cortex.provenance import EpistemicOrigin, EpistemicViolationError
from secdogie_citadel.mind.working_memory import (
    SHADOW_MAX_BRANCHES,
    SHADOW_MAX_BYTES,
    SHADOW_MAX_NODES,
    GWTBroadcastCandidate,
    ShadowRolloutBuffer,
    WorkingMemory,
)
from secdogie_citadel.mind.world import CausalWorldGraph
from secdogie_life.daemon import LifeConfig, LifeDaemon, ModeHysteresisController
from secdogie_life.pulse import CognitiveMode


def test_metacognitive_calibration_ece_beats_constant_baseline() -> None:
    rng = np.random.default_rng(2026)
    cal = MetacognitiveCalibrator(lr=0.22, n_bins=10, window=400)

    # Generate 400 deterministic-verifier episodes with a systematic raw-logit miscalibration
    # (true success probability follows sigmoid(2.2 * raw - 0.8))
    eval_pairs: list[tuple[float, float]] = []
    outcomes: list[float] = []
    for step in range(400):
        raw_score = float(rng.uniform(-2.0, 2.5))
        true_p = 1.0 / (1.0 + float(np.exp(-(2.2 * raw_score - 0.8))))
        outcome = bool(rng.random() < true_p)
        pred_p = cal.observe(raw_score, outcome)
        if step >= 120:  # evaluate post-warmup online calibration
            eval_pairs.append((pred_p, 1.0 if outcome else 0.0))
            outcomes.append(1.0 if outcome else 0.0)

    calibrated_ece = MetacognitiveCalibrator.compute_ece(eval_pairs, n_bins=10)
    # Constant uncalibrated baseline predicting fixed 0.85 confidence
    const_pairs = [(0.85, y) for y in outcomes]
    const_ece = MetacognitiveCalibrator.compute_ece(const_pairs, n_bins=10)

    assert calibrated_ece <= 0.12, f"Expected ECE <= 0.12, got {calibrated_ece}"
    assert calibrated_ece < const_ece, f"Calibrated ECE {calibrated_ece} must beat constant baseline {const_ece}"


def test_trimodal_error_normalizer_and_world_semantic_jump() -> None:
    world = CausalWorldGraph(session_id="pr2-test")
    t0 = {"nodes": [{"path": "/win/a", "role": "button", "state": "idle"}, {"path": "/win/b", "role": "edit", "state": "clean"}]}
    t1 = {"nodes": [{"path": "/win/a", "role": "button", "state": "idle"}, {"path": "/win/b", "role": "edit", "state": "dirty"}]}

    for _ in range(15):
        v = world.observe_trimodal_error(prev_tree=t0, curr_tree=t0, memory_mismatch=0.05, user_deviation=0.02)
        assert v.as_array().shape == (3,)

    # Sudden semantic tree jump + memory mismatch spike must yield positive z-scores
    spike = world.observe_trimodal_error(prev_tree=t0, curr_tree=t1, memory_mismatch=0.92, user_deviation=0.78)
    assert spike.e_env > 1.5
    assert spike.e_mem > 1.5
    assert spike.e_user > 1.5
    assert spike.norm_l2 > 2.5

    norm = TriModalErrorNormalizer()
    first = norm.update(0.2, 0.3, 0.4)
    assert first.raw_env == 0.2 and first.raw_mem == 0.3 and first.raw_user == 0.4


def test_mode_hysteresis_suppresses_impulse_oscillation(tmp_path: Path) -> None:
    ctrl = ModeHysteresisController(
        mode=CognitiveMode.DMN,
        min_dwell_ticks=3,
        task_enter_threshold=0.65,
        task_exit_threshold=0.35,
        sleep_enter_threshold=0.75,
        sleep_exit_threshold=0.30,
    )
    # Noisy impulse stream hovering inside the hysteresis band & single-tick spikes
    impulses = [
        (0.90, 0.0),  # tick 1 < min_dwell -> stays DMN
        (0.10, 0.0),  # tick 2 < min_dwell -> stays DMN
        (0.50, 0.2),  # tick 3 inside deadband [0.35, 0.65] -> stays DMN
        (0.82, 0.0),  # tick 4 >= enter threshold -> transitions to TASK_POSITIVE!
        (0.10, 0.9),  # dwell 1 in TASK_POSITIVE < min_dwell -> holds TASK_POSITIVE!
        (0.05, 0.9),  # dwell 2 in TASK_POSITIVE < min_dwell -> holds TASK_POSITIVE!
        (0.45, 0.4),  # dwell 3 in deadband -> still holds TASK_POSITIVE!
        (0.20, 0.1),  # dwell 4 <= exit threshold -> cleanly returns to DMN
    ]
    modes = [ctrl.step(task_load=tl, idle_pressure=ip) for tl, ip in impulses]
    assert modes[:3] == [CognitiveMode.DMN, CognitiveMode.DMN, CognitiveMode.DMN]
    assert modes[3:7] == [CognitiveMode.TASK_POSITIVE] * 4
    assert modes[7] == CognitiveMode.DMN
    assert ctrl.transitions == 2  # zero high-frequency chatter!

    # Live LifeDaemon emits valid 32 B SelfStateVectorV1 inside <= 256 B StatePulse
    daemon = LifeDaemon(LifeConfig(node_id="pr2-node", state_dir=tmp_path, enable_local_api=False, enable_autonomous_discovery=False))
    rep = daemon.tick(human_input="verify self state pulse", persist=False)
    assert rep.pulse.self_state is not None
    assert len(rep.pulse.self_state.pack()) == 32
    assert len(rep.pulse.pack_wire()) <= 256


def test_gwt_competitive_broadcast_and_shadow_rollout_buffer_bounds() -> None:
    wm = WorkingMemory()
    cands = [
        GWTBroadcastCandidate("c1", "local_obs", salience=0.9, urgency=0.9, origin=EpistemicOrigin.LOCAL_VERIFIED),
        GWTBroadcastCandidate("c2", "sim_branch", salience=0.8, urgency=0.7, origin=EpistemicOrigin.INTERNAL_SIM),
        GWTBroadcastCandidate("c3", "web_claim", salience=0.6, urgency=0.8, origin=EpistemicOrigin.EXTERNAL_WEB),
        GWTBroadcastCandidate("c4", "quarantined", salience=0.7, urgency=0.5, origin=EpistemicOrigin.QUARANTINED),
        GWTBroadcastCandidate("c5", "low_pri", salience=0.2, urgency=0.2, origin=EpistemicOrigin.LOCAL_VERIFIED),
        GWTBroadcastCandidate("c6", "mid_pri", salience=0.5, urgency=0.5, origin=EpistemicOrigin.INTERNAL_SIM),
    ]
    slots = wm.compete_broadcast(cands, capacity=4)
    assert len(slots) == 4
    assert [s.candidate_id for s in slots] == ["c1", "c2", "c3", "c4"]
    # Origin tags strictly preserved through competition
    assert slots[0].origin == EpistemicOrigin.LOCAL_VERIFIED
    assert slots[1].origin == EpistemicOrigin.INTERNAL_SIM
    assert slots[2].origin == EpistemicOrigin.EXTERNAL_WEB
    assert slots[3].origin == EpistemicOrigin.QUARANTINED

    # ShadowRolloutBuffer strict bounds & read-only SDMEM001 enforcement
    buf = ShadowRolloutBuffer(memory_backing=None)
    with pytest.raises(EpistemicViolationError):
        buf.memory_view.write("x", None, None)
    with pytest.raises(EpistemicViolationError):
        buf.memory_view.append_anchor(None)

    for b_idx in range(32):  # exceeds MAX_BRANCHES=16
        bid = b_idx.to_bytes(8, "little")
        for _n_idx in range(5):  # 160 nodes total -> exceeds MAX_NODES=64
            buf.push_node(bid, bytes([b_idx & 0xFF]) * 84, origin=EpistemicOrigin.INTERNAL_SIM)

    assert buf.branch_count <= SHADOW_MAX_BRANCHES == 16
    assert buf.node_count <= SHADOW_MAX_NODES == 64
    assert buf.total_bytes < SHADOW_MAX_BYTES == 16384

    purged = buf.purge()
    assert purged > 0
    assert buf.node_count == 0
    assert buf.branch_count == 0
    assert buf.total_bytes == 0
