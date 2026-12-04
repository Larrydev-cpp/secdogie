"""Stage 1 tests: secdogie-life 24/7 Stream of Computation, <=256B StatePulse,
Non-Linear Additive Topology, Silent-by-Default UtteranceGate & Offline HLC/Merkle-DAG Relay.
"""
from __future__ import annotations

import json

from secdogie_identity import Allowlist, Identity
from secdogie_life import (
    STATE_PULSE_MAX_BYTES,
    CognitiveMode,
    DeviceNodeProfile,
    LifeConfig,
    LifeDaemon,
    SpeakTrigger,
    StatePulse,
    UtteranceGate,
    compute_additive_topology,
    main,
)


def test_state_pulse_compact_under_256_bytes_and_did_signed():
    ident = Identity.generate()
    rogue = Identity.generate()
    pulse = StatePulse(
        node_id="node-1-macbook",
        mode=CognitiveMode.DMN,
        hlc_6b=b"\x00\x00\x01\x02\x03\x04",
        merkle_root_8b=b"\xaa\xbb\xcc\xdd\x11\x22\x33\x44",
        cycle_count=128,
        active_neurons=8,
        anchor_count=1024,
        branch_capacity=4,
        peak_utilization_pct=84,
        offline_relay=False,
    ).sign(ident)

    wire = pulse.pack_wire()
    assert len(wire) <= STATE_PULSE_MAX_BYTES
    assert len(wire) <= 160  # compact binary heartbeat

    unpacked = StatePulse.unpack_wire(wire)
    assert unpacked == pulse
    assert unpacked.verify(ident.did, Allowlist({ident.did})) is True
    assert unpacked.verify(rogue.did, Allowlist({rogue.did})) is False
    assert unpacked.verify(ident.did, Allowlist({rogue.did})) is False


def test_additive_multi_node_topology_compounds_nonlinearly_never_splits():
    """Founder's sketch: Node 1 (~75%) -> +Node 2 (~76%) -> +Node 3 (~84%) -> +Node 4 offline (~93%)."""
    n1 = DeviceNodeProfile("node-1", "Desktop 1", has_internet=True, peak_pct=75, vte_branches=2, pipeline_layers=4, hot_experts_k=16, last_record_anchors=120)
    n2 = DeviceNodeProfile("node-2", "Workstation 2", has_internet=True, peak_pct=76, vte_branches=2, pipeline_layers=4, hot_experts_k=16, last_record_anchors=150)
    n3 = DeviceNodeProfile("node-3", "Server 3", has_internet=True, peak_pct=84, vte_branches=3, pipeline_layers=6, hot_experts_k=32, last_record_anchors=200)
    n4 = DeviceNodeProfile("node-4", "Offline Local", has_internet=False, online=False, peak_pct=93, vte_branches=2, pipeline_layers=4, hot_experts_k=16, offline_capable=True, last_record_anchors=310)

    s1 = compute_additive_topology([n1])
    s2 = compute_additive_topology([n1, n2])
    s3 = compute_additive_topology([n1, n2, n3])
    s4 = compute_additive_topology([n1, n2, n3, n4])

    # Strictly additive: branches, layers, depth multiplier, and peak capability all increase!
    assert s1.total_vte_branches < s2.total_vte_branches < s3.total_vte_branches < s4.total_vte_branches
    assert s1.total_pipeline_layers < s2.total_pipeline_layers < s3.total_pipeline_layers < s4.total_pipeline_layers
    assert s1.effective_depth_multiplier < s2.effective_depth_multiplier < s3.effective_depth_multiplier < s4.effective_depth_multiplier
    assert s1.peak_capability_pct <= s2.peak_capability_pct < s3.peak_capability_pct < s4.peak_capability_pct
    assert s4.offline_relay_nodes == 1
    assert s4.peak_capability_pct >= 93.0


def test_utterance_gate_silent_by_default_and_suppresses_chatty_llm_filler():
    gate = UtteranceGate(sure_at=0.75)

    # 1. Default internal micro-cycle -> strictly SILENT
    d_idle = gate.evaluate(candidate_text="我正在刷新工作记忆…")
    assert d_idle.should_speak is False
    assert d_idle.trigger is SpeakTrigger.NONE

    # 2. Banned fake "noted in working memory" boilerplate suppressed even when human called!
    d_fake = gate.evaluate(
        candidate_text="记下了，已经放在你当前设备的工作记忆里，没有向云端发送任何明文。",
        human_called=True,
    )
    assert d_fake.should_speak is False
    assert d_fake.suppressed_chatter is True

    # 3. Cliché opener stripped cleanly on legitimate human call
    d_human = gate.evaluate(candidate_text="好的，没问题，已完成 30B 锚点校验。", human_called=True)
    assert d_human.should_speak is True
    assert d_human.trigger is SpeakTrigger.HUMAN_CALL
    assert d_human.utterance == "已完成 30B 锚点校验。"

    # 4. Risk crossing sure_at fires RISK_THRESHOLD
    d_risk = gate.evaluate(candidate_text="拦截高危删除操作", risk_score=0.92)
    assert d_risk.should_speak is True
    assert d_risk.trigger is SpeakTrigger.RISK_THRESHOLD

    # 5. Verified GoalStack milestone fires VERIFIED_MILESTONE
    d_mile = gate.evaluate(candidate_text="pytest 60/60 通过", verified_milestone=True)
    assert d_mile.should_speak is True
    assert d_mile.trigger is SpeakTrigger.VERIFIED_MILESTONE


def test_daemon_24x7_task_dmn_sleep_cycle_and_offline_node4_merkle_dag_zero_conflict_relay(tmp_path):
    """End-to-end: Node 1 & offline Node 4 evolve independently from Last Record, sleep, and converge zero-conflict."""
    t_now = [1_740_000_000]

    def tick_clock() -> int:
        t_now[0] += 10
        return t_now[0]

    node1 = LifeDaemon(
        LifeConfig(node_id="node-1", state_dir=tmp_path / "n1", sleep_after_idle_ticks=2),
        now_sec_fn=tick_clock,
    )
    # Seed shared baseline record on Node 1
    r0 = node1.tick(human_input="建立 16K 坐标系与 30B 锚点同步基准")
    assert r0.mode is CognitiveMode.TASK_POSITIVE
    assert r0.utterance.should_speak is True
    assert len(r0.pulse.pack_wire()) <= STATE_PULSE_MAX_BYTES

    # Clone Node 1's Last Record slab onto offline Node 4 (no internet)
    n4_dir = tmp_path / "n4"
    n4_dir.mkdir()
    (n4_dir / "anchors.sd30").write_bytes(node1.anchor_slab_path.read_bytes())
    (n4_dir / "last_record.json").write_text(node1.last_record_path.read_text(encoding="utf-8"), encoding="utf-8")

    node4 = LifeDaemon(
        LifeConfig(node_id="node-4-offline", state_dir=n4_dir, sleep_after_idle_ticks=2, offline_mode=True),
        now_sec_fn=tick_clock,
    )
    assert len(node4.dag) == len(node1.dag) == 1
    assert node4.dag.root_hash_hex() == node1.dag.root_hash_hex()

    # While offline: Node 1 advances verified goal + DMN; Node 4 runs offline tasks + Synthetic Sleep!
    node1.enqueue_goal("g-ci", "Run pytest regression suite", verified=True, verification_summary="all green")
    r_n1_task = node1.tick()
    assert r_n1_task.mode is CognitiveMode.TASK_POSITIVE
    assert r_n1_task.utterance.should_speak is True
    assert r_n1_task.utterance.trigger is SpeakTrigger.VERIFIED_MILESTONE

    # Node 4 runs completely offline: idle DMN ticks stay SILENT, then enters SYNTHETIC_SLEEP (also SILENT)
    r_dmn1 = node4.tick()
    r_dmn2 = node4.tick()
    assert r_dmn1.mode is CognitiveMode.DMN and r_dmn1.utterance.should_speak is False
    assert r_dmn2.mode is CognitiveMode.DMN and r_dmn2.utterance.should_speak is False
    r_sleep = node4.tick()
    assert r_sleep.mode is CognitiveMode.SYNTHETIC_SLEEP
    assert r_sleep.utterance.should_speak is False
    assert r_sleep.pulse.offline_relay is True

    # Roots diverged while disconnected
    assert node1.dag.root_hash_hex() != node4.dag.root_hash_hex()

    # Reconnect -> zero-conflict Merkle-DAG delta sync transfers ONLY missing 30-byte anchors!
    rep1, rep4 = node1.sync_with_peer(node4)
    assert rep1.added == 1 and rep1.corrupted_rejected == 0
    assert rep4.added == 1 and rep4.corrupted_rejected == 0
    assert node1.dag.root_hash_hex() == node4.dag.root_hash_hex()
    assert len(node1.dag) == len(node4.dag) == 3
    assert node1.dag.total_bytes == 3 * 30  # strictly 30 B per anchor

    # Idempotent second sync transfers zero duplicates
    rep1_b, rep4_b = node1.sync_with_peer(node4)
    assert rep1_b.added == 0 and rep4_b.added == 0


def test_secdogie_life_cli_smoke(tmp_path, capsys):
    rc = main(["--node-id", "cli-test", "--state-dir", str(tmp_path / "cli"), "--ticks", "2", "--sleep"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["mode"] == "synthetic_sleep"
    assert out["pulse_bytes"] <= STATE_PULSE_MAX_BYTES
    assert out["spoke"] is False
    assert out["anchor_slab_bytes"] == out["anchors"] * 30
