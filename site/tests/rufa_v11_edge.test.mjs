import assert from "node:assert/strict";
import test from "node:test";

import { EdgeWorldCrawler, evaluateCounterfactualCrawlGate, parseRobotsTxt } from "../edge_crawler.js";
import { EdgeConsciousnessDO, mintAnchor15bHex } from "../edge_brain_do.js";
import { R2PlateReader, parsePlateV4Header } from "../r2_plate_reader.js";
import worker, { UserEdgeHub } from "../worker.js";

function makeMockDoState() {
  const map = new Map();
  let nextAlarm = null;
  return {
    storage: {
      async get(key) {
        return map.get(key);
      },
      async put(key, val) {
        map.set(key, structuredClone(val));
      },
      async delete(key) {
        map.delete(key);
      },
      async setAlarm(ts) {
        nextAlarm = ts;
      },
      async getAlarm() {
        return nextAlarm;
      },
    },
  };
}

async function buildMockSdmemV4PlateBytes(records) {
  const encoder = new TextEncoder();
  const payloadStr = records.map((r) => JSON.stringify(r)).join("\n") + "\n";
  const payloadBytes = encoder.encode(payloadStr);
  const cs = new CompressionStream("deflate");
  const writer = cs.writable.getWriter();
  writer.write(payloadBytes);
  writer.close();
  const compressed = new Uint8Array(await new Response(cs.readable).arrayBuffer());

  // Build exact 172B SDMEM001 v4 header + 1 x 24B frame table entry + compressed payload
  const headerSize = 172;
  const frameTableOffset = headerSize;
  const frameEntrySize = 24;
  const frameBlobOffset = frameTableOffset + frameEntrySize;
  const total = new Uint8Array(frameBlobOffset + compressed.byteLength);
  const view = new DataView(total.buffer);

  // 44B Header: magic(8), version(4), plateId(4), vectorDim(4), codecId(4), recordCount(4), frameCount(4), flags(4), rawTotal(8)
  total.set(encoder.encode("SDMEM001"), 0);
  view.setUint32(8, 4, true); // version = 4
  view.setUint32(12, 4, true); // plate_id = 4
  view.setUint32(16, 16384, true); // vector_dim = 16384
  view.setUint32(20, 1, true); // codec_id = 1 (zlib)
  view.setUint32(24, records.length, true); // record_count
  view.setUint32(28, 1, true); // frame_count = 1
  view.setUint32(32, 1, true); // flags = hotMount
  view.setBigUint64(36, BigInt(payloadBytes.byteLength), true);

  // 128B Directory at byte 44: ftblOff at +48 (byte 92), fblobOff at +80 (byte 124)
  view.setBigUint64(44 + 48, BigInt(frameTableOffset), true);
  view.setBigUint64(44 + 80, BigInt(frameBlobOffset), true);

  // 24B Frame entry 0: (relOff: u64, compLen: u32, rawLen: u32, firstRow: u32, rowCount: u32)
  view.setBigUint64(frameTableOffset, 0n, true);
  view.setUint32(frameTableOffset + 8, compressed.byteLength, true);
  view.setUint32(frameTableOffset + 12, payloadBytes.byteLength, true);
  view.setUint32(frameTableOffset + 16, 0, true);
  view.setUint32(frameTableOffset + 20, records.length, true);

  total.set(compressed, frameBlobOffset);
  return total;
}

test("rufa v1.1 R2PlateReader: zero-memory Range reads (<20MB RAM) + OPFS fallback when unbound", async () => {
  // 1. OPFS fallback when RUFA_PLATES_R2 is unbound
  const unbound = new R2PlateReader(null);
  assert.equal(unbound.hasR2, false);
  const fb = await unbound.readPlateMicroFrames(0, [0]);
  assert.equal(fb.ok, false);
  assert.equal(fb.fallback, "opfs_or_local");
  assert.equal(unbound.getStatus().source_mode, "opfs_fallback");

  // 2. Real R2 byte-range reads against an SDMEM001 v4 plate binary
  const plateBytes = await buildMockSdmemV4PlateBytes([
    { id: "r1", domain: "cryptography", text: "Ed25519 deterministic signatures require explicit Allowlist verification." },
    { id: "r2", domain: "cryptography", text: "SDMEM001 v4 coordinate plates pack 16K vectors with 15B anchors." },
  ]);
  const parsedHdr = parsePlateV4Header(plateBytes.slice(0, 172));
  assert.equal(parsedHdr.magic, "SDMEM001");
  assert.equal(parsedHdr.version, 4);
  assert.equal(parsedHdr.plateId, 4);
  assert.equal(parsedHdr.frameCount, 1);

  const rangeCalls = [];
  const mockR2 = {
    async get(key, opts) {
      rangeCalls.push({ key, range: opts?.range || null });
      const offset = Number(opts?.range?.offset ?? 0);
      const length = Number(opts?.range?.length ?? plateBytes.byteLength);
      const slice = plateBytes.slice(offset, offset + length);
      return {
        async arrayBuffer() {
          return slice.buffer.slice(slice.byteOffset, slice.byteOffset + slice.byteLength);
        },
      };
    },
  };

  const reader = new R2PlateReader(mockR2, { prefix: "plates/v4/" });
  assert.equal(reader.hasR2, true);
  const res = await reader.readPlateMicroFrames(4, [0], { limitRecords: 4 });
  assert.equal(res.ok, true);
  assert.equal(res.source_mode, "r2_range");
  assert.equal(res.records.length, 2);
  assert.ok(res.records[0].text.includes("Ed25519"));
  assert.ok(rangeCalls.length >= 2, "Must use bounded HTTP Range reads (header/table + micro-frame)");
  assert.ok(res.peak_memory_bytes < 20 * 1024 * 1024, "Peak RAM must stay strictly < 20 MB");
});

test("rufa v1.1 EdgeWorldCrawler: robots.txt, rate limit, SSRF guard, R3 zero-pixel strip & Counterfactual Socratic Gate", async () => {
  const parsedRobots = parseRobotsTxt("User-agent: *\nDisallow: /private/\nAllow: /docs/\n");
  assert.equal(parsedRobots.rules.some((r) => r.type === "disallow" && r.path === "/private/"), true);

  // Direct Counterfactual Socratic Gate check: non-GET write blocked with negative constraint
  const blockedPost = evaluateCounterfactualCrawlGate({
    targetHost: "example.org",
    targetPath: "/api/submit",
    httpMethod: "POST",
  });
  assert.equal(blockedPost.allowed, false);
  assert.equal(blockedPost.auditEntry.decision, "block");
  assert.ok(blockedPost.negativeConstraint);

  // Mock fetch serving robots.txt + public HTML containing forbidden pixel/script artifacts
  const mockFetch = async (urlStr) => {
    if (urlStr.endsWith("/robots.txt")) {
      return new Response("User-agent: *\nDisallow: /secret/\n", { status: 200 });
    }
    return new Response(
      `<html><head><title>Hyperdimensional Computing Primer</title></head><body>
        <script>alert("xss")</script>
        <img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAUA" />
        <p>Vector Symbolic Architectures bind concepts across 16384 dimensions with clean orthogonal basis vectors.</p>
      </body></html>`,
      { status: 200, headers: { "Content-Type": "text/html" } },
    );
  };

  const crawler = new EdgeWorldCrawler({ fetchImpl: mockFetch, rateLimitPerMin: 2 });

  // 1. Public allowed GET succeeds & strips script/img/base64 (R3 zero-pixel!)
  const okRes = await crawler.crawlPublicUrl("https://docs.example.org/vsa", { hlc: 1, now: 10_000 });
  assert.equal(okRes.ok, true);
  assert.equal(okRes.audit_entry.decision, "allow");
  assert.equal(okRes.digest.pixels_present, false);
  assert.equal(okRes.digest.summary.includes("base64"), false);
  assert.equal(okRes.digest.summary.includes("alert"), false);
  assert.ok(okRes.digest.triples.length >= 1);

  // 2. robots.txt Disallow path is blocked + emits Agentic-TTT negative constraint
  const disRes = await crawler.crawlPublicUrl("https://docs.example.org/secret/internal", { hlc: 2, now: 10_100 });
  assert.equal(disRes.ok, false);
  assert.equal(disRes.blocked, true);
  assert.equal(disRes.audit_entry.decision, "block");
  assert.ok(disRes.negative_constraint);

  // 3. Private / SSRF host is blocked immediately
  const ssrfRes = await crawler.crawlPublicUrl("http://169.254.169.254/latest/meta-data", { hlc: 3, now: 10_200 });
  assert.equal(ssrfRes.ok, false);
  assert.equal(ssrfRes.blocked, true);

  // 4. Rate limit enforcement (>2 req/min on same host blocked)
  await crawler.crawlPublicUrl("https://docs.example.org/vsa-2", { hlc: 4, now: 10_300 });
  const rateRes = await crawler.crawlPublicUrl("https://docs.example.org/vsa-3", { hlc: 5, now: 10_400 });
  assert.equal(rateRes.ok, false);
  assert.equal(rateRes.blocked, true);
  assert.equal(rateRes.audit_entry.violations.includes("domain_rate_limit_exceeded"), true);
});

test("rufa v1.1 EdgeConsciousnessDO & Worker API Contract (/auth, /state, /message, /stream SSE, 15B decay, time-sliced alarm)", async () => {
  // 15B wire anchor exact length (15 bytes = 30 hex chars)
  const hex15 = await mintAnchor15bHex({ plateId: 12, primitiveKey: "golomb", noveltyLabel: "n=7", decayWeight: 220, timeBucket: 3 });
  assert.equal(hex15.length, 30);

  const doInstance = new EdgeConsciousnessDO(makeMockDoState(), { ALLOWLIST_DIDS: "" });
  const env = {
    ADMIN_KEY: "rufa-test-secret-key",
    SESSION_SECRET: "rufa-session-secret",
    BRAND_NAME: "rufa",
    RELEASE_VERSION: "1.1.0",
    EDGE_CONSCIOUSNESS: {
      idFromName: () => "primary",
      get: () => ({
        fetch: (req) => doInstance.fetch(req),
      }),
    },
  };

  // 1. POST /api/edge/auth with Bearer ADMIN_KEY + X-Rufa-Client: ios/1.1
  const authResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/auth", {
      method: "POST",
      headers: {
        Authorization: "Bearer rufa-test-secret-key",
        "X-Rufa-Client": "ios/1.1",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({}),
    }),
    env,
  );
  assert.equal(authResp.status, 200);
  const authData = await authResp.json();
  assert.equal(authData.authenticated, true);
  assert.equal(authData.brand, "rufa");
  assert.equal(authData.version, "1.1.0");
  assert.ok(typeof authData.token === "string" && authData.token.length > 20);
  assert.equal(authData.node_summary.morph_state, "ACTIVE_BRAIN");

  const bearerHdr = {
    Authorization: `Bearer ${authData.token}`,
    "X-Rufa-Client": "ios/1.1",
  };

  // 2. GET /api/edge/state returns rufa v1.1 W&P status (R2, crawler, 15B memory, slice machine, audit log)
  const stateResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/state", { headers: bearerHdr }),
    env,
  );
  assert.equal(stateResp.status, 200);
  const st = await stateResp.json();
  assert.equal(st.brand, "rufa");
  assert.equal(st.version, "1.1");
  assert.equal(st.r2_plates.source_mode, "opfs_fallback");
  assert.equal(st.crawler.enabled, true);
  assert.equal(st.memory_15b.active_count, 0);

  // 3. POST /api/edge/message routes dialogue, mints 15B anchor, returns grounded reply + traces
  const msgResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/message", {
      method: "POST",
      headers: { ...bearerHdr, "Content-Type": "application/json" },
      body: JSON.stringify({ message: "coordinate plate verification", locale: "en" }),
    }),
    env,
  );
  assert.equal(msgResp.status, 200);
  const msgData = await msgResp.json();
  assert.equal(msgData.brand, "rufa");
  assert.equal(msgData.anchor_15b_hex.length, 30);
  assert.ok(msgData.reply.length > 10);
  assert.ok(Array.isArray(msgData.traces) && msgData.traces.length >= 1);

  // 4. Heavy formal verification delegates to connected local rufa host daemon
  const hostDelResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/message", {
      method: "POST",
      headers: { ...bearerHdr, "Content-Type": "application/json" },
      body: JSON.stringify({ message: "verify theorem in Lean 4", requires_host_verifier: true, locale: "en" }),
    }),
    env,
  );
  assert.equal(hostDelResp.status, 200);
  const hostDel = await hostDelResp.json();
  assert.equal(hostDel.delegate_to_local_host, true);
  assert.equal(hostDel.outcome, "delegate_local_rufa_host");

  // 5. Time-sliced alarm() advances slice phases and mints 15B anchors within CPU budget
  const alarmRes = await doInstance.alarm();
  assert.equal(alarmRes.ok, true);
  assert.equal(alarmRes.brand, "rufa");
  assert.equal(alarmRes.anchor_15b_hex.length, 30);
  assert.ok(alarmRes.executed_phases.length >= 1);

  // 6. GET /api/edge/stream returns valid SSE frame when Accept: text/event-stream
  const sseResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/stream", {
      headers: { ...bearerHdr, Accept: "text/event-stream" },
    }),
    env,
  );
  assert.equal(sseResp.status, 200);
  assert.ok((sseResp.headers.get("Content-Type") || "").includes("text/event-stream"));
  const sseBody = await sseResp.text();
  assert.ok(sseBody.includes("event: state\n") && sseBody.includes('"brand":"rufa"'));

  // 7. POST /api/edge/decay/run executes 15B decay sweep cleanly
  const decayResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/decay/run", {
      method: "POST",
      headers: { ...bearerHdr, "Content-Type": "application/json" },
      body: JSON.stringify({ epoch: 10 }),
    }),
    env,
  );
  assert.equal(decayResp.status, 200);
  const decayData = await decayResp.json();
  assert.equal(decayData.ok, true);
  assert.ok(typeof decayData.decay.active_15b === "number");
  assert.equal(decayData.decay.slab_bytes_15b, decayData.decay.active_15b * 15);
});

test("UserEdgeHub transparently hosts EdgeConsciousnessDO + alarm() when EDGE_CONSCIOUSNESS v2 binding is absent", async () => {
  const hubState = makeMockDoState();
  const hubInstance = new UserEdgeHub(hubState, { ALLOWLIST_DIDS: "" });
  const env = {
    ADMIN_KEY: "rufa-zero-migration-key",
    SESSION_SECRET: "rufa-zero-migration-session",
    BRAND_NAME: "rufa",
    USER_EDGE_HUB: {
      idFromName(name) {
        return name;
      },
      get() {
        return hubInstance;
      },
    },
  };

  const authResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/auth", {
      method: "POST",
      headers: { Authorization: "Bearer rufa-zero-migration-key", "Content-Type": "application/json" },
      body: JSON.stringify({}),
    }),
    env,
  );
  assert.equal(authResp.status, 200);
  const auth = await authResp.json();
  assert.equal(auth.authenticated, true);
  assert.equal(auth.node_summary.morph_state, "ACTIVE_BRAIN");

  const stResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/edge/state", {
      headers: { Authorization: `Bearer ${auth.token}` },
    }),
    env,
  );
  assert.equal(stResp.status, 200);
  const st = await stResp.json();
  assert.equal(st.brand, "rufa");

  const alarmRes = await hubInstance.alarm();
  assert.equal(alarmRes.ok, true);
  assert.equal(alarmRes.brand, "rufa");
  assert.equal(alarmRes.anchor_15b_hex.length, 30);
});
