# PyInstaller spec: SecDogie Zero-Pixel V2 Agent (`secdogie-agent`).
# Bundles ONLY zero-pixel structural modules (`DesktopHarness`, pure-UIA Atlas IPC bridge,
# `secdogie_identity`, `secdogie_citadel`, `secdogie_life`, frozen 16K canonical basis).
# Strictly EXCLUDES legacy V1 screen-capture / vision-LLM deps (`mss`, `pyautogui`, `anthropic`, `cv2`).

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

PACKAGE_ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
REPO = os.path.dirname(PACKAGE_ROOT)
SOURCES = [
    os.path.join(REPO, d)
    for d in ("agent", "identity", "citadel", "life")
]

datas = collect_data_files(
    "secdogie_citadel",
    includes=["cortex/lessons/*.tsv", "cortex/exam/*.jsonl", "cortex/born/*", "cortex/born/*/*"],
)
BORN_DIR = os.path.join(REPO, "born")
for fname in ("canonical_basis_16k.bin", "weight_manifest.json"):
    fpath = os.path.join(BORN_DIR, fname)
    if os.path.isfile(fpath):
        datas.append((fpath, "born"))

try:
    datas += collect_data_files("certifi")
except Exception:
    pass

# Explicit zero-pixel agent submodules only (skip legacy V1 screen.py / mac_capture.py / hud.py).
hidden = (
    [
        "secdogie_agent",
        "secdogie_agent.atlas",
        "secdogie_agent.atlas_bridge",
        "secdogie_agent.desktop_harness",
        "secdogie_agent.frozen_runtime",
        "secdogie_agent.safety",
        "certifi",
        "_cffi_backend",
    ]
    + collect_submodules("secdogie_identity")
    + collect_submodules("secdogie_citadel")
    + collect_submodules("secdogie_life")
    + collect_submodules("nacl")
)

a = Analysis(
    ["entry.py"],
    pathex=SOURCES,
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Hard Red Line R3 boundary: never ship pixel capture or vision-LLM wrappers in release binary.
    excludes=[
        "mss",
        "pyautogui",
        "pyscreeze",
        "pymsgbox",
        "pytweening",
        "mouseinfo",
        "anthropic",
        "openai",
        "cv2",
        "PIL",
        "tkinter",
        "torch",
        "transformers",
        "PySide6",
        "secdogie_agent.screen",
        "secdogie_agent.mac_capture",
        "secdogie_agent.launcher_menu",
        "secdogie_agent.hud",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="secdogie-agent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
