import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";

import { bytesToBase64, generateEd25519Identity, signEd25519Sync } from "../ed25519.js";
import { EdgeConsciousnessDO, crc16CcittBytes, mintAnchor30bHex } from "../edge_brain_do.js";
import { EdgeFederationRouter } from "../edge_federation.js";
import { ElasticMorphController, MORPH_STATES } from "../elastic_morph.js";
import worker, { UserEdgeHub, constantTimeSecretEqual } from "../worker.js";

function makeMockStorage() {
  const store = new Map();
  const alarms = [];
  return {
    store,
    alarms,
    state: {
      storage: {
        async get(key) {
          return store.has(key) ? structuredClone(store.get(key)) : undefined;
        },
        async put(key, val) {
          store.set(key, structuredClone(val));
        },
        async delete(key) {
          store.delete(key);
        },
        async setAlarm(ts) {
          alarms.push(ts);
        },
        async getAlarm() {
          return alarms.length ? alarms[alarms.length - 1] : null;
        },
      },
    },
  };
}

function makeEdgeEnv({
  adminKey = "cf-secret-admin-key-demo-only-9x7!",
  allowlistDids = "",
  federationPeers = "",
  origin = "https://ai.am000.dpdns.org",
} = {}) {
  const edgeMock = makeMockStorage();
  const hubMock = makeMockStorage();
  const env = {
    SESSION_SECRET: "unit-test-session-secret-32bytes!",
    PUBLIC_ORIGIN: origin,
    ALLOWED_ORIGINS: "https://secdogie.com,https://www.secdogie.com,https://ai.am000.dpdns.org,https://edge2.am000.dpdns.org",
    ...(adminKey ? { ADMIN_KEY: adminKey } : {}),
    ...(allowlistDids ? { ALLOWLIST_DIDS: allowlistDids } : {}),
    ...(federationPeers ? { FEDERATION_PEERS: federationPeers } : {}),
  };
  const edgeDO = new EdgeConsciousnessDO(edgeMock.state, env);
  const hubDO = new UserEdgeHub(hubMock.state, env);
  env.EDGE_CONSCIOUSNESS = {
    idFromName: (name) => name,
    get: () => edgeDO,
  };
  env.USER_EDGE_HUB = {
    idFromName: (name) => name,
    get: () => hubDO,
  };
  return { env, edgeDO, edgeMock, hubDO };
}

test("R6 dual-domain isolation: private /api/edge/* auth (ADMIN_KEY + Ed25519 allowlist) & public relay HTTP 400 zero-plaintext", async () => {
  const trusted = generateEd25519Identity();
  const outsider = generateEd25519Identity();
  const adminKey = "super-secret-edge-admin-key-2026";
  const { env } = makeEdgeEnv({ adminKey, allowlistDids: trusted.did });

  // Constant-time secret comparator
  assert.equal(await constantTimeSecretEqual("abc", "abc"), true);
  assert.equal(await constantTimeSecretEqual("abc", "abd"), false);
  assert.equal(await constantTimeSecretEqual("", ""), false);

  // 1. Unauthenticated /api/edge/* -> strict 401
  const rNoAuthStatus = await worker.fetch(new Request("https://ai.am000.dpdns.org/api/edge/status"), env);
  assert.equal(rNoAuthStatus.status, 401);
  const rNoAuthThink = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/think", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: "ramsey" }),
    }),
    env,
  );
  assert.equal(rNoAuthThink.status, 401);

  // 2. Wrong ADMIN_KEY -> strict 401
  const rBadKey = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ admin_key: "wrong-key" }),
    }),
    env,
  );
  assert.equal(rBadKey.status, 401);

  // 3. Unset ADMIN_KEY -> fail-closed 503 on /api/edge/auth and 401 on /api/edge/status
  const unset = makeEdgeEnv({ adminKey: "" });
  const rUnsetAuth = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ admin_key: "anything" }),
    }),
    unset.env,
  );
  assert.equal(rUnsetAuth.status, 503);
  const rUnsetStatus = await worker.fetch(new Request("https://ai.am000.dpdns.org/api/edge/status"), unset.env);
  assert.equal(rUnsetStatus.status, 401);

  // 4. Valid ADMIN_KEY -> 200 + HttpOnly Secure SameSite=Lax cookie + Bearer token unlocks /api/edge/*
  const rGoodAuth = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: "https://ai.am000.dpdns.org" },
      body: JSON.stringify({ admin_key: adminKey }),
    }),
    env,
  );
  assert.equal(rGoodAuth.status, 200);
  const setCookie = rGoodAuth.headers.get("Set-Cookie") || "";
  assert.ok(setCookie.includes("sd_edge_session="));
  assert.ok(setCookie.includes("HttpOnly"));
  assert.ok(setCookie.includes("Secure"));
  assert.equal(rGoodAuth.headers.get("Access-Control-Allow-Origin"), "https://ai.am000.dpdns.org");
  const authBody = await rGoodAuth.json();
  assert.equal(authBody.authenticated, true);
  assert.ok(authBody.token);

  const cookiePair = setCookie.split(";")[0];
  const rCookieOk = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/status", { headers: { Cookie: cookiePair } }),
    env,
  );
  assert.equal(rCookieOk.status, 200);
  assert.equal(rCookieOk.headers.get("X-SecDogie-Edge-Auth"), "edge_cookie");

  const rBearerOk = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/status", {
      headers: { Authorization: `Bearer ${authBody.token}` },
    }),
    env,
  );
  assert.equal(rBearerOk.status, 200);

  // Disallowed CORS origin must NOT be echoed
  const rBadCors = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/status", {
      headers: { Cookie: cookiePair, Origin: "https://evil.example.com" },
    }),
    env,
  );
  assert.equal(rBadCors.headers.get("Access-Control-Allow-Origin"), null);

  // 5. Explicit Ed25519 DID allowlist headers: trusted -> 200, outsider -> 401
  const ts = String(Date.now());
  const msg = new TextEncoder().encode(`GET:/api/edge/status:${ts}`);
  const trustedSig = bytesToBase64(signEd25519Sync(msg, trusted.seed));
  const rDidOk = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/status", {
      headers: {
        "X-SecDogie-DID": trusted.did,
        "X-SecDogie-Timestamp": ts,
        "X-SecDogie-Signature": trustedSig,
      },
    }),
    env,
  );
  assert.equal(rDidOk.status, 200);
  assert.equal(rDidOk.headers.get("X-SecDogie-Edge-Auth"), "ed25519_allowlist");

  const outsiderSig = bytesToBase64(signEd25519Sync(msg, outsider.seed));
  const rDidOut = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/status", {
      headers: {
        "X-SecDogie-DID": outsider.did,
        "X-SecDogie-Timestamp": ts,
        "X-SecDogie-Signature": outsiderSig,
      },
    }),
    env,
  );
  assert.equal(rDidOut.status, 401);

  // 6. Public /api/relay/*, /api/webrtc/*, and /api/hub/* reject plaintext, messages, api_key with HTTP 400
  for (const route of ["/api/relay/send", "/api/webrtc/offer", "/api/hub/history"]) {
    for (const payload of [
      { plaintext: "leak" },
      { messages: [{ role: "user", content: "hi" }] },
      { api_key: "sk-forbidden" },
    ]) {
      const rr = await worker.fetch(
        new Request(`https://secdogie.com${route}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }),
        env,
      );
      assert.equal(rr.status, 400, `${route} failed to reject ${Object.keys(payload)[0]} with 400`);
    }
  }
});

test("Elastic morph under overload (<50ms) keeps index online, offloads heavy reasoning to Worker #2, early-stops branches, and enforces 3-cycle recovery hysteresis", async () => {
  const adminKey = "fed-admin-key-2026";
  const w1 = makeEdgeEnv({ adminKey, origin: "https://ai.am000.dpdns.org" });
  const w2 = makeEdgeEnv({ adminKey, origin: "https://edge2.am000.dpdns.org" });
  const authHdr = { Authorization: `Bearer ${adminKey}`, "Content-Type": "application/json" };

  // Seed a coordinate plate & HDT triple into Worker #1 before overload
  const seedResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/index/upsert", {
      method: "POST",
      headers: authHdr,
      body: JSON.stringify({
        plate_id: 7,
        label: "cryptography_ed25519",
        keywords: ["ed25519", "rfc8032", "signature", "allowlist"],
        triples: [{ s: "Ed25519", p: "standard", o: "RFC8032" }],
      }),
    }),
    w1.env,
  );
  assert.equal(seedResp.status, 200);

  // Push Worker #1 into overload (cpu 88%, mem 87%) and measure morph switch latency (<50ms)
  const t0 = performance.now();
  const morphResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/morph", {
      method: "POST",
      headers: authHdr,
      body: JSON.stringify({ cpu_pct: 88, mem_pct: 87 }),
    }),
    w1.env,
  );
  const morphMs = performance.now() - t0;
  assert.equal(morphResp.status, 200);
  const morphData = await morphResp.json();
  assert.equal(morphData.morph.state, MORPH_STATES.EXTERNAL_SEARCH_INDEX);
  assert.ok(morphMs < 50, `Expected morph switch < 50ms, got ${morphMs.toFixed(2)}ms`);

  // While morphed to EXTERNAL_SEARCH_INDEX, Worker #1 STILL serves sub-ms index queries!
  const idxResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/index/query", {
      method: "POST",
      headers: authHdr,
      body: JSON.stringify({ query: "ed25519 allowlist", subject: "Ed25519" }),
    }),
    w1.env,
  );
  assert.equal(idxResp.status, 200);
  const idxData = await idxResp.json();
  assert.equal(idxData.served_as_external_index, true);
  assert.ok(idxData.plates.length >= 1);
  assert.equal(idxData.hdt_triples[0].o, "RFC8032");

  // Multi-domain router transparently fails over heavy /api/edge/think from Worker #1 (HTTP 503 offloaded) to Worker #2
  const router = new EdgeFederationRouter();
  router.registerPeer({ url: "https://ai.am000.dpdns.org", morphState: MORPH_STATES.ACTIVE_BRAIN, latencyMs: 5 });
  router.registerPeer({ url: "https://edge2.am000.dpdns.org", morphState: MORPH_STATES.ACTIVE_BRAIN, latencyMs: 12 });

  const dispatchFetch = async (url, init) => {
    const req = new Request(url, init);
    const target = url.startsWith("https://ai.am000.dpdns.org") ? w1.env : w2.env;
    return worker.fetch(req, target);
  };

  const routed = await router.routeHeavyTask(
    { query: "verify ed25519 signature invariant" },
    {
      fetchImpl: dispatchFetch,
      authHeadersForPeer: () => ({ Authorization: `Bearer ${adminKey}` }),
    },
  );
  assert.equal(routed.ok, true);
  assert.equal(routed.served_by, "https://edge2.am000.dpdns.org");
  assert.deepEqual(routed.attempted, ["https://ai.am000.dpdns.org", "https://edge2.am000.dpdns.org"]);
  assert.equal(routed.result.ok, true);
  assert.equal(routed.result.anchor_30b_hex.length, 60);

  // Router now knows Worker #1 is EXTERNAL_SEARCH_INDEX and ranks it first for index queries!
  const indexRanked = router.selectIndexNodes();
  assert.equal(indexRanked[0].url, "https://ai.am000.dpdns.org");

  // Parallel branch fan-out with early-stop AbortController cancellation & 30B anchor broadcast
  const fastRouter = new EdgeFederationRouter();
  fastRouter.registerPeer({ url: "https://edge2.am000.dpdns.org", morphState: MORPH_STATES.ACTIVE_BRAIN, latencyMs: 5 });
  fastRouter.registerPeer({ url: "https://edge3.am000.dpdns.org", morphState: MORPH_STATES.ACTIVE_BRAIN, latencyMs: 8 });
  const winAnchor = await mintAnchor30bHex("branch-winner", 99, 15);
  let broadcastCalls = 0;
  let abortedSignals = 0;
  const par = await fastRouter.dispatchParallelBranches(
    [{ query: "branch-fast" }, { query: "branch-slow" }],
    {
      fetchImpl: async (url, init) => {
        if (url.endsWith("/api/edge/index/anchor")) {
          broadcastCalls += 1;
          return new Response(JSON.stringify({ ok: true }), { status: 200 });
        }
        const body = JSON.parse(init.body);
        if (body.query === "branch-fast") {
          return new Response(
            JSON.stringify({ ok: true, solved: true, verified: true, anchor_30b_hex: winAnchor }),
            { status: 200 },
          );
        }
        return new Promise((resolve) => {
          const onAbort = () => {
            abortedSignals += 1;
            resolve(new Response(JSON.stringify({ ok: false }), { status: 499 }));
          };
          if (init.signal?.aborted) return onAbort();
          init.signal?.addEventListener("abort", onAbort, { once: true });
          setTimeout(() => resolve(new Response(JSON.stringify({ ok: true, solved: false }), { status: 200 })), 250);
        });
      },
    },
  );
  assert.equal(par.solved, true);
  assert.ok(par.cancelled >= 1 || abortedSignals >= 1);
  assert.ok(broadcastCalls >= 1);

  // 3-cycle hysteresis on ElasticMorphController: EXTERNAL_SEARCH_INDEX -> RECOVERY -> ACTIVE_BRAIN
  const ctrl = new ElasticMorphController();
  ctrl.evaluate({ cpuPct: 90, memPct: 90, now: 1000 });
  assert.equal(ctrl.state, MORPH_STATES.EXTERNAL_SEARCH_INDEX);
  ctrl.evaluate({ cpuPct: 30, memPct: 30, now: 2000 });
  assert.equal(ctrl.state, MORPH_STATES.RECOVERY);
  ctrl.evaluate({ cpuPct: 30, memPct: 30, now: 3000 });
  assert.equal(ctrl.state, MORPH_STATES.RECOVERY);
  ctrl.evaluate({ cpuPct: 30, memPct: 30, now: 4000 });
  assert.equal(ctrl.state, MORPH_STATES.ACTIVE_BRAIN);
});

test("EdgeConsciousnessDO alarm() perpetual 0-tab heartbeat mints valid 30B CRC-16 anchor and adapts interval", async () => {
  const { edgeDO, edgeMock } = makeEdgeEnv();

  // First heartbeat with no recent user activity (force quiet state > 5m ago)
  await edgeMock.state.storage.put("last_active_at", Date.now() - 10 * 60_000);
  const quietTick = await edgeDO.alarm();
  assert.equal(quietTick.ok, true);
  assert.ok(quietTick.hlc >= 1);
  assert.equal(quietTick.next_interval_ms, 180_000);
  assert.equal(quietTick.anchor_30b_hex.length, 60);

  // Verify CRC-16-CCITT trailer on minted 30B anchor
  const raw = new Uint8Array(30);
  for (let i = 0; i < 30; i += 1) raw[i] = parseInt(quietTick.anchor_30b_hex.slice(i * 2, i * 2 + 2), 16);
  const expectedCrc = crc16CcittBytes(raw.subarray(0, 28));
  const actualCrc = (raw[28] << 8) | raw[29];
  assert.equal(actualCrc, expectedCrc);
  assert.ok(edgeMock.alarms.length >= 1);

  // Active heartbeat schedules 20s interval
  await edgeMock.state.storage.put("last_active_at", Date.now());
  const activeTick = await edgeDO.alarm();
  assert.equal(activeTick.next_interval_ms, 20_000);
  assert.ok(activeTick.hlc > quietTick.hlc);
});

test("Cross-site google.com & x.com ambient pulses succeed <=256B and fail-closed HTTP 400 on pixels/credentials", async () => {
  const adminKey = "ambient-secret-key-2026";
  const { env } = makeEdgeEnv({ adminKey });
  const headers = { Authorization: `Bearer ${adminKey}`, "Content-Type": "application/json" };

  for (const ev of [
    { domain: "www.google.com", topic: "Golomb ruler optimal bounds" },
    { domain: "x.com", title: "formal verification lean4 tactics" },
  ]) {
    const r = await worker.fetch(
      new Request("https://ai.am000.dpdns.org/api/edge/ambient", {
        method: "POST",
        headers,
        body: JSON.stringify(ev),
      }),
      env,
    );
    assert.equal(r.status, 200);
    const data = await r.json();
    assert.equal(data.ok, true);
    assert.ok(data.pulse.wire_bytes <= 256);
  }

  for (const badKey of ["screenshot", "pixels", "password", "cookie", "token", "dm_input"]) {
    const r = await worker.fetch(
      new Request("https://ai.am000.dpdns.org/api/edge/ambient", {
        method: "POST",
        headers,
        body: JSON.stringify({ domain: "x.com", topic: "public post", [badKey]: "blocked" }),
      }),
      env,
    );
    assert.equal(r.status, 400, `Expected 400 for forbidden ambient field ${badKey}`);
  }
});

test("R7 anti-theatrics scan across site/*.js & zero-capture check on Manifest V3 extension", () => {
  const siteDir = new URL("../", import.meta.url);
  const forbidden = ["system_instructions", "You are SecDogie", "you are secdogie", "我是谁"];
  const jsFiles = readdirSync(siteDir).filter((f) => f.endsWith(".js"));
  for (const file of jsFiles) {
    const src = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
    for (const [idx, line] of src.split("\n").entries()) {
      const trimmed = line.trim();
      if (trimmed.startsWith("//") || trimmed.startsWith("*")) continue;
      for (const needle of forbidden) {
        assert.equal(
          line.includes(needle),
          false,
          `R7 anti-theatrics violation in site/${file}:${idx + 1}: found ${JSON.stringify(needle)}`,
        );
      }
    }
  }

  const manifest = JSON.parse(
    readFileSync(new URL("../../extensions/secdogie_ambient_bridge/manifest.json", import.meta.url), "utf8"),
  );
  assert.equal(manifest.manifest_version, 3);
  const perms = new Set(manifest.permissions || []);
  for (const bad of ["tabCapture", "desktopCapture", "pageCapture", "cookies", "webRequest", "history"]) {
    assert.equal(perms.has(bad), false, `Extension manifest must not request ${bad}`);
  }
});
