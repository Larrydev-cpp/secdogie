"""Tests for `secdogie ingest --track textbook --dedup --drop-truncated` + `secdogie audit`."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from secdogie_citadel.cli import main as cli_main
from secdogie_citadel.cortex.ingest_pipeline import (
    FROZEN_CANONICAL_BASIS_SHA256,
    resolve_canonical_basis_path,
)


def test_cli_ingest_textbook_dedup_truncation_pixel_strip_and_audit(
    tmp_path: Path, capsys
) -> None:
    basis_path = resolve_canonical_basis_path()
    basis_sha_before = hashlib.sha256(basis_path.read_bytes()).hexdigest()
    assert basis_sha_before == FROZEN_CANONICAL_BASIS_SHA256

    docs = [
        {
            "id": "rfc_hkdf",
            "text": "RFC 5869 defines HMAC-based Extract-and-Expand Key Derivation Function with domain separation.",
            "pixels": [0, 255, 128],
            "screenshot": "fake_png_bytes",
        },
        # Exact/whitespace duplicate of rfc_hkdf -> dropped by --dedup
        {
            "id": "rfc_hkdf_dup",
            "text": "  RFC   5869 defines HMAC-based Extract-and-Expand Key Derivation Function with domain separation.  ",
        },
        {
            "id": "valid_py",
            "kind": "code",
            "text": "def mod_add(a: int, b: int, m: int) -> int:\n    return (a + b) % m\n",
        },
        # Truncated Python AST -> dropped by --drop-truncated
        {
            "id": "broken_py",
            "kind": "code",
            "text": "def broken_func(x: int) -> int:\n    return (x + ",
        },
        # Truncated ellipsis prose -> dropped by --drop-truncated
        {
            "id": "trunc_ellipsis",
            "text": "This chapter explains deterministic verification pipelines and then cuts off...",
        },
        # Unclosed code fence -> dropped by --drop-truncated
        {
            "id": "unclosed_fence",
            "text": "Example protocol packet:\n```python\nframe = pack_wire(pulse)\n",
        },
        # Too short fragment -> dropped by --drop-truncated
        {
            "id": "tiny",
            "text": "short frag",
        },
    ]

    inp = tmp_path / "textbook.jsonl"
    inp.write_text("\n".join(json.dumps(d) for d in docs) + "\n", encoding="utf-8")
    out_dir = tmp_path / "tb_out"

    rc = cli_main(
        [
            "ingest",
            "--track",
            "textbook",
            "--input",
            str(inp),
            "--out",
            str(out_dir),
            "--dedup",
            "--drop-truncated",
        ]
    )
    assert rc == 0
    manifest = json.loads(capsys.readouterr().out)

    assert manifest["track"] == 2
    assert manifest["track_name"] == "TEXTBOOK"
    assert manifest["input_count"] == 7
    assert manifest["accepted_count"] == 2
    assert manifest["rejected_duplicate"] == 1
    assert manifest["rejected_truncated"] == 4
    assert manifest["pixel_fields_stripped"] == 2
    assert manifest["taint_local_private"] == 0
    assert manifest["avg_16k_snr"] > 0.70

    # Frozen canonical basis must remain byte-for-byte untouched (Red Line R4)
    assert hashlib.sha256(basis_path.read_bytes()).hexdigest() == FROZEN_CANONICAL_BASIS_SHA256

    # Run `secdogie audit --shard ... --expect-public`
    shard_path = manifest["output_paths"]["shard"]
    rc_audit = cli_main(["audit", "--shard", shard_path, "--expect-public", "--min-snr", "0.7"])
    assert rc_audit == 0
    audit_rep = json.loads(capsys.readouterr().out)
    assert audit_rep["passed"] is True
    assert audit_rep["record_count"] == 2
    assert audit_rep["duplicate_count"] == 0
    assert audit_rep["private_tainted_records"] == 0
    assert audit_rep["shard_sha256"] == manifest["shard_sha256"]
