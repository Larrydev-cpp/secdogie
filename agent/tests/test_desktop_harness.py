"""Unit tests for Module 5: Desktop Harness Closed-Loop (3-Tier Perception, Pre-check/Act/Post-verify, Rollback, 152B UI Macros)."""
from __future__ import annotations

import pytest
from secdogie_agent import atlas
from secdogie_agent.desktop_harness import (
    DISPATCH_AX_API,
    DISPATCH_CLI_MCP,
    DISPATCH_UI_MACRO,
    TIER_ATLAS_MEM,
    TIER_CLI_MCP,
    TIER_NATIVE_AX,
    DesktopHarness,
    PerceptionBundle,
    PostVerifySpec,
    gate2_six_digit_code,
    native_ax_backend_name,
)


def _citadel_types():
    action_gate = pytest.importorskip("secdogie_citadel.action_gate")
    return action_gate.GateContext, action_gate.IntentContract, action_gate.PlannedAction


def _identity_and_authz():
    authz = pytest.importorskip("secdogie_citadel.authz")
    ident = pytest.importorskip("secdogie_identity")
    return authz.action_hash, authz.create_authorization, ident.Allowlist, ident.Identity


def _tok(
    pid: int = 2000,
    image: str = "editor.exe",
    *,
    integrity: str = "medium",
    ppl: bool = False,
    ti: bool = False,
    system: bool = False,
) -> atlas.TokenSnapshot:
    return atlas.TokenSnapshot(
        pid=pid,
        image=image,
        integrity=integrity,
        system=system,
        protected_process=ppl,
        trusted_installer=ti,
    )


def test_three_tier_perception_priority_and_ppl_kernel_hard_refusal():
    assert native_ax_backend_name("Windows") == "windows_uia"
    assert native_ax_backend_name("Darwin") == "macos_ax"
    assert native_ax_backend_name("Linux") == "linux_atspi2"

    harness = DesktopHarness(platform_name="Linux", clock=lambda: 100.0)
    harness.register_cli_mcp(
        "git.status",
        lambda args: {"clean": True},
        state_reader=lambda: {"branch": "main"},
    )
    me = _tok(pid=100, image="secdogie")
    target = _tok(pid=200, image="gedit")

    # Tier 1 wins when native AX controls are present
    b1 = harness.perceive(
        ax_snapshot_fn=lambda: [atlas.ControlNode(role="button", name="Save", automation_id="BTN_SAVE")],
        self_tok=me,
        target_tok=target,
        window_title="notes.md - gedit",
        raw_mem=b"\x00\x00" + "Unsaved draft".encode("utf-16-le") + b"\x00\x00",
        cli_mcp_key="git.status",
    )
    assert b1.allowed is True and b1.read_only is True
    assert b1.tier_used == TIER_NATIVE_AX
    assert b1.tiers_consulted == (TIER_NATIVE_AX, TIER_ATLAS_MEM, TIER_CLI_MCP)
    assert b1.has_control(atlas.Selector(automation_id="BTN_SAVE"))

    # Tier 2 (Atlas read-only memory) takes over when AX tree is empty
    b2 = harness.perceive(
        ax_snapshot_fn=lambda: [],
        self_tok=me,
        target_tok=target,
        raw_mem=b"\x00\x00" + "Hidden canvas string".encode("utf-16-le") + b"\x00\x00",
    )
    assert b2.allowed is True and b2.tier_used == TIER_ATLAS_MEM

    # Tier 3 (CLI/MCP state) when AX & memory are empty
    b3 = harness.perceive(ax_snapshot_fn=lambda: [], cli_mcp_key="git.status")
    assert b3.allowed is True and b3.tier_used == TIER_CLI_MCP
    assert b3.cli_mcp_state["branch"] == "main"

    # Hard refusal on PPL, kernel images, and memory write bits
    for forbidden in (
        _tok(pid=4, image="System", integrity="system", system=True),
        _tok(pid=5, image="ntoskrnl.exe", integrity="medium"),
        _tok(pid=6, image="kernel_task", integrity="medium"),
        _tok(pid=7, image="lsass.exe", integrity="medium", ppl=True),
        _tok(pid=8, image="MsMpEng.exe", integrity="medium", ppl=True),
    ):
        refused = harness.perceive(self_tok=me, target_tok=forbidden, raw_mem="secret".encode("utf-16-le"))
        assert refused.allowed is False and refused.controls == ()

    write_refused = harness.perceive(
        self_tok=me,
        target_tok=target,
        desired_access=atlas.PROCESS_VM_READ | atlas.PROCESS_VM_WRITE,
    )
    assert write_refused.allowed is False


def test_cli_mcp_direct_interface_skips_mouse_click_simulation():
    _, IntentContract, PlannedAction = _citadel_types()
    harness = DesktopHarness(platform_name="Linux")
    called = {"cli": 0, "ax": 0}
    harness.register_cli_mcp("notes.save", lambda args: (called.__setitem__("cli", called["cli"] + 1) or "saved-via-cli"))

    act = PlannedAction(
        kind="click",
        target_id="btn:save",
        target_name="Save",
        expected_observation="document saved indicator visible",
        intent=IntentContract(purpose="save_notes", rollback="restore previous revision"),
    )
    res = harness.execute_write(
        act,
        app_id="notes",
        intent_key="notes.save",
        selector=atlas.Selector(automation_id="BTN_SAVE"),
        ax_invoke_fn=lambda sel: called.__setitem__("ax", called["ax"] + 1),
        perceive_post_fn=lambda: PerceptionBundle(
            tier_used=TIER_CLI_MCP,
            ax_backend="linux_atspi2",
            cli_mcp_state={"status": "saved"},
        ),
        post_verify=PostVerifySpec(expected_text_contains="saved"),
    )
    assert res.ok is True
    assert res.status == "passed"
    assert res.dispatch_mode == DISPATCH_CLI_MCP
    assert res.mouse_simulated is False
    assert called["cli"] == 1 and called["ax"] == 0


def test_irreversible_write_requires_gate2_phone_ed25519_signature_and_6digit_code():
    GateContext, IntentContract, PlannedAction = _citadel_types()
    action_hash, create_authorization, Allowlist, Identity = _identity_and_authz()
    harness = DesktopHarness(platform_name="Windows")
    operator = Identity.generate()
    node = Identity.generate()
    operators = Allowlist({operator.did})

    executed = []
    harness.register_cli_mcp("disk.wipe_file", lambda args: executed.append(args) or "deleted")

    act = PlannedAction(
        kind="delete",
        target_id="file:/tmp/archive.zip",
        target_name="archive.zip",
        high_risk=True,
        expected_observation="archive.zip removed from listing",
        intent=IntentContract(purpose="purge_old_archive", irreversible=True),
    )
    ctx_unsigned = GateContext(
        operators=operators,
        subject_did=node.did,
        active_goal_ids=frozenset({"purge_old_archive"}),
    )

    # 1. Missing Ed25519 signature -> hard blocked BEFORE Act
    r_no_sig = harness.execute_write(
        act,
        app_id="files",
        intent_key="disk.wipe_file",
        gate_context=ctx_unsigned,
        challenge_id="ch-9001",
    )
    assert r_no_sig.ok is False
    assert r_no_sig.status == "blocked_signature"
    assert r_no_sig.needs_signature is True
    assert len(r_no_sig.six_digit_code) == 6
    assert executed == []

    # 2. Valid Ed25519 signature, WRONG 6-digit phone verification code -> still blocked!
    token = create_authorization(operator, act, subject_did=node.did, ttl=60.0)
    ctx_signed = GateContext(
        authorization=token,
        operators=operators,
        subject_did=node.did,
        active_goal_ids=frozenset({"purge_old_archive"}),
    )
    r_bad_6d = harness.execute_write(
        act,
        app_id="files",
        intent_key="disk.wipe_file",
        gate_context=ctx_signed,
        challenge_id="ch-9001",
        six_digit_code="000000" if r_no_sig.six_digit_code != "000000" else "999999",
    )
    assert r_bad_6d.ok is False and r_bad_6d.status == "blocked_signature"
    assert executed == []

    # 3. Valid Ed25519 signature + matching 6-digit code -> Pre-check, Act, and Post-verify pass!
    good_code = gate2_six_digit_code(action_hash(act), "ch-9001")
    r_ok = harness.execute_write(
        act,
        app_id="files",
        intent_key="disk.wipe_file",
        gate_context=ctx_signed,
        challenge_id="ch-9001",
        six_digit_code=good_code,
        perceive_post_fn=lambda: PerceptionBundle(
            tier_used=TIER_NATIVE_AX,
            ax_backend="windows_uia",
            controls=(),
            cli_mcp_state={"status": "deleted"},
        ),
        post_verify=PostVerifySpec(expected_control_absent=atlas.Selector(name="archive.zip")),
    )
    assert r_ok.ok is True and r_ok.status == "passed" and r_ok.post_verified is True
    assert len(executed) == 1


def test_post_verify_failure_triggers_automatic_rollback_and_abort():
    _, IntentContract, PlannedAction = _citadel_types()
    harness = DesktopHarness(platform_name="macOS")
    rollback_calls = []

    act = PlannedAction(
        kind="click",
        target_id="btn:apply_theme",
        target_name="Apply",
        expected_observation="status badge reads Applied",
        intent=IntentContract(purpose="apply_settings", rollback="click Revert button"),
    )

    # Reversible write whose post-verify assertion FAILS -> auto-rollback!
    res_rb = harness.execute_write(
        act,
        app_id="settings",
        intent_key="apply_settings",
        selector=atlas.Selector(automation_id="BTN_APPLY"),
        ax_invoke_fn=lambda sel: "clicked",
        perceive_post_fn=lambda: PerceptionBundle(
            tier_used=TIER_NATIVE_AX,
            ax_backend="macos_ax",
            controls=(atlas.ControlNode(role="statictext", name="Error: invalid option"),),
        ),
        post_verify=PostVerifySpec(expected_text_contains="Applied"),
        rollback_fn=lambda pre, post: rollback_calls.append(post) or True,
    )
    assert res_rb.ok is False
    assert res_rb.status == "rolled_back"
    assert res_rb.post_verified is False
    assert res_rb.rolled_back is True
    assert len(rollback_calls) == 1
    assert len(harness.macros) == 0  # failed action is NEVER precipitated into a UI macro

    # Without rollback_fn -> aborts cleanly
    act2 = PlannedAction(
        kind="click",
        target_id="btn:sync",
        target_name="Sync",
        expected_observation="Synced badge visible",
        intent=IntentContract(purpose="sync_now", rollback="cancel sync"),
    )
    res_abort = harness.execute_write(
        act2,
        app_id="settings",
        intent_key="sync_now",
        selector=atlas.Selector(automation_id="BTN_SYNC"),
        ax_invoke_fn=lambda sel: "clicked",
        perceive_post_fn=lambda: PerceptionBundle(tier_used=TIER_NATIVE_AX, ax_backend="macos_ax", controls=()),
        post_verify=PostVerifySpec(expected_control_present=atlas.Selector(name="Synced")),
        rollback_fn=None,
    )
    assert res_abort.ok is False
    assert res_abort.status == "aborted"
    assert res_abort.rolled_back is False


def test_ui_macro_precipitation_into_152_byte_concrete_trace_and_direct_hit():
    _, IntentContract, PlannedAction = _citadel_types()
    harness = DesktopHarness(platform_name="Windows", precipitate_threshold=2)
    invoked_selectors: list[atlas.Selector] = []

    act = PlannedAction(
        kind="click",
        target_id="cad:zoom_extents",
        target_name="Zoom Extents",
        expected_observation="viewport zoomed to extents",
        intent=IntentContract(purpose="zoom_extents", rollback="zoom previous"),
    )
    def post_ok():
        return PerceptionBundle(
            tier_used=TIER_NATIVE_AX,
            ax_backend="windows_uia",
            controls=(atlas.ControlNode(role="status", name="Zoom Extents Done"),),
        )
    verify = PostVerifySpec(expected_text_contains="Zoom Extents Done")
    sel = atlas.Selector(automation_id="ID_ZOOM_EXTENTS", name="Zoom Extents", role="button")

    # Run 1: executes via OS AX API (below threshold -> not precipitated yet)
    r1 = harness.execute_write(
        act, app_id="cad", intent_key="zoom_extents", selector=sel,
        ax_invoke_fn=lambda s: invoked_selectors.append(s) or "ok",
        perceive_post_fn=post_ok, post_verify=verify,
    )
    assert r1.ok is True and r1.dispatch_mode == DISPATCH_AX_API and r1.precipitated_macro_id == ""
    assert len(harness.macros) == 0

    # Run 2: hits threshold=2 -> precipitates into a 152-byte ConcreteTrace UI macro!
    r2 = harness.execute_write(
        act, app_id="cad", intent_key="zoom_extents", selector=sel,
        ax_invoke_fn=lambda s: invoked_selectors.append(s) or "ok",
        perceive_post_fn=post_ok, post_verify=verify,
    )
    assert r2.ok is True and r2.precipitated_macro_id != ""
    assert len(harness.macros) == 1
    macro = harness.macros.lookup(app_id="cad", intent_key="zoom_extents")
    assert macro is not None and len(macro.trace_bytes) == 152

    # Run 3: no selector supplied -> hits precipitated 152-byte UI macro directly without re-exploring!
    r3 = harness.execute_write(
        act, app_id="cad", intent_key="zoom_extents", selector=None,
        ax_invoke_fn=lambda s: invoked_selectors.append(s) or "ok",
        perceive_post_fn=post_ok, post_verify=verify,
    )
    assert r3.ok is True
    assert r3.dispatch_mode == DISPATCH_UI_MACRO
    assert r3.used_macro_id == macro.macro_id
    assert invoked_selectors[-1] == sel
    assert harness.status_summary()["precipitatedMacros"] == 1
    assert harness.status_summary()["macroDirectHits"] == 1


def test_binary_ipc_codec_and_resident_unix_socket_roundtrip(tmp_path):
    import os
    import socket
    import struct
    import threading

    from secdogie_agent.desktop_harness import (
        IPC_HEADER_BYTES,
        IPC_HEADER_FMT,
        IPC_MSG_FIND_PATH_REQ,
        IPC_MSG_FIND_PATH_RESP,
        IPC_MSG_INVOKE_REQ,
        IPC_MSG_INVOKE_RESP,
        IPC_MSG_PING,
        IPC_MSG_PONG,
        IPC_MSG_SNAPSHOT_REQ,
        IPC_MSG_SNAPSHOT_RESP,
        IPC_OP_INVOKE,
        AtlasIpcClient,
        InputBlockedError,
        ShadowNode,
        ShadowSnapshot,
        ShadowTreeView,
        decode_find_path_resp,
        decode_invoke_resp,
        decode_ipc_frame,
        decode_snapshot_resp,
        encode_find_path_req,
        encode_invoke_req,
        encode_ipc_frame,
        encode_snapshot_resp,
        pack_shadow_node,
    )

    node = ShadowNode(
        role="button",
        name="Export PDF",
        automation_id="BTN_EXPORT_PDF",
        value="ready",
        semantic_path="Window:CAD#0/ToolBar:Top#0/Button:BTN_EXPORT_PDF#0",
        bounds=atlas.Rect(12, 24, 96, 28),
        pid=4242,
        hwnd=0xABCD,
        enabled=True,
    )
    snap = ShadowSnapshot(
        version=7,
        pid=4242,
        is_delta=False,
        focused_path=node.semantic_path,
        nodes=(node,),
    )

    # Pure codec round-trip (works on all OSes including Windows)
    wire = encode_ipc_frame(IPC_MSG_SNAPSHOT_RESP, encode_snapshot_resp(snap), req_id=99)
    mtype, rid, payload = decode_ipc_frame(wire)
    assert mtype == IPC_MSG_SNAPSHOT_RESP and rid == 99
    decoded = decode_snapshot_resp(payload)
    assert decoded.version == 7 and decoded.pid == 4242 and decoded.is_delta is False
    assert decoded.focused_path == node.semantic_path
    assert len(decoded.nodes) == 1 and decoded.nodes[0] == node

    # FindPath & Invoke payload codecs
    fp_req = encode_find_path_req(node.semantic_path)
    assert node.semantic_path.encode() in fp_req
    found_node = decode_find_path_resp(b"\x01" + pack_shadow_node(node))
    assert found_node == node
    assert decode_find_path_resp(b"\x00") is None

    inv_req = encode_invoke_req(IPC_OP_INVOKE, node.semantic_path, pid=4242, value="v1")
    assert node.semantic_path.encode() in inv_req
    inv_blocked_payload = struct.pack("<BBBH", 13, 1, 0, len(b"UIPI blocked")) + b"UIPI blocked"
    inv_decoded = decode_invoke_resp(inv_blocked_payload)
    assert inv_decoded["input_blocked"] is True and inv_decoded["ok"] is False

    # Live resident Unix Domain Socket round-trip on POSIX (Linux / macOS)
    if hasattr(socket, "AF_UNIX") and os.name != "nt":
        sock_path = str(tmp_path / "atlas_test.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(sock_path)
        srv.listen(4)
        stop = threading.Event()

        def serve():
            srv.settimeout(0.2)
            while not stop.is_set():
                try:
                    conn, _ = srv.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                with conn:
                    hdr = conn.recv(IPC_HEADER_BYTES)
                    if len(hdr) < IPC_HEADER_BYTES:
                        continue
                    _, _, mt, rq, pl = struct.unpack_from(IPC_HEADER_FMT, hdr, 0)
                    _ = conn.recv(pl) if pl else b""
                    if mt == IPC_MSG_PING:
                        conn.sendall(encode_ipc_frame(IPC_MSG_PONG, b"atlas-shadow-v1", req_id=rq))
                    elif mt == IPC_MSG_SNAPSHOT_REQ:
                        conn.sendall(encode_ipc_frame(IPC_MSG_SNAPSHOT_RESP, encode_snapshot_resp(snap), req_id=rq))
                    elif mt == IPC_MSG_FIND_PATH_REQ:
                        conn.sendall(encode_ipc_frame(IPC_MSG_FIND_PATH_RESP, b"\x01" + pack_shadow_node(node), req_id=rq))
                    elif mt == IPC_MSG_INVOKE_REQ:
                        conn.sendall(encode_ipc_frame(IPC_MSG_INVOKE_RESP, inv_blocked_payload, req_id=rq))

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        try:
            client = AtlasIpcClient(sock_path, timeout_s=1.0)
            assert client.ping() == "atlas-shadow-v1"
            live_snap = client.fetch_snapshot(pid=4242, since_version=0)
            assert live_snap.version == 7 and live_snap.nodes[0].automation_id == "BTN_EXPORT_PDF"
            view = ShadowTreeView()
            view.apply_snapshot(live_snap)
            assert view.find_by_path(node.semantic_path) == node
            assert client.find_by_path(node.semantic_path) == node
            with pytest.raises(InputBlockedError):
                client.invoke(IPC_OP_INVOKE, node.semantic_path, pid=4242)
        finally:
            stop.set()
            srv.close()
            t.join(timeout=2.0)


def test_zero_pixel_red_line_static_scan_across_native_atlas_and_agent():
    """Absolute zero-pixel red line: forbid GDI/DXGI/WGC/ScreenCaptureKit pixel APIs
    across native/atlas/ and agent/secdogie_agent/, plus CGWindowListCreateImage in
    native/atlas/ and the desktop harness modules."""
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    atlas_root = repo_root / "native" / "atlas"
    agent_pkg = repo_root / "agent" / "secdogie_agent"

    forbidden_universal = (
        "BitBlt",
        "GetDIBits",
        "PrintWindow",
        "CreateCompatibleBitmap",
        "IDXGIOutputDuplication",
        "GraphicsCapture",
        "Windows.Graphics.Capture",
        "ScreenCaptureKit",
    )
    forbidden_atlas_extra = ("CGWindowListCreateImage", "CGRequestScreenCaptureAccess")

    # 1. Scan ALL C++ headers and sources under native/atlas/{include,src}
    atlas_files = list((atlas_root / "include").glob("*.h")) + list((atlas_root / "src").glob("*.cpp"))
    assert len(atlas_files) >= 15
    for fpath in atlas_files:
        src = fpath.read_text(encoding="utf-8")
        for tok in forbidden_universal + forbidden_atlas_extra:
            assert tok not in src, f"Forbidden pixel API {tok!r} found in {fpath}"

    # 2. Scan ALL Python sources under agent/secdogie_agent/
    py_files = list(agent_pkg.rglob("*.py"))
    assert len(py_files) >= 10
    for fpath in py_files:
        src = fpath.read_text(encoding="utf-8")
        for tok in forbidden_universal:
            assert tok not in src, f"Forbidden pixel API {tok!r} found in {fpath}"

    # 3. Strict zero-pixel scan on desktop_harness.py, atlas.py, and atlas_bridge.py
    for name in ("desktop_harness.py", "atlas.py", "atlas_bridge.py"):
        src = (agent_pkg / name).read_text(encoding="utf-8")
        for tok in forbidden_atlas_extra + ("ImageGrab", "pyautogui"):
            assert tok not in src, f"Forbidden capture token {tok!r} found in {name}"


def test_input_blocked_surfaces_explicit_error_and_never_fakes_success():
    _, IntentContract, PlannedAction = _citadel_types()
    from secdogie_agent.desktop_harness import InputBlockedError

    harness = DesktopHarness(platform_name="Windows")
    act = PlannedAction(
        kind="click",
        target_id="btn:elevated_ok",
        target_name="OK",
        expected_observation="dialog closed",
        intent=IntentContract(purpose="confirm_dialog", rollback="reopen dialog"),
    )

    # 1. Raising InputBlockedError (e.g. UIPI / AXIsProcessTrusted() == False)
    def uipi_blocked(_sel):
        raise InputBlockedError("SendInput blocked by UIPI boundary")

    res_exc = harness.execute_write(
        act,
        app_id="sysdialog",
        intent_key="confirm_ok",
        selector=atlas.Selector(automation_id="BTN_OK", name="OK", role="button"),
        ax_invoke_fn=uipi_blocked,
    )
    assert res_exc.ok is False
    assert res_exc.status == "input_blocked"
    assert res_exc.input_blocked is True
    assert "UIPI" in res_exc.reason
    assert len(harness.macros) == 0

    # 2. Dict payload {"input_blocked": True} also never fakes success
    res_dict = harness.execute_write(
        act,
        app_id="macapp",
        intent_key="confirm_ok",
        selector=atlas.Selector(automation_id="BTN_OK", name="OK", role="button"),
        ax_invoke_fn=lambda _sel: {"ok": False, "input_blocked": True, "detail": "AXIsProcessTrusted() == false"},
    )
    assert res_dict.ok is False
    assert res_dict.status == "input_blocked"
    assert res_dict.input_blocked is True
    assert harness.status_summary()["inputBlockedCount"] == 2


def test_shadow_tree_o1_macro_direct_hit_stale_path_refresh_and_under_10ms_latency():
    import time

    _, IntentContract, PlannedAction = _citadel_types()
    from secdogie_agent.desktop_harness import ShadowNode, ShadowTreeView

    shadow = ShadowTreeView()
    path_v1 = "Window:CAD#0/ToolBar:Top#0/Button:ID_ZOOM#0"
    btn_v1 = ShadowNode(
        role="button",
        name="Zoom Extents",
        automation_id="ID_ZOOM",
        value="",
        semantic_path=path_v1,
        bounds=atlas.Rect(10, 10, 90, 26),
        pid=9001,
    )
    status_node = ShadowNode(
        role="text",
        name="Zoomed",
        automation_id="TXT_STATUS",
        value="zoomed",
        semantic_path="Window:CAD#0/Text:TXT_STATUS#1",
        bounds=atlas.Rect(10, 500, 200, 20),
        pid=9001,
    )
    shadow.upsert(btn_v1)
    shadow.upsert(status_node)

    harness = DesktopHarness(platform_name="Windows", precipitate_threshold=1, shadow_tree=shadow)
    act = PlannedAction(
        kind="click",
        target_id="cad:zoom",
        target_name="Zoom Extents",
        expected_observation="viewport shows Zoomed status",
        intent=IntentContract(purpose="zoom_extents", rollback="zoom previous"),
    )
    sel = atlas.Selector(automation_id="ID_ZOOM", name="Zoom Extents", role="button")
    verify = PostVerifySpec(expected_text_contains="Zoomed")

    # 1. Warmup precipitates 152B UIMacroRecord with deterministic locating chain
    r1 = harness.execute_write(
        act, app_id="cad", intent_key="zoom_extents", selector=sel,
        ax_invoke_fn=lambda _s: "UIA InvokePattern::Invoke",
        post_verify=verify,
    )
    assert r1.ok is True and r1.precipitated_macro_id != ""
    macro = harness.macros.lookup(app_id="cad", intent_key="zoom_extents")
    assert macro is not None and len(macro.trace_bytes) == 152
    assert macro.semantic_path == path_v1 and macro.control_type == "button" and len(macro.name_digest) == 12

    # 2. Hot O(1) ShadowTreeView path direct hit — end-to-end local latency MUST be < 10ms!
    import statistics

    samples_ms: list[float] = []
    r2 = r1
    for _ in range(10):
        t0 = time.perf_counter()
        r2 = harness.execute_write(
            act, app_id="cad", intent_key="zoom_extents", selector=None,
            ax_invoke_fn=lambda _s: "UIA InvokePattern::Invoke",
            post_verify=verify,
        )
        samples_ms.append((time.perf_counter() - t0) * 1000.0)
    median_ms = statistics.median(samples_ms)
    assert r2.ok is True
    assert r2.dispatch_mode == DISPATCH_UI_MACRO
    assert r2.path_cache_hit is True and r2.path_refreshed is False
    assert r2.resolved_path == path_v1
    assert median_ms < 10.0, f"O(1) ShadowTree + UIMacroCache median write took {median_ms:.2f}ms (>= 10ms)"

    # 3. Relocate control in ShadowTree (cached path becomes stale) -> auto-fallback & refresh!
    path_v2 = "Window:CAD#0/Ribbon:Home#1/Button:ID_ZOOM#0"
    shadow.remove_path(path_v1)
    shadow.upsert(
        ShadowNode(
            role="button",
            name="Zoom Extents",
            automation_id="ID_ZOOM",
            semantic_path=path_v2,
            bounds=atlas.Rect(40, 12, 90, 26),
            pid=9001,
        )
    )
    r3 = harness.execute_write(
        act, app_id="cad", intent_key="zoom_extents", selector=None,
        ax_invoke_fn=lambda _s: "UIA InvokePattern::Invoke",
        post_verify=verify,
    )
    assert r3.ok is True
    assert r3.path_cache_hit is False and r3.path_refreshed is True
    assert r3.resolved_path == path_v2
    assert harness.macros.lookup(app_id="cad", intent_key="zoom_extents").semantic_path == path_v2

    # 4. Subsequent invocation hits the refreshed path_v2 directly in O(1)!
    r4 = harness.execute_write(
        act, app_id="cad", intent_key="zoom_extents", selector=None,
        ax_invoke_fn=lambda _s: "UIA InvokePattern::Invoke",
        post_verify=verify,
    )
    assert r4.ok is True and r4.path_cache_hit is True and r4.resolved_path == path_v2


def test_av_hygiene_zero_plaintext_sensitive_process_names_in_shipped_sources():
    """Packaged binaries (atlas_mct, secdogie-agent, secdogie-studio) must never embed
    plaintext credential/AV process names; protected images are matched by OS-native PPL
    / integrity APIs and FNV-1a 64-bit hashes instead."""
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    # Construct tokens dynamically so even the test file stays clean.
    forbidden = (
        "ls" + "ass.exe",
        "cs" + "rss.exe",
        "sm" + "ss.exe",
        "ms" + "mpeng.exe",
        "cs" + "falconservice.exe",
        "security" + "healthservice.exe",
    )
    roots = [
        repo_root / "native" / "atlas" / "include",
        repo_root / "native" / "atlas" / "src",
        repo_root / "agent" / "secdogie_agent",
        repo_root / "studio" / "secdogie_studio",
    ]
    checked = 0
    for root in roots:
        for ext in ("*.h", "*.cpp", "*.py"):
            for fpath in root.rglob(ext):
                src = fpath.read_text(encoding="utf-8").lower()
                checked += 1
                for tok in forbidden:
                    assert tok not in src, f"AV-sensitive plaintext token {tok!r} found in {fpath}"
    assert checked >= 30
    # Verify FNV-1a hash protection still refuses them identically.
    for tok in forbidden:
        assert atlas.image_name_denied(f"C:\\Windows\\System32\\{tok}") is True


