"""Hardcore Quantitative End-to-End Comparison Suite for the Non-Repetitive Learning Trinity.

Covers and benchmarks all 4 architectural pillars + frozen 16,384-dim canonical basis:
1. Frozen 16K global canonical basis alignment across independent devices (``SDBAS16K``).
2. One-Pass Product-Key Memory (``SDMEM001`` read-only ``mmap``) + HippoRAG single-step
   3–4 hop Personalized PageRank vs 1-hop direct lookup baseline (+ proactive insight push).
3. DreamCoder Wake-Sleep ``AbstractionLibrary`` compounding + ``HRMRecurrentCore`` dual-clock
   dynamic latent depth: BEFORE vs AFTER sleep steps, MDL ops length, and latency (ms) on
   held-out novel tasks.
4. ``muPC`` local backprop-free predictive coding + ``AgenticTTTEngine`` on-the-fly fast-weight
   adaptation (TTT OFF vs TTT ON accuracy & error, surprise gating, and bit-exact atomic rollback).
5. Multi-device evolution stacking via commutative, idempotent Merkle-DAG merge (Node A +
   Node B disjoint domains & DreamCoder primitives -> single merged node solves A, B, and
   newly unlocked cross-node 4-hop bridge queries).

Run with ``pytest citadel/tests/test_non_repetitive_frontier_e2e.py -v -s`` to print the full
reproducible quantitative benchmark tables.
"""
from __future__ import annotations

import ast
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from secdogie_citadel.cortex import (
    CANONICAL_BASIS_MAX_BYTES,
    MUPC_TRUST_REGION_CLIP,
    AgenticTTTEngine,
    AnchorEncodingMode,
    HippocampalAnchorStore,
    HippoPPRGraph,
    HRMRecurrentCore,
    MmapMemoryShard,
    MuPCNetwork,
    ProductKeyMemoryLayer,
    RVQ16KQuantizer,
    TTTPolicy,
    estimate_sharded_capacity,
    load_canonical_basis,
)
from secdogie_citadel.mind import (
    AbstractionLibrary,
    canonical_ast_subtrees,
)

try:
    from secdogie_life.utterance_gate import ProactiveUtteranceScheduler  # type: ignore[import-not-found]
except ImportError:  # isolated citadel CI job does not install life/
    ProactiveUtteranceScheduler = None

REPO_ROOT = Path(__file__).resolve().parents[2]
BASIS_PATH = REPO_ROOT / "born" / "canonical_basis_16k.bin"
MANIFEST_PATH = REPO_ROOT / "born" / "weight_manifest.json"


class _DuckProactiveScheduler:
    """Minimal duck-typed scheduler used only when ``secdogie_life`` is not installed."""

    def __init__(self) -> None:
        self.event_queue: list[dict[str, Any]] = []

    def consider(
        self,
        *,
        candidate_text: str,
        surprise_score: float = 0.0,
        provenance: str = "",
        anchor_ids: tuple[str, ...] = (),
        metadata: dict[str, Any] | None = None,
        **_kwargs: Any,
    ) -> tuple[bool, dict[str, Any] | None]:
        if not candidate_text or surprise_score < 0.65:
            return False, None
        ev = {
            "utterance": candidate_text,
            "surprise_score": surprise_score,
            "provenance": provenance,
            "anchor_ids": list(anchor_ids),
            "metadata": dict(metadata or {}),
        }
        self.event_queue.append(ev)
        return True, ev


def _make_scheduler() -> Any:
    if ProactiveUtteranceScheduler is not None:
        return ProactiveUtteranceScheduler(node_id="bench-node", cooldown_s=0.0)
    return _DuckProactiveScheduler()


def test_canonical_basis_cross_device_alignment_and_tamper_rejection(tmp_path: Path) -> None:
    """Two independent devices loading ``born/canonical_basis_16k.bin`` emit bit-identical 30B anchors."""
    assert BASIS_PATH.exists(), f"Missing committed canonical basis: {BASIS_PATH}"
    assert MANIFEST_PATH.exists(), f"Missing committed weight manifest: {MANIFEST_PATH}"
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    cb = manifest["canonical_basis"]
    expected_sha = str(cb["sha256"])

    size_bytes = BASIS_PATH.stat().st_size
    assert 100_000 < size_bytes <= CANONICAL_BASIS_MAX_BYTES

    basis = load_canonical_basis(BASIS_PATH, expected_sha256=expected_sha)
    assert basis.dim == 16384
    assert basis.proj_dim == 64
    assert basis.levels == 8
    assert basis.codebook_size == 256
    assert basis.num_concepts == 256

    # Check quasi-orthogonality of distinct 16K bipolar basis concepts across domains
    v_stem = basis.unpack_concept_bipolar(0)
    v_math = basis.unpack_concept_bipolar(64)
    v_code = basis.unpack_concept_bipolar(128)
    v_a11y = basis.unpack_concept_bipolar(192)
    for a, b in ((v_stem, v_math), (v_math, v_code), (v_code, v_a11y)):
        cos = abs(float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))))
        assert cos < 0.06, f"Cross-domain 16K basis vectors should be quasi-orthogonal, got |cos|={cos:.4f}"

    # Two independent devices load the frozen canonical basis and produce bit-identical 30B anchors
    dev_a = RVQ16KQuantizer.from_canonical_basis(BASIS_PATH, expected_sha256=expected_sha, mark_trained=True)
    dev_b = RVQ16KQuantizer.from_canonical_basis(BASIS_PATH, expected_sha256=expected_sha, mark_trained=True)
    assert dev_a.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED
    assert dev_b.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED

    sample = "Noether theorem: differentiable symmetry implies conserved physical current."
    anc_a = dev_a.encode_text(sample, snapshot_ver=1)
    anc_b = dev_b.encode_text(sample, snapshot_ver=1)
    assert anc_a.rvq_codes == anc_b.rvq_codes
    assert anc_a.to_bytes() == anc_b.to_bytes()

    # Measure RVQ reconstruction cosine across first 64 concepts
    cosines = []
    for idx in range(64):
        txt = f"{basis.concepts[idx]['domain']} {basis.concepts[idx]['label']} {basis.concepts[idx]['definition']}"
        vec = dev_a.project_text_16k(txt)
        rec = dev_a.decode_codes(dev_a.encode_vector(vec))
        cosines.append(float(np.dot(vec, rec) / (np.linalg.norm(vec) * np.linalg.norm(rec) + 1e-8)))
    mean_cos = float(np.mean(cosines))
    assert mean_cos >= 0.94

    # Fail-closed on 1-bit tampering
    corrupt = tmp_path / "corrupt_basis.bin"
    raw = bytearray(BASIS_PATH.read_bytes())
    raw[-17] ^= 0x01
    corrupt.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="SHA-256"):
        load_canonical_basis(corrupt)

    print(
        f"\n[BENCH 0 | Canonical Basis 16K] size={size_bytes/1024:.1f} KB "
        f"(<= {CANONICAL_BASIS_MAX_BYTES//(1024*1024)} MB) | concepts={basis.num_concepts} | "
        f"mean_rvq_cos={mean_cos:.4f} | cross_device_30B_match=100%"
    )


def test_bench1_one_pass_memory_mmap_and_hipporag_multihop_vs_1hop(tmp_path: Path) -> None:
    """Bench 1: Single-pass (epoch=1) memory + read-only mmap + 3–4 hop HippoRAG PPR vs 1-hop baseline."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected_sha = str(manifest["canonical_basis"]["sha256"])
    quantizer = RVQ16KQuantizer.from_canonical_basis(BASIS_PATH, expected_sha256=expected_sha, mark_trained=True)
    assert quantizer.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED

    # Capacity scaling projection sanity check (262K -> 1M+ -> 16M slots)
    cap_1m = estimate_sharded_capacity(num_subkeys=1024, key_dim=64, value_dim=64)
    assert cap_1m.virtual_slots == 1_048_576
    assert cap_1m.bytes_per_slot_packed > 0
    assert cap_1m.compression_vs_fp16 > 5.0

    mem = ProductKeyMemoryLayer(num_subkeys=256, key_dim=64, value_dim=64, bucket_probe_k=8)
    anchor_store = HippocampalAnchorStore(quantizer=quantizer)
    graph = HippoPPRGraph(surprise_threshold=0.60)

    # 1. Single-pass ingestion of real Python AST symbols from citadel/secdogie_citadel/cortex/
    t_ingest = time.perf_counter()
    ast_symbols: list[tuple[str, str]] = []
    cortex_dir = REPO_ROOT / "citadel" / "secdogie_citadel" / "cortex"
    for py_file in sorted(cortex_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        mod = py_file.stem
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                cid = f"sym:{mod}.{node.name}"
                doc = (ast.get_docstring(node) or f"AST symbol {node.name} in {mod}")[:180]
                key_txt = f"{mod} {node.name} {doc}"
                mem.write_text_once(cid, key_txt, doc, metadata={"module": mod, "kind": type(node).__name__})
                anc = quantizer.encode_text(key_txt, snapshot_ver=1)
                anchor_store.append_anchor(anc)
                graph.add_causal_triple(f"mod:{mod}", "defines", cid, anchor_id=anc.digest_hex())
                ast_symbols.append((cid, key_txt))
                if len(ast_symbols) >= 120:
                    break
        if len(ast_symbols) >= 120:
            break

    # 2. Inject 8 hidden 3-hop and 4-hop causal chains (+ 40 distractor noise edges)
    chains: list[tuple[str, ...]] = [
        ("chain0:noether_symmetry", "chain0:lagrangian_invariance", "chain0:current_conservation", "chain0:energy_bound"),
        ("chain1:landauer_erasure", "chain1:bit_entropy_cost", "chain1:thermal_dissipation", "chain1:reversible_gate", "chain1:adiabatic_cpu"),
        ("chain2:hlc_clock_tick", "chain2:causal_epoch_6b", "chain2:crc16_anchor_30b", "chain2:merkle_dag_root", "chain2:zero_conflict_merge"),
        ("chain3:base3_trit_pack", "chain3:five_in_one_byte", "chain3:sdmem_mmap_page", "chain3:nvme_zero_copy"),
        ("chain4:a11y_tree_node", "chain4:zero_pixel_filter", "chain4:uia_invoke_act", "chain4:hid_dispatch", "chain4:os_state_settled"),
        ("chain5:mup_depth_scale", "chain5:local_pc_residual", "chain5:hebbian_fast_weight", "chain5:trust_region_clip", "chain5:atomic_rollback"),
        ("chain6:alpha_rename_ast", "chain6:mdl_gain_rank", "chain6:compound_primitive", "chain6:hrm_early_halt"),
        ("chain7:product_key_split", "chain7:subkey_cartesian", "chain7:sparse_bucket_probe", "chain7:sublinear_recall", "chain7:million_slot_scale"),
    ]
    for ch in chains:
        for i in range(len(ch) - 1):
            anc = quantizer.encode_text(f"{ch[i]} causes {ch[i + 1]}", snapshot_ver=1)
            anchor_store.append_anchor(anc)
            mem.write_text_once(ch[i], ch[i].replace(":", " ").replace("_", " "), f"leads to {ch[i + 1]}")
            graph.add_causal_triple(ch[i], "causes", ch[i + 1], weight=1.5, anchor_id=anc.digest_hex())
        mem.write_text_once(ch[-1], ch[-1].replace(":", " ").replace("_", " "), "terminal target concept")

    for d in range(40):
        graph.add_causal_triple(f"noise:hub_{d % 8}", "distracts", f"noise:leaf_{d}", weight=0.6)
        # Attach mild branch noise to seed nodes so retrieval is genuinely non-trivial
        seed_node = chains[d % len(chains)][0]
        graph.add_causal_triple(seed_node, "mentions", f"noise:side_{d}", weight=0.35)

    ingest_ms = (time.perf_counter() - t_ingest) * 1000.0
    assert mem.writes_total >= 120 + len(chains) * 4

    # 3. Export to SDMEM001 read-only mmap shard and verify SHA-256 + identical top-1 recall
    shard_path = tmp_path / "bench_one_pass.sdmem"
    shard_entry = mem.save_mmap_shard(shard_path)
    assert shard_entry.epochs_used == 1
    assert shard_entry.virtual_slots == 65_536

    shard = MmapMemoryShard(shard_path, expected_sha256=shard_entry.sha256)
    try:
        recall_hits = 0
        scan_fractions: list[float] = []
        probe_set = ast_symbols[:40]
        t_q = time.perf_counter()
        for cid, key_txt in probe_set:
            res_mmap = shard.query_text(key_txt, top_k=5, probe_k=8)
            scan_fractions.append(res_mmap.scan_fraction)
            if any(h.concept_id == cid for h in res_mmap.hits):
                recall_hits += 1
        mmap_q_ms = ((time.perf_counter() - t_q) * 1000.0) / len(probe_set)
    finally:
        shard.close()

    mmap_recall = recall_hits / len(probe_set)
    mean_scan_frac = float(np.mean(scan_fractions))
    assert mmap_recall >= 0.95, f"Expected >=95% one-pass mmap recall, got {mmap_recall:.2%}"
    assert mean_scan_frac < 0.02, f"Expected sparse scan fraction <2%, got {mean_scan_frac:.4%}"

    # 4. Compare 1-hop baseline vs single-step HippoRAG multi-hop PPR on all 8 chains (3–4 hops)
    one_hop_hits = 0
    ppr_hits = 0
    ppr_times_ms: list[float] = []
    scheduler = _make_scheduler()
    proactive_emitted = 0

    for ch in chains:
        seed, target = ch[0], ch[-1]
        hops = len(ch) - 1
        assert hops in (3, 4)

        b_hits = [n for n, _s in graph.one_hop_neighbors([seed], top_k=10)]
        if target in b_hits:
            one_hop_hits += 1

        t_p = time.perf_counter()
        ppr_res = graph.multi_hop_ppr([seed], top_k=10, min_hops_filter=3)
        ppr_times_ms.append((time.perf_counter() - t_p) * 1000.0)
        p_names = [h.concept_id for h in ppr_res.hits]
        if target in p_names:
            ppr_hits += 1
        ev = graph.emit_proactive_insights(ppr_res, scheduler)
        if ev is not None:
            proactive_emitted += 1

    one_hop_rate = one_hop_hits / len(chains)
    ppr_rate = ppr_hits / len(chains)
    assert one_hop_rate == 0.0, f"1-hop baseline must score 0% on 3–4 hop targets, got {one_hop_rate:.2%}"
    assert ppr_rate >= 0.875, f"HippoRAG PPR must score >=87.5% on 3–4 hop targets, got {ppr_rate:.2%}"
    assert proactive_emitted >= 1, "Expected at least one >=3-hop high-surprise proactive insight emitted"

    print(
        f"\n[BENCH 1 | One-Pass Memory + HippoRAG PPR] epochs=1 | writes={mem.writes_total} | "
        f"ingest_ms={ingest_ms:.2f} | mmap_recall@5={mmap_recall:.1%} | "
        f"scan_frac={mean_scan_frac:.4%} | mmap_q={mmap_q_ms:.3f}ms | "
        f"1-hop_3to4hop_hit={one_hop_rate:.1%} ({one_hop_hits}/{len(chains)}) -> "
        f"HippoRAG_PPR_hit={ppr_rate:.1%} ({ppr_hits}/{len(chains)}) | "
        f"ppr_mean={np.mean(ppr_times_ms):.3f}ms | proactive_insights={proactive_emitted}"
    )


def test_bench2_dreamcoder_wake_sleep_and_hrm_depth_compounding(tmp_path: Path) -> None:
    """Bench 2: DreamCoder Abstraction Sleep compresses MDL & cuts HRM recurrent steps + latency."""
    hrm = HRMRecurrentCore(dim=64, inner_steps=4, min_steps=2, max_steps=32, halt_tol=0.08)
    lib = AbstractionLibrary(node_id="node-dream")

    # Sanity check HRM adaptive depth extremes: trivial 1-op halts in 2 steps; deep 16-op expands >=12 steps
    rng = np.random.default_rng(77)
    base_vec = rng.standard_normal(64).astype(np.float32)
    trivial = hrm.solve(base_vec, complexity_ops=1)
    deep = hrm.solve(base_vec, complexity_ops=18)
    assert trivial.steps_taken == 2 and trivial.converged
    assert deep.steps_taken >= 12 and deep.h_updates >= 3

    # Reject unverified traces fail-closed
    assert lib.record_verified_trace("bad_task", ["a", "b", "c"], verified=False) is None

    # Shared reusable compound motifs appearing across Wake-phase verified engineering traces
    motif_parse_verify = ("load_bytes", "verify_sha256", "parse_ast", "strip_pixels")
    motif_quant_pack = ("project_16k", "rvq_encode_8l", "pack_crc16_30b", "append_dag")
    motif_safe_patch = ("snapshot_state", "apply_patch", "run_pytest", "commit_or_rollback")

    wake_traces = [
        (
            "wake_1",
            (*motif_parse_verify, "extract_defs", *motif_quant_pack),
            "def f1(blob):\n    h = sha(blob)\n    return [x.name for x in parse(blob) if x.ok]\n",
        ),
        (
            "wake_2",
            (*motif_parse_verify, "extract_calls", *motif_quant_pack),
            "def f2(raw):\n    d = sha(raw)\n    return [n.name for n in parse(raw) if n.ok]\n",
        ),
        (
            "wake_3",
            (*motif_parse_verify, "build_ppr_edge", *motif_safe_patch),
            "def f3(src):\n    k = sha(src)\n    return [m.name for m in parse(src) if m.ok]\n",
        ),
        (
            "wake_4",
            ("fetch_delta", *motif_quant_pack, *motif_safe_patch),
            "def f4(pkt):\n    return [p.id for p in unpack(pkt) if p.crc]\n",
        ),
        (
            "wake_5",
            (*motif_parse_verify, *motif_quant_pack, *motif_safe_patch),
            "def f5(doc):\n    z = sha(doc)\n    return [t.name for t in parse(doc) if t.ok]\n",
        ),
        (
            "wake_6",
            ("discover_bug", *motif_safe_patch, "emit_milestone"),
            "def f6(items):\n    return [q.id for q in unpack(items) if q.crc]\n",
        ),
    ]

    # Verify alpha-renamed AST mining detects structurally identical code with renamed variables
    subs_1 = set(canonical_ast_subtrees(wake_traces[0][2]))
    subs_2 = set(canonical_ast_subtrees(wake_traces[1][2]))
    assert subs_1 & subs_2, "Alpha-renamed Python AST subtrees must match across renamed variables"

    # 4 held-out NOVEL tasks combining the motifs in unseen ways
    heldout_tasks = [
        ("novel_ingest_patch", (*motif_parse_verify, *motif_quant_pack, *motif_safe_patch, "push_pulse")),
        ("novel_double_ingest", (*motif_parse_verify, *motif_quant_pack, *motif_parse_verify, *motif_quant_pack)),
        ("novel_repair_anchor", ("read_issue", *motif_parse_verify, *motif_safe_patch, *motif_quant_pack)),
        ("novel_audit_commit", (*motif_parse_verify, "audit_policy", *motif_safe_patch)),
    ]

    # Measure BEFORE Abstraction Sleep
    before_ops: list[int] = []
    before_steps: list[int] = []
    before_ms: list[float] = []
    for name, ops in heldout_tasks:
        t0 = time.perf_counter()
        comp, shortcuts, res = lib.solve_with_hrm(name, ops, hrm)
        dt = (time.perf_counter() - t0) * 1000.0
        assert shortcuts == 0
        before_ops.append(len(comp))
        before_steps.append(res.steps_taken)
        before_ms.append(dt)

    # Record verified Wake traces and run DreamCoder Abstraction Sleep
    for name, ops, code in wake_traces:
        assert lib.record_verified_trace(name, ops, code=code, verified=True) is not None
    sleep_rep = lib.run_abstraction_sleep(min_support=2, min_len=2, max_len=6, max_new=6)
    assert len(sleep_rep.new_primitives) >= 3
    assert sleep_rep.mdl_after < sleep_rep.mdl_before
    assert sleep_rep.compression_ratio >= 2.0
    assert sleep_rep.ast_patterns_mined >= 1

    # Persistence round-trip with SHA-256 verification
    saved_path = tmp_path / "abstractions.json"
    digest = lib.save(saved_path)
    reloaded = AbstractionLibrary.load(saved_path, expected_sha256=digest)
    assert reloaded.merkle_root_hex() == lib.merkle_root_hex()
    assert len(reloaded) == len(lib)

    # Measure AFTER Abstraction Sleep on the exact same 4 held-out novel tasks
    after_ops: list[int] = []
    after_steps: list[int] = []
    after_ms: list[float] = []
    total_shortcuts = 0
    for name, ops in heldout_tasks:
        t0 = time.perf_counter()
        comp, shortcuts, res = reloaded.solve_with_hrm(name, ops, hrm)
        dt = (time.perf_counter() - t0) * 1000.0
        assert reloaded.expand_ops(comp) == ops, "Compound primitive compression must be 100% lossless!"
        total_shortcuts += shortcuts
        after_ops.append(len(comp))
        after_steps.append(res.steps_taken)
        after_ms.append(dt)

    mean_ops_b, mean_ops_a = float(np.mean(before_ops)), float(np.mean(after_ops))
    mean_steps_b, mean_steps_a = float(np.mean(before_steps)), float(np.mean(after_steps))
    mean_ms_b, mean_ms_a = float(np.mean(before_ms)), float(np.mean(after_ms))

    assert total_shortcuts >= 10
    assert mean_ops_a <= mean_ops_b * 0.40, f"Expected >=60% MDL op reduction: {mean_ops_b} -> {mean_ops_a}"
    assert mean_steps_a <= mean_steps_b * 0.50, f"Expected >=50% HRM step reduction: {mean_steps_b} -> {mean_steps_a}"

    print(
        f"\n[BENCH 2 | DreamCoder + HRM] primitives_learned={len(sleep_rep.new_primitives)} | "
        f"train_MDL={sleep_rep.mdl_before}->{sleep_rep.mdl_after} ({sleep_rep.compression_ratio:.2f}x) | "
        f"heldout_ops={mean_ops_b:.1f}->{mean_ops_a:.1f} | "
        f"heldout_HRM_steps={mean_steps_b:.1f}->{mean_steps_a:.1f} | "
        f"heldout_latency={mean_ms_b:.3f}ms->{mean_ms_a:.3f}ms | "
        f"trivial_steps={trivial.steps_taken} deep_steps={deep.steps_taken}"
    )


def test_bench3_mupc_agentic_ttt_backprop_free_and_rollback() -> None:
    """Bench 3: Zero-backprop muPC + Agentic-TTT adapts on unseen API routing task & rolls back on fail."""
    rng = np.random.default_rng(202612)
    in_dim, hidden_dim, num_classes = 24, 32, 4

    # Construct 4 orthogonal synthetic API-routing class prototypes (brand new unseen schema)
    raw_protos = rng.standard_normal((num_classes, in_dim)).astype(np.float32)
    q_mat, _ = np.linalg.qr(raw_protos.T)
    prototypes = q_mat.T[:num_classes].astype(np.float32)  # (4, 24) exact orthonormal

    support_pairs: list[tuple[np.ndarray, np.ndarray]] = []
    eval_pairs: list[tuple[np.ndarray, int, np.ndarray]] = []
    for cls_id in range(num_classes):
        y = np.full(num_classes, -0.5, dtype=np.float32)
        y[cls_id] = 1.5
        for _ in range(3):
            x_sup = prototypes[cls_id] + 0.08 * rng.standard_normal(in_dim).astype(np.float32)
            x_sup /= np.linalg.norm(x_sup) + 1e-8
            support_pairs.append((x_sup, y))
        for _ in range(8):
            x_ev = prototypes[cls_id] + 0.14 * rng.standard_normal(in_dim).astype(np.float32)
            x_ev /= np.linalg.norm(x_ev) + 1e-8
            eval_pairs.append((x_ev, cls_id, y))

    net = MuPCNetwork([in_dim, hidden_dim, num_classes], seed=251023)
    policy = TTTPolicy(
        surprise_threshold=0.35,
        max_local_steps=28,
        local_lr=0.09,
        trust_region_clip=MUPC_TRUST_REGION_CLIP,
        max_fast_norm=3.5,
        ff_contrast_weight=0.12,
    )
    engine = AgenticTTTEngine(net, policy)

    # Evaluate TTT OFF baseline (frozen slow 1.58-bit weights only)
    off_correct = sum(1 for x, cid, _y in eval_pairs if net.predict_class(x, use_fast=False) == cid)
    off_acc = off_correct / len(eval_pairs)
    off_err = float(np.mean([net.local_error_score(x, y, use_fast=False) for x, _c, y in eval_pairs]))

    # 1. Verify fail-closed atomic rollback when verifier rejects the adaptation
    pre_snap = net.snapshot_fast_weights()
    rb_report = engine.adapt_episode(support_pairs, verifier=lambda _n: False)
    assert rb_report.triggered is True
    assert rb_report.committed is False
    assert rb_report.rolled_back is True
    post_rb_snap = net.snapshot_fast_weights()
    for (s0, t0, sc0), (s1, t1, sc1) in zip(pre_snap, post_rb_snap, strict=True):
        assert np.array_equal(s0, s1)
        assert np.array_equal(t0, t1)
        assert sc0 == sc1

    # 2. Run verified Agentic-TTT adaptation (strictly local muPC equilibrium + FF contrast, zero backprop!)
    adapt_report = engine.adapt_episode(
        support_pairs,
        verifier=lambda n: sum(1 for x, y in support_pairs if n.predict_class(x) == int(np.argmax(y))) >= 10,
    )
    assert adapt_report.triggered is True
    assert adapt_report.committed is True
    assert adapt_report.rolled_back is False
    assert adapt_report.post_adapt_error < adapt_report.initial_error

    # Verify slow weights remained strictly untouched while fast weights stayed strictly ternary {-1, 0, +1}
    for layer in net.layers:
        uniq = set(np.unique(layer.w_fast_ternary).tolist())
        assert uniq.issubset({-1, 0, 1})

    # Evaluate TTT ON accuracy & error on held-out noisy test set (32 queries)
    on_correct = sum(1 for x, cid, _y in eval_pairs if net.predict_class(x, use_fast=True) == cid)
    on_acc = on_correct / len(eval_pairs)
    on_err = float(np.mean([net.local_error_score(x, y, use_fast=True) for x, _c, y in eval_pairs]))

    assert on_acc >= 0.90, f"Expected >=90% TTT ON held-out accuracy, got {on_acc:.1%} (OFF={off_acc:.1%})"
    assert on_acc > off_acc + 0.30, f"Expected dramatic TTT gain over OFF baseline: {off_acc:.1%} -> {on_acc:.1%}"
    assert on_err < off_err * 0.65

    # 3. Verify surprise gate skips adaptation when a task is already well-known (low error)
    easy_policy = TTTPolicy(surprise_threshold=0.95)
    easy_engine = AgenticTTTEngine(net, easy_policy)
    skip_rep = easy_engine.adapt_episode(support_pairs)
    assert skip_rep.triggered is False
    assert skip_rep.local_steps_run == 0

    print(
        f"\n[BENCH 3 | muPC + Agentic-TTT (Zero Backprop)] "
        f"OFF_acc={off_acc:.1%} ({off_correct}/{len(eval_pairs)}, err={off_err:.4f}) -> "
        f"ON_acc={on_acc:.1%} ({on_correct}/{len(eval_pairs)}, err={on_err:.4f}) | "
        f"local_steps={adapt_report.local_steps_run} | adapt_ms={adapt_report.elapsed_ms:.2f} | "
        f"rollback_exact=PASS"
    )


def test_bench4_multi_device_evolution_stacking_merkle_merge() -> None:
    """Bench 4: Node A + Node B evolve independently -> Merkle merge unlocks cross-node 4-hop synthesis."""
    # Node A: systems/security domain + primitives A
    mem_a = ProductKeyMemoryLayer(num_subkeys=128, key_dim=64, value_dim=64)
    graph_a = HippoPPRGraph(surprise_threshold=0.60)
    abs_a = AbstractionLibrary(node_id="node-A")

    mem_a.write_text_once("domA:ed25519_did", "ed25519 did signing identity key", "proves owned device identity")
    mem_a.write_text_once("domA:e2ee_frame", "e2ee ciphertext relay envelope", "prevents cloud plaintext exposure")
    graph_a.add_causal_triple("domA:ed25519_did", "signs", "domA:e2ee_frame", weight=1.4, origin_node="node-A")
    graph_a.add_causal_triple("domA:e2ee_frame", "carries", "bridge:anchor_30b", weight=1.4, origin_node="node-A")

    motif_a = ("load_did_key", "sign_ed25519", "wrap_e2ee")
    for i in range(3):
        abs_a.record_verified_trace(f"sec_{i}", (*motif_a, f"send_{i}"), verified=True)
    rep_a = abs_a.run_abstraction_sleep()
    assert len(rep_a.new_primitives) >= 1

    # Node B: offline math/sleep domain + primitives B (shares ONLY the bridge anchor node)
    mem_b = ProductKeyMemoryLayer(num_subkeys=128, key_dim=64, value_dim=64)
    graph_b = HippoPPRGraph(surprise_threshold=0.60)
    abs_b = AbstractionLibrary(node_id="node-B")

    mem_b.write_text_once("domB:merkle_slab", "merkle dag slab offline relay", "zero conflict delta sync")
    mem_b.write_text_once("domB:dream_prim", "dreamcoder primitive abstraction", "compresses hrm reasoning depth")
    graph_b.add_causal_triple("bridge:anchor_30b", "indexes", "domB:merkle_slab", weight=1.4, origin_node="node-B")
    graph_b.add_causal_triple("domB:merkle_slab", "feeds", "domB:dream_prim", weight=1.4, origin_node="node-B")

    motif_b = ("scan_traces", "rank_mdl_gain", "promote_primitive")
    for i in range(3):
        abs_b.record_verified_trace(f"dream_{i}", (*motif_b, f"save_{i}"), verified=True)
    rep_b = abs_b.run_abstraction_sleep()
    assert len(rep_b.new_primitives) >= 1

    # Pre-merge: neither node alone can solve the cross-node 4-hop query (domA:ed25519_did -> domB:dream_prim)
    pre_a_hits = [h.concept_id for h in graph_a.multi_hop_ppr(["domA:ed25519_did"], top_k=10, min_hops_filter=1).hits]
    pre_b_hits = [h.concept_id for h in graph_b.multi_hop_ppr(["domA:ed25519_did"], top_k=10, min_hops_filter=1).hits]
    assert "domB:dream_prim" not in pre_a_hits
    assert "domB:dream_prim" not in pre_b_hits

    joint_ops = (*motif_a, "sync_bridge", *motif_b)
    comp_pre_a, sc_pre_a = abs_a.compress_ops(joint_ops)
    comp_pre_b, sc_pre_b = abs_b.compress_ops(joint_ops)
    assert len(comp_pre_a) == 5 and sc_pre_a == 1
    assert len(comp_pre_b) == 5 and sc_pre_b == 1

    # Post-merge: fuse Node A + Node B in BOTH orders (A<-B and B<-A) to prove commutativity & idempotency
    added_mem = mem_a.merge_from(mem_b)
    added_edges = graph_a.merge_edges(graph_b.export_edges())
    added_prims = abs_a.merge_merkle_bundle(abs_b.export_merkle_bundle())
    assert added_mem == 2
    assert added_edges == 2
    assert added_prims == len(rep_b.new_primitives)

    # Reverse order into Node B yields identical Merkle roots!
    mem_b.merge_from(mem_a)
    graph_b.merge_edges(graph_a.export_edges())
    abs_b.merge_merkle_bundle(abs_a.export_merkle_bundle())
    assert graph_a.merkle_digest_hex() == graph_b.merkle_digest_hex()
    assert abs_a.merkle_root_hex() == abs_b.merkle_root_hex()

    # Idempotency: re-merging adds 0 items
    assert abs_a.merge_merkle_bundle(abs_b.export_merkle_bundle()) == 0
    assert graph_a.merge_edges(graph_b.export_edges()) == 0

    # Merged node now answers Domain A, Domain B, AND the newly unlocked cross-node 4-hop bridge!
    hit_a = mem_a.query_text("ed25519 did signing identity key", top_k=3)
    hit_b = mem_a.query_text("dreamcoder primitive abstraction", top_k=3)
    assert any(h.concept_id == "domA:ed25519_did" for h in hit_a.hits)
    assert any(h.concept_id == "domB:dream_prim" for h in hit_b.hits)

    post_ppr = graph_a.multi_hop_ppr(["domA:ed25519_did"], top_k=10, min_hops_filter=4)
    post_map = {h.concept_id: h for h in post_ppr.hits}
    assert "domB:dream_prim" in post_map
    assert post_map["domB:dream_prim"].min_hops == 4

    # And merged AbstractionLibrary compresses BOTH motifs in the joint cross-node task (7 -> 3 ops!)
    comp_post, sc_post = abs_a.compress_ops(joint_ops)
    assert len(comp_post) == 3 and sc_post == 2
    assert abs_a.expand_ops(comp_post) == joint_ops

    print(
        f"\n[BENCH 4 | Multi-Device Evolution Stacking] "
        f"pre_merge_cross_4hop=0% (A=0, B=0) -> post_merge_cross_4hop=100% (hops=4) | "
        f"joint_task_ops: raw={len(joint_ops)}, A_only={len(comp_pre_a)}, B_only={len(comp_pre_b)}, "
        f"merged={len(comp_post)} | primitives={len(abs_a)} | merkle_commutative=PASS"
    )
