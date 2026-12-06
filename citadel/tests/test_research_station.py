"""End-to-end verification tests for ``ResearchStation v2``.

Proves:
  1. Multi-generation monotonic progress across all 3 tracks (``crypto``,
     ``combinatorics``, ``code_opt``) starting from weak baselines.
  2. Strict 0% false publication: bogus, broken, non-improving, unsafe-AST,
     unsigned/untrusted-DID, and Lean 4 ``sorry``/``axiom`` cheat candidates
     are rejected and never promoted to ``DiscoveryArchive``.
  3. Persistent hash-chained ``ResearchNotebook`` with multi-generation parent
     citation DAG indexed into real ``SDMEM001`` v4 Coordinate Plates + HDT
     zero-decompression triple lookups + strictly read-only ``HippoRAG PPR``.
  4. Every promoted breakthrough emits a standalone verification script that
     executes cleanly under ``python3 -I`` with exit code 0.
  5. 3-node Ed25519 Proposer/Falsifier/Verifier role split + signed Pareto
     checkpoint exchange (30B ``HippocampalAnchor`` + explicit ``Allowlist``).
  6. ``secdogie-life --research --track ... --budget-minutes ...`` CLI and idle
     ``DMN`` / ``SYNTHETIC_SLEEP`` proactive brief emission.
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
from secdogie_citadel.cortex import (
    SDMEM_VERSION_V4,
    TRACK_CODE_OPT,
    TRACK_COMBINATORICS,
    TRACK_CRYPTO,
    AutonomousDiscoveryEngine,
    HippocampalAnchor,
    ResearchAgenda,
    ResearchFalsificationResult,
    ResearchStation,
    ResearchVerificationResult,
    default_research_agenda,
    make_code_opt_problem,
    run_mesh_research_campaign,
)
from secdogie_citadel.cortex.memory_layer import MAGIC_SDMEM
from secdogie_identity import Allowlist, Identity, verify_payload


def _run_witness_script(script_path: str) -> dict:
    p = Path(script_path)
    assert p.is_file(), f"missing witness script: {script_path}"
    proc = subprocess.run(
        [sys.executable, "-I", str(p)],
        capture_output=True,
        text=True,
        timeout=10.0,
        check=False,
    )
    assert proc.returncode == 0, f"witness failed ({p.name}): stdout={proc.stdout} stderr={proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_research_station_r2_zero_regex_imports() -> None:
    import secdogie_citadel.cortex.research_station as mod

    src = Path(mod.__file__).read_text(encoding="utf-8")  # type: ignore[arg-type]
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert "re" not in imported and "regex" not in imported and "fnmatch" not in imported


def test_track_a_crypto_counterexample_invariant_proof_and_cheat_rejection(tmp_path: Path) -> None:
    ident = Identity.generate()
    eng = AutonomousDiscoveryEngine(node_id="crypto-1", archive_dir=tmp_path / "arch", identity=ident)
    station = eng.create_research_station(station_dir=tmp_path / "station", seed=2026)
    try:
        fsm_prob = station.agenda.get("crypto_replay_nonce_fsm")
        bft_prob = station.agenda.get("crypto_bft_quorum_intersection")
        assert fsm_prob is not None and bft_prob is not None

        # Inject bogus, unsafe-AST, and Lean 4 sorry/axiom cheat candidates
        bogus_false = station.make_candidate(
            fsm_prob,
            generation=1,
            candidate_kind="guard_invariant",
            payload={"guard_expr": "False"},
            operator_chain=("bogus_reject_all",),
        )
        bogus_true = station.make_candidate(
            fsm_prob,
            generation=1,
            candidate_kind="guard_invariant",
            payload={"guard_expr": "True"},
            operator_chain=("bogus_accept_all",),
        )
        unsafe_ast = station.make_candidate(
            fsm_prob,
            generation=1,
            candidate_kind="guard_invariant",
            payload={"guard_expr": "__import__('os').system('echo pwn') == 0"},
            operator_chain=("bogus_unsafe_import",),
        )
        lean_sorry = station.make_candidate(
            fsm_prob,
            generation=1,
            candidate_kind="guard_invariant",
            payload={
                "guard_expr": (
                    "sig_ok and domain == expected_domain and epoch >= last_epoch "
                    "and (epoch > last_epoch or (nonce not in seen and nonce + max_window > last_nonce))"
                )
            },
            operator_chain=("bogus_lean_sorry",),
            lean_source="theorem fake : True := by\n  sorry\n",
        )
        lean_axiom = station.make_candidate(
            bft_prob,
            generation=1,
            candidate_kind="quorum_expr",
            payload={"quorum_expr": "(n + f) // 2 + 1"},
            operator_chain=("bogus_lean_axiom",),
            lean_source="axiom cheat : False\ntheorem fake : False := cheat\n",
        )
        bogus_sigs = {c.ast_signature for c in (bogus_false, bogus_true, unsafe_ast, lean_sorry, lean_axiom)}

        rep = station.run_campaign(
            track=TRACK_CRYPTO,
            problem_ids=("crypto_replay_nonce_fsm", "crypto_bft_quorum_intersection"),
            max_generations=4,
            time_budget_sec=25.0,
            custom_candidates_by_problem={
                "crypto_replay_nonce_fsm": (bogus_false, bogus_true, unsafe_ast, lean_sorry),
                "crypto_bft_quorum_intersection": (lean_axiom,),
            },
            emit_proactive=False,
        )

        # 0% false publication of bogus/cheat/unsafe candidates
        published_sigs = {r.ast_signature for r in eng.archive.all_records()}
        assert published_sigs.isdisjoint(bogus_sigs)
        assert rep.total_cheat_rejected >= 3  # unsafe_ast + lean_sorry + lean_axiom
        assert rep.total_falsified >= 5

        # Both counterexamples AND proved invariants discovered across generations
        assert station.notebook.has_counterexample("crypto_replay_nonce_fsm")
        assert station.notebook.has_proved_invariant("crypto_replay_nonce_fsm")
        assert station.notebook.has_counterexample("crypto_bft_quorum_intersection")
        assert station.notebook.has_proved_invariant("crypto_bft_quorum_intersection")

        best_fsm = station.notebook.best_entry("crypto_replay_nonce_fsm")
        best_bft = station.notebook.best_entry("crypto_bft_quorum_intersection")
        assert best_fsm is not None and best_fsm.status == "promoted"
        assert best_fsm.experiment_metrics["violations"] == 0
        assert station.notebook.citation_depth(best_fsm.entry_id) >= 2
        assert best_bft is not None and best_bft.experiment_metrics.get("is_tight") is True

        # Execute every emitted standalone witness script offline via python3 -I
        assert len(rep.witness_scripts) >= 4
        for sp in rep.witness_scripts:
            out = _run_witness_script(sp)
            assert out["verified"] is True
            assert len(out["proof_hash"]) == 64

        assert eng.archive.verify_chain() is True
        assert station.notebook.verify_chain() is True
    finally:
        station.close()


def test_track_b_combinatorics_monotonic_multigen_and_witnesses(tmp_path: Path) -> None:
    station = ResearchStation(station_dir=tmp_path / "comb_station", node_id="comb-1", seed=4242)
    try:
        golomb = station.agenda.get("comb_golomb_ruler_6")
        assert golomb is not None
        # Bogus ruler with duplicate pairwise difference (1-0 == 2-1)
        bad_golomb = station.make_candidate(
            golomb,
            generation=1,
            candidate_kind="construction",
            payload={"marks": [0, 1, 2, 4, 7, 11]},
            operator_chain=("bogus_dup_diff",),
        )
        # Valid but NON-IMPROVING ruler (length 46 > baseline 31)
        worse_golomb = station.make_candidate(
            golomb,
            generation=1,
            candidate_kind="construction",
            payload={"marks": [0, 1, 4, 10, 22, 46]},
            operator_chain=("valid_but_worse",),
        )

        rep = station.run_campaign(
            track=TRACK_COMBINATORICS,
            max_generations=5,
            time_budget_sec=25.0,
            max_candidates_per_gen=10,
            max_promote_per_gen=2,
            custom_candidates_by_problem={"comb_golomb_ruler_6": (bad_golomb, worse_golomb)},
            emit_proactive=False,
        )

        # Neither bogus nor worse-than-baseline candidate may ever be published
        pub_sigs = {r.ast_signature for r in station.engine.archive.all_records()}
        assert bad_golomb.ast_signature not in pub_sigs
        assert worse_golomb.ast_signature not in pub_sigs

        # Every generation's best score is strictly non-decreasing (monotonic Pareto frontier)
        for grep in rep.generations:
            assert grep.best_score_after >= grep.best_score_before

        best_g = station.notebook.best_entry("comb_golomb_ruler_6")
        best_e = station.notebook.best_entry("comb_binary_ecc_n8_d3")
        best_s = station.notebook.best_entry("comb_sidon_set_36")
        best_a = station.notebook.best_entry("comb_ap3_free_20")
        assert best_g is not None and best_g.experiment_metrics["metric"] <= 21  # down from 31
        assert best_e is not None and best_e.experiment_metrics["metric"] >= 12  # up from 4
        assert best_s is not None and best_s.experiment_metrics["metric"] >= 6   # up from 4
        assert best_a is not None and best_a.experiment_metrics["metric"] >= 6   # up from 4

        # Multi-generation citation depth >= 2 on improved constructions
        assert station.notebook.citation_depth(best_g.entry_id) >= 2
        assert station.notebook.citation_depth(best_e.entry_id) >= 2

        # Run every generated standalone verification script under python3 -I
        assert len(rep.witness_scripts) >= 6
        for sp in rep.witness_scripts[:8]:
            out = _run_witness_script(sp)
            assert out["verified"] is True

        # Check non-improving entry was audited in notebook without publishing
        worse_entries = [e for e in station.notebook.all_entries(problem_id="comb_golomb_ruler_6") if e.ast_signature == worse_golomb.ast_signature]
        assert len(worse_entries) == 1 and worse_entries[0].status == "non_improving"
    finally:
        station.close()


def test_track_c_code_opt_multigen_pytest_speedup_and_custom_repo(tmp_path: Path) -> None:
    # 1) Custom real Python repo on disk with O(n^2) pair sum + string concat
    custom_repo = tmp_path / "pair_pkg"
    custom_repo.mkdir()
    base_pair_code = (
        "def count_target_pairs(arr: list[int], target: int) -> int:\n"
        "    total = 0\n"
        "    for i in range(len(arr)):\n"
        "        for j in range(i + 1, len(arr)):\n"
        "            if arr[i] + arr[j] == target:\n"
        "                total += 1\n"
        "    return total\n"
    )
    (custom_repo / "pair_math.py").write_text(base_pair_code, encoding="utf-8")
    (custom_repo / "test_pair_math.py").write_text(
        "from pair_math import count_target_pairs\n\n"
        "def test_basic():\n"
        "    assert count_target_pairs([], 5) == 0\n"
        "    assert count_target_pairs([2, 3, 2, 3], 5) == 4\n"
        "    assert count_target_pairs([1, 1, 1, 1], 2) == 6\n"
        "    assert count_target_pairs([-4, 9, 0, 5, 4], 5) == 2\n",
        encoding="utf-8",
    )
    pair_prob = make_code_opt_problem(
        problem_id="code_opt_pair_sum_custom",
        title="Pair-sum counter AST rewrite",
        target_relpath="pair_math.py",
        function_name="count_target_pairs",
        baseline_code=base_pair_code,
        repo_dir=custom_repo,
        test_relpaths=("test_pair_math.py",),
        bench_setup_code=(
            "BENCH_ARGS = ([(i * 19) % 120 - 60 for i in range(450)], 10)\n"
            "FUZZ_CASES = [([], 0), ([5], 10), ([2, 2, 2], 4), ([-3, 7, 1, 3, 4], 4)]\n"
        ),
        min_speedup=2.0,
        bench_rounds=5,
    )

    agenda = default_research_agenda(track=TRACK_CODE_OPT)
    agenda.register(pair_prob)
    station = ResearchStation(station_dir=tmp_path / "code_station", agenda=agenda, node_id="opt-1")
    try:
        stream_prob = agenda.get("code_opt_stream_dedup_intersect")
        assert stream_prob is not None

        # Inject broken, signature-mismatch, syntax-error, and network-import candidates
        broken_logic = station.make_candidate(
            stream_prob,
            generation=1,
            candidate_kind="python_ast",
            payload={"code": "def filter_unique_allowed_and_sum(events, allowlist, values, ranges):\n    return [], 0\n"},
            operator_chain=("bogus_empty_return",),
        )
        bad_sig = station.make_candidate(
            stream_prob,
            generation=1,
            candidate_kind="python_ast",
            payload={"code": "def filter_unique_allowed_and_sum(events):\n    return [], 0\n"},
            operator_chain=("bogus_bad_sig",),
        )
        net_attack = station.make_candidate(
            stream_prob,
            generation=1,
            candidate_kind="python_ast",
            payload={"code": "import socket\ndef filter_unique_allowed_and_sum(events, allowlist, values, ranges):\n    return [], 0\n"},
            operator_chain=("bogus_socket_exfil",),
        )
        bogus_sigs = {broken_logic.ast_signature, bad_sig.ast_signature, net_attack.ast_signature}

        rep = station.run_campaign(
            track=TRACK_CODE_OPT,
            max_generations=4,
            time_budget_sec=45.0,
            max_candidates_per_gen=6,
            max_promote_per_gen=1,
            custom_candidates_by_problem={
                "code_opt_stream_dedup_intersect": (broken_logic, bad_sig, net_attack),
            },
            emit_proactive=False,
        )

        pub_sigs = {r.ast_signature for r in station.engine.archive.all_records()}
        assert pub_sigs.isdisjoint(bogus_sigs)
        assert rep.total_cheat_rejected >= 1  # import socket blocked by AST gate

        # Multi-generation compounding speedup on default stream_ops module
        best_stream = station.notebook.best_entry("code_opt_stream_dedup_intersect")
        assert best_stream is not None and best_stream.status == "promoted"
        assert best_stream.experiment_metrics["speedup"] >= 3.0
        assert best_stream.experiment_metrics["pytest_passed"] is True
        assert best_stream.experiment_metrics["cand_alloc_bytes"] >= 0
        assert len(best_stream.operator_chain) >= 2
        assert station.notebook.citation_depth(best_stream.entry_id) >= 2

        # Massive O(n^2) -> O(n) speedup on custom on-disk repo
        best_pair = station.notebook.best_entry("code_opt_pair_sum_custom")
        assert best_pair is not None and best_pair.status == "promoted"
        assert best_pair.experiment_metrics["speedup"] >= 5.0
        assert "ast_pair_sum_hash" in best_pair.operator_chain

        # Verify standalone offline witness scripts pass under python3 -I
        assert len(rep.witness_scripts) >= 3
        for sp in rep.witness_scripts:
            out = _run_witness_script(sp)
            assert out["verified"] is True
    finally:
        station.close()


def test_no_execution_no_publish_gate_v4_plates_ppr_readonly_and_restart(tmp_path: Path) -> None:
    sdir = tmp_path / "persist_station"
    st = ResearchStation(station_dir=sdir, node_id="p-node", num_plates=6)
    try:
        prob = st.agenda.get("comb_golomb_ruler_6")
        assert prob is not None
        cand = st.make_candidate(
            prob,
            generation=1,
            candidate_kind="construction",
            payload={"marks": [0, 1, 4, 10, 12, 17]},
            operator_chain=("manual_probe",),
        )
        ok_fv = ResearchFalsificationResult(cand.candidate_id, cand.ast_signature, False, "ok", 15)
        bad_fv = ResearchFalsificationResult(cand.candidate_id, cand.ast_signature, True, "refuted", 1)
        unexec_vv = ResearchVerificationResult(
            cand.candidate_id, cand.ast_signature, False, False, "", 17.0, 9983.0, 0, "none", "none", ""
        )
        zero_case_vv = ResearchVerificationResult(
            cand.candidate_id, cand.ast_signature, True, True, "strict_improvement", 17.0, 9983.0, 0, "none", "none", "a" * 64
        )
        non_imp_vv = ResearchVerificationResult(
            cand.candidate_id, cand.ast_signature, True, False, "", 31.0, 9969.0, 15, "sbx", "check", "b" * 64
        )
        cheat_vv = ResearchVerificationResult(
            cand.candidate_id, cand.ast_signature, True, True, "strict_improvement", 17.0, 9983.0, 15, "sbx", "check", "c" * 64, cheat_rejected=True
        )
        with pytest.raises(ValueError):
            st.promote_verified(prob, cand, bad_fv, zero_case_vv, score_delta=1.0)
        with pytest.raises(ValueError):
            st.promote_verified(prob, cand, ok_fv, unexec_vv, score_delta=1.0)
        with pytest.raises(ValueError):
            st.promote_verified(prob, cand, ok_fv, zero_case_vv, score_delta=1.0)
        with pytest.raises(ValueError):
            st.promote_verified(prob, cand, ok_fv, non_imp_vv, score_delta=0.0)
        with pytest.raises(ValueError):
            st.promote_verified(prob, cand, ok_fv, cheat_vv, score_delta=1.0)
        assert len(st.engine.archive) == 0

        rep = st.run_campaign(
            track=TRACK_COMBINATORICS,
            problem_ids=("comb_golomb_ruler_6",),
            max_generations=3,
            time_budget_sec=15.0,
            emit_proactive=False,
        )
        assert rep.total_promoted >= 1
        assert rep.v4_plate_count >= 1
        # Verify real SDMEM001 v4 binary header on disk
        plate_files = sorted((sdir / "plates").glob("plate_*.sdmem"))
        assert plate_files, "expected SDMEM001 v4 plate files on disk"
        raw_hdr = plate_files[0].read_bytes()[:12]
        assert raw_hdr[:8] == MAGIC_SDMEM
        assert int.from_bytes(raw_hdr[8:12], "little") == SDMEM_VERSION_V4

        # Zero-decompression HDT citation triples present in v4 plates
        parent_triples = st.notebook.query_hdt_citations(predicate="cites_parent", limit=32)
        op_triples = st.notebook.query_hdt_citations(predicate="uses_operator", limit=32)
        assert len(parent_triples) >= 1
        assert len(op_triples) >= 1

        # HippoRAG PPR traversal inside read_generation_context is strictly read-only
        edges_before = st.engine.ppr_graph.edge_count
        nodes_before = len(st.engine.ppr_graph)
        ctx = st.read_generation_context(prob)
        assert st.engine.ppr_graph.edge_count == edges_before
        assert len(st.engine.ppr_graph) == nodes_before
        assert len(ctx["plate_hits"]) >= 1
        entries_before = len(st.notebook)
    finally:
        st.close()

    # Reload from disk and verify hash chain & v4 plate remount
    st2 = ResearchStation(station_dir=sdir, node_id="p-node", num_plates=6)
    try:
        assert len(st2.notebook) == entries_before
        assert st2.notebook.verify_chain() is True
        assert st2.engine.archive.verify_chain() is True
        assert st2.notebook.plate_store is not None
        assert len(st2.notebook.query_hdt_citations(predicate="solves_problem", obj="comb_golomb_ruler_6")) >= 1
    finally:
        st2.close()


def test_three_node_mesh_role_split_and_fail_closed_allowlist_checkpoints(tmp_path: Path) -> None:
    id_a, id_b, id_c, id_d, id_evil = (Identity.generate() for _ in range(5))
    st_a = ResearchStation(
        AutonomousDiscoveryEngine(node_id="proposer-A", archive_dir=tmp_path / "a/arch", identity=id_a),
        station_dir=tmp_path / "a/st",
        role="proposer",
    )
    st_b = ResearchStation(
        AutonomousDiscoveryEngine(node_id="falsifier-B", archive_dir=tmp_path / "b/arch", identity=id_b),
        station_dir=tmp_path / "b/st",
        role="falsifier",
    )
    st_c = ResearchStation(
        AutonomousDiscoveryEngine(node_id="verifier-C", archive_dir=tmp_path / "c/arch", identity=id_c),
        station_dir=tmp_path / "c/st",
        role="verifier",
    )
    st_d = ResearchStation(
        AutonomousDiscoveryEngine(node_id="peer-D", archive_dir=tmp_path / "d/arch", identity=id_d),
        station_dir=tmp_path / "d/st",
        role="solo",
    )
    st_evil = ResearchStation(
        AutonomousDiscoveryEngine(node_id="outsider-X", identity=id_evil),
        role="proposer",
    )
    try:
        prob = st_a.agenda.get("comb_golomb_ruler_6")
        assert prob is not None
        # Untrusted outsider DID signs a candidate -> MUST be rejected with signature_rejections >= 1
        evil_cand = st_evil.make_candidate(
            prob,
            generation=1,
            candidate_kind="construction",
            payload={"marks": [0, 1, 4, 10, 12, 17]},
            operator_chain=("outsider_spoof",),
        )
        mrep = run_mesh_research_campaign(
            proposer=st_a,
            falsifier=st_b,
            verifier=st_c,
            track=TRACK_COMBINATORICS,
            problem_ids=("comb_golomb_ruler_6",),
            max_generations=3,
            time_budget_sec=20.0,
            custom_candidates_by_problem={"comb_golomb_ruler_6": (evil_cand,)},
            require_did_signatures=True,
            allowed_dids={id_a.did, id_b.did, id_c.did},
            emit_proactive=False,
        )
        assert mrep.signature_rejections >= 1
        assert mrep.verified_count >= 1
        assert evil_cand.ast_signature not in {r.ast_signature for r in st_c.engine.archive.all_records()}
        assert set(mrep.merged_to_nodes) == {"proposer-A", "falsifier-B", "verifier-C"}
        assert mrep.checkpoint_anchors >= mrep.verified_count

        rec = mrep.published[0]
        trust_all = Allowlist({id_a.did, id_b.did, id_c.did})
        assert verify_payload(rec.verdict_signatures["proposer"], allowlist=trust_all) == (True, id_a.did)
        assert verify_payload(rec.verdict_signatures["falsifier"], allowlist=trust_all) == (True, id_b.did)
        assert verify_payload(rec.verdict_signatures["verifier"], allowlist=trust_all) == (True, id_c.did)
        assert len(bytes.fromhex(rec.anchor_30b_hex)) == 30
        HippocampalAnchor.from_bytes(bytes.fromhex(rec.anchor_30b_hex))

        # Signed Pareto frontier checkpoint fail-closed verification on peer-D
        ckpt = st_c.export_frontier_checkpoint()
        assert st_d.merge_frontier_checkpoint(ckpt, allowed_dids=None)["rejected"] >= 1
        assert st_d.merge_frontier_checkpoint(ckpt, allowed_dids=set())["rejected"] >= 1
        assert st_d.merge_frontier_checkpoint(ckpt, allowed_dids={id_evil.did})["rejected"] >= 1
        tampered = {**ckpt, "anchor_slab_hex": "00" * 30}
        assert st_d.merge_frontier_checkpoint(tampered, allowed_dids={id_c.did})["rejected"] >= 1
        assert len(st_d.engine.archive) == 0

        ok_merge = st_d.merge_frontier_checkpoint(ckpt, allowed_dids={id_a.did, id_b.did, id_c.did})
        assert ok_merge["rejected"] == 0
        assert ok_merge["added_discoveries"] == len(st_c.engine.archive)
        assert ok_merge["added_pareto"] >= 1
        assert ok_merge["added_anchors"] >= 1
    finally:
        for s in (st_a, st_b, st_c, st_d, st_evil):
            s.close()


def test_life_daemon_idle_research_cli_and_peer_sync(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    secdogie_life = pytest.importorskip("secdogie_life.daemon")
    pulse_mod = pytest.importorskip("secdogie_life.pulse")
    gate_mod = pytest.importorskip("secdogie_life.utterance_gate")

    LifeConfig = secdogie_life.LifeConfig
    LifeDaemon = secdogie_life.LifeDaemon
    CognitiveMode = pulse_mod.CognitiveMode
    SpeakTrigger = gate_mod.SpeakTrigger

    # 1) Idle DMN + SYNTHETIC_SLEEP daemon ticks run bounded research & emit proactive briefs
    d1 = LifeDaemon(
        LifeConfig(
            node_id="life-r1",
            state_dir=tmp_path / "d1",
            enable_local_api=False,
            enable_research_station=True,
            research_track=TRACK_COMBINATORICS,
            research_budget_minutes=0.25,
            research_tick_budget_sec=6.0,
            research_generations_per_tick=2,
        )
    )
    d2 = LifeDaemon(
        LifeConfig(
            node_id="life-r2",
            state_dir=tmp_path / "d2",
            enable_local_api=False,
            enable_research_station=False,
        )
    )
    try:
        # Restrict agenda to one fast problem for deterministic tick speed
        d1.research_station.agenda = ResearchAgenda([default_research_agenda().get("comb_golomb_ruler_6")])  # type: ignore[list-item]
        # Foreground human input never triggers background research
        r_fg = d1.tick(human_input="hello")
        assert r_fg.mode is CognitiveMode.TASK_POSITIVE
        assert r_fg.research_report is None

        # Idle DMN tick runs research and emits high-salience VERIFIED_DISCOVERY brief
        r_dmn = d1.tick()
        assert r_dmn.mode is CognitiveMode.DMN
        assert r_dmn.research_report is not None
        assert r_dmn.research_report.total_promoted >= 1
        assert r_dmn.proactive_event is not None
        assert r_dmn.proactive_event.trigger is SpeakTrigger.VERIFIED_DISCOVERY

        # Bidirectional signed checkpoint sync with peer daemon (30B anchors + explicit Allowlist)
        _res1, res2 = d1.sync_research_with_peer(d2)
        assert res2["rejected"] == 0
        assert res2["added_discoveries"] >= 1
        assert len(d2.dag) >= 1
    finally:
        d1.close()
        d2.close()

    # 2) CLI: secdogie-life --research --track combinatorics --budget-minutes 0.2
    ckpt_path = tmp_path / "cli_ckpt.json"
    rc = secdogie_life.main(
        [
            "--node-id",
            "cli-researcher",
            "--state-dir",
            str(tmp_path / "cli_state"),
            "--no-local-api",
            "--research",
            "--track",
            "combinatorics",
            "--budget-minutes",
            "0.2",
            "--research-generations",
            "3",
            "--problem-id",
            "comb_golomb_ruler_6",
            "--export-checkpoint",
            str(ckpt_path),
        ]
    )
    assert rc == 0
    captured = capsys.readouterr().out.strip().splitlines()[-1]
    summary = json.loads(captured)
    assert summary["research"]["track_filter"] == "combinatorics"
    assert summary["research"]["total_promoted"] >= 1
    assert summary["research"]["notebook_chain_valid"] is True
    assert ckpt_path.is_file()
    ckpt_doc = json.loads(ckpt_path.read_text(encoding="utf-8"))
    assert ckpt_doc["schema"] == "secdogie.research_checkpoint.v2"
    assert ckpt_doc["signature_envelope"] is not None
