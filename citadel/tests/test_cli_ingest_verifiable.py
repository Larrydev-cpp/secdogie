"""Tests for `secdogie ingest --track verifiable --difficulty-mix 30:40:30` CLI pipeline."""
from __future__ import annotations

import json
from pathlib import Path

from secdogie_citadel.cli import main as cli_main
from secdogie_citadel.cortex.provenance import (
    ProofKind,
    VerifierAttestation,
    load_or_create_persistent_identity,
)
from secdogie_citadel.mind.world import StepJEPAQueue


def test_cli_ingest_verifiable_rejects_failures_and_enforces_difficulty_mix(
    tmp_path: Path, capsys
) -> None:
    ident_path = tmp_path / "node_id.json"
    load_or_create_persistent_identity(ident_path)

    tasks: list[dict] = []
    # 5 passing easy code tasks
    for i in range(5):
        tasks.append(
            {
                "id": f"easy_ok_{i}",
                "kind": "code",
                "difficulty": "easy",
                "code": f"def inc_{i}(x): return x + {i + 1}",
                "assertions": [f"assert inc_{i}(10) == {10 + i + 1}"],
            }
        )
    # 5 passing med graph tasks (multi-hop BFS)
    for i in range(5):
        tasks.append(
            {
                "id": f"med_ok_{i}",
                "kind": "graph",
                "difficulty": "med",
                "edges": [["A", "B"], ["B", "C"], ["C", "D"], ["A", "E"]],
                "start": "A",
                "target": "D",
                "claimed_path": ["A", "B", "C", "D"],
            }
        )
    # 5 passing hard conditional logic tasks (Horn forward-chaining)
    for i in range(5):
        tasks.append(
            {
                "id": f"hard_ok_{i}",
                "kind": "logic",
                "difficulty": "hard",
                "facts": ["auth_ok", f"scope_{i}"],
                "rules": [
                    {"if": ["auth_ok", f"scope_{i}"], "then": "can_verify"},
                    {"if": ["can_verify"], "then": "promote_ok"},
                ],
                "query": "promote_ok",
                "claimed_answer": True,
            }
        )
    # 4 failing tasks (code failure, unsafe import, wrong graph path, wrong logic claim) -> 100% rejected
    tasks.extend(
        [
            {
                "id": "bad_code",
                "kind": "code",
                "difficulty": "easy",
                "code": "def f(x): return x - 1",
                "assertions": ["assert f(5) == 6"],
            },
            {
                "id": "unsafe_code",
                "kind": "code",
                "difficulty": "hard",
                "code": "import os\ndef f(): return 1",
                "assertions": ["assert f() == 1"],
            },
            {
                "id": "bad_graph",
                "kind": "graph",
                "difficulty": "med",
                "edges": [["A", "B"], ["B", "C"]],
                "start": "A",
                "target": "C",
                "claimed_path": ["A", "C"],
            },
            {
                "id": "bad_logic",
                "kind": "logic",
                "difficulty": "hard",
                "facts": ["only_a"],
                "rules": [{"if": ["only_a", "missing_b"], "then": "goal"}],
                "query": "goal",
                "claimed_answer": True,
            },
        ]
    )

    inp = tmp_path / "tasks.jsonl"
    inp.write_text("\n".join(json.dumps(t) for t in tasks) + "\n", encoding="utf-8")
    out_dir = tmp_path / "out_ver"

    rc = cli_main(
        [
            "ingest",
            "--track",
            "verifiable",
            "--input",
            str(inp),
            "--out",
            str(out_dir),
            "--difficulty-mix",
            "30:40:30",
            "--identity",
            str(ident_path),
        ]
    )
    assert rc == 0
    manifest = json.loads(capsys.readouterr().out)

    assert manifest["track"] == 0
    assert manifest["track_name"] == "VERIFIABLE"
    assert manifest["input_count"] == 19
    assert manifest["rejected_verifier_failed"] == 4
    # Exact 30:40:30 balance from (5, 5, 5) survivors -> (3, 4, 3) = 10 accepted
    assert manifest["difficulty_histogram"] == {"easy": 3, "med": 4, "hard": 3}
    assert manifest["accepted_count"] == 10
    assert len(manifest["manifest_sha256"]) == 64

    # Verify every emitted sample carries a valid HKDF LOCAL_DETERMINISTIC attestation
    reloaded_ident = load_or_create_persistent_identity(ident_path)
    lines = Path(manifest["output_paths"]["verified_samples"]).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    for line in lines:
        rec = json.loads(line)
        assert rec["verified_pass"] is True
        att = VerifierAttestation.from_dict(rec["attestation"])
        assert att.proof_kind == ProofKind.LOCAL_DETERMINISTIC
        assert att.verify(reloaded_ident) is True

    # Verify StepJEPAQueue transitions written
    queue = StepJEPAQueue.load_jsonl(manifest["output_paths"]["step_jepa_transitions"])
    assert len(queue) == 10
