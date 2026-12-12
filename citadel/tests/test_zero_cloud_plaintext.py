"""Red Line R5: Zero cloud plaintext and 100% DENY_EGRESS on any taint_local_private=1 data."""
from __future__ import annotations

from pathlib import Path

from secdogie_citadel.cortex.ingest_pipeline import ingest_private
from secdogie_citadel.cortex.provenance import (
    EGRESS_ALLOW,
    EGRESS_DENY,
    TAINT_LOCAL_PRIVATE,
    ProofKind,
    VerifierAttestation,
    canonical_claim_hash,
)
from secdogie_citadel.cortex.research_station import ResearchStation
from secdogie_identity import Identity
from secdogie_life.pulse import CognitiveMode, SelfStateVectorV1, StatePulse


def test_research_station_denies_egress_on_private_taint(tmp_path: Path) -> None:
    ident = Identity.generate()
    station = ResearchStation(station_dir=tmp_path / "station")

    att_priv = VerifierAttestation.issue(
        claim_hash=canonical_claim_hash("private-secret-note"),
        proof_kind=ProofKind.LOCAL_VERIFIED,
        identity_or_seed=ident,
        taint_flags=TAINT_LOCAL_PRIVATE,
        taint_local_private=1,
    )
    assert station.check_egress(att_priv) == EGRESS_DENY
    guard = station.query_egress_guard({"taint_local_private": 1, "note": "secret"})
    assert guard["verdict"] == EGRESS_DENY
    assert guard["blocked"] is True

    # Public untainted metadata is allowed
    assert station.check_egress({"taint_local_private": 0, "metric": 0.99}) == EGRESS_ALLOW

    # Private SDMEM001 shard must be 100% DENY_EGRESS
    src = tmp_path / "private_notes.jsonl"
    src.write_text(
        '{"id": "p1", "text": "Confidential local tax note and private SSH deployment plan."}\n',
        encoding="utf-8",
    )
    manifest = ingest_private(src, tmp_path / "priv_out", taint_local_private=True, identity_or_seed=ident)
    shard_path = Path(manifest.output_paths["shard"])
    assert station.check_egress(shard_path) == EGRESS_DENY


def test_state_pulse_wire_carries_zero_private_plaintext() -> None:
    ident = Identity.generate()
    sv = SelfStateVectorV1.from_zscores(
        mode=CognitiveMode.TASK_POSITIVE,
        surprise_env_z=-1.5,
        surprise_mem_z=0.75,
        surprise_user_z=-0.25,
        confidence=0.82,
    )
    pulse = StatePulse(
        node_id="node-local-1",
        mode=CognitiveMode.TASK_POSITIVE,
        hlc_6b=b"\x01\x02\x03\x04\x05\x06",
        merkle_root_8b=b"\xaa" * 8,
        cycle_count=12,
        active_neurons=512,
        anchor_count=10,
        branch_capacity=4,
        peak_utilization_pct=78,
        self_state=sv,
    ).sign(ident)
    wire = pulse.pack_wire()
    assert len(wire) <= 256
    assert b"Confidential" not in wire
    assert b"secret" not in wire
