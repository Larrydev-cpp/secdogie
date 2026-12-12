"""Red Line R3 (Absolute Zero Pixels) CI gate for SecDogie headless CLI core (citadel/ & life/).

Ensures:
1. No production module under ``citadel/secdogie_citadel/`` or ``life/secdogie_life/`` imports
   image/screenshot/vision libraries (PIL, cv2, mss, ImageGrab, pyautogui, pytesseract, etc.)
   or invokes screen-capture APIs.
2. ``strip_pixel_fields()`` recursively removes any pixel, screenshot, framebuffer, or
   ``data:image/`` payload without regular expressions.
"""
from __future__ import annotations

import ast
from pathlib import Path

from secdogie_citadel.cortex.provenance import strip_pixel_fields

REPO_ROOT = Path(__file__).resolve().parents[2]
SCAN_ROOTS = (
    REPO_ROOT / "citadel" / "secdogie_citadel",
    REPO_ROOT / "life" / "secdogie_life",
)

FORBIDDEN_IMAGE_MODULES: frozenset[str] = frozenset(
    {
        "PIL",
        "cv2",
        "imageio",
        "matplotlib",
        "mss",
        "pyautogui",
        "pyscreenshot",
        "pytesseract",
        "skimage",
        "torchvision",
    }
)

FORBIDDEN_CAPTURE_ATTRS: frozenset[str] = frozenset(
    {
        "ImageGrab",
        "grabWindow",
        "screenshot",
    }
)


def _imports_and_attrs(path: Path) -> tuple[set[str], set[str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    attrs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
        elif isinstance(node, ast.Attribute):
            attrs.add(node.attr)
    return mods, attrs


def test_citadel_and_life_import_zero_pixel_or_image_libraries() -> None:
    violations: list[str] = []
    for root in SCAN_ROOTS:
        if not root.exists():
            continue
        for py_file in sorted(root.rglob("*.py")):
            mods, attrs = _imports_and_attrs(py_file)
            bad_mods = sorted(mods & FORBIDDEN_IMAGE_MODULES)
            bad_attrs = sorted(attrs & FORBIDDEN_CAPTURE_ATTRS)
            if bad_mods:
                violations.append(f"{py_file.relative_to(REPO_ROOT)}: forbidden imports {bad_mods}")
            if bad_attrs:
                violations.append(f"{py_file.relative_to(REPO_ROOT)}: forbidden capture attrs {bad_attrs}")
    assert violations == []


def test_strip_pixel_fields_removes_nested_pixel_and_image_payloads() -> None:
    dirty = {
        "path": "/window/btn",
        "role": "button",
        "screenshot": "base64-blob",
        "pixel_data": [255, 128, 0],
        "nested": {
            "name": "Save",
            "frame_rgb": b"\x00\xff",
            "avatar": "data:image/png;base64,iVBORw0KGgo=",
            "children": [
                {"label": "ok", "png": "raw", "rgba": [1, 2, 3, 4]},
                "data:image/jpeg;base64,/9j/4AAQ",
            ],
        },
    }
    clean = strip_pixel_fields(dirty)
    assert clean == {
        "path": "/window/btn",
        "role": "button",
        "nested": {
            "name": "Save",
            "children": [{"label": "ok"}],
        },
    }
