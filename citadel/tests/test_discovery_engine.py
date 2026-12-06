"""End-to-end tests for the 24/7 Machine-Verified Autonomous Discovery Engine.

Covers:
1. Adversarial Falsifier catches bogus/near-miss/unsafe/non-tighter conjectures (0% false publication).
2. Negative constraints + Agentic-TTT fast-weight updates prevent repeating dead ends across restarts.
3. "No Execution, No Publish" hard gate, Lean 4 comment-aware cheat rejection (sorry/axiom/admit),
   and pluggable optional external Lean 4 / Z3 backends (graceful when absent, verified when present).
4. Real autonomous discoveries from raw observations:
   - Tighter combinatorial bound (complete graph K_n: n*(n-1)//2 tightening n*n)
   - Universal polynomial identity certificate (cubic sum of squares & bivariate)
   - Universal modular divisibility proof over Z ((n^3 - n) % 6 == 0)
   - Protocol invariant (CRC-16 single-bit-flip detection & HLC antisymmetry)
   - Constructive witness synthesis (optimal Golomb ruler / Sidon set G(5) of length 11)
   - Lemma chaining across cycles via SDMEM001 v2 archive index + HippoRAG PPR
   - DreamCoder primitive promotion, 30B CRC-16 anchor slab, and hash-chain tamper detection
5. Multi-node 3-role specialization (Node A Proposer -> Node B Falsifier -> Node C Verifier)
   with Ed25519 DID signatures and tampered-signature rejection.
6. LifeDaemon DMN & SYNTHETIC_SLEEP bounded idle ticks, ProactiveUtteranceScheduler emission,
   DEEP_FOCUS deferral, foreground isolation, full restart persistence, and R2 purity.
"""
from __future__ import annotations

import ast
import os
import stat
from pathlib import Path

import numpy as np
import pytest
from secdogie_citadel.cortex import (
    MODALITY_PRINCIPLE,
    AutonomousDiscoveryEngine,
    DiscoveryArchive,
    DiscoverySeed,
    FalsificationVerdict,
    FormalVerificationVerdict,
    HippocampalAnchor,
    check_lean_source_clean,
    detect_external_provers,
    run_specialized_mesh_cycle,
    unpack_header_flags,
    verify_lean4_source,
    verify_z3_smt2,
)
from secdogie_identity import Identity, verify_payload


def test_r2_discovery_engine_has_zero_regex_imports() -> None:
    src_path = Path(__file__).resolve().parents[1] / "secdogie_citadel" / "cortex" / "discovery_engine.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not (imported & {"re", "regex", "fnmatch"}), f"R2 violation: {imported}"


def test_adversarial_falsifier_zero_false_publications_and_ttt_negative_memory(tmp_path: Path) -> None:
    arch_dir = tmp_path / "disc_neg"
    eng = AutonomousDiscoveryEngine(node_id="node-falsify", archive_dir=arch_dir)

    seed = DiscoverySeed(
        seed_id="bogus-traps",
        domain="number_theory",
        title="Classic mathematical near-miss & unsafe traps",
        free_vars=("n",),
        target_expr="(n * (n - 1)) // 2",
        domain_ranges={"n": (0, 60)},
        baseline_bound_expr="n * n",
        bound_direction="tighter_upper",
    )

    bogus_specs = [
        # Euler's famous prime polynomial trap: holds for n=0..39, FAILS at n=40!
        ("is_prime(n * n + n + 41)", "n * n + n + 41", "invariant", False),
        # Exponential vs square trap: holds for n=0,1,5..60, FAILS at n=2,3,4!
        ("(2 ** n) > (n * n)", "2 ** n", "invariant", False),
        # Off-by-one handshake formula
        ("((n * (n - 1)) // 2) == ((n * (n + 1)) // 2)", "(n * (n + 1)) // 2", "identity", False),
        # False CRC invariance claim
        ("crc16(f'{n}') == crc16(f'{n + 1}')", "crc16(f'{n}')", "protocol_invariant", False),
        # Non-improving bound (equal to baseline n*n -> must NOT count as strictly tighter)
        ("((n * (n - 1)) // 2) <= (n * n)", "n * n", "tighter_upper_bound", True),
        # Worse/looser bound than baseline
        ("((n * (n - 1)) // 2) <= (n * n + 5)", "n * n + 5", "tighter_upper_bound", True),
        # Unsafe AST attempting import / code execution
        ("__import__('os').system('echo pwn')", "0", "invariant", False),
        # Syntax error
        ("n +* 3 == 0", "0", "identity", False),
        # Bare prose string literal (not an executable formal predicate!)
        ("'all prime numbers greater than 2 are odd'", "0", "invariant", False),
    ]
    cands = [
        eng.build_custom_conjecture(
            seed,
            expression=expr,
            formula_expr=formula,
            kind=kind,
            strict_improvement_required=strict,
        )
        for expr, formula, kind, strict in bogus_specs
    ]

    before_fast = [w.copy() for w, _, _ in eng.mupc_net.snapshot_fast_weights()]
    rep = eng.run_discovery_tick(seed=seed, custom_candidates=cands, time_budget_sec=5.0, max_candidates=20)

    # STRICT 0% false publication rate!
    assert rep.published == ()
    assert rep.verified_count == 0
    assert len(eng.archive) == 0
    assert rep.falsified_count == len(bogus_specs)
    assert rep.ttt_negative_updates == len(bogus_specs)
    assert eng.archive.negative_count == len(bogus_specs)

    # Confirm Euler trap found exact counterexample n=40 (or 41)
    euler_ref = next(r for r in rep.refutations if "41" in r.expression)
    assert euler_ref.refuted is True
    assert euler_ref.counterexample is not None
    cex_n = euler_ref.counterexample["inputs"]["n"]
    assert cex_n in (40, 41, 44, 49)

    # Confirm MuPC 1.58-bit fast weights genuinely moved under Agentic-TTT
    after_fast = [w.copy() for w, _, _ in eng.mupc_net.snapshot_fast_weights()]
    assert any(not np.allclose(a, b) for a, b in zip(before_fast, after_fast, strict=True))

    # Reload from disk on fresh engine -> ALL refuted conjectures skipped automatically!
    eng_restarted = AutonomousDiscoveryEngine(node_id="node-falsify", archive_dir=arch_dir)
    assert eng_restarted.archive.negative_count == len(bogus_specs)
    rep2 = eng_restarted.run_discovery_tick(seed=seed, custom_candidates=cands, time_budget_sec=3.0, max_candidates=20)
    assert rep2.candidates_proposed == 0
    assert rep2.skipped_negative == len(bogus_specs)
    assert rep2.published == ()
    eng.memory_pool.close_all()
    eng_restarted.memory_pool.close_all()


def test_no_execution_no_publish_and_external_prover_guards(tmp_path: Path) -> None:
    eng = AutonomousDiscoveryEngine(node_id="node-guard", archive_dir=tmp_path / "guard")
    seed = DiscoverySeed(
        seed_id="guard-seed",
        domain="algebra",
        title="Guard test",
        free_vars=("n",),
        domain_ranges={"n": (0, 20)},
    )
    cand = eng.build_custom_conjecture(seed, expression="(n + 1) - 1 == n", kind="identity")

    # Cannot publish with refuted falsification verdict
    refuted_fv = FalsificationVerdict(
        conjecture_id=cand.conjecture_id,
        ast_signature=cand.ast_signature,
        expression=cand.expression,
        refuted=True,
        cases_tested=1,
        counterexample={"n": 0},
        reason="forced_refutation",
        strategy_used="test",
        falsifier_node="node-guard",
        elapsed_ms=0.1,
    )
    unverified_vv = FormalVerificationVerdict(
        conjecture_id=cand.conjecture_id,
        verified=False,
        backend="builtin_sandbox_exact",
        proof_method="rejected",
        cases_verified=0,
        witness={},
        proof_hash="",
        external_backends_checked={},
        verifier_node="node-guard",
        elapsed_ms=0.1,
        failure_reason="unexecuted",
    )
    with pytest.raises(ValueError, match="refuted"):
        eng.publish_verified(cand, refuted_fv, unverified_vv, seed)

    clean_fv = FalsificationVerdict(**{**refuted_fv.__dict__, "refuted": False, "counterexample": None})
    with pytest.raises(ValueError, match="unverified"):
        eng.publish_verified(cand, clean_fv, unverified_vv, seed)

    # Lean 4 cheat lexer rejects every unsound escape hatch
    for cheat in (
        "theorem t : 1 = 1 := by sorry",
        "axiom bad : False\ntheorem t : 1 = 1 := rfl",
        "theorem t : 1 = 1 := by admit",
        "unsafe def f : Nat := 0",
        "theorem t : 1 = 1 := by native_decide",
        "partial def loop : Nat := loop",
        "theorem t : 1 = 1 := sorryAx _ false",
        "/- unclosed comment\ntheorem t : 1 = 1 := rfl",
        "",
    ):
        ok, reason = check_lean_source_clean(cheat)
        assert not ok, f"Expected Lean cheat rejected: {cheat!r} ({reason})"

    # Lean 4 lexer ignores sorry/axiom inside -- comments, nested /- ... -/, and strings
    clean_lean = (
        "-- comment mentioning sorry and axiom\n"
        "/- outer comment /- nested sorry admit -/ axiom -/\n"
        'def note : String := "not a sorry or axiom"\n'
        "theorem add_sub_self (n : Int) : (n + 1) - 1 = n := by omega\n"
    )
    assert check_lean_source_clean(clean_lean) == (True, "clean")

    # Even when real `lean` is absent, a candidate with `sorry` is rejected fail-closed!
    cheated_cand = eng.build_custom_conjecture(
        seed,
        expression="(n + 1) - 1 == n",
        kind="identity",
        lean_source="theorem fake : True := by sorry",
    )
    fv_cheat = eng.falsify_conjecture(cheated_cand, seed, record_negative=False)
    assert fv_cheat.refuted is True
    assert "lean_cheat_rejected" in fv_cheat.reason
    vv_cheat = eng.verify_conjecture(cheated_cand, seed)
    assert vv_cheat.verified is False
    assert "lean_cheat_rejected" in vv_cheat.failure_reason

    # Auto-detection never throws even when lean/z3 are not installed
    provers = detect_external_provers()
    assert "lean4" in provers and "z3" in provers
    assert verify_lean4_source(clean_lean, lean_bin="")["available"] is False
    assert verify_z3_smt2("(check-sat)", z3_bin="")["available"] is False

    # Pluggable stub executables demonstrate full Lean 4 + Z3 backend integration
    fake_lean = tmp_path / "fake_lean.sh"
    fake_lean.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_lean.chmod(fake_lean.stat().st_mode | stat.S_IEXEC)

    fake_z3_unsat = tmp_path / "fake_z3_unsat.sh"
    fake_z3_unsat.write_text("#!/bin/sh\necho unsat\n", encoding="utf-8")
    fake_z3_unsat.chmod(fake_z3_unsat.stat().st_mode | stat.S_IEXEC)

    fake_z3_sat = tmp_path / "fake_z3_sat.sh"
    fake_z3_sat.write_text("#!/bin/sh\necho sat\n", encoding="utf-8")
    fake_z3_sat.chmod(fake_z3_sat.stat().st_mode | stat.S_IEXEC)

    clean_lean_cand = eng.build_custom_conjecture(
        seed,
        expression="(n + 1) - 1 == n",
        kind="identity",
        lean_source=clean_lean,
    )
    vv_ext = eng.verify_conjecture(
        clean_lean_cand,
        seed,
        lean_bin=str(fake_lean),
        z3_bin=str(fake_z3_unsat),
    )
    assert vv_ext.verified is True
    assert "lean4" in vv_ext.backend and "z3" in vv_ext.backend
    assert vv_ext.proof_method == "symbolic_polynomial_identity"
    assert len(vv_ext.proof_hash) == 64

    # Z3 returning `sat` (counterexample exists!) MUST veto verification
    vv_veto = eng.verify_conjecture(clean_lean_cand, seed, lean_bin="", z3_bin=str(fake_z3_sat))
    assert vv_veto.verified is False
    assert vv_veto.failure_reason == "z3_counterexample_sat"
    eng.memory_pool.close_all()


def test_real_end_to_end_discoveries_lemma_chaining_dreamcoder_and_tamper_detection(tmp_path: Path) -> None:
    arch_dir = tmp_path / "disc_real"
    eng = AutonomousDiscoveryEngine(node_id="node-alpha", archive_dir=arch_dir)

    # 1. Tighter combinatorial bound from raw complete-graph observations (K_n vs coarse n^2)
    kn_obs = tuple({"n": n, "target": n * (n - 1) // 2} for n in range(1, 8))
    seed_kn = DiscoverySeed(
        seed_id="kn-tight-bound",
        domain="combinatorics",
        title="Complete graph K_n edge upper bound",
        free_vars=("n",),
        observations=kn_obs,
        target_expr="(n * (n - 1)) // 2",
        domain_ranges={"n": (0, 60)},
        baseline_bound_expr="n * n",
        bound_direction="tighter_upper",
        seed_concepts=("graph", "edges", "combinatorics"),
    )
    rep_kn = eng.run_discovery_tick(seed=seed_kn, time_budget_sec=6.0, max_publish_per_tick=2)
    assert len(rep_kn.published) >= 1
    bound_rec = next(r for r in rep_kn.published if r.kind == "tighter_upper_bound")
    assert bound_rec.baseline_bound_expr == "n * n"
    assert "improvement_witness" in bound_rec.witness
    assert bound_rec.witness["improvement_witness"]["margin"] > 0
    assert len(bound_rec.proof_hash) == 64
    assert bound_rec.promoted_primitive_id != ""
    assert len(eng.abstractions) >= 1
    # Verify real 30-byte CRC-16 anchor with MODALITY_PRINCIPLE
    anc = HippocampalAnchor.from_bytes(bytes.fromhex(bound_rec.anchor_30b_hex))
    _ver, mod, conf, _consol = unpack_header_flags(anc.header_flags)
    assert mod == MODALITY_PRINCIPLE and conf == 15
    # Verify 128-byte Episode-VSA binding
    assert len(bytes.fromhex(bound_rec.vsa_binding_hex)) == 128
    # Verify SDMEM001 v2 shard created & mounted in memory_pool
    assert eng.archive.sdmem_path is not None and eng.archive.sdmem_path.exists()
    assert len(eng.memory_pool) >= 1

    # 2. Lemma chaining: directed complete graph arcs 2 * K_n = n * (n - 1) cites K_n!
    digraph_obs = tuple({"n": n, "target": n * (n - 1)} for n in range(1, 8))
    seed_di = DiscoverySeed(
        seed_id="digraph-arcs",
        domain="combinatorics",
        title="Directed complete graph arc count",
        free_vars=("n",),
        observations=digraph_obs,
        target_expr="n * (n - 1)",
        domain_ranges={"n": (0, 50)},
        bound_direction="exact_identity",
        seed_concepts=("graph", "edges", "combinatorics"),
    )
    rep_di = eng.run_discovery_tick(seed=seed_di, time_budget_sec=6.0, max_publish_per_tick=1)
    assert len(rep_di.published) == 1
    di_rec = rep_di.published[0]
    assert di_rec.proof_method == "symbolic_polynomial_identity"
    assert any(cid in {r.discovery_id for r in rep_kn.published} for cid in di_rec.cited_discoveries)

    # 3. Universal number-theoretic divisibility over ALL integers Z: (n^3 - n) % 6 == 0
    div_obs = tuple({"n": n, "target": n * n * n - n} for n in range(-4, 8))
    seed_div = DiscoverySeed(
        seed_id="cubic-div-6",
        domain="number_theory",
        title="Consecutive triple product divisibility",
        free_vars=("n",),
        observations=div_obs,
        target_expr="n * n * n - n",
        domain_ranges={"n": (-40, 40)},
        bound_direction="divisibility",
    )
    rep_div = eng.run_discovery_tick(seed=seed_div, time_budget_sec=6.0, max_publish_per_tick=1)
    assert len(rep_div.published) == 1
    div_rec = rep_div.published[0]
    assert div_rec.kind == "divisibility"
    assert "% 6 == 0" in div_rec.expression
    assert div_rec.proof_method == "universal_modular_residue_proof"
    assert div_rec.witness["algebraic_certificate"]["residue_classes_checked"] == 6

    # 4. Exact protocol invariant: CRC-16-CCITT single-bit-flip detection
    proto_obs = tuple({"msg": m, "bit": b} for m in (0, 1, 42, 0xCAFE) for b in (0, 3, 7, 15))
    seed_proto = DiscoverySeed(
        seed_id="crc16-bitflip",
        domain="protocol_invariant",
        title="CRC-16 single-bit error detection",
        free_vars=("msg", "bit"),
        observations=proto_obs,
        domain_ranges={"msg": (0, 15), "bit": (0, 15)},
        bound_direction="invariant",
    )
    rep_proto = eng.run_discovery_tick(seed=seed_proto, time_budget_sec=6.0, max_publish_per_tick=1)
    assert len(rep_proto.published) == 1
    assert "crc16" in rep_proto.published[0].expression
    assert rep_proto.published[0].cases_verified == 256

    # 5. Constructive witness: synthesize & verify optimal Golomb ruler / Sidon set G(5) (length 11 <= 16)
    seed_sidon = DiscoverySeed(
        seed_id="golomb-g5",
        domain="constructive",
        title="Optimal 5-mark Golomb ruler / Sidon set",
        free_vars=(),
        bound_direction="constructive_witness",
        constructive_spec={"type": "sidon_set", "size": 5, "max_elem": 16},
    )
    rep_sidon = eng.run_discovery_tick(seed=seed_sidon, time_budget_sec=6.0, max_publish_per_tick=1)
    assert len(rep_sidon.published) == 1
    w_obj = rep_sidon.published[0].witness["witness_obj"]
    sidon = w_obj["sidon_set"]
    assert len(sidon) == 5 and sidon[-1] == 11  # mathematically optimal G(5) = 11!
    sums = [sidon[i] + sidon[j] for i in range(5) for j in range(i, 5)]
    assert len(sums) == len(set(sums)) == 15

    # 6. Hash chain integrity & reload persistence across restart
    assert eng.archive.verify_chain() is True
    count_before = len(eng.archive)
    assert eng.archive.anchors_path is not None
    assert eng.archive.anchors_path.stat().st_size == count_before * 30
    eng.memory_pool.close_all()

    reloaded = DiscoveryArchive(arch_dir, node_id="node-alpha")
    assert len(reloaded) == count_before
    assert reloaded.verify_chain() is True

    # Tampering with JSONL breaks content_hash / chain check fail-closed!
    assert reloaded.jsonl_path is not None
    raw_txt = reloaded.jsonl_path.read_text(encoding="utf-8")
    reloaded.jsonl_path.write_text(raw_txt.replace("Complete graph K_n", "Tampered graph K_n", 1), encoding="utf-8")
    with pytest.raises(ValueError, match="mismatch"):
        DiscoveryArchive(arch_dir, node_id="node-alpha")


def test_three_node_did_signed_role_specialization_core(tmp_path: Path) -> None:
    """Runs even in isolated citadel CI (citadel + identity only): Node A -> B -> C with Ed25519."""
    id_a, id_b, id_c = Identity.generate(), Identity.generate(), Identity.generate()
    eng_a = AutonomousDiscoveryEngine(node_id="core-A", archive_dir=tmp_path / "ca", identity=id_a)
    eng_b = AutonomousDiscoveryEngine(node_id="core-B", archive_dir=tmp_path / "cb", identity=id_b)
    eng_c = AutonomousDiscoveryEngine(node_id="core-C", archive_dir=tmp_path / "cc", identity=id_c)
    try:
        seed = DiscoverySeed(
            seed_id="core-tri-div",
            domain="number_theory",
            title="Triple product mod 6",
            free_vars=("n",),
            observations=tuple({"n": n, "target": n * (n - 1) * (n + 1)} for n in range(-3, 7)),
            target_expr="n * (n - 1) * (n + 1)",
            domain_ranges={"n": (-45, 45)},
            bound_direction="divisibility",
        )
        bogus = eng_a.build_custom_conjecture(seed, expression="is_prime(n * n + n + 41)", kind="invariant")
        rep = run_specialized_mesh_cycle(
            seed,
            proposer=eng_a,
            falsifier=eng_b,
            verifier=eng_c,
            time_budget_sec=6.0,
            custom_candidates=(bogus,),
            require_did_signatures=True,
        )
        assert rep.falsified_count >= 1
        assert rep.verified_count >= 1
        assert rep.signature_rejections == 0
        assert eng_a.archive.has_negative(bogus.ast_signature)
        rec = rep.published[0]
        assert verify_payload(rec.verdict_signatures["proposer"]) == (True, id_a.did)
        assert verify_payload(rec.verdict_signatures["falsifier"]) == (True, id_b.did)
        assert verify_payload(rec.verdict_signatures["verifier"]) == (True, id_c.did)
        for eng in (eng_a, eng_b, eng_c):
            assert len(eng.archive) == rep.verified_count
            assert len(eng.abstractions) >= 1
    finally:
        for eng in (eng_a, eng_b, eng_c):
            eng.memory_pool.close_all()


def test_multinode_three_role_specialization_and_signature_verification(tmp_path: Path) -> None:
    daemon_mod = pytest.importorskip("secdogie_life.daemon")
    gate_mod = pytest.importorskip("secdogie_life.utterance_gate")
    LifeConfig, LifeDaemon = daemon_mod.LifeConfig, daemon_mod.LifeDaemon
    SpeakTrigger = gate_mod.SpeakTrigger

    id_a, id_b, id_c = Identity.generate(), Identity.generate(), Identity.generate()
    node_a = LifeDaemon(LifeConfig(node_id="node-A-proposer", state_dir=tmp_path / "a", enable_local_api=False), identity=id_a)
    node_b = LifeDaemon(LifeConfig(node_id="node-B-falsifier", state_dir=tmp_path / "b", enable_local_api=False), identity=id_b)
    node_c = LifeDaemon(LifeConfig(node_id="node-C-verifier", state_dir=tmp_path / "c", enable_local_api=False), identity=id_c)
    try:
        seed = DiscoverySeed(
            seed_id="mesh-sum-odds",
            domain="number_theory",
            title="Sum of first n odd integers",
            free_vars=("n",),
            observations=tuple({"n": n, "target": sum(2 * k + 1 for k in range(n))} for n in range(0, 8)),
            target_expr="sum(2 * k + 1 for k in range(n))",
            domain_ranges={"n": (0, 60)},
            baseline_bound_expr="2 * n * n + 1",
            bound_direction="tighter_upper",
        )
        bogus = node_a.discovery_engine.build_custom_conjecture(
            seed,
            expression="is_prime(n * n + n + 41)",
            kind="invariant",
        )
        mesh_rep, emitted = node_a.run_specialized_discovery_mesh(
            seed,
            falsifier_peer=node_b,
            verifier_peer=node_c,
            time_budget_sec=8.0,
            custom_candidates=(bogus,),
        )
        assert mesh_rep.proposer_node == "node-A-proposer"
        assert mesh_rep.falsifier_node == "node-B-falsifier"
        assert mesh_rep.verifier_node == "node-C-verifier"
        assert mesh_rep.falsified_count >= 1  # Euler bogus candidate killed by Node B!
        assert mesh_rep.verified_count >= 1
        assert mesh_rep.signature_rejections == 0
        assert set(mesh_rep.merged_to_nodes) == {"node-A-proposer", "node-B-falsifier", "node-C-verifier"}

        # Refutation from Node B propagated back to Node A's negative constraint cache!
        assert node_a.discovery_engine.archive.has_negative(bogus.ast_signature)
        assert node_a.discovery_engine.ttt_negative_updates >= 1

        # All 3 nodes hold the verified discovery, valid hash chain, DreamCoder primitive, and 30B anchor
        for node in (node_a, node_b, node_c):
            assert len(node.discovery_engine.archive) == mesh_rep.verified_count
            assert node.discovery_engine.archive.verify_chain() is True
            assert len(node.abstractions) >= 1
            assert len(node.dag) >= 1

        # Distinct Ed25519 DID signatures from Proposer, Falsifier, and Verifier are attached & valid
        rec = mesh_rep.published[0]
        assert set(rec.verdict_signatures.keys()) == {"proposer", "falsifier", "verifier"}
        ok_p, did_p = verify_payload(rec.verdict_signatures["proposer"])
        ok_f, did_f = verify_payload(rec.verdict_signatures["falsifier"])
        ok_v, did_v = verify_payload(rec.verdict_signatures["verifier"])
        assert ok_p and did_p == id_a.did
        assert ok_f and did_f == id_b.did
        assert ok_v and did_v == id_c.did

        # Proactive event emitted ONLY for verified discoveries (never for Euler trap!)
        assert len(emitted) == mesh_rep.verified_count
        assert emitted[0].trigger is SpeakTrigger.VERIFIED_DISCOVERY
        assert emitted[0].metadata["proof_hash"] == rec.proof_hash
        assert "is_prime" not in emitted[0].utterance

        # Tampered proposer signature MUST be rejected by Node B!
        good_cand = node_a.discovery_engine.build_custom_conjecture(
            seed, expression="(n + 2) - 2 == n", kind="identity"
        )
        tampered_env = dict(good_cand.signature_envelope or {})
        tampered_env["expression"] = "(n + 999) - 999 == n"
        tampered_cand = type(good_cand)(**{**good_cand.__dict__, "signature_envelope": tampered_env})
        seed_empty = DiscoverySeed(
            seed_id="tamper-check",
            domain="algebra",
            title="Tamper test",
            free_vars=("n",),
            domain_ranges={"n": (0, 10)},
        )
        tamper_rep = run_specialized_mesh_cycle(
            seed_empty,
            proposer=node_a.discovery_engine,
            falsifier=node_b.discovery_engine,
            verifier=node_c.discovery_engine,
            custom_candidates=(tampered_cand,),
            require_did_signatures=True,
        )
        assert tamper_rep.signature_rejections == 1
        assert tamper_rep.verified_count == 0
    finally:
        node_a.close()
        node_b.close()
        node_c.close()


def test_life_daemon_dmn_sleep_discovery_focus_and_restart_persistence(tmp_path: Path) -> None:
    daemon_mod = pytest.importorskip("secdogie_life.daemon")
    pulse_mod = pytest.importorskip("secdogie_life.pulse")
    gate_mod = pytest.importorskip("secdogie_life.utterance_gate")
    LifeConfig, LifeDaemon = daemon_mod.LifeConfig, daemon_mod.LifeDaemon
    CognitiveMode = pulse_mod.CognitiveMode
    SpeakTrigger, UserFocusState = gate_mod.SpeakTrigger, gate_mod.UserFocusState

    state_dir = tmp_path / "daemon_disc"
    daemon = LifeDaemon(
        LifeConfig(
            node_id="node-ali",
            state_dir=state_dir,
            enable_local_api=False,
            discovery_budget_sec=5.0,
            proactive_cooldown_s=0.0,
        )
    )
    try:
        # 1. Idle DMN with NO seeds stays silent (preserves silent-by-default invariant)
        r_silent = daemon.tick()
        assert r_silent.mode is CognitiveMode.DMN
        assert r_silent.discovery_report is None
        assert r_silent.proactive_event is None
        assert r_silent.utterance.should_speak is False

        # 2. Enqueue a seed; foreground TASK_POSITIVE human turn must NOT run background discovery
        seed_dmn = DiscoverySeed(
            seed_id="sum-squares",
            domain="algebra",
            title="Sum of first n squares",
            free_vars=("n",),
            observations=tuple({"n": n, "target": n * (n + 1) * (2 * n + 1) // 6} for n in range(0, 8)),
            target_expr="(n * (n + 1) * (2 * n + 1)) // 6",
            domain_ranges={"n": (0, 40)},
            bound_direction="exact_identity",
        )
        daemon.enqueue_discovery_seed(seed_dmn)
        r_fg = daemon.tick(human_input="foreground user message stays snappy")
        assert r_fg.mode is CognitiveMode.TASK_POSITIVE
        assert r_fg.discovery_report is None
        assert len(daemon.discovery_engine.pending_seeds) == 1

        # 3. Idle DMN tick runs discovery, promotes DreamCoder primitive & emits VERIFIED_DISCOVERY event!
        r_dmn = daemon.tick()
        assert r_dmn.mode is CognitiveMode.DMN
        assert r_dmn.discovery_report is not None
        assert len(r_dmn.discovery_report.published) >= 1
        assert r_dmn.proactive_event is not None
        assert r_dmn.proactive_event.trigger is SpeakTrigger.VERIFIED_DISCOVERY
        proof_hash_1 = r_dmn.proactive_event.metadata["proof_hash"]
        prim_id_1 = r_dmn.proactive_event.metadata["promoted_primitive_id"]
        assert len(proof_hash_1) == 64
        assert proof_hash_1[:12] in r_dmn.proactive_event.utterance
        assert prim_id_1 and len(daemon.abstractions) >= 1

        # 4. SYNTHETIC_SLEEP under DEEP_FOCUS defers the verified discovery until focus returns AVAILABLE
        daemon.set_user_focus(UserFocusState.DEEP_FOCUS)
        seed_sleep = DiscoverySeed(
            seed_id="quad-div-2",
            domain="number_theory",
            title="Adjacent integer product parity",
            free_vars=("n",),
            observations=tuple({"n": n, "target": n * (n - 1)} for n in range(-3, 7)),
            target_expr="n * (n - 1)",
            domain_ranges={"n": (-30, 30)},
            bound_direction="divisibility",
        )
        daemon.enqueue_discovery_seed(seed_sleep)
        r_sleep = daemon.tick(force_sleep=True)
        assert r_sleep.mode is CognitiveMode.SYNTHETIC_SLEEP
        assert r_sleep.discovery_report is not None
        assert len(r_sleep.discovery_report.published) >= 1
        assert r_sleep.proactive_event is None
        assert r_sleep.utterance.deferred is True

        flushed = daemon.set_user_focus(UserFocusState.AVAILABLE)
        assert len(flushed) == 1
        assert flushed[0].trigger is SpeakTrigger.VERIFIED_DISCOVERY
        assert "% 2 == 0" in flushed[0].metadata["expression"]

        snap_before = daemon.discovery_snapshot()
        assert snap_before["verified_count"] >= 2
        assert snap_before["chain_valid"] is True
    finally:
        daemon.close()

    # 5. Full restart on same state_dir preserves verified discoveries, SDMEM001 shard & DreamCoder primitive
    restarted = LifeDaemon(LifeConfig(node_id="node-ali", state_dir=state_dir, enable_local_api=False))
    try:
        snap_after = restarted.discovery_snapshot()
        assert snap_after["verified_count"] == snap_before["verified_count"]
        assert snap_after["chain_head"] == snap_before["chain_head"]
        assert snap_after["chain_valid"] is True
        assert any(p.prim_id == prim_id_1 for p in restarted.abstractions.primitives)
        assert len(restarted.memory_pool) >= 1
        hits = restarted.discovery_engine.archive.query("Sum of first n squares", top_k=3)
        assert any(h.proof_hash == proof_hash_1 for h in hits)
        assert os.path.exists(restarted.proactive_log_path)
        assert proof_hash_1[:12] in restarted.proactive_log_path.read_text(encoding="utf-8")
    finally:
        restarted.close()
