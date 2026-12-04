"""Phase D & Phase E tests: Offline High-Density ETL, 1.58-Bit STE QAT Training,
SDT158 v2 Export + SHA-256 Manifest + Offline Code Benchmark, and Absolute Zero
Verifiable Self-Play (AZR) with Multi-Node Idle Failover & Regression Rollback.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from secdogie_citadel.cortex.corpus import (
    CAT_CODE_QUADRUPLE,
    CAT_DENSE_APHORISM,
    CAT_FIRST_PRINCIPLES,
    CAT_FORMAL_MATH,
    CorpusGate,
)
from secdogie_citadel.mind.distributed_vte import LINK_LAN, LINK_WEBRTC_P2P, OwnedNodePeer
from secdogie_citadel.mind.working_memory import TRACE_BYTES
from secdogie_identity import Identity
from secdogie_training import (
    IdleAZRScheduler,
    SteConfig,
    StePeerTrainer,
    export_checkpoint_v2,
    run_high_density_etl,
    run_offline_code_benchmark,
    verify_export_manifest,
)
from secdogie_training.azr_self_play import proposer_learnability_reward

# ---------------------------------------------------------------------------
# 1. Phase D.1: High-Density Public Corpus ETL + CodeGraph Repo Quadruples
# ---------------------------------------------------------------------------


def test_high_density_etl_ingests_four_sources_and_rejects_chitchat(tmp_path):
    # Create a miniature Python repo so CodeGraph extracts cross-file AST quadruples
    repo = tmp_path / "mini_repo"
    repo.mkdir()
    (repo / "math_ops.py").write_text(
        'def clamp(x: int, lo: int, hi: int) -> int:\n'
        '    """Clamp integer x into closed interval [lo, hi]."""\n'
        '    return max(lo, min(hi, x))\n',
        encoding="utf-8",
    )
    (repo / "test_math_ops.py").write_text(
        "from math_ops import clamp\n\n"
        "def test_clamp_bounds():\n"
        "    assert clamp(-3, 0, 5) == 0\n"
        "    assert clamp(9, 0, 5) == 5\n",
        encoding="utf-8",
    )

    streams = {
        "open_code_reasoning_2": [
            {
                "id": "ocr-good",
                "pass_rate": 0.92,
                "problem": "Compute greatest common divisor using Euclidean algorithm.",
                "code": "def gcd(a: int, b: int) -> int:\n    while b:\n        a, b = b, a % b\n    return abs(a)\n",
                "assertions": "assert gcd(48, 18) == 6\nassert gcd(0, 7) == 7\n",
            },
            {
                "id": "ocr-low-pass",
                "pass_rate": 0.10,  # MUST be rejected by min_pass_rate
                "problem": "low quality sample",
                "code": "def bad():\n    return 1\n",
                "assertions": "assert bad() == 1\n",
            },
        ],
        "numina_math_lean": [
            {
                "id": "lean-1",
                "formal_statement": "theorem add_comm (a b : Nat) : a + b = b + a",
                "formal_proof": "by induction a with | zero => simp | succ n ih => simp [Nat.succ_add, ih]",
            },
        ],
        "textbook_reasoning": [
            {
                "title": "Shannon Source Coding Bound",
                "question": "What is the minimal average code length per symbol for discrete source X?",
                "answer": "Average bits per symbol L >= H(X) = -sum p(x) log2 p(x) for any uniquely decodable prefix code.",
            },
            {
                "title": "chitchat-noise",
                "content": "User: hi how are you\nAssistant: great thanks haha",
            },
        ],
        "dense_aphorisms": [
            {"title": "王维", "content": "行到水穷处，坐看云起时。", "language": "zh"},
        ],
    }

    out_dir = tmp_path / "etl_out"
    report = run_high_density_etl(
        output_dir=out_dir,
        source_streams=streams,
        repo_roots=[repo],
        include_seeds=True,
    )
    assert report.admitted >= 12
    assert report.rejected >= 2  # low pass_rate + chitchat rejected!
    assert report.by_category[CAT_CODE_QUADRUPLE] >= 4
    assert report.by_category[CAT_FORMAL_MATH] >= 4
    assert report.by_category[CAT_FIRST_PRINCIPLES] >= 3
    assert report.by_category[CAT_DENSE_APHORISM] >= 3
    assert len(report.sha256) == 64

    manifest = json.loads((out_dir / "corpus_manifest.json").read_text(encoding="utf-8"))
    assert "open_code_reasoning_2" in manifest["datasets_supported"]
    assert "numina_math_lean" in manifest["datasets_supported"]


# ---------------------------------------------------------------------------
# 2. Phase D.2 & D.3: 1.58-Bit STE QAT Training + SDT158 v2 Export + CodeBench
# ---------------------------------------------------------------------------


def test_ste_qat_training_sdt158_v2_export_and_offline_code_benchmark(tmp_path):
    etl_dir = tmp_path / "etl"
    etl_report = run_high_density_etl(output_dir=etl_dir, include_seeds=True)
    gate = CorpusGate.load_jsonl(etl_report.output_jsonl)

    trainer = StePeerTrainer(
        SteConfig(
            in_dim=64,
            hidden_dims=(128, 64),
            out_dim=4,
            epochs=24,
            lr=0.14,
            peer_subkeys=16,
            peer_top_k=8,
            seed=158,
        )
    )
    ckpt = trainer.train_corpus(gate.entries)
    try:
        # Loss decreases, weights stay strictly ternary {-1, 0, +1}, PEER experts profile hits
        assert ckpt.metrics.final_loss < ckpt.metrics.initial_loss
        assert ckpt.metrics.train_accuracy >= 0.75
        assert ckpt.metrics.peer_active_experts_seen > 0
        for ly in ckpt.backbone.layers:
            assert set(np.unique(ly.weights_ternary)).issubset({-1, 0, 1})

        # Export SDT158 v2 + PowerInfer NVMe slab + SHA-256 manifest
        export_dir = tmp_path / "release_ckpt"
        manifest = export_checkpoint_v2(ckpt, export_dir)
        assert manifest.lossless_verified is True
        assert manifest.backbone_compression_vs_fp16 >= 8.0
        assert manifest.hot_experts >= 1 and manifest.cold_experts >= 1
        assert verify_export_manifest(manifest.manifest_path) is True

        # Tampering with exported checkpoint fails SHA-256 verification fail-closed
        (export_dir / manifest.backbone_file).write_bytes(b"tampered")
        assert verify_export_manifest(manifest.manifest_path) is False

        # Real VerificationCodeBuilder + pytest offline code benchmark
        bench = run_offline_code_benchmark(ckpt.backbone)
        assert bench.tasks_total == 2
        assert bench.tasks_passed == 2
        assert bench.pass_at_1 == 1.0
    finally:
        ckpt.peer_layer.store.close()


# ---------------------------------------------------------------------------
# 3. Phase E: Absolute Zero Verifiable Self-Play + Multi-Node Idle Failover
# ---------------------------------------------------------------------------


def test_azr_self_play_multi_node_failover_macro_precipitation_and_regression_guard():
    # Proposer learnability reward peaks at 0.5 pass rate and zeroes out trivial/impossible tasks
    assert proposer_learnability_reward(0.5) == 1.0
    assert proposer_learnability_reward(0.0) == 0.0
    assert proposer_learnability_reward(1.0) == 0.0
    assert proposer_learnability_reward(0.25) == 0.5

    hub_id = Identity.generate()
    # Two owned peers: peer-flaky drops mid-flight (fail_once=True) -> auto-reassigned to peer-healthy / Hub!
    peer_flaky = OwnedNodePeer("win-flaky", Identity.generate(), link_tier=LINK_LAN, latency_ms=1.0, fail_once=True)
    peer_healthy = OwnedNodePeer("mac-healthy", Identity.generate(), link_tier=LINK_WEBRTC_P2P, latency_ms=8.0)

    scheduler = IdleAZRScheduler(
        hub_identity=hub_id,
        peers=[peer_flaky, peer_healthy],
        exam_gate=lambda _peer: 261.0,  # stable non-regressing dual-exam baseline
    )
    report = scheduler.run_idle_cycle(num_tasks=3)

    assert report.episodes_run == 3
    assert report.episodes_solved == 3
    assert report.solve_rate == 1.0
    assert report.mean_proposer_reward == 1.0  # each task has 1 failing + 1 passing variant -> frontier 0.5
    assert report.macros_precipitated == 3
    assert report.evolution_committed is True
    assert report.rolled_back_on_regression is False
    assert len(report.reassigned_branches) >= 1  # mid-flight node drop recovered transparently!
    assert report.elapsed_ms < 15_000.0

    # Every precipitated AZR macro lives in exact 152-byte ConcreteTrace storage
    assert len(scheduler.trace_store) == 3
    tr = scheduler.trace_store.get("azr:azr-win-1")
    assert tr is not None
    assert len(tr.pack()) == TRACE_BYTES == 152
    assert tr.is_macro_skill is True

    # Anti-regression rollback test: simulate an exam drop -> MUST roll back hot experts atomically!
    calls = {"n": 0}

    def regressing_exam(_peer) -> float:
        calls["n"] += 1
        return 261.0 if calls["n"] == 1 else 255.0

    guard_sched = IdleAZRScheduler(
        hub_identity=hub_id,
        peers=[OwnedNodePeer("mac-ok", Identity.generate(), link_tier=LINK_LAN)],
        exam_gate=regressing_exam,
    )
    guard_report = guard_sched.run_idle_cycle(num_tasks=1)
    assert guard_report.rolled_back_on_regression is True
    assert guard_report.evolution_committed is False
    assert guard_report.world_model_ver == 1  # unchanged on rollback
    assert guard_report.snapshot_path == ""
    assert len(guard_sched.peer_layer.store._hot) == 0  # restored cleanly to pre-cycle empty snapshot!


# ---------------------------------------------------------------------------
# 4. Stage 3 ALI Guards: <= 5% Poetics Ratio Cap & AZR Trust-Region Snapshot
# ---------------------------------------------------------------------------


def test_etl_enforces_five_percent_poetics_cap_order_independently(tmp_path):
    # Provide dense_aphorisms BEFORE non-poetics to prove cap is order-independent
    poetics_batch = [
        {"title": f"poem-{i}", "content": f"山光悦鸟性，潭影空人心，万籁此都寂，但余钟磬音。第{i}章", "language": "zh"}
        for i in range(10)
    ]
    stem_batch = [
        {
            "title": f"invariant-{i}",
            "question": f"State conservation law #{i} in Hamiltonian mechanics.",
            "answer": (
                f"Invariant #{i}: dH/dt = 0 implies phase-space volume Liouville preservation "
                f"with symplectic Jacobian det(J) = 1 across canonical step {i}."
            ),
        }
        for i in range(25)
    ]
    out_dir = tmp_path / "capped_etl"
    report = run_high_density_etl(
        output_dir=out_dir,
        source_streams={"dense_aphorisms": poetics_batch, "textbook_reasoning": stem_batch},
        include_seeds=False,
        max_poetics_ratio=0.05,
        enforce_poetics_cap=True,
    )
    assert report.poetics_ratio <= 0.05
    assert report.by_category.get(CAT_DENSE_APHORISM, 0) == 1  # floor(25 * 0.05 / 0.95) == 1 -> 1/26 = 3.85%
    assert report.poetics_capped >= 1
    manifest = json.loads((out_dir / "corpus_manifest.json").read_text(encoding="utf-8"))
    assert manifest["poetics_ratio"] <= 0.05
    assert manifest["max_poetics_ratio"] == 0.05
    assert manifest["poetics_capped"] == report.poetics_capped


def test_azr_trust_region_clip_and_signed_versioned_snapshot(tmp_path):
    from secdogie_identity import PublicIdentity
    from secdogie_training import TRUST_REGION_CLIP

    hub_id = Identity.generate()
    snap_dir = tmp_path / "azr_snaps"
    scheduler = IdleAZRScheduler(
        hub_identity=hub_id,
        peers=[OwnedNodePeer("edge-1", Identity.generate(), link_tier=LINK_LAN)],
        exam_gate=lambda _peer: 265.0,
        ste_lr=0.95,  # intentionally excessive -> MUST be clamped to TRUST_REGION_CLIP (0.08)
        snapshot_dir=snap_dir,
    )
    report = scheduler.run_idle_cycle(num_tasks=1)
    assert report.evolution_committed is True
    assert report.effective_ste_lr == TRUST_REGION_CLIP
    assert report.world_model_ver == 2
    assert report.snapshot_path != ""

    snap_meta = json.loads((snap_dir / "azr_snapshot_v2.json").read_text(encoding="utf-8"))
    assert snap_meta["format"] == "SDT158v2-AZR-SNAPSHOT"
    assert snap_meta["world_model_ver"] == 2
    assert snap_meta["effective_ste_lr"] == TRUST_REGION_CLIP
    assert (snap_dir / snap_meta["nvme_slab_file"]).exists()

    # Verify Hub Ed25519 signature over snapshot digest
    payload = f"{snap_meta['world_model_ver']}:{snap_meta['nvme_slab_sha256']}:{snap_meta['macros_precipitated']}".encode()
    pub = PublicIdentity.from_did(snap_meta["hub_did"])
    assert pub.verify(payload, bytes.fromhex(snap_meta["hub_signature_hex"])) is True


def test_v21_zero_pixel_a11y_trajectory_etl_strips_screenshots_and_ingests_new_corpora(tmp_path):
    streams = {
        "fineweb_edu": [
            {
                "title": "Noether Invariant",
                "principle": "Continuous differentiable symmetry of action integral",
                "derivation": "Every differentiable symmetry of the action S implies a conserved current d_mu J^mu = 0.",
            }
        ],
        "megamath": [
            {
                "id": "mm-1",
                "axiom": "Group (G, *) with identity e and inverses",
                "operator": "Lagrange coset partition",
                "conclusion": "|H| divides |G| for every finite subgroup H <= G",
            }
        ],
        "agentnet": [
            {
                "id": "an-win-42",
                "screenshot": "data:image/png;base64,SHOULD_NEVER_SURVIVE_ETL",
                "pixels": [255, 0, 128],
                "a11y_before": {"role": "Window", "name": "Editor", "focused": "Button(Save, enabled=true)"},
                "action": {"pattern": "InvokePattern.Invoke", "target": "Button(Save)"},
                "a11y_after": {"role": "Window", "name": "Editor", "status": "Saved", "dirty": False},
            }
        ],
        "passive_shadow_obs": [
            {
                "id": "shadow-1",
                "a11y_before": "Window(IDE, focus=deep_coding, idle_s=0)",
                "action": "UtteranceGate.Defer(dmn_insight, reason=deep_focus)",
                "a11y_after": "Window(IDE, focus=available, flushed_proactive=1)",
            }
        ],
    }
    out_dir = tmp_path / "v21_etl"
    rep = run_high_density_etl(output_dir=out_dir, source_streams=streams, include_seeds=False)
    assert rep.admitted == 4
    raw_jsonl = (out_dir / "high_density_corpus.jsonl").read_text(encoding="utf-8")
    # Strict Red Line R3 check: screenshot/pixel payloads MUST be stripped completely!
    assert "SHOULD_NEVER_SURVIVE_ETL" not in raw_jsonl
    assert "InvokePattern.Invoke" in raw_jsonl
    assert "pixels_stripped:2" in raw_jsonl
    assert "Lagrange coset partition" in raw_jsonl


def test_canonical_basis_committed_artifact_and_determinism(tmp_path: Path) -> None:
    """Committed born/canonical_basis_16k.bin is <= 20 MB, SHA-256 verified, and deterministic."""
    from secdogie_citadel.cortex import load_canonical_basis
    from secdogie_training import build_canonical_basis, verify_weight_manifest

    repo_root = Path(__file__).resolve().parents[2]
    manifest_path = repo_root / "born" / "weight_manifest.json"
    basis_path = repo_root / "born" / "canonical_basis_16k.bin"
    assert manifest_path.exists()
    assert basis_path.exists()

    verified = verify_weight_manifest(manifest_path, repo_root=repo_root)
    assert verified["ok"] is True
    assert verified["num_concepts"] == 256
    assert verified["basis_size_bytes"] <= 20 * 1024 * 1024

    # Same-host repeatability must be 100% bit-exact byte-for-byte
    rebuilt_a = build_canonical_basis(tmp_path / "born_a", seed=16384, kmeans_iters=8)
    rebuilt_b = build_canonical_basis(tmp_path / "born_b", seed=16384, kmeans_iters=8)
    assert rebuilt_a.file_sha256 == rebuilt_b.file_sha256
    assert rebuilt_a.size_bytes == verified["basis_size_bytes"]
    assert rebuilt_a.mean_rvq_cosine >= 0.94

    # Cross-BLAS/CPU invariant: discrete JL projection & 16K bipolar concept basis are bit-identical
    committed = load_canonical_basis(basis_path, expected_sha256=verified["basis_sha256"])
    rebuilt = load_canonical_basis(rebuilt_a.basis_path, expected_sha256=rebuilt_a.file_sha256)
    assert np.array_equal(committed.proj_slots, rebuilt.proj_slots)
    assert np.array_equal(committed.proj_signs, rebuilt.proj_signs)
    assert np.array_equal(committed.concept_vectors_packed, rebuilt.concept_vectors_packed)
    assert committed.concepts == rebuilt.concepts
    assert committed.codebooks.shape == rebuilt.codebooks.shape


def test_one_pass_ingest_streams_repo_ast_and_zero_pixel_a11y(tmp_path: Path) -> None:
    """Single-pass ingestion (epochs==1) strips pixels, verifies mmap shard, and enters CORTICAL_TRAINED."""
    from secdogie_citadel.cortex import AnchorEncodingMode, MmapMemoryShard
    from secdogie_training import run_one_pass_ingest

    repo_root = Path(__file__).resolve().parents[2]
    basis_path = repo_root / "born" / "canonical_basis_16k.bin"
    out_dir = tmp_path / "one_pass_out"

    a11y_stream = [
        {
            "goal": "save_active_document",
            "screenshot": "data:image/png;base64,FORBIDDEN_PIXEL_BLOB_999",
            "frame_rgb": [12, 34, 56],
            "a11y_before": "Window(Editor) > Button(Save, enabled=true)",
            "action": "Invoke(Button(Save))",
            "a11y_after": "Window(Editor) > StatusBar(Saved)",
        }
    ]
    rep, quantizer = run_one_pass_ingest(
        basis_path=basis_path,
        output_dir=out_dir,
        shard_name="test_shard_00",
        repo_root=repo_root / "identity",
        max_repo_entries=24,
        include_seed_corpus=True,
        include_canonical_concepts=True,
        a11y_trajectories=a11y_stream,
        num_subkeys=128,
    )
    assert rep.epochs_used == 1
    assert rep.encoding_mode == AnchorEncodingMode.CORTICAL_TRAINED.value
    assert quantizer.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED
    assert rep.records_written >= 256 + 1
    assert rep.a11y_written == 1
    assert rep.pixel_fields_stripped == 2
    assert rep.slab_bytes % 30 == 0 and rep.slab_bytes > 0

    # Strict Red Line R3: no forbidden pixel blob survives into any output artifact
    for artifact in out_dir.iterdir():
        raw_bytes = artifact.read_bytes()
        assert b"FORBIDDEN_PIXEL_BLOB_999" not in raw_bytes

    # Re-open exported SDMEM001 shard via read-only mmap with SHA-256 verification
    shard = MmapMemoryShard(rep.shard_path, expected_sha256=rep.shard_sha256)
    try:
        expected_key = (
            "save_active_document first_principles "
            "goal=save_active_document | before=Window(Editor) > Button(Save, enabled=true) "
            "-> action=Invoke(Button(Save)) -> after=Window(Editor) > StatusBar(Saved)"
        )
        q_res = shard.query_text(expected_key, top_k=5, probe_k=8)
        assert q_res.hits
        assert any("save_active_document" in h.concept_id for h in q_res.hits)
        assert q_res.scan_fraction < 0.02
    finally:
        shard.close()



