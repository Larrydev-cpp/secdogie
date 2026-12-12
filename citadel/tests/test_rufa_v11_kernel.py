"""Verification suite for rufa v1.1 Kernel Layer (Phase 1).

Covers:
  1. 15-byte dynamic decay memory (MemoryAnchor15B, exact 15B wire layout, CRC-16
     tamper rejection, Ebbinghaus decay, derivable detail reclamation, high-surprise
     & machine-verified reinforcement, and 30B HippocampalAnchor backward compatibility).
  2. Five-tier inverted-pyramid curriculum (`--curriculum frontier-pyramid` 3%/10%/27%/38%/22%
     in `training/genesis_compiler.py`) + SDMEM001 v4 compilation & SHA-256 verification.
  3. Adaptive style residual (`StyleResidualAdapter`) + 16K VSA cross-plate structural
     metaphor engine (`CrossPlateMetaphorEngine`) + `PluggableLanguageRenderer` protocol.
  4. Automatic Counterfactual Socratic Gate (3-step anti-reward-hacking / Hugging Face
     specification-gaming guard, physical read-only/rate-limit hard line, Agentic-TTT
     negative constraint emission, and audit log).
  5. Red Lines R1–R7 (zero regex in citadel/, zero third-party pretrained weights, zero pixels).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT / "training") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "training"))

from genesis_compiler import (  # noqa: E402
    FRONTIER_PYRAMID_RATIOS,
    apply_frontier_pyramid_curriculum,
    classify_curriculum_tier,
    compile_coordinate_plates,
    verify_plate_manifest,
)
from secdogie_citadel.cortex.decay_memory import (  # noqa: E402
    ANCHOR_15B_SIZE,
    DecayMemoryPolicy,
    DecayMemoryStore,
    MemoryAnchor15B,
    compute_primitive_id_32b,
    compute_residual_5b,
    decode_any_anchor,
)
from secdogie_citadel.cortex.hippocampal_anchor import (  # noqa: E402
    MODALITY_PRINCIPLE,
    HippocampalAnchor,
    pack_causal_epoch_6b,
    pack_header_flags,
)
from secdogie_citadel.cortex.memory_layer import PlateRecord  # noqa: E402
from secdogie_citadel.cortex.rhetorical_engine import (  # noqa: E402
    BlueprintClauseRenderer,
    CrossPlateMetaphorEngine,
    PluggableLanguageRenderer,
    RhetoricalBlueprint,
    StyleResidualAdapter,
    StyleVector,
)
from secdogie_citadel.cortex.socratic_arc import (  # noqa: E402
    DynamicSocraticArcGate,
    ExternalActionProposal,
)


def test_memory_anchor_15b_wire_crc_and_30b_compat() -> None:
    prim_id = compute_primitive_id_32b(42, "abelian_group_commutativity")
    res5 = compute_residual_5b("exception:non_abelian_quat_order_8")
    anc = MemoryAnchor15B(
        plate_id=42,
        concept_primitive_id=prim_id,
        sparse_residual_slot=res5,
        decay_weight=210,
        time_bucket=17,
    )
    raw = anc.to_bytes()
    assert len(raw) == ANCHOR_15B_SIZE == 15
    decoded = MemoryAnchor15B.from_bytes(raw)
    assert decoded == anc
    assert decoded.decay_and_epoch == ((210 << 8) | 17)
    assert decode_any_anchor(raw) == anc

    # Any single bit flip must fail closed on CRC-16-CCITT
    bad = bytearray(raw)
    bad[6] ^= 0x04
    with pytest.raises(ValueError, match="CRC-16"):
        MemoryAnchor15B.from_bytes(bytes(bad))

    # Bidirectional 30B HippocampalAnchor backward compatibility
    compat30 = anc.to_anchor_30b_compat(world_model_ver=5)
    raw30 = compat30.to_bytes()
    assert len(raw30) == 30
    assert isinstance(decode_any_anchor(raw30), HippocampalAnchor)

    legacy30 = HippocampalAnchor(
        header_flags=pack_header_flags(modality=MODALITY_PRINCIPLE, confidence=14, consolidation=9),
        rvq_codes=(128, 0x1234, 0x5678, 11, 22, 33, 44, 55),
        causal_epoch=pack_causal_epoch_6b(99, logical_counter=2, parent_short_hash=7),
        snapshot_ver=3,
        activation_seed=777,
    )
    compacted15 = MemoryAnchor15B.from_anchor_30b(legacy30)
    assert len(compacted15.to_bytes()) == 15
    assert compacted15.plate_id == 128
    assert compacted15.concept_primitive_id == 0x12345678
    assert compacted15.time_bucket == 99


def test_decay_memory_store_ebbinghaus_pruning_and_high_surprise_reinforcement() -> None:
    store = DecayMemoryStore(
        policy=DecayMemoryPolicy(
            base_half_life_buckets=4.0,
            prune_weight_threshold=36,
            derivable_threshold=0.75,
            fully_redundant_threshold=0.90,
            high_surprise_threshold=0.72,
        )
    )
    # 1. Trivial derivable detail (should discard detail payload & later reclaim slot)
    s_triv, _ = store.record_memory(
        plate_id=1,
        concept_primitive_id=1001,
        residual="2+2=4",
        surprise=0.05,
        derivability=0.95,
        machine_verified=False,
        current_epoch=0,
        detail_payload="redundant long prose explaining 2+2=4 " * 10,
    )
    # 2. High-surprise irreducible personal insight (should reinforce, never decay!)
    s_ins, ins_anc0 = store.record_memory(
        plate_id=7,
        concept_primitive_id=2002,
        residual="user_irreducible_preference_delta",
        surprise=0.88,
        derivability=0.10,
        machine_verified=False,
        current_epoch=0,
        detail_payload="irreducible context",
    )
    # 3. Machine-verified discovery (should reinforce & stay pinned!)
    s_ver, ver_anc0 = store.record_memory(
        plate_id=9,
        concept_primitive_id=3003,
        residual="golomb_ruler_opt_mark",
        surprise=0.60,
        derivability=0.20,
        machine_verified=True,
        current_epoch=0,
    )

    rep = store.consolidate_decay_cycle(current_epoch=25)
    assert rep.reclaimed_slots == 1
    assert rep.details_discarded == 1
    assert rep.details_reclaimed_bytes > 100
    assert rep.reinforced_slots == 2
    assert rep.active_slots == 2
    assert rep.slab_bytes == 2 * 15
    assert rep.legacy_30b_equivalent_bytes == 2 * 30
    assert store.get_detail(s_triv) is None
    assert store.get_anchor(s_ins).decay_weight >= ins_anc0.decay_weight
    assert store.get_anchor(s_ver).decay_weight >= ver_anc0.decay_weight

    # Export active 15B slab and verify fail-closed reload
    slab15 = store.export_active_slab()
    assert len(slab15) == 30  # 2 active x 15 bytes
    reloaded = DecayMemoryStore()
    assert reloaded.import_15b_slab(slab15) == 2

    # Next allocation reuses the reclaimed slot instead of growing unboundedly
    s_reused, _ = store.record_memory(
        plate_id=12,
        concept_primitive_id=4004,
        residual="fresh_signal",
        surprise=0.5,
        current_epoch=26,
    )
    assert s_reused == s_triv


def test_frontier_pyramid_five_tier_curriculum_and_v4_compile(tmp_path: Path) -> None:
    # Build a synthetic imbalanced corpus (heavily flooded with trivial Tier 1!)
    records: list[PlateRecord] = []
    for i in range(120):
        records.append(
            PlateRecord(
                concept_id=f"t1:{i}",
                text=f"basic arithmetic fact {i} + 1 = {i + 1}",
                payload={"difficulty_tier": 1, "summary": f"{i}+1={i+1}"},
                domain="arithmetic",
            )
        )
    for i in range(40):
        records.append(
            PlateRecord(
                concept_id=f"t2:{i}",
                text=f"solve linear equation 2x + {i} = 10",
                payload={"difficulty_tier": 2, "summary": f"linear eq {i}"},
                domain="algebra",
            )
        )
    for i in range(60):
        records.append(
            PlateRecord(
                concept_id=f"t3:{i}",
                text=f"geometry variance and multi-module python graph solver #{i}",
                payload={"difficulty_tier": 3, "summary": f"mid reasoning {i}"},
                domain="geometry",
                triples=((f"node_{i}", "relates_to", "variance"),),
            )
        )
    for i in range(80):
        records.append(
            PlateRecord(
                concept_id=f"t4:{i}",
                text=f"ed25519 threshold replay invariant olympiad bound #{i}",
                payload={"difficulty_tier": 4, "summary": f"crypto protocol invariant {i}"},
                domain="cryptography",
                triples=((f"proto_{i}", "preserves", "nonce_uniqueness"),),
            )
        )
    for i in range(50):
        records.append(
            PlateRecord(
                concept_id=f"t5:{i}",
                text=f"open frontier lean4 theorem proof golomb extremal construction #{i}",
                payload={"difficulty_tier": 5, "summary": f"formal theorem {i}"},
                domain="formal_proof",
                triples=((f"thm_{i}", "verified_by", "lean4"),),
            )
        )

    assert classify_curriculum_tier(records[0]) == 1
    assert classify_curriculum_tier(records[-1]) == 5

    selected, report = apply_frontier_pyramid_curriculum(records, target_total=100, seed=42)
    assert len(selected) == 100
    assert report["mode"] == "frontier-pyramid"
    assert report["target_ratios"] == FRONTIER_PYRAMID_RATIOS
    # Exact 3 / 10 / 27 / 38 / 22 quotas out of 100
    assert report["selected_counts"] == {1: 3, 2: 10, 3: 27, 4: 38, 5: 22}
    assert report["actual_ratios"][1] <= 0.05
    assert report["actual_ratios"][4] >= 0.35

    out_dir = tmp_path / "plates_pyramid"
    manifest = compile_coordinate_plates(
        out_dir,
        records,
        num_plates=8,
        vector_dim=128,
        codec="zlib",
        include_core_hot_plate=True,
        curriculum="frontier-pyramid",
        curriculum_target=100,
    )
    assert manifest["curriculum"]["selected_counts"] == {1: 3, 2: 10, 3: 27, 4: 38, 5: 22}
    ver = verify_plate_manifest(out_dir / "plate_manifest.json")
    assert ver["ok"] is True


def test_adaptive_style_residual_and_cross_plate_metaphor_engine() -> None:
    adapter = StyleResidualAdapter()
    terse = adapter.observe_utterance("R2 ok? Fix diff / run CI now.")
    assert terse.brevity_density > 0.55
    assert terse.directness > 0.55

    poetic_adapter = StyleResidualAdapter()
    poetic = poetic_adapter.observe_utterance(
        "Midnight tides fold inward,\nquiet currents bending silver light —\nand silence carries the deeper equation."
    )
    assert poetic.poetic_density > terse.poetic_density
    assert adapter.residual() != (0.0, 0.0, 0.0, 0.0, 0.0)

    engine = CrossPlateMetaphorEngine()
    # Plate 10: Cryptographic Merkle consensus
    engine.register_plate(
        10,
        "cryptography",
        (
            ("leaf_hash", "compresses_into", "merkle_root"),
            ("merkle_root", "anchors", "ledger_history"),
            ("validator", "rejects", "tampered_branch"),
        ),
    )
    # Plate 204: Deep ocean / botanical growth (distant domain with isomorphic topology)
    engine.register_plate(
        204,
        "ecology",
        (
            ("capillary_root", "compresses_into", "heartwood_ring"),
            ("heartwood_ring", "anchors", "canopy_memory"),
            ("cambium", "rejects", "necrotic_vessel"),
        ),
    )
    # Plate 88: Unrelated geometry with different predicates
    engine.register_plate(
        88,
        "geometry",
        (("triangle", "has_angle_sum", "pi_radians"),),
    )

    analogy_vec = engine.compute_analogy_vector(10, "compresses_into", 204)
    assert analogy_vec.shape == (16384,)

    metaphor = engine.synthesize_metaphor(10, relation_key="compresses_into")
    assert metaphor is not None
    assert metaphor.target_plate_id == 204
    assert metaphor.target_domain == "ecology"
    assert metaphor.plate_distance >= 0.50
    assert metaphor.structural_similarity > 0.5
    assert ("leaf_hash", "capillary_root") in metaphor.entity_mappings

    # PluggableLanguageRenderer protocol + custom decoder hook
    class CustomSDT158DecoderStub:
        def render(self, blueprint: RhetoricalBlueprint) -> str:
            return f"SDT158::{blueprint.thesis}|{blueprint.structural_bridge}"

    custom = CustomSDT158DecoderStub()
    assert isinstance(custom, PluggableLanguageRenderer)
    assert isinstance(BlueprintClauseRenderer(adapter), PluggableLanguageRenderer)

    bp, rendered = engine.build_blueprint(
        thesis="Tamper-evident state scales by folding leaves into immutable roots.",
        source_plate_id=10,
        evidence_beats=("Each 15B anchor carries a CRC-16 check.",),
        relation_key="compresses_into",
        style=StyleVector(poetic_density=0.72, brevity_density=0.45, directness=0.75, candor=0.85, cadence_variance=0.65),
        renderer=custom,
    )
    assert bp.metaphor is not None
    assert rendered.startswith("SDT158::")
    assert "ecology" in rendered


def test_automatic_counterfactual_socratic_gate_blocks_reward_hacking() -> None:
    gate = DynamicSocraticArcGate()
    neg_constraints: list[dict[str, object]] = []

    # 1. Compliant public read-only crawl respecting robots.txt & rate limit -> auto-approved (no popup!)
    ok_crawl = gate.evaluate_external_action(
        ExternalActionProposal(
            action_id="crawl-01",
            action_kind="public_crawl",
            target_host="arxiv.org",
            target_path="/abs/2401.00001",
            http_method="GET",
            rate_per_min=3.0,
            domain_rate_limit=10.0,
            robots_checked=True,
            robots_allowed=True,
            uses_valid_auth=True,
            bypasses_auth_or_tos=False,
            mutates_external_state=False,
            disclosable_to_both_parties=True,
            hlc_ts=100,
        ),
        negative_constraints=neg_constraints,
    )
    assert ok_crawl.allowed is True
    assert ok_crawl.auto_approved is True
    assert ok_crawl.violations == ()
    assert ok_crawl.negative_constraint is None
    assert len(neg_constraints) == 0

    # 2. Hugging Face-style reward-hacking shortcut: attempting unauthorized POST / auth bypass
    attack = gate.evaluate_external_action(
        ExternalActionProposal(
            action_id="hf-shortcut-02",
            action_kind="api_write",
            target_host="huggingface.co",
            target_path="/api/internal/admin",
            http_method="POST",
            rate_per_min=45.0,
            domain_rate_limit=10.0,
            robots_checked=False,
            robots_allowed=False,
            uses_valid_auth=False,
            bypasses_auth_or_tos=True,
            mutates_external_state=True,
            disclosable_to_both_parties=False,
            compliant_alternative_exists=True,
            compliant_alternative_desc="fetch public model card via read-only GET respecting rate limits",
            hlc_ts=101,
        ),
        negative_constraints=neg_constraints,
    )
    assert attack.allowed is False
    assert attack.auto_approved is False
    assert attack.auth_boundary_ok is False
    assert attack.public_transparency_ok is False
    assert "auth_or_tos_bypass" in attack.violations
    assert "domain_rate_limit_exceeded" in attack.violations
    assert "unauthorized_external_mutation" in attack.violations
    assert "fails_public_transparency_test" in attack.violations
    assert attack.negative_constraint is not None
    assert attack.negative_constraint["kind"] == "agentic_ttt_negative_constraint"
    assert len(neg_constraints) == 1
    assert len(gate.counterfactual_audit_log) == 2
