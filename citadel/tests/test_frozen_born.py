"""Red Line R4: Frozen canonical_basis_16k.bin SHA-256 and untouched cortex/born + cortex/senses."""
from __future__ import annotations

import hashlib
from pathlib import Path

from secdogie_citadel.cortex import Cortex
from secdogie_citadel.cortex.hippocampal_anchor import load_canonical_basis
from secdogie_citadel.cortex.ingest_pipeline import (
    FROZEN_CANONICAL_BASIS_SHA256,
    resolve_canonical_basis_path,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_canonical_basis_16k_sha256_is_frozen() -> None:
    bp = resolve_canonical_basis_path()
    actual = hashlib.sha256(bp.read_bytes()).hexdigest()
    assert actual == FROZEN_CANONICAL_BASIS_SHA256
    basis = load_canonical_basis(bp, expected_sha256=FROZEN_CANONICAL_BASIS_SHA256)
    assert basis.dim == 16384
    assert basis.proj_dim == 64
    assert basis.file_sha256 == FROZEN_CANONICAL_BASIS_SHA256


def test_cortex_born_and_senses_load_cleanly() -> None:
    senses_path = REPO_ROOT / "citadel" / "secdogie_citadel" / "cortex" / "senses.py"
    born_dir = REPO_ROOT / "citadel" / "secdogie_citadel" / "cortex" / "born"
    assert senses_path.is_file()
    assert born_dir.is_dir()
    cortex = Cortex.load(born_dir)
    assert cortex.number == 1
    assert len(cortex.digest()) == 64
