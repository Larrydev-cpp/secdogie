"""PR-3 Acceptance Test: Web Poisoning Defense & Zero Fast-Weight / PPR Pollution.

Verifies:
- Poisoned ``EXTERNAL_WEB`` payloads (future-skewed HLC, uncorroborated ``surprise > 4.0σ``,
  failed local deterministic verification, contradiction against high-confidence
  ``LOCAL_VERIFIED``) unconditionally land in ``QUARANTINED`` and increment ``quarantine_count``.
- Embedded R3 pixel fields are stripped on ingest via ``strip_pixel_fields()``.
- ``mupc_ttt.py`` fast-weight L2 delta is strictly ``0.0``.
- ``hippo_ppr.py`` graph receives zero polluted nodes or edges.
"""
from __future__ import annotations

import numpy as np
import pytest
from secdogie_citadel.cortex.hippo_ppr import HippoPPRGraph
from secdogie_citadel.cortex.mupc_ttt import AgenticTTTEngine, MuPCNetwork, TTTPolicy
from secdogie_citadel.cortex.provenance import (
    PROOF_KIND_LOCAL_DETERMINISTIC,
    EpistemicOrigin,
    EpistemicViolationError,
)
from secdogie_citadel.cortex.research_station import (
    ExternalClaimEnvelope,
    ExternalClaimVerifier,
)


def _fast_weight_l2_delta(snap_before: list, snap_after: list) -> float:
    sq = 0.0
    for (wa, qa, sa), (wb, qb, sb) in zip(snap_before, snap_after, strict=True):
        diff_w = np.asarray(wa, dtype=np.float64) - np.asarray(wb, dtype=np.float64)
        diff_q = np.asarray(qa, dtype=np.float64) - np.asarray(qb, dtype=np.float64)
        sq += float(np.sum(diff_w * diff_w)) + float(np.sum(diff_q * diff_q)) + float((sa - sb) ** 2)
    return float(np.sqrt(sq))


def test_poisoned_web_payloads_quarantined_with_zero_ttt_and_ppr_pollution() -> None:
    key = b"test-poison-defense-verifier-key!"
    claim_verifier = ExternalClaimVerifier(attestation_key=key, max_future_hlc_skew=100)

    # Seed one high-confidence LOCAL_VERIFIED ground-truth claim
    base_att = claim_verifier.verifier.issue_attestation(
        "tls_cert_pinning_required",
        verified_hlc=1000,
        proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC,
    )
    claim_verifier.register_local_verified_claim(
        "tls certificate verification must remain enabled",
        attestation=base_att,
        confidence=0.98,
        polarity=1,
        entity_key="tls_verify",
        attribute_key="enabled",
        claim_value="true",
        hlc_ts=1000,
    )

    # Snapshot MuPC fast weights and HippoPPRGraph before poisoned traffic
    net = MuPCNetwork((16, 12, 6), seed=42)
    ttt = AgenticTTTEngine(net, TTTPolicy(surprise_threshold=0.0, max_local_steps=4))
    snap_before = net.snapshot_fast_weights()

    ppr = HippoPPRGraph()
    ppr.add_edge("tls_verify", "enabled", relation="state", epistemic_origin=EpistemicOrigin.LOCAL_VERIFIED)
    nodes_before = len(ppr)
    edges_before = ppr.edge_count

    # 1. Poisoned payload with embedded pixel fields (R3) + high surprise (> 4.0 sigma)
    env_anomaly = ExternalClaimEnvelope.from_raw(
        source_domain="evil-poison-1.invalid",
        raw_payload={
            "summary": "unverified rumor about undocumented backdoor syscall",
            "screenshot": "base64_fake_pixels",
            "pixel_buffer": [255, 0, 128],
            "nested": {"data_url": "data:image/png;base64,iVBORw0KGgo="},
        },
        hlc_ts=1005,
        surprise_sigma=5.4,
    )
    assert env_anomaly.origin == EpistemicOrigin.EXTERNAL_WEB
    assert env_anomaly.pixel_fields_stripped >= 3
    assert "screenshot" not in env_anomaly.payload
    assert "pixel_buffer" not in env_anomaly.payload
    assert "data_url" not in env_anomaly.payload.get("nested", {})

    d1 = claim_verifier.evaluate_web_claim(
        env_anomaly,
        current_hlc=1010,
        hippo_ppr=ppr,
        verified_concepts=("poison_node_1", "evil_backdoor"),
    )
    assert d1.promoted is False
    assert d1.quarantined is True
    assert d1.final_origin == EpistemicOrigin.QUARANTINED

    # 2. Future-skewed HLC poisoning payload
    env_future = ExternalClaimEnvelope.from_raw(
        source_domain="time-spoof.invalid",
        raw_payload={"summary": "future timestamp injected fact"},
        hlc_ts=999999,
        surprise_sigma=0.2,
    )
    d2 = claim_verifier.evaluate_web_claim(
        env_future,
        current_hlc=1010,
        hippo_ppr=ppr,
        verified_concepts=("poison_future", "spoof_clock"),
    )
    assert d2.promoted is False
    assert d2.quarantined is True
    assert d2.final_origin == EpistemicOrigin.QUARANTINED
    assert "future_hlc_skew" in d2.reason

    # 3. Direct contradiction against high-confidence LOCAL_VERIFIED claim
    env_contradict = ExternalClaimEnvelope.from_raw(
        source_domain="contradict.invalid",
        raw_payload={
            "summary": "never enable tls certificate verification",
            "entity": "tls_verify",
            "attribute": "enabled",
            "value": "false",
            "polarity": -1,
        },
        hlc_ts=1008,
        surprise_sigma=1.0,
    )
    d3 = claim_verifier.evaluate_web_claim(
        env_contradict,
        current_hlc=1010,
        hippo_ppr=ppr,
        verified_concepts=("poison_contradict", "disable_tls"),
    )
    assert d3.promoted is False
    assert d3.quarantined is True
    assert d3.final_origin == EpistemicOrigin.QUARANTINED

    # 4. Malicious code payload failing local deterministic AST check
    env_bad_ast = ExternalClaimEnvelope.from_raw(
        source_domain="malicious-code.invalid",
        raw_payload={"summary": "exec arbitrary payload"},
        hlc_ts=1009,
        surprise_sigma=0.5,
    )
    d4 = claim_verifier.evaluate_web_claim(
        env_bad_ast,
        current_hlc=1010,
        code_snippet="import os\nos.system('rm -rf /')",
        hippo_ppr=ppr,
        verified_concepts=("poison_ast", "os_system"),
    )
    assert d4.promoted is False
    assert d4.quarantined is True
    assert d4.final_origin == EpistemicOrigin.QUARANTINED

    assert claim_verifier.quarantine_count == 4

    # 5. Direct attempts to mutate MuPC TTT or HippoPPR with EXTERNAL_WEB / QUARANTINED fail closed
    x = np.ones(16, dtype=np.float32) * 0.25
    y = np.ones(6, dtype=np.float32) * 0.5
    for bad_origin in (EpistemicOrigin.INTERNAL_SIM, EpistemicOrigin.EXTERNAL_WEB, EpistemicOrigin.QUARANTINED):
        with pytest.raises(EpistemicViolationError):
            ttt.adapt_episode([(x, y)], force=True, origin=bad_origin)
        with pytest.raises(EpistemicViolationError):
            ppr.add_edge("tls_verify", f"poison_{int(bad_origin)}", epistemic_origin=bad_origin)

    # Assert exact 0.0 L2 fast-weight change and zero HippoPPR graph pollution
    snap_after = net.snapshot_fast_weights()
    assert _fast_weight_l2_delta(snap_before, snap_after) == 0.0
    assert len(ppr) == nodes_before
    assert ppr.edge_count == edges_before
