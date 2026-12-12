"""PR-1 Acceptance Tests: Epistemic Provenance & Fail-Closed Write Barrier.

Verifies:
1. ``HippocampalAnchor`` keeps strict 30 B binary wire length & CRC-16-CCITT compatibility.
2. ``HippocampalAnchor.encode()`` & ``StreamingShardWriter.write()`` accept ONLY
   ``EpistemicOrigin.LOCAL_VERIFIED`` paired with a cryptographically valid
   ``VerifierAttestation``; non-verified origins, missing attestations, forged/tampered
   MACs, wrong keys, and mismatched ``claim_id`` values raise ``EpistemicViolationError``
   100% of the time with zero partial writes.
3. ``mupc_ttt.py`` (``MuPCLayer``, ``MuPCNetwork``, ``AgenticTTTEngine``) and
   ``plasticity.py`` (``eprop``, ``Adam.step``) forbid ``INTERNAL_SIM``,
   ``EXTERNAL_WEB``, and ``QUARANTINED`` from mutating fast or synaptic weights
   (strictly 0.0 L2 weight delta).
4. ``verifier_loop.py`` local deterministic hard verifiers (AST, sandboxed CLI exit code,
   and zero-pixel ``ShadowSemanticTree`` assertions) issue authentic attestations on pass
   and fail closed on violation.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest
from secdogie_citadel.cortex import verifier_loop
from secdogie_citadel.cortex.hippocampal_anchor import (
    ANCHOR_SIZE_BYTES,
    HippocampalAnchor,
    HippocampalAnchorStore,
    pack_causal_epoch_6b,
    pack_header_flags,
)
from secdogie_citadel.cortex.memory_layer import MmapMemoryShard, StreamingShardWriter
from secdogie_citadel.cortex.mupc_ttt import AgenticTTTEngine, MuPCNetwork
from secdogie_citadel.cortex.neurons import Net
from secdogie_citadel.cortex.plasticity import Adam, eprop, tick_weights
from secdogie_citadel.cortex.provenance import (
    ATTESTATION_SIZE_BYTES,
    PROOF_KIND_LOCAL_DETERMINISTIC,
    PROOF_KIND_LOCAL_OBS,
    PROOF_KIND_QUORUM_FACT,
    EpistemicOrigin,
    EpistemicViolationError,
    VerifierAttestation,
    compute_claim_id,
)
from secdogie_citadel.cortex.verifier_loop import SymbolicVerifierLoop


def _sample_anchor() -> HippocampalAnchor:
    return HippocampalAnchor(
        header_flags=pack_header_flags(confidence=13, consolidation=2),
        rvq_codes=(11, 22, 33, 44, 55, 66, 77, 88),
        causal_epoch=pack_causal_epoch_6b(1_700_000_000, logical_counter=7, parent_short_hash=0xAB),
        snapshot_ver=3,
        activation_seed=4242,
    )


def test_attestation_wire_layout_and_tamper_rejection() -> None:
    key = os.urandom(32)
    cid = compute_claim_id(b"claim:ast_pass:001")
    att = verifier_loop.issue_attestation(
        cid,
        verified_hlc=0x010203040506,
        proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC,
        residual_err=0.0625,
        key=key,
    )
    raw = att.to_bytes()
    assert len(raw) == ATTESTATION_SIZE_BYTES == 33
    assert len(att.claim_id) == 8
    assert len(att.mac_128) == 16
    assert att.residual_err_q8 == 16

    restored = VerifierAttestation.from_bytes(raw)
    assert restored == att
    assert verifier_loop.verify_attestation(restored, key=key, expected_claim_id=cid) is True

    # Flip 1 bit in MAC -> fail closed
    forged_mac = bytes([att.mac_128[0] ^ 0x01]) + att.mac_128[1:]
    forged = VerifierAttestation(
        claim_id=att.claim_id,
        verified_hlc=att.verified_hlc,
        proof_kind=att.proof_kind,
        residual_err_q8=att.residual_err_q8,
        mac_128=forged_mac,
    )
    assert verifier_loop.verify_attestation(forged, key=key) is False
    # Wrong key -> fail closed
    assert verifier_loop.verify_attestation(att, key=os.urandom(32)) is False
    # Wrong claim_id -> fail closed
    assert verifier_loop.verify_attestation(att, key=key, expected_claim_id=compute_claim_id(b"other")) is False


def test_hippocampal_anchor_encode_keeps_30b_and_enforces_hard_barrier() -> None:
    anchor = _sample_anchor()
    vloop = SymbolicVerifierLoop(attestation_key=os.urandom(32))
    claim = compute_claim_id(anchor.to_bytes())
    valid_att = vloop.issue_attestation(claim, verified_hlc=1024, proof_kind=PROOF_KIND_LOCAL_OBS)

    encoded = anchor.encode(
        origin=EpistemicOrigin.LOCAL_VERIFIED,
        attestation=valid_att,
        verifier=vloop,
        expected_claim_id=claim,
    )
    assert len(encoded) == ANCHOR_SIZE_BYTES == 30
    assert encoded == anchor.to_bytes()
    assert HippocampalAnchor.from_bytes(encoded) == anchor

    # Every non-LOCAL_VERIFIED origin must raise EpistemicViolationError even with a valid attestation
    for bad_origin in (
        EpistemicOrigin.INTERNAL_SIM,
        EpistemicOrigin.EXTERNAL_WEB,
        EpistemicOrigin.QUARANTINED,
    ):
        with pytest.raises(EpistemicViolationError):
            anchor.encode(origin=bad_origin, attestation=valid_att, verifier=vloop)

    # Missing attestation -> EpistemicViolationError
    with pytest.raises(EpistemicViolationError):
        anchor.encode(origin=EpistemicOrigin.LOCAL_VERIFIED, attestation=None, verifier=vloop)

    # Forged MAC -> EpistemicViolationError
    forged = VerifierAttestation(
        claim_id=valid_att.claim_id,
        verified_hlc=valid_att.verified_hlc,
        proof_kind=valid_att.proof_kind,
        residual_err_q8=valid_att.residual_err_q8,
        mac_128=bytes([valid_att.mac_128[0] ^ 0x80]) + valid_att.mac_128[1:],
    )
    with pytest.raises(EpistemicViolationError):
        anchor.encode(origin=EpistemicOrigin.LOCAL_VERIFIED, attestation=forged, verifier=vloop)

    # Wrong verifier key -> EpistemicViolationError
    other_vloop = SymbolicVerifierLoop(attestation_key=os.urandom(32))
    with pytest.raises(EpistemicViolationError):
        anchor.encode(origin=EpistemicOrigin.LOCAL_VERIFIED, attestation=valid_att, verifier=other_vloop)

    # Store-level barrier enforcement
    store = HippocampalAnchorStore()
    with pytest.raises(EpistemicViolationError):
        store.append_anchor(anchor, origin=EpistemicOrigin.EXTERNAL_WEB, attestation=valid_att, verifier=vloop)
    assert len(store) == 0
    slot = store.append_anchor(anchor, origin=EpistemicOrigin.LOCAL_VERIFIED, attestation=valid_att, verifier=vloop)
    assert slot == 0 and store.slab_bytes == 30


def test_streaming_shard_writer_write_barrier(tmp_path: Path) -> None:
    shard_path = tmp_path / "attested.sdmem"
    vloop = SymbolicVerifierLoop(attestation_key=os.urandom(32))
    rng = np.random.default_rng(7)
    kvec = rng.standard_normal(64).astype(np.float32)
    vvec = rng.standard_normal(64).astype(np.float32)
    claim = compute_claim_id("concept:verified_invariant")
    valid_att = vloop.issue_attestation(claim, verified_hlc=4096, proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC)
    forged_att = VerifierAttestation(
        claim_id=valid_att.claim_id,
        verified_hlc=valid_att.verified_hlc,
        proof_kind=PROOF_KIND_QUORUM_FACT,  # tampered field invalidates MAC
        residual_err_q8=valid_att.residual_err_q8,
        mac_128=valid_att.mac_128,
    )

    writer = StreamingShardWriter(shard_path, num_subkeys=8, key_dim=64, value_dim=64, enforce_epistemic_barrier=True)
    # Reject all non-LOCAL_VERIFIED origins and forged/missing attestations with zero rows written
    for bad_origin in (
        EpistemicOrigin.INTERNAL_SIM,
        EpistemicOrigin.EXTERNAL_WEB,
        EpistemicOrigin.QUARANTINED,
    ):
        with pytest.raises(EpistemicViolationError):
            writer.write("bad_origin", kvec, vvec, origin=bad_origin, attestation=valid_att, verifier=vloop)

    with pytest.raises(EpistemicViolationError):
        writer.write("missing_att", kvec, vvec, origin=EpistemicOrigin.LOCAL_VERIFIED, attestation=None, verifier=vloop)

    with pytest.raises(EpistemicViolationError):
        writer.write("forged_att", kvec, vvec, origin=EpistemicOrigin.LOCAL_VERIFIED, attestation=forged_att, verifier=vloop)

    assert writer.row_count == 0

    # Valid attested LOCAL_VERIFIED write succeeds
    row = writer.write(
        "concept:verified_invariant",
        kvec,
        vvec,
        origin=EpistemicOrigin.LOCAL_VERIFIED,
        attestation=valid_att,
        verifier=vloop,
        expected_claim_id=claim,
    )
    assert row == 0
    assert writer.row_count == 1
    entry = writer.finalize()
    assert entry.occupied_slots == 1

    with MmapMemoryShard(shard_path) as shard:
        res = shard.query(kvec, top_k=1)
        assert res.hits and res.hits[0].concept_id == "concept:verified_invariant"
        assert res.hits[0].metadata["origin"] == int(EpistemicOrigin.LOCAL_VERIFIED)
        assert res.hits[0].metadata["proof_kind"] == PROOF_KIND_LOCAL_DETERMINISTIC


def test_mupc_ttt_and_plasticity_forbid_non_local_origins() -> None:
    rng = np.random.default_rng(19)
    net = MuPCNetwork([16, 12, 4], seed=99)
    ttt = AgenticTTTEngine(net)
    x = rng.standard_normal(16).astype(np.float32)
    y = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    before_fast = [ly.w_fast_shadow.copy() for ly in net.layers]

    for bad_origin in (
        EpistemicOrigin.INTERNAL_SIM,
        EpistemicOrigin.EXTERNAL_WEB,
        EpistemicOrigin.QUARANTINED,
    ):
        with pytest.raises(EpistemicViolationError):
            net.layers[0].local_hebbian_update(
                x, np.ones(12, dtype=np.float32), lr=0.05, trust_region_clip=0.08, max_fast_norm=2.5, origin=bad_origin
            )
        with pytest.raises(EpistemicViolationError):
            net.infer_and_update_local(x, y, origin=bad_origin)
        with pytest.raises(EpistemicViolationError):
            ttt.adapt_episode([(x, y)], force=True, origin=bad_origin)

    # Zero fast-weight L2 drift
    for pre, ly in zip(before_fast, net.layers, strict=True):
        assert float(np.linalg.norm(ly.w_fast_shadow - pre)) == 0.0

    # e-prop & Adam synaptic plasticity guard
    from secdogie_citadel.cortex.neurons import run as run_snn

    snn = Net.new(rng, n_in=8, n_plain=8, n_adaptive=4)
    x_seq = rng.random((4, 2, 8)).astype(np.float32)
    tr = run_snn(snn, x_seq, keep=True, settle=2)
    target = np.zeros((2, tr.y.shape[-1]), dtype=np.float32)
    out_mask = np.ones_like(target)
    tw = tick_weights(4, settle=2)
    pre_w_out = snn.w_out.copy()
    opt = Adam()

    for bad_origin in (
        EpistemicOrigin.INTERNAL_SIM,
        EpistemicOrigin.EXTERNAL_WEB,
        EpistemicOrigin.QUARANTINED,
    ):
        with pytest.raises(EpistemicViolationError):
            eprop(snn, tr, target, out_mask, tw, origin=bad_origin)

    # Legitimate LOCAL_VERIFIED gradients compute cleanly, but Adam.step still blocks non-local origins
    learned = eprop(snn, tr, target, out_mask, tw, origin=EpistemicOrigin.LOCAL_VERIFIED)
    for bad_origin in (
        EpistemicOrigin.INTERNAL_SIM,
        EpistemicOrigin.EXTERNAL_WEB,
        EpistemicOrigin.QUARANTINED,
    ):
        with pytest.raises(EpistemicViolationError):
            opt.step(snn, learned.grads, origin=bad_origin)
    assert float(np.linalg.norm(snn.w_out - pre_w_out)) == 0.0


def test_local_deterministic_hard_verifiers_issue_valid_attestations() -> None:
    vloop = SymbolicVerifierLoop(attestation_key=os.urandom(32))

    # 1. AST hard verifier
    ok_ast = vloop.verify_ast_hard("def double(x: int) -> int:\n    return x * 2\n", verified_hlc=10)
    assert ok_ast.passed and ok_ast.attestation is not None
    assert vloop.verify_attestation(ok_ast.attestation) is True
    bad_ast = vloop.verify_ast_hard("import os\nos.system('id')\n", verified_hlc=11)
    assert not bad_ast.passed and bad_ast.attestation is None

    # 2. Sandboxed CLI dry-run exit-code hard verifier
    ok_cmd = vloop.verify_command_hard(
        [sys.executable, "-c", "print('secdogie_ok')"],
        stdout_predicate=lambda out: "secdogie_ok" in out,
        verified_hlc=12,
    )
    assert ok_cmd.passed and ok_cmd.attestation is not None
    assert vloop.verify_attestation(ok_cmd.attestation) is True
    bad_cmd = vloop.verify_command_hard([sys.executable, "-c", "import sys; sys.exit(2)"], verified_hlc=13)
    assert not bad_cmd.passed and bad_cmd.attestation is None

    # 3. ShadowSemanticTree zero-pixel state assertion hard verifier
    tree_snap = {
        "nodes": [
            {"path": "/window/toolbar/save", "role": "button", "name": "Save", "enabled": True, "screenshot": "DROP_ME"},
            {"path": "/window/editor", "role": "textbox", "name": "Main", "focused": True, "pixel_data": [255, 0, 0]},
        ]
    }
    ok_tree = vloop.verify_semantic_tree_hard(
        tree_snap,
        [
            {"min_nodes": 2},
            {"path": "/window/toolbar/save", "role": "button", "enabled": True},
            {"path": "/window/editor", "focused": True},
        ],
        verified_hlc=14,
    )
    assert ok_tree.passed and ok_tree.attestation is not None
    assert ok_tree.attestation.proof_kind == PROOF_KIND_LOCAL_OBS
    assert vloop.verify_attestation(ok_tree.attestation) is True

    bad_tree = vloop.verify_semantic_tree_hard(
        tree_snap,
        [{"path": "/window/toolbar/delete", "exists": True}],
        verified_hlc=15,
    )
    assert not bad_tree.passed and bad_tree.attestation is None


def test_hkdf_attestation_key_persists_across_identity_restarts_and_domain_separates(tmp_path: Path) -> None:
    import base64

    from secdogie_citadel.cortex.provenance import derive_verifier_attestation_key
    from secdogie_identity import Identity

    keyfile = tmp_path / "node_identity.key"
    ident = Identity.generate()
    ident.save(keyfile)

    # Derive key before restart & mint attestation via SymbolicVerifierLoop(identity=...)
    k1 = derive_verifier_attestation_key(ident)
    assert len(k1) == 32
    assert k1 != base64.b64decode(ident.seed_b64)  # HKDF-derived, never raw Ed25519 seed

    loop_before_restart = SymbolicVerifierLoop(identity=ident)
    claim = compute_claim_id(b"cross-restart-verified-claim")
    att = loop_before_restart.issue_attestation(claim, verified_hlc=9001, proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC)

    # Simulate process restart: reload persistent Ed25519 keyfile into a brand-new loop
    reloaded = Identity.load(keyfile)
    k2 = derive_verifier_attestation_key(reloaded)
    k_from_path = derive_verifier_attestation_key(keyfile)
    assert k2 == k1 == k_from_path

    loop_after_restart = SymbolicVerifierLoop(identity_key_path=keyfile)
    assert loop_after_restart.verify_attestation(att, expected_claim_id=claim) is True

    # Domain separation: distinct context or distinct Identity produces independent key -> fail closed
    loop_other_domain = SymbolicVerifierLoop(identity=reloaded, attestation_domain_context="peer-mesh")
    assert loop_other_domain.verify_attestation(att) is False

    loop_other_node = SymbolicVerifierLoop(identity=Identity.generate())
    assert loop_other_node.verify_attestation(att) is False

    # PublicIdentity (verify-only, no private seed) MUST be rejected fail-closed
    with pytest.raises(TypeError):
        derive_verifier_attestation_key(ident.public)

