"""LifeDaemon integration tests for the 24/7 Autonomous Discovery Engine.

Ensures the ``life`` CI job verifies DMN/SYNTHETIC_SLEEP discovery execution,
ProactiveUtteranceScheduler ``VERIFIED_DISCOVERY`` emission, restart persistence,
and 3-node Ed25519 Proposer/Falsifier/Verifier role specialization.
"""
from __future__ import annotations

from pathlib import Path

from secdogie_citadel.cortex import DiscoverySeed
from secdogie_identity import Identity, verify_payload
from secdogie_life.daemon import LifeConfig, LifeDaemon
from secdogie_life.pulse import CognitiveMode
from secdogie_life.utterance_gate import SpeakTrigger, UserFocusState


def test_daemon_dmn_sleep_discovery_and_restart(tmp_path: Path) -> None:
    state_dir = tmp_path / "ali"
    d = LifeDaemon(
        LifeConfig(
            node_id="ali-1",
            state_dir=state_dir,
            enable_local_api=False,
            discovery_budget_sec=5.0,
        )
    )
    try:
        assert d.tick().proactive_event is None  # silent when unseeded
        d.enqueue_discovery_seed(
            DiscoverySeed(
                seed_id="kn-life",
                domain="combinatorics",
                title="Complete graph edge upper bound",
                free_vars=("n",),
                observations=tuple({"n": n, "target": n * (n - 1) // 2} for n in range(1, 8)),
                target_expr="(n * (n - 1)) // 2",
                domain_ranges={"n": (0, 50)},
                baseline_bound_expr="n * n",
                bound_direction="tighter_upper",
            )
        )
        # Foreground human call does not run background discovery
        assert d.tick(human_input="ping").discovery_report is None
        # Idle DMN tick runs discovery & emits VERIFIED_DISCOVERY with proof hash
        r = d.tick()
        assert r.mode is CognitiveMode.DMN
        assert r.discovery_report is not None and len(r.discovery_report.published) >= 1
        assert r.proactive_event is not None
        assert r.proactive_event.trigger is SpeakTrigger.VERIFIED_DISCOVERY
        proof_hash = r.proactive_event.metadata["proof_hash"]
        assert len(proof_hash) == 64

        # Sleep under DEEP_FOCUS defers event until AVAILABLE
        d.set_user_focus(UserFocusState.DEEP_FOCUS)
        d.enqueue_discovery_seed(
            DiscoverySeed(
                seed_id="div2-life",
                domain="number_theory",
                title="Adjacent product parity",
                free_vars=("n",),
                observations=tuple({"n": n, "target": n * (n - 1)} for n in range(-2, 7)),
                target_expr="n * (n - 1)",
                domain_ranges={"n": (-20, 20)},
                bound_direction="divisibility",
            )
        )
        rs = d.tick(force_sleep=True)
        assert rs.mode is CognitiveMode.SYNTHETIC_SLEEP
        assert rs.proactive_event is None and rs.utterance.deferred is True
        flushed = d.set_user_focus(UserFocusState.AVAILABLE)
        assert len(flushed) == 1 and flushed[0].trigger is SpeakTrigger.VERIFIED_DISCOVERY
    finally:
        d.close()

    restarted = LifeDaemon(LifeConfig(node_id="ali-1", state_dir=state_dir, enable_local_api=False))
    try:
        snap = restarted.discovery_snapshot()
        assert snap["verified_count"] >= 2 and snap["chain_valid"] is True
        assert len(restarted.abstractions) >= 1
    finally:
        restarted.close()


def test_daemon_three_node_specialized_discovery_mesh(tmp_path: Path) -> None:
    id_a, id_b, id_c = Identity.generate(), Identity.generate(), Identity.generate()
    a = LifeDaemon(LifeConfig(node_id="A", state_dir=tmp_path / "a", enable_local_api=False), identity=id_a)
    b = LifeDaemon(LifeConfig(node_id="B", state_dir=tmp_path / "b", enable_local_api=False), identity=id_b)
    c = LifeDaemon(LifeConfig(node_id="C", state_dir=tmp_path / "c", enable_local_api=False), identity=id_c)
    try:
        seed = DiscoverySeed(
            seed_id="odd-sum-mesh",
            domain="number_theory",
            title="Odd integer prefix sum",
            free_vars=("n",),
            observations=tuple({"n": n, "target": sum(2 * k + 1 for k in range(n))} for n in range(0, 8)),
            target_expr="sum(2 * k + 1 for k in range(n))",
            domain_ranges={"n": (0, 50)},
            baseline_bound_expr="2 * n * n + 1",
            bound_direction="tighter_upper",
        )
        bogus = a.discovery_engine.build_custom_conjecture(seed, expression="is_prime(n * n + n + 41)", kind="invariant")
        rep, events = a.run_specialized_discovery_mesh(
            seed, falsifier_peer=b, verifier_peer=c, custom_candidates=(bogus,), time_budget_sec=8.0
        )
        assert rep.falsified_count >= 1 and rep.verified_count >= 1 and rep.signature_rejections == 0
        assert a.discovery_engine.archive.has_negative(bogus.ast_signature)
        rec = rep.published[0]
        assert verify_payload(rec.verdict_signatures["proposer"]) == (True, id_a.did)
        assert verify_payload(rec.verdict_signatures["falsifier"]) == (True, id_b.did)
        assert verify_payload(rec.verdict_signatures["verifier"]) == (True, id_c.did)
        assert len(events) == rep.verified_count and events[0].trigger is SpeakTrigger.VERIFIED_DISCOVERY
    finally:
        a.close()
        b.close()
        c.close()


def test_daemon_research_station_v2_sleep_and_mesh(tmp_path: Path) -> None:
    from secdogie_citadel.cortex import ResearchAgenda, default_research_agenda
    from secdogie_identity import Allowlist

    id_a, id_b, id_c = Identity.generate(), Identity.generate(), Identity.generate()
    a = LifeDaemon(
        LifeConfig(
            node_id="rs-A",
            state_dir=tmp_path / "ra",
            enable_local_api=False,
            enable_research_station=True,
            research_track="combinatorics",
            research_budget_minutes=0.25,
            research_tick_budget_sec=6.0,
            research_generations_per_tick=2,
            research_role="proposer",
        ),
        identity=id_a,
    )
    b = LifeDaemon(
        LifeConfig(node_id="rs-B", state_dir=tmp_path / "rb", enable_local_api=False, research_role="falsifier"),
        identity=id_b,
    )
    c = LifeDaemon(
        LifeConfig(node_id="rs-C", state_dir=tmp_path / "rc", enable_local_api=False, research_role="verifier"),
        identity=id_c,
    )
    try:
        golomb = default_research_agenda().get("comb_golomb_ruler_6")
        assert golomb is not None
        a.research_station.agenda = ResearchAgenda([golomb])
        # SYNTHETIC_SLEEP executes bounded ResearchStation v2 cycle & emits VERIFIED_DISCOVERY
        r_sleep = a.tick(force_sleep=True)
        assert r_sleep.mode is CognitiveMode.SYNTHETIC_SLEEP
        assert r_sleep.research_report is not None and r_sleep.research_report.total_promoted >= 1
        assert r_sleep.proactive_event is not None and r_sleep.proactive_event.trigger is SpeakTrigger.VERIFIED_DISCOVERY

        # 3-node specialized research mesh with Ed25519 DID allowlist
        mrep, mevs = a.run_specialized_research_mesh(
            falsifier_peer=b,
            verifier_peer=c,
            track="combinatorics",
            problem_ids=("comb_golomb_ruler_6",),
            max_generations=2,
            time_budget_sec=12.0,
        )
        assert mrep.signature_rejections == 0 and mrep.verified_count >= 1
        assert len(mevs) == mrep.verified_count
        trust = Allowlist({id_a.did, id_b.did, id_c.did})
        assert verify_payload(mrep.published[0].verdict_signatures["verifier"], allowlist=trust) == (True, id_c.did)
        # Signed Pareto checkpoint rejects empty allowlist fail-closed
        ckpt = c.export_research_checkpoint()
        assert b.merge_research_checkpoint(ckpt, allowed_dids=set())["rejected"] >= 1
    finally:
        a.close()
        b.close()
        c.close()
