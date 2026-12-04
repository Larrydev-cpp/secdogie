"""Stage 3 tests: High-Density Corpus Gate, 1.58-Bit Ternary Sparse Core,
1,024–4,096-Bit High-Dim Coordinates, Mode B Fault-Tolerant Pipeline Parallelism,
and Verification-Driven Repository Code Builder Loop.
"""
from __future__ import annotations

import time

import numpy as np
from secdogie_citadel.cortex import (
    CAT_CODE_QUADRUPLE,
    CAT_DENSE_APHORISM,
    CAT_FIRST_PRINCIPLES,
    CAT_FORMAL_MATH,
    CorpusEntry,
    CorpusGate,
    HighDimCoordStore,
    PipelineStageNode,
    TernaryLinear,
    TernaryPipelineMesh,
    TernarySparseNet,
    default_corpus_gate,
    pack_ternary_2bit,
    unpack_ternary_2bit,
)
from secdogie_citadel.mind.code_builder import (
    CodePatchProposal,
    FilePatch,
    VerificationCodeBuilder,
)
from secdogie_identity import Identity

# ---------------------------------------------------------------------------
# 1. High-Density Pure-Principle Corpus Admission Gate
# ---------------------------------------------------------------------------


def test_corpus_gate_admits_all_four_pure_categories_and_rejects_chitchat(tmp_path):
    gate = default_corpus_gate()
    assert len(gate.by_category(CAT_FIRST_PRINCIPLES)) >= 2
    assert len(gate.by_category(CAT_FORMAL_MATH)) >= 3
    assert len(gate.by_category(CAT_CODE_QUADRUPLE)) >= 2
    assert len(gate.by_category(CAT_DENSE_APHORISM)) >= 2

    # Every admitted code quadruple carries parsed AST node types and verified=True
    for ce in gate.by_category(CAT_CODE_QUADRUPLE):
        assert ce.verified is True
        assert "FunctionDef" in ce.ast_nodes

    # Chitchat / filler / multi-turn small talk / disallowed categories MUST be rejected
    bad_entries = [
        CorpusEntry("chitchat", "hi", "User: hi\nAssistant: hello there how are you?"),
        CorpusEntry(CAT_FIRST_PRINCIPLES, "smalltalk", "你好呀 今天天气不错 哈哈"),
        CorpusEntry(CAT_FIRST_PRINCIPLES, "chatlog", "User: 吃了吗\nAssistant: 吃了你呢"),
        CorpusEntry(CAT_FORMAL_MATH, "no_ops", "mathematics is a really wonderful subject to study"),
        CorpusEntry(
            CAT_CODE_QUADRUPLE,
            "broken_syntax",
            content="def bad(:\n  pass",
            spec="broken python",
            assertions="assert True",
        ),
        CorpusEntry(
            CAT_CODE_QUADRUPLE,
            "missing_asserts",
            content="def add(a, b):\n    return a + b\n",
            spec="add two ints",
            assertions="x = add(1, 2)",
        ),
    ]
    for bad in bad_entries:
        verdict = gate.admit(bad)
        assert verdict.accepted is False, f"expected rejection for {bad.title!r}, got {verdict}"

    # JSONL save + reload re-verifies cleanly
    out_file = tmp_path / "corpus.jsonl"
    n_saved = gate.save_jsonl(out_file)
    assert n_saved == len(gate.entries)
    reloaded = CorpusGate.load_jsonl(out_file)
    assert len(reloaded.entries) == n_saved


# ---------------------------------------------------------------------------
# 2. 1.58-Bit Ternary Sparse Core (2-Bit Packing + Zero-Multiply Forward + SDT158)
# ---------------------------------------------------------------------------


def test_ternary_2bit_packing_and_multiplication_free_exact_equivalence():
    rng = np.random.default_rng(7)
    w_t = rng.choice(np.array([-1, 0, 1], dtype=np.int8), size=(32, 64), p=[0.22, 0.56, 0.22])
    packed = pack_ternary_2bit(w_t)
    # 2 bits/weight -> 16x smaller than float32 (32*64*4 = 8192 B vs 512 B)
    assert len(packed) == (32 * 64) // 4
    unpacked = unpack_ternary_2bit(packed, w_t.shape)
    assert np.array_equal(unpacked, w_t)

    bias = rng.normal(0.0, 0.1, size=(32,)).astype(np.float32)
    layer = TernaryLinear(64, 32, w_ternary=w_t, scale=0.35, bias=bias)
    x = rng.normal(0.0, 1.0, size=(5, 64)).astype(np.float32)

    y_mulfree = layer.forward_mulfree(x)
    y_ref = (x @ w_t.astype(np.float32).T) * 0.35 + bias
    assert np.allclose(y_mulfree, y_ref, atol=1e-5)

    # STE ternary training keeps weights strictly in {-1, 0, +1}
    layer.update_ternary_ste(x, np.ones_like(y_mulfree) * 0.1, lr=0.05)
    assert set(np.unique(layer.weights_ternary)).issubset({-1, 0, 1})


def test_ternary_sparse_net_sdt158_roundtrip_and_compression():
    net = TernarySparseNet.build([64, 128, 64, 16], seed=158, sparsity=0.55)
    assert net.compression_ratio_vs_fp32 == 16.0

    x = np.random.default_rng(11).normal(0.0, 1.0, size=(64,)).astype(np.float32)
    y_orig = net.forward(x)

    raw = net.save_binary()
    loaded = TernarySparseNet.load_binary(raw)
    y_loaded = loaded.forward(x)
    assert np.allclose(y_orig, y_loaded, atol=1e-6)


# ---------------------------------------------------------------------------
# 3. High-Dimensional 1,024 / 2,048 / 4,096-Bit Coordinate Store
# ---------------------------------------------------------------------------


def test_high_dim_coord_store_supports_1024_2048_4096_bits_and_fast_retrieval():
    for dim, expected_bytes in ((1024, 128), (2048, 256), (4096, 512)):
        store = HighDimCoordStore(dim=dim)
        assert store.bytes_per_entry == expected_bytes
        store.put("bitnet", "BitNet b1.58 ternary quantization multiplication-free weights", category="math")
        store.put("actr", "ACT-R power-law working memory spreading activation slots", category="memory")
        store.put("codegraph", "AST ego-subgraph calls defines imports repository indexing", category="code")
        for i in range(250):
            store.put(f"noise-{i}", f"synthetic principle invariant record number {i} alpha beta", category="misc")

        t0 = time.perf_counter()
        hits = store.query("BitNet ternary multiplication-free quantization", top_k=3)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert hits and hits[0].key == "bitnet"
        assert hits[0].similarity > hits[1].similarity
        assert elapsed_ms < 50.0


# ---------------------------------------------------------------------------
# 4. Mode B Fault-Tolerant Pipeline Parallelism across Owned Nodes
# ---------------------------------------------------------------------------


def test_ternary_pipeline_mesh_equivalence_and_node_drop_rebalance():
    net = TernarySparseNet.build([48, 64, 64, 48, 16], seed=99)  # 4 layers
    hub_id = Identity.generate()
    n1 = PipelineStageNode("mac-studio", Identity.generate())
    n2 = PipelineStageNode("win-desktop", Identity.generate())
    n3 = PipelineStageNode("idle-linux", Identity.generate())

    mesh = TernaryPipelineMesh(net, hub_id, [n1, n2, n3])
    x = np.random.default_rng(3).normal(0.0, 1.0, size=(48,)).astype(np.float32)
    y_mono = net.forward(x)

    # Full-precision inter-stage check proves exact structural equivalence
    rep_exact = mesh.forward(x, quantize_interstage=False)
    assert rep_exact.rebalanced is False
    assert np.allclose(rep_exact.output, y_mono, atol=1e-5)
    assert len(rep_exact.packets) == 3
    assert all(mesh.verify_packet(pkt) for pkt in rep_exact.packets)

    # 8-bit block-quantized inter-stage transmission remains tightly accurate (cosine > 0.995)
    rep_q = mesh.forward(x, quantize_interstage=True)
    cos = float(np.dot(rep_q.output, y_mono) / (np.linalg.norm(rep_q.output) * np.linalg.norm(y_mono) + 1e-8))
    assert cos > 0.995

    # Mid-flight single-node drop triggers automatic hot layer rebalance and succeeds!
    n2_drop = PipelineStageNode("win-flaky", Identity.generate(), fail_once=True)
    n1_ok = PipelineStageNode("mac-ok", Identity.generate())
    n3_ok = PipelineStageNode("linux-ok", Identity.generate())
    mesh_fault = TernaryPipelineMesh(net, hub_id, [n1_ok, n2_drop, n3_ok])
    rep_fault = mesh_fault.forward(x, quantize_interstage=False)

    assert rep_fault.rebalanced is True
    assert "win-flaky" in rep_fault.dropped_nodes
    assert np.allclose(rep_fault.output, y_mono, atol=1e-5)


# ---------------------------------------------------------------------------
# 5. Verification-Driven Repository Code Builder Loop (Real AST + pytest)
# ---------------------------------------------------------------------------


def test_verification_code_builder_revises_from_pytest_feedback_and_passes(tmp_path):
    """Real multi-file temp repo: Round 1 fails pytest -> structured feedback -> Round 2 passes!"""
    (tmp_path / "calc.py").write_text(
        "def safe_divide(a: float, b: float) -> float:\n"
        "    return a / b\n",
        encoding="utf-8",
    )
    (tmp_path / "service.py").write_text(
        "from calc import safe_divide\n\n"
        "def ratio(x: float, y: float) -> float:\n"
        "    return safe_divide(x, y)\n",
        encoding="utf-8",
    )
    (tmp_path / "test_calc.py").write_text(
        "from service import ratio\n\n"
        "def test_normal_ratio():\n"
        "    assert ratio(10, 2) == 5.0\n\n"
        "def test_zero_denominator_returns_zero():\n"
        "    assert ratio(10, 0) == 0.0\n",
        encoding="utf-8",
    )

    builder = VerificationCodeBuilder(tmp_path)
    stats = builder.index_repo()
    assert stats["files_indexed"] == 3

    def proposer(task, ego, feedback):
        # Round 1: tries a broken patch (returns -1.0 on zero) -> pytest fails -> rolls back
        if not feedback:
            return [
                CodePatchProposal(
                    proposal_id="round1-wrong-fallback",
                    rationale="guard divide by zero with -1.0",
                    patches=(
                        FilePatch(
                            rel_path="calc.py",
                            new_content=(
                                "def safe_divide(a: float, b: float) -> float:\n"
                                "    if b == 0:\n"
                                "        return -1.0\n"
                                "    return a / b\n"
                            ),
                        ),
                    ),
                )
            ]
        # Round 2: inspects failing test feedback and emits the exact fix!
        assert any("test_zero_denominator_returns_zero" in t for fb in feedback for t in fb.failing_tests)
        return [
            CodePatchProposal(
                proposal_id="round2-zero-fix",
                rationale="return 0.0 when denominator is zero per pytest feedback",
                patches=(
                    FilePatch(
                        rel_path="calc.py",
                        new_content=(
                            "def safe_divide(a: float, b: float) -> float:\n"
                            "    if b == 0:\n"
                            "        return 0.0\n"
                            "    return a / b\n"
                        ),
                    ),
                ),
            )
        ]

    res = builder.build_and_verify(
        "fix safe_divide zero division",
        symbol_query="safe_divide",
        proposer=proposer,
        pytest_args=("test_calc.py",),
        max_rounds=3,
    )

    assert res.succeeded is True
    assert res.rounds_used == 2
    assert res.accepted_proposal_id == "round2-zero-fix"
    assert "calc.py" in res.ego_files
    assert res.feedback_history[0].stage == "pytest"
    assert res.feedback_history[0].passed is False
    assert res.feedback_history[1].stage == "passed"
    assert res.feedback_history[1].passed is True
    assert "return 0.0" in (tmp_path / "calc.py").read_text(encoding="utf-8")


def test_verification_code_builder_blocks_path_traversal_and_rolls_back_on_syntax_error(tmp_path):
    orig = "def greet() -> str:\n    return 'ok'\n"
    (tmp_path / "mod.py").write_text(orig, encoding="utf-8")
    builder = VerificationCodeBuilder(tmp_path)

    def bad_proposer(_task, _ego, _fb):
        return [
            CodePatchProposal(
                proposal_id="escape-attempt",
                rationale="attempt path traversal",
                patches=(FilePatch(rel_path="../evil.py", new_content="x = 1\n"),),
                priority_hint=10.0,
            ),
            CodePatchProposal(
                proposal_id="syntax-break",
                rationale="broken python syntax",
                patches=(FilePatch(rel_path="mod.py", new_content="def greet(:\n"),),
                priority_hint=5.0,
            ),
        ]

    res = builder.build_and_verify(
        "update greet",
        symbol_query="greet",
        proposer=bad_proposer,
        max_rounds=1,
        run_tests=False,
    )
    assert res.succeeded is False
    assert res.feedback_history[0].stage == "safety"
    assert "path_traversal_blocked" in res.feedback_history[0].message
    assert res.feedback_history[1].stage == "syntax"
    # Atomic rollback leaves original file completely intact!
    assert (tmp_path / "mod.py").read_text(encoding="utf-8") == orig
