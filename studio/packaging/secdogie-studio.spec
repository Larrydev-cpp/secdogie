# PyInstaller spec: SecDogie Studio V2 (Tidal Coral native Qt Quick, zero WebEngine).
# Bundles Python, PySide6 (QtQuick + QtWidgets for OS status bar tray), resident Node,
# 24/7 LifeDaemon (secdogie_life), First-Boot Genesis single-pass streaming engine
# (secdogie_training), frozen 16,384-dim canonical_basis_16k.bin, certifi CA store,
# and Ocean Coral window/tray icons. UPX stays off to prevent AV false positives.

import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
REPO = os.path.dirname(ROOT)
SOURCES = [
    os.path.join(REPO, d)
    for d in ("studio", "node", "dialogue", "citadel", "policy", "transport", "identity", "life", "training")
]
WINDOWED = sys.platform in ("win32", "darwin")  # no console window behind the app

datas = collect_data_files(
    "secdogie_studio",
    includes=[
        "qml/*.qml",
        "qml/qmldir",
        "qml/*.png",
        "qml/*.jpg",
        "qml/*.webp",
        "qml/*.svg",
        "qml/shaders/*.qsb",
        "qml/fonts/*.ttf",
        "qml/fonts/*.txt",
        "qml/aesper/*.qml",
        "qml/aesper/qmldir",
        "pairpage/*.html",
        "pairpage/*.js",
        "pairpage/*.css",
        "pairpage/client/*.js",
    ],
)
# Shipped Gen-1 spiking prefrontal cortex (lessons, frozen exam, born lineage).
datas += collect_data_files(
    "secdogie_citadel",
    includes=["cortex/lessons/*.tsv", "cortex/exam/*.jsonl", "cortex/born/*", "cortex/born/*/*"],
)
# Frozen 16,384-dim global canonical basis & external shard manifest (SDBAS16K, ~807 KiB).
BORN_DIR = os.path.join(REPO, "born")
for fname in ("canonical_basis_16k.bin", "weight_manifest.json"):
    fpath = os.path.join(BORN_DIR, fname)
    if os.path.isfile(fpath):
        datas.append((fpath, "born"))

# Bundle Ocean Coral icons explicitly so QSystemTrayIcon & window chrome are never null.
ICON_DIR = os.path.join(SPECPATH, "icons")
for iname in ("secdogie-studio-256.png", "secdogie-studio.png", "secdogie-studio.svg"):
    ipath = os.path.join(ICON_DIR, iname)
    if os.path.isfile(ipath):
        datas.append((ipath, "icons"))

# TLS root CA bundle for reliable zero-key web lookup & Genesis HTTPS streaming in frozen apps.
try:
    datas += collect_data_files("certifi")
except Exception:
    pass

hidden = (
    collect_submodules("secdogie_studio")
    + collect_submodules("secdogie_node")
    + collect_submodules("secdogie_citadel")
    + collect_submodules("secdogie_transport")
    + collect_submodules("secdogie_life")
    + collect_submodules("secdogie_training")
    # System tray (QSystemTrayIcon / QMenu / QApplication) is imported lazily inside app.py
    + ["PySide6.QtWidgets", "PySide6.QtSvg", "certifi"]
    # PyNaCl loads C bindings via cffi
    + collect_submodules("nacl")
    + ["_cffi_backend"]
    # WebRTC direct peer links
    + collect_submodules("aiortc")
    + collect_submodules("aioice")
    + collect_submodules("websockets")
)
datas += collect_data_files("aiortc")
ICON = os.path.join(ICON_DIR, "secdogie-studio.ico" if sys.platform == "win32" else "secdogie-studio.png")

a = Analysis(
    ["entry.py"],
    pathex=SOURCES,
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Zero WebEngine, zero GPU frameworks, zero pixel-capture libraries (Red Line R3).
    excludes=[
        "tkinter",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore",
        "torch",
        "tensorflow",
        "transformers",
        "mss",
        "pyautogui",
        "cv2",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="secdogie-studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=not WINDOWED,
    icon=ICON,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, upx_exclude=[], name="secdogie-studio")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="rufa.app",
        icon=ICON,
        bundle_identifier="dev.secdogie.studio",
        info_plist={
            "CFBundleName": "rufa",
            "CFBundleDisplayName": "rufa",
            "CFBundleShortVersionString": "1.1.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
