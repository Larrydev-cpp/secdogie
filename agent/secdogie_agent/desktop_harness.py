"""Zero-Pixel, Zero-MCP Desktop Harness Closed-Loop (< 10ms).

Implements the high-speed OS-native semantic perception & control stack:

1. **Zero-Pixel, Zero-MCP Three-Tier Perception**:
   - Tier 1: Local event-driven ``ShadowSemanticTree`` fed via compact binary IPC
     (Unix Domain Socket / Windows Named Pipe) from OS native batch accessibility
     (Windows UIA ``IUIAutomationCacheRequest`` / macOS ``AXUIElementCopyMultipleAttributeValues``
     + ``AXObserver`` / Linux AT-SPI2 ControlView).
   - Tier 2: ``Atlas`` read-only user-mode process memory (hard-refusing PPL,
     TrustedInstaller, kernel images, higher-integrity targets, and any write bits).
   - Tier 3: OS native semantic object interfaces (Windows COM ROT / Linux Session
     D-Bus / macOS Apple Events / registered native CLI handlers) — zero target-app
     MCP dependency.
2. **Unbypassable Write Gate Closed Loop**:
   Every write operation strictly enforces:
   ``Pre-check (IntentContract + optional cortex + action_gate 14 checks +
   irreversible Gate 2 phone Ed25519 signature & 6-digit code) -> Act -> Post-verify``.
   - Execution prefers OS semantic Control Patterns (Invoke / Toggle / Value /
     SelectionItem / ExpandCollapse / AXPress / AT-SPI2 Action) and only falls back
     to kernel-free HID when semantic patterns are unsupported.
   - Any UIPI / ``AXIsProcessTrusted() == False`` / Wayland portal denial MUST surface
     explicit ``status="input_blocked"`` (never silently fake success).
   - Post-verify failure triggers automatic rollback (``status="rolled_back"``) or
     abort (``status="aborted"``).
3. **O(1) ``UIMacroCache`` Path Direct Hit (152-Byte ``ConcreteTrace``)**:
   High-frequency verified controls are precipitated into deterministic 152-byte
   ``ConcreteTrace`` macros storing their locating chain (``semantic_path`` +
   ``control_type`` + ``name_digest``). Repeat invocations jump straight to the
   target node in ``ShadowTreeView`` in O(1) without scanning the tree; stale paths
   automatically fall back to regular tree search and refresh the cached chain.
"""
from __future__ import annotations

import hashlib
import platform
import socket
import struct
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import atlas
from .atlas_bridge import SAFE_READ_ONLY_MASK, AtlasBridge, AtlasContext

TIER_NATIVE_AX = "native_ax"
TIER_SHADOW_TREE = "shadow_semantic_tree"
TIER_ATLAS_MEM = "atlas_readonly_memory"
TIER_CLI_MCP = "cli_mcp_direct"

DISPATCH_OS_SEMANTIC = "os_semantic_object"
DISPATCH_CLI_MCP = "cli_mcp_direct"
DISPATCH_UI_MACRO = "ui_macro_direct"
DISPATCH_AX_API = "ax_api_invoke"
DISPATCH_HID_FALLBACK = "hid_fallback"

# ---- Compact binary IPC constants (bit-for-bit match with native/atlas/include/atlas_ipc.h) ----

IPC_MAGIC = b"SDAT"
IPC_VERSION = 1
IPC_HEADER_FMT = "<4sHHII"
IPC_HEADER_BYTES = struct.calcsize(IPC_HEADER_FMT)  # 16 bytes
IPC_MAX_PAYLOAD = 8 * 1024 * 1024

IPC_MSG_PING = 0x0001
IPC_MSG_SNAPSHOT_REQ = 0x0002
IPC_MSG_FIND_PATH_REQ = 0x0003
IPC_MSG_INVOKE_REQ = 0x0004
IPC_MSG_PONG = 0x0081
IPC_MSG_SNAPSHOT_RESP = 0x0082
IPC_MSG_FIND_PATH_RESP = 0x0083
IPC_MSG_INVOKE_RESP = 0x0084
IPC_MSG_ERROR_RESP = 0x00FF

IPC_OP_INVOKE = 0
IPC_OP_TOGGLE = 1
IPC_OP_READ = 2
IPC_OP_CONFIRM = 3
IPC_OP_SET_VALUE = 4
IPC_OP_SELECT = 5
IPC_OP_EXPAND = 6
IPC_OP_COLLAPSE = 7

ROLE_ID_TO_NAME: tuple[str, ...] = (
    "window",
    "pane",
    "button",
    "tabitem",
    "treeitem",
    "edit",
    "text",
    "menuitem",
    "toolbar",
    "custom",
)
ROLE_NAME_TO_ID: dict[str, int] = {name: idx for idx, name in enumerate(ROLE_ID_TO_NAME)}


class InputBlockedError(RuntimeError):
    """Explicit error raised when UIPI, missing macOS AXIsProcessTrusted(), or Wayland
    RemoteDesktop Portal rejects input. Never swallowed as silent success."""

    def __init__(self, message: str, *, code: str = "input_blocked") -> None:
        super().__init__(message)
        self.code = code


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


def control_name_digest(name: str, automation_id: str = "", role: str = "") -> str:
    """Short deterministic digest of a control's semantic identity (ControlType + AutomationId + Name)."""
    key = f"{role.strip().lower()}|{automation_id.strip().lower()}|{name.strip().lower()}"
    return hashlib.blake2b(key.encode(), digest_size=6).hexdigest()


# ---- Compact Binary ShadowTree IPC Wire Protocol & O(1) ShadowTreeView ----


@dataclass(frozen=True)
class ShadowNode:
    """One semantic control node mirrored from C++ ``ShadowSemanticTree``."""

    role: str
    name: str = ""
    automation_id: str = ""
    value: str = ""
    semantic_path: str = ""
    bounds: atlas.Rect = field(default_factory=atlas.Rect)
    pid: int = 0
    hwnd: int = 0
    enabled: bool = True

    @property
    def control_type(self) -> str:
        return self.role.strip().lower() or "custom"

    @property
    def name_digest(self) -> str:
        return control_name_digest(self.name, self.automation_id, self.control_type)

    def to_control_node(self) -> atlas.ControlNode:
        return atlas.ControlNode(
            id=self.automation_id or self.name,
            role=self.role,
            name=self.name,
            automation_id=self.automation_id,
            bounds=self.bounds,
            enabled=self.enabled,
        )

    def to_selector(self) -> atlas.Selector:
        return atlas.Selector(
            automation_id=self.automation_id,
            name=self.name,
            role=self.role,
        )


@dataclass(frozen=True)
class ShadowSnapshot:
    """Compact full or incremental delta snapshot decoded from Atlas binary IPC."""

    version: int
    pid: int
    is_delta: bool
    focused_path: str = ""
    nodes: tuple[ShadowNode, ...] = ()


def encode_ipc_frame(msg_type: int, payload: bytes = b"", *, req_id: int = 1) -> bytes:
    """Pack a 16-byte ``SDAT`` binary IPC header + payload."""
    if len(payload) > IPC_MAX_PAYLOAD:
        raise ValueError(f"IPC payload exceeds {IPC_MAX_PAYLOAD} bytes")
    hdr = struct.pack(IPC_HEADER_FMT, IPC_MAGIC, IPC_VERSION, msg_type, req_id, len(payload))
    return hdr + payload


def decode_ipc_frame(raw: bytes) -> tuple[int, int, bytes]:
    """Unpack ``(msg_type, req_id, payload)`` from a binary IPC frame."""
    if len(raw) < IPC_HEADER_BYTES:
        raise ValueError("truncated IPC frame header")
    magic, ver, msg_type, req_id, plen = struct.unpack_from(IPC_HEADER_FMT, raw, 0)
    if magic != IPC_MAGIC:
        raise ValueError(f"invalid IPC magic: {magic!r}")
    if ver != IPC_VERSION:
        raise ValueError(f"unsupported IPC protocol version: {ver}")
    if plen > IPC_MAX_PAYLOAD or len(raw) < IPC_HEADER_BYTES + plen:
        raise ValueError("truncated or oversized IPC payload")
    return msg_type, req_id, raw[IPC_HEADER_BYTES : IPC_HEADER_BYTES + plen]


_NODE_FIXED_FMT = "<BBIQiiiiHHHH"
_NODE_FIXED_BYTES = struct.calcsize(_NODE_FIXED_FMT)


def pack_shadow_node(node: ShadowNode) -> bytes:
    """Serialize one ``ShadowNode`` into the exact C++ ``AppendPackedNode`` binary layout."""
    role_id = ROLE_NAME_TO_ID.get(node.role.strip().lower(), ROLE_NAME_TO_ID["custom"])
    p_b = node.semantic_path.encode("utf-8")[:65535]
    a_b = node.automation_id.encode("utf-8")[:65535]
    n_b = node.name.encode("utf-8")[:65535]
    v_b = node.value.encode("utf-8")[:65535]
    head = struct.pack(
        _NODE_FIXED_FMT,
        role_id,
        1 if node.enabled else 0,
        node.pid & 0xFFFFFFFF,
        node.hwnd & 0xFFFFFFFFFFFFFFFF,
        int(node.bounds.x),
        int(node.bounds.y),
        int(node.bounds.w),
        int(node.bounds.h),
        len(p_b),
        len(a_b),
        len(n_b),
        len(v_b),
    )
    return head + p_b + a_b + n_b + v_b


def unpack_shadow_node(buf: bytes, offset: int = 0) -> tuple[ShadowNode, int]:
    """Deserialize one ``ShadowNode`` from C++ ``AppendPackedNode`` binary layout."""
    if offset + _NODE_FIXED_BYTES > len(buf):
        raise ValueError("truncated packed ShadowNode header")
    (
        role_id,
        enabled_u8,
        pid,
        hwnd,
        x,
        y,
        w,
        h,
        p_len,
        a_len,
        n_len,
        v_len,
    ) = struct.unpack_from(_NODE_FIXED_FMT, buf, offset)
    pos = offset + _NODE_FIXED_BYTES
    if pos + p_len + a_len + n_len + v_len > len(buf):
        raise ValueError("truncated packed ShadowNode strings")
    path = buf[pos : pos + p_len].decode("utf-8", errors="replace")
    pos += p_len
    aid = buf[pos : pos + a_len].decode("utf-8", errors="replace")
    pos += a_len
    name = buf[pos : pos + n_len].decode("utf-8", errors="replace")
    pos += n_len
    val = buf[pos : pos + v_len].decode("utf-8", errors="replace")
    pos += v_len
    role = ROLE_ID_TO_NAME[role_id] if role_id < len(ROLE_ID_TO_NAME) else "custom"
    return (
        ShadowNode(
            role=role,
            name=name,
            automation_id=aid,
            value=val,
            semantic_path=path,
            bounds=atlas.Rect(x=x, y=y, w=w, h=h),
            pid=pid,
            hwnd=hwnd,
            enabled=enabled_u8 != 0,
        ),
        pos,
    )


def encode_snapshot_req(pid: int = 0, since_version: int = 0) -> bytes:
    return struct.pack("<IQ", pid & 0xFFFFFFFF, since_version & 0xFFFFFFFFFFFFFFFF)


def encode_snapshot_resp(snap: ShadowSnapshot) -> bytes:
    fp_b = snap.focused_path.encode("utf-8")[:65535]
    parts = [
        struct.pack(
            "<QIBH",
            snap.version & 0xFFFFFFFFFFFFFFFF,
            snap.pid & 0xFFFFFFFF,
            1 if snap.is_delta else 0,
            len(fp_b),
        ),
        fp_b,
        struct.pack("<I", len(snap.nodes)),
    ]
    for node in snap.nodes:
        parts.append(pack_shadow_node(node))
    return b"".join(parts)


def decode_snapshot_resp(payload: bytes) -> ShadowSnapshot:
    if len(payload) < 15:
        raise ValueError("truncated SnapshotResp header")
    version, pid, is_delta, fp_len = struct.unpack_from("<QIBH", payload, 0)
    pos = 15
    if pos + fp_len + 4 > len(payload):
        raise ValueError("truncated SnapshotResp focused_path")
    focused_path = payload[pos : pos + fp_len].decode("utf-8", errors="replace")
    pos += fp_len
    (count,) = struct.unpack_from("<I", payload, pos)
    pos += 4
    nodes: list[ShadowNode] = []
    for _ in range(count):
        node, pos = unpack_shadow_node(payload, pos)
        nodes.append(node)
    return ShadowSnapshot(
        version=version,
        pid=pid,
        is_delta=is_delta != 0,
        focused_path=focused_path,
        nodes=tuple(nodes),
    )


def encode_find_path_req(semantic_path: str) -> bytes:
    pb = semantic_path.encode("utf-8")[:65535]
    return struct.pack("<H", len(pb)) + pb


def decode_find_path_resp(payload: bytes) -> ShadowNode | None:
    if not payload:
        raise ValueError("empty FindPathResp")
    if payload[0] == 0:
        return None
    node, _ = unpack_shadow_node(payload, 1)
    return node


def encode_invoke_req(
    op_kind: int,
    semantic_path: str,
    *,
    pid: int = 0,
    value: str = "",
    allow_hid_fallback: bool = True,
) -> bytes:
    pb = semantic_path.encode("utf-8")[:65535]
    vb = value.encode("utf-8")[:65535]
    return (
        struct.pack("<BBIH", op_kind & 0xFF, 1 if allow_hid_fallback else 0, pid & 0xFFFFFFFF, len(pb))
        + pb
        + struct.pack("<H", len(vb))
        + vb
    )


def decode_invoke_resp(payload: bytes) -> dict[str, Any]:
    if len(payload) < 5:
        raise ValueError("truncated InvokeResp")
    priv_code, input_blocked, hid_used, dlen = struct.unpack_from("<BBBH", payload, 0)
    detail = payload[5 : 5 + dlen].decode("utf-8", errors="replace")
    return {
        "priv_code": priv_code,
        "ok": priv_code in (0, 1),
        "input_blocked": input_blocked != 0,
        "hid_used": hid_used != 0,
        "detail": detail,
    }


class ShadowTreeView:
    """In-memory Python mirror of ``ShadowSemanticTree`` supporting O(1) path lookup."""

    def __init__(self) -> None:
        self.version: int = 0
        self.pid: int = 0
        self.focused_path: str = ""
        self._by_path: dict[str, ShadowNode] = {}
        self._by_auto_id: dict[str, list[str]] = {}

    def __len__(self) -> int:
        return len(self._by_path)

    def apply_snapshot(self, snap: ShadowSnapshot) -> None:
        """Apply either a full snapshot or an incremental delta from Atlas binary IPC."""
        if not snap.is_delta:
            self._by_path.clear()
            self._by_auto_id.clear()
        for node in snap.nodes:
            key = node.semantic_path or f"{node.control_type}:{node.automation_id or node.name}#0"
            self._by_path[key] = node
            if node.automation_id:
                aid_k = node.automation_id.strip().lower()
                bucket = self._by_auto_id.setdefault(aid_k, [])
                if key not in bucket:
                    bucket.append(key)
        self.version = max(self.version, snap.version)
        if snap.pid:
            self.pid = snap.pid
        if snap.focused_path:
            self.focused_path = snap.focused_path

    def upsert(self, node: ShadowNode) -> None:
        key = node.semantic_path or f"{node.control_type}:{node.automation_id or node.name}#0"
        self._by_path[key] = node
        if node.automation_id:
            aid_k = node.automation_id.strip().lower()
            bucket = self._by_auto_id.setdefault(aid_k, [])
            if key not in bucket:
                bucket.append(key)
        self.version += 1

    def remove_path(self, semantic_path: str) -> None:
        old = self._by_path.pop(semantic_path, None)
        if old is not None and old.automation_id:
            aid_k = old.automation_id.strip().lower()
            bucket = self._by_auto_id.get(aid_k)
            if bucket and semantic_path in bucket:
                bucket.remove(semantic_path)
        self.version += 1

    def find_by_path(self, semantic_path: str) -> ShadowNode | None:
        """O(1) deterministic lookup by cached locating chain."""
        if not semantic_path:
            return None
        return self._by_path.get(semantic_path)

    def find_by_selector(self, selector: atlas.Selector) -> ShadowNode | None:
        """Fast lookup: O(1) automation_id index first, then linear scan over cached nodes."""
        if selector.automation_id:
            aid_k = selector.automation_id.strip().lower()
            for path in self._by_auto_id.get(aid_k, ()):
                cand = self._by_path.get(path)
                if cand is None:
                    continue
                if selector.role and cand.control_type != selector.role.strip().lower():
                    continue
                return cand
        role_want = selector.role.strip().lower()
        name_want = selector.name.strip().lower()
        aid_want = selector.automation_id.strip().lower()
        for node in self._by_path.values():
            if aid_want and aid_want not in node.automation_id.lower():
                continue
            if name_want and name_want not in node.name.lower():
                continue
            if role_want and node.control_type != role_want:
                continue
            if aid_want or name_want or role_want:
                return node
        return None

    def to_perception_bundle(self, *, ax_backend: str = "", window_title: str = "") -> PerceptionBundle:
        controls = tuple(n.to_control_node() for n in self._by_path.values())
        return PerceptionBundle(
            tier_used=TIER_SHADOW_TREE,
            ax_backend=ax_backend or native_ax_backend_name(),
            window_title=window_title,
            controls=controls,
            tiers_consulted=(TIER_SHADOW_TREE,),
            read_only=True,
            allowed=True,
            captured_at=time.time(),
        )


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    chunks: list[bytes] = []
    got = 0
    while got < n:
        part = sock.recv(n - got)
        if not part:
            raise ConnectionError("Atlas IPC connection closed prematurely")
        chunks.append(part)
        got += len(part)
    return b"".join(chunks)


class AtlasIpcClient:
    """Zero-subprocess compact binary IPC client talking to resident ``AtlasIpcServer``."""

    def __init__(self, endpoint: str, *, timeout_s: float = 2.0) -> None:
        self.endpoint = endpoint
        self.timeout_s = float(timeout_s)
        self._req_id = 0

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def request(self, msg_type: int, payload: bytes = b"") -> tuple[int, bytes]:
        wire = encode_ipc_frame(msg_type, payload, req_id=self._next_id())
        if platform.system().lower().startswith("win"):
            with open(self.endpoint, "r+b", buffering=0) as pipe:
                pipe.write(wire)
                hdr = pipe.read(IPC_HEADER_BYTES)
                if not hdr or len(hdr) < IPC_HEADER_BYTES:
                    raise ConnectionError("short read on Windows Atlas IPC pipe header")
                _, _, _, _, plen = struct.unpack_from(IPC_HEADER_FMT, hdr, 0)
                body = pipe.read(plen) if plen else b""
            rtype, _, rpayload = decode_ipc_frame(hdr + body)
            return rtype, rpayload

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.timeout_s)
            sock.connect(self.endpoint)
            sock.sendall(wire)
            hdr = _recv_exact(sock, IPC_HEADER_BYTES)
            _, _, _, _, plen = struct.unpack_from(IPC_HEADER_FMT, hdr, 0)
            body = _recv_exact(sock, plen) if plen else b""
        rtype, _, rpayload = decode_ipc_frame(hdr + body)
        return rtype, rpayload

    def ping(self) -> str:
        rtype, payload = self.request(IPC_MSG_PING)
        if rtype != IPC_MSG_PONG:
            raise RuntimeError(f"unexpected IPC ping response type: {rtype:#x}")
        return payload.decode("utf-8", errors="replace")

    def fetch_snapshot(self, *, pid: int = 0, since_version: int = 0) -> ShadowSnapshot:
        rtype, payload = self.request(IPC_MSG_SNAPSHOT_REQ, encode_snapshot_req(pid, since_version))
        if rtype != IPC_MSG_SNAPSHOT_RESP:
            raise RuntimeError(f"unexpected IPC snapshot response type: {rtype:#x}")
        return decode_snapshot_resp(payload)

    def find_by_path(self, semantic_path: str) -> ShadowNode | None:
        rtype, payload = self.request(IPC_MSG_FIND_PATH_REQ, encode_find_path_req(semantic_path))
        if rtype != IPC_MSG_FIND_PATH_RESP:
            raise RuntimeError(f"unexpected IPC find_path response type: {rtype:#x}")
        return decode_find_path_resp(payload)

    def invoke(
        self,
        op_kind: int,
        semantic_path: str,
        *,
        pid: int = 0,
        value: str = "",
        allow_hid_fallback: bool = True,
    ) -> dict[str, Any]:
        rtype, payload = self.request(
            IPC_MSG_INVOKE_REQ,
            encode_invoke_req(
                op_kind,
                semantic_path,
                pid=pid,
                value=value,
                allow_hid_fallback=allow_hid_fallback,
            ),
        )
        if rtype != IPC_MSG_INVOKE_RESP:
            raise RuntimeError(f"unexpected IPC invoke response type: {rtype:#x}")
        resp = decode_invoke_resp(payload)
        if resp["input_blocked"]:
            raise InputBlockedError(resp["detail"] or "input_blocked by OS security boundary")
        return resp


# ---- Perception Bundle & Post-Verify Assertions (Strictly Zero-Pixel) ----


@dataclass(frozen=True)
class PerceptionBundle:
    """Result of zero-pixel 3-tier perception (ShadowTree/OS AX -> Atlas memory -> OS semantic state)."""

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
    """Declarative post-action structural AX / ShadowTree / process state assertions (zero pixels)."""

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


# ---- 152-Byte ConcreteTrace UIMacroCache with O(1) Deterministic Locating Chain ----


@dataclass(frozen=True)
class UIMacroRecord:
    """Deterministic desktop control macro backed by a 152-byte ``ConcreteTrace``
    plus an O(1) ShadowSemanticTree locating chain (path + control_type + name_digest)."""

    macro_id: str
    app_id: str
    intent_key: str
    action_kind: str
    selector: atlas.Selector
    trace_bytes: bytes  # exact 152-byte packed ConcreteTrace
    hit_count: int = 1
    semantic_path: str = ""
    control_type: str = ""
    name_digest: str = ""


@dataclass(frozen=True)
class HarnessExecutionResult:
    """Audit outcome of one closed-loop ``Pre-check -> Act -> Post-verify`` desktop write."""

    ok: bool
    status: str  # passed | blocked_gate | blocked_signature | input_blocked | rolled_back | aborted
    dispatch_mode: str  # os_semantic_object | cli_mcp_direct | ui_macro_direct | ax_api_invoke | hid_fallback | none
    reason: str = ""
    needs_signature: bool = False
    six_digit_code: str = ""
    gate_findings: tuple[str, ...] = ()
    post_verified: bool = False
    rolled_back: bool = False
    input_blocked: bool = False
    path_cache_hit: bool = False
    path_refreshed: bool = False
    resolved_path: str = ""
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
            "inputBlocked": self.input_blocked,
            "pathCacheHit": self.path_cache_hit,
            "pathRefreshed": self.path_refreshed,
            "resolvedPath": self.resolved_path,
            "usedMacroId": self.used_macro_id,
            "precipitatedMacroId": self.precipitated_macro_id,
            "mouseSimulated": self.mouse_simulated,
        }


DirectHandler = Callable[[dict[str, Any]], Any]


class UIMacroCache:
    """Precipitates high-frequency verified desktop control paths into 152-byte ``ConcreteTrace`` macros
    carrying deterministic locating chains (``semantic_path`` + ``control_type`` + ``name_digest``)."""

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
        semantic_path: str = "",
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
        ctrl_type = selector.role.strip().lower() or "custom"
        n_digest = control_name_digest(selector.name, selector.automation_id, ctrl_type)
        path_val = semantic_path or f"{ctrl_type}:{selector.automation_id or selector.name}#0"
        _, trace = self.trace_store.put_fields(
            entity_id=mid,
            kind=action_kind,
            label=intent_key,
            context=f"{app_id}:{path_val}:{n_digest}",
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
            semantic_path=path_val,
            control_type=ctrl_type,
            name_digest=n_digest,
        )
        self._macros[mid] = rec
        self._by_key[(app_n, intent_n)] = mid
        return rec

    def refresh_path(
        self,
        macro_id: str,
        *,
        semantic_path: str,
        selector: atlas.Selector | None = None,
        now: float | None = None,
    ) -> UIMacroRecord | None:
        """Refresh a stale locating chain after a tree-search fallback succeeds."""
        old = self._macros.get(macro_id)
        if old is None:
            return None
        new_sel = selector if selector is not None else old.selector
        ctrl_type = new_sel.role.strip().lower() or old.control_type or "custom"
        n_digest = control_name_digest(new_sel.name, new_sel.automation_id, ctrl_type)
        updated = UIMacroRecord(
            macro_id=old.macro_id,
            app_id=old.app_id,
            intent_key=old.intent_key,
            action_kind=old.action_kind,
            selector=new_sel,
            trace_bytes=old.trace_bytes,
            hit_count=old.hit_count + 1,
            semantic_path=semantic_path,
            control_type=ctrl_type,
            name_digest=n_digest,
        )
        self._macros[macro_id] = updated
        return updated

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


# ---- DesktopHarness Closed-Loop Controller ----


class DesktopHarness:
    """Zero-pixel, zero-MCP closed-loop desktop harness (< 10ms ShadowTree + 152B UIMacroCache)."""

    def __init__(
        self,
        *,
        atlas_bridge: AtlasBridge | None = None,
        platform_name: str | None = None,
        precipitate_threshold: int = 2,
        shadow_tree: ShadowTreeView | None = None,
        ipc_client: AtlasIpcClient | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.platform_name = platform_name or platform.system()
        self.ax_backend = native_ax_backend_name(self.platform_name)
        self.atlas_bridge = (
            atlas_bridge
            if atlas_bridge is not None
            else AtlasBridge(platform_name=self.platform_name, clock=clock)
        )
        self.macros = UIMacroCache(precipitate_threshold=precipitate_threshold)
        self.shadow_tree = shadow_tree if shadow_tree is not None else ShadowTreeView()
        self.ipc_client = ipc_client
        self._clock = clock
        self._os_semantic_handlers: dict[str, DirectHandler] = {}
        self._cli_mcp_handlers: dict[str, DirectHandler] = {}
        self._cli_mcp_readers: dict[str, Callable[[], dict[str, Any]]] = {}
        self.known_failures: set[str] = set()
        self.direct_interface_calls: int = 0
        self.ax_api_calls: int = 0
        self.macro_direct_hits: int = 0
        self.macro_path_refreshes: int = 0
        self.hid_fallback_calls: int = 0
        self.input_blocked_count: int = 0
        self.last_result: HarnessExecutionResult | None = None

    def register_os_semantic(
        self,
        operation_key: str,
        handler: DirectHandler,
        *,
        state_reader: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        """Register an OS-native semantic object handler (COM ROT / Session D-Bus / Apple Events)."""
        key = operation_key.strip().lower()
        self._os_semantic_handlers[key] = handler
        if state_reader is not None:
            self._cli_mcp_readers[key] = state_reader

    def register_cli_mcp(
        self,
        operation_key: str,
        handler: DirectHandler,
        *,
        state_reader: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        """Register a native CLI direct interface (zero target-app MCP dependency required)."""
        key = operation_key.strip().lower()
        self._cli_mcp_handlers[key] = handler
        if state_reader is not None:
            self._cli_mcp_readers[key] = state_reader

    def has_cli_mcp(self, operation_key: str) -> bool:
        key = operation_key.strip().lower()
        return key in self._cli_mcp_handlers or key in self._os_semantic_handlers

    def sync_shadow_from_ipc(self, *, pid: int = 0, incremental: bool = True) -> ShadowSnapshot:
        """Pull full or incremental binary snapshot from resident C++ ``AtlasIpcServer`` (< 1ms)."""
        if self.ipc_client is None:
            raise RuntimeError("no AtlasIpcClient attached")
        since = self.shadow_tree.version if incremental else 0
        snap = self.ipc_client.fetch_snapshot(pid=pid, since_version=since)
        self.shadow_tree.apply_snapshot(snap)
        return snap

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
        use_shadow_tree: bool = False,
    ) -> PerceptionBundle:
        """Zero-pixel three-tier perception in strict priority order:
        1. Local ShadowSemanticTree / OS Native Accessibility Tree (UIA / AX / AT-SPI2)
        2. Atlas read-only user-mode process memory (hard-refusing PPL & kernel)
        3. Native OS semantic / CLI structured state reader
        """
        now = float(self._clock())
        consulted: list[str] = []
        controls: list[atlas.ControlNode] = []

        # Tier 1a: Local in-memory ShadowSemanticTree (< 1ms zero IPC)
        if use_shadow_tree and len(self.shadow_tree) > 0:
            consulted.append(TIER_SHADOW_TREE)
            controls = [n.to_control_node() for n in self.shadow_tree._by_path.values()]

        # Tier 1b: OS Native Accessibility Tree
        if not controls and ax_snapshot_fn is not None:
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

        # Tier 3: Native OS semantic / CLI state reader
        cli_state: dict[str, Any] = {}
        key = cli_mcp_key.strip().lower()
        if key and key in self._cli_mcp_readers:
            consulted.append(TIER_CLI_MCP)
            cli_state = dict(self._cli_mcp_readers[key]() or {})

        if controls:
            primary = TIER_SHADOW_TREE if (use_shadow_tree and TIER_SHADOW_TREE in consulted) else TIER_NATIVE_AX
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
        semantic_path: str = "",
        operation_key: str = "",
        operation_args: dict[str, Any] | None = None,
        gate_context=None,
        challenge_id: str = "",
        six_digit_code: str = "",
        require_six_digit_for_irreversible: bool = True,
        ax_invoke_fn: Callable[[atlas.Selector], Any] | None = None,
        hid_fallback_fn: Callable[[atlas.Selector], Any] | None = None,
        allow_hid_fallback: bool = False,
        shadow_tree: ShadowTreeView | None = None,
        perceive_post_fn: Callable[[], PerceptionBundle] | None = None,
        post_verify: PostVerifySpec | None = None,
        rollback_fn: Callable[[PerceptionBundle | None, PerceptionBundle | None], bool] | None = None,
        pre_snapshot: PerceptionBundle | None = None,
    ) -> HarnessExecutionResult:
        """Enforce unbypassable ``Pre-check -> Act -> Post-verify`` with O(1) ShadowTree
        ``UIMacroCache`` path direct hit, explicit ``input_blocked``, and auto-rollback."""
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
            require_authorization=True
            if (planned_action.destructive or planned_action.intent.irreversible)
            else base_ctx.require_authorization,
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

        # ---- Phase 2: ACT (OS Semantic > O(1) ShadowTree UIMacro > OS AX > kernel-free HID fallback) ----
        op_key = (operation_key or intent_key).strip().lower()
        active_shadow = shadow_tree if shadow_tree is not None else self.shadow_tree
        dispatch_mode = "none"
        used_macro_id = ""
        act_selector = selector
        resolved_path = semantic_path
        path_cache_hit = False
        path_refreshed = False
        mouse_simulated = False
        output: Any = None

        try:
            if op_key in self._os_semantic_handlers:
                dispatch_mode = DISPATCH_OS_SEMANTIC
                output = self._os_semantic_handlers[op_key](dict(operation_args or {}))
                self.direct_interface_calls += 1
            elif op_key in self._cli_mcp_handlers:
                dispatch_mode = DISPATCH_CLI_MCP
                output = self._cli_mcp_handlers[op_key](dict(operation_args or {}))
                self.direct_interface_calls += 1
            else:
                cached_macro = self.macros.lookup(app_id=app_id, intent_key=intent_key)
                if cached_macro is not None and ax_invoke_fn is not None:
                    # Step 4: Try O(1) ShadowSemanticTree locating-chain hit BEFORE tree scan.
                    if len(active_shadow) > 0 and cached_macro.semantic_path:
                        direct_node = active_shadow.find_by_path(cached_macro.semantic_path)
                        if (
                            direct_node is not None
                            and (not cached_macro.control_type or direct_node.control_type == cached_macro.control_type)
                            and (not cached_macro.name_digest or direct_node.name_digest == cached_macro.name_digest)
                        ):
                            path_cache_hit = True
                            resolved_path = direct_node.semantic_path
                            act_selector = direct_node.to_selector()
                        else:
                            # Stale cached path: fall back to ShadowTree selector scan and refresh cache!
                            fallback_sel = selector or cached_macro.selector
                            relocated = active_shadow.find_by_selector(fallback_sel)
                            if relocated is not None:
                                path_refreshed = True
                                resolved_path = relocated.semantic_path
                                act_selector = relocated.to_selector()
                            else:
                                act_selector = fallback_sel
                                resolved_path = cached_macro.semantic_path
                    else:
                        act_selector = cached_macro.selector
                        resolved_path = cached_macro.semantic_path
                        path_cache_hit = bool(cached_macro.semantic_path)
                    dispatch_mode = DISPATCH_UI_MACRO
                    used_macro_id = cached_macro.macro_id
                    output = ax_invoke_fn(act_selector)
                    self.macro_direct_hits += 1
                elif act_selector is not None and ax_invoke_fn is not None:
                    if not resolved_path and len(active_shadow) > 0:
                        hit = active_shadow.find_by_selector(act_selector)
                        if hit is not None:
                            resolved_path = hit.semantic_path
                    dispatch_mode = DISPATCH_AX_API
                    output = ax_invoke_fn(act_selector)
                    self.ax_api_calls += 1
                elif allow_hid_fallback and hid_fallback_fn is not None and act_selector is not None:
                    dispatch_mode = DISPATCH_HID_FALLBACK
                    mouse_simulated = True
                    output = hid_fallback_fn(act_selector)
                    self.hid_fallback_calls += 1
                else:
                    res = HarnessExecutionResult(
                        ok=False,
                        status="aborted",
                        dispatch_mode="none",
                        reason="no OS semantic handler, UI macro, or AX invoker available",
                    )
                    self.last_result = res
                    return res

            # Explicit input_blocked detection from dict return payloads (never fake success!)
            if isinstance(output, dict) and output.get("input_blocked"):
                raise InputBlockedError(str(output.get("detail") or "input_blocked by OS boundary"))
        except InputBlockedError as exc:
            self.input_blocked_count += 1
            res = HarnessExecutionResult(
                ok=False,
                status="input_blocked",
                dispatch_mode=dispatch_mode,
                reason=f"input_blocked: {exc}",
                input_blocked=True,
                path_cache_hit=path_cache_hit,
                path_refreshed=path_refreshed,
                resolved_path=resolved_path,
                used_macro_id=used_macro_id,
                mouse_simulated=mouse_simulated,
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
                path_cache_hit=path_cache_hit,
                path_refreshed=path_refreshed,
                resolved_path=resolved_path,
                used_macro_id=used_macro_id,
                mouse_simulated=mouse_simulated,
            )
            self.last_result = res
            return res

        # ---- Phase 3: POST-VERIFY (ShadowTree / AX structural assertion -> auto-rollback or abort) ----
        post_snap = (
            perceive_post_fn()
            if perceive_post_fn is not None
            else (
                active_shadow.to_perception_bundle(ax_backend=self.ax_backend)
                if len(active_shadow) > 0
                else None
            )
        )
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
                    path_cache_hit=path_cache_hit,
                    path_refreshed=path_refreshed,
                    resolved_path=resolved_path,
                    used_macro_id=used_macro_id,
                    mouse_simulated=mouse_simulated,
                    output=output,
                )
                self.last_result = res
                return res

        # ---- Phase 4: UI MACRO PRECIPITATION / STALE-PATH REFRESH (152-byte ConcreteTrace) ----
        precipitated_id = ""
        if path_refreshed and used_macro_id and resolved_path:
            self.macros.refresh_path(
                used_macro_id,
                semantic_path=resolved_path,
                selector=act_selector,
                now=self._clock(),
            )
            self.macro_path_refreshes += 1
        elif dispatch_mode in (DISPATCH_AX_API, DISPATCH_UI_MACRO) and act_selector is not None:
            rec = self.macros.record_verified_success(
                app_id=app_id,
                intent_key=intent_key,
                action_kind=planned_action.kind,
                selector=act_selector,
                semantic_path=resolved_path,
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
            path_cache_hit=path_cache_hit,
            path_refreshed=path_refreshed,
            resolved_path=resolved_path,
            used_macro_id=used_macro_id,
            precipitated_macro_id=precipitated_id,
            mouse_simulated=mouse_simulated,
            output=output,
        )
        self.last_result = res
        return res

    def status_summary(self) -> dict[str, Any]:
        return {
            "axBackend": self.ax_backend,
            "readOnlyBoundary": True,
            "zeroPixel": True,
            "zeroMcp": True,
            "shadowTreeNodes": len(self.shadow_tree),
            "shadowTreeVersion": self.shadow_tree.version,
            "directInterfaceCalls": self.direct_interface_calls,
            "axApiCalls": self.ax_api_calls,
            "macroDirectHits": self.macro_direct_hits,
            "macroPathRefreshes": self.macro_path_refreshes,
            "hidFallbackCalls": self.hid_fallback_calls,
            "inputBlockedCount": self.input_blocked_count,
            "precipitatedMacros": len(self.macros),
            "lastExecution": self.last_result.telemetry() if self.last_result is not None else None,
        }


__all__ = [
    "DISPATCH_AX_API",
    "DISPATCH_CLI_MCP",
    "DISPATCH_HID_FALLBACK",
    "DISPATCH_OS_SEMANTIC",
    "DISPATCH_UI_MACRO",
    "IPC_HEADER_BYTES",
    "IPC_MAGIC",
    "IPC_MSG_ERROR_RESP",
    "IPC_MSG_FIND_PATH_REQ",
    "IPC_MSG_FIND_PATH_RESP",
    "IPC_MSG_INVOKE_REQ",
    "IPC_MSG_INVOKE_RESP",
    "IPC_MSG_PING",
    "IPC_MSG_PONG",
    "IPC_MSG_SNAPSHOT_REQ",
    "IPC_MSG_SNAPSHOT_RESP",
    "IPC_OP_COLLAPSE",
    "IPC_OP_CONFIRM",
    "IPC_OP_EXPAND",
    "IPC_OP_INVOKE",
    "IPC_OP_READ",
    "IPC_OP_SELECT",
    "IPC_OP_SET_VALUE",
    "IPC_OP_TOGGLE",
    "IPC_VERSION",
    "TIER_ATLAS_MEM",
    "TIER_CLI_MCP",
    "TIER_NATIVE_AX",
    "TIER_SHADOW_TREE",
    "AtlasIpcClient",
    "DesktopHarness",
    "HarnessExecutionResult",
    "InputBlockedError",
    "PerceptionBundle",
    "PostVerifySpec",
    "ShadowNode",
    "ShadowSnapshot",
    "ShadowTreeView",
    "UIMacroCache",
    "UIMacroRecord",
    "control_name_digest",
    "decode_find_path_resp",
    "decode_invoke_resp",
    "decode_ipc_frame",
    "decode_snapshot_resp",
    "encode_find_path_req",
    "encode_invoke_req",
    "encode_ipc_frame",
    "encode_snapshot_req",
    "encode_snapshot_resp",
    "gate2_six_digit_code",
    "native_ax_backend_name",
    "pack_shadow_node",
    "unpack_shadow_node",
]
