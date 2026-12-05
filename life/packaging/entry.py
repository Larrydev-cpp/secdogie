"""Frozen entry point for the standalone ``secdogie-life`` 24/7 ALI daemon executable.

Automatically points ``--basis`` and ``--manifest`` at the bundled ``born/`` files
inside PyInstaller's ``_MEIPASS`` when the caller relies on the defaults outside a
repository checkout, while keeping all user shards and checkpoints in a writable
directory under ``--shards-dir`` (default ``~/.secdogie/born``).
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path


def _bundled_born(filename: str) -> Path | None:
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = []
    if meipass:
        candidates.append(Path(meipass) / "born" / filename)
    candidates.append(Path(sys.executable).resolve().parent / "born" / filename)
    candidates.append(Path.cwd() / "born" / filename)
    for parent in Path(__file__).resolve().parents[:4]:
        candidates.append(parent / "born" / filename)
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    def has_flag(name: str) -> bool:
        return any(a == name or a.startswith(name + "=") for a in raw)

    # Ensure frozen builds find bundled canonical_basis_16k.bin & writable shards dir by default.
    if getattr(sys, "frozen", False):
        default_shards = Path.home() / ".secdogie" / "born"
        if not has_flag("--shards-dir") and not (Path.cwd() / "born").is_dir():
            default_shards.mkdir(parents=True, exist_ok=True)
            raw.extend(["--shards-dir", str(default_shards)])
        if not has_flag("--basis") and not (Path.cwd() / "born" / "canonical_basis_16k.bin").is_file():
            bundled = _bundled_born("canonical_basis_16k.bin")
            if bundled is not None:
                raw.extend(["--basis", str(bundled)])
        if not has_flag("--manifest") and not (Path.cwd() / "born" / "weight_manifest.json").is_file():
            bundled_m = _bundled_born("weight_manifest.json")
            if bundled_m is not None:
                default_shards.mkdir(parents=True, exist_ok=True)
                writable_m = default_shards / "weight_manifest.json"
                if not writable_m.exists():
                    try:
                        shutil.copy2(bundled_m, writable_m)
                    except OSError:
                        writable_m = bundled_m
                raw.extend(["--manifest", str(writable_m)])

    from secdogie_life.daemon import main as daemon_main

    return int(daemon_main(raw) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
