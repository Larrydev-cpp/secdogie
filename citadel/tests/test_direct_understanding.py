"""Stage 2 v2.1 tests: Trinity of Direct Understanding (JEPA Latent Predictor,
16,384-dim VSA One-Shot Structural Binder, Predictive Coding Free-Energy Inverter)
and Honest AnchorEncodingMode Boundary (BOOTSTRAP_PROJECTION vs CORTICAL_TRAINED).
"""
from __future__ import annotations

import numpy as np
import pytest
from secdogie_citadel.cortex import (
    DIRECT_VSA_DIM,
    AnchorEncodingMode,
    HippocampalAnchorStore,
    JepaLatentPredictor,
    PredictiveCodingInverter,
    RVQ16KQuantizer,
    VsaOneShotBinder,
)


def test_jepa_latent_predictor_reduces_causal_error_in_abstract_concept_space():
    jepa = JepaLatentPredictor(latent_dim=128, seed=2026)
    state = jepa.encode_abstract("hamiltonian phase space canonical coordinates")
    op = jepa.encode_abstract("symplectic time evolution operator")
    outcome = jepa.encode_abstract("liouville volume preservation invariant det_j_1")

    before = jepa.predict_next(state, op, target_latent=outcome)
    err = before.prediction_error
    for _ in range(12):
        err = jepa.consolidate_causal_pair(state, op, outcome, lr=0.10)
    assert err < before.prediction_error * 0.25


def test_vsa_16k_one_shot_structural_binding_and_relation_unbinding():
    binder = VsaOneShotBinder(dim=DIRECT_VSA_DIM)
    assert binder.dim == 16384

    # Register distractors + true target symbols
    for sym in ("conservation_of_energy", "entropy_increase", "noether_symmetry", "time_translation", "momentum_conservation", "space_translation"):
        binder.register_symbol(sym)

    # Bind ONCE: Premise (time_translation) ⊗ Operator (noether_symmetry) ⊗ Conclusion (conservation_of_energy)
    binder.bind_law("noether-time", "time_translation", "noether_symmetry", "conservation_of_energy")

    # Resolve in ONE algebraic step (zero gradient training!) with ~1.0 exact cosine match
    hits = binder.unbind_conclusion("noether-time", "time_translation", "noether_symmetry", top_k=2)
    assert hits[0].symbol == "conservation_of_energy"
    assert hits[0].similarity > 0.99
    assert hits[0].similarity - hits[1].similarity > 0.85

    # Superposed relational memory resolves multiple mappings in one algebraic step
    binder.bind_relation_pair("noether_map", "time_translation", "conservation_of_energy")
    binder.bind_relation_pair("noether_map", "space_translation", "momentum_conservation")
    q1 = binder.query_relation("noether_map", "time_translation")
    q2 = binder.query_relation("noether_map", "space_translation")
    assert q1[0].symbol == "conservation_of_energy" and q1[0].similarity > 0.65
    assert q2[0].symbol == "momentum_conservation" and q2[0].similarity > 0.65


def test_predictive_coding_inverter_early_stops_and_computes_surprise_for_proactive_trigger():
    pc = PredictiveCodingInverter(obs_dim=64, latent_dim=64, tol=0.06, surprise_threshold=0.55)
    rng = np.random.default_rng(77)
    true_mu = rng.standard_normal(64).astype(np.float32)
    obs = pc._g @ true_mu  # noqa: SLF001

    res = pc.infer(obs, max_steps=40, step_size=0.25)
    assert res.converged is True
    assert res.final_error < 0.06
    assert res.final_error < res.initial_error * 0.1
    assert res.surprise_score >= 0.55
    assert res.should_trigger_proactive is True

    # Already-understood observation (prior == inferred_state) stops in 0 steps with ~0 surprise!
    res_known = pc.infer(obs, prior_state=res.inferred_state, max_steps=40)
    assert res_known.steps_taken == 0
    assert res_known.converged is True
    assert res_known.should_trigger_proactive is False


def test_anchor_encoding_mode_honest_bootstrap_vs_cortical_trained_boundary():
    q = RVQ16KQuantizer(codebook_size=64, seed=16384)
    store = HippocampalAnchorStore(quantizer=q)
    assert q.encoding_mode is AnchorEncodingMode.BOOTSTRAP_PROJECTION
    assert store.encoding_mode is AnchorEncodingMode.BOOTSTRAP_PROJECTION

    # Cannot enter CORTICAL_TRAINED without a valid checkpoint SHA-256 and exact shape
    with pytest.raises(ValueError):
        q.load_trained_codebooks(q._codebooks, checkpoint_sha256="")  # noqa: SLF001

    q.load_trained_codebooks(q._codebooks, checkpoint_sha256="a" * 64)  # noqa: SLF001
    assert q.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED
    assert store.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED
