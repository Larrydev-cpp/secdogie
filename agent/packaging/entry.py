"""Zero-pixel V2 entry point for the frozen ``secdogie-agent`` single-file executable.

Exposes the structural, accessibility-tree-only runtime (``DesktopHarness`` + 16-byte
``SDAT`` binary IPC bridge to pure-UIA ``atlas_mct`` + local ``citadel`` SNN gate +
``secdogie-life`` daemon). Never imports or launches legacy V1 screenshot/tkinter code.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
import time
from pathlib import Path

FORBIDDEN_PIXEL_MODULES = ("mss", "pyautogui", "cv2", "pytesseract")


def _bundled_born(name: str) -> Path | None:
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = []
    if meipass:
        candidates.append(Path(meipass) / "born" / name)
    candidates.append(Path.cwd() / "born" / name)
    for parent in Path(__file__).resolve().parents[:4]:
        candidates.append(parent / "born" / name)
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _zero_pixel_status() -> dict[str, object]:
    leaked = [m for m in FORBIDDEN_PIXEL_MODULES if importlib.util.find_spec(m) is not None]
    basis = _bundled_born("canonical_basis_16k.bin")
    manifest = _bundled_born("weight_manifest.json")
    return {
        "component": "secdogie-agent",
        "generation": "v2-zero-pixel",
        "zero_pixel_clean": len(leaked) == 0,
        "leaked_pixel_modules": leaked,
        "ipc_magic": "SDAT",
        "ipc_header_bytes": 16,
        "canonical_basis_bundled": basis is not None,
        "canonical_basis_bytes": basis.stat().st_size if basis is not None else 0,
        "weight_manifest_bundled": manifest is not None,
        "has_citadel": importlib.util.find_spec("secdogie_citadel") is not None,
        "has_life": importlib.util.find_spec("secdogie_life") is not None,
        "has_desktop_harness": importlib.util.find_spec("secdogie_agent.desktop_harness") is not None,
    }


def _run_bench(iterations: int = 50) -> dict[str, object]:
    from secdogie_agent import atlas
    from secdogie_agent.desktop_harness import DesktopHarness, PostVerifySpec, ShadowNode, ShadowTreeView
    from secdogie_citadel.action_gate import IntentContract, PlannedAction

    shadow = ShadowTreeView()
    path = "Window:Demo#0/ToolBar:Main#0/Button:ID_SAVE#0"
    shadow.upsert(ShadowNode(role="button", name="Save", automation_id="ID_SAVE", value="", semantic_path=path, bounds=atlas.Rect(10, 10, 80, 24), pid=1001))
    shadow.upsert(ShadowNode(role="text", name="Saved", automation_id="TXT_ST", value="saved", semantic_path="Window:Demo#0/Text:TXT_ST#1", bounds=atlas.Rect(10, 40, 100, 20), pid=1001))
    harness = DesktopHarness(platform_name=sys.platform, precipitate_threshold=1, shadow_tree=shadow)
    act = PlannedAction(kind="click", target_id="demo:save", target_name="Save", expected_observation="saved", intent=IntentContract(purpose="save", rollback="undo"))
    sel = atlas.Selector(automation_id="ID_SAVE", name="Save", role="button")
    verify = PostVerifySpec(expected_text_contains="Saved")
    harness.execute_write(act, app_id="demo", intent_key="save", selector=sel, ax_invoke_fn=lambda _s: "ok", post_verify=verify)
    samples = []
    for _ in range(max(5, iterations)):
        t0 = time.perf_counter()
        res = harness.execute_write(act, app_id="demo", intent_key="save", selector=None, ax_invoke_fn=lambda _s: "ok", post_verify=verify)
        samples.append((time.perf_counter() - t0) * 1000.0)
        assert res.ok
    samples.sort()
    p50 = statistics.median(samples)
    p99 = samples[min(len(samples) - 1, int(len(samples) * 0.99))]
    return {"iterations": len(samples), "p50_ms": round(p50, 4), "p99_ms": round(p99, 4), "under_10ms": p50 < 10.0}


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw and raw[0] == "life":
        from secdogie_life.daemon import main as life_main

        return int(life_main(raw[1:]) or 0)
    if raw and raw[0] == "mcp":
        from secdogie_citadel.mcp_guard import main as mcp_main

        return int(mcp_main(raw[1:]) or 0)
    if raw and raw[0] == "cortex":
        from secdogie_citadel.cortex.__main__ import main as cortex_main

        return int(cortex_main(raw[1:]) or 0)

    parser = argparse.ArgumentParser(
        prog="secdogie-agent",
        description="SecDogie V2 zero-pixel structural agent (ShadowSemanticTree + SDAT IPC + local SNN gate).",
    )
    parser.add_argument("--zero-pixel-check", action="store_true", help="Verify zero pixel-capture dependencies and exit 0 if clean")
    parser.add_argument("--status", action="store_true", help="Print JSON capability & bundled basis status")
    parser.add_argument("--bench", type=int, nargs="?", const=50, default=None, metavar="N", help="Run N iterations of zero-pixel DesktopHarness latency benchmark")
    parser.add_argument("--check", default="", metavar="TEXT", help="Evaluate one action intent through local 1,280-neuron SNN gate (exit 0=allow, 3=hold)")
    args = parser.parse_args(raw)

    if args.check:
        from secdogie_citadel.mcp_guard import main as mcp_main

        return int(mcp_main(["--check", args.check]) or 0)

    if args.bench is not None:
        out = _run_bench(args.bench)
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out["under_10ms"] else 1

    st = _zero_pixel_status()
    print(json.dumps(st, ensure_ascii=False, indent=2))
    if args.zero_pixel_check:
        return 0 if (st["zero_pixel_clean"] and st["has_citadel"] and st["has_life"] and st["has_desktop_harness"]) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
