"""Tests for `secdogie ingest --track trace --repo <path> --from-git-fixes` CLI pipeline."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from secdogie_citadel.cli import main as cli_main
from secdogie_citadel.mind.abstraction_library import AbstractionLibrary
from secdogie_citadel.mind.world import StepJEPAQueue


def _git(repo: Path, *args: str) -> None:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {args} failed: {proc.stderr}"


def test_cli_ingest_trace_mines_verified_git_bugfixes(tmp_path: Path, capsys) -> None:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "dev@secdogie.local")
    _git(repo, "config", "user.name", "SecDogie Dev")

    # Commit 1: buggy divide function (fails pytest with ZeroDivisionError / AssertionError)
    (repo / "calc.py").write_text(
        "def safe_div(a: float, b: float) -> float:\n"
        "    return a / b\n",
        encoding="utf-8",
    )
    (repo / "test_calc.py").write_text(
        "from calc import safe_div\n\n"
        "def test_safe_div_zero():\n"
        "    assert safe_div(10.0, 2.0) == 5.0\n"
        "    assert safe_div(10.0, 0.0) == 0.0\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial buggy calc")

    # Commit 2: deterministic fix (passes pytest!)
    (repo / "calc.py").write_text(
        "def safe_div(a: float, b: float) -> float:\n"
        "    if b == 0.0:\n"
        "        return 0.0\n"
        "    return a / b\n",
        encoding="utf-8",
    )
    _git(repo, "add", "calc.py")
    _git(repo, "commit", "-m", "fix ZeroDivisionError in safe_div")

    # Commit 3: regression commit (breaks pytest -> MUST NOT enter StepJEPAQueue!)
    (repo / "calc.py").write_text(
        "def safe_div(a: float, b: float) -> float:\n"
        "    return -1.0\n",
        encoding="utf-8",
    )
    _git(repo, "add", "calc.py")
    _git(repo, "commit", "-m", "broken regression")

    out_dir = tmp_path / "trace_out"
    rc = cli_main(
        [
            "ingest",
            "--track",
            "trace",
            "--repo",
            str(repo),
            "--from-git-fixes",
            "--out",
            str(out_dir),
        ]
    )
    assert rc == 0
    manifest = json.loads(capsys.readouterr().out)

    assert manifest["track"] == 1
    assert manifest["track_name"] == "TRACE"
    assert manifest["accepted_count"] == 1
    assert manifest["rejected_verifier_failed"] == 1

    queue = StepJEPAQueue.load_jsonl(manifest["output_paths"]["step_jepa_transitions"])
    assert len(queue) == 1
    tr = queue.transitions()[0]
    assert tr.verified_pass is True
    assert tr.state_t_hash != tr.state_t1_hash
    assert "ZeroDivisionError" in tr.err_code
    assert "calc.py" in tr.action_ast_diff

    macros = json.loads(Path(manifest["output_paths"]["compiled_macros"]).read_text(encoding="utf-8"))
    assert len(macros) >= 1
    assert macros[0]["err_signature"] == tr.err_code

    lib = AbstractionLibrary.load(manifest["output_paths"]["abstraction_library"])
    assert len(lib.traces) == 1
