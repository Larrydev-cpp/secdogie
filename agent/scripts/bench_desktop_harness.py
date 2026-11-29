"""Latency benchmark for SecDogie zero-pixel ShadowSemanticTree + O(1) UIMacroCache harness.

Verifies that end-to-end local ShadowSemanticTree read + binary IPC delta decode +
UIMacroCache O(1) path direct hit + Pre-check (action_gate 14 checks) + Act + Post-verify
runs well below the 10ms target (< 1ms typical on local RAM / Unix socket).
"""
from __future__ import annotations

import statistics
import time

from secdogie_agent import atlas
from secdogie_agent.desktop_harness import (
    IPC_MSG_SNAPSHOT_RESP,
    DesktopHarness,
    PostVerifySpec,
    ShadowNode,
    ShadowSnapshot,
    ShadowTreeView,
    decode_ipc_frame,
    decode_snapshot_resp,
    encode_ipc_frame,
    encode_snapshot_resp,
)
from secdogie_citadel.action_gate import IntentContract, PlannedAction


def run_benchmark(iterations: int = 200, tree_size: int = 500) -> dict[str, float]:
    shadow = ShadowTreeView()
    nodes = []
    for i in range(tree_size):
        nodes.append(
            ShadowNode(
                role="button" if i % 5 == 0 else "text",
                name=f"Control {i}",
                automation_id=f"ID_CTRL_{i}",
                value="ready",
                semantic_path=f"Window:App#0/Pane:Main#0/Control:ID_CTRL_{i}#{i}",
                bounds=atlas.Rect(10, 10 + i, 80, 24),
                pid=4242,
            )
        )
    target_path = "Window:App#0/Pane:Main#0/Button:ID_TARGET_SAVE#999"
    target_node = ShadowNode(
        role="button",
        name="Save Document",
        automation_id="ID_TARGET_SAVE",
        value="",
        semantic_path=target_path,
        bounds=atlas.Rect(16, 16, 100, 28),
        pid=4242,
    )
    status_node = ShadowNode(
        role="text",
        name="Document Saved",
        automation_id="TXT_STATUS",
        value="saved",
        semantic_path="Window:App#0/Text:TXT_STATUS#1000",
        bounds=atlas.Rect(16, 600, 200, 24),
        pid=4242,
    )
    nodes.extend([target_node, status_node])
    full_snap = ShadowSnapshot(version=1, pid=4242, is_delta=False, focused_path=target_path, nodes=tuple(nodes))
    shadow.apply_snapshot(full_snap)

    delta_snap = ShadowSnapshot(version=2, pid=4242, is_delta=True, focused_path=target_path, nodes=(status_node,))
    delta_wire = encode_ipc_frame(IPC_MSG_SNAPSHOT_RESP, encode_snapshot_resp(delta_snap), req_id=1)

    harness = DesktopHarness(platform_name="Windows", precipitate_threshold=1, shadow_tree=shadow)
    act = PlannedAction(
        kind="click",
        target_id="app:save",
        target_name="Save Document",
        expected_observation="Document Saved status shown",
        intent=IntentContract(purpose="save_document", rollback="revert saved file"),
    )
    verify = PostVerifySpec(expected_text_contains="Document Saved")
    sel = atlas.Selector(automation_id="ID_TARGET_SAVE", name="Save Document", role="button")

    # Warmup to precipitate 152B UIMacroRecord with deterministic semantic_path
    warm = harness.execute_write(
        act, app_id="app", intent_key="save_document", selector=sel,
        ax_invoke_fn=lambda _s: "UIA InvokePattern::Invoke",
        post_verify=verify,
    )
    assert warm.ok is True

    shadow_read_ms: list[float] = []
    ipc_delta_ms: list[float] = []
    e2e_macro_ms: list[float] = []

    for _ in range(iterations):
        # 1. O(1) ShadowTree path read
        t0 = time.perf_counter()
        hit = shadow.find_by_path(target_path)
        shadow_read_ms.append((time.perf_counter() - t0) * 1000.0)
        assert hit is not None

        # 2. Binary IPC incremental delta decode + merge
        t1 = time.perf_counter()
        _, _, payload = decode_ipc_frame(delta_wire)
        shadow.apply_snapshot(decode_snapshot_resp(payload))
        ipc_delta_ms.append((time.perf_counter() - t1) * 1000.0)

        # 3. Full closed-loop: Pre-check (action_gate 14 checks) + O(1) UIMacroCache hit + Act + Post-verify
        t2 = time.perf_counter()
        res = harness.execute_write(
            act, app_id="app", intent_key="save_document", selector=None,
            ax_invoke_fn=lambda _s: "UIA InvokePattern::Invoke",
            post_verify=verify,
        )
        e2e_macro_ms.append((time.perf_counter() - t2) * 1000.0)
        assert res.ok is True and res.path_cache_hit is True

    def pct(vals: list[float], p: float) -> float:
        s = sorted(vals)
        idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
        return s[idx]

    return {
        "tree_nodes": float(len(shadow)),
        "shadow_read_p50_ms": statistics.median(shadow_read_ms),
        "shadow_read_p99_ms": pct(shadow_read_ms, 99),
        "ipc_delta_p50_ms": statistics.median(ipc_delta_ms),
        "ipc_delta_p99_ms": pct(ipc_delta_ms, 99),
        "e2e_macro_p50_ms": statistics.median(e2e_macro_ms),
        "e2e_macro_p95_ms": pct(e2e_macro_ms, 95),
        "e2e_macro_p99_ms": pct(e2e_macro_ms, 99),
        "e2e_macro_max_ms": max(e2e_macro_ms),
    }


def main() -> int:
    stats = run_benchmark()
    print(f"ShadowSemanticTree size: {int(stats['tree_nodes'])} nodes")
    print(
        f"  O(1) ShadowTree path read : p50={stats['shadow_read_p50_ms']:.4f} ms  "
        f"p99={stats['shadow_read_p99_ms']:.4f} ms"
    )
    print(
        f"  Binary IPC delta merge    : p50={stats['ipc_delta_p50_ms']:.4f} ms  "
        f"p99={stats['ipc_delta_p99_ms']:.4f} ms"
    )
    print(
        f"  E2E Pre-check+Macro+Verify: p50={stats['e2e_macro_p50_ms']:.4f} ms  "
        f"p95={stats['e2e_macro_p95_ms']:.4f} ms  "
        f"p99={stats['e2e_macro_p99_ms']:.4f} ms  "
        f"max={stats['e2e_macro_max_ms']:.4f} ms"
    )
    assert stats["shadow_read_p99_ms"] < 1.0, "ShadowTree read exceeded 1ms budget"
    assert stats["e2e_macro_p99_ms"] < 10.0, "E2E Macro closed-loop exceeded 10ms budget"
    print("PASS: All zero-pixel desktop harness latency budgets (< 1ms read, < 10ms E2E) satisfied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
