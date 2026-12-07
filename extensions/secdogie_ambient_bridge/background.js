/**
 * SecDogie Ambient Bridge — Background Service Worker.
 *
 * Debounces and validates compact <=256 B non-pixel AmbientStimulusPulses
 * before forwarding to:
 *   1. Local `secdogie-life` daemon (`http://127.0.0.1:47158/api/local/ambient`)
 *   2. Optional user-configured private self-hosted Cloudflare Edge Brain
 *      (`<edgeOrigin>/api/edge/ambient`), authenticated via session token in
 *      `chrome.storage.session` (never hardcoded, never logged in plaintext).
 */

const LOCAL_DAEMON_ENDPOINT = "http://127.0.0.1:47158/api/local/ambient";
const MAX_WIRE_BYTES = 256;
const MIN_INTERVAL_MS = 2000;

const ALLOWED_KEYS = new Set(["domain", "title", "topic_hint"]);
const FORBIDDEN_KEYS = new Set([
  "screenshot",
  "pixels",
  "pixel",
  "bitmap",
  "canvas",
  "image",
  "png",
  "jpeg",
  "webp",
  "rgba",
  "rgb",
  "cookie",
  "cookies",
  "password",
  "passwd",
  "token",
  "secret",
  "api_key",
  "authorization",
  "dm_input",
  "keystroke",
  "keystrokes",
  "form_value",
  "input_value",
]);

let lastSentAt = 0;

function sanitizePulse(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  for (const key of Object.keys(raw)) {
    const norm = String(key).trim().toLowerCase();
    if (FORBIDDEN_KEYS.has(norm) || !ALLOWED_KEYS.has(norm)) {
      return null;
    }
  }
  const domain = String(raw.domain || "").trim().toLowerCase().slice(0, 64);
  let title = String(raw.title || "").replace(/\s+/g, " ").trim().slice(0, 96);
  let topicHint = String(raw.topic_hint || "").replace(/\s+/g, " ").trim().slice(0, 48);
  if (!domain || !title) return null;

  const encoder = new TextEncoder();
  let payload = topicHint ? { domain, title, topic_hint: topicHint } : { domain, title };
  while (encoder.encode(JSON.stringify(payload)).byteLength > MAX_WIRE_BYTES) {
    if (topicHint) {
      topicHint = "";
      payload = { domain, title };
    } else if (title.length > 16) {
      title = title.slice(0, title.length - 8).trim();
      payload = { domain, title };
    } else {
      return null;
    }
  }
  return payload;
}

async function postQuiet(url, body, extraHeaders = {}) {
  try {
    await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...extraHeaders,
      },
      body: JSON.stringify(body),
      keepalive: true,
    });
  } catch {
    // Target daemon or edge peer offline — silently drop without console plaintext logs.
  }
}

async function forwardPulse(pulse) {
  const now = Date.now();
  if (now - lastSentAt < MIN_INTERVAL_MS) return;
  lastSentAt = now;

  // 1. Local secdogie-life daemon (preferred, LAN/loopback only)
  await postQuiet(LOCAL_DAEMON_ENDPOINT, {
    domain: pulse.domain,
    topic: pulse.title,
    ...(pulse.topic_hint ? { topic_hint: pulse.topic_hint } : {}),
  });

  // 2. Optional private self-hosted edge brain configured by the user
  try {
    const cfg = await chrome.storage.local.get(["edgeOrigin", "edgeEnabled"]);
    if (!cfg?.edgeEnabled || typeof cfg.edgeOrigin !== "string") return;
    const origin = cfg.edgeOrigin.trim().replace(/\/+$/, "");
    if (!origin.startsWith("https://")) return;
    const sess = await chrome.storage.session.get(["edgeToken"]);
    const token = typeof sess?.edgeToken === "string" ? sess.edgeToken.trim() : "";
    if (!token) return;
    await postQuiet(
      `${origin}/api/edge/ambient`,
      {
        domain: pulse.domain,
        topic: pulse.title,
        ...(pulse.topic_hint ? { topic_hint: pulse.topic_hint } : {}),
      },
      { Authorization: `Bearer ${token}` },
    );
  } catch {
    // Storage unavailable or permission not granted — fail closed silently.
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.kind !== "ambient_pulse") return false;
  const clean = sanitizePulse(msg.pulse);
  if (!clean) {
    sendResponse({ ok: false, reason: "rejected_by_purity_filter" });
    return false;
  }
  forwardPulse(clean).finally(() => sendResponse({ ok: true }));
  return true;
});
