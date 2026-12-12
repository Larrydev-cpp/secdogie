"""Tests for `secdogie ingest --track private --taint-local-private`, 30B anchors, and DENY_EGRESS."""
from __future__ import annotations

import json
from pathlib import Path

from secdogie_citadel.cli import main as cli_main
from secdogie_citadel.cortex.hippocampal_anchor import ANCHOR_SIZE_BYTES, HippocampalAnchor
from secdogie_citadel.cortex.provenance import (
    EGRESS_DENY,
    TAINT_LOCAL_PRIVATE,
    ProofKind,
    VerifierAttestation,
    load_or_create_persistent_identity,
)
from secdogie_citadel.cortex.research_station import ResearchStation


def test_cli_ingest_private_requires_flag_and_enforces_taint_and_deny_egress(
    tmp_path: Path, capsys
) -> None:
    ident_path = tmp_path / "priv_id.json"
    load_or_create_persistent_identity(ident_path)

    src = tmp_path / "notes.jsonl"
    notes = [
        {"id": "note_1", "text": "Personal medical appointment schedule and local recovery checklist."},
        {"id": "note_2", "text": "Private repository architecture notes for local offline cluster."},
        {"id": "note_3", "text": "Family finance ledger summary stored exclusively on local NVMe."},
    ]
    src.write_text("\n".join(json.dumps(n) for n in notes) + "\n", encoding="utf-8")
    out_dir = tmp_path / "priv_out"

    # Fail-closed if --taint-local-private is omitted
    rc_missing = cli_main(
        [
            "ingest",
            "--track",
            "private",
            "--input",
            str(src),
            "--out",
            str(out_dir),
            "--identity",
            str(ident_path),
        ]
    )
    assert rc_missing == 2
    capsys.readouterr()

    # With mandatory --taint-local-private -> succeeds
    rc = cli_main(
        [
            "ingest",
            "--track",
            "private",
            "--input",
            str(src),
            "--out",
            str(out_dir),
            "--taint-local-private",
            "--identity",
            str(ident_path),
        ]
    )
    assert rc == 0
    manifest = json.loads(capsys.readouterr().out)

    assert manifest["track"] == 3
    assert manifest["track_name"] == "PRIVATE"
    assert manifest["accepted_count"] == 3
    assert manifest["taint_local_private"] == 1
    assert manifest["avg_16k_snr"] > 0.70

    shard_path = Path(manifest["output_paths"]["shard"])
    anchors_path = Path(manifest["output_paths"]["anchors_30b"])
    assert shard_path.is_file()
    assert anchors_path.is_file()

    # Verify exact 30-byte HippocampalAnchor slab + CRC-16 integrity
    raw_slab = anchors_path.read_bytes()
    assert len(raw_slab) == 3 * ANCHOR_SIZE_BYTES
    for i in range(3):
        anc = HippocampalAnchor.from_bytes(raw_slab[i * 30 : (i + 1) * 30])
        assert len(anc.to_bytes()) == 30

    # Audit shard with --expect-private
    rc_aud = cli_main(
        [
            "audit",
            "--shard",
            str(shard_path),
            "--anchors",
            str(anchors_path),
            "--expect-private",
        ]
    )
    assert rc_aud == 0
    audit_rep = json.loads(capsys.readouterr().out)
    assert audit_rep["passed"] is True
    assert audit_rep["private_tainted_records"] == 3
    assert audit_rep["taint_consistent"] is True
    assert audit_rep["anchor_count"] == 3
    assert audit_rep["anchor_crc16_valid"] is True

    # Verify ResearchStation returns 100% DENY_EGRESS on the shard and every record
    station = ResearchStation(station_dir=tmp_path / "rs")
    assert station.check_egress(shard_path) == EGRESS_DENY

    from secdogie_citadel.cortex.memory_layer import MmapMemoryShard

    reloaded_id = load_or_create_persistent_identity(ident_path)
    with MmapMemoryShard(shard_path) as sh:
        for i in range(sh.record_count):
            assert sh.get_flags(i) & TAINT_LOCAL_PRIVATE
            meta = sh.get_metadata(i)
            assert meta["taint_local_private"] == 1
            att = VerifierAttestation.from_dict(meta["attestation"])
            assert att.proof_kind == ProofKind.LOCAL_VERIFIED
            assert att.taint_local_private == 1
            assert att.verify(reloaded_id) is True
            assert station.check_egress(att) == EGRESS_DENY
            assert station.check_egress(meta) == EGRESS_DENY
