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
