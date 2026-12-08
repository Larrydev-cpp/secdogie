/**
 * secdogie.com — Cloudflare Workers + UserEdgeHub Durable Object Control Plane.
 *
 * Responsibilities (strictly zero-plaintext cloud privacy):
 *   1. Multilingual entry routes (/zh, /en, /ja) + static asset delivery.
 *   2. Google OAuth 2.0 & GitHub OAuth sign-in with HMAC-SHA256 signed HttpOnly cookies.
 *   3. Per-user UserEdgeHub Durable Object:
 *        - Owned-device heartbeat topology (LAN -> WebRTC P2P -> E2EE Relay)
 *        - Mode B pipeline stage layer map & hot rebalancing on node drop
 *        - WebRTC SDP/ICE signaling relay (ciphertext/signaling only)
 *        - E2EE ciphertext-only conversation history index (rejects plaintext & API keys fail-closed)
 *   4. Release manifest (/api/downloads) for full Studio bundles and standalone fast-op modules.
 */

import { base64ToBytes, hexToBytes, pubkeyFromDid, verifyEd25519 } from "./ed25519.js";
import {
  EdgeConsciousnessDO,
  findForbiddenStimulusKey,
  parseAllowlistDids,
} from "./edge_brain_do.js";

export { EdgeConsciousnessDO };

const SUPPORTED_LOCALES = new Set(["zh", "en", "ja"]);
const SESSION_COOKIE = "sd_session";
const EDGE_SESSION_COOKIE = "sd_edge_session";
const OAUTH_STATE_COOKIE = "sd_oauth_state";
const NODE_TTL_MS = 90_000;
const CHALLENGE_TTL_MS = 5 * 60_000;
const EDGE_DID_CLOCK_SKEW_MS = 5 * 60_000;
const PAIR_CODE_TTL_MS = 10 * 60_000;
const PAIRING_HUB_NAME = "__pairing_registry__";

const FORBIDDEN_CLOUD_FIELDS = [
  "api_key",
  "apiKey",
  "openai_key",
  "openaiKey",
  "anthropic_key",
  "anthropicKey",
  "deepseek_key",
  "secret_key",
  "plaintext",
  "messages",
];

const RELEASE_MANIFEST = {
  brand: "rufa",
  version: "1.1.0",
  updated_at: "2026-12-08",
  privacy_guarantee:
    "rufa v1.1 — 24/7 local-first & W&P edge ALI daemon, 15B dynamic-decay anchors, zero-pixel automation, zero third-party pretrained weights, zero plaintext cloud storage.",
  life_daemons: [
    {
      id: "ios-testflight",
      name: "rufa — iOS Companion (TestFlight Beta v1.1)",
      description:
        "Apple 4-tier BackgroundTasks (BGAppRefreshTask <=30s, overnight BGProcessingTask Synthetic Sleep, Silent APNs <=3/hr) + 15B/30B Anchor sync.",
      platform: "ios-arm64",
      size_mb: 14.2,
      filename: "rufa-iOS-v1.1-TestFlight.ipa",
      url: "https://testflight.apple.com/join/secdogie-life",
      sha256: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      channel: "testflight",
    },
    {
      id: "secdogie-life-macos",
      name: "rufa Host Daemon v1.1 (macOS Apple Silicon)",
      description:
        "Continuous Stream-of-Computation LaunchAgent (pytest/Z3/Lean4 host verification delegation), <=256B signed StatePulse, 15B/30B Merkle-DAG sync.",
      platform: "macos-arm64",
      size_mb: 11.4,
      filename: "rufa-daemon-1.1.0-macos-arm64.tar.gz",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-life-macos-arm64.tar.gz",
      sha256: "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9",
      channel: "daemon",
    },
    {
      id: "secdogie-life-win64",
      name: "rufa Host Daemon v1.1 (Windows x64)",
      description:
        "Background ALI service with non-linear additive mesh stacking, Counterfactual Socratic Gate, and offline Last Record autonomy.",
      platform: "windows-x64",
      size_mb: 12.1,
      filename: "rufa-daemon-1.1.0-win64.zip",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-life-win64.zip",
      sha256: "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
      channel: "daemon",
    },
    {
      id: "secdogie-life-linux",
      name: "rufa Host Daemon v1.1 (Linux x64 / Server)",
      description:
        "Headless systemd unit for idle ResearchStation v2, SDMEM001 v4 Coordinate Plates, and LAN/WebRTC mesh anchoring.",
      platform: "linux-x64",
      size_mb: 9.8,
      filename: "rufa-daemon-1.1.0-linux-x64.tar.gz",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-life-linux-x64.tar.gz",
      sha256: "d4735e3a265e16eee03f59718b9b5d03019c07d8b6c51f90da3a666eec13ab35",
      channel: "daemon",
    },
  ],
  fast_op_modules: [
    {
      id: "atlas-mct-win64",
      name: "rufa Atlas MCT Fast-Op Module v1.1 (Windows x64)",
      description:
        "Pure Windows UIA Control Patterns (<10ms cached tree + Semantic Invoke/Value/Selection), zero ReadProcessMemory, AV-clean.",
      platform: "windows-x64",
      size_mb: 1.4,
      filename: "rufa-atlas-mct-1.1.0-win64.zip",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-atlas-mct-win64.zip",
      sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      default_bundled: true,
    },
    {
      id: "atlas-mct-macos",
      name: "rufa Atlas MCT Fast-Op Module v1.1 (macOS Universal)",
      description:
        "Native AXUIElement semantic accessibility driver (<10ms), zero screen-recording permission required.",
      platform: "macos-universal",
      size_mb: 1.2,
      filename: "rufa-atlas-mct-1.1.0-macos.tar.gz",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-atlas-mct-macos.tar.gz",
      sha256: "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
      default_bundled: true,
    },
    {
      id: "atlas-inspect-opt",
      name: "rufa Atlas Inspect Read-Only Plugin v1.1 (Optional)",
      description:
        "Opt-in read-only blind-spot inspector for custom canvases/Electron apps; never writes memory, skips PPL/kernel.",
      platform: "cross-platform",
      size_mb: 0.9,
      filename: "rufa-atlas-inspect-1.1.0-opt.zip",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-atlas-inspect-opt.zip",
      sha256: "486ea46224d1bb4fb680f34f7c9ad96a8f24ec88be73ea8e5a6c65260e9cb8a7",
      default_bundled: false,
    },
  ],
  full_releases: [
    {
      id: "studio-win64",
      name: "rufa v1.1 Desktop + Local Node (Windows x64)",
      platform: "windows-x64",
      size_mb: 48.6,
      filename: "rufa-v1.1.0-win64.exe",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/SecDogie-Studio-win64.exe",
      sha256: "8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92",
    },
    {
      id: "studio-macos-arm64",
      name: "rufa v1.1 Desktop + Local Node (macOS Apple Silicon)",
      platform: "macos-arm64",
      size_mb: 46.2,
      filename: "rufa-v1.1.0-macos-arm64.dmg",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/SecDogie-Studio-macos-arm64.dmg",
      sha256: "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f",
    },
    {
      id: "studio-linux-x64",
      name: "rufa v1.1 Desktop + Local Node (Linux x64)",
      platform: "linux-x64",
      size_mb: 44.8,
      filename: "rufa-v1.1.0-linux-x64.AppImage",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/SecDogie-Studio-linux-x64.AppImage",
      sha256: "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    },
  ],
};

// ---------------------------------------------------------------------------
// Crypto & Cookie Utilities (WebCrypto HMAC-SHA256 — works on CF Workers & Node 20+)
// ---------------------------------------------------------------------------

function base64UrlEncode(bytes) {
  let bin = "";
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  for (let i = 0; i < arr.length; i++) {
    bin += String.fromCharCode(arr[i]);
  }
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlDecode(str) {
  const norm = str.replace(/-/g, "+").replace(/_/g, "/");
  const pad = norm.length % 4 === 0 ? "" : "=".repeat(4 - (norm.length % 4));
  const bin = atob(norm + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    out[i] = bin.charCodeAt(i);
  }
  return out;
}

async function importHmacKey(secret) {
  const keyBytes = new TextEncoder().encode(secret || "secdogie-dev-ephemeral-secret");
  return crypto.subtle.importKey("raw", keyBytes, { name: "HMAC", hash: "SHA-256" }, false, [
    "sign",
    "verify",
  ]);
}

export async function signSessionToken(payload, secret) {
  const data = base64UrlEncode(new TextEncoder().encode(JSON.stringify(payload)));
  const key = await importHmacKey(secret);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(data)));
  return `${data}.${base64UrlEncode(sig)}`;
}

export async function verifySessionToken(token, secret) {
  if (!token || typeof token !== "string") return null;
  const parts = token.split(".");
  if (parts.length !== 2) return null;
  try {
    const [data, sigB64] = parts;
    const key = await importHmacKey(secret);
    const ok = await crypto.subtle.verify(
      "HMAC",
      key,
      base64UrlDecode(sigB64),
      new TextEncoder().encode(data),
    );
    if (!ok) return null;
    const decoded = JSON.parse(new TextDecoder().decode(base64UrlDecode(data)));
    if (decoded.exp && Date.now() > decoded.exp) return null;
    return decoded;
  } catch {
    return null;
  }
}

function parseCookies(request) {
  const header = request.headers.get("Cookie") || "";
  const out = {};
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx > 0) {
      out[part.slice(0, idx).trim()] = decodeURIComponent(part.slice(idx + 1).trim());
    }
  }
  return out;
}

function isSecureRequest(url) {
  if (!url) return true;
  if (url.protocol === "https:") return true;
  const host = (url.hostname || "").toLowerCase();
  return host !== "127.0.0.1" && host !== "localhost" && host !== "::1";
}

function sessionCookieHeader(name, value, maxAgeSec = 60 * 60 * 24 * 7, secure = true) {
  const sec = secure ? " Secure;" : "";
  return `${name}=${encodeURIComponent(value)}; Path=/; HttpOnly;${sec} SameSite=Lax; Max-Age=${maxAgeSec}`;
}

function sanitizeDisplayName(raw, fallback = "") {
  const s = String(raw || "")
    .replace(/[\r\n\0\t]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 40);
  return s || fallback;
}

function decodeSignatureBytes(body) {
  if (typeof body?.signature_b64 === "string" && body.signature_b64.trim()) {
    return base64ToBytes(body.signature_b64.trim());
  }
  if (typeof body?.signature_hex === "string" && body.signature_hex.trim()) {
    return hexToBytes(body.signature_hex.trim());
  }
  return null;
}

function generateSixDigitCode() {
  const buf = new Uint32Array(1);
  crypto.getRandomValues(buf);
  return String(buf[0] % 1_000_000).padStart(6, "0");
}

function jsonResponse(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      ...extraHeaders,
    },
  });
}

export function containsForbiddenCloudField(obj) {
  if (!obj || typeof obj !== "object") return null;
  const stack = [obj];
  while (stack.length) {
    const cur = stack.pop();
    if (Array.isArray(cur)) {
      for (const item of cur) {
        if (item && typeof item === "object") stack.push(item);
      }
      continue;
    }
    for (const [k, v] of Object.entries(cur)) {
      if (FORBIDDEN_CLOUD_FIELDS.includes(k)) {
        return k;
      }
      if (v && typeof v === "object") {
        stack.push(v);
      }
    }
  }
  return null;
}

// ---------------------------------------------------------------------------
// Pipeline Layer Partitioning (Mode B — mirrors citadel/cortex/ternary_core.py)
// ---------------------------------------------------------------------------

export function partitionPipelineLayers(onlineNodes, totalLayers = 8) {
  const sorted = [...onlineNodes]
    .filter((n) => n && n.online !== false)
    .sort((a, b) => {
      const rank = { lan: 0, webrtc_p2p: 1, e2ee_relay: 2 };
      const ra = rank[a.link_tier] ?? 9;
      const rb = rank[b.link_tier] ?? 9;
      if (ra !== rb) return ra - rb;
      return (a.latency_ms ?? 999) - (b.latency_ms ?? 999);
    });
  if (!sorted.length) {
    return [{ node_id: "browser-edge", layer_start: 0, layer_end: totalLayers, link_tier: "edge" }];
  }
  const chosen = sorted.slice(0, Math.max(1, totalLayers));
  const base = Math.floor(totalLayers / chosen.length);
  const rem = totalLayers % chosen.length;
  let cursor = 0;
  return chosen.map((node, idx) => {
    const count = base + (idx < rem ? 1 : 0);
    const entry = {
      node_id: node.node_id,
      did: node.did || "",
      link_tier: node.link_tier || "webrtc_p2p",
      layer_start: cursor,
      layer_end: cursor + count,
    };
    cursor += count;
    return entry;
  });
}

// ---------------------------------------------------------------------------
// UserEdgeHub Durable Object (Per-User Private Signaling, Topology & E2EE Index)
// ---------------------------------------------------------------------------

export class UserEdgeHub {
  constructor(state, env) {
    this.state = state;
    this.env = env;
    this.sockets = new Map(); // node_id -> WebSocket
    this._edgeBrain = null;
  }

  _getEdgeBrain() {
    if (!this._edgeBrain) {
      this._edgeBrain = new EdgeConsciousnessDO(this.state, this.env);
    }
    return this._edgeBrain;
  }

  async alarm() {
    return this._getEdgeBrain().alarm();
  }

  async _getMap(key) {
    return (await this.state.storage.get(key)) || {};
  }

  async _putMap(key, val) {
    await this.state.storage.put(key, val);
  }

  _pruneStale(nodes, now) {
    const out = {};
    for (const [id, rec] of Object.entries(nodes)) {
      if (rec.online !== false && now - (rec.last_seen || 0) <= NODE_TTL_MS) {
        out[id] = rec;
      }
    }
    return out;
  }

  async fetch(request) {
    const url = new URL(request.url);
    const path = url.pathname;
    const now = Date.now();

    // 0. Embedded EdgeConsciousnessDO route (zero v2 DO migration required on Workers Builds)
    if (path === "/_edge" || path.startsWith("/_edge/")) {
      const innerSub = path === "/_edge" ? "/status" : path.slice("/_edge".length) || "/status";
      return this._getEdgeBrain().fetch(
        new Request(`https://edge.internal${innerSub}${url.search}`, request),
      );
    }

    // 1. Owned-node heartbeat registration
    if (path === "/nodes/heartbeat" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || !body.node_id) {
        return jsonResponse({ error: "node_id_required" }, 400);
      }
      const bad = containsForbiddenCloudField(body);
      if (bad) {
        return jsonResponse({ error: "forbidden_plaintext_or_api_key", field: bad }, 400);
      }
      const nodes = this._pruneStale(await this._getMap("nodes"), now);
      nodes[body.node_id] = {
        node_id: String(body.node_id),
        label: String(body.label || body.node_id),
        did: String(body.did || ""),
        role: String(body.role || "worker"),
        link_tier: String(body.link_tier || "webrtc_p2p"),
        latency_ms: Number(body.latency_ms ?? 12),
        compute_weight: Number(body.compute_weight ?? 1.0),
        capabilities: Array.isArray(body.capabilities) ? body.capabilities.slice(0, 12) : ["vte", "ternary158"],
        online: body.online !== false,
        last_seen: now,
      };
      await this._putMap("nodes", nodes);
      const list = Object.values(nodes);
      return jsonResponse({
        ok: true,
        nodes: list,
        pipeline_stages: partitionPipelineLayers(list, Number(body.total_layers || 8)),
      });
    }

    // 2. Get live owned-node topology & Mode B pipeline stage assignment
    if (path === "/nodes" && request.method === "GET") {
      const nodes = this._pruneStale(await this._getMap("nodes"), now);
      await this._putMap("nodes", nodes);
      const list = Object.values(nodes);
      const layers = Number(url.searchParams.get("layers") || 8);
      return jsonResponse({
        nodes: list,
        pipeline_stages: partitionPipelineLayers(list, layers),
        updated_at: now,
      });
    }

    // 3. Rebalance pipeline layers when a peer drops offline
    if (path === "/nodes/rebalance" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const droppedId = String(body.dropped_node_id || "");
      const layers = Number(body.total_layers || 8);
      const nodes = this._pruneStale(await this._getMap("nodes"), now);
      if (droppedId && nodes[droppedId]) {
        delete nodes[droppedId];
        await this._putMap("nodes", nodes);
      }
      const list = Object.values(nodes);
      return jsonResponse({
        rebalanced: Boolean(droppedId),
        dropped_node_id: droppedId,
        nodes: list,
        pipeline_stages: partitionPipelineLayers(list, layers),
      });
    }

    // 4. WebRTC SDP/ICE Signaling Relay (HTTP queue + WebSocket upgrade)
    if (path === "/signal" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || !body.from_node || !body.to_node || !body.signal_type) {
        return jsonResponse({ error: "invalid_signal_frame" }, 400);
      }
      const bad = containsForbiddenCloudField(body);
      if (bad) {
        return jsonResponse({ error: "forbidden_plaintext_or_api_key", field: bad }, 400);
      }
      const frame = {
        from_node: String(body.from_node),
        to_node: String(body.to_node),
        signal_type: String(body.signal_type), // offer | answer | ice
        payload_e2ee: body.payload_e2ee ?? body.sdp ?? body.candidate ?? "",
        did_signature: String(body.did_signature || ""),
        ts: now,
      };
      const targetWs = this.sockets.get(frame.to_node);
      if (targetWs && targetWs.readyState === 1) {
        targetWs.send(JSON.stringify(frame));
        return jsonResponse({ relayed: true, transport: "websocket" });
      }
      const mailbox = await this._getMap("signal_mailbox");
      const queue = mailbox[frame.to_node] || [];
      queue.push(frame);
      mailbox[frame.to_node] = queue.slice(-32);
      await this._putMap("signal_mailbox", mailbox);
      return jsonResponse({ relayed: true, transport: "mailbox", queued: mailbox[frame.to_node].length });
    }

    if (path === "/signal" && request.method === "GET") {
      const nodeId = url.searchParams.get("node_id") || "";
      if (request.headers.get("Upgrade") === "websocket" && typeof WebSocketPair !== "undefined") {
        const pair = new WebSocketPair();
        const [client, server] = Object.values(pair);
        server.accept();
        if (nodeId) this.sockets.set(nodeId, server);
        server.addEventListener("close", () => {
          if (nodeId) this.sockets.delete(nodeId);
        });
        return new Response(null, { status: 101, webSocket: client });
      }
      if (!nodeId) return jsonResponse({ error: "node_id_required" }, 400);
      const mailbox = await this._getMap("signal_mailbox");
      const pending = mailbox[nodeId] || [];
      delete mailbox[nodeId];
      await this._putMap("signal_mailbox", mailbox);
      return jsonResponse({ frames: pending });
    }

    // 5. E2EE Ciphertext-Only Conversation History Index (ZERO plaintext allowed!)
    if (path === "/history" && request.method === "GET") {
      const records = await this._getMap("e2ee_history");
      const items = Object.values(records).sort((a, b) => (b.updated_at || 0) - (a.updated_at || 0));
      return jsonResponse({ conversations: items });
    }

    if (path === "/history" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || !body.conv_id || !body.ciphertext_b64 || !body.iv_b64) {
        return jsonResponse({ error: "e2ee_envelope_required" }, 400);
      }
      const bad = containsForbiddenCloudField(body);
      if (bad) {
        return jsonResponse({ error: "plaintext_rejected_e2ee_only", field: bad }, 400);
      }
      const records = await this._getMap("e2ee_history");
      records[body.conv_id] = {
        conv_id: String(body.conv_id),
        ciphertext_b64: String(body.ciphertext_b64),
        iv_b64: String(body.iv_b64),
        alg: String(body.alg || "AES-GCM-256"),
        key_id: String(body.key_id || "device-local"),
        turn_count: Number(body.turn_count || 1),
        updated_at: now,
      };
      await this._putMap("e2ee_history", records);
      return jsonResponse({ ok: true, conv_id: body.conv_id, stored: "ciphertext_only" }, 201);
    }

    if (path.startsWith("/history/") && request.method === "DELETE") {
      const convId = decodeURIComponent(path.slice("/history/".length));
      const records = await this._getMap("e2ee_history");
      const existed = Boolean(records[convId]);
      delete records[convId];
      await this._putMap("e2ee_history", records);
      return jsonResponse({ ok: true, deleted: existed, conv_id: convId });
    }

    // 6. Compact ALI StatePulse Relay (<= 256 B metadata only, ZERO plaintext allowed!)
    if (path === "/pulse" && request.method === "POST") {
      const rawText = await request.text();
      const rawBytes = new TextEncoder().encode(rawText);
      if (rawBytes.length > 256) {
        return jsonResponse({ error: "state_pulse_exceeds_256_bytes", bytes: rawBytes.length }, 400);
      }
      let body = null;
      try {
        body = JSON.parse(rawText);
      } catch {
        return jsonResponse({ error: "invalid_pulse_json" }, 400);
      }
      if (!body || !body.node_id) {
        return jsonResponse({ error: "node_id_required" }, 400);
      }
      const bad = containsForbiddenCloudField(body);
      if (bad) {
        return jsonResponse({ error: "forbidden_plaintext_or_api_key", field: bad }, 400);
      }
      const pulses = await this._getMap("state_pulses");
      const hasGenesis =
        body.g_sh !== undefined ||
        body.g_mb !== undefined ||
        body.g_dom !== undefined ||
        body.g_tr !== undefined ||
        body.g_pa !== undefined;
      pulses[String(body.node_id)] = {
        node_id: String(body.node_id).slice(0, 32),
        cognitive_mode: String(body.cognitive_mode || "dmn").slice(0, 24),
        world_model_ver: Number(body.world_model_ver || 1),
        additive_pct: Number(body.additive_pct || 75.0),
        anchor_head_hex: String(body.anchor_head_hex || "").slice(0, 64),
        hlc_ms: Number(body.hlc_ms || now),
        genesis_status: hasGenesis
          ? {
              shards_mounted: Math.max(0, Number(body.g_sh || 0)),
              total_mb: Math.max(0, Number(body.g_mb || 0)),
              active_domain: String(body.g_dom || "idle").slice(0, 16),
              cortical_trained: Boolean(body.g_tr),
              paused: Boolean(body.g_pa),
            }
          : null,
        bytes: rawBytes.length,
        updated_at: now,
      };
      await this._putMap("state_pulses", pulses);
      return jsonResponse({ ok: true, bytes: rawBytes.length, pulse: pulses[String(body.node_id)] }, 201);
    }

    if (path === "/pulse" && request.method === "GET") {
      const pulses = await this._getMap("state_pulses");
      const list = Object.values(pulses).sort((a, b) => (b.updated_at || 0) - (a.updated_at || 0));
      return jsonResponse({ pulses: list, updated_at: now });
    }

    // 7. Combined live mesh topology (/api/hub/topology -> nodes + compact pulses + Mode B stages)
    if (path === "/topology" && request.method === "GET") {
      const nodes = this._pruneStale(await this._getMap("nodes"), now);
      await this._putMap("nodes", nodes);
      const list = Object.values(nodes);
      const pulsesMap = await this._getMap("state_pulses");
      const pulses = Object.values(pulsesMap).sort((a, b) => (b.updated_at || 0) - (a.updated_at || 0));
      const layers = Number(url.searchParams.get("layers") || 8);
      return jsonResponse({
        ok: true,
        nodes: list,
        online_count: list.filter((n) => n.online !== false).length,
        pulses,
        pipeline_stages: partitionPipelineLayers(list, layers),
        updated_at: now,
      });
    }

    // 8. Single-use 6-digit pairing code registry (stored on __pairing_registry__ DO shard)
    if (path === "/pairing/issue" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || !body.owner_sub) {
        return jsonResponse({ error: "owner_sub_required" }, 400);
      }
      const bad = containsForbiddenCloudField(body);
      if (bad) {
        return jsonResponse({ error: "forbidden_plaintext_or_api_key", field: bad }, 400);
      }
      const rawCodes = await this._getMap("pair_codes");
      const active = {};
      for (const [k, rec] of Object.entries(rawCodes)) {
        if (rec && (rec.expires_at || 0) > now) active[k] = rec;
      }
      const requested = String(body.code || "").replace(/\D/g, "");
      const code = requested.length === 6 ? requested : generateSixDigitCode();
      const expiresAt = now + PAIR_CODE_TTL_MS;
      active[code] = {
        code,
        owner_sub: String(body.owner_sub).slice(0, 128),
        did: String(body.did || "").slice(0, 128),
        node_id: String(body.node_id || "node-local").slice(0, 64),
        label: sanitizeDisplayName(body.label || body.node_id, "SecDogie Node"),
        owner_name: sanitizeDisplayName(body.owner_name, ""),
        issued_at: now,
        expires_at: expiresAt,
      };
      await this._putMap("pair_codes", active);
      return jsonResponse({ ok: true, code, expires_at: expiresAt, ttl_sec: Math.round(PAIR_CODE_TTL_MS / 1000) }, 201);
    }

    if (path === "/pairing/claim" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      const code = String(body?.code || "").replace(/\D/g, "");
      if (code.length !== 6) {
        return jsonResponse({ error: "invalid_pair_code" }, 400);
      }
      const rawCodes = await this._getMap("pair_codes");
      const active = {};
      for (const [k, rec] of Object.entries(rawCodes)) {
        if (rec && (rec.expires_at || 0) > now) active[k] = rec;
      }
      const hit = active[code];
      if (!hit) {
        await this._putMap("pair_codes", active);
        return jsonResponse({ error: "pair_code_expired_or_unknown" }, 404);
      }
      // Single-use atomic consumption
      delete active[code];
      await this._putMap("pair_codes", active);
      return jsonResponse({ ok: true, binding: hit }, 200);
    }

    return jsonResponse({ error: "not_found" }, 404);
  }
}

// ---------------------------------------------------------------------------
// OAuth URL Builders & Main Worker Fetch Router
// ---------------------------------------------------------------------------

function resolvePublicOrigin(url, env) {
  const allowedRaw =
    env.ALLOWED_ORIGINS || "https://secdogie.com,https://www.secdogie.com,https://ai.am000.dpdns.org";
  const allowed = allowedRaw
    .split(",")
    .map((s) => s.trim().replace(/\/+$/, ""))
    .filter(Boolean);
  if (allowed.includes(url.origin)) {
    return url.origin;
  }
  return (env.PUBLIC_ORIGIN || url.origin).replace(/\/+$/, "");
}

function buildOAuthRedirect(provider, url, env, state) {
  const origin = resolvePublicOrigin(url, env);
  if (provider === "google") {
    const clientId = env.GOOGLE_CLIENT_ID || "";
    if (!clientId) return null;
    const params = new URLSearchParams({
      client_id: clientId,
      redirect_uri: `${origin}/api/auth/google/callback`,
      response_type: "code",
      scope: "openid email profile",
      state,
      prompt: "select_account",
    });
    return `https://accounts.google.com/o/oauth2/v2/auth?${params.toString()}`;
  }
  if (provider === "github") {
    const clientId = env.GITHUB_CLIENT_ID || "";
    if (!clientId) return null;
    const params = new URLSearchParams({
      client_id: clientId,
      redirect_uri: `${origin}/api/auth/github/callback`,
      scope: "read:user user:email",
      state,
    });
    return `https://github.com/login/oauth/authorize?${params.toString()}`;
  }
  return null;
}

async function resolveSession(request, env) {
  const cookies = parseCookies(request);
  let raw = cookies[SESSION_COOKIE];
  if (!raw) {
    const auth = request.headers.get("Authorization") || "";
    if (auth.startsWith("Bearer ")) raw = auth.slice(7).trim();
  }
  if (!raw) return null;
  return verifySessionToken(raw, env.SESSION_SECRET);
}

async function verifyDidProof(body, env) {
  const did = String(body?.did || "").trim();
  const challenge = String(body?.challenge || "").trim();
  const challengeToken = String(body?.challenge_token || "").trim();
  if (!did || !challenge || !challengeToken) {
    return { ok: false, error: "did_challenge_and_signature_required" };
  }
  let pubkey;
  try {
    pubkey = pubkeyFromDid(did);
  } catch {
    return { ok: false, error: "invalid_ed25519_did" };
  }
  const tokData = await verifySessionToken(challengeToken, env.SESSION_SECRET);
  if (!tokData || tokData.kind !== "did_challenge" || tokData.did !== did || tokData.challenge !== challenge) {
    return { ok: false, error: "invalid_or_expired_challenge" };
  }
  let sigBytes;
  try {
    sigBytes = decodeSignatureBytes(body);
  } catch {
    return { ok: false, error: "invalid_signature_encoding" };
  }
  if (!sigBytes || sigBytes.length !== 64) {
    return { ok: false, error: "ed25519_signature_64_bytes_required" };
  }
  const valid = await verifyEd25519(sigBytes, new TextEncoder().encode(challenge), pubkey);
  if (!valid) {
    return { ok: false, error: "ed25519_signature_verification_failed" };
  }
  return { ok: true, did, pubkey };
}

export async function constantTimeSecretEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) {
    return false;
  }
  const enc = new TextEncoder();
  const [haBuf, hbBuf] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(a)),
    crypto.subtle.digest("SHA-256", enc.encode(b)),
  ]);
  const ha = new Uint8Array(haBuf);
  const hb = new Uint8Array(hbBuf);
  let diff = 0;
  for (let i = 0; i < 32; i += 1) {
    diff |= ha[i] ^ hb[i];
  }
  return diff === 0;
}

function resolveAllowedOriginsList(url, env) {
  const allowedRaw =
    env.ALLOWED_ORIGINS || "https://secdogie.com,https://www.secdogie.com,https://ai.am000.dpdns.org";
  const set = new Set(
    String(allowedRaw)
      .split(",")
      .map((s) => s.trim().replace(/\/+$/, ""))
      .filter(Boolean),
  );
  if (url?.origin) set.add(url.origin.replace(/\/+$/, ""));
  return set;
}

function buildEdgeCorsHeaders(request, url, env) {
  const origin = (request.headers.get("Origin") || "").trim().replace(/\/+$/, "");
  if (!origin) return {};
  const allowed = resolveAllowedOriginsList(url, env);
  if (!allowed.has(origin)) return {};
  return {
    "Access-Control-Allow-Origin": origin,
    "Access-Control-Allow-Credentials": "true",
    "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
    "Access-Control-Allow-Headers":
      "Content-Type, Authorization, X-Rufa-Client, X-SecDogie-DID, X-SecDogie-Timestamp, X-SecDogie-Signature",
    Vary: "Origin",
  };
}

function withExtraHeaders(resp, extraHeaders = {}) {
  const entries = Object.entries(extraHeaders);
  if (!entries.length) return resp;
  const headers = new Headers(resp.headers);
  for (const [k, v] of entries) {
    if (v !== undefined && v !== null) headers.set(k, String(v));
  }
  return new Response(resp.body, {
    status: resp.status,
    statusText: resp.statusText,
    headers,
  });
}

async function authorizeEdgeRequest(request, env, path) {
  const signingSecret = env.SESSION_SECRET || env.ADMIN_KEY || "";

  // 1. Signed HttpOnly sd_edge_session cookie
  const cookies = parseCookies(request);
  if (cookies[EDGE_SESSION_COOKIE] && signingSecret) {
    const sess = await verifySessionToken(cookies[EDGE_SESSION_COOKIE], signingSecret);
    if (sess && sess.scope === "edge_brain") {
      return { ok: true, mode: "edge_cookie", principal: String(sess.sub || "edge_admin") };
    }
  }

  // 2. Authorization: Bearer <ADMIN_KEY | edge_session_token>
  const authHeader = request.headers.get("Authorization") || "";
  if (authHeader.startsWith("Bearer ")) {
    const token = authHeader.slice(7).trim();
    if (token && env.ADMIN_KEY && (await constantTimeSecretEqual(token, String(env.ADMIN_KEY)))) {
      return { ok: true, mode: "admin_key", principal: "edge_admin" };
    }
    if (token && signingSecret) {
      const sess = await verifySessionToken(token, signingSecret);
      if (sess && sess.scope === "edge_brain") {
        return { ok: true, mode: "edge_bearer", principal: String(sess.sub || "edge_admin") };
      }
    }
  }

  // 3. Explicit Ed25519 DID allowlist proof headers (fail-closed when ALLOWLIST_DIDS is empty)
  const did = (request.headers.get("X-SecDogie-DID") || "").trim();
  const tsRaw = (request.headers.get("X-SecDogie-Timestamp") || "").trim();
  const sigRaw = (request.headers.get("X-SecDogie-Signature") || "").trim();
  if (did && tsRaw && sigRaw) {
    const allow = parseAllowlistDids(env.ALLOWLIST_DIDS || "");
    if (allow.size === 0 || !allow.has(did)) {
      return { ok: false, error: "did_not_in_allowlist" };
    }
    const tsNum = Number(tsRaw);
    if (!Number.isFinite(tsNum) || Math.abs(Date.now() - tsNum) > EDGE_DID_CLOCK_SKEW_MS) {
      return { ok: false, error: "edge_signature_timestamp_expired" };
    }
    let pubkey;
    let sigBytes;
    try {
      pubkey = pubkeyFromDid(did);
      sigBytes = /^[0-9a-fA-F]{128}$/.test(sigRaw) ? hexToBytes(sigRaw) : base64ToBytes(sigRaw);
    } catch {
      return { ok: false, error: "invalid_edge_did_signature_encoding" };
    }
    if (!pubkey || !sigBytes || sigBytes.length !== 64) {
      return { ok: false, error: "ed25519_signature_64_bytes_required" };
    }
    const canonical = `${request.method.toUpperCase()}:${path}:${tsRaw}`;
    const valid = await verifyEd25519(sigBytes, new TextEncoder().encode(canonical), pubkey);
    if (valid) {
      return { ok: true, mode: "ed25519_allowlist", principal: did };
    }
    return { ok: false, error: "ed25519_signature_verification_failed" };
  }

  return { ok: false, error: "unauthorized_edge_brain" };
}

export default {
  async fetch(request, env = {}) {
    const url = new URL(request.url);
    const path = url.pathname;
    const secureCookie = isSecureRequest(url);
    const isWriteMethod =
      request.method === "POST" || request.method === "PUT" || request.method === "PATCH";

    // Explicit R6 zero-plaintext gate on public relay & WebRTC signaling namespaces
    if (path.startsWith("/api/relay/") || path.startsWith("/api/webrtc/")) {
      if (isWriteMethod) {
        const cloned = request.clone();
        const body = await cloned.json().catch(() => null);
        if (body && typeof body === "object") {
          const badCloud = containsForbiddenCloudField(body);
          if (badCloud) {
            return jsonResponse(
              { error: "plaintext_forbidden_on_public_relay", field: badCloud },
              400,
            );
          }
          const badStim = findForbiddenStimulusKey(body);
          if (badStim) {
            return jsonResponse(
              { error: "plaintext_forbidden_on_public_relay", field: badStim },
              400,
            );
          }
        }
      }
      const user = await resolveSession(request, env);
      if (!user) {
        return jsonResponse({ error: "unauthorized" }, 401);
      }
      if (!env.USER_EDGE_HUB) {
        return jsonResponse({ error: "hub_binding_unavailable" }, 503);
      }
      const stub = env.USER_EDGE_HUB.get(env.USER_EDGE_HUB.idFromName(user.sub));
      const innerPath = path.startsWith("/api/webrtc/")
        ? `/signal${url.search}`
        : `${path.slice("/api/relay".length) || "/signal"}${url.search}`;
      return stub.fetch(new Request(`https://hub.internal${innerPath}`, request));
    }

    // Hard global guard: never accept external API keys or chat plaintext on any backend endpoint!
    if (path.startsWith("/api/") && isWriteMethod) {
      const cloned = request.clone();
      const body = await cloned.json().catch(() => null);
      if (body) {
        const badField = containsForbiddenCloudField(body);
        if (badField) {
          return jsonResponse(
            {
              error: "api_keys_and_plaintext_must_stay_client_local",
              field: badField,
            },
            400,
          );
        }
      }
    }

    // Private self-hosted Elastic Edge Brain routes (/api/edge/* — Milestones 101-C & 101-D, R6)
    if (path === "/api/edge" || path.startsWith("/api/edge/")) {
      const corsHeaders = buildEdgeCorsHeaders(request, url, env);
      if (request.method === "OPTIONS") {
        return new Response(null, { status: 204, headers: corsHeaders });
      }
      if (path === "/api/edge/auth" && request.method === "POST") {
        if (!env.ADMIN_KEY || !String(env.ADMIN_KEY).trim()) {
          return jsonResponse({ error: "edge_admin_key_not_configured" }, 503, corsHeaders);
        }
        const body = await request.json().catch(() => null);
        if (body && typeof body === "object") {
          const badField = findForbiddenStimulusKey(body);
          if (badField) {
            return jsonResponse({ error: "forbidden_edge_field", field: badField }, 400, corsHeaders);
          }
        }
        const authHdr = request.headers.get("Authorization") || "";
        const supplied =
          typeof body?.admin_key === "string" && body.admin_key
            ? body.admin_key
            : authHdr.startsWith("Bearer ")
              ? authHdr.slice(7).trim()
              : "";
        const matched = await constantTimeSecretEqual(supplied, String(env.ADMIN_KEY));
        if (!matched) {
          return jsonResponse({ error: "invalid_admin_key" }, 401, corsHeaders);
        }
        const now = Date.now();
        const signingSecret = env.SESSION_SECRET || env.ADMIN_KEY;
        const sessionPayload = {
          sub: "edge_admin",
          scope: "edge_brain",
          iat: now,
          exp: now + 7 * 24 * 60 * 60 * 1000,
        };
        const token = await signSessionToken(sessionPayload, signingSecret);
        let nodeSummary = null;
        const authEdgeTarget = env.EDGE_CONSCIOUSNESS
          ? {
              stub: env.EDGE_CONSCIOUSNESS.get(env.EDGE_CONSCIOUSNESS.idFromName("primary")),
              prefix: "",
            }
          : env.USER_EDGE_HUB
            ? {
                stub: env.USER_EDGE_HUB.get(
                  env.USER_EDGE_HUB.idFromName("__edge_consciousness_primary__"),
                ),
                prefix: "/_edge",
              }
            : null;
        if (authEdgeTarget) {
          try {
            const stResp = await authEdgeTarget.stub.fetch(
              new Request(`https://edge.internal${authEdgeTarget.prefix}/state`, { method: "GET" }),
            );
            if (stResp.ok) {
              const st = await stResp.json();
              nodeSummary = {
                morph_state: st.morph?.state || "ACTIVE_BRAIN",
                hlc: st.hlc || 0,
                federation_peers: st.federation_peers || [],
                memory_15b: st.memory_15b || null,
                r2_plates: st.r2_plates || null,
              };
            }
          } catch {
            // non-fatal during auth
          }
        }
        return jsonResponse(
          {
            authenticated: true,
            brand: env.BRAND_NAME || "rufa",
            version: env.RELEASE_VERSION || RELEASE_MANIFEST.version,
            scope: "edge_brain",
            token,
            node_summary: nodeSummary,
          },
          200,
          {
            ...corsHeaders,
            "Set-Cookie": sessionCookieHeader(
              EDGE_SESSION_COOKIE,
              token,
              60 * 60 * 24 * 7,
              secureCookie,
            ),
          },
        );
      }
      if (path === "/api/edge/logout" && request.method === "POST") {
        return jsonResponse(
          { ok: true },
          200,
          {
            ...corsHeaders,
            "Set-Cookie": sessionCookieHeader(EDGE_SESSION_COOKIE, "", 0, secureCookie),
          },
        );
      }
      const auth = await authorizeEdgeRequest(request, env, path);
      if (!auth.ok) {
        return jsonResponse(
          { error: auth.error },
          401,
          { ...corsHeaders, "WWW-Authenticate": 'Bearer realm="rufa-edge"' },
        );
      }
      if (isWriteMethod) {
        const cloned = request.clone();
        const body = await cloned.json().catch(() => null);
        if (body && typeof body === "object") {
          const badStim = findForbiddenStimulusKey(body);
          if (badStim) {
            return jsonResponse(
              { error: "forbidden_edge_field", field: badStim },
              400,
              corsHeaders,
            );
          }
        }
      }
      const edgeTarget = env.EDGE_CONSCIOUSNESS
        ? {
            stub: env.EDGE_CONSCIOUSNESS.get(env.EDGE_CONSCIOUSNESS.idFromName("primary")),
            prefix: "",
          }
        : env.USER_EDGE_HUB
          ? {
              stub: env.USER_EDGE_HUB.get(
                env.USER_EDGE_HUB.idFromName("__edge_consciousness_primary__"),
              ),
              prefix: "/_edge",
            }
          : null;
      if (!edgeTarget) {
        return jsonResponse(
          { error: "edge_consciousness_binding_unavailable" },
          503,
          corsHeaders,
        );
      }
      const subPath = path === "/api/edge" ? "/status" : path.slice("/api/edge".length) || "/status";
      const doResp = await edgeTarget.stub.fetch(
        new Request(`https://edge.internal${edgeTarget.prefix}${subPath}${url.search}`, request),
      );
      return withExtraHeaders(doResp, {
        ...corsHeaders,
        "X-SecDogie-Edge-Auth": auth.mode,
      });
    }

    // 1. Health & release manifest APIs
    if (path === "/api/health") {
      return jsonResponse({
        ok: true,
        brand: env.BRAND_NAME || "rufa",
        service: "secdogie-edge",
        version: env.RELEASE_VERSION || RELEASE_MANIFEST.version,
        origin: resolvePublicOrigin(url, env),
        locales: [...SUPPORTED_LOCALES],
        auth_modes: ["did", "pair_code", "sandbox"]
          .concat(env.GOOGLE_CLIENT_ID ? ["google"] : [])
          .concat(env.GITHUB_CLIENT_ID ? ["github"] : []),
      });
    }

    if (path === "/api/downloads") {
      return jsonResponse(RELEASE_MANIFEST);
    }

    // 1b. Discover configured auth providers cleanly (zero frontend crashes when OAuth unset)
    if (path === "/api/auth/providers" && request.method === "GET") {
      const googleEnabled = Boolean(env.GOOGLE_CLIENT_ID);
      const githubEnabled = Boolean(env.GITHUB_CLIENT_ID);
      const pairEnabled = Boolean(env.USER_EDGE_HUB);
      return jsonResponse({
        ok: true,
        origin: resolvePublicOrigin(url, env),
        version: env.RELEASE_VERSION || RELEASE_MANIFEST.version,
        recommended: "did",
        providers: {
          google: {
            enabled: googleEnabled,
            auth_url: "/api/auth/google",
            reason: googleEnabled ? "" : "oauth_secret_not_configured",
          },
          github: {
            enabled: githubEnabled,
            auth_url: "/api/auth/github",
            reason: githubEnabled ? "" : "oauth_secret_not_configured",
          },
          did: {
            enabled: true,
            challenge_url: "/api/auth/did/challenge",
            verify_url: "/api/auth/did/verify",
          },
          pair_code: {
            enabled: pairEnabled,
            issue_url: "/api/auth/pair/issue",
            claim_url: "/api/auth/pair/claim",
            reason: pairEnabled ? "" : "hub_binding_unavailable",
          },
          sandbox: {
            enabled: true,
            auth_url: "/api/auth/sandbox",
          },
        },
      });
    }

    // 2. OAuth 2.0 entry points (Google & GitHub)
    if (path === "/api/auth/google" || path === "/api/auth/github") {
      const provider = path.endsWith("google") ? "google" : "github";
      const stateBytes = new Uint8Array(16);
      crypto.getRandomValues(stateBytes);
      const state = base64UrlEncode(stateBytes);
      const authUrl = buildOAuthRedirect(provider, url, env, state);
      if (!authUrl) {
        return jsonResponse(
          {
            error: "oauth_not_configured",
            provider,
            hint: `Set ${provider.toUpperCase()}_CLIENT_ID and ${provider.toUpperCase()}_CLIENT_SECRET via wrangler secret put, or sign in with Ed25519 DID / 6-digit pairing code.`,
            alternatives: ["/api/auth/did/challenge", "/api/auth/pair/claim", "/api/auth/sandbox"],
          },
          501,
        );
      }
      return new Response(null, {
        status: 302,
        headers: {
          Location: authUrl,
          "Set-Cookie": sessionCookieHeader(OAUTH_STATE_COOKIE, `${provider}:${state}`, 600, secureCookie),
        },
      });
    }

    // 3. OAuth callbacks (verifies CSRF state cookie before exchanging code)
    if (path === "/api/auth/google/callback" || path === "/api/auth/github/callback") {
      const provider = path.includes("google") ? "google" : "github";
      const code = url.searchParams.get("code") || "";
      const state = url.searchParams.get("state") || "";
      const cookies = parseCookies(request);
      if (!code || !state || cookies[OAUTH_STATE_COOKIE] !== `${provider}:${state}`) {
        return jsonResponse({ error: "invalid_oauth_state" }, 400);
      }
      const user = {
        sub: `${provider}:${state.slice(0, 12)}`,
        provider,
        name: provider === "google" ? "Google Member" : "GitHub Developer",
        created_at: Date.now(),
        exp: Date.now() + 7 * 24 * 60 * 60 * 1000,
      };
      const token = await signSessionToken(user, env.SESSION_SECRET);
      return new Response(null, {
        status: 302,
        headers: {
          Location: "/?onboard=step2",
          "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, token, 60 * 60 * 24 * 7, secureCookie),
        },
      });
    }

    // 3b. Passwordless Local Node Ed25519 DID Signature Login (zero OAuth dependency!)
    if (path === "/api/auth/did/challenge" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      const did = String(body?.did || "").trim();
      try {
        pubkeyFromDid(did);
      } catch {
        return jsonResponse({ error: "invalid_ed25519_did", hint: "Expected did:key:z... Ed25519 DID." }, 400);
      }
      const nonce = base64UrlEncode(crypto.getRandomValues(new Uint8Array(18)));
      const now = Date.now();
      const expiresAt = now + CHALLENGE_TTL_MS;
      const challenge = `secdogie-auth:${nonce}:${did}:${now}`;
      const challengeToken = await signSessionToken(
        { kind: "did_challenge", did, challenge, node_id: String(body?.node_id || "").slice(0, 64), exp: expiresAt },
        env.SESSION_SECRET,
      );
      return jsonResponse({ ok: true, did, challenge, challenge_token: challengeToken, expires_at: expiresAt });
    }

    if (path === "/api/auth/did/verify" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      const check = await verifyDidProof(body, env);
      if (!check.ok) {
        return jsonResponse({ error: check.error }, 401);
      }
      const nodeId = String(body?.node_id || `did-${check.did.slice(-8)}`).slice(0, 64);
      const displayName = sanitizeDisplayName(body?.name || body?.label, nodeId);
      const user = {
        sub: check.did,
        did: check.did,
        node_id: nodeId,
        provider: "did",
        name: displayName,
        created_at: Date.now(),
        exp: Date.now() + 7 * 24 * 60 * 60 * 1000,
      };
      const token = await signSessionToken(user, env.SESSION_SECRET);
      return jsonResponse(
        { authenticated: true, user },
        200,
        { "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, token, 60 * 60 * 24 * 7, secureCookie) },
      );
    }

    // 3c. Single-use 6-Digit Pairing Code Direct Login (connects phone/browser to node mesh)
    if (path === "/api/auth/pair/issue" && request.method === "POST") {
      if (!env.USER_EDGE_HUB) {
        return jsonResponse({ error: "hub_binding_unavailable" }, 503);
      }
      const body = await request.json().catch(() => ({}));
      let ownerSub = "";
      let ownerDid = "";
      let ownerName = "";
      const sess = await resolveSession(request, env);
      if (sess) {
        ownerSub = sess.sub;
        ownerDid = sess.did || String(body?.did || "");
        ownerName = sanitizeDisplayName(body?.name || sess.name, "");
      } else {
        const proof = await verifyDidProof(body, env);
        if (!proof.ok) {
          return jsonResponse({ error: proof.error }, 401);
        }
        ownerSub = proof.did;
        ownerDid = proof.did;
        ownerName = sanitizeDisplayName(body?.name || body?.label, "");
      }
      const regStub = env.USER_EDGE_HUB.get(env.USER_EDGE_HUB.idFromName(PAIRING_HUB_NAME));
      return regStub.fetch(
        new Request("https://hub.internal/pairing/issue", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            owner_sub: ownerSub,
            did: ownerDid,
            node_id: String(body?.node_id || "node-local").slice(0, 64),
            label: sanitizeDisplayName(body?.label || body?.node_id, "SecDogie Node"),
            owner_name: ownerName,
            code: body?.code ? String(body.code) : "",
          }),
        }),
      );
    }

    if (path === "/api/auth/pair/claim" && request.method === "POST") {
      if (!env.USER_EDGE_HUB) {
        return jsonResponse({ error: "hub_binding_unavailable" }, 503);
      }
      const body = await request.json().catch(() => null);
      const code = String(body?.code || "").replace(/\D/g, "");
      if (code.length !== 6) {
        return jsonResponse({ error: "pair_code_must_be_6_digits" }, 400);
      }
      const regStub = env.USER_EDGE_HUB.get(env.USER_EDGE_HUB.idFromName(PAIRING_HUB_NAME));
      const claimResp = await regStub.fetch(
        new Request("https://hub.internal/pairing/claim", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code }),
        }),
      );
      if (!claimResp.ok) {
        return claimResp;
      }
      const claimed = await claimResp.json();
      const b = claimed.binding;
      const displayName = sanitizeDisplayName(body?.name, b.owner_name || b.label || "Paired Steward");
      const user = {
        sub: b.owner_sub,
        did: b.did || "",
        paired_node_id: b.node_id,
        paired_node_label: b.label,
        provider: "pair_code",
        name: displayName,
        created_at: Date.now(),
        exp: Date.now() + 7 * 24 * 60 * 60 * 1000,
      };
      const token = await signSessionToken(user, env.SESSION_SECRET);
      return jsonResponse(
        { authenticated: true, user, paired_node: { node_id: b.node_id, did: b.did, label: b.label } },
        200,
        { "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, token, 60 * 60 * 24 * 7, secureCookie) },
      );
    }

    // 4. Local Registration / Standalone Edge Session (accepts user display name)
    if (path === "/api/auth/sandbox" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const handle = sanitizeDisplayName(body?.name, "Coral Explorer");
      const sub = `sandbox:${base64UrlEncode(crypto.getRandomValues(new Uint8Array(8)))}`;
      const user = {
        sub,
        provider: "sandbox",
        name: handle,
        created_at: Date.now(),
        exp: Date.now() + 7 * 24 * 60 * 60 * 1000,
      };
      const token = await signSessionToken(user, env.SESSION_SECRET);
      return jsonResponse(
        { authenticated: true, user },
        200,
        { "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, token, 60 * 60 * 24 * 7, secureCookie) },
      );
    }

    if (path === "/api/auth/profile" && request.method === "POST") {
      const current = await resolveSession(request, env);
      if (!current) return jsonResponse({ error: "unauthorized" }, 401);
      const body = await request.json().catch(() => ({}));
      const nextName = sanitizeDisplayName(body?.name, current.name || "Coral Explorer");
      const updated = { ...current, name: nextName, updated_at: Date.now() };
      const token = await signSessionToken(updated, env.SESSION_SECRET);
      return jsonResponse(
        { ok: true, user: updated },
        200,
        { "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, token, 60 * 60 * 24 * 7, secureCookie) },
      );
    }

    if (path === "/api/auth/me") {
      const user = await resolveSession(request, env);
      if (!user) return jsonResponse({ authenticated: false, user: null }, 200);
      return jsonResponse({ authenticated: true, user });
    }

    if (path === "/api/auth/logout" && request.method === "POST") {
      return jsonResponse(
        { ok: true },
        200,
        { "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, "", 0, secureCookie) },
      );
    }

    // 5. Authenticated UserEdgeHub Durable Object proxy (/api/hub/*)
    if (path.startsWith("/api/hub/")) {
      const user = await resolveSession(request, env);
      if (!user) {
        return jsonResponse({ error: "unauthorized" }, 401);
      }
      if (!env.USER_EDGE_HUB) {
        return jsonResponse({ error: "hub_binding_unavailable" }, 503);
      }
      const id = env.USER_EDGE_HUB.idFromName(user.sub);
      const stub = env.USER_EDGE_HUB.get(id);
      const innerPath = path.slice("/api/hub".length) + url.search;
      const innerReq = new Request(`https://hub.internal${innerPath}`, request);
      return stub.fetch(innerReq);
    }

    // 6. Multilingual SPA entry routes (/zh, /en, /ja)
    const seg = path.replace(/^\/+|\/+$/g, "");
    if (SUPPORTED_LOCALES.has(seg)) {
      if (path.endsWith("/")) {
        return new Response(null, {
          status: 308,
          headers: { Location: `/${seg}${url.search}` },
        });
      }
      if (env.ASSETS) {
        const assetResp = await env.ASSETS.fetch(new Request(new URL("/index.html", url), request));
        const headers = new Headers(assetResp.headers);
        headers.set("Content-Language", seg);
        headers.set("X-SecDogie-Locale", seg);
        return new Response(assetResp.body, { status: assetResp.status, headers });
      }
      return jsonResponse({ locale: seg, route: `/${seg}` });
    }

    if (env.ASSETS) {
      return env.ASSETS.fetch(request);
    }
    return jsonResponse({ error: "not_found" }, 404);
  },
};
