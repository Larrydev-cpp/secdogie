"""Red Line R3: Zero pixels, zero vision/rendering library imports, and pixel-field stripping."""
from __future__ import annotations

import ast
from pathlib import Path

from secdogie_citadel.cortex.ingest_pipeline import FORBIDDEN_PIXEL_FIELDS, strip_pixel_fields

REPO_ROOT = Path(__file__).resolve().parents[2]
SCAN_DIRS = (
    REPO_ROOT / "citadel" / "secdogie_citadel",
    REPO_ROOT / "life" / "secdogie_life",
)

FORBIDDEN_VISION_IMPORTS: frozenset[str] = frozenset(
    {
        "cv2",
        "PIL",
        "Pillow",
        "mss",
        "pyautogui",
        "PySide6",
        "PyQt6",
        "PyQt5",
        "tkinter",
        "matplotlib",
        "torchvision",
        "skimage",
    }
)


def _iter_imported_roots(py_path: Path) -> set[str]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".", 1)[0])
    return roots


def test_zero_vision_or_pixel_library_imports() -> None:
    violations: list[str] = []
    for base in SCAN_DIRS:
        for py in sorted(base.rglob("*.py")):
            bad = _iter_imported_roots(py) & FORBIDDEN_VISION_IMPORTS
            if bad:
                violations.append(f"{py.relative_to(REPO_ROOT)}: {sorted(bad)}")
    assert violations == [], f"Red Line R3 violation (vision/UI imports found): {violations}"


def test_frontend_directories_stripped() -> None:
    for removed in ("studio", "site", "console", "desktop"):
        assert not (REPO_ROOT / removed).exists(), f"Frontend directory {removed}/ must be removed"


def test_strip_pixel_fields_removes_nested_pixel_keys() -> None:
    payload = {
        "id": "doc_1",
        "text": "Deterministic RFC-5869 HKDF specification note with zero image content.",
        "pixels": [255, 0, 128],
        "screenshot": "iVBORw0KGgo=",
        "nested": {
            "rgba": [1, 2, 3, 4],
            "keep": "ok",
            "items": [{"thumbnail": "abc", "title": "clean"}],
        },
    }
    cleaned, count = strip_pixel_fields(payload)
    assert count == 4
    assert cleaned["id"] == "doc_1"
    assert cleaned["nested"]["keep"] == "ok"
    assert cleaned["nested"]["items"] == [{"title": "clean"}]
    for key in FORBIDDEN_PIXEL_FIELDS:
        assert key not in cleaned
        assert key not in cleaned["nested"]
