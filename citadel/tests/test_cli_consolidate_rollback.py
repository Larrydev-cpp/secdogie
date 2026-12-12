"""Tests for `secdogie consolidate` & `run_synthetic_sleep_cycle` Gen-1/Gen-2 locks and atomic rollback."""
from __future__ import annotations

import json
from pathlib import Path

from secdogie_citadel.cli import main as cli_main
from secdogie_citadel.cortex.ingest_pipeline import ingest_textbook
from secdogie_citadel.cortex.memory_layer import sha256_file_streaming
from secdogie_citadel.cortex.sleep import run_synthetic_sleep_cycle


def _make_sample_shard(tmp_path: Path) -> Path:
    src = tmp_path / "tb.jsonl"
    src.write_text(
        json.dumps(
            {
                "id": "doc_1",
                "text": "Atomic file replacement via os.replace guarantees crash-consistent shard rollback.",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    man = ingest_textbook(src, tmp_path / "tb_out", dedup=True, drop_truncated=True)
    return Path(man.output_paths["shard"])


def test_gen1_zero_degradation_lock_vs_gen2_strict_lock(tmp_path: Path) -> None:
    shard = _make_sample_shard(tmp_path)
    sha_orig = sha256_file_streaming(shard)

    # Gen-1: baseline has adv_wrong_go == 1, candidate keeps adv_wrong_go == 1 (zero degradation -> ADOPTS!)
    rep_g1 = run_synthetic_sleep_cycle(
        generation=1,
        shard_paths=[shard],
        exam_evaluator=lambda _phase: (0, 1),
    )
    assert rep_g1.adopted is True
    assert rep_g1.rolled_back is False
    assert rep_g1.exam_passed is True

    # Gen-1: candidate regresses from (0, 1) -> (0, 2) -> ROLLBACK + byte-identical SHA-256!
    def _corrupt() -> None:
        shard.write_bytes(shard.read_bytes() + b"CORRUPTED_UPDATE")

    rep_g1_reg = run_synthetic_sleep_cycle(
        generation=1,
        shard_paths=[shard],
        apply_shard_update=_corrupt,
        exam_evaluator=lambda phase: (0, 1) if phase == "baseline" else (0, 2),
    )
    assert rep_g1_reg.adopted is False
    assert rep_g1_reg.rolled_back is True
    assert "gen1_adv_regression" in rep_g1_reg.rollback_reason
    assert sha256_file_streaming(shard) == sha_orig
    assert rep_g1_reg.shard_sha256_before[str(shard)] == sha_orig
    assert rep_g1_reg.shard_sha256_after[str(shard)] == sha_orig

    # Gen-2: strict lock requires wrong_go == 0 (even if baseline was (0, 1), candidate (0, 1) MUST ROLLBACK!)
    rep_g2 = run_synthetic_sleep_cycle(
        generation=2,
        shard_paths=[shard],
        apply_shard_update=_corrupt,
        exam_evaluator=lambda _phase: (0, 1),
    )
    assert rep_g2.adopted is False
    assert rep_g2.rolled_back is True
    assert "gen2_strict_lock_failed" in rep_g2.rollback_reason
    assert sha256_file_streaming(shard) == sha_orig


def test_cli_consolidate_atomic_rollback_on_regression(tmp_path: Path, capsys) -> None:
    shard = _make_sample_shard(tmp_path)
    sha_orig = sha256_file_streaming(shard)
    report_out = tmp_path / "sleep_report.json"

    rc = cli_main(
        [
            "consolidate",
            "--shards",
            str(shard),
            "--generation",
            "1",
            "--simulate-regression",
            "--out",
            str(report_out),
        ]
    )
    assert rc == 1
    rep = json.loads(capsys.readouterr().out)
    assert rep["adopted"] is False
    assert rep["rolled_back"] is True
    assert sha256_file_streaming(shard) == sha_orig
    assert report_out.is_file()
