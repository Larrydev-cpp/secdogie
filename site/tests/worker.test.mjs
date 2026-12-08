import assert from "node:assert/strict";
import test from "node:test";

import worker, {
  UserEdgeHub,
  containsForbiddenCloudField,
  partitionPipelineLayers,
  signSessionToken,
  verifySessionToken,
} from "../worker.js";
import {
  decodeDeltaVarint,
  decryptJsonE2EE,
  encodeDeltaVarint,
  encryptJsonE2EE,
  fuzzyRecall,
  generateOrImportLocalKey,
  packTernary2Bit,
  packTernary5In1,
  runTernaryBenchmark,
  sparseIntersectionCount,
  ternaryMatVecMulFree,
  unpackTernary2Bit,
  unpackTernary5In1,
} from "../coral-engine.js";

// Minimal in-memory Durable Object storage mock for unit tests
function makeMockHub() {
  const store = new Map();
  const state = {
    storage: {
      async get(key) {
        return store.has(key) ? structuredClone(store.get(key)) : undefined;
      },
      async put(key, val) {
        store.set(key, structuredClone(val));
      },
    },
  };
  return new UserEdgeHub(state, {});
}

function makeMockEnv(hub) {
  return {
    SESSION_SECRET: "unit-test-hmac-secret-32bytes!",
    PUBLIC_ORIGIN: "https://secdogie.com",
    GOOGLE_CLIENT_ID: "google-test-client",
    GITHUB_CLIENT_ID: "github-test-client",
    USER_EDGE_HUB: {
      idFromName(name) {
        return name;
      },
      get() {
        return hub;
      },
    },
  };
}

test("UserEdgeHub registers owned nodes, partitions Mode B layers, and rebalances on drop", async () => {
  const hub = makeMockHub();
  for (const node of [
    { node_id: "mac-hub", did: "did:key:z1", link_tier: "lan", latency_ms: 1.5 },
    { node_id: "win-pc", did: "did:key:z2", link_tier: "lan", latency_ms: 2.2 },
    { node_id: "linux-box", did: "did:key:z3", link_tier: "webrtc_p2p", latency_ms: 15.0 },
  ]) {
    const r = await hub.fetch(
      new Request("https://hub.internal/nodes/heartbeat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...node, total_layers: 6 }),
      }),
    );
    assert.equal(r.status, 200);
  }

  const listResp = await hub.fetch(new Request("https://hub.internal/nodes?layers=6"));
  const listData = await listResp.json();
  assert.equal(listData.nodes.length, 3);
  assert.equal(listData.pipeline_stages.length, 3);
  assert.equal(listData.pipeline_stages[0].layer_start, 0);
  assert.equal(listData.pipeline_stages[2].layer_end, 6);

  // Drop win-pc -> hot rebalance across remaining 2 healthy nodes (layers 0..3 and 3..6)
  const rebResp = await hub.fetch(
    new Request("https://hub.internal/nodes/rebalance", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dropped_node_id: "win-pc", total_layers: 6 }),
    }),
  );
  const reb = await rebResp.json();
  assert.equal(reb.rebalanced, true);
  assert.equal(reb.nodes.length, 2);
  assert.equal(reb.pipeline_stages.length, 2);
  assert.equal(reb.pipeline_stages[0].layer_start, 0);
  assert.equal(reb.pipeline_stages[0].layer_end, 3);
  assert.equal(reb.pipeline_stages[1].layer_start, 3);
  assert.equal(reb.pipeline_stages[1].layer_end, 6);
});

test("UserEdgeHub relays WebRTC signaling frames and enforces ciphertext-only E2EE history", async () => {
  const hub = makeMockHub();

  // WebRTC SDP offer relay via mailbox
  const sigPost = await hub.fetch(
    new Request("https://hub.internal/signal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        from_node: "mac-hub",
        to_node: "phone-gate2",
        signal_type: "offer",
        payload_e2ee: "v=0...encrypted-sdp",
        did_signature: "sig-ok",
      }),
    }),
  );
  assert.equal(sigPost.status, 200);
  const sigGet = await hub.fetch(new Request("https://hub.internal/signal?node_id=phone-gate2"));
  const sigFrames = await sigGet.json();
  assert.equal(sigFrames.frames.length, 1);
  assert.equal(sigFrames.frames[0].from_node, "mac-hub");

  // E2EE ciphertext-only history succeeds
  const histOk = await hub.fetch(
    new Request("https://hub.internal/history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conv_id: "conv_1",
        ciphertext_b64: "YWJjZGVm",
        iv_b64: "MTIzNDU2Nzg5MDEy",
        alg: "AES-GCM-256",
      }),
    }),
  );
  assert.equal(histOk.status, 201);

  // Plaintext or API key submission MUST fail closed with 400!
  const histPlain = await hub.fetch(
    new Request("https://hub.internal/history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conv_id: "conv_2",
        ciphertext_b64: "YWJj",
        iv_b64: "MTIz",
        plaintext: "secret chat text",
      }),
    }),
  );
  assert.equal(histPlain.status, 400);
  assert.equal(containsForbiddenCloudField({ nested: { api_key: "sk-123" } }), "api_key");
});

test("Worker router handles /zh /en /ja locales, OAuth redirects, HMAC sessions, downloads, and API-key guard", async () => {
  const hub = makeMockHub();
  const env = makeMockEnv(hub);

  // Multilingual entry routes
  for (const loc of ["zh", "en", "ja"]) {
    const r = await worker.fetch(new Request(`https://secdogie.com/${loc}`), env);
    assert.equal(r.status, 200);
    const body = await r.json();
    assert.equal(body.locale, loc);
  }

  // Downloads manifest includes fast-op pure UIA module & full releases with SHA-256
  const dlResp = await worker.fetch(new Request("https://secdogie.com/api/downloads"), env);
  assert.equal(dlResp.status, 200);
  const dl = await dlResp.json();
  assert.ok(dl.fast_op_modules.some((m) => m.id === "atlas-mct-win64"));
  assert.ok(dl.full_releases.length >= 3);
  assert.ok(dl.full_releases.every((r) => typeof r.sha256 === "string" && r.sha256.length === 64));

  // Google & GitHub OAuth redirects include CSRF state cookie
  const gResp = await worker.fetch(new Request("https://secdogie.com/api/auth/google"), env);
  assert.equal(gResp.status, 302);
  assert.ok(gResp.headers.get("Location").startsWith("https://accounts.google.com/o/oauth2/v2/auth?"));
  assert.ok(gResp.headers.get("Set-Cookie").includes("HttpOnly"));

  const ghResp = await worker.fetch(new Request("https://secdogie.com/api/auth/github"), env);
  assert.equal(ghResp.status, 302);
  assert.ok(ghResp.headers.get("Location").startsWith("https://github.com/login/oauth/authorize?"));

  // Global guard rejects any attempt to upload external API keys to secdogie.com
  const keyReject = await worker.fetch(
    new Request("https://secdogie.com/api/auth/sandbox", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "tester", api_key: "sk-live-secret" }),
    }),
    env,
  );
  assert.equal(keyReject.status, 400);

  // Unauthenticated hub access rejected fail-closed
  const unauth = await worker.fetch(new Request("https://secdogie.com/api/hub/nodes"), env);
  assert.equal(unauth.status, 401);

  // HMAC session token sign + verify + tamper detection
  const tok = await signSessionToken({ sub: "user:42", exp: Date.now() + 60_000 }, env.SESSION_SECRET);
  const verified = await verifySessionToken(tok, env.SESSION_SECRET);
  assert.equal(verified.sub, "user:42");
  assert.equal(await verifySessionToken(tok + "tampered", env.SESSION_SECRET), null);

  // Authenticated hub proxy works with valid session cookie
  const authed = await worker.fetch(
    new Request("https://secdogie.com/api/hub/nodes", {
      headers: { Cookie: `sd_session=${encodeURIComponent(tok)}` },
    }),
    env,
  );
  assert.equal(authed.status, 200);
  const stages = partitionPipelineLayers([], 8);
  assert.equal(stages[0].node_id, "browser-edge");
});

test("Coral Edge Engine: 1.58-bit mul-free kernel, hug... -> Higgsfield recall, and WebCrypto E2EE", async () => {
  // 1.58-bit 2-bit pack/unpack + exact mul-free equivalence
  const w = new Int8Array([1, 0, -1, 1, -1, 1, 0, -1]);
  const packed = packTernary2Bit(w);
  assert.equal(packed.length, 2); // 8 weights -> 2 bytes (16x smaller than fp32)
  assert.deepEqual(Array.from(unpackTernary2Bit(packed, 8)), Array.from(w));

  const x = new Float32Array([2.0, 3.0, -1.5, 4.0]);
  const y = ternaryMatVecMulFree(x, w, 2, 4, 0.5);
  // Row 0: (2.0 - (-1.5) + 4.0) * 0.5 = 3.75; Row 1: (-2.0 + 3.0 - 4.0) * 0.5 = -1.5
  assert.ok(Math.abs(y[0] - 3.75) < 1e-5);
  assert.ok(Math.abs(y[1] - -1.5) < 1e-5);

  const bench = runTernaryBenchmark(64, 128, 16);
  assert.equal(bench.compressionRatio, 16);
  assert.ok(bench.elapsedMs >= 0);

  // Three-channel fuzzy recall matches "hug..." -> Higgsfield #1
  const hits = fuzzyRecall("hug...", ["AI视频", "视频生成"]);
  assert.ok(hits.length > 0);
  assert.equal(hits[0].canonical, "Higgsfield");

  // WebCrypto AES-GCM-256 roundtrip (zero plaintext leak in ciphertext)
  const { key } = await generateOrImportLocalKey();
  const env = await encryptJsonE2EE(key, { prompt: "hug...", reply: "Higgsfield" });
  assert.ok(!env.ciphertext_b64.includes("Higgsfield"));
  const dec = await decryptJsonE2EE(key, env);
  assert.equal(dec.reply, "Higgsfield");

  // SDT158 v2 5-in-1 Base-3 packing (1.60 bits/weight) & 16K Kanerva Delta-Varint parity
  const w5 = new Int8Array([-1, 0, 1, 0, -1, 1, 1, 0, -1, 0, 0, 1, -1]);
  const p5 = packTernary5In1(w5);
  assert.equal(p5.length, Math.ceil(w5.length / 5));
  assert.deepEqual(Array.from(unpackTernary5In1(p5, w5.length)), Array.from(w5));

  const sparse16k = new Uint16Array(Array.from({ length: 128 }, (_, i) => i * 127 + 3));
  const dv = encodeDeltaVarint(sparse16k);
  assert.ok(dv.length <= 256);
  assert.deepEqual(Array.from(decodeDeltaVarint(dv)), Array.from(sparse16k));
  assert.equal(sparseIntersectionCount(sparse16k, sparse16k), 128);
});

test("Structural purity: zero hardcoded Q&A lookup tables, chatbot stubs, or DB-write receipt templates in site/", async () => {
  const { readFileSync } = await import("node:fs");
  const { isEligibleFuzzyQuery } = await import("../coral-engine.js");
  const { I18N } = await import("../i18n.js");
  const { LocalBrowserBrain } = await import("../worker-brain.js");

  // 1. Clean placeholder & short-word fuzzy guard preserved
  assert.equal(I18N.zh.chatPlaceholder, "写点什么…");
  assert.ok(!I18N.zh.chatPlaceholder.includes("hug"));
  assert.ok(!I18N.en.chatPlaceholder.includes("hug"));
  for (const w of ["hi", "hi...", "hey", "hello", "ok", "yes", "no", "thanks", "bye", "ab"]) {
    assert.equal(isEligibleFuzzyQuery(w), false, `expected ${w} ineligible`);
    assert.deepEqual(fuzzyRecall(w, ["AI视频", "视频生成"]), []);
  }

  // 2. Assert ZERO hardcoded conversational lookup tables or DB-receipt / API-key templates in responders
  const workerSrc = readFileSync(new URL("../worker-brain.js", import.meta.url), "utf8");
  const coralSrc = readFileSync(new URL("../coral-engine.js", import.meta.url), "utf8");
  const appSrc = readFileSync(new URL("../app.js", import.meta.url), "utf8");
  const combinedResponders = `${workerSrc}\n${coralSrc}`;

  const forbiddenIdentifiers = [
    "GREETING_SET",
    "GREETING_EXACT",
    "THANKS_SET",
    "THANKS_EXACT",
    "BYE_SET",
    "FAREWELL_EXACT",
    "PUSHBACK_MARKERS",
    "FEEDBACK_MARKERS",
    "respondLocalTurn",
  ];
  for (const id of forbiddenIdentifiers) {
    assert.equal(combinedResponders.includes(id), false, `Forbidden hardcoded table/stub "${id}" found`);
    assert.equal(appSrc.includes(id), false, `Forbidden reference "${id}" found in app.js`);
  }

  const forbiddenPhrases = [
    "你好，我在",
    "已写入浏览器本地 16K 记忆引擎",
    "Persisted in browser local brain",
    "配置仅存本机的 API Key",
    "You're welcome",
    "不客气，",
    "offline preview mode",
    "离线预览模式",
    "我已经在本机记下了",
  ];
  for (const phrase of forbiddenPhrases) {
    assert.equal(combinedResponders.includes(phrase), false, `Forbidden canned reply/receipt "${phrase}" found`);
  }
  assert.equal(/\beval\s*\(|new\s+Function\s*\(/.test(workerSrc), false, "worker-brain.js must never call eval/Function");

  // 3. Unmounted brain reports honest knowledge_gap for ungrounded queries (never a fake greeting or DB receipt)
  const brain = new LocalBrowserBrain();
  await brain.init();
  const hiTurn = await brain.processTurn("hi", { locale: "zh", contextCues: ["AI视频", "视频生成"] });
  assert.equal(hiTurn.intent, "knowledge_gap");
  assert.equal(hiTurn.fuzzyCandidate, null);
  assert.ok(!hiTurn.reply.includes("Higgsfield"));
  assert.ok(!hiTurn.reply.includes("已写入浏览器本地"));
  assert.ok(hiTurn.gap && hiTurn.gap.id.startsWith("gap-"));

  // 4. Legitimate guarded fuzzy recall ("hug..." with video context) still asks explicit confirmation
  const fuzzyTurn = await brain.processTurn("hug...", { locale: "zh", contextCues: ["AI视频", "视频生成"] });
  assert.equal(fuzzyTurn.intent, "fuzzy_suggest");
  assert.equal(fuzzyTurn.fuzzyCandidate.canonical, "Higgsfield");
  assert.ok(fuzzyTurn.reply.includes("确认后"));
});

test("SDMEM001 v2 binary parity, OPFS streaming + tamper rejection, AST verifier, and honest gap -> background resolution", async () => {
  const { readFileSync } = await import("node:fs");
  const {
    blake2b,
    encodeSdmemV2Shard,
    hashVecSDMEM,
    OpfsShardStore,
    SdmemV2Shard,
    sha256HexBytes,
  } = await import("../sdmem-v2.js");
  const { LocalBrowserBrain, verifySymbolicQuery } = await import("../worker-brain.js");

  // 1. Bit-exact RFC 7693 BLAKE2b-128 & _hash_vec parity against Python memory_layer.py
  const bHex = Array.from(blake2b("coral", { digestSize: 16, person: "sd-pkkey" }), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
  assert.equal(bHex, "9a8881b721b65d9e19bc8eebe6d57a17");
  const hv = hashVecSDMEM("coral memory", 32, "sd-pkkey");
  assert.deepEqual(Array.from(hv.slice(0, 8)), [-0.25, 0, 0, 0, 0, -0.25, 0, 0]);

  // 2. Read canonical cross-platform golden_v2.sdmem fixture
  const goldenBytes = readFileSync(
    new URL("../../ios/SecDogieLife/Tests/SecDogieLifeTests/Resources/golden_v2.sdmem", import.meta.url),
  );
  const golden = new SdmemV2Shard(goldenBytes, { id: "golden" });
  assert.equal(golden.version, 2);
  assert.equal(golden.recordCount, 6);
  assert.equal(golden.readMeta(0).c, "ali:anchor30b");

  // 3. Read & verify SHA-256 of shipped first-party site/assets/genesis-core.sdmem
  const manifest = JSON.parse(readFileSync(new URL("../assets/genesis-manifest.json", import.meta.url), "utf8"));
  const coreEntry = manifest.shards.find((s) => s.id === "genesis-core");
  assert.ok(coreEntry && coreEntry.records > 0 && coreEntry.sha256.length === 64);
  const coreBytes = readFileSync(new URL("../assets/genesis-core.sdmem", import.meta.url));
  const coreShard = await SdmemV2Shard.fromVerifiedBytes(coreBytes, {
    id: "genesis-core",
    expectedSha256: coreEntry.sha256,
  });
  assert.equal(coreShard.recordCount, coreEntry.records);

  // Tampered shard MUST fail SHA-256 verification fail-closed
  const tampered = new Uint8Array(coreBytes);
  tampered[tampered.length - 1] ^= 0xff;
  await assert.rejects(
    () => SdmemV2Shard.fromVerifiedBytes(tampered, { id: "genesis-core", expectedSha256: coreEntry.sha256 }),
    /SHA-256 mismatch/,
  );

  // 4. Pure-JS encodeSdmemV2Shard round-trip
  const customBytes = encodeSdmemV2Shard([
    {
      conceptId: "custom:quasar",
      keyText: "relativistic quasar jet synchrotron radiation",
      valueText: "Active galactic nuclei emit beamed synchrotron radiation.",
      metadata: {
        title: "Quasar Synchrotron Jet",
        summary: "Relativistic jets in quasars emit polarized synchrotron radiation across radio to gamma bands.",
        tags: ["quasar", "synchrotron", "astrophysics"],
      },
    },
  ]);
  const customSha = await sha256HexBytes(customBytes);
  const customParsed = await SdmemV2Shard.fromVerifiedBytes(customBytes, { id: "custom", expectedSha256: customSha });
  assert.equal(customParsed.recordCount, 1);
  assert.equal(customParsed.queryText("quasar synchrotron radiation", { minScore: 0.42 }).hits[0].conceptId, "custom:quasar");

  // 5. Real OPFS streaming persistence & tamper fail-closed via injectable FileSystemDirectoryHandle
  const fakeFs = new Map();
  const makeDirHandle = (prefix = "") => ({
    async getDirectoryHandle(name) {
      return makeDirHandle(`${prefix}${name}/`);
    },
    async getFileHandle(name, { create = false } = {}) {
      const key = `${prefix}${name}`;
      if (!fakeFs.has(key)) {
        if (!create) throw new Error(`NotFoundError: ${key}`);
        fakeFs.set(key, new Uint8Array(0));
      }
      return {
        async getFile() {
          const data = fakeFs.get(key);
          return {
            async arrayBuffer() { return data.slice().buffer; },
            async text() { return new TextDecoder().decode(data); },
          };
        },
        async createWritable() {
          const chunks = [];
          return {
            async write(chunk) {
              chunks.push(chunk instanceof Uint8Array ? chunk.slice() : new Uint8Array(chunk));
            },
            async close() {
              const total = chunks.reduce((s, c) => s + c.byteLength, 0);
              const merged = new Uint8Array(total);
              let off = 0;
              for (const c of chunks) { merged.set(c, off); off += c.byteLength; }
              fakeFs.set(key, merged);
            },
          };
        },
      };
    },
  });
  const opfsRoot = makeDirHandle("");
  const store1 = new OpfsShardStore({ storageRoot: opfsRoot });
  await store1.init();
  assert.equal(store1.backend, "opfs");
  await store1.putShard("genesis-core", coreBytes, { expectedSha256: coreEntry.sha256, source: "genesis" });
  assert.equal(store1.totalRecords(), coreEntry.records);

  // Re-open OPFS store -> shard survives reload
  const store2 = new OpfsShardStore({ storageRoot: opfsRoot });
  await store2.init();
  assert.equal(store2.shardCount ?? store2.shards.size, 1);
  assert.equal(store2.totalRecords(), coreEntry.records);

  // Corrupt OPFS file on disk -> fail-closed rejection on next mount
  const storedRaw = fakeFs.get("secdogie-sdmem-v2/genesis-core.sdmem");
  storedRaw[50] ^= 0x01;
  const store3 = new OpfsShardStore({ storageRoot: opfsRoot });
  await store3.init();
  assert.equal(store3.shards.size, 0);

  // 6. Recursive-descent AST symbolic verifier (zero eval)
  assert.equal(verifySymbolicQuery("2^100 + 7").answer, (2n ** 100n + 7n).toString());
  assert.equal(verifySymbolicQuery("modinv(3, 11)").answer, "4");
  assert.equal(verifySymbolicQuery("powmod(2, 10, 1000)").answer, "24");
  assert.equal(verifySymbolicQuery("crc16('123456789')").answer, "0x29B1");
  const quad = verifySymbolicQuery("solve x^2 - 5x + 6 = 0");
  assert.deepEqual(quad.solutions, ["2", "3"]);
  assert.equal(quad.residual, "0");
  const seq = verifySymbolicQuery("2, 6, 12, 20, 30, ?");
  assert.equal(seq.answer, "42");
  const euler = verifySymbolicQuery("forall n in [0, 50]: is_prime(n^2 + n + 41)");
  assert.equal(euler.status, "falsified");
  assert.equal(euler.counterexample.n, 40);
  assert.ok(euler.answer.includes("1681"));
  const gauss = verifySymbolicQuery("forall n in [0, 80]: (n + 1)^2 - n^2 == 2n + 1");
  assert.equal(gauss.status, "verified");
  assert.equal(gauss.checkedCount, 81);

  // 7. End-to-end honest knowledge_gap -> background OPFS ingestion -> proactive gap_resolved
  const freshOpfs = makeDirHandle("fresh/");
  const brain = new LocalBrowserBrain({ storageRoot: freshOpfs });
  await brain.init();
  const gapTurn = await brain.processTurn("Explain SDMEM001 binary shard format", { locale: "en" });
  assert.equal(gapTurn.intent, "knowledge_gap");
  assert.equal(brain.status().pendingGaps, 1);

  const unrelatedTurn = await brain.processTurn("zyxwvut unknown martian flavor", { locale: "en" });
  assert.equal(unrelatedTurn.intent, "knowledge_gap");
  assert.equal(brain.status().pendingGaps, 2);

  // Background learning cycle streams genesis-core.sdmem via fake fetch -> resolves SDMEM001 gap ONLY!
  const cycle = await brain.runLearningCycle({
    manifestUrl: "https://secdogie.com/assets/genesis-manifest.json",
    fetchImpl: async (url) => {
      if (String(url) === "https://secdogie.com/assets/genesis-manifest.json") {
        return new Response(JSON.stringify(manifest), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (String(url) === "https://secdogie.com/assets/genesis-core.sdmem") {
        return new Response(coreBytes, { status: 200, headers: { "Content-Type": "application/octet-stream" } });
      }
      return new Response(`unexpected url: ${url}`, { status: 404 });
    },
  });
  assert.equal(cycle.ingested.length, 1);
  assert.equal(brain.status().shardCount, 1);
  assert.equal(brain.status().shardBackend, "opfs");
  assert.equal(cycle.resolved.length, 1);
  assert.equal(cycle.resolved[0].type, "gap_resolved");
  assert.equal(cycle.resolved[0].gapId, gapTurn.gap.id);
  assert.ok(cycle.resolved[0].reply.includes("Base-3"));
  assert.equal(cycle.pendingCount, 1); // unrelated martian flavor stays honestly unresolved!

  // Subsequent grounded query resolves directly via SDMEM001 v2 + HippoRAG PPR
  const grounded = await brain.processTurn("SecDogie 是谁 架构", { locale: "zh" });
  assert.equal(grounded.intent, "grounded_recall");
  assert.equal(grounded.shardHits[0].conceptId, "secdogie:identity");
  assert.ok(grounded.reply.includes("人工生命智能"));
});

test("ALI Stage 1/2: 30B HippocampalAnchor CRC-16 parity, super-additive topology, Silent-by-Default gate, <=256B StatePulse & TestFlight manifest", async () => {
  const {
    ANCHOR_BYTES,
    buildStatePulsePreview,
    computeAdditiveTopology,
    crc16CCITT,
    evaluateUtteranceGate,
    packAnchor30B,
    unpackAnchor30B,
  } = await import("../coral-engine.js");

  // 1. Exact 30-byte HippocampalAnchor with CRC-16-CCITT parity & tamper fail-closed
  assert.equal(crc16CCITT(new TextEncoder().encode("123456789")), 0x29b1);
  const packed = packAnchor30B({ flags: 0x0003, hlcMs: 1796216102648, hlcCounter: 7, worldModelVer: 42 });
  assert.equal(packed.length, ANCHOR_BYTES);
  assert.equal(packed.length, 30);
  const unpacked = unpackAnchor30B(packed);
  assert.equal(unpacked.flags, 0x0003);
  assert.equal(unpacked.hlcCounter, 7);
  assert.equal(unpacked.worldModelVer, 42);

  const tampered = new Uint8Array(packed);
  tampered[5] ^= 0x01;
  assert.throws(() => unpackAnchor30B(tampered), /CRC-16 mismatch/);

  // 2. Super-additive multi-node curve matches founder sketch (75% -> 76% -> 84% -> 93% -> 96%+)
  const fourNodes = [
    { node_id: "n1", label: "Node 1", online: true },
    { node_id: "n2", label: "Node 2", online: true },
    { node_id: "n3", label: "Node 3", online: true },
    { node_id: "n4", label: "Node 4", online: false, offlineAutonomous: true },
  ];
  assert.equal(computeAdditiveTopology(fourNodes.slice(0, 1)).effectivePct, 75.0);
  assert.equal(computeAdditiveTopology(fourNodes.slice(0, 2)).effectivePct, 76.0);
  assert.equal(computeAdditiveTopology(fourNodes.slice(0, 3)).effectivePct, 84.0);
  const t4 = computeAdditiveTopology(fourNodes);
  assert.equal(t4.effectivePct, 93.0);
  const t5 = computeAdditiveTopology([...fourNodes, { node_id: "n5", label: "Node 5", online: true }]);
  assert.ok(t5.effectivePct > 95.0 && t5.effectivePct < 99.5);

  // 3. v2.1 Proactive Utterance Scheduler (5 scenarios + DEEP_FOCUS deferral + urgent risk bypass)
  assert.equal(evaluateUtteranceGate({ trigger: "idle", cognitiveMode: "dmn" }).speak, false);
  assert.equal(evaluateUtteranceGate({ trigger: "idle", cognitiveMode: "synthetic_sleep" }).speak, false);
  assert.equal(evaluateUtteranceGate({ trigger: "risk_threshold", riskScore: 0.4 }).speak, false);
  assert.equal(evaluateUtteranceGate({ trigger: "risk_threshold", riskScore: 0.85, focusState: "deep_focus" }).speak, true);
  assert.equal(evaluateUtteranceGate({ trigger: "verified_milestone", milestoneVerified: true }).speak, true);
  assert.equal(evaluateUtteranceGate({ trigger: "human_call", text: "status?", focusState: "deep_focus" }).speak, true);
  const dmnDeferred = evaluateUtteranceGate({ surpriseScore: 0.84, focusState: "deep_focus" });
  assert.equal(dmnDeferred.speak, false);
  assert.equal(dmnDeferred.deferred, true);
  assert.equal(dmnDeferred.trigger, "dmn_association");
  assert.equal(evaluateUtteranceGate({ surpriseScore: 0.84, focusState: "available" }).speak, true);
  assert.equal(evaluateUtteranceGate({ goalForkPending: true, focusState: "available" }).trigger, "goal_fork_confirm");
  assert.equal(evaluateUtteranceGate({ offlineMergedCount: 6, focusState: "available" }).trigger, "offline_relay_report");

  // 4. Compact <=256B StatePulse preview & Durable Object /pulse guard
  const preview = buildStatePulsePreview({ nodeId: "macbook-hub", cognitiveMode: "dmn", worldModelVer: 4, additivePct: 93.0 });
  assert.equal(preview.withinBudget, true);
  assert.ok(preview.byteLength <= 256);

  const hub = makeMockHub();
  const env = makeMockEnv(hub);
  const okPulse = await hub.fetch(
    new Request("https://hub.internal/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        node_id: "macbook-hub",
        cognitive_mode: "synthetic_sleep",
        world_model_ver: 4,
        additive_pct: 93.0,
        anchor_head_hex: preview.anchorHex.slice(0, 16),
      }),
    }),
  );
  assert.equal(okPulse.status, 201);

  const bigPulse = await hub.fetch(
    new Request("https://hub.internal/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: "macbook-hub", anchor_head_hex: "a".repeat(260) }),
    }),
  );
  assert.equal(bigPulse.status, 400);

  const plainPulse = await hub.fetch(
    new Request("https://hub.internal/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: "macbook-hub", plaintext: "never allowed" }),
    }),
  );
  assert.equal(plainPulse.status, 400);

  const genesisPulse = await hub.fetch(
    new Request("https://hub.internal/pulse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        node_id: "macbook-hub",
        cognitive_mode: "dmn",
        world_model_ver: 3,
        additive_pct: 93.0,
        anchor_head_hex: "0123456789abcdef",
        hlc_ms: 1700000000000,
        g_sh: 12,
        g_mb: 3072,
        g_dom: "math",
        g_tr: true,
        g_pa: false,
      }),
    }),
  );
  assert.equal(genesisPulse.status, 201);
  const gpBody = await genesisPulse.json();
  assert.ok(gpBody.bytes <= 256);
  assert.equal(gpBody.pulse.genesis_status.shards_mounted, 12);
  assert.equal(gpBody.pulse.genesis_status.total_mb, 3072);
  assert.equal(gpBody.pulse.genesis_status.active_domain, "math");
  assert.equal(gpBody.pulse.genesis_status.cortical_trained, true);
  assert.equal(gpBody.pulse.genesis_status.paused, false);

  // 5. Downloads manifest includes secdogie-life 24/7 daemons and iOS TestFlight companion
  const dlResp = await worker.fetch(new Request("https://secdogie.com/api/downloads"), env);
  const dl = await dlResp.json();
  assert.ok(Array.isArray(dl.life_daemons));
  assert.ok(dl.life_daemons.some((m) => m.id === "ios-testflight"));
  assert.ok(dl.life_daemons.some((m) => m.id === "secdogie-life-macos"));
  assert.ok(dl.life_daemons.every((m) => typeof m.sha256 === "string" && m.sha256.length === 64));
});

test("Tidal Coral UI purity: zero water-drop remnants, Ocean Wave & Coral Vortex canonical coral hooks present", async () => {
  const { readFileSync } = await import("node:fs");
  const { I18N } = await import("../i18n.js");
  const files = ["../index.html", "../styles.css", "../app.js", "../i18n.js", "../liquid_glass_gl.js"];
  const forbidden = /water.?drop|btnWaterRefresh|triggerWaterDrop|dropCondense|dropFall|\bdropHint\b/i;

  for (const rel of files) {
    const content = readFileSync(new URL(rel, import.meta.url), "utf8");
    assert.equal(forbidden.test(content), false, `Found forbidden water-drop symbol in ${rel}`);
  }

  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  for (const id of [
    "oceanWaveStage",
    "coralVortexStage",
    "vortexCanvas",
    "vortexCoralSvg",
    "btnThemeCover",
    "btnThemeWorkspace",
    "btnSyncVortex",
    "nbTabIndicator",
    "dialogueStatusText",
    "demoSimDock",
    "portalNav",
    "portalNavBrand",
    "portalBgCanvas",
    "portalLayerCave",
    "portalLayerTitle",
    "portalLayerCorals",
    "portalCoreBtn",
    "btnWorkspaceMenu",
    "workspaceMenuPopover",
    "dialogueWhisperBtn",
  ]) {
    assert.ok(html.includes(`id="${id}"`), `Missing #${id} in site/index.html`);
  }
  // Simulator dock must remain strictly hidden by default in production HTML
  assert.ok(html.includes('id="demoSimDock" class="demo-sim-dock hidden"'));
  // Avoid slow per-frame CPU feDisplacementMap SVG filter on iOS Safari WebKit
  assert.equal(html.includes("feDisplacementMap"), false);
  // Exact canonical rufa v1.1 mirrored geometric Delta SVG path (and zero legacy coral paths!)
  assert.ok(html.includes("M35 8L9 54H42L37.5 45.5H22.5L34.2 23.5L47.2 46.5L51.2 54H56L35 8Z"));
  assert.equal(html.includes("M 118 394 Q 230 290 338 116"), false, "Legacy coral SVG path must be removed");
  assert.equal(html.includes("pairCodeInput"), false, "User-facing 6-digit pairing UI must be removed");
  assert.equal(html.includes("btnAuthDid"), false, "User-facing did:key login button must be removed");
  assert.ok(html.includes("coverDomainInput") && html.includes("coverAdminKeyInput"), "Zero-friction Domain + ADMIN_KEY cover login required");
  assert.ok(html.includes("museSocraticAuditList") && html.includes("museMem15bVal"), "Muse grouped Settings sheet required");
  // Verify rufa mirrored Delta vector asset is bundled
  const deltaSvg = readFileSync(new URL("../assets/rufa-delta.svg", import.meta.url), "utf8");
  assert.ok(deltaSvg.includes("#000000") && deltaSvg.includes("M35 8L9 54H42L37.5 45.5H22.5L34.2 23.5L47.2 46.5L51.2 54H56L35 8Z"));

  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.ok(css.includes(':root[data-theme="light"]'));
  assert.ok(css.includes(':root[data-theme="dark"]'));
  assert.ok(css.includes("prefers-reduced-motion: reduce"));
  assert.ok(css.includes(".liquid-glass"));
  assert.ok(css.includes("backdrop-filter"));
  assert.equal(css.includes("vortexDistortFilter"), false);

  for (const loc of ["zh", "en", "ja"]) {
    assert.ok(I18N[loc].statusAwakeTpl, `Missing statusAwakeTpl in ${loc}`);
    assert.ok(I18N[loc].demoDockLabel, `Missing demoDockLabel in ${loc}`);
    assert.ok(I18N[loc].syncVortexHint, `Missing syncVortexHint in ${loc}`);
    assert.ok(I18N[loc].syncVortexSaved, `Missing syncVortexSaved in ${loc}`);
    assert.ok(I18N[loc].themeToDark, `Missing themeToDark in ${loc}`);
    assert.ok(I18N[loc].themeToLight, `Missing themeToLight in ${loc}`);
  }
});

test("Pure-JS RFC 8032 Ed25519 matches test vectors and did:key multicodec round-trip", async () => {
  const {
    didKeyFromPubkey,
    getPublicKeySync,
    hexToBytes,
    bytesToHex,
    pubkeyFromDid,
    signEd25519Sync,
    verifyEd25519Sync,
  } = await import("../ed25519.js");

  // RFC 8032 Section 7.1 TEST 1 (empty message)
  const sk1 = hexToBytes("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60");
  const pk1 = getPublicKeySync(sk1);
  assert.equal(bytesToHex(pk1), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a");
  const sig1 = signEd25519Sync(new Uint8Array(0), sk1);
  assert.equal(
    bytesToHex(sig1),
    "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
  );
  assert.equal(verifyEd25519Sync(sig1, new Uint8Array(0), pk1), true);
  const badSig = new Uint8Array(sig1);
  badSig[0] ^= 0x01;
  assert.equal(verifyEd25519Sync(badSig, new Uint8Array(0), pk1), false);

  // did:key round-trip
  const did = didKeyFromPubkey(pk1);
  assert.ok(did.startsWith("did:key:z"));
  assert.equal(bytesToHex(pubkeyFromDid(did)), bytesToHex(pk1));
});

test("Auth providers, passwordless Ed25519 DID login, profile rename, 6-digit single-use pair code, and topology", async () => {
  const { bytesToBase64, generateEd25519Identity, signEd25519Sync } = await import("../ed25519.js");
  const hubs = new Map();
  const env = {
    SESSION_SECRET: "unit-test-hmac-secret-32bytes!",
    PUBLIC_ORIGIN: "https://ai.am000.dpdns.org",
    ALLOWED_ORIGINS: "https://secdogie.com,https://ai.am000.dpdns.org",
    // Intentionally omit GOOGLE_CLIENT_ID / GITHUB_CLIENT_ID to verify graceful unconfigured reporting
    USER_EDGE_HUB: {
      idFromName(name) {
        return name;
      },
      get(name) {
        if (!hubs.has(name)) hubs.set(name, makeMockHub());
        return hubs.get(name);
      },
    },
  };

  // 1. /api/auth/providers explicitly reports unconfigured OAuth + available passwordless methods
  const provResp = await worker.fetch(new Request("https://ai.am000.dpdns.org/api/auth/providers"), env);
  assert.equal(provResp.status, 200);
  const prov = await provResp.json();
  assert.equal(prov.providers.google.enabled, false);
  assert.equal(prov.providers.github.enabled, false);
  assert.equal(prov.providers.did.enabled, true);
  assert.equal(prov.providers.pair_code.enabled, true);

  // 2. Ed25519 DID challenge -> verify -> session cookie
  const id = generateEd25519Identity();
  const chResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/did/challenge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ did: id.did, node_id: "mac-studio" }),
    }),
    env,
  );
  assert.equal(chResp.status, 200);
  const ch = await chResp.json();
  assert.ok(ch.challenge && ch.challenge_token);

  const sig = signEd25519Sync(new TextEncoder().encode(ch.challenge), id.seed);
  const badVer = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/did/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        did: id.did,
        challenge: ch.challenge,
        challenge_token: ch.challenge_token,
        signature_b64: bytesToBase64(new Uint8Array(64)),
      }),
    }),
    env,
  );
  assert.equal(badVer.status, 401);

  const okVer = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/did/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        did: id.did,
        node_id: "mac-studio",
        name: "Larry",
        challenge: ch.challenge,
        challenge_token: ch.challenge_token,
        signature_b64: bytesToBase64(sig),
      }),
    }),
    env,
  );
  assert.equal(okVer.status, 200);
  const cookie = (okVer.headers.get("Set-Cookie") || "").split(";")[0];
  assert.ok(cookie.startsWith("sd_session="));
  const okBody = await okVer.json();
  assert.equal(okBody.authenticated, true);
  assert.equal(okBody.user.name, "Larry");

  // 3. Profile display name update via /api/auth/profile
  const renResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: cookie },
      body: JSON.stringify({ name: "小王" }),
    }),
    env,
  );
  assert.equal(renResp.status, 200);
  const renBody = await renResp.json();
  assert.equal(renBody.user.name, "小王");

  // 4. R6 fail-closed HTTP 400 on forbidden plaintext/api_key
  const r6Resp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/pair/issue", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: cookie },
      body: JSON.stringify({ node_id: "mac-studio", plaintext: "secret" }),
    }),
    env,
  );
  assert.equal(r6Resp.status, 400);

  // 5. Single-use 6-digit pairing code issue -> claim -> replay rejected
  const issResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/pair/issue", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: cookie },
      body: JSON.stringify({ node_id: "mac-studio", label: "Mac Studio" }),
    }),
    env,
  );
  assert.equal(issResp.status, 201);
  const iss = await issResp.json();
  assert.match(String(iss.code), /^\d{6}$/);

  const claimResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/pair/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: iss.code, name: "iPhone" }),
    }),
    env,
  );
  assert.equal(claimResp.status, 200);
  const claimed = await claimResp.json();
  assert.equal(claimed.authenticated, true);
  assert.equal(claimed.paired_node.node_id, "mac-studio");

  // Replay MUST be rejected
  const replay = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/auth/pair/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: iss.code }),
    }),
    env,
  );
  assert.ok(replay.status >= 400 && replay.status < 500);

  // 6. Heartbeat + /api/hub/topology
  await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/hub/nodes/heartbeat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: cookie },
      body: JSON.stringify({ node_id: "mac-studio", did: id.did, link_tier: "lan", latency_ms: 1.2 }),
    }),
    env,
  );
  const topoResp = await worker.fetch(
    new Request("https://ai.am000.dpdns.org/api/hub/topology", { headers: { Cookie: cookie } }),
    env,
  );
  assert.equal(topoResp.status, 200);
  const topo = await topoResp.json();
  assert.equal(topo.online_count, 1);
  assert.equal(topo.nodes[0].node_id, "mac-studio");
});

test("LocalBrowserBrain runs 16K sparse VSA, HippoRAG PPR, 30B CRC-16 anchor persistence, and sleep consolidation", async () => {
  const { readFileSync } = await import("node:fs");
  const { LocalBrowserBrain, VSA_ACTIVE_K, VSA_DIM, projectTextVSA16K } = await import("../worker-brain.js");

  const proj = projectTextVSA16K("tidal coral hippocampal memory anchor");
  assert.ok(proj.activeIndices.length > 0 && proj.activeIndices.length <= VSA_ACTIVE_K);
  assert.ok(Array.from(proj.activeIndices).every((i) => i >= 0 && i < VSA_DIM));

  const brain = new LocalBrowserBrain();
  await brain.init();
  await brain.processTurn("coral reef ecosystem stability", { locale: "en" });
  await brain.processTurn("reef tide rhythm lunar cycle", { locale: "en" });
  const slab1 = brain.exportSlabB64();
  assert.ok(slab1.count >= 2);
  assert.equal(slab1.bytes, slab1.count * 30);

  const sleep = await brain.runSyntheticSleep();
  assert.equal(sleep.ok, true);
  assert.ok(sleep.worldModelVer >= 2);
  assert.ok(sleep.anchorsTotal >= 3);

  // Workers Static Assets & PWA files exist and protect server code
  const wrangler = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8");
  assert.ok(wrangler.includes("run_worker_first"));
  assert.ok(wrangler.includes("/api/*"));
  const ignore = readFileSync(new URL("../.assetsignore", import.meta.url), "utf8");
  assert.ok(ignore.includes("worker.js"));
  assert.ok(ignore.includes("wrangler.toml"));
  const manifest = JSON.parse(readFileSync(new URL("../manifest.json", import.meta.url), "utf8"));
  assert.equal(manifest.display, "standalone");
});

test("WebGL2 Liquid Glass compositor: valid GLSL ES 3.00 Snell shaders, gating, safe fallback & iOS safe-area markup", async () => {
  const { readFileSync } = await import("node:fs");
  const {
    BACKDROP_VERT_SRC,
    BACKDROP_FRAG_SRC,
    GLASS_VERT_SRC,
    GLASS_FRAG_SRC,
    LiquidGlassCompositor,
    initLiquidGlassCompositor,
    shouldEnableWebGL2Glass,
    validateGLSLSource,
  } = await import("../liquid_glass_gl.js");

  // 1. Validate GLSL ES 3.00 vertex & fragment sources (version header, entry point, balanced delimiters)
  for (const [name, src, stage] of [
    ["BACKDROP_VERT_SRC", BACKDROP_VERT_SRC, "vertex"],
    ["BACKDROP_FRAG_SRC", BACKDROP_FRAG_SRC, "fragment"],
    ["GLASS_VERT_SRC", GLASS_VERT_SRC, "vertex"],
    ["GLASS_FRAG_SRC", GLASS_FRAG_SRC, "fragment"],
  ]) {
    const res = validateGLSLSource(src, stage);
    assert.equal(res.valid, true, `${name} failed validation: ${res.errors.join("; ")}`);
    assert.ok(src.startsWith("#version 300 es"), `${name} must start with #version 300 es`);
  }

  // Negative validator check catches unbalanced braces
  assert.equal(validateGLSLSource("#version 300 es\nvoid main() { gl_Position = vec4(0.0);", "vertex").valid, false);

  // 2. Verify physical Snell lensing, asymmetric rounded-box SDF, RGB chromatic dispersion, Fresnel rim & uBackdrop
  assert.ok(GLASS_FRAG_SRC.includes("sdRoundedBox"), "Missing sdRoundedBox SDF");
  assert.ok(GLASS_FRAG_SRC.includes("refract("), "Missing physical Snell refract()");
  assert.ok(GLASS_FRAG_SRC.includes("uBackdrop"), "Missing uBackdrop sampler");
  assert.ok(GLASS_FRAG_SRC.includes("fresnel"), "Missing Schlick Fresnel rim");
  assert.ok(
    GLASS_FRAG_SRC.includes("uvR") && GLASS_FRAG_SRC.includes("uvG") && GLASS_FRAG_SRC.includes("uvB"),
    "Missing separate R/G/B chromatic aberration sampling",
  );
  assert.ok(BACKDROP_FRAG_SRC.includes("uCaveLight") && BACKDROP_FRAG_SRC.includes("uFrameDark"));

  // 3. Ensure single-file bundler safety on liquid_glass_gl.js (purity scan runs above)
  const glSrc = readFileSync(new URL("../liquid_glass_gl.js", import.meta.url), "utf8");
  assert.equal(glSrc.includes("import.meta.url"), false, "Avoid import.meta.url for single-file bundle friendliness");

  // 4. shouldEnableWebGL2Glass returns false when WebGL2 is missing or prefers-reduced-motion matches
  assert.equal(shouldEnableWebGL2Glass(), false);
  assert.equal(shouldEnableWebGL2Glass({ hasWebGL2: false }), false);
  assert.equal(shouldEnableWebGL2Glass({ hasWebGL2: true, reducedMotion: true }), false);
  assert.equal(
    shouldEnableWebGL2Glass({
      window: {
        WebGL2RenderingContext: function MockWebGL2() {},
        matchMedia: (q) => ({ matches: q.includes("prefers-reduced-motion") }),
      },
      document: { createElement: () => ({ getContext: () => ({}) }) },
    }),
    false,
  );
  assert.equal(
    shouldEnableWebGL2Glass({
      window: {
        WebGL2RenderingContext: function MockWebGL2() {},
        matchMedia: () => ({ matches: false }),
      },
      document: { createElement: () => ({ getContext: () => null }) },
    }),
    false,
  );
  assert.equal(
    shouldEnableWebGL2Glass({
      window: {
        WebGL2RenderingContext: function MockWebGL2() {},
        matchMedia: () => ({ matches: false }),
      },
      document: { createElement: () => ({ getContext: () => ({}) }) },
    }),
    true,
  );

  // 5. initLiquidGlassCompositor falls back gracefully in mock non-WebGL2 environment without throwing
  const classSet = new Set(["lg-webgl-active"]);
  const mockCanvas = {
    id: "",
    className: "",
    attrs: {},
    setAttribute(k, v) {
      this.attrs[k] = v;
    },
    getContext() {
      return null;
    },
    addEventListener() {},
    removeEventListener() {},
  };
  const mockDoc = {
    documentElement: {
      dataset: { theme: "dark" },
      classList: {
        add: (...c) => c.forEach((x) => classSet.add(x)),
        remove: (...c) => c.forEach((x) => classSet.delete(x)),
        contains: (c) => classSet.has(c),
      },
    },
    body: {
      firstChild: null,
      insertBefore(node) {
        this.firstChild = node;
      },
    },
    getElementById: () => null,
    createElement: () => mockCanvas,
    querySelectorAll: () => [],
  };
  const mockWin = {
    WebGL2RenderingContext: function MockWebGL2() {},
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  };

  assert.equal(typeof LiquidGlassCompositor, "function");
  const handle = initLiquidGlassCompositor({ window: mockWin, document: mockDoc });
  assert.equal(handle.active, false);
  assert.equal(handle.mode, "css-fallback");
  assert.equal(handle.fallbackReason, "no-webgl2");
  assert.equal(handle.shadersCompiled, false);
  assert.equal(handle.rectCount, 0);
  assert.equal(classSet.has("lg-webgl-active"), false);
  assert.equal(mockWin.__secdogieGlass, handle);
  handle.setTheme("light");
  assert.equal(handle.forceSync(), 0);
  handle.destroy();

  // Reduced-motion mock reports fallbackReason === "reduced-motion"
  const rmWin = {
    WebGL2RenderingContext: function MockWebGL2() {},
    matchMedia: (q) => ({ matches: q.includes("prefers-reduced-motion"), addEventListener() {}, removeEventListener() {} }),
  };
  const rmHandle = initLiquidGlassCompositor({ window: rmWin, document: mockDoc });
  assert.equal(rmHandle.active, false);
  assert.equal(rmHandle.fallbackReason, "reduced-motion");
  rmHandle.destroy();

  // 6. index.html viewport-fit=cover & restrained Pro Liquid Glass (ONLY bottom composer pill!) + sw.js precache check
  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.ok(html.includes("viewport-fit=cover"), "Missing viewport-fit=cover in index.html");
  assert.ok(html.includes('data-liquid-glass="pill"'), "Missing pill data-liquid-glass on bottom composer capsule");
  const lgCount = (html.match(/data-liquid-glass=/g) || []).length;
  assert.equal(lgCount, 1, `Restrained liquid glass principle violated: expected 1 static surface (bottom pill), found ${lgCount}`);
  const sw = readFileSync(new URL("../sw.js", import.meta.url), "utf8");
  assert.ok(sw.includes("rufa-v1.1.0-sdmem"), "Missing updated sw.js CACHE_NAME");
  assert.ok(sw.includes("./liquid_glass_gl.js"), "Missing ./liquid_glass_gl.js in sw.js PRECACHE_URLS");
  assert.ok(sw.includes("./sdmem-v2.js"), "Missing ./sdmem-v2.js in sw.js PRECACHE_URLS");
  assert.ok(sw.includes("./assets/genesis-core.sdmem"), "Missing ./assets/genesis-core.sdmem in sw.js PRECACHE_URLS");
});


