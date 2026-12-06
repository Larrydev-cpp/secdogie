"""End-to-end verification of LifeDaemon loopback HTTP/WS bridge, Chrome PNA/CORS,
cross-language Python<->Worker Ed25519 DID login, and real Playwright Chromium probe."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import shutil
import socket
import struct
import subprocess
import time
from pathlib import Path

import pytest
from secdogie_life.daemon import LifeConfig, LifeDaemon
from secdogie_life.local_api import DEFAULT_LOCAL_API_PORT, LocalLifeBridge, is_allowed_origin

REPO_ROOT = Path(__file__).resolve().parents[2]
SITE_DIR = REPO_ROOT / "site"


def _http_req(port: int, method: str, path: str, *, headers: dict[str, str] | None = None, body: bytes = b""):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body or None, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, raw
    finally:
        conn.close()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def test_local_api_refuses_non_loopback_host(tmp_path):
    daemon = LifeDaemon(LifeConfig(node_id="n-sec", state_dir=tmp_path, enable_local_api=False))
    try:
        with pytest.raises(ValueError, match="loopback"):
            LocalLifeBridge(daemon, host="0.0.0.0", port=0)
    finally:
        daemon.close()


def test_local_api_pna_and_cors_preflight_allowlist(tmp_path):
    assert is_allowed_origin("https://ai.am000.dpdns.org")
    assert is_allowed_origin("https://secdogie.com")
    assert is_allowed_origin("http://127.0.0.1:8787")
    assert not is_allowed_origin("https://evil.example")

    daemon = LifeDaemon(
        LifeConfig(
            node_id="n-pna",
            state_dir=tmp_path,
            enable_local_api=True,
            local_api_port=0,
        )
    )
    try:
        assert daemon.local_api is not None
        port = daemon.local_api.port

        # Chrome/Edge Private Network Access preflight from https://ai.am000.dpdns.org
        st, hdrs, _ = _http_req(
            port,
            "OPTIONS",
            "/api/local/health",
            headers={
                "Origin": "https://ai.am000.dpdns.org",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        assert st == 204
        assert hdrs.get("access-control-allow-origin") == "https://ai.am000.dpdns.org"
        assert hdrs.get("access-control-allow-private-network") == "true"

        # Disallowed external Origin must fail closed with HTTP 403
        bad_st, _, _ = _http_req(
            port,
            "GET",
            "/api/local/health",
            headers={"Origin": "https://evil.example"},
        )
        assert bad_st == 403
    finally:
        daemon.close()


def test_local_api_bind_skips_blocking_getfqdn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbid_getfqdn(*_args, **_kwargs) -> str:
        raise AssertionError("socket.getfqdn must not run during loopback server_bind")

    monkeypatch.setattr(socket, "getfqdn", _forbid_getfqdn)
    daemon = LifeDaemon(
        LifeConfig(
            node_id="n-nodns",
            state_dir=tmp_path,
            enable_local_api=True,
            local_api_port=0,
        )
    )
    try:
        assert daemon.local_api is not None
        assert daemon.local_api.port > 0
        assert daemon.local_api._server is not None
        assert daemon.local_api._server.server_name == "127.0.0.1"
    finally:
        daemon.close()


def test_local_api_health_dialogue_pair_anchors_and_websocket(tmp_path):
    daemon = LifeDaemon(
        LifeConfig(
            node_id="n-loop",
            state_dir=tmp_path,
            enable_local_api=True,
            local_api_port=0,
        )
    )
    try:
        assert daemon.local_api is not None
        port = daemon.local_api.port
        origin_hdr = {"Origin": "https://secdogie.com"}

        st, hdrs, raw = _http_req(port, "GET", "/api/local/health", headers=origin_hdr)
        assert st == 200
        assert hdrs.get("access-control-allow-private-network") == "true"
        health = json.loads(raw.decode("utf-8"))
        assert health["ok"] is True
        assert health["did"].startswith("did:key:z")
        assert health["node_id"] == "n-loop"

        # Dialogue POST writes a verified 30B anchor & survives restart
        payload = json.dumps({"text": "tidal coral reef memory", "locale": "en"}).encode("utf-8")
        st2, _, raw2 = _http_req(
            port,
            "POST",
            "/api/local/dialogue",
            headers={**origin_hdr, "Content-Type": "application/json"},
            body=payload,
        )
        assert st2 == 200
        dlg = json.loads(raw2.decode("utf-8"))
        assert dlg["ok"] is True
        assert dlg["anchor_count"] >= 1
        assert len(dlg["anchor_hex"]) == 60

        # Pair code issuance & Ed25519 challenge signing
        st3, _, raw3 = _http_req(port, "GET", "/api/local/pair", headers=origin_hdr)
        assert st3 == 200
        pair = json.loads(raw3.decode("utf-8"))
        assert len(str(pair["code"])) == 6 and str(pair["code"]).isdigit()

        chal = json.dumps({"challenge": "secdogie-auth:unit-test:1234"}).encode("utf-8")
        st4, _, raw4 = _http_req(
            port,
            "POST",
            "/api/local/pair",
            headers={**origin_hdr, "Content-Type": "application/json"},
            body=chal,
        )
        assert st4 == 200
        signed = json.loads(raw4.decode("utf-8"))
        assert signed["did"] == daemon.identity.did
        sig_raw = base64.b64decode(signed["signature_b64"])
        assert len(sig_raw) == 64

        # Anchors export
        st5, _, raw5 = _http_req(port, "GET", "/api/local/anchors", headers=origin_hdr)
        assert st5 == 200
        anc = json.loads(raw5.decode("utf-8"))
        slab = base64.b64decode(anc["slab_b64"])
        assert len(slab) == anc["anchor_count"] * 30

        # Real RFC 6455 WebSocket handshake + broadcast event delivery
        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        expected_accept = base64.b64encode(
            hashlib.sha1((ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            req = (
                f"GET /api/local/ws HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Origin: https://ai.am000.dpdns.org\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {ws_key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode("ascii")
            sock.sendall(req)
            buf = b""
            while b"\r\n\r\n" not in buf:
                buf += sock.recv(4096)
            header_part, leftover = buf.split(b"\r\n\r\n", 1)
            assert b"101 Switching Protocols" in header_part
            assert expected_accept.encode("ascii") in header_part

            time.sleep(0.08)
            daemon.local_api.broadcast({"type": "proactive", "events": [{"utterance": "ws-live-ok"}]})
            sock.settimeout(3.0)
            while len(leftover) < 2:
                leftover += sock.recv(4096)
            # Parse first text frame (hello or proactive)
            seen_ws = ""
            for _ in range(3):
                if len(leftover) < 2:
                    leftover += sock.recv(4096)
                plen = leftover[1] & 0x7F
                off = 2
                if plen == 126:
                    while len(leftover) < 4:
                        leftover += sock.recv(4096)
                    plen = struct.unpack("!H", leftover[2:4])[0]
                    off = 4
                while len(leftover) < off + plen:
                    leftover += sock.recv(4096)
                frame_text = leftover[off : off + plen].decode("utf-8", errors="replace")
                leftover = leftover[off + plen :]
                seen_ws += frame_text
                if "ws-live-ok" in seen_ws:
                    break
            assert "ws-live-ok" in seen_ws
    finally:
        daemon.close()

    # Identity DID and dialogue history survive restart
    restarted = LifeDaemon(LifeConfig(node_id="n-loop", state_dir=tmp_path, enable_local_api=False))
    try:
        assert restarted.identity.did == health["did"]
        assert len(restarted.dag) >= 1
    finally:
        restarted.close()


def test_cross_language_python_did_signature_verified_by_cloudflare_worker(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    daemon = LifeDaemon(LifeConfig(node_id="n-xlang", state_dir=tmp_path, enable_local_api=False))
    try:
        challenge = "secdogie-auth:crosslang:1740000000"
        sig_b64 = base64.b64encode(daemon.identity.sign(challenge.encode("utf-8"))).decode("ascii")
        script = (
            "import worker from './worker.js';"
            "import { verifyEd25519Sync, pubkeyFromDid, base64ToBytes } from './ed25519.js';"
            "const did = process.env.TEST_DID;"
            "const msg = new TextEncoder().encode(process.env.TEST_MSG);"
            "const sig = base64ToBytes(process.env.TEST_SIG);"
            "const pk = pubkeyFromDid(did);"
            "const ok = verifyEd25519Sync(sig, msg, pk);"
            "if (!ok) { console.error('verify failed'); process.exit(2); }"
            "const env = { SESSION_SECRET: 'cross-lang-secret-32bytes-ok!' };"
            "const r = await worker.fetch(new Request('https://ai.am000.dpdns.org/api/auth/did/challenge', {"
            "  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ did })"
            "}), env);"
            "const d = await r.json();"
            "console.log(JSON.stringify({ ok, hasToken: Boolean(d.challenge_token) }));"
        )
        res = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=str(SITE_DIR),
            env={**os.environ, "TEST_DID": daemon.identity.did, "TEST_MSG": challenge, "TEST_SIG": sig_b64},
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout.strip())
        assert out == {"ok": True, "hasToken": True}
    finally:
        daemon.close()


def test_local_api_read_only_shard_relay_and_traversal_guard(tmp_path):
    core_src = SITE_DIR / "assets" / "genesis-core.sdmem"
    assert core_src.is_file(), f"Missing {core_src}"
    raw_expected = core_src.read_bytes()
    sha_expected = hashlib.sha256(raw_expected).hexdigest()

    born_dir = tmp_path / "born"
    born_dir.mkdir(parents=True, exist_ok=True)
    (born_dir / "genesis-core.sdmem").write_bytes(raw_expected)
    # Place a decoy non-shard secret outside born/ to verify traversal fails closed
    (tmp_path / "secret.txt").write_text("top-secret", encoding="utf-8")

    daemon = LifeDaemon(
        LifeConfig(
            node_id="n-shards",
            state_dir=tmp_path,
            enable_local_api=True,
            local_api_port=0,
        )
    )
    try:
        assert daemon.local_api is not None
        port = daemon.local_api.port
        origin = {"Origin": "https://secdogie.com"}
        st, hdrs, body = _http_req(port, "GET", "/api/local/shards", headers=origin)
        assert st == 200, (st, body)
        assert hdrs.get("access-control-allow-origin") == "https://secdogie.com"
        manifest = json.loads(body.decode("utf-8"))
        assert manifest["ok"] is True
        assert manifest["schema"] == "secdogie.genesis.manifest.v1"
        by_id = {s["id"]: s for s in manifest["shards"]}
        assert "genesis-core" in by_id
        entry = by_id["genesis-core"]
        assert entry["format"] == "SDMEM001"
        assert entry["version"] == 2
        assert entry["bytes"] == len(raw_expected)
        assert entry["sha256"] == sha_expected
        assert entry["records"] >= 1

        st2, hdrs2, raw2 = _http_req(port, "GET", "/api/local/shards/genesis-core", headers=origin)
        assert st2 == 200
        assert raw2 == raw_expected
        assert hdrs2.get("x-shard-sha256") == sha_expected

        for bad_path in (
            "/api/local/shards/..%2Fsecret.txt",
            "/api/local/shards/../secret.txt",
            "/api/local/shards/..%5Csecret.txt",
            "/api/local/shards/does-not-exist",
        ):
            bad_st, _, bad_body = _http_req(port, "GET", bad_path, headers=origin)
            assert bad_st in (400, 404), (bad_path, bad_st, bad_body)
            assert b"top-secret" not in bad_body
    finally:
        daemon.close()


def test_playwright_chromium_real_probe_live_local_to_standalone_and_ios_skip(tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    chrome = "/usr/bin/google-chrome"
    if not Path(chrome).exists():
        pytest.skip("google-chrome not available")
    if not _port_available(DEFAULT_LOCAL_API_PORT):
        pytest.skip(f"loopback port {DEFAULT_LOCAL_API_PORT} already in use")

    web_port = _free_port()
    server_js = tmp_path / "edge_harness.mjs"
    server_js.write_text(
        f"""
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import worker, {{ UserEdgeHub }} from {json.dumps(str(SITE_DIR / "worker.js"))};

const siteDir = {json.dumps(str(SITE_DIR))};
const hubs = new Map();
function makeHub() {{
  const m = new Map();
  return new UserEdgeHub({{
    storage: {{
      async get(k) {{ return m.has(k) ? structuredClone(m.get(k)) : undefined; }},
      async put(k, v) {{ m.set(k, structuredClone(v)); }},
    }},
  }}, {{}});
}}
const env = {{
  SESSION_SECRET: 'e2e-test-hmac-secret-32-bytes!!',
  PUBLIC_ORIGIN: 'http://127.0.0.1:{web_port}',
  ALLOWED_ORIGINS: 'http://127.0.0.1:{web_port},https://ai.am000.dpdns.org',
  USER_EDGE_HUB: {{
    idFromName: (n) => n,
    get: (n) => {{ if (!hubs.has(n)) hubs.set(n, makeHub()); return hubs.get(n); }},
  }},
}};
const mime = {{
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.jpg': 'image/jpeg',
  '.png': 'image/png',
  '.webp': 'image/webp',
  '.json': 'application/json; charset=utf-8',
  '.sdmem': 'application/octet-stream',
}};
const srv = http.createServer(async (req, res) => {{
  const u = new URL(req.url, 'http://127.0.0.1:{web_port}');
  if (u.pathname.startsWith('/api/')) {{
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const body = chunks.length ? Buffer.concat(chunks) : undefined;
    const wReq = new Request(u.toString(), {{ method: req.method, headers: req.headers, body }});
    const wResp = await worker.fetch(wReq, env);
    res.writeHead(wResp.status, Object.fromEntries(wResp.headers.entries()));
    res.end(Buffer.from(await wResp.arrayBuffer()));
    return;
  }}
  let rel = u.pathname === '/' ? 'index.html' : u.pathname.replace(/^\\/+/, '');
  const full = path.join(siteDir, rel);
  if (fs.existsSync(full) && fs.statSync(full).isFile()) {{
    const ext = path.extname(full);
    res.writeHead(200, {{ 'Content-Type': mime[ext] || 'application/octet-stream' }});
    fs.createReadStream(full).pipe(res);
    return;
  }}
  res.writeHead(404);
  res.end('not found');
}});
srv.listen({web_port}, '127.0.0.1', () => console.log('READY'));
""",
        encoding="utf-8",
    )

    edge_proc = subprocess.Popen(
        ["node", str(server_js)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    daemon = LifeDaemon(
        LifeConfig(
            node_id="e2e-desktop",
            state_dir=tmp_path / "life_state",
            enable_local_api=True,
            local_api_port=DEFAULT_LOCAL_API_PORT,
            local_api_strict_port=True,
        )
    )
    try:
        assert edge_proc.stdout is not None
        ready_line = edge_proc.stdout.readline().strip()
        assert ready_line == "READY", (ready_line, edge_proc.stderr.read() if edge_proc.stderr else "")

        with pw.sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=chrome,
                headless=True,
                args=["--disable-dev-shm-usage"],
            )
            try:
                ctx = browser.new_context(viewport={"width": 1280, "height": 800})
                ctx.route("https://fonts.**", lambda r: r.abort())
                page = ctx.new_page()
                page.goto(f"http://127.0.0.1:{web_port}/", wait_until="domcontentloaded")
                page.wait_for_function("() => Boolean(window.__secdogieRuntime)", timeout=8000)

                # 1. Cover must have visible username input & zero unconfigured OAuth crash
                page.wait_for_selector("#coverUsernameInput", state="visible", timeout=5000)
                page.fill("#coverUsernameInput", "小王")
                page.click("#btnGoogle")
                page.wait_for_timeout(350)
                notice = page.locator("#coverAuthNotice").inner_text()
                assert len(notice.strip()) > 0
                if page.locator("#didPairModal").is_visible():
                    page.click("#btnClosePairModal")
                    page.wait_for_timeout(150)

                # 2. Enter workspace -> real auto-probe hits live LifeDaemon on 127.0.0.1:47158 -> LIVE_LOCAL
                page.click("#btnSandbox")
                page.wait_for_function(
                    "() => window.__secdogieRuntime && window.__secdogieRuntime.getMode() === 'LIVE_LOCAL'",
                    timeout=8000,
                )
                # Username shows inside the floating Liquid Glass More popover
                page.click("#btnWorkspaceMenu")
                page.wait_for_selector("#userHandleChip", state="visible", timeout=3000)
                assert "小王" in page.locator("#userHandleChip").inner_text()
                page.keyboard.press("Escape")
                page.wait_for_selector("#workspaceMenuPopover", state="hidden", timeout=3000)

                page_errors: list[str] = []
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                # Send real dialogue turn to live local daemon and wait for rendered reply
                page.fill("#chatInput", "e2e local daemon coral anchor test")
                page.click('#chatForm button[type="submit"]')
                page.wait_for_function(
                    "() => (document.getElementById('dialogueStream')?.innerText || '').includes('30B')",
                    timeout=8000,
                )
                assert len(daemon.dag) >= 1, "Expected real LifeDaemon to mint a 30B anchor from browser turn"

                # 3. Stop local daemon -> re-probe gracefully downgrades to BROWSER_STANDALONE
                daemon.close()
                page.evaluate("() => window.__secdogieRuntime.detectRuntimeMode()")
                page.wait_for_function(
                    "() => window.__secdogieRuntime && window.__secdogieRuntime.getMode() === 'BROWSER_STANDALONE'",
                    timeout=8000,
                )
                # CLI command sheet MUST stay collapsed by default above the dialogue stream
                assert not page.locator("#standaloneBanner").is_visible()
                page.click("#dialogueWhisperBtn")
                page.wait_for_selector("#standaloneBanner", state="visible", timeout=3000)
                banner_text = page.locator("#standaloneBanner").inner_text()
                assert "secdogie-life --hub" in banner_text
                page.click("#btnCloseConnectSheet")
                page.wait_for_selector("#standaloneBanner", state="hidden", timeout=3000)

                # 4. Standalone Web Worker + OPFS SDMEM001 shard + AST verifier + reload persistence
                page.wait_for_function(
                    "() => (window.__secdogieRuntime?.getStatus()?.shardCount || 0) >= 1",
                    timeout=10000,
                )
                page.fill("#chatInput", "2^100 + 7")
                page.click('#chatForm button[type="submit"]')
                page.wait_for_function(
                    "() => (document.getElementById('dialogueStream')?.innerText || '').includes('1267650600228229401496703205383')",
                    timeout=8000,
                )
                page.fill("#chatInput", "offline browser indexeddb persistence check")
                page.click('#chatForm button[type="submit"]')
                page.wait_for_function(
                    "() => (document.getElementById('dialogueStream')?.innerText || '').includes('Web Worker')",
                    timeout=8000,
                )
                stream_txt = page.locator("#dialogueStream").inner_text()
                assert "已写入浏览器本地 16K 记忆引擎" not in stream_txt, stream_txt
                assert "配置仅存本机的 API Key" not in stream_txt, stream_txt
                page.wait_for_timeout(300)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function(
                    "() => window.__secdogieRuntime && window.__secdogieRuntime.getMode() === 'BROWSER_STANDALONE'",
                    timeout=8000,
                )
                page.wait_for_function(
                    "() => (document.getElementById('dialogueStream')?.innerText || '').includes('offline browser indexeddb persistence check')",
                    timeout=8000,
                )
                assert page_errors == [], page_errors
                ctx.close()

                # 5. iOS Safari User-Agent MUST skip 127.0.0.1:47158 probe completely
                ios_ctx = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    user_agent=(
                        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
                    ),
                )
                ios_ctx.route("https://fonts.**", lambda r: r.abort())
                ios_page = ios_ctx.new_page()
                probed_loopback: list[str] = []
                ios_page.on("request", lambda r: probed_loopback.append(r.url) if "47158" in r.url else None)
                ios_page.goto(f"http://127.0.0.1:{web_port}/", wait_until="domcontentloaded")
                ios_page.wait_for_function("() => Boolean(window.__secdogieRuntime)", timeout=8000)
                ios_page.wait_for_selector("#btnSandbox", state="visible", timeout=5000)
                ios_page.click("#btnSandbox")
                ios_page.wait_for_function("() => window.__secdogieRuntime.localProbeSkippedIOS() === true", timeout=5000)
                assert probed_loopback == [], f"iOS Safari must not probe loopback: {probed_loopback}"
                assert ios_page.evaluate("() => window.__secdogieRuntime.localProbeSkippedIOS()") is True
                ios_ctx.close()
            finally:
                browser.close()
    finally:
        daemon.close()
        edge_proc.terminate()
        try:
            edge_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            edge_proc.kill()
