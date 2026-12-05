"""Real HTTP/WebRTC Signaling Bridge between ``secdogie-life`` and ``site/worker.js``.

Strictly adheres to R6 (Zero Cloud Plaintext):
- Authenticates via ``/api/auth/sandbox`` (or existing session cookie)
- Registers node heartbeats via ``/api/hub/nodes/heartbeat``
- Relays WebRTC SDP/ICE offers/answers and base64-encoded 30-byte ``HippocampalAnchor`` slabs
  via ``/api/hub/signal`` (zero plaintext, zero API keys!)
- Relays compact ``<= 256 B`` ``StatePulse`` metadata via ``/api/hub/pulse``
"""
from __future__ import annotations

import base64
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


def _ssl_context() -> ssl.SSLContext | None:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        return None


@dataclass
class EdgeBridgeError(RuntimeError):
    status: int
    detail: str


class EdgeSignalingClient:
    """Minimal stdlib client talking directly to a running ``site/worker.js`` instance."""

    def __init__(self, base_url: str, *, node_id: str, did: str = "", timeout_s: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.node_id = node_id
        self.did = did
        self.timeout_s = timeout_s
        self.session_cookie: str = ""
        self._ssl_ctx = _ssl_context() if self.base_url.startswith("https://") else None

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers: dict[str, str] = {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if self.session_cookie:
            headers["Cookie"] = self.session_cookie
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s, context=self._ssl_ctx) as resp:
                raw_cookie = resp.headers.get("Set-Cookie")
                if raw_cookie:
                    self.session_cookie = raw_cookie.split(";", 1)[0].strip()
                body = resp.read().decode("utf-8") or "{}"
                return resp.status, json.loads(body)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise EdgeBridgeError(exc.code, err_body) from exc

    def authenticate_sandbox(self, handle: str | None = None) -> dict[str, Any]:
        _status, data = self._request("POST", "/api/auth/sandbox", {"name": handle or self.node_id})
        return data

    def authenticate_did(self, identity: Any, *, label: str | None = None) -> dict[str, Any]:
        """Passwordless Ed25519 DID challenge-response authentication (zero OAuth dependency)."""
        did = str(identity.did)
        self.did = did
        _s1, ch = self._request(
            "POST",
            "/api/auth/did/challenge",
            {"did": did, "node_id": self.node_id},
        )
        challenge = str(ch["challenge"])
        sig = identity.sign(challenge.encode("utf-8"))
        _s2, data = self._request(
            "POST",
            "/api/auth/did/verify",
            {
                "did": did,
                "node_id": self.node_id,
                "label": label or self.node_id,
                "challenge": challenge,
                "challenge_token": str(ch["challenge_token"]),
                "signature_b64": base64.b64encode(sig).decode("ascii"),
            },
        )
        return data

    def register_pair_code(
        self,
        identity: Any,
        code: str,
        *,
        label: str | None = None,
    ) -> dict[str, Any]:
        """Register a local 6-digit pairing code on the Worker bound to this node's Ed25519 DID."""
        payload: dict[str, Any] = {
            "did": str(identity.did),
            "node_id": self.node_id,
            "label": label or self.node_id,
            "code": str(code),
        }
        if not self.session_cookie:
            self.authenticate_did(identity, label=label)
        _status, data = self._request("POST", "/api/auth/pair/issue", payload)
        return data

    def get_topology(self, *, layers: int = 8) -> dict[str, Any]:
        q = urllib.parse.urlencode({"layers": int(layers)})
        _status, data = self._request("GET", f"/api/hub/topology?{q}")
        return data

    def heartbeat(
        self,
        *,
        label: str = "",
        role: str = "worker",
        link_tier: str = "webrtc_p2p",
        latency_ms: float = 5.0,
        online: bool = True,
    ) -> dict[str, Any]:
        _status, data = self._request(
            "POST",
            "/api/hub/nodes/heartbeat",
            {
                "node_id": self.node_id,
                "label": label or self.node_id,
                "did": self.did,
                "role": role,
                "link_tier": link_tier,
                "latency_ms": latency_ms,
                "online": online,
            },
        )
        return data

    def publish_pulse(
        self,
        *,
        cognitive_mode: str,
        world_model_ver: int,
        additive_pct: float,
        anchor_head_hex: str,
        hlc_ms: int,
        genesis_status: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "node_id": self.node_id[:24],
            "cognitive_mode": cognitive_mode,
            "world_model_ver": world_model_ver,
            "additive_pct": round(additive_pct, 1),
            "anchor_head_hex": anchor_head_hex[:16],
            "hlc_ms": int(hlc_ms),
        }
        if genesis_status:
            candidate = dict(payload)
            candidate["g_sh"] = int(genesis_status.get("mounted_shards", genesis_status.get("shards_mounted", 0)))
            candidate["g_mb"] = int(round(float(genesis_status.get("total_mb", 0))))
            candidate["g_dom"] = str(genesis_status.get("active_domain", "idle"))[:10]
            candidate["g_tr"] = bool(genesis_status.get("cortical_trained", False))
            candidate["g_pa"] = bool(genesis_status.get("paused", False))
            if len(json.dumps(candidate, separators=(",", ":")).encode()) <= 256:
                payload = candidate
        _status, data = self._request("POST", "/api/hub/pulse", payload)
        return data

    def send_signal(
        self,
        *,
        to_node: str,
        signal_type: str,
        payload_e2ee: str,
        did_signature: str = "",
    ) -> dict[str, Any]:
        _status, data = self._request(
            "POST",
            "/api/hub/signal",
            {
                "from_node": self.node_id,
                "to_node": to_node,
                "signal_type": signal_type,
                "payload_e2ee": payload_e2ee,
                "did_signature": did_signature,
            },
        )
        return data

    def send_anchor_delta_slab(
        self,
        *,
        to_node: str,
        raw_slab: bytes,
        did_signature: str = "",
    ) -> dict[str, Any]:
        """Relay raw binary 30-byte HippocampalAnchor slab (base64, zero prose plaintext)."""
        b64 = base64.b64encode(raw_slab).decode("ascii")
        return self.send_signal(
            to_node=to_node,
            signal_type="anchor_delta_30b",
            payload_e2ee=b64,
            did_signature=did_signature,
        )

    def poll_signals(self) -> list[dict[str, Any]]:
        q = urllib.parse.urlencode({"node_id": self.node_id})
        _status, data = self._request("GET", f"/api/hub/signal?{q}")
        return list(data.get("frames", []))


__all__ = ["EdgeBridgeError", "EdgeSignalingClient"]
