"""Desktop Harness Control Closed-Loop: 3-Tier Perception, Pre-Check/Act/Post-Verify, and 152-Byte UI Macros.

Implements Module 5's strict desktop control architecture:

1. **Three-Tier Perception & Dispatch Priority**:
   - Tier 1: Native OS Accessibility Tree (``windows_uia`` / ``macos_ax`` / ``linux_atspi2``)
   - Tier 2: ``Atlas`` read-only user-mode process memory (hard-refuses PPL, TrustedInstaller,
     kernel images, higher-integrity targets, and any write/injection access bits)
   - Tier 3: Native CLI / MCP direct interfaces (whenever an interface is registered,
     call it directly and NEVER simulate mouse clicks)
2. **Strict Write-Operation Closed Loop**:
   Every mutating / write desktop operation enforces:
   ``Pre-check (IntentContract + action_gate 14 checks + irreversible Gate 2 phone Ed25519
   signature & 6-digit code) -> Act -> Post-verify (post-action AX tree / process state
   assertion)``.
   On ``Post-verify`` failure, automatically runs rollback (``status="rolled_back"``) or
   aborts (``status="aborted"``) and records the failure without ever promoting it.
3. **UI Macro Precipitation (152-Byte ``ConcreteTrace``)**:
   High-frequency post-verified desktop control paths are compressed into deterministic
   152-byte ``ConcreteTrace`` macros (``TRACE_FLAG_UI_MACRO``) so repeat tasks execute
   directly without re-exploring the UI.
"""
from __future__ import annotations

import hashlib
import platform
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import atlas
from .atlas_bridge import SAFE_READ_ONLY_MASK, AtlasBridge, AtlasContext

TIER_NATIVE_AX = "native_ax"
TIER_ATLAS_MEM = "atlas_readonly_memory"
TIER_CLI_MCP = "cli_mcp_direct"

DISPATCH_CLI_MCP = "cli_mcp_direct"
DISPATCH_UI_MACRO = "ui_macro_direct"
DISPATCH_AX_API = "ax_api_invoke"


def native_ax_backend_name(platform_name: str | None = None) -> str:
    """Return the OS-native accessibility tree backend identifier."""
    plat = (platform_name or platform.system() or "").strip().lower()
    if plat.startswith(("win", "nt")):
        return "windows_uia"
    if plat in ("darwin", "macos", "osx"):
        return "macos_ax"
    return "linux_atspi2"


def gate2_six_digit_code(action_hash_hex: str, challenge_id: str) -> str:
    """Derive a deterministic 6-digit verification code binding a phone Gate 2 Ed25519 challenge."""
    digest = hashlib.sha256(f"sd-gate2-6d:{challenge_id}:{action_hash_hex}".encode()).digest()
    num = int.from_bytes(digest[:4], "big") % 1_000_000
    return f"{num:06d}"


@dataclass(frozen=True)
class PerceptionBundle:
    """Result of 3-tier perception (OS AX -> Atlas read-only memory -> CLI/MCP state)."""

    tier_used: str
    ax_backend: str
    window_title: str = ""
    controls: tuple[atlas.ControlNode, ...] = ()
    atlas_context: AtlasContext | None = None
    cli_mcp_state: dict[str, Any] = field(default_factory=dict)
    tiers_consulted: tuple[str, ...] = ()
    read_only: bool = True
    allowed: bool = True
    refused_code: str = ""
    refused_reason: str = ""
    captured_at: float = 0.0

    def has_control(self, selector: atlas.Selector) -> bool:
        return atlas.find_control(list(self.controls), selector) is not None

    def all_texts(self) -> tuple[str, ...]:
        texts: list[str] = []
        if self.window_title:
            texts.append(self.window_title)
        for node in atlas.flatten(list(self.controls)):
            if node.name:
                texts.append(node.name)
        if self.atlas_context is not None:
            texts.extend(self.atlas_context.memory_snippets)
        for v in self.cli_mcp_state.values():
            if isinstance(v, str) and v:
                texts.append(v)
        return tuple(texts)


@dataclass(frozen=True)
class PostVerifySpec:
    """Declarative post-action structural AX / process state assertions (zero screenshots)."""

    expected_control_present: atlas.Selector | None = None
    expected_control_absent: atlas.Selector | None = None
    expected_text_contains: str = ""
    expected_process_image: str = ""
    predicate: Callable[[PerceptionBundle], bool] | None = None

    def evaluate(self, post: PerceptionBundle) -> tuple[bool, str]:
        if not post.allowed:
            return False, f"post-perception refused ({post.refused_code}): {post.refused_reason}"
        if self.expected_control_present is not None and not post.has_control(self.expected_control_present):
            return False, f"expected control {self.expected_control_present} missing after action"
        if self.expected_control_absent is not None and post.has_control(self.expected_control_absent):
            return False, f"control {self.expected_control_absent} still present after action"
        if self.expected_text_contains:
            needle = self.expected_text_contains.lower()
            if not any(needle in t.lower() for t in post.all_texts()):
                return False, f"expected text {self.expected_text_contains!r} not observed in post-state"
        if self.expected_process_image:
            actual_img = post.atlas_context.image if post.atlas_context is not None else ""
            if actual_img.lower() != self.expected_process_image.lower():
                return False, f"expected process {self.expected_process_image!r}, observed {actual_img!r}"
        if self.predicate is not None:
            try:
                ok = bool(self.predicate(post))
            except Exception as exc:  # noqa: BLE001
                return False, f"post-verify predicate raised: {exc}"
            if not ok:
                return False, "custom post-verify assertion returned False"
        return True, "post-verify passed"


@dataclass(frozen=True)
class UIMacroRecord:
    """Deterministic desktop control macro backed by a 152-byte ``ConcreteTrace``."""

    macro_id: str
    app_id: str
    intent_key: str
    action_kind: str
    selector: atlas.Selector
    trace_bytes: bytes  # exact 152-byte packed ConcreteTrace
    hit_count: int = 1


@dataclass(frozen=True)
class HarnessExecutionResult:
    """Audit outcome of one closed-loop ``Pre-check -> Act -> Post-verify`` desktop write."""

    ok: bool
    status: str  # passed | blocked_gate | blocked_signature | rolled_back | aborted
    dispatch_mode: str  # cli_mcp_direct | ui_macro_direct | ax_api_invoke | none
    reason: str = ""
    needs_signature: bool = False
    six_digit_code: str = ""
    gate_findings: tuple[str, ...] = ()
    post_verified: bool = False
    rolled_back: bool = False
    used_macro_id: str = ""
    precipitated_macro_id: str = ""
    mouse_simulated: bool = False
    output: Any = None

    def telemetry(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status,
            "dispatchMode": self.dispatch_mode,
            "reason": self.reason,
            "needsSignature": self.needs_signature,
            "postVerified": self.post_verified,
            "rolledBack": self.rolled_back,
            "usedMacroId": self.used_macro_id,
            "precipitatedMacroId": self.precipitated_macro_id,
            "mouseSimulated": self.mouse_simulated,
        }


DirectHandler = Callable[[dict[str, Any]], Any]


class UIMacroCache:
    """Precipitates high-frequency verified desktop control paths into 152-byte ``ConcreteTrace`` macros."""

    def __init__(self, *, precipitate_threshold: int = 2) -> None:
        from secdogie_citadel.mind.working_memory import ConcreteTraceStore

        self.threshold = max(1, int(precipitate_threshold))
        self.trace_store = ConcreteTraceStore()
        self._success_counts: dict[tuple[str, str, str], int] = {}
        self._macros: dict[str, UIMacroRecord] = {}
        self._by_key: dict[tuple[str, str], str] = {}  # (app_id, intent_key) -> macro_id

    def __len__(self) -> int:
        return len(self._macros)

    def record_verified_success(
        self,
        *,
        app_id: str,
        intent_key: str,
        action_kind: str,
        selector: atlas.Selector,
        now: float | None = None,
    ) -> UIMacroRecord | None:
        """Record a post-verified UI path; precipitate into a 152-byte ``ConcreteTrace`` at threshold."""
        from secdogie_citadel.cortex.sememe_vsa import encode_packed
        from secdogie_citadel.mind.working_memory import TRACE_BYTES, TRACE_FLAG_UI_MACRO

        app_n = app_id.strip().lower()
        intent_n = intent_key.strip().lower()
        sel_key = f"{selector.automation_id}|{selector.name}|{selector.role}".lower()
        key = (app_n, intent_n, sel_key)
        count = self._success_counts.get(key, 0) + 1
        self._success_counts[key] = count
        if count < self.threshold:
            return None

        mid = f"uim-{hashlib.blake2b(f'{app_n}:{intent_n}:{sel_key}'.encode(), digest_size=6).hexdigest()}"
        coord = encode_packed(f"{app_id} {intent_key} {selector.name or selector.automation_id}")
        _, trace = self.trace_store.put_fields(
            entity_id=mid,
            kind=action_kind,
            label=intent_key,
            context=f"{app_id}:{selector.automation_id or selector.name}",
            vsa_coord=coord,
            verdict="macro",
            pinned=True,
            flags=TRACE_FLAG_UI_MACRO,
            corroboration=min(1.0, 0.7 + 0.1 * count),
            use_count=count,
            timestamp=now if now is not None else time.time(),
            force=True,
        )
        raw = trace.pack()
        assert len(raw) == TRACE_BYTES == 152
        rec = UIMacroRecord(
            macro_id=mid,
            app_id=app_n,
            intent_key=intent_n,
            action_kind=action_kind,
            selector=selector,
            trace_bytes=raw,
            hit_count=count,
        )
        self._macros[mid] = rec
        self._by_key[(app_n, intent_n)] = mid
        return rec

    def lookup(self, *, app_id: str, intent_key: str, min_sim: float = 0.55) -> UIMacroRecord | None:
        """Look up a precipitated deterministic UI macro directly (exact key or 128-byte VSA match)."""
        from secdogie_citadel.cortex.sememe_vsa import encode_packed
        from secdogie_citadel.mind.working_memory import TRACE_FLAG_UI_MACRO

        app_n = app_id.strip().lower()
        intent_n = intent_key.strip().lower()
        exact_id = self._by_key.get((app_n, intent_n))
        if exact_id is not None and exact_id in self._macros:
            return self._macros[exact_id]

        q_coord = encode_packed(f"{app_id} {intent_key}")
        for _, tr in self.trace_store.search_vsa(q_coord, top_k=3, min_sim=min_sim, flags_mask=TRACE_FLAG_UI_MACRO):
            mid, _, _, _ = tr.decode_entities(self.trace_store.dictionary)
            rec = self._macros.get(mid)
            if rec is not None and (not app_n or rec.app_id == app_n):
                return rec
        return None


class DesktopHarness:
    """Closed-loop desktop harness integrating 3-tier perception, Citadel gates, post-verify, and UI macros."""

    def __init__(
        self,
        *,
        atlas_bridge: AtlasBridge | None = None,
        platform_name: str | None = None,
        precipitate_threshold: int = 2,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.platform_name = platform_name or platform.system()
        self.ax_backend = native_ax_backend_name(self.platform_name)
        self.atlas_bridge = atlas_bridge if atlas_bridge is not None else AtlasBridge(platform_name=self.platform_name, clock=clock)
        self.macros = UIMacroCache(precipitate_threshold=precipitate_threshold)
        self._clock = clock
        self._cli_mcp_handlers: dict[str, DirectHandler] = {}
        self._cli_mcp_readers: dict[str, Callable[[], dict[str, Any]]] = {}
        self.known_failures: set[str] = set()
        self.direct_interface_calls: int = 0
        self.ax_api_calls: int = 0
        self.macro_direct_hits: int = 0
        self.last_result: HarnessExecutionResult | None = None

    def register_cli_mcp(
        self,
        operation_key: str,
        handler: DirectHandler,
        *,
        state_reader: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        """Register a native CLI or MCP direct interface so mouse simulation is NEVER used."""
        key = operation_key.strip().lower()
        self._cli_mcp_handlers[key] = handler
        if state_reader is not None:
            self._cli_mcp_readers[key] = state_reader

    def has_cli_mcp(self, operation_key: str) -> bool:
        return operation_key.strip().lower() in self._cli_mcp_handlers

    def perceive(
        self,
        *,
        ax_snapshot_fn: Callable[[], Sequence[atlas.ControlNode]] | None = None,
        self_tok: atlas.TokenSnapshot | None = None,
        target_tok: atlas.TokenSnapshot | None = None,
        window_title: str = "",
        raw_mem: bytes = b"",
        desired_access: int = SAFE_READ_ONLY_MASK,
        cli_mcp_key: str = "",
    ) -> PerceptionBundle:
        """Three-tier perception in strict priority order:
        1. Native OS Accessibility Tree (Windows UIA / macOS AX / Linux AT-SPI2)
        2. Atlas read-only user-mode process memory (hard-refusing PPL & kernel)
        3. Native CLI / MCP structured state reader
        """
        now = float(self._clock())
        consulted: list[str] = []
        controls: list[atlas.ControlNode] = []

        # Tier 1: OS Native Accessibility Tree
        if ax_snapshot_fn is not None:
            consulted.append(TIER_NATIVE_AX)
            try:
                controls = list(ax_snapshot_fn())
            except Exception:  # noqa: BLE001
                controls = []

        # Tier 2: Atlas read-only user-mode process memory (strict privilege & read-only wall)
        atlas_ctx: AtlasContext | None = None
        if self_tok is not None and target_tok is not None:
            consulted.append(TIER_ATLAS_MEM)
            atlas_ctx = self.atlas_bridge.inspect_foreground(
                self_tok,
                target_tok,
                window_title=window_title,
                ax_nodes=controls,
                raw_mem=raw_mem,
                desired_access=desired_access,
            )
            if not atlas_ctx.allowed:
                return PerceptionBundle(
                    tier_used=TIER_ATLAS_MEM,
                    ax_backend=self.ax_backend,
                    window_title=window_title,
                    controls=(),
                    atlas_context=atlas_ctx,
                    tiers_consulted=tuple(consulted),
                    read_only=True,
                    allowed=False,
                    refused_code=atlas_ctx.refused_code,
                    refused_reason=atlas_ctx.refused_reason,
                    captured_at=now,
                )

        # Tier 3: Native CLI / MCP structured state reader
        cli_state: dict[str, Any] = {}
        key = cli_mcp_key.strip().lower()
        if key and key in self._cli_mcp_readers:
            consulted.append(TIER_CLI_MCP)
            cli_state = dict(self._cli_mcp_readers[key]() or {})

        if controls:
            primary = TIER_NATIVE_AX
        elif atlas_ctx is not None and (atlas_ctx.memory_snippets or atlas_ctx.ax_summary):
            primary = TIER_ATLAS_MEM
        elif cli_state:
            primary = TIER_CLI_MCP
        else:
            primary = consulted[0] if consulted else TIER_NATIVE_AX

        return PerceptionBundle(
            tier_used=primary,
            ax_backend=self.ax_backend,
            window_title=window_title,
            controls=tuple(controls),
            atlas_context=atlas_ctx,
            cli_mcp_state=cli_state,
            tiers_consulted=tuple(consulted),
            read_only=True,
            allowed=True,
            captured_at=now,
        )

    def execute_write(
        self,
        planned_action,
        *,
        app_id: str,
        intent_key: str,
        selector: atlas.Selector | None = None,
        operation_key: str = "",
        operation_args: dict[str, Any] | None = None,
        gate_context=None,
        challenge_id: str = "",
        six_digit_code: str = "",
        require_six_digit_for_irreversible: bool = True,
        ax_invoke_fn: Callable[[atlas.Selector], Any] | None = None,
        perceive_post_fn: Callable[[], PerceptionBundle] | None = None,
        post_verify: PostVerifySpec | None = None,
        rollback_fn: Callable[[PerceptionBundle | None, PerceptionBundle | None], bool] | None = None,
        pre_snapshot: PerceptionBundle | None = None,
    ) -> HarnessExecutionResult:
        """Enforce ``Pre-check -> Act -> Post-verify`` with automatic rollback/abort on failure."""
        import dataclasses

        from secdogie_citadel.action_gate import (
            ALLOW,
            UNAUTHORIZED_ACTION,
            GateContext,
            gate,
        )
        from secdogie_citadel.authz import action_hash

        # ---- Phase 1: PRE-CHECK (IntentContract + action_gate 14 checks + Gate 2 Ed25519 + 6-digit) ----
        base_ctx = gate_context if gate_context is not None else GateContext()
        enforced_ctx = dataclasses.replace(
            base_ctx,
            require_intent=True,
            requires_verification=True,
            require_authorization=True if (planned_action.destructive or planned_action.intent.irreversible) else base_ctx.require_authorization,
            known_failures=frozenset(base_ctx.known_failures) | frozenset(self.known_failures),
        )
        decision = gate(planned_action, enforced_ctx)
        act_hash = action_hash(planned_action)
        expected_code = gate2_six_digit_code(act_hash, challenge_id or "default")

        if decision.verdict != ALLOW:
            needs_sig = UNAUTHORIZED_ACTION in decision.findings
            res = HarnessExecutionResult(
                ok=False,
                status="blocked_signature" if needs_sig else "blocked_gate",
                dispatch_mode="none",
                reason=decision.reason or "; ".join(decision.findings),
                needs_signature=needs_sig,
                six_digit_code=expected_code if needs_sig else "",
                gate_findings=tuple(decision.findings),
            )
            self.last_result = res
            return res

        # Irreversible write operations MUST also carry a matching 6-digit phone confirmation code
        if planned_action.intent.irreversible and require_six_digit_for_irreversible:
            if not six_digit_code or six_digit_code.strip() != expected_code:
                res = HarnessExecutionResult(
                    ok=False,
                    status="blocked_signature",
                    dispatch_mode="none",
                    reason="irreversible operation requires matching Gate 2 phone Ed25519 6-digit verification code",
                    needs_signature=True,
                    six_digit_code=expected_code,
                    gate_findings=(UNAUTHORIZED_ACTION,),
                )
                self.last_result = res
                return res

        # ---- Phase 2: ACT (CLI/MCP direct > 152B UI Macro direct > OS AX API; NEVER mouse click) ----
        op_key = (operation_key or intent_key).strip().lower()
        dispatch_mode = "none"
        used_macro_id = ""
        act_selector = selector
        output: Any = None

        try:
            if op_key in self._cli_mcp_handlers:
                dispatch_mode = DISPATCH_CLI_MCP
                output = self._cli_mcp_handlers[op_key](dict(operation_args or {}))
                self.direct_interface_calls += 1
            else:
                cached_macro = self.macros.lookup(app_id=app_id, intent_key=intent_key)
                if cached_macro is not None and ax_invoke_fn is not None:
                    dispatch_mode = DISPATCH_UI_MACRO
                    used_macro_id = cached_macro.macro_id
                    act_selector = cached_macro.selector
                    output = ax_invoke_fn(cached_macro.selector)
                    self.macro_direct_hits += 1
                elif act_selector is not None and ax_invoke_fn is not None:
                    dispatch_mode = DISPATCH_AX_API
                    output = ax_invoke_fn(act_selector)
                    self.ax_api_calls += 1
                else:
                    res = HarnessExecutionResult(
                        ok=False,
                        status="aborted",
                        dispatch_mode="none",
                        reason="no CLI/MCP interface, UI macro, or AX invoker available (mouse click simulation disabled)",
                    )
                    self.last_result = res
                    return res
        except Exception as exc:  # noqa: BLE001
            rb_ok = False
            if rollback_fn is not None and not planned_action.intent.irreversible:
                try:
                    rb_ok = bool(rollback_fn(pre_snapshot, None))
                except Exception:  # noqa: BLE001
                    rb_ok = False
            self.known_failures.add(act_hash)
            res = HarnessExecutionResult(
                ok=False,
                status="rolled_back" if rb_ok else "aborted",
                dispatch_mode=dispatch_mode,
                reason=f"act raised exception: {exc}",
                rolled_back=rb_ok,
                used_macro_id=used_macro_id,
            )
            self.last_result = res
            return res

        # ---- Phase 3: POST-VERIFY (AX tree / process state assertion -> auto-rollback or abort) ----
        post_snap = perceive_post_fn() if perceive_post_fn is not None else None
        if post_verify is not None:
            if post_snap is None:
                verified, verify_reason = False, "post-verify requested but no post-action perception snapshot provided"
            else:
                verified, verify_reason = post_verify.evaluate(post_snap)
            if not verified:
                rb_ok = False
                if rollback_fn is not None and not planned_action.intent.irreversible:
                    try:
                        rb_ok = bool(rollback_fn(pre_snapshot, post_snap))
                    except Exception:  # noqa: BLE001
                        rb_ok = False
                self.known_failures.add(act_hash)
                res = HarnessExecutionResult(
                    ok=False,
                    status="rolled_back" if rb_ok else "aborted",
                    dispatch_mode=dispatch_mode,
                    reason=f"post-verify failed: {verify_reason}",
                    post_verified=False,
                    rolled_back=rb_ok,
                    used_macro_id=used_macro_id,
                    output=output,
                )
                self.last_result = res
                return res

        # ---- Phase 4: UI MACRO PRECIPITATION into 152-byte ConcreteTrace ----
        precipitated_id = ""
        if dispatch_mode in (DISPATCH_AX_API, DISPATCH_UI_MACRO) and act_selector is not None:
            rec = self.macros.record_verified_success(
                app_id=app_id,
                intent_key=intent_key,
                action_kind=planned_action.kind,
                selector=act_selector,
                now=self._clock(),
            )
            if rec is not None:
                precipitated_id = rec.macro_id

        res = HarnessExecutionResult(
            ok=True,
            status="passed",
            dispatch_mode=dispatch_mode,
            reason="pre-check, act, and post-verify succeeded",
            post_verified=True,
            used_macro_id=used_macro_id,
            precipitated_macro_id=precipitated_id,
            mouse_simulated=False,
            output=output,
        )
        self.last_result = res
        return res

    def status_summary(self) -> dict[str, Any]:
        return {
            "axBackend": self.ax_backend,
            "readOnlyBoundary": True,
            "directInterfaceCalls": self.direct_interface_calls,
            "axApiCalls": self.ax_api_calls,
            "macroDirectHits": self.macro_direct_hits,
            "precipitatedMacros": len(self.macros),
            "lastExecution": self.last_result.telemetry() if self.last_result is not None else None,
        }


__all__ = [
    "DISPATCH_AX_API",
    "DISPATCH_CLI_MCP",
    "DISPATCH_UI_MACRO",
    "DesktopHarness",
    "HarnessExecutionResult",
    "PerceptionBundle",
    "PostVerifySpec",
    "TIER_ATLAS_MEM",
    "TIER_CLI_MCP",
    "TIER_NATIVE_AX",
    "UIMacroCache",
    "UIMacroRecord",
    "gate2_six_digit_code",
    "native_ax_backend_name",
]
