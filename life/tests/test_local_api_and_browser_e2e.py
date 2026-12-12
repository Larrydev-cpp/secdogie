"""End-to-end verification of LifeDaemon loopback HTTP/WS bridge, PNA/CORS, and read-only shard relay."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import socket
import struct
import time
from pathlib import Path

import pytest
from secdogie_citadel.cortex.memory_layer import StreamingShardWriter
from secdogie_life.daemon import LifeConfig, LifeDaemon
from secdogie_life.local_api import LocalLifeBridge, is_allowed_origin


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


def test_local_api_read_only_shard_relay_and_traversal_guard(tmp_path):
    born_dir = tmp_path / "born"
    born_dir.mkdir(parents=True, exist_ok=True)
    shard_path = born_dir / "genesis-core.sdmem"
    writer = StreamingShardWriter(shard_path, num_subkeys=32, key_dim=64, value_dim=64)
    writer.write_text_record("core_1", "headless cli shard relay", "deterministic sdmem001 v2 record")
    writer.finalize()

    raw_expected = shard_path.read_bytes()
    sha_expected = hashlib.sha256(raw_expected).hexdigest()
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
