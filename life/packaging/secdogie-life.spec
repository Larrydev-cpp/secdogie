# PyInstaller spec: standalone ``secdogie-life`` 24/7 ALI daemon + First-Boot Genesis binary.
# Bundles Python, secdogie_identity, secdogie_citadel, secdogie_training (Genesis streaming),
# secdogie_life, certifi CA store, and frozen 16,384-dim born/canonical_basis_16k.bin.

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
REPO = os.path.dirname(ROOT)
SOURCES = [
    os.path.join(REPO, d)
    for d in ("life", "training", "citadel", "identity")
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

hidden = (
    collect_submodules("secdogie_life")
    + collect_submodules("secdogie_training")
    + collect_submodules("secdogie_citadel")
    + collect_submodules("secdogie_identity")
    + collect_submodules("nacl")
    + ["_cffi_backend", "certifi"]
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
    excludes=[
        "torch",
        "tensorflow",
        "transformers",
        "PySide6",
        "tkinter",
        "mss",
        "pyautogui",
        "cv2",
        "PIL",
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
    name="secdogie-life",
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
