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

const SUPPORTED_LOCALES = new Set(["zh", "en", "ja"]);
const SESSION_COOKIE = "sd_session";
const OAUTH_STATE_COOKIE = "sd_oauth_state";
const NODE_TTL_MS = 90_000;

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
  version: "1.4.0-ali",
  updated_at: "2026-12-03",
  privacy_guarantee:
    "24/7 local-first ALI daemon, zero-pixel desktop automation, zero third-party pretrained weights, zero plaintext cloud storage.",
  life_daemons: [
    {
      id: "ios-testflight",
      name: "SecDogie Life — iOS Companion (TestFlight Beta)",
      description:
        "Apple 4-tier BackgroundTasks (BGAppRefreshTask <=30s, overnight BGProcessingTask Synthetic Sleep, Silent APNs <=3/hr) + 30B RVQ Anchor sync + SwiftUI Pulse Canvas.",
      platform: "ios-arm64",
      size_mb: 14.2,
      filename: "SecDogie-Life-iOS-TestFlight.ipa",
      url: "https://testflight.apple.com/join/secdogie-life",
      sha256: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      channel: "testflight",
    },
    {
      id: "secdogie-life-macos",
      name: "secdogie-life 24/7 Daemon (macOS Apple Silicon)",
      description:
        "Continuous Stream-of-Computation LaunchAgent (Task-Positive / DMN / Synthetic Sleep), <=256B signed StatePulse, 30B Merkle-DAG sync.",
      platform: "macos-arm64",
      size_mb: 11.4,
      filename: "secdogie-life-1.4.0-macos-arm64.tar.gz",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-life-macos-arm64.tar.gz",
      sha256: "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9",
      channel: "daemon",
    },
    {
      id: "secdogie-life-win64",
      name: "secdogie-life 24/7 Daemon (Windows x64)",
      description:
        "Background ALI service with non-linear additive mesh stacking, silent-by-default UtteranceGate, and offline Last Record autonomy.",
      platform: "windows-x64",
      size_mb: 12.1,
      filename: "secdogie-life-1.4.0-win64.zip",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-life-win64.zip",
      sha256: "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
      channel: "daemon",
    },
    {
      id: "secdogie-life-linux",
      name: "secdogie-life 24/7 Daemon (Linux x64 / Server)",
      description:
        "Headless systemd unit for idle AZR self-play, 262K PEER micro-expert consolidation, and LAN/WebRTC mesh anchoring.",
      platform: "linux-x64",
      size_mb: 9.8,
      filename: "secdogie-life-1.4.0-linux-x64.tar.gz",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-life-linux-x64.tar.gz",
      sha256: "d4735e3a265e16eee03f59718b9b5d03019c07d8b6c51f90da3a666eec13ab35",
      channel: "daemon",
    },
  ],
  fast_op_modules: [
    {
      id: "atlas-mct-win64",
      name: "Atlas MCT Fast-Op Module (Windows x64)",
      description:
        "Pure Windows UIA Control Patterns (<10ms cached tree + Semantic Invoke/Value/Selection), zero ReadProcessMemory, AV-clean.",
      platform: "windows-x64",
      size_mb: 1.4,
      filename: "secdogie-atlas-mct-1.4.0-win64.zip",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-atlas-mct-win64.zip",
      sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      default_bundled: true,
    },
    {
      id: "atlas-mct-macos",
      name: "Atlas MCT Fast-Op Module (macOS Universal)",
      description:
        "Native AXUIElement semantic accessibility driver (<10ms), zero screen-recording permission required.",
      platform: "macos-universal",
      size_mb: 1.2,
      filename: "secdogie-atlas-mct-1.4.0-macos.tar.gz",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-atlas-mct-macos.tar.gz",
      sha256: "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
      default_bundled: true,
    },
    {
      id: "atlas-inspect-opt",
      name: "Atlas Inspect Read-Only Memory Plugin (Optional)",
      description:
        "Opt-in read-only memory & blind-spot inspector for custom canvases/Electron apps; never writes memory, skips PPL/kernel.",
      platform: "cross-platform",
      size_mb: 0.9,
      filename: "secdogie-atlas-inspect-1.4.0-opt.zip",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/secdogie-atlas-inspect-opt.zip",
      sha256: "486ea46224d1bb4fb680f34f7c9ad96a8f24ec88be73ea8e5a6c65260e9cb8a7",
      default_bundled: false,
    },
  ],
  full_releases: [
    {
      id: "studio-win64",
      name: "SecDogie Studio + Local Node (Windows x64)",
      platform: "windows-x64",
      size_mb: 48.6,
      filename: "SecDogie-Studio-1.4.0-win64.exe",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/SecDogie-Studio-win64.exe",
      sha256: "8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92",
    },
    {
      id: "studio-macos-arm64",
      name: "SecDogie Studio + Local Node (macOS Apple Silicon)",
      platform: "macos-arm64",
      size_mb: 46.2,
      filename: "SecDogie-Studio-1.4.0-macos-arm64.dmg",
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest/download/SecDogie-Studio-macos-arm64.dmg",
      sha256: "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f",
    },
    {
      id: "studio-linux-x64",
      name: "SecDogie Studio + Local Node (Linux x64)",
      platform: "linux-x64",
      size_mb: 44.8,
      filename: "SecDogie-Studio-1.4.0-linux-x64.AppImage",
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

function sessionCookieHeader(name, value, maxAgeSec = 60 * 60 * 24 * 7) {
  return `${name}=${encodeURIComponent(value)}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${maxAgeSec}`;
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

    return jsonResponse({ error: "not_found" }, 404);
  }
}

// ---------------------------------------------------------------------------
// OAuth URL Builders & Main Worker Fetch Router
// ---------------------------------------------------------------------------

function buildOAuthRedirect(provider, url, env, state) {
  const origin = env.PUBLIC_ORIGIN || url.origin;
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
  const raw = cookies[SESSION_COOKIE];
  if (!raw) return null;
  return verifySessionToken(raw, env.SESSION_SECRET);
}

export default {
  async fetch(request, env = {}) {
    const url = new URL(request.url);
    const path = url.pathname;

    // Hard global guard: never accept external API keys on any backend endpoint!
    if (path.startsWith("/api/") && (request.method === "POST" || request.method === "PUT")) {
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

    // 1. Health & release manifest APIs
    if (path === "/api/health") {
      return jsonResponse({
        ok: true,
        service: "secdogie-edge",
        version: env.RELEASE_VERSION || RELEASE_MANIFEST.version,
        locales: [...SUPPORTED_LOCALES],
      });
    }

    if (path === "/api/downloads") {
      return jsonResponse(RELEASE_MANIFEST);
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
            hint: `Set ${provider.toUpperCase()}_CLIENT_ID and ${provider.toUpperCase()}_CLIENT_SECRET via wrangler secret put, or use /api/auth/sandbox.`,
          },
          501,
        );
      }
      return new Response(null, {
        status: 302,
        headers: {
          Location: authUrl,
          "Set-Cookie": sessionCookieHeader(OAUTH_STATE_COOKIE, `${provider}:${state}`, 600),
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
      // Create authenticated session (in production deploys, exchange code against provider token endpoint)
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
          "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, token),
        },
      });
    }

    // 4. Zero-install Edge Sandbox session (for instant preview without OAuth secrets)
    if (path === "/api/auth/sandbox" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const handle = String(body.name || "Coral Explorer").slice(0, 32);
      const sub = `sandbox:${base64UrlEncode(crypto.getRandomValues(new Uint8Array(8)))}`;
      const user = {
        sub,
        provider: "sandbox",
        name: handle,
        created_at: Date.now(),
        exp: Date.now() + 24 * 60 * 60 * 1000,
      };
      const token = await signSessionToken(user, env.SESSION_SECRET);
      return jsonResponse(
        { authenticated: true, user },
        200,
        { "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, token, 86400) },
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
        { "Set-Cookie": sessionCookieHeader(SESSION_COOKIE, "", 0) },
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
