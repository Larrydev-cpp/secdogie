"""Lightweight loopback-only HTTP + WebSocket bridge for ``LifeDaemon`` (``127.0.0.1:47158``).

Allows ``https://secdogie.com``, ``https://ai.am000.dpdns.org``, and loopback pages to probe
and talk directly to the user's running local ``secdogie-life`` daemon with full Chrome/Edge
Private Network Access (PNA) preflight support (``Access-Control-Allow-Private-Network: true``)
and zero third-party dependencies (100% Python stdlib).

Security boundaries:
- Strictly refuses any non-loopback bind host (fail-closed ``ValueError``).
- Strictly validates ``Origin`` against explicit allowlist for all browser CORS/PNA and
  WebSocket upgrade requests (disallowed origins receive HTTP ``403`` with no CORS headers).
- Keeps all dialogue plaintext strictly on local loopback (never transmitted to cloud Workers).
"""
from __future__ import annotations

import base64
import errno
import hashlib
import json
import logging
import secrets
import socket
import struct
import threading
import time
import urllib.parse
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .daemon import LifeDaemon

log = logging.getLogger(__name__)

DEFAULT_LOCAL_API_HOST = "127.0.0.1"
DEFAULT_LOCAL_API_PORT = 47158
PAIR_CODE_TTL_SEC = 600.0
MAX_HTTP_BODY_BYTES = 512 * 1024
MAX_WS_FRAME_BYTES = 256 * 1024
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

DEFAULT_ALLOWED_ORIGINS: frozenset[str] = frozenset(
    {
        "https://secdogie.com",
        "https://www.secdogie.com",
        "https://ai.am000.dpdns.org",
    }
)
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})


def normalize_origin(raw: str) -> str:
    """Extract normalized ``scheme://host[:port]`` from a URL or Origin header."""
    s = (raw or "").strip()
    if not s:
        return ""
    parsed = urllib.parse.urlsplit(s)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parsed.port
    default_port = 443 if parsed.scheme == "https" else 80
    if port is not None and port != default_port:
        return f"{parsed.scheme}://{host}:{port}"
    return f"{parsed.scheme}://{host}"


def is_allowed_origin(origin: str, extra_origins: frozenset[str] = frozenset()) -> bool:
    """Return True iff ``origin`` is an authorized SecDogie web origin or HTTP loopback origin."""
    norm = normalize_origin(origin)
    if not norm:
        return False
    if norm in DEFAULT_ALLOWED_ORIGINS or norm in extra_origins:
        return True
    parsed = urllib.parse.urlsplit(norm)
    if parsed.scheme == "http" and (parsed.hostname or "").lower() in ("127.0.0.1", "localhost"):
        return True
    return False


def _ws_build_frame(opcode: int, payload: bytes) -> bytes:
    """Encode an unmasked RFC 6455 server-to-client WebSocket frame."""
    header = bytearray([0x80 | (opcode & 0x0F)])
    n = len(payload)
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", n))
    return bytes(header) + payload


def _recv_exact(conn: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _ws_read_frame(conn: socket.socket) -> tuple[int, bytes] | None:
    """Decode one RFC 6455 client-to-server WebSocket frame (returns ``(opcode, payload)``)."""
    head = _recv_exact(conn, 2)
    if head is None:
        return None
    opcode = head[0] & 0x0F
    masked = (head[1] & 0x80) != 0
    length = head[1] & 0x7F
    if length == 126:
        ext = _recv_exact(conn, 2)
        if ext is None:
            return None
        (length,) = struct.unpack("!H", ext)
    elif length == 127:
        ext = _recv_exact(conn, 8)
        if ext is None:
            return None
        (length,) = struct.unpack("!Q", ext)
    if length > MAX_WS_FRAME_BYTES:
        return None
    mask_key = _recv_exact(conn, 4) if masked else b""
    if masked and mask_key is None:
        return None
    payload = _recv_exact(conn, length) if length else b""
    if payload is None:
        return None
    if masked and mask_key:
        payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return opcode, payload


class _ReuseAddrThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True
    block_on_close = False

    def server_bind(self) -> None:
        """Bind loopback socket directly without HTTPServer's blocking ``socket.getfqdn`` lookup."""
        import socketserver

        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


class _WSClient:
    def __init__(self, conn: socket.socket) -> None:
        self.conn = conn
        self.lock = threading.Lock()
        self.closed = False

    def send_json(self, obj: dict[str, Any]) -> bool:
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return self.send_frame(0x1, data)

    def send_frame(self, opcode: int, payload: bytes) -> bool:
        frame = _ws_build_frame(opcode, payload)
        with self.lock:
            if self.closed:
                return False
            try:
                self.conn.sendall(frame)
                return True
            except OSError:
                self.closed = True
                return False

    def close(self) -> None:
        with self.lock:
            if self.closed:
                return
            self.closed = True
            try:
                self.conn.sendall(_ws_build_frame(0x8, b""))
            except OSError:
                pass
            try:
                self.conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class LocalLifeBridge:
    """Loopback HTTP + WebSocket server attached to a running ``LifeDaemon``."""

    def __init__(
        self,
        daemon: LifeDaemon,
        *,
        host: str = DEFAULT_LOCAL_API_HOST,
        port: int = DEFAULT_LOCAL_API_PORT,
        strict_port: bool = False,
        allowed_origins: tuple[str, ...] = (),
        on_pair_code_issued: Callable[[str], bool] | None = None,
    ) -> None:
        host_clean = (host or "").strip().lower()
        if host_clean not in _LOOPBACK_HOSTS:
            raise ValueError(f"LocalLifeBridge must bind strictly to loopback, refused host={host!r}")
        self.daemon = daemon
        self.host = host_clean
        self.requested_port = int(port)
        self.strict_port = bool(strict_port)
        self.extra_origins: frozenset[str] = frozenset(
            norm for raw in allowed_origins if (norm := normalize_origin(raw))
        )
        self.on_pair_code_issued = on_pair_code_issued

        self._started_at = time.time()
        self._pair_lock = threading.Lock()
        self._pair_code: str = ""
        self._pair_expires_at: float = 0.0
        self._pair_hub_registered: bool = False

        self._ws_lock = threading.Lock()
        self._ws_clients: list[_WSClient] = []

        self._server: _ReuseAddrThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0
        self._stopped = False

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}" if self.port else ""

    @property
    def ws_url(self) -> str:
        return f"ws://{self.host}:{self.port}/api/local/ws" if self.port else ""

    @property
    def running(self) -> bool:
        return self._server is not None and not self._stopped

    def issue_pair_code(self, *, force_rotate: bool = False) -> dict[str, Any]:
        """Return active 6-digit pairing code (rotating on expiry or when ``force_rotate=True``)."""
        now = time.time()
        rotated = False
        with self._pair_lock:
            if force_rotate or not self._pair_code or now >= self._pair_expires_at:
                self._pair_code = f"{secrets.randbelow(1_000_000):06d}"
                self._pair_expires_at = now + PAIR_CODE_TTL_SEC
                self._pair_hub_registered = False
                rotated = True
            code = self._pair_code
            expires_at = self._pair_expires_at
            hub_reg = self._pair_hub_registered

        if (rotated or not hub_reg) and self.on_pair_code_issued is not None:
            try:
                ok = bool(self.on_pair_code_issued(code))
                if ok:
                    with self._pair_lock:
                        if self._pair_code == code:
                            self._pair_hub_registered = True
                            hub_reg = True
            except Exception as exc:  # noqa: BLE001
                log.debug("Failed to publish pair code to hub: %s", exc)

        return {
            "ok": True,
            "code": code,
            "did": self.daemon.identity.did,
            "node_id": self.daemon.cfg.node_id,
            "public_key_b64": self.daemon.identity.verify_key_b64,
            "expires_at": int(expires_at * 1000),
            "ttl_sec": max(0, int(expires_at - time.time())),
            "hub_registered": hub_reg,
            "hub_url": self.daemon.cfg.hub_url,
        }

    def verify_pair_code(self, candidate: str) -> bool:
        cleaned = "".join(ch for ch in (candidate or "") if ch.isdigit())
        if len(cleaned) != 6:
            return False
        with self._pair_lock:
            if not self._pair_code or time.time() >= self._pair_expires_at:
                return False
            return secrets.compare_digest(cleaned, self._pair_code)

    def set_pair_hub_registered(self, code: str, registered: bool = True) -> None:
        with self._pair_lock:
            if self._pair_code == code:
                self._pair_hub_registered = bool(registered)

    def sign_auth_challenge(self, challenge: str) -> dict[str, Any]:
        """Sign a short auth challenge string with this daemon's Ed25519 identity."""
        text = (challenge or "").strip()
        if not text or len(text) > 512:
            raise ValueError("challenge must be 1..512 characters")
        sig = self.daemon.identity.sign(text.encode("utf-8"))
        return {
            "ok": True,
            "did": self.daemon.identity.did,
            "node_id": self.daemon.cfg.node_id,
            "public_key_b64": self.daemon.identity.verify_key_b64,
            "challenge": text,
            "signature_b64": base64.b64encode(sig).decode("ascii"),
            "signature_hex": sig.hex(),
        }

    def build_health_payload(self) -> dict[str, Any]:
        g_stat = self.daemon.genesis_status().to_dict()
        return {
            "ok": True,
            "service": "secdogie-life-local",
            "node_id": self.daemon.cfg.node_id,
            "did": self.daemon.identity.did,
            "public_key_b64": self.daemon.identity.verify_key_b64,
            "online": not self.daemon.cfg.offline_mode,
            "offline_mode": self.daemon.cfg.offline_mode,
            "mode": self.daemon.mode.value,
            "cycle_count": self.daemon.cycle_count,
            "sleep_cycles": self.daemon.sleep_cycles,
            "uptime_sec": max(0, int(time.time() - self._started_at)),
            "anchor_count": len(self.daemon.dag),
            "anchor_slab_bytes": self.daemon.dag.total_bytes,
            "merkle_root": self.daemon.dag.root_hash_hex(),
            "world_model_ver": self.daemon.cortex.world_model_ver,
            "encoding_mode": self.daemon.quantizer.encoding_mode.value,
            "mounted_shards": int(g_stat.get("mounted_shards", len(self.daemon.memory_pool))),
            "genesis_status": g_stat,
            "pending_proactive": len(self.daemon.scheduler.event_queue),
            "deferred_proactive": len(self.daemon.scheduler.deferred_queue),
            "focus_state": self.daemon.scheduler.focus_state.value,
            "abstraction_count": len(self.daemon.abstractions),
            "hub_url": self.daemon.cfg.hub_url,
            "local_api_url": self.base_url,
            "ws_url": self.ws_url,
        }

    def _iter_shard_files(self) -> list[Path]:
        seen: set[Path] = set()
        found: list[Path] = []
        pool = getattr(self.daemon, "memory_pool", None)
        shards_obj = getattr(pool, "_shards", None) or getattr(pool, "shards", None) or []
        if isinstance(shards_obj, dict):
            shards_iter = shards_obj.values()
        else:
            shards_iter = shards_obj
        for sh in shards_iter:
            p = getattr(sh, "path", None)
            if p is not None:
                rp = Path(p).resolve()
                if rp.is_file() and rp.suffix == ".sdmem" and rp not in seen:
                    seen.add(rp)
                    found.append(rp)
        born_dir = getattr(self.daemon.cfg, "state_dir", None)
        if born_dir is not None:
            cand_dir = Path(born_dir) / "born"
            if cand_dir.is_dir():
                for fp in sorted(cand_dir.glob("*.sdmem")):
                    rp = fp.resolve()
                    if rp.is_file() and rp not in seen:
                        seen.add(rp)
                        found.append(rp)
        return found

    def _shard_sha256_cached(self, path: Path, size: int, mtime_ns: int) -> str:
        cache = getattr(self, "_shard_hash_cache", None)
        if cache is None:
            cache = {}
            self._shard_hash_cache = cache
        key = (str(path), size, mtime_ns)
        if key in cache:
            return cache[key]
        h = hashlib.sha256()
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(262144)
                if not chunk:
                    break
                h.update(chunk)
        digest = h.hexdigest()
        cache[key] = digest
        return digest

    def list_local_shards(self, *, max_bytes: int = 64 * 1024 * 1024) -> dict[str, Any]:
        """Return read-only SDMEM001 v2 shard manifest for OPFS browser sync."""
        entries: list[dict[str, Any]] = []
        for path in self._iter_shard_files():
            try:
                st = path.stat()
                if st.st_size < 44 or st.st_size > max_bytes:
                    continue
                with path.open("rb") as fh:
                    hdr = fh.read(44)
                if len(hdr) < 44 or hdr[:8] != b"SDMEM001":
                    continue
                version, num_subkeys, key_dim, value_dim, n_recs = struct.unpack_from("<IIIII", hdr, 8)
                shard_id = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in path.stem)[:96]
                sha = self._shard_sha256_cached(path, st.st_size, st.st_mtime_ns)
                entries.append(
                    {
                        "id": shard_id,
                        "filename": path.name,
                        "url": f"/api/local/shards/{urllib.parse.quote(shard_id, safe='')}",
                        "format": "SDMEM001",
                        "version": int(version),
                        "num_subkeys": int(num_subkeys),
                        "key_dim": int(key_dim),
                        "value_dim": int(value_dim),
                        "records": int(n_recs),
                        "bytes": int(st.st_size),
                        "sha256": sha,
                    }
                )
            except OSError:
                continue
        return {
            "ok": True,
            "schema": "secdogie.genesis.manifest.v1",
            "node_id": self.daemon.cfg.node_id,
            "did": self.daemon.identity.did,
            "shards": entries,
        }

    def resolve_local_shard(self, shard_id: str, *, max_bytes: int = 64 * 1024 * 1024) -> tuple[Path, str] | None:
        """Strictly resolve an allowed shard ID to its canonical path + SHA-256 (zero path traversal)."""
        clean = (shard_id or "").strip()
        if not clean or "/" in clean or "\\" in clean or ".." in clean:
            return None
        for path in self._iter_shard_files():
            cand_id = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in path.stem)[:96]
            if cand_id == clean:
                st = path.stat()
                if 44 <= st.st_size <= max_bytes:
                    return path, self._shard_sha256_cached(path, st.st_size, st.st_mtime_ns)
        return None

    def broadcast(self, event: dict[str, Any]) -> None:
        """Push a JSON notification to all connected local WebSocket clients."""
        with self._ws_lock:
            clients = list(self._ws_clients)
        dead: list[_WSClient] = []
        for client in clients:
            if not client.send_json(event):
                dead.append(client)
        if dead:
            with self._ws_lock:
                self._ws_clients = [c for c in self._ws_clients if c not in dead]

    def _register_ws(self, client: _WSClient) -> None:
        with self._ws_lock:
            self._ws_clients.append(client)

    def _unregister_ws(self, client: _WSClient) -> None:
        with self._ws_lock:
            self._ws_clients = [c for c in self._ws_clients if c is not client]

    def start(self) -> int:
        """Bind loopback socket and spawn daemon listener thread; returns bound port."""
        bridge = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                log.debug("local_api: " + format, *args)

            def _origin_check(self) -> tuple[bool, str]:
                origin = (self.headers.get("Origin") or "").strip()
                if not origin:
                    return True, ""
                if is_allowed_origin(origin, bridge.extra_origins):
                    return True, origin
                return False, origin

            def _write_cors_headers(self, origin: str) -> None:
                if origin:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Access-Control-Allow-Private-Network", "true")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                    self.send_header(
                        "Access-Control-Allow-Headers",
                        "Content-Type, Authorization, X-SecDogie-Client",
                    )
                    self.send_header("Access-Control-Max-Age", "600")
                    self.send_header("Vary", "Origin, Access-Control-Request-Private-Network")

            def _send_json(self, status: int, data: dict[str, Any], origin: str = "") -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.close_connection = True
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Connection", "close")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self._write_cors_headers(origin)
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self) -> dict[str, Any] | None:
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    return None
                if length <= 0:
                    return {}
                if length > MAX_HTTP_BODY_BYTES:
                    return None
                raw = self.rfile.read(length)
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return None
                return parsed if isinstance(parsed, dict) else None

            def handle_one_request(self) -> None:
                if bridge._stopped:
                    self.close_connection = True
                    return
                super().handle_one_request()

            def do_OPTIONS(self) -> None:  # noqa: N802
                ok, origin = self._origin_check()
                if not ok:
                    self._send_json(403, {"ok": False, "error": "origin_not_allowed"})
                    return
                self.close_connection = True
                self.send_response(204)
                self._write_cors_headers(origin)
                if not origin and self.headers.get("Access-Control-Request-Private-Network"):
                    self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()

            def do_GET(self) -> None:  # noqa: N802
                if bridge._stopped:
                    self._send_json(503, {"ok": False, "error": "bridge_stopped"})
                    return
                ok, origin = self._origin_check()
                if not ok:
                    self._send_json(403, {"ok": False, "error": "origin_not_allowed"})
                    return
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path
                params = urllib.parse.parse_qs(parsed.query)

                if path == "/api/local/ws":
                    self._handle_ws_upgrade(origin)
                    return

                if path == "/api/local/health":
                    self._send_json(200, bridge.build_health_payload(), origin)
                    return

                if path == "/api/local/dialogue":
                    since = 0
                    if "since" in params and params["since"]:
                        try:
                            since = max(0, int(params["since"][0]))
                        except ValueError:
                            since = 0
                    snap = bridge.daemon.dialogue_snapshot(since=since)
                    self._send_json(200, snap, origin)
                    return

                if path == "/api/local/pair":
                    rotate = (params.get("rotate", ["0"])[0] == "1")
                    self._send_json(200, bridge.issue_pair_code(force_rotate=rotate), origin)
                    return

                if path == "/api/local/anchors":
                    slab = bridge.daemon.export_anchor_slab()
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "node_id": bridge.daemon.cfg.node_id,
                            "did": bridge.daemon.identity.did,
                            "anchor_count": len(slab) // 30,
                            "slab_bytes": len(slab),
                            "merkle_root": bridge.daemon.dag.root_hash_hex(),
                            "slab_b64": base64.b64encode(slab).decode("ascii"),
                        },
                        origin,
                    )
                    return

                if path == "/api/local/shards":
                    self._send_json(200, bridge.list_local_shards(), origin)
                    return

                if path.startswith("/api/local/shards/"):
                    raw_id = urllib.parse.unquote(path[len("/api/local/shards/") :])
                    resolved = bridge.resolve_local_shard(raw_id)
                    if resolved is None:
                        self._send_json(404, {"ok": False, "error": "shard_not_found"}, origin)
                        return
                    shard_path, sha_hex = resolved
                    try:
                        size = shard_path.stat().st_size
                        self.close_connection = True
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Length", str(size))
                        self.send_header("X-Shard-SHA256", sha_hex)
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Connection", "close")
                        self._write_cors_headers(origin)
                        self.end_headers()
                        with shard_path.open("rb") as fh:
                            while True:
                                chunk = fh.read(262144)
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                    except OSError:
                        self._send_json(500, {"ok": False, "error": "shard_read_error"}, origin)
                    return

                if path == "/api/local/self-model":
                    self._send_json(200, {"ok": True, **bridge.daemon.consciousness_snapshot()}, origin)
                    return

                self._send_json(404, {"ok": False, "error": "not_found"}, origin)

            def do_POST(self) -> None:  # noqa: N802
                ok, origin = self._origin_check()
                if not ok:
                    self._send_json(403, {"ok": False, "error": "origin_not_allowed"})
                    return
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path
                body = self._read_json()
                if body is None:
                    self._send_json(400, {"ok": False, "error": "invalid_json_body"}, origin)
                    return

                if path == "/api/local/dialogue":
                    action = str(body.get("action") or "").strip().lower()
                    focus = str(body.get("focus_state") or "").strip().lower()
                    if focus in ("available", "deep_focus"):
                        from .utterance_gate import UserFocusState

                        st = UserFocusState.DEEP_FOCUS if focus == "deep_focus" else UserFocusState.AVAILABLE
                        flushed = bridge.daemon.set_user_focus(st)
                        resp = {
                            "ok": True,
                            "focus_state": st.value,
                            "flushed_events": [ev.to_dict() for ev in flushed],
                            "health": bridge.build_health_payload(),
                        }
                        if flushed:
                            bridge.broadcast({"type": "proactive", "events": resp["flushed_events"]})
                        self._send_json(200, resp, origin)
                        return

                    if action == "sleep":
                        insight = str(body.get("surprise_insight") or "")
                        surprise = float(body.get("surprise_score") or 0.0)
                        rep = bridge.daemon.tick(
                            force_sleep=True,
                            surprise_score=surprise,
                            surprise_insight=insight,
                        )
                        ev_dict = rep.proactive_event.to_dict() if rep.proactive_event else None
                        resp = {
                            "ok": True,
                            "action": "sleep",
                            "mode": rep.mode.value,
                            "cycle": rep.cycle,
                            "sleep_cycles": bridge.daemon.sleep_cycles,
                            "new_anchor_id": rep.new_anchor_id,
                            "proactive_event": ev_dict,
                            "health": bridge.build_health_payload(),
                        }
                        bridge.broadcast({"type": "pulse", "health": resp["health"], "proactive_event": ev_dict})
                        self._send_json(200, resp, origin)
                        return

                    if action == "cycle_mode":
                        new_mode = bridge.daemon.cycle_cognitive_mode()
                        resp = {"ok": True, "action": "cycle_mode", "mode": new_mode.value, "health": bridge.build_health_payload()}
                        bridge.broadcast({"type": "pulse", "health": resp["health"]})
                        self._send_json(200, resp, origin)
                        return

                    if action == "mint_anchor":
                        label = str(body.get("label") or f"manual-anchor:{bridge.daemon.cycle_count}")
                        minted = bridge.daemon.mint_manual_anchor(label)
                        minted["health"] = bridge.build_health_payload()
                        bridge.broadcast({"type": "pulse", "health": minted["health"]})
                        self._send_json(200, minted, origin)
                        return

                    if action == "genesis_pause":
                        changed = bridge.daemon.pause_genesis()
                        self._send_json(200, {"ok": True, "changed": changed, "health": bridge.build_health_payload()}, origin)
                        return

                    if action == "genesis_resume":
                        changed = bridge.daemon.resume_genesis()
                        self._send_json(200, {"ok": True, "changed": changed, "health": bridge.build_health_payload()}, origin)
                        return

                    if action == "genesis_budget":
                        try:
                            gb = float(body.get("disk_budget_gb") or 3.0)
                        except (TypeError, ValueError):
                            self._send_json(400, {"ok": False, "error": "invalid_disk_budget_gb"}, origin)
                            return
                        changed = bridge.daemon.set_genesis_disk_budget_gb(gb)
                        self._send_json(200, {"ok": True, "changed": changed, "health": bridge.build_health_payload()}, origin)
                        return

                    if action == "proactive_emit":
                        insight = str(body.get("text") or "").strip()
                        surprise = float(body.get("surprise_score") or 0.85)
                        if not insight:
                            self._send_json(400, {"ok": False, "error": "text_required"}, origin)
                            return
                        rep = bridge.daemon.tick(surprise_score=surprise, surprise_insight=insight)
                        ev_dict = rep.proactive_event.to_dict() if rep.proactive_event else None
                        resp = {
                            "ok": True,
                            "spoke": rep.utterance.should_speak,
                            "deferred": rep.utterance.deferred,
                            "proactive_event": ev_dict,
                            "health": bridge.build_health_payload(),
                        }
                        if ev_dict:
                            bridge.broadcast({"type": "proactive", "events": [ev_dict]})
                        self._send_json(200, resp, origin)
                        return

                    text = str(body.get("text") or "").strip()
                    if not text:
                        self._send_json(400, {"ok": False, "error": "text_required"}, origin)
                        return
                    locale = str(body.get("locale") or "zh").strip().lower()
                    turn = bridge.daemon.respond_dialogue(text, locale=locale)
                    turn["health"] = bridge.build_health_payload()
                    bridge.broadcast({"type": "dialogue", "turn": turn})
                    self._send_json(200, turn, origin)
                    return

                if path == "/api/local/pair":
                    challenge = body.get("challenge")
                    if isinstance(challenge, str) and challenge.strip():
                        try:
                            signed = bridge.sign_auth_challenge(challenge)
                        except ValueError as exc:
                            self._send_json(400, {"ok": False, "error": str(exc)}, origin)
                            return
                        self._send_json(200, signed, origin)
                        return

                    code_in = body.get("code")
                    if isinstance(code_in, str) and code_in.strip():
                        verified = bridge.verify_pair_code(code_in)
                        status = 200 if verified else 401
                        self._send_json(
                            status,
                            {
                                "ok": verified,
                                "verified": verified,
                                "did": bridge.daemon.identity.did if verified else "",
                                "node_id": bridge.daemon.cfg.node_id if verified else "",
                            },
                            origin,
                        )
                        return

                    action = str(body.get("action") or "issue").strip().lower()
                    self._send_json(
                        200,
                        bridge.issue_pair_code(force_rotate=(action in ("rotate", "refresh", "new"))),
                        origin,
                    )
                    return

                if path == "/api/local/anchors":
                    slab_b64 = str(body.get("slab_b64") or "").strip()
                    peer_id = str(body.get("peer_node_id") or "browser-node").strip()[:48]
                    if not slab_b64:
                        self._send_json(400, {"ok": False, "error": "slab_b64_required"}, origin)
                        return
                    try:
                        raw = base64.b64decode(slab_b64, validate=True)
                    except Exception:  # noqa: BLE001
                        self._send_json(400, {"ok": False, "error": "invalid_base64"}, origin)
                        return
                    if len(raw) % 30 != 0:
                        self._send_json(400, {"ok": False, "error": "slab_not_multiple_of_30"}, origin)
                        return
                    rep, ev = bridge.daemon.merge_remote_slab(peer_id, raw, emit_proactive_report=True)
                    ev_dict = ev.to_dict() if ev is not None else None
                    if ev_dict:
                        bridge.broadcast({"type": "proactive", "events": [ev_dict]})
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "added": rep.added,
                            "duplicates": rep.duplicates_skipped,
                            "duplicates_skipped": rep.duplicates_skipped,
                            "corrupted_rejected": rep.corrupted_rejected,
                            "anchor_count": len(bridge.daemon.dag),
                            "merkle_root": bridge.daemon.dag.root_hash_hex(),
                            "proactive_event": ev_dict,
                        },
                        origin,
                    )
                    return

                if path == "/api/local/self-model/ground":
                    dim = str(body.get("dimension") or "").strip()
                    val = str(body.get("value") or "").strip()
                    if not dim or not val:
                        self._send_json(400, {"ok": False, "error": "dimension_and_value_required"}, origin)
                        return
                    try:
                        entry = bridge.daemon.ground_self_belief(dim, val)
                    except ValueError as exc:
                        self._send_json(400, {"ok": False, "error": str(exc)}, origin)
                        return
                    self._send_json(
                        200,
                        {"ok": True, "belief": entry.to_dict(), "self_model": bridge.daemon.self_model.snapshot()},
                        origin,
                    )
                    return

                if path in ("/api/local/ambient", "/api/ambient"):
                    try:
                        res = bridge.daemon.ingest_ambient_event(body)
                    except ValueError as exc:
                        self._send_json(400, {"ok": False, "error": str(exc)}, origin)
                        return
                    self._send_json(200, {"ok": True, **res}, origin)
                    return

                self._send_json(404, {"ok": False, "error": "not_found"}, origin)

            def _handle_ws_upgrade(self, origin: str) -> None:
                upgrade = (self.headers.get("Upgrade") or "").strip().lower()
                ws_key = (self.headers.get("Sec-WebSocket-Key") or "").strip()
                if upgrade != "websocket" or not ws_key:
                    self._send_json(426, {"ok": False, "error": "websocket_upgrade_required"}, origin)
                    return
                accept = base64.b64encode(
                    hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
                ).decode("ascii")
                resp_lines = [
                    "HTTP/1.1 101 Switching Protocols",
                    "Upgrade: websocket",
                    "Connection: Upgrade",
                    f"Sec-WebSocket-Accept: {accept}",
                ]
                if origin:
                    resp_lines.append(f"Access-Control-Allow-Origin: {origin}")
                    resp_lines.append("Access-Control-Allow-Private-Network: true")
                resp_lines.extend(["", ""])
                self.connection.sendall("\r\n".join(resp_lines).encode("ascii"))

                client = _WSClient(self.connection)
                bridge._register_ws(client)
                self.close_connection = True
                try:
                    client.send_json({"type": "hello", "health": bridge.build_health_payload()})
                    self.connection.settimeout(30.0)
                    while not bridge._stopped and not client.closed:
                        try:
                            frame = _ws_read_frame(self.connection)
                        except TimeoutError:
                            client.send_frame(0x9, b"hb")
                            continue
                        except OSError:
                            break
                        if frame is None:
                            break
                        opcode, payload = frame
                        if opcode == 0x8:  # Close
                            break
                        if opcode == 0x9:  # Ping
                            client.send_frame(0xA, payload[:125])
                            continue
                        if opcode == 0x1:  # Text
                            try:
                                msg = json.loads(payload.decode("utf-8"))
                            except (UnicodeDecodeError, json.JSONDecodeError):
                                client.send_json({"type": "error", "error": "invalid_json"})
                                continue
                            if not isinstance(msg, dict):
                                continue
                            mtype = str(msg.get("type") or "").lower()
                            if mtype == "ping":
                                client.send_json({"type": "pong", "ts": int(time.time() * 1000)})
                            elif mtype == "health":
                                client.send_json({"type": "health", "health": bridge.build_health_payload()})
                            elif mtype == "dialogue":
                                text = str(msg.get("text") or "").strip()
                                if text:
                                    turn = bridge.daemon.respond_dialogue(
                                        text, locale=str(msg.get("locale") or "zh")
                                    )
                                    turn["health"] = bridge.build_health_payload()
                                    client.send_json({"type": "dialogue", "turn": turn})
                finally:
                    bridge._unregister_ws(client)
                    client.close()

        bind_port = self.requested_port
        try:
            server = _ReuseAddrThreadingHTTPServer((self.host, bind_port), _Handler)
        except OSError as exc:
            if self.strict_port or exc.errno not in (errno.EADDRINUSE, 10048, 48) or bind_port == 0:
                raise
            log.warning(
                "LocalLifeBridge port %s:%d busy; falling back to ephemeral loopback port",
                self.host,
                bind_port,
            )
            server = _ReuseAddrThreadingHTTPServer((self.host, 0), _Handler)

        self._server = server
        self.port = int(server.server_address[1])
        self._stopped = False
        self._thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.2},
            name=f"secdogie-local-api-{self.port}",
            daemon=True,
        )
        self._thread.start()
        return self.port

    def close(self) -> None:
        self._stopped = True
        with self._ws_lock:
            clients = list(self._ws_clients)
            self._ws_clients.clear()
        for c in clients:
            c.close()
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:  # noqa: BLE001
                pass
            try:
                srv.server_close()
            except Exception:  # noqa: BLE001
                pass
        thr = self._thread
        self._thread = None
        if thr is not None and thr.is_alive() and thr is not threading.current_thread():
            thr.join(timeout=2.0)


__all__ = [
    "DEFAULT_ALLOWED_ORIGINS",
    "DEFAULT_LOCAL_API_HOST",
    "DEFAULT_LOCAL_API_PORT",
    "PAIR_CODE_TTL_SEC",
    "LocalLifeBridge",
    "is_allowed_origin",
    "normalize_origin",
]
