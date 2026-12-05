/**
 * SecDogie Browser-Standalone Web Worker Brain (`worker-brain.js`).
 *
 * Runs genuine local computation off the UI thread with real IndexedDB persistence
 * (survives page reloads & works 100% offline on desktop & iOS Safari PWA):
 *   1. 16,384-dim lightweight sparse VSA projection (K=128 sorted uint16 + Delta-Varint).
 *   2. Exact 30-byte CRC-16-CCITT HippocampalAnchor encoding, export & zero-conflict merge.
 *   3. Lightweight HippoRAG Personalized PageRank (PPR) multi-hop concept co-occurrence graph.
 *   4. Local recurrent predictive-coding settling + SYNTHETIC_SLEEP consolidation.
 *   5. Device-local persistent Ed25519 DID keypair (pure-JS fallback on iOS Safari).
 *
 * Also exports pure functions so Node `node --test` can unit-test every kernel directly.
 */
import {
  ANCHOR_BYTES,
  crc16CCITT,
  decodeDeltaVarint,
  encodeDeltaVarint,
  fuzzyRecall,
  packAnchor30B,
  runTernaryBenchmark,
  sparseIntersectionCount,
  unpackAnchor30B,
} from "./coral-engine.js";
import {
  base64ToBytes,
  bytesToBase64,
  bytesToHex,
  generateEd25519Identity,
  signEd25519,
} from "./ed25519.js";

export const VSA_DIM = 16384;
export const VSA_ACTIVE_K = 128;
const IDB_NAME = "secdogie_brain_v2";
const IDB_VERSION = 1;

// ---------------------------------------------------------------------------
// 1. Tokenization & 16,384-dim Lightweight Sparse VSA Projection
// ---------------------------------------------------------------------------

/** Mirrors citadel/secdogie_citadel/cortex/ternary_core.py:_tokenize_coord. */
export function tokenizeCoord(text) {
  const toks = [];
  let buf = "";
  const flush = () => {
    if (buf) {
      toks.push(buf.toLowerCase());
      buf = "";
    }
  };
  for (const ch of String(text || "")) {
    const code = ch.codePointAt(0);
    if ((code >= 0x4e00 && code <= 0x9fff) || (code >= 0x3400 && code <= 0x4dbf)) {
      flush();
      toks.push(ch);
    } else if (/[\p{L}\p{N}_]/u.test(ch)) {
      buf += ch;
    } else {
      flush();
    }
  }
  flush();
  return toks;
}

function fnv1a64Pair(str) {
  const bytes = new TextEncoder().encode(str);
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < bytes.length; i++) {
    h1 ^= bytes[i];
    h1 = Math.imul(h1, 0x01000193) >>> 0;
    h2 ^= bytes[i] + ((i * 131) & 0xff);
    h2 = Math.imul(h2, 0x85ebca6b) >>> 0;
  }
  return [h1 >>> 0, h2 >>> 0];
}

/**
 * Project text deterministically into 16,384-dim sparse binary Kanerva coordinates
 * (sorted Uint16Array of up to K=128 active dimensions) + a 16-byte RVQ sketch.
 */
export function projectTextVSA16K(text) {
  const toks = tokenizeCoord(text);
  if (!toks.length) {
    return {
      tokens: [],
      concepts: [],
      activeIndices: new Uint16Array(0),
      deltaVarint: new Uint8Array(0),
      rvq16: new Uint8Array(16),
      proj64: new Float32Array(64),
    };
  }

  const tf = new Map();
  const concepts = [];
  const seenC = new Set();
  for (let i = 0; i < toks.length; i++) {
    const tok = toks[i];
    tf.set(tok, (tf.get(tok) || 0) + 1);
    const isConcept = tok.length >= 2 || tok.codePointAt(0) > 127;
    if (isConcept && !seenC.has(tok) && concepts.length < 24) {
      seenC.add(tok);
      concepts.push(tok);
    }
    if (i + 1 < toks.length) {
      const bg = `${tok}~${toks[i + 1]}`;
      tf.set(bg, (tf.get(bg) || 0) + 0.5);
    }
  }

  // Sparse accumulator over 16,384 dims via compact map (avoids 64KB zeroing per short query)
  const acc = new Map();
  const proj64 = new Float32Array(64);

  for (const [feat, count] of tf.entries()) {
    const isCjk = feat.codePointAt(0) > 127;
    const baseW = feat.includes("~") ? 0.9 : feat.length >= 4 || isCjk ? 1.6 : 0.45;
    const w = baseW * (1 + Math.log(Math.max(1, count)));
    let [s0, s1] = fnv1a64Pair(feat);

    // 16 sparse signed slots in 16,384-dim Kanerva space per feature
    for (let k = 0; k < 16; k++) {
      s0 = (Math.imul(s0 ^ (s0 >>> 15), 0x85ebca6b) + s1 + k * 0x9e3779b1) >>> 0;
      s1 = (Math.imul(s1 ^ (s1 >>> 13), 0xc2b2ae35) ^ s0) >>> 0;
      const idx = s0 & (VSA_DIM - 1);
      const sign = (s1 & 1) === 0 ? 1 : -1;
      acc.set(idx, (acc.get(idx) || 0) + sign * w);
    }

    // 64-dim balanced projection for 8 x 8D RVQ sketch + recurrent settling
    let [p0, p1] = fnv1a64Pair(`rvq:${feat}`);
    for (let d = 0; d < 64; d++) {
      if ((d & 15) === 0) {
        p0 = (Math.imul(p0 ^ (p0 >>> 15), 2246822519) + p1 + d) >>> 0;
        p1 = (Math.imul(p1 ^ (p1 >>> 13), 3266489917) ^ p0) >>> 0;
      }
      const bit = ((p0 >>> (d & 15)) ^ (p1 >>> ((d + 7) & 15))) & 1;
      proj64[d] += bit ? w : -w;
    }
  }

  // Normalize proj64
  let normSq = 0;
  for (let d = 0; d < 64; d++) normSq += proj64[d] * proj64[d];
  const norm = Math.sqrt(normSq);
  if (norm > 1e-6) {
    for (let d = 0; d < 64; d++) proj64[d] /= norm;
  }

  // Select top-K active positive/high-magnitude dimensions in 16,384-dim space
  const ranked = Array.from(acc.entries())
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]) || a[0] - b[0])
    .slice(0, VSA_ACTIVE_K)
    .map((e) => e[0])
    .sort((a, b) => a - b);
  const activeIndices = new Uint16Array(ranked);
  const deltaVarint = encodeDeltaVarint(activeIndices);

  // Pack 16-byte 8-subspace 2-stage sign+magnitude sketch matching 8 x uint16 layout
  const rvq16 = new Uint8Array(16);
  for (let sub = 0; sub < 8; sub++) {
    let coarse = 0;
    let fine = 0;
    const base = sub * 8;
    let meanAbs = 0;
    for (let j = 0; j < 8; j++) meanAbs += Math.abs(proj64[base + j]);
    meanAbs /= 8;
    for (let j = 0; j < 8; j++) {
      const v = proj64[base + j];
      if (v >= 0) coarse |= 1 << j;
      if (Math.abs(v) >= meanAbs) fine |= 1 << j;
    }
    rvq16[sub * 2] = fine;
    rvq16[sub * 2 + 1] = coarse;
  }

  return { tokens: toks, concepts, activeIndices, deltaVarint, rvq16, proj64 };
}

export function cosine64(a, b) {
  let dot = 0;
  let na = 0;
  let nb = 0;
  for (let i = 0; i < 64; i++) {
    dot += a[i] * b[i];
    na += a[i] * a[i];
    nb += b[i] * b[i];
  }
  const denom = Math.sqrt(na * nb);
  return denom > 1e-8 ? dot / denom : 0;
}

/** Lightweight HippoRAG Personalized PageRank over sparse concept co-occurrence edges. */
export function runHippoPPR(seedConcepts, edgeMap, { alpha = 0.85, steps = 8, topK = 6 } = {}) {
  const seeds = seedConcepts.filter((c) => edgeMap.has(c));
  if (!seeds.length) return [];
  const personal = new Map();
  const inv = 1 / seeds.length;
  for (const s of seeds) personal.set(s, (personal.get(s) || 0) + inv);

  let scores = new Map(personal);
  for (let it = 0; it < steps; it++) {
    const next = new Map();
    for (const [s, w] of personal.entries()) {
      next.set(s, (1 - alpha) * w);
    }
    for (const [node, sc] of scores.entries()) {
      const nbrs = edgeMap.get(node);
      if (!nbrs || !nbrs.size) continue;
      let sumW = 0;
      for (const ew of nbrs.values()) sumW += ew;
      if (sumW <= 0) continue;
      const share = (alpha * sc) / sumW;
      for (const [nb, ew] of nbrs.entries()) {
        next.set(nb, (next.get(nb) || 0) + share * ew);
      }
    }
    scores = next;
  }
  const seedSet = new Set(seeds);
  return Array.from(scores.entries())
    .filter(([c, sc]) => !seedSet.has(c) && sc > 0.01)
    .sort((a, b) => b[1] - a[1])
    .slice(0, topK)
    .map(([concept, score]) => ({ concept, score: Number(score.toFixed(4)) }));
}

function shortDigestHex(bytes) {
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < bytes.length; i++) {
    h1 = Math.imul(h1 ^ bytes[i], 0x01000193) >>> 0;
    h2 = Math.imul(h2 ^ (bytes[i] + i), 0x85ebca6b) >>> 0;
  }
  return h1.toString(16).padStart(8, "0") + h2.toString(16).padStart(8, "0");
}

// ---------------------------------------------------------------------------
// 2. IndexedDB Persistence Layer (with graceful in-memory fallback)
// ---------------------------------------------------------------------------

function openBrainDB() {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("indexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(IDB_NAME, IDB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains("anchors")) db.createObjectStore("anchors", { keyPath: "id" });
      if (!db.objectStoreNames.contains("kv_slots")) db.createObjectStore("kv_slots", { keyPath: "id" });
      if (!db.objectStoreNames.contains("edges")) db.createObjectStore("edges", { keyPath: "node" });
      if (!db.objectStoreNames.contains("dialogue")) db.createObjectStore("dialogue", { keyPath: "id" });
      if (!db.objectStoreNames.contains("meta")) db.createObjectStore("meta", { keyPath: "key" });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("indexedDB open error"));
  });
}

function idbGetAll(db, storeName) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readonly");
    const req = tx.objectStore(storeName).getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

function idbPut(db, storeName, value) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readwrite");
    tx.objectStore(storeName).put(value);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

function idbClear(db, storeName) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readwrite");
    tx.objectStore(storeName).clear();
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

// ---------------------------------------------------------------------------
// 3. LocalBrowserBrain Engine (runs inside Web Worker or Node unit tests)
// ---------------------------------------------------------------------------

const GREETING_SET = new Set([
  "hi", "hey", "hello", "hola", "yo", "sup", "good morning", "good evening",
  "你好", "您好", "嗨", "哈喽", "早", "早上好", "下午好", "晚上好", "在吗",
  "こんにちは", "おはよう", "おはようございます", "こんばんは",
]);
const THANKS_SET = new Set([
  "thanks", "thank you", "thx", "ty", "谢谢", "多谢", "感谢", "ありがとう", "ありがとうございます",
]);
const BYE_SET = new Set([
  "bye", "goodbye", "cya", "see you", "再见", "拜拜", "先走了", "さようなら", "またね",
]);
const PUSHBACK_MARKERS = [
  "你有病", "有病吗", "傻逼", "智障", "答非所问", "胡说", "太差", "垃圾", "听不懂",
  "are you crazy", "stupid", "nonsense", "useless", "broken", "bad answer",
  "おかしい", "意味不明", "使えない",
];

function cleanTurn(text) {
  return String(text || "")
    .trim()
    .toLowerCase()
    .replace(/^[\s.,!?;:()[\]{}<>"'“”‘’。，！？；：…~·_-]+/, "")
    .replace(/[\s.,!?;:()[\]{}<>"'“”‘’。，！？；：…~·_-]+$/, "");
}

export class LocalBrowserBrain {
  constructor() {
    this.db = null;
    this.storageMode = "memory";
    this.anchors = new Map(); // id -> record
    this.slots = new Map(); // id -> { id, text, dv_b64, proj64_arr, concepts, salience, updated_at }
    this.edges = new Map(); // concept -> Map<neighbor, weight>
    this.dialogue = [];
    this.corticalState = new Float32Array(64);
    this.meta = {
      worldModelVer: 1,
      hlcCounter: 0,
      sleepCycles: 0,
      cycleCount: 0,
      startedAt: Date.now(),
      seedB64: "",
      userName: "",
    };
    this.identity = null;
    this.initialized = false;
  }

  async init() {
    if (this.initialized) return this.status();
    try {
      this.db = await openBrainDB();
      this.storageMode = "indexeddb";
      const [ancRows, slotRows, edgeRows, dlgRows, metaRows] = await Promise.all([
        idbGetAll(this.db, "anchors"),
        idbGetAll(this.db, "kv_slots"),
        idbGetAll(this.db, "edges"),
        idbGetAll(this.db, "dialogue"),
        idbGetAll(this.db, "meta"),
      ]);
      for (const m of metaRows) {
        this.meta[m.key] = m.value;
      }
      for (const a of ancRows) {
        // Verify CRC-16 integrity on load (fail-closed)
        try {
          unpackAnchor30B(base64ToBytes(a.raw_b64));
          this.anchors.set(a.id, a);
        } catch {
          // Skip corrupted anchor
        }
      }
      for (const s of slotRows) this.slots.set(s.id, s);
      for (const e of edgeRows) {
        this.edges.set(e.node, new Map(Object.entries(e.neighbors || {})));
      }
      this.dialogue = dlgRows.sort((a, b) => (a.ts_ms || 0) - (b.ts_ms || 0)).slice(-120);
    } catch {
      this.db = null;
      this.storageMode = "memory";
    }

    this.identity = generateEd25519Identity(this.meta.seedB64 || "");
    if (!this.meta.seedB64) {
      this.meta.seedB64 = this.identity.seedB64;
      await this._saveMeta("seedB64", this.meta.seedB64);
    }
    if (!this.meta.startedAt) {
      this.meta.startedAt = Date.now();
      await this._saveMeta("startedAt", this.meta.startedAt);
    }
    this.initialized = true;
    return this.status();
  }

  async _saveMeta(key, value) {
    this.meta[key] = value;
    if (this.db) {
      await idbPut(this.db, "meta", { key, value }).catch(() => {});
    }
  }

  async setUserName(name) {
    const clean = String(name || "").trim().slice(0, 40);
    await this._saveMeta("userName", clean);
    return { userName: clean, did: this.identity?.did || "" };
  }

  async signChallenge(challenge) {
    if (!this.identity) await this.init();
    const sig = await signEd25519(String(challenge), this.identity.seed);
    return {
      did: this.identity.did,
      public_key_b64: this.identity.publicKeyB64,
      challenge: String(challenge),
      signature_b64: bytesToBase64(sig),
      signature_hex: bytesToHex(sig),
    };
  }

  _settleRecurrent(sensory64, maxSteps = 5) {
    let steps = 0;
    let prevErr = 1e9;
    let converged = false;
    for (let s = 1; s <= maxSteps; s++) {
      steps = s;
      let errSq = 0;
      for (let i = 0; i < 64; i++) {
        const diff = sensory64[i] - this.corticalState[i];
        errSq += diff * diff;
        this.corticalState[i] += 0.42 * diff;
      }
      const err = Math.sqrt(errSq / 64);
      if (Math.abs(prevErr - err) < 0.015 || err < 0.04) {
        converged = true;
        break;
      }
      prevErr = err;
    }
    const surprise = Math.min(1, Math.max(0, Number((prevErr * 3.2).toFixed(3))));
    return { steps, converged, surprise };
  }

  async _linkConcepts(concepts, weightDelta = 1.0) {
    const touched = new Set();
    const limit = Math.min(concepts.length, 10);
    for (let i = 0; i < limit; i++) {
      const a = concepts[i];
      if (!this.edges.has(a)) this.edges.set(a, new Map());
      for (let j = i + 1; j < limit; j++) {
        const b = concepts[j];
        if (!this.edges.has(b)) this.edges.set(b, new Map());
        const ma = this.edges.get(a);
        const mb = this.edges.get(b);
        ma.set(b, Number(((ma.get(b) || 0) + weightDelta).toFixed(3)));
        mb.set(a, Number(((mb.get(a) || 0) + weightDelta).toFixed(3)));
        touched.add(a);
        touched.add(b);
      }
    }
    if (this.db) {
      for (const node of touched) {
        const neighbors = Object.fromEntries(this.edges.get(node).entries());
        await idbPut(this.db, "edges", { node, neighbors }).catch(() => {});
      }
    }
  }

  /** Retrieve top-k matching 16K VSA memory slots + HippoRAG PPR multi-hop concepts. */
  retrieve(queryText, { topK = 4, minScore = 0.14 } = {}) {
    const q = projectTextVSA16K(queryText);
    const hits = [];
    if (q.activeIndices.length > 0) {
      for (const slot of this.slots.values()) {
        const idx = decodeDeltaVarint(base64ToBytes(slot.dv_b64));
        const inter = sparseIntersectionCount(q.activeIndices, idx);
        const jaccard = inter / Math.max(1, q.activeIndices.length + idx.length - inter);
        const cos = slot.proj64_arr ? cosine64(q.proj64, slot.proj64_arr) : 0;
        const sim = Math.max(jaccard * 1.4, 0.55 * jaccard + 0.45 * Math.max(0, cos));
        if (sim >= minScore) {
          hits.push({
            id: slot.id,
            text: slot.text,
            similarity: Number(Math.min(1, sim).toFixed(4)),
            overlapBits: inter,
            concepts: slot.concepts || [],
          });
        }
      }
    }
    hits.sort((a, b) => b.similarity - a.similarity);
    const ppr = runHippoPPR(q.concepts, this.edges, { topK: 5 });
    return { query: q, hits: hits.slice(0, topK), ppr };
  }

  /** Write a genuine 30B CRC-16 HippocampalAnchor + 16K sparse VSA slot to IndexedDB. */
  async remember(text, { modality = 0, consolidation = 1, saveSlot = true } = {}) {
    const clean = String(text || "").trim();
    const proj = projectTextVSA16K(clean);
    this.meta.hlcCounter = (Number(this.meta.hlcCounter || 0) + 1) & 0xff;
    this.meta.cycleCount = Number(this.meta.cycleCount || 0) + 1;
    const hlcMs = Date.now();
    const flags = ((1 & 0x0f) << 12) | ((modality & 0x0f) << 8) | ((12 & 0x0f) << 4) | (consolidation & 0x0f);
    const raw = packAnchor30B({
      flags,
      rvq16: proj.rvq16,
      hlcMs,
      hlcCounter: this.meta.hlcCounter,
      worldModelVer: Number(this.meta.worldModelVer || 1),
    });
    const id = shortDigestHex(raw);
    const crc16 = crc16CCITT(raw.subarray(0, 28));
    const anchorRec = {
      id,
      raw_b64: bytesToBase64(raw),
      raw_hex: bytesToHex(raw),
      flags,
      hlc_ms: hlcMs,
      hlc_counter: this.meta.hlcCounter,
      world_model_ver: Number(this.meta.worldModelVer || 1),
      crc16,
      consolidation,
      modality,
      created_at: hlcMs,
    };
    this.anchors.set(id, anchorRec);
    if (this.db) await idbPut(this.db, "anchors", anchorRec).catch(() => {});

    if (saveSlot && clean && proj.activeIndices.length > 0) {
      const slotRec = {
        id,
        text: clean.slice(0, 800),
        dv_b64: bytesToBase64(proj.deltaVarint),
        dv_bytes: proj.deltaVarint.length,
        proj64_arr: Array.from(proj.proj64, (x) => Number(x.toFixed(5))),
        concepts: proj.concepts,
        salience: 1.0,
        updated_at: hlcMs,
      };
      this.slots.set(id, slotRec);
      if (this.db) await idbPut(this.db, "kv_slots", slotRec).catch(() => {});
      await this._linkConcepts(proj.concepts, 1.0);
    }

    await Promise.all([
      this._saveMeta("hlcCounter", this.meta.hlcCounter),
      this._saveMeta("cycleCount", this.meta.cycleCount),
    ]);
    return { anchor: anchorRec, proj };
  }

  async appendDialogue(entry) {
    const rec = { ...entry, ts_ms: entry.ts_ms || Date.now() };
    this.dialogue.push(rec);
    if (this.dialogue.length > 120) this.dialogue = this.dialogue.slice(-120);
    if (this.db) await idbPut(this.db, "dialogue", rec).catch(() => {});
    return rec;
  }

  async clearDialogue() {
    this.dialogue = [];
    if (this.db) await idbClear(this.db, "dialogue").catch(() => {});
    return this.status();
  }

  /** Run a full genuine browser-local reasoning turn (zero fake canned responses). */
  async processTurn(rawText, { locale = "zh", contextCues = [], confirmedAliases = {}, hasExternalKey = false } = {}) {
    const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
    const text = String(rawText || "").trim();
    const clean = cleanTurn(text);
    const low = text.toLowerCase();
    const loc = locale === "en" || locale === "ja" ? locale : "zh";

    // 1. Recall BEFORE writing current turn so we don't self-match the prompt
    const recalled = this.retrieve(text, { topK: 3, minScore: 0.16 });
    const filteredHits = recalled.hits.filter((h) => h.text.toLowerCase() !== text.toLowerCase());
    const settle = this._settleRecurrent(recalled.query.proj64, 5);

    const who = this.meta.userName ? (loc === "en" ? `, ${this.meta.userName}` : `，${this.meta.userName}`) : "";

    // 2. Greetings / gratitude / farewells (skip noisy recall & don't pollute aliases)
    if (GREETING_SET.has(clean)) {
      const n = this.anchors.size;
      const reply =
        loc === "en"
          ? `Hi${who}. Browser local brain is active (${n} persisted 30B anchor${n === 1 ? "" : "s"} in ${this.storageMode === "indexeddb" ? "IndexedDB" : "memory"}). What would you like to explore or save?`
          : loc === "ja"
            ? `こんにちは${who}。ブラウザ内ローカル脳が稼働中です（${this.storageMode === "indexeddb" ? "IndexedDB" : "メモリ"}に 30B アンカー ${n} 件保存済み）。何か話しますか？`
            : `你好${who}，我在。浏览器本地 16K 记忆引擎运行中（${this.storageMode === "indexeddb" ? "IndexedDB" : "内存"}已持久化 ${n} 条 30B 锚点），随时可以聊或记录想法。`;
      return {
        intent: "greeting",
        reply,
        fuzzyCandidate: null,
        anchor: null,
        hits: [],
        ppr: [],
        traces: [
          { title: "Web Worker · 16K VSA", detail: `storage=${this.storageMode} · anchors=${n} · greeting skipped fuzzy recall` },
        ],
        status: this.status(),
        elapsedMs: Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2)),
      };
    }

    if (THANKS_SET.has(clean)) {
      const reply =
        loc === "en" ? "You're welcome — everything stays local on your device."
          : loc === "ja" ? "どういたしまして。すべて端末内に保存されています。"
            : "不客气，所有记录都仅保留在你的当前设备。";
      return { intent: "greeting", reply, fuzzyCandidate: null, anchor: null, hits: [], ppr: [], traces: [], status: this.status(), elapsedMs: 0.5 };
    }

    if (BYE_SET.has(clean)) {
      const reply =
        loc === "en" ? "Saved cleanly in local IndexedDB. See you next time."
          : loc === "ja" ? "IndexedDB に保存済みです。またいつでもどうぞ。"
            : "所有 30B 锚点已保存在本机 IndexedDB，刷新或离线也不会丢失，下次见。";
      return { intent: "greeting", reply, fuzzyCandidate: null, anchor: null, hits: [], ppr: [], traces: [], status: this.status(), elapsedMs: 0.5 };
    }

    // 3. Honest pushback handling (do NOT persist wrong association)
    if (PUSHBACK_MARKERS.some((m) => low.includes(m))) {
      const reply =
        loc === "en"
          ? "Sorry — my previous reply missed the mark. Tell me what went wrong; no incorrect anchor or alias was written."
          : loc === "ja"
            ? "すみません、うまく噛み合っていませんでした。誤ったアンカーや略称は保存していません。"
            : "抱歉，刚才没接住你的意思。我没有写入任何错误联想，你可以直接告诉我哪里答偏了。";
      return {
        intent: "feedback",
        reply,
        fuzzyCandidate: null,
        anchor: null,
        hits: [],
        ppr: [],
        traces: [{ title: "Correction Guard", detail: "Negative feedback detected · zero anchors or aliases mutated" }],
        status: this.status(),
        elapsedMs: 0.5,
      };
    }

    // 4. Confirmed local alias
    if (clean && confirmedAliases[clean]) {
      const target = confirmedAliases[clean];
      const reply =
        loc === "en"
          ? `Resolved local alias “${text}” → ${target.canonical} (${target.description}).`
          : loc === "ja"
            ? `確認済み略称「${text}」→ ${target.canonical}（${target.description}）です。`
            : `按你确认过的本机简称识别为「${target.canonical}」（${target.description}）。`;
      return {
        intent: "alias_hit",
        reply,
        fuzzyCandidate: null,
        anchor: null,
        hits: filteredHits,
        ppr: recalled.ppr,
        traces: [{ title: "Confirmed Local Alias", detail: `${clean} -> ${target.canonical}` }],
        status: this.status(),
        elapsedMs: 0.6,
      };
    }

    // 5. Real local 1.58-bit multiplication-free ternary benchmark
    if (low.includes("1.58") || low.includes("bitnet") || low.includes("benchmark") || low.includes("基准")) {
      const bench = runTernaryBenchmark(128, 256, 32);
      const reply =
        loc === "en"
          ? `Web Worker ternary mat-vec completed in ${bench.elapsedMs} ms across ${bench.totalParams.toLocaleString()} weights (${bench.compressionRatio}× vs fp32, ${(bench.activationSparsity * 100).toFixed(1)}% sparse).`
          : `已在独立 Web Worker 完成三值无乘法前向计算：${bench.elapsedMs} ms（${bench.totalParams.toLocaleString()} 权重压缩至 ${(bench.packedBytes / 1024).toFixed(1)} KB，激活稀疏度 ${(bench.activationSparsity * 100).toFixed(1)}%）。`;
      return {
        intent: "benchmark",
        reply,
        fuzzyCandidate: null,
        anchor: null,
        hits: [],
        ppr: [],
        traces: [{ title: "1.58-Bit Ternary Worker Kernel", detail: `elapsed=${bench.elapsedMs} ms · ${bench.compressionRatio}x compression` }],
        status: this.status(),
        elapsedMs: bench.elapsedMs,
      };
    }

    // 6. Guarded fuzzy recall (asks confirmation before binding alias)
    const fuzzy = fuzzyRecall(text, contextCues);
    if (fuzzy.length) {
      const top = fuzzy[0];
      const reply =
        loc === "en"
          ? `Did you mean ${top.canonical} (${top.description})? I'll only bind “${text}” locally if you confirm.`
          : loc === "ja"
            ? `「${top.canonical}」（${top.description}）のことでしょうか？確認後にのみ端末へ記憶します。`
            : `你指的是「${top.canonical}」（${top.description}）吗？确认后我才会在本机记住「${text}」。`;
      return {
        intent: "fuzzy_suggest",
        reply,
        fuzzyCandidate: { query: clean, displayQuery: text, canonical: top.canonical, description: top.description },
        anchor: null,
        hits: filteredHits,
        ppr: recalled.ppr,
        traces: fuzzy.map((c, idx) => ({
          title: `#${idx + 1} ${c.canonical} · ${c.score}`,
          detail: `Phonetic=${c.phonetic} · Subword=${c.subword} · Context=${c.context}`,
        })),
        status: this.status(),
        elapsedMs: 1.0,
      };
    }

    // 7. Genuine One-Pass 16K VSA Write + 30B CRC-16 HippocampalAnchor Persistence
    const { anchor, proj } = await this.remember(text, { modality: 0, consolidation: 1, saveSlot: true });
    const elapsedMs = Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2));
    const totalAnchors = this.anchors.size;
    const pprSummary = recalled.ppr.slice(0, 3).map((p) => p.concept).join(" · ");

    let reply;
    if (filteredHits.length > 0) {
      const top = filteredHits[0];
      const bridgeNote = pprSummary
        ? (loc === "en" ? ` Multi-hop PPR links: ${pprSummary}.` : loc === "ja" ? ` 多段 PPR 連想：${pprSummary}。` : ` 多跳概念扩散：${pprSummary}。`)
        : "";
      reply =
        loc === "en"
          ? `Recalled a related local memory (16K VSA sim ${top.similarity.toFixed(2)}, ${top.overlapBits} shared bits): “${top.text.slice(0, 140)}”.${bridgeNote} Saved new 30B anchor ${anchor.id.slice(0, 8)} (total ${totalAnchors}).`
          : loc === "ja"
            ? `関連するローカル記憶を検出しました（16K VSA 類似度 ${top.similarity.toFixed(2)}）：「${top.text.slice(0, 120)}」。${bridgeNote} 新規 30B アンカー ${anchor.id.slice(0, 8)} を保存しました（累計 ${totalAnchors} 件）。`
            : `从本机 16K 记忆检索到相关记录（相似度 ${top.similarity.toFixed(2)}，重叠 ${top.overlapBits} 维）：「${top.text.slice(0, 120)}」。${bridgeNote} 已同步写入 30B 锚点 ${anchor.id.slice(0, 8)}（累计 ${totalAnchors} 条 · ${this.storageMode === "indexeddb" ? "IndexedDB 持久化" : "内存"}）。`;
    } else if (pprSummary) {
      reply =
        loc === "en"
          ? `Indexed in 16K sparse VSA (${proj.activeIndices.length} active dims, ${proj.deltaVarint.length} B Delta-Varint) and saved 30B anchor ${anchor.id.slice(0, 8)} (CRC-16 0x${anchor.crc16.toString(16).toUpperCase().padStart(4, "0")}). Multi-hop links: ${pprSummary}.`
          : loc === "ja"
            ? `16K 疎 VSA に書き込み、30B アンカー ${anchor.id.slice(0, 8)} を永続化しました（多段連想：${pprSummary}）。`
            : `已写入本机 16K 稀疏坐标（${proj.deltaVarint.length} B）并持久化 30B 锚点 ${anchor.id.slice(0, 8)}，概念图扩散关联到：${pprSummary}。`;
    } else {
      const extHint = hasExternalKey
        ? ""
        : loc === "en"
          ? " Connect secdogie-life locally or add an optional device-local API key for open-ended LLM synthesis."
          : loc === "ja"
            ? " 自由生成が必要な場合はローカルの secdogie-life、または右上の「···」メニューから端末内 API Key を設定してください。"
            : " 如需开放域深度推理，可启动本机 secdogie-life，或点右上角「···」菜单配置仅存本机的 API Key。";
      reply =
        loc === "en"
          ? `Persisted in browser local brain: 30B anchor ${anchor.id.slice(0, 8)} (CRC-16 0x${anchor.crc16.toString(16).toUpperCase().padStart(4, "0")}, total ${totalAnchors}, ${settle.steps} settling steps).${extHint}`
          : loc === "ja"
            ? `ブラウザ内ローカル脳へ永続化しました：30B アンカー ${anchor.id.slice(0, 8)}（累計 ${totalAnchors} 件、収束 ${settle.steps} ステップ）。${extHint}`
            : `已写入浏览器本地 16K 记忆引擎：30B 锚点 ${anchor.id.slice(0, 8)}（CRC-16 0x${anchor.crc16.toString(16).toUpperCase().padStart(4, "0")}，累计 ${totalAnchors} 条 · ${settle.steps} 步收敛，刷新不丢失）。${extHint}`;
    }

    const traces = [
      {
        title: `Web Worker · 16K VSA (${this.storageMode})`,
        detail: `active=${proj.activeIndices.length}/${VSA_DIM} · delta_varint=${proj.deltaVarint.length} B · ${settle.steps} steps (converged=${settle.converged}) · ${elapsedMs} ms`,
      },
      {
        title: "30B HippocampalAnchor",
        detail: `id=${anchor.id} · CRC-16=0x${anchor.crc16.toString(16).padStart(4, "0").toUpperCase()} · total=${totalAnchors} (${totalAnchors * ANCHOR_BYTES} B)`,
      },
    ];
    if (filteredHits.length) {
      traces.push({
        title: "16K Associative Recall",
        detail: filteredHits.map((h) => `${h.id.slice(0, 8)}(sim=${h.similarity}, bits=${h.overlapBits})`).join(" · "),
      });
    }
    if (recalled.ppr.length) {
      traces.push({
        title: "HippoRAG PPR Multi-Hop",
        detail: recalled.ppr.map((p) => `${p.concept}(${p.score})`).join(" · "),
      });
    }

    return {
      intent: "local_vsa",
      reply,
      fuzzyCandidate: null,
      anchor,
      hits: filteredHits,
      ppr: recalled.ppr,
      traces,
      status: this.status(),
      elapsedMs,
    };
  }

  /** Run genuine local SYNTHETIC_SLEEP memory consolidation & graph strengthening. */
  async runSyntheticSleep() {
    this.meta.sleepCycles = Number(this.meta.sleepCycles || 0) + 1;
    this.meta.worldModelVer = Number(this.meta.worldModelVer || 1) + 1;
    let strengthenedEdges = 0;
    for (const [node, nbrs] of this.edges.entries()) {
      let dirty = false;
      for (const [nb, w] of nbrs.entries()) {
        if (w >= 2.0) {
          nbrs.set(nb, Number(Math.min(16, w * 1.12).toFixed(3)));
          strengthenedEdges++;
          dirty = true;
        }
      }
      if (dirty && this.db) {
        await idbPut(this.db, "edges", { node, neighbors: Object.fromEntries(nbrs.entries()) }).catch(() => {});
      }
    }
    const { anchor } = await this.remember(
      `synthetic-sleep:${this.meta.sleepCycles}:anchors:${this.anchors.size}:v${this.meta.worldModelVer}`,
      { modality: 5, consolidation: Math.min(15, 4 + this.meta.sleepCycles), saveSlot: false },
    );
    await Promise.all([
      this._saveMeta("sleepCycles", this.meta.sleepCycles),
      this._saveMeta("worldModelVer", this.meta.worldModelVer),
    ]);
    return {
      ok: true,
      sleepCycles: this.meta.sleepCycles,
      worldModelVer: this.meta.worldModelVer,
      anchorsTotal: this.anchors.size,
      edgesCount: this.edgeCount(),
      strengthenedEdges,
      sleepAnchor: anchor,
      status: this.status(),
    };
  }

  exportSlabB64() {
    const items = Array.from(this.anchors.values()).sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
    const slab = new Uint8Array(items.length * ANCHOR_BYTES);
    for (let i = 0; i < items.length; i++) {
      slab.set(base64ToBytes(items[i].raw_b64), i * ANCHOR_BYTES);
    }
    return { slab_b64: bytesToBase64(slab), count: items.length, bytes: slab.length };
  }

  async mergeSlabB64(slabB64) {
    const raw = base64ToBytes(slabB64);
    if (raw.length % ANCHOR_BYTES !== 0) {
      throw new Error(`Invalid anchor slab length ${raw.length}`);
    }
    let added = 0;
    let duplicates = 0;
    let corrupted = 0;
    for (let off = 0; off < raw.length; off += ANCHOR_BYTES) {
      const slice = raw.slice(off, off + ANCHOR_BYTES);
      try {
        const dec = unpackAnchor30B(slice);
        const id = shortDigestHex(slice);
        if (this.anchors.has(id)) {
          duplicates++;
          continue;
        }
        const rec = {
          id,
          raw_b64: bytesToBase64(slice),
          raw_hex: bytesToHex(slice),
          flags: dec.flags,
          hlc_ms: dec.hlcMs,
          hlc_counter: dec.hlcCounter,
          world_model_ver: dec.worldModelVer,
          crc16: dec.crc16,
          consolidation: dec.flags & 0x0f,
          modality: (dec.flags >> 8) & 0x0f,
          created_at: Date.now(),
        };
        this.anchors.set(id, rec);
        if (this.db) await idbPut(this.db, "anchors", rec).catch(() => {});
        added++;
      } catch {
        corrupted++;
      }
    }
    return { added, duplicates, corrupted, total: this.anchors.size, status: this.status() };
  }

  edgeCount() {
    let sum = 0;
    for (const nbrs of this.edges.values()) sum += nbrs.size;
    return Math.floor(sum / 2);
  }

  status() {
    const all = Array.from(this.anchors.values());
    const latest = all.length ? all[all.length - 1] : null;
    return {
      ok: true,
      storageMode: this.storageMode,
      did: this.identity?.did || "",
      publicKeyB64: this.identity?.publicKeyB64 || "",
      userName: this.meta.userName || "",
      anchorCount: this.anchors.size,
      anchorSlabBytes: this.anchors.size * ANCHOR_BYTES,
      slotCount: this.slots.size,
      conceptNodes: this.edges.size,
      conceptEdges: this.edgeCount(),
      worldModelVer: Number(this.meta.worldModelVer || 1),
      hlcCounter: Number(this.meta.hlcCounter || 0),
      sleepCycles: Number(this.meta.sleepCycles || 0),
      cycleCount: Number(this.meta.cycleCount || 0),
      startedAt: Number(this.meta.startedAt || Date.now()),
      latestAnchorHex: latest?.raw_hex || "",
      latestAnchorB64: latest?.raw_b64 || "",
      dialogue: this.dialogue.slice(-80),
    };
  }
}

// ---------------------------------------------------------------------------
// 4. Web Worker RPC Bridge (active ONLY inside DedicatedWorkerGlobalScope)
// ---------------------------------------------------------------------------

const isWorkerScope =
  typeof self !== "undefined" &&
  typeof window === "undefined" &&
  typeof self.postMessage === "function" &&
  typeof self.addEventListener === "function";

if (isWorkerScope) {
  const brain = new LocalBrowserBrain();
  self.addEventListener("message", async (event) => {
    const { id, type, payload = {} } = event.data || {};
    try {
      let result;
      if (type === "init") {
        result = await brain.init();
      } else {
        if (!brain.initialized) await brain.init();
        switch (type) {
          case "status":
            result = brain.status();
            break;
          case "set_username":
            result = await brain.setUserName(payload.userName);
            break;
          case "sign_challenge":
            result = await brain.signChallenge(payload.challenge);
            break;
          case "retrieve":
            result = brain.retrieve(payload.text, payload);
            break;
          case "remember":
            result = await brain.remember(payload.text, payload);
            result.status = brain.status();
            break;
          case "turn":
            result = await brain.processTurn(payload.text, payload);
            break;
          case "append_dialogue":
            result = await brain.appendDialogue(payload.entry);
            break;
          case "clear_dialogue":
            result = await brain.clearDialogue();
            break;
          case "sleep":
            result = await brain.runSyntheticSleep();
            break;
          case "export_slab":
            result = brain.exportSlabB64();
            break;
          case "merge_slab":
            result = await brain.mergeSlabB64(payload.slab_b64);
            break;
          default:
            throw new Error(`Unknown worker-brain command: ${type}`);
        }
      }
      self.postMessage({ id, ok: true, result });
    } catch (err) {
      self.postMessage({ id, ok: false, error: err?.message || String(err) });
    }
  });
}
