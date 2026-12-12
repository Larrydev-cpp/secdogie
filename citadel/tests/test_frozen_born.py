"""Red Line R4 (Frozen Core Basis) CI gate.

Verifies:
1. ``born/canonical_basis_16k.bin`` matches the exact SHA-256 and payload SHA-256 recorded
   in ``born/weight_manifest.json`` and loads cleanly via ``load_canonical_basis``.
2. ``citadel/secdogie_citadel/cortex/senses.py`` and ``citadel/secdogie_citadel/cortex/born/``
   remain frozen and intact.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from secdogie_citadel.cortex.hippocampal_anchor import load_canonical_basis

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = REPO_ROOT / "born" / "weight_manifest.json"
BASIS_PATH = REPO_ROOT / "born" / "canonical_basis_16k.bin"
SENSES_PATH = REPO_ROOT / "citadel" / "secdogie_citadel" / "cortex" / "senses.py"
BORN_CORTEX_DIR = REPO_ROOT / "citadel" / "secdogie_citadel" / "cortex" / "born"

EXPECTED_SENSES_SHA256 = "ab49c2ae2d98b4354927a4aebbc18962f2a148fb05276b5a026e00f07fa73109"
EXPECTED_CORTEX_JSON_SHA256 = "572e115516f1f079dfc45e6a286c7366821145d69067d248d4615b53868490c4"
EXPECTED_GROWTH_JSON_SHA256 = "e3dbcd0b7f409849bdcee384fcf66a32868eeabf2b31aafa11540ad74a26eeab"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_canonical_basis_16k_sha256_matches_manifest() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    cb = manifest["canonical_basis"]
    expected_sha = cb["sha256"]
    expected_payload_sha = cb["payload_sha256"]

    assert BASIS_PATH.is_file(), f"Missing frozen canonical basis: {BASIS_PATH}"
    assert _sha256(BASIS_PATH) == expected_sha
    loaded = load_canonical_basis(BASIS_PATH, expected_sha256=expected_sha)
    assert loaded.dim == 16384
    assert loaded.file_sha256 == expected_sha
    assert loaded.payload_sha256 == expected_payload_sha


def test_frozen_senses_and_born_directory_unchanged() -> None:
    assert _sha256(SENSES_PATH) == EXPECTED_SENSES_SHA256
    assert (BORN_CORTEX_DIR / "cortex.json").is_file()
    assert (BORN_CORTEX_DIR / "growth.json").is_file()
    assert (BORN_CORTEX_DIR / "synapses.npz").is_file()
    assert _sha256(BORN_CORTEX_DIR / "cortex.json") == EXPECTED_CORTEX_JSON_SHA256
    assert _sha256(BORN_CORTEX_DIR / "growth.json") == EXPECTED_GROWTH_JSON_SHA256
