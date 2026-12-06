/**
 * SecDogie Browser-Standalone Cognitive Web Worker (`worker-brain.js`).
 *
 * Strictly non-repetitive, zero hardcoded conversational reply lookup tables,
 * zero DB-write receipt templates, and zero `eval` / `new Function`.
 *
 * Every response is produced strictly by one of three genuine local pipelines:
 *   1. `verified_symbolic`: recursive-descent AST verifier (exact BigInt/float
 *      arithmetic, number-theory functions, equality/congruence residuals,
 *      bounded universal integer falsify-first invariant checking, 1-variable
 *      linear & quadratic equation solver with back-substitution, and
 *      finite-difference polynomial sequence extrapolation).
 *   2. `grounded_recall`: high-confidence recall over real OPFS-mounted
 *      `SDMEM001` v2 binary shards (`sim >= 0.42`) or prior non-self 16K sparse
 *      VSA episodic memory (`sim >= 0.48`), enriched by HippoRAG Personalized
 *      PageRank (PPR) multi-hop evidence paths (plus explicit user-confirmed
 *      local aliases and guarded phonetic fuzzy confirmation).
 *   3. `knowledge_gap`: when query concepts fall below strict confidence
 *      thresholds across currently mounted shards & episodic slots, states the
 *      exact ungrounded concepts and mounted capacity honestly, records the 30B
 *      anchor silently in `traces` only, and enqueues an autonomous background
 *      Genesis / daemon shard-ingestion cycle that proactively emits
 *      `gap_resolved` ONLY when newly grounded or verified.
 */
import {
  ANCHOR_BYTES,
  crc16CCITT,
  decodeDeltaVarint,
  encodeDeltaVarint,
  fuzzyRecall,
  packAnchor30B,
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
import { OpfsShardStore } from "./sdmem-v2.js";

export const VSA_DIM = 16384;
export const VSA_ACTIVE_K = 128;
export const DEFAULT_MIN_SHARD_SCORE = 0.42;
export const DEFAULT_MIN_EPISODIC_SCORE = 0.48;
export const DEFAULT_MIN_EPISODIC_BITS = 10;

const IDB_NAME = "secdogie_brain_v2";
const IDB_VERSION = 2;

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
    if (
      (code >= 0x4e00 && code <= 0x9fff) ||
      (code >= 0x3400 && code <= 0x4dbf) ||
      (code >= 0x3040 && code <= 0x30ff)
    ) {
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
    const isConcept = tok.length >= 2 || (tok.codePointAt(0) || 0) > 127;
    if (isConcept && !seenC.has(tok) && concepts.length < 24) {
      seenC.add(tok);
      concepts.push(tok);
    }
    if (i + 1 < toks.length) {
      const bg = `${tok}~${toks[i + 1]}`;
      tf.set(bg, (tf.get(bg) || 0) + 0.5);
    }
  }

  const acc = new Map();
  const proj64 = new Float32Array(64);

  for (const [feat, count] of tf.entries()) {
    const isCjk = (feat.codePointAt(0) || 0) > 127;
    const baseW = feat.includes("~") ? 0.9 : feat.length >= 4 || isCjk ? 1.6 : 0.45;
    const w = baseW * (1 + Math.log(Math.max(1, count)));
    let [s0, s1] = fnv1a64Pair(feat);

    for (let k = 0; k < 16; k++) {
      s0 = (Math.imul(s0 ^ (s0 >>> 15), 0x85ebca6b) + s1 + k * 0x9e3779b1) >>> 0;
      s1 = (Math.imul(s1 ^ (s1 >>> 13), 0xc2b2ae35) ^ s0) >>> 0;
      const idx = s0 & (VSA_DIM - 1);
      const sign = (s1 & 1) === 0 ? 1 : -1;
      acc.set(idx, (acc.get(idx) || 0) + sign * w);
    }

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

  let normSq = 0;
  for (let d = 0; d < 64; d++) normSq += proj64[d] * proj64[d];
  const norm = Math.sqrt(normSq);
  if (norm > 1e-6) {
    for (let d = 0; d < 64; d++) proj64[d] /= norm;
  }

  const ranked = Array.from(acc.entries())
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]) || a[0] - b[0])
    .slice(0, VSA_ACTIVE_K)
    .map((e) => e[0])
    .sort((a, b) => a - b);
  const activeIndices = new Uint16Array(ranked);
  const deltaVarint = encodeDeltaVarint(activeIndices);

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

function cleanTurn(text) {
  return String(text || "")
    .trim()
    .toLowerCase()
    .replace(/^[\s.,!?;:()[\]{}<>"'“”‘’。，！？；：…~·_-]+/, "")
    .replace(/[\s.,!?;:()[\]{}<>"'“”‘’。，！？；：…~·_-]+$/, "");
}

function extractMissingConceptLabels(text) {
  const stop = new Set([
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "what", "who",
    "how", "why", "can", "you", "your", "about", "into", "tell", "explain", "is", "in", "of",
    "to", "a", "an", "on", "at", "by", "or", "as", "it", "be", "do", "please",
    "的", "了", "吗", "呢", "啊", "吧", "呀", "请", "问", "一", "下", "个", "和", "与", "在", "有", "这", "那",
  ]);
  const cleaned = String(text || "").trim();
  const toks = tokenizeCoord(cleaned);
  const labels = [];
  const seen = new Set();
  // Group adjacent non-ASCII runs into readable terms while keeping ASCII words intact
  let cjkRun = "";
  const flushCjk = () => {
    if (cjkRun) {
      const trimmed = cjkRun.replace(/[的了吗呢啊吧呀请问一下个]+$/g, "").replace(/^[请问]+/g, "");
      const cand = trimmed || cjkRun;
      if (cand && !seen.has(cand)) {
        seen.add(cand);
        labels.push(cand);
      }
      cjkRun = "";
    }
  };
  for (const tok of toks) {
    if ((tok.codePointAt(0) || 0) > 127) {
      if (stop.has(tok) && cjkRun.length >= 2) {
        flushCjk();
      } else {
        cjkRun += tok;
      }
    } else {
      flushCjk();
      if (tok.length >= 2 && !stop.has(tok) && !seen.has(tok)) {
        seen.add(tok);
        labels.push(tok);
      }
    }
  }
  flushCjk();
  if (!labels.length && cleaned) labels.push(cleaned.slice(0, 32));
  return labels.slice(0, 6);
}

// ---------------------------------------------------------------------------
// 2. Deterministic Recursive-Descent Symbolic & Math Verifier (ZERO eval)
// ---------------------------------------------------------------------------

const MAX_AST_DEPTH = 32;
const MAX_AST_STEPS = 4096;
const MAX_FACTORIAL = 200n;
const MAX_FIB = 500n;
const MAX_POW_EXP = 2048n;
const MAX_INVARIANT_SPAN = 2000;

function bgAbs(x) { return x < 0n ? -x : x; }
function bgGcd(a, b) {
  let x = bgAbs(a);
  let y = bgAbs(b);
  while (y !== 0n) {
    const t = x % y;
    x = y;
    y = t;
  }
  return x;
}
function bgLcm(a, b) {
  if (a === 0n || b === 0n) return 0n;
  return bgAbs((a / bgGcd(a, b)) * b);
}
function bgIsqrt(n) {
  if (n < 0n) throw new Error("isqrt domain error (negative)");
  if (n < 2n) return n;
  let x = 1n << BigInt((n.toString(2).length + 1) >> 1);
  while (true) {
    const y = (x + n / x) >> 1n;
    if (y >= x) return x;
    x = y;
  }
}
function bgPowMod(base, exp, mod) {
  if (mod <= 0n) throw new Error("mod must be positive");
  if (exp < 0n) {
    const inv = bgModInv(base, mod);
    return bgPowMod(inv, -exp, mod);
  }
  let res = 1n % mod;
  let b = ((base % mod) + mod) % mod;
  let e = exp;
  while (e > 0n) {
    if (e & 1n) res = (res * b) % mod;
    b = (b * b) % mod;
    e >>= 1n;
  }
  return res;
}
function bgModInv(a, m) {
  if (m <= 0n) throw new Error("mod must be positive");
  let oldR = ((a % m) + m) % m;
  let r = m;
  let oldS = 1n;
  let s = 0n;
  while (r !== 0n) {
    const q = oldR / r;
    [oldR, r] = [r, oldR - q * r];
    [oldS, s] = [s, oldS - q * s];
  }
  if (oldR !== 1n) throw new Error(`no modular inverse: gcd(${a}, ${m}) = ${oldR}`);
  return ((oldS % m) + m) % m;
}
function bgIsPrime(n) {
  if (n < 2n) return false;
  const small = [2n, 3n, 5n, 7n, 11n, 13n, 17n, 19n, 23n, 29n, 31n, 37n];
  for (const p of small) {
    if (n === p) return true;
    if (n % p === 0n) return false;
  }
  if (n < 1681n) return true;
  // Deterministic Miller-Rabin for all n < 3.317e24 using fixed bases
  let d = n - 1n;
  let s = 0;
  while ((d & 1n) === 0n) {
    d >>= 1n;
    s++;
  }
  for (const a of small) {
    if (a >= n) continue;
    let x = bgPowMod(a, d, n);
    if (x === 1n || x === n - 1n) continue;
    let witness = true;
    for (let r = 1; r < s; r++) {
      x = (x * x) % n;
      if (x === n - 1n) {
        witness = false;
        break;
      }
    }
    if (witness) return false;
  }
  return true;
}
function bgSmallestFactor(n) {
  const x = bgAbs(n);
  if (x < 2n) return x;
  if ((x & 1n) === 0n) return 2n;
  const lim = bgIsqrt(x);
  const cap = lim > 1000000n ? 1000000n : lim;
  for (let d = 3n; d <= cap; d += 2n) {
    if (x % d === 0n) return d;
  }
  return x;
}
function bgFactorize(n) {
  let x = bgAbs(n);
  if (x <= 1n) return [x];
  const out = [];
  while ((x & 1n) === 0n) { out.push(2n); x >>= 1n; }
  let d = 3n;
  while (d * d <= x && d <= 200000n) {
    while (x % d === 0n) { out.push(d); x /= d; }
    d += 2n;
  }
  if (x > 1n) out.push(x);
  return out;
}
function bgFactorial(n) {
  if (n < 0n || n > MAX_FACTORIAL) throw new Error(`factorial out of bounds [0, ${MAX_FACTORIAL}]`);
  let r = 1n;
  for (let i = 2n; i <= n; i++) r *= i;
  return r;
}
function bgComb(n, k) {
  if (n < 0n || k < 0n || k > n) return 0n;
  if (n > 500n) throw new Error("comb n exceeds 500");
  let kk = k > n - k ? n - k : k;
  let num = 1n;
  let den = 1n;
  for (let i = 1n; i <= kk; i++) {
    num *= n - kk + i;
    den *= i;
  }
  return num / den;
}
function bgPerm(n, k) {
  if (n < 0n || k < 0n || k > n) return 0n;
  if (n > 300n) throw new Error("perm n exceeds 300");
  let r = 1n;
  for (let i = 0n; i < k; i++) r *= n - i;
  return r;
}
function bgFib(n) {
  if (n < 0n || n > MAX_FIB) throw new Error(`fib out of bounds [0, ${MAX_FIB}]`);
  const fast = (k) => {
    if (k === 0n) return [0n, 1n];
    const [a, b] = fast(k >> 1n);
    const c = a * (2n * b - a);
    const d = a * a + b * b;
    return (k & 1n) ? [d, c + d] : [c, d];
  };
  return fast(n)[0];
}
function bgBitCount(n) {
  let x = bgAbs(n);
  let c = 0n;
  while (x > 0n) {
    c += x & 1n;
    x >>= 1n;
  }
  return c;
}

const KNOWN_MATH_FUNCS = new Set([
  "gcd", "lcm", "isqrt", "sqrt", "abs", "min", "max",
  "is_prime", "isprime", "factor", "prime_factors",
  "modinv", "powmod", "factorial", "comb", "choose", "perm",
  "fib", "sum_to", "crc16", "bit_count", "popcount",
]);

function normalizeMathChars(str) {
  return String(str || "")
    .replace(/[×✕✖·⋅]/g, "*")
    .replace(/[÷]/g, "/")
    .replace(/[−–—]/g, "-")
    .replace(/（/g, "(")
    .replace(/）/g, ")")
    .replace(/，/g, ",")
    .replace(/＝/g, "=")
    .replace(/≠/g, "!=")
    .replace(/≤/g, "<=")
    .replace(/≥/g, ">=")
    .replace(/²/g, "^2")
    .replace(/³/g, "^3")
    .replace(/⁴/g, "^4")
    .replace(/√\s*\(/g, "sqrt(")
    .replace(/√\s*(\d+)/g, "sqrt($1)");
}

function tokenizeMathExpr(src) {
  const s = normalizeMathChars(src);
  const raw = [];
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    if (/\s/.test(ch)) { i++; continue; }
    if (ch === "0" && (s[i + 1] === "x" || s[i + 1] === "X")) {
      let j = i + 2;
      while (j < s.length && /[0-9a-fA-F]/.test(s[j])) j++;
      if (j === i + 2) return null;
      raw.push({ type: "int", value: BigInt(s.slice(i, j)) });
      i = j;
      continue;
    }
    if (/[0-9]/.test(ch) || (ch === "." && /[0-9]/.test(s[i + 1] || ""))) {
      let j = i;
      let isFloat = false;
      while (j < s.length && /[0-9]/.test(s[j])) j++;
      if (s[j] === "." && /[0-9]/.test(s[j + 1] || "")) {
        isFloat = true;
        j++;
        while (j < s.length && /[0-9]/.test(s[j])) j++;
      }
      if ((s[j] === "e" || s[j] === "E") && /[+-]?[0-9]/.test(s.slice(j + 1, j + 3))) {
        isFloat = true;
        j++;
        if (s[j] === "+" || s[j] === "-") j++;
        while (j < s.length && /[0-9]/.test(s[j])) j++;
      }
      const lit = s.slice(i, j);
      raw.push(isFloat ? { type: "float", value: Number(lit) } : { type: "int", value: BigInt(lit) });
      i = j;
      continue;
    }
    if (ch === '"' || ch === "'") {
      let j = i + 1;
      while (j < s.length && s[j] !== ch) j++;
      if (j >= s.length) return null;
      raw.push({ type: "str", value: s.slice(i + 1, j) });
      i = j + 1;
      continue;
    }
    if (/[a-zA-Z_]/.test(ch)) {
      let j = i + 1;
      while (j < s.length && /[a-zA-Z0-9_]/.test(s[j])) j++;
      const ident = s.slice(i, j).toLowerCase();
      if (ident === "mod") {
        raw.push({ type: "op", value: "%" });
      } else {
        raw.push({ type: "ident", value: ident });
      }
      i = j;
      continue;
    }
    const two = s.slice(i, i + 2);
    if (two === "**" || two === "//" || two === "==" || two === "!=" || two === "<=" || two === ">=" || two === "<<" || two === ">>") {
      raw.push({ type: "op", value: two });
      i += 2;
      continue;
    }
    if ("+-*/%^(),!&=<>|".includes(ch)) {
      raw.push({ type: ch === "(" || ch === ")" || ch === "," ? ch : "op", value: ch });
      i++;
      continue;
    }
    return null;
  }

  // Insert implicit multiplication: `2x` -> `2*x`, `2(x+1)` -> `2*(x+1)`, `)x` -> `)*x`, `)(` -> `)*(`
  const toks = [];
  for (let k = 0; k < raw.length; k++) {
    const cur = raw[k];
    if (toks.length > 0) {
      const prev = toks[toks.length - 1];
      const prevIsVal = prev.type === "int" || prev.type === "float" || prev.type === ")" || (prev.type === "ident" && !KNOWN_MATH_FUNCS.has(prev.value));
      const curStartsVal = cur.type === "(" || cur.type === "ident";
      if (prevIsVal && curStartsVal && !(prev.type === "ident" && cur.type === "(")) {
        toks.push({ type: "op", value: "*" });
      }
    }
    toks.push(cur);
  }
  return toks;
}

function parseMathAst(tokens) {
  let pos = 0;
  const peek = () => tokens[pos] || null;
  const consume = () => tokens[pos++];

  function parseBitOr(depth) {
    if (depth > MAX_AST_DEPTH) throw new Error("expression too deep");
    let left = parseBitAnd(depth + 1);
    while (peek()?.type === "op" && peek().value === "|") {
      consume();
      left = { kind: "bin", op: "|", left, right: parseBitAnd(depth + 1) };
    }
    return left;
  }
  function parseBitAnd(depth) {
    let left = parseShift(depth + 1);
    while (peek()?.type === "op" && peek().value === "&") {
      consume();
      left = { kind: "bin", op: "&", left, right: parseShift(depth + 1) };
    }
    return left;
  }
  function parseShift(depth) {
    let left = parseAdd(depth + 1);
    while (peek()?.type === "op" && (peek().value === "<<" || peek().value === ">>")) {
      const op = consume().value;
      left = { kind: "bin", op, left, right: parseAdd(depth + 1) };
    }
    return left;
  }
  function parseAdd(depth) {
    if (depth > MAX_AST_DEPTH) throw new Error("expression too deep");
    let left = parseMul(depth + 1);
    while (peek()?.type === "op" && (peek().value === "+" || peek().value === "-")) {
      const op = consume().value;
      left = { kind: "bin", op, left, right: parseMul(depth + 1) };
    }
    return left;
  }
  function parseMul(depth) {
    let left = parseUnary(depth + 1);
    while (peek()?.type === "op" && (peek().value === "*" || peek().value === "/" || peek().value === "//" || peek().value === "%")) {
      const op = consume().value;
      left = { kind: "bin", op, left, right: parseUnary(depth + 1) };
    }
    return left;
  }
  function parseUnary(depth) {
    if (peek()?.type === "op" && (peek().value === "+" || peek().value === "-")) {
      const op = consume().value;
      return { kind: "unary", op, arg: parseUnary(depth + 1) };
    }
    return parsePow(depth + 1);
  }
  function parsePow(depth) {
    let base = parsePostfix(depth + 1);
    if (peek()?.type === "op" && (peek().value === "^" || peek().value === "**")) {
      consume();
      const exp = parseUnary(depth + 1);
      base = { kind: "bin", op: "**", left: base, right: exp };
    }
    return base;
  }
  function parsePostfix(depth) {
    let node = parsePrimary(depth + 1);
    while (peek()?.type === "op" && peek().value === "!") {
      consume();
      node = { kind: "call", name: "factorial", args: [node] };
    }
    return node;
  }
  function parsePrimary(depth) {
    const tk = peek();
    if (!tk) throw new Error("unexpected end of expression");
    if (tk.type === "int") { consume(); return { kind: "num", isBig: true, v: tk.value }; }
    if (tk.type === "float") { consume(); return { kind: "num", isBig: false, v: tk.value }; }
    if (tk.type === "str") { consume(); return { kind: "str", v: tk.value }; }
    if (tk.type === "ident") {
      consume();
      if (peek()?.type === "(") {
        if (!KNOWN_MATH_FUNCS.has(tk.value)) throw new Error(`unknown function ${tk.value}`);
        consume();
        const args = [];
        if (peek()?.type !== ")") {
          args.push(parseBitOr(depth + 1));
          while (peek()?.type === ",") {
            consume();
            args.push(parseBitOr(depth + 1));
          }
        }
        if (consume()?.type !== ")") throw new Error("missing closing ')'");
        return { kind: "call", name: tk.value, args };
      }
      if (tk.value === "pi") return { kind: "num", isBig: false, v: Math.PI };
      if (tk.value === "e") return { kind: "num", isBig: false, v: Math.E };
      if (tk.value === "true") return { kind: "bool", v: true };
      if (tk.value === "false") return { kind: "bool", v: false };
      if (/^[a-z]$/.test(tk.value)) return { kind: "var", name: tk.value };
      throw new Error(`unknown identifier ${tk.value}`);
    }
    if (tk.type === "(") {
      consume();
      const inner = parseBitOr(depth + 1);
      if (consume()?.type !== ")") throw new Error("missing closing ')'");
      return inner;
    }
    throw new Error(`unexpected token ${tk.value}`);
  }

  const ast = parseBitOr(0);
  if (pos !== tokens.length) throw new Error("trailing tokens");
  return ast;
}

function collectAstVars(node, out = new Set()) {
  if (!node) return out;
  if (node.kind === "var") out.add(node.name);
  else if (node.kind === "unary") collectAstVars(node.arg, out);
  else if (node.kind === "bin") { collectAstVars(node.left, out); collectAstVars(node.right, out); }
  else if (node.kind === "call") for (const a of node.args) collectAstVars(a, out);
  return out;
}

function asBigInt(val) {
  if (val.kind === "int") return val.v;
  if (val.kind === "float" && Number.isInteger(val.v) && Number.isSafeInteger(val.v)) return BigInt(val.v);
  throw new Error("expected exact integer argument");
}
function asFloat(val) {
  if (val.kind === "float") return val.v;
  if (val.kind === "int") return Number(val.v);
  throw new Error("expected numeric argument");
}

function evalMathAst(node, env = {}, budget = { steps: 0 }) {
  if (++budget.steps > MAX_AST_STEPS) throw new Error("AST evaluation step limit exceeded");
  if (node.kind === "num") return node.isBig ? { kind: "int", v: node.v } : { kind: "float", v: node.v };
  if (node.kind === "bool") return { kind: "bool", v: node.v };
  if (node.kind === "str") return { kind: "str", v: node.v };
  if (node.kind === "var") {
    if (!(node.name in env)) throw new Error(`unbound variable ${node.name}`);
    const v = env[node.name];
    return typeof v === "bigint" ? { kind: "int", v } : { kind: "float", v: Number(v) };
  }
  if (node.kind === "unary") {
    const a = evalMathAst(node.arg, env, budget);
    if (node.op === "+") return a;
    return a.kind === "int" ? { kind: "int", v: -a.v } : { kind: "float", v: -asFloat(a) };
  }
  if (node.kind === "bin") {
    const l = evalMathAst(node.left, env, budget);
    const r = evalMathAst(node.right, env, budget);
    const bothInt = l.kind === "int" && r.kind === "int";
    switch (node.op) {
      case "+": return bothInt ? { kind: "int", v: l.v + r.v } : { kind: "float", v: asFloat(l) + asFloat(r) };
      case "-": return bothInt ? { kind: "int", v: l.v - r.v } : { kind: "float", v: asFloat(l) - asFloat(r) };
      case "*": return bothInt ? { kind: "int", v: l.v * r.v } : { kind: "float", v: asFloat(l) * asFloat(r) };
      case "//": {
        const a = asBigInt(l), b = asBigInt(r);
        if (b === 0n) throw new Error("division by zero");
        let q = a / b;
        if ((a % b !== 0n) && ((a < 0n) !== (b < 0n))) q -= 1n;
        return { kind: "int", v: q };
      }
      case "/": {
        if (bothInt) {
          if (r.v === 0n) throw new Error("division by zero");
          if (l.v % r.v === 0n) return { kind: "int", v: l.v / r.v };
        }
        const rv = asFloat(r);
        if (rv === 0) throw new Error("division by zero");
        return { kind: "float", v: asFloat(l) / rv };
      }
      case "%": {
        if (bothInt) {
          if (r.v === 0n) throw new Error("modulo by zero");
          return { kind: "int", v: ((l.v % r.v) + bgAbs(r.v)) % bgAbs(r.v) };
        }
        const rv = asFloat(r);
        if (rv === 0) throw new Error("modulo by zero");
        return { kind: "float", v: asFloat(l) % rv };
      }
      case "**": {
        if (bothInt && r.v >= 0n) {
          if (r.v > MAX_POW_EXP) throw new Error(`exponent exceeds bound ${MAX_POW_EXP}`);
          return { kind: "int", v: l.v ** r.v };
        }
        const fv = Math.pow(asFloat(l), asFloat(r));
        if (!Number.isFinite(fv)) throw new Error("non-finite power");
        return { kind: "float", v: fv };
      }
      case "&": return { kind: "int", v: asBigInt(l) & asBigInt(r) };
      case "|": return { kind: "int", v: asBigInt(l) | asBigInt(r) };
      case "<<": {
        const sh = asBigInt(r);
        if (sh < 0n || sh > 512n) throw new Error("shift out of bounds");
        return { kind: "int", v: asBigInt(l) << sh };
      }
      case ">>": {
        const sh = asBigInt(r);
        if (sh < 0n || sh > 512n) throw new Error("shift out of bounds");
        return { kind: "int", v: asBigInt(l) >> sh };
      }
      default: throw new Error(`unsupported operator ${node.op}`);
    }
  }
  if (node.kind === "call") {
    const args = node.args.map((a) => evalMathAst(a, env, budget));
    switch (node.name) {
      case "gcd": return { kind: "int", v: args.reduce((acc, x) => bgGcd(acc, asBigInt(x)), 0n) };
      case "lcm": return { kind: "int", v: args.reduce((acc, x) => bgLcm(acc, asBigInt(x)), 1n) };
      case "isqrt": return { kind: "int", v: bgIsqrt(asBigInt(args[0])) };
      case "sqrt": {
        if (args[0].kind === "int" && args[0].v >= 0n) {
          const r = bgIsqrt(args[0].v);
          if (r * r === args[0].v) return { kind: "int", v: r };
        }
        const f = asFloat(args[0]);
        if (f < 0) throw new Error("sqrt domain error");
        return { kind: "float", v: Math.sqrt(f) };
      }
      case "abs": return args[0].kind === "int" ? { kind: "int", v: bgAbs(args[0].v) } : { kind: "float", v: Math.abs(asFloat(args[0])) };
      case "min": return args.reduce((a, b) => (asFloat(b) < asFloat(a) ? b : a));
      case "max": return args.reduce((a, b) => (asFloat(b) > asFloat(a) ? b : a));
      case "is_prime":
      case "isprime": return { kind: "bool", v: bgIsPrime(asBigInt(args[0])) };
      case "factor":
      case "prime_factors": {
        const fs = bgFactorize(asBigInt(args[0]));
        return { kind: "factors", v: fs };
      }
      case "modinv": return { kind: "int", v: bgModInv(asBigInt(args[0]), asBigInt(args[1])) };
      case "powmod": return { kind: "int", v: bgPowMod(asBigInt(args[0]), asBigInt(args[1]), asBigInt(args[2])) };
      case "factorial": return { kind: "int", v: bgFactorial(asBigInt(args[0])) };
      case "comb":
      case "choose": return { kind: "int", v: bgComb(asBigInt(args[0]), asBigInt(args[1])) };
      case "perm": return { kind: "int", v: bgPerm(asBigInt(args[0]), asBigInt(args[1])) };
      case "fib": return { kind: "int", v: bgFib(asBigInt(args[0])) };
      case "sum_to": {
        const n = asBigInt(args[0]);
        if (n < 0n) throw new Error("sum_to requires n >= 0");
        return { kind: "int", v: (n * (n + 1n)) / 2n };
      }
      case "crc16": {
        const txt = args[0].kind === "str" ? args[0].v : formatEvalVal(args[0]);
        const c = crc16CCITT(new TextEncoder().encode(txt));
        return { kind: "hex16", v: c };
      }
      case "bit_count":
      case "popcount": return { kind: "int", v: bgBitCount(asBigInt(args[0])) };
      default: throw new Error(`unsupported function ${node.name}`);
    }
  }
  throw new Error("invalid AST node");
}

function formatEvalVal(val) {
  if (val.kind === "int") return val.v.toString();
  if (val.kind === "bool") return val.v ? "true" : "false";
  if (val.kind === "hex16") return `0x${val.v.toString(16).toUpperCase().padStart(4, "0")}`;
  if (val.kind === "factors") return val.v.map((x) => x.toString()).join(" × ");
  if (val.kind === "float") {
    if (Number.isInteger(val.v) && Math.abs(val.v) < 1e15) return String(val.v);
    return Number(val.v.toPrecision(12)).toString();
  }
  return String(val.v);
}

function compareValues(l, r, op) {
  if (l.kind === "int" && r.kind === "int") {
    const diff = l.v - r.v;
    const holds =
      op === "==" || op === "=" ? diff === 0n
        : op === "!=" ? diff !== 0n
          : op === "<" ? diff < 0n
            : op === "<=" ? diff <= 0n
              : op === ">" ? diff > 0n
                : diff >= 0n;
    return { holds, residual: diff.toString() };
  }
  if (l.kind === "bool" && r.kind === "bool") {
    const holds = op === "!=" ? l.v !== r.v : l.v === r.v;
    return { holds, residual: holds ? "0" : "1" };
  }
  const diff = asFloat(l) - asFloat(r);
  const tol = 1e-9 * Math.max(1, Math.abs(asFloat(l)), Math.abs(asFloat(r)));
  const holds =
    op === "==" || op === "=" ? Math.abs(diff) <= tol
      : op === "!=" ? Math.abs(diff) > tol
        : op === "<" ? diff < -tol
          : op === "<=" ? diff <= tol
            : op === ">" ? diff > tol
              : diff >= -tol;
  return { holds, residual: Math.abs(diff) <= tol ? "0" : Number(diff.toPrecision(8)).toString() };
}

function trySolveSingleVarPolynomial(lhsAst, rhsAst, varName) {
  // Sample f(v) = lhs(v) - rhs(v) at 5 distinct integers; verify degree <= 2 exactly!
  const pts = [-2, -1, 0, 1, 2];
  const ys = [];
  for (const x of pts) {
    const lv = evalMathAst(lhsAst, { [varName]: x });
    const rv = evalMathAst(rhsAst, { [varName]: x });
    const y = asFloat(lv) - asFloat(rv);
    if (!Number.isFinite(y)) return null;
    ys.push(y);
  }
  const d1 = [ys[1] - ys[0], ys[2] - ys[1], ys[3] - ys[2], ys[4] - ys[3]];
  const d2 = [d1[1] - d1[0], d1[2] - d1[1], d1[3] - d1[2]];
  const d3 = [d2[1] - d2[0], d2[2] - d2[1]];
  if (Math.max(Math.abs(d3[0]), Math.abs(d3[1])) > 1e-7) return null;

  const c = ys[2]; // f(0)
  const a = d2[1] / 2;
  const b = (ys[3] - ys[1]) / 2;

  // Cross-check degree <= 2 on x = 7 so rational/non-polynomial expressions are rejected
  const f7 = asFloat(evalMathAst(lhsAst, { [varName]: 7 })) - asFloat(evalMathAst(rhsAst, { [varName]: 7 }));
  if (Math.abs(f7 - (a * 49 + b * 7 + c)) > 1e-6 * Math.max(1, Math.abs(f7))) return null;

  const fmt = (num) => {
    if (Math.abs(num - Math.round(num)) < 1e-9) return String(Math.round(num));
    return Number(num.toPrecision(10)).toString();
  };

  if (Math.abs(a) < 1e-9) {
    if (Math.abs(b) < 1e-9) {
      return {
        kind: Math.abs(c) < 1e-9 ? "identity" : "contradiction",
        solutions: [],
        residual: fmt(c),
        degree: 0,
      };
    }
    const root = -c / b;
    const check = asFloat(evalMathAst(lhsAst, { [varName]: root })) - asFloat(evalMathAst(rhsAst, { [varName]: root }));
    if (Math.abs(check) > 1e-7 * Math.max(1, Math.abs(c))) return null;
    return { kind: "solved", degree: 1, solutions: [fmt(root)], residual: "0" };
  }

  const disc = b * b - 4 * a * c;
  if (disc < -1e-9) {
    return { kind: "no_real_roots", degree: 2, discriminant: fmt(disc), solutions: [], residual: "0" };
  }
  const sd = disc <= 0 ? 0 : Math.sqrt(disc);
  const r1 = (-b - sd) / (2 * a);
  const r2 = (-b + sd) / (2 * a);
  const rawRoots = Math.abs(r1 - r2) < 1e-9 ? [r1] : [r1, r2].sort((u, v) => u - v);
  let maxRes = 0;
  for (const r of rawRoots) {
    const res = Math.abs(asFloat(evalMathAst(lhsAst, { [varName]: r })) - asFloat(evalMathAst(rhsAst, { [varName]: r })));
    maxRes = Math.max(maxRes, res);
  }
  if (maxRes > 1e-6 * Math.max(1, Math.abs(a), Math.abs(b), Math.abs(c))) return null;
  return {
    kind: "solved",
    degree: 2,
    discriminant: fmt(disc),
    solutions: rawRoots.map(fmt),
    residual: maxRes < 1e-9 ? "0" : maxRes.toExponential(2),
  };
}

function tryExtrapolateSequence(text) {
  const m = text.match(/^\s*(?:next|sequence|数列|找规律)?[:：\s]*(-?\d+(?:\s*[,，]\s*-?\d+){3,12})\s*[,，]?\s*(?:\?|？|\.{2,3})?\s*$/i);
  if (!m) return null;
  const nums = m[1].split(/\s*[,，]\s*/).map((x) => BigInt(x.trim()));
  if (nums.length < 4) return null;
  const layers = [nums];
  const maxDeg = Math.min(4, nums.length - 2);
  let foundDeg = -1;
  for (let deg = 0; deg <= maxDeg; deg++) {
    const cur = layers[layers.length - 1];
    if (cur.every((v) => v === cur[0])) {
      foundDeg = deg;
      break;
    }
    const diff = [];
    for (let i = 1; i < cur.length; i++) diff.push(cur[i] - cur[i - 1]);
    layers.push(diff);
  }
  if (foundDeg < 0) return null;
  let nextVal = layers[foundDeg][0];
  for (let d = foundDeg - 1; d >= 0; d--) {
    nextVal = layers[d][layers[d].length - 1] + nextVal;
  }
  return {
    verified: true,
    status: "verified",
    kind: "sequence",
    expression: nums.map((x) => x.toString()).join(", "),
    answer: nextVal.toString(),
    degree: foundDeg,
    residual: "0",
    detail: `finite-difference degree=${foundDeg} · constant_diff=${layers[foundDeg][0].toString()} · next=${nextVal.toString()}`,
  };
}

function tryStripQuestionWrapper(text) {
  let s = String(text || "").trim();
  s = s.replace(/[？?。！!；;]+$/g, "").trim();
  s = s.replace(/^(?:calculate|compute|eval|evaluate|solve|verify|check|prove|what\s+is|find|计算|求解|解方程|求|验证|证明|判断)\s*[:：]?\s*/i, "");
  s = s.replace(/\s*(?:等于多少|等于几|是多少|的值|对吗|成立吗|是素数吗|是质数吗)$/i, "");
  return s.trim();
}

/**
 * Pure deterministic recursive-descent AST symbolic verifier (zero `eval`).
 * Returns `null` if `rawText` is not a verifiable mathematical/symbolic query.
 */
export function verifySymbolicQuery(rawText) {
  const raw = String(rawText || "").trim();
  if (!raw || raw.length > 260) return null;

  // 1. Bounded universal integer invariant (falsify-first!):
  //    e.g. `forall n in [0, 50]: is_prime(n^2 + n + 41)` or `∀n ∈ [-45, 45]: (n+1)^2 - n^2 == 2n + 1`
  const forallMatch = raw.match(
    /^\s*(?:forall|for\s+all|∀|对所有|验证)\s*([a-zA-Z])\s*(?:in|∈)\s*\[\s*(-?\d+)\s*[,，.]+\s*(-?\d+)\s*\]\s*[:：]\s*(.+)$/i,
  );
  if (forallMatch) {
    const vName = forallMatch[1].toLowerCase();
    const lo = parseInt(forallMatch[2], 10);
    const hi = parseInt(forallMatch[3], 10);
    const body = normalizeMathChars(forallMatch[4].replace(/[？?。]+$/g, "").trim());
    if (!Number.isFinite(lo) || !Number.isFinite(hi) || hi < lo || hi - lo > MAX_INVARIANT_SPAN) return null;

    const cmpMatch = body.match(/^(.+?)(==|!=|<=|>=|=|<|>)(.+)$/);
    try {
      if (cmpMatch) {
        const lToks = tokenizeMathExpr(cmpMatch[1]);
        const rToks = tokenizeMathExpr(cmpMatch[3]);
        if (!lToks || !rToks || !lToks.length || !rToks.length) return null;
        const lAst = parseMathAst(lToks);
        const rAst = parseMathAst(rToks);
        const op = cmpMatch[2];
        for (let x = lo; x <= hi; x++) {
          const lv = evalMathAst(lAst, { [vName]: BigInt(x) });
          const rv = evalMathAst(rAst, { [vName]: BigInt(x) });
          const cmp = compareValues(lv, rv, op);
          if (!cmp.holds) {
            return {
              verified: true,
              status: "falsified",
              kind: "universal_invariant",
              expression: `∀${vName} ∈ [${lo}, ${hi}]: ${body}`,
              counterexample: { [vName]: x, lhs: formatEvalVal(lv), rhs: formatEvalVal(rv), residual: cmp.residual },
              checkedCount: x - lo + 1,
              answer: `false (counterexample ${vName} = ${x}: ${formatEvalVal(lv)} vs ${formatEvalVal(rv)})`,
              detail: `falsified at ${vName}=${x} after ${x - lo + 1} check(s) · residual=${cmp.residual}`,
            };
          }
        }
        return {
          verified: true,
          status: "verified",
          kind: "universal_invariant",
          expression: `∀${vName} ∈ [${lo}, ${hi}]: ${body}`,
          counterexample: null,
          checkedCount: hi - lo + 1,
          answer: `true across all ${hi - lo + 1} integers in [${lo}, ${hi}]`,
          detail: `verified ${hi - lo + 1} integer cases · 0 counterexamples`,
        };
      }
      // Boolean predicate (e.g. `is_prime(n^2 + n + 41)`)
      const bToks = tokenizeMathExpr(body);
      if (!bToks || !bToks.length) return null;
      const bAst = parseMathAst(bToks);
      for (let x = lo; x <= hi; x++) {
        const res = evalMathAst(bAst, { [vName]: BigInt(x) });
        if (res.kind !== "bool") return null;
        if (!res.v) {
          let extra = "";
          if (bAst.kind === "call" && (bAst.name === "is_prime" || bAst.name === "isprime") && bAst.args.length === 1) {
            const inner = evalMathAst(bAst.args[0], { [vName]: BigInt(x) });
            if (inner.kind === "int" && inner.v > 1n) {
              const f = bgSmallestFactor(inner.v);
              extra = ` (${inner.v} = ${f} × ${inner.v / f})`;
            }
          }
          return {
            verified: true,
            status: "falsified",
            kind: "universal_invariant",
            expression: `∀${vName} ∈ [${lo}, ${hi}]: ${body}`,
            counterexample: { [vName]: x, detail: extra.trim() },
            checkedCount: x - lo + 1,
            answer: `false (counterexample ${vName} = ${x}${extra})`,
            detail: `falsified at ${vName}=${x}${extra} after ${x - lo + 1} check(s)`,
          };
        }
      }
      return {
        verified: true,
        status: "verified",
        kind: "universal_invariant",
        expression: `∀${vName} ∈ [${lo}, ${hi}]: ${body}`,
        counterexample: null,
        checkedCount: hi - lo + 1,
        answer: `true across all ${hi - lo + 1} integers in [${lo}, ${hi}]`,
        detail: `verified ${hi - lo + 1} integer cases · 0 counterexamples`,
      };
    } catch {
      return null;
    }
  }

  // 2. Finite-difference polynomial sequence extrapolation
  const seq = tryExtrapolateSequence(raw);
  if (seq) return seq;

  // 3. Modular congruence `a ≡ b (mod m)`
  const congMatch = normalizeMathChars(raw).match(/^(.+?)\s*≡\s*(.+?)\s*\(\s*mod\s+(.+?)\s*\)\s*[？?。]*$/i);
  if (congMatch) {
    try {
      const a = asBigInt(evalMathAst(parseMathAst(tokenizeMathExpr(congMatch[1]))));
      const b = asBigInt(evalMathAst(parseMathAst(tokenizeMathExpr(congMatch[2]))));
      const m = asBigInt(evalMathAst(parseMathAst(tokenizeMathExpr(congMatch[3]))));
      if (m <= 0n) return null;
      const rem = ((a - b) % m + m) % m;
      const holds = rem === 0n;
      return {
        verified: true,
        status: holds ? "verified" : "falsified",
        kind: "congruence",
        expression: `${a} ≡ ${b} (mod ${m})`,
        answer: holds ? "true (residual 0)" : `false (residual ${rem} mod ${m})`,
        residual: rem.toString(),
        detail: `(${a} - ${b}) mod ${m} = ${rem}`,
      };
    } catch {
      return null;
    }
  }

  // 4. Primality natural-language shorthand (`is 1681 prime?` / `1681 是素数吗`)
  const primeQ = raw.match(/^(?:is\s+(\d+)\s+prime|(\d+)\s*(?:是素数吗|是质数吗|是否为素数))\s*[？?]?$/i);
  if (primeQ) {
    const n = BigInt(primeQ[1] || primeQ[2]);
    const ok = bgIsPrime(n);
    const fs = ok || n < 2n ? [] : bgFactorize(n);
    return {
      verified: true,
      status: ok ? "verified" : "falsified",
      kind: "primality",
      expression: `is_prime(${n})`,
      answer: ok ? `true (${n} is prime)` : `false (${n} = ${fs.join(" × ")})`,
      residual: "0",
      detail: ok ? "Miller-Rabin deterministic witness check passed" : `composite factorization: ${fs.join(" * ")}`,
    };
  }

  // 5. General expression / comparison / 1-var equation solver
  const stripped = tryStripQuestionWrapper(raw);
  if (!stripped) return null;
  const norm = normalizeMathChars(stripped);

  const cmp = norm.match(/^(.+?)(==|!=|<=|>=|=|<|>)(.+)$/);
  if (cmp) {
    const lhsRaw = cmp[1].trim();
    const op = cmp[2];
    const rhsRaw = cmp[3].trim();
    const lToks = tokenizeMathExpr(lhsRaw);
    const rToks = tokenizeMathExpr(rhsRaw);
    if (!lToks || !rToks || !lToks.length || !rToks.length) return null;
    try {
      const lAst = parseMathAst(lToks);
      const rAst = parseMathAst(rToks);
      const vars = collectAstVars(lAst);
      collectAstVars(rAst, vars);

      if (vars.size === 0) {
        const lv = evalMathAst(lAst);
        const rv = evalMathAst(rAst);
        const res = compareValues(lv, rv, op);
        return {
          verified: true,
          status: res.holds ? "verified" : "falsified",
          kind: "comparison",
          expression: `${lhsRaw} ${op} ${rhsRaw}`,
          answer: res.holds
            ? `true (${formatEvalVal(lv)} ${op} ${formatEvalVal(rv)})`
            : `false (${formatEvalVal(lv)} vs ${formatEvalVal(rv)}, residual ${res.residual})`,
          residual: res.residual,
          detail: `lhs=${formatEvalVal(lv)} · rhs=${formatEvalVal(rv)} · residual=${res.residual}`,
        };
      }
      if (vars.size === 1 && (op === "=" || op === "==")) {
        const vName = Array.from(vars)[0];
        const solved = trySolveSingleVarPolynomial(lAst, rAst, vName);
        if (!solved) return null;
        if (solved.kind === "identity") {
          return {
            verified: true,
            status: "verified",
            kind: "equation",
            expression: `${lhsRaw} = ${rhsRaw}`,
            answer: `identity (holds for all ${vName})`,
            residual: "0",
            detail: `polynomial difference identically 0`,
          };
        }
        if (solved.kind === "contradiction") {
          return {
            verified: true,
            status: "falsified",
            kind: "equation",
            expression: `${lhsRaw} = ${rhsRaw}`,
            answer: `no solution (contradiction, residual ${solved.residual})`,
            residual: solved.residual,
            detail: `constant nonzero difference ${solved.residual}`,
          };
        }
        if (solved.kind === "no_real_roots") {
          return {
            verified: true,
            status: "verified",
            kind: "equation",
            expression: `${lhsRaw} = ${rhsRaw}`,
            answer: `no real roots (discriminant Δ = ${solved.discriminant} < 0)`,
            residual: "0",
            detail: `quadratic Δ=${solved.discriminant}`,
          };
        }
        const solText = solved.solutions.map((s) => `${vName} = ${s}`).join(", ");
        return {
          verified: true,
          status: "verified",
          kind: "equation",
          expression: `${lhsRaw} = ${rhsRaw}`,
          answer: solText,
          solutions: solved.solutions,
          residual: solved.residual,
          detail: `degree-${solved.degree} solver · back-substitution residual=${solved.residual}`,
        };
      }
      return null;
    } catch {
      return null;
    }
  }

  // Require at least one operator or known math function call so bare numbers/words stay out of verifier
  const hasMathOp = /[+\-*/%^!&|<>]|\b(?:mod)\b/i.test(norm) || /[a-z_][a-z0-9_]*\s*\(/i.test(norm);
  if (!hasMathOp) return null;
  // Reject natural-language sentences containing leftover CJK/non-math tokens
  const toks = tokenizeMathExpr(norm);
  if (!toks || toks.length < 2) return null;
  try {
    const ast = parseMathAst(toks);
    if (collectAstVars(ast).size > 0) return null;
    const val = evalMathAst(ast);
    const formatted = formatEvalVal(val);
    return {
      verified: true,
      status: val.kind === "bool" ? (val.v ? "verified" : "falsified") : "verified",
      kind: "arithmetic",
      expression: norm,
      answer: formatted,
      residual: "0",
      detail: `recursive-descent AST exact evaluation (${val.kind}) · zero eval`,
    };
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------
// 3. IndexedDB Persistence Layer (with graceful in-memory fallback)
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
      if (!db.objectStoreNames.contains("sdmem_shards")) db.createObjectStore("sdmem_shards", { keyPath: "id" });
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
// 4. LocalBrowserBrain Cognitive Engine (runs in Web Worker or Node tests)
// ---------------------------------------------------------------------------

function formatSymbolicReply(sym, loc) {
  if (sym.kind === "universal_invariant") {
    if (sym.status === "falsified") {
      return loc === "en"
        ? `Counterexample found for ${sym.expression}: ${sym.answer}.`
        : loc === "ja"
          ? `${sym.expression} の反例を検出しました：${sym.answer}。`
          : `已证伪 ${sym.expression}：${sym.answer}。`;
    }
    return loc === "en"
      ? `Verified ${sym.expression}: ${sym.answer}.`
      : loc === "ja"
        ? `${sym.expression} を検証済み：${sym.answer}。`
        : `已验证 ${sym.expression}：在区间内全部 ${sym.checkedCount} 个整数上成立（0 反例）。`;
  }
  if (sym.kind === "sequence") {
    return loc === "en"
      ? `Next term for [${sym.expression}] is ${sym.answer} (verified degree-${sym.degree} finite-difference polynomial, residual 0).`
      : loc === "ja"
        ? `数列 [${sym.expression}] の次項は ${sym.answer}（${sym.degree} 次有限差分検証済み、残差 0）。`
        : `数列 [${sym.expression}] 的下一项为 ${sym.answer}（${sym.degree} 阶有限差分验证通过，残差 0）。`;
  }
  if (sym.kind === "equation") {
    return loc === "en"
      ? `Verified solution for ${sym.expression}: ${sym.answer} (residual ${sym.residual}).`
      : loc === "ja"
        ? `${sym.expression} の検証済み解：${sym.answer}（残差 ${sym.residual}）。`
        : `方程 ${sym.expression} 验证结果：${sym.answer}（回代残差 ${sym.residual}）。`;
  }
  if (sym.kind === "comparison" || sym.kind === "congruence" || sym.kind === "primality") {
    return loc === "en"
      ? `${sym.expression} → ${sym.answer}.`
      : loc === "ja"
        ? `${sym.expression} → ${sym.answer}。`
        : `符号校验 ${sym.expression} → ${sym.answer}。`;
  }
  return `${sym.expression} = ${sym.answer}`;
}

function formatGroundedShardReply(hits, ppr, loc) {
  const top = hits[0];
  const m = top.metadata || {};
  const body =
    loc === "zh" && m.summary_zh
      ? String(m.summary_zh)
      : String(m.summary || m.summary_zh || m.title || top.conceptId);
  const title = m.title ? String(m.title) : top.conceptId;
  const citation = `${top.shardId}/${top.conceptId} · sim=${top.similarity.toFixed(2)}`;
  const secondary = hits
    .slice(1, 3)
    .filter((h) => h.similarity >= DEFAULT_MIN_SHARD_SCORE)
    .map((h) => `${h.metadata?.title || h.conceptId} (${h.similarity.toFixed(2)})`);
  const pprChain = ppr.slice(0, 4).map((p) => p.concept);

  const lines = [body];
  if (loc === "en") {
    lines.push(`Source: ${title} [${citation}]`);
    if (secondary.length) lines.push(`Related shards: ${secondary.join(" · ")}`);
    if (pprChain.length) lines.push(`HippoRAG PPR multi-hop: ${pprChain.join(" → ")}`);
  } else if (loc === "ja") {
    lines.push(`根拠：${title} [${citation}]`);
    if (secondary.length) lines.push(`関連エントリ：${secondary.join(" · ")}`);
    if (pprChain.length) lines.push(`HippoRAG 多段拡散：${pprChain.join(" → ")}`);
  } else {
    lines.push(`依据：${title} [${citation}]`);
    if (secondary.length) lines.push(`关联条目：${secondary.join(" · ")}`);
    if (pprChain.length) lines.push(`HippoRAG 多跳扩展：${pprChain.join(" → ")}`);
  }
  return lines.join("\n");
}

function formatKnowledgeGapReply(missingConcepts, shardSummary, episodicCount, loc, gapId) {
  const terms = missingConcepts.map((c) => `「${c}」`).join("、");
  const termsEn = missingConcepts.map((c) => `“${c}”`).join(", ");
  const sc = shardSummary.shardCount;
  const rc = shardSummary.totalRecords;
  if (loc === "en") {
    return (
      `Knowledge gap: no verified symbolic rule or high-confidence evidence covers ${termsEn} ` +
      `(mounted ${sc} SDMEM001 shard${sc === 1 ? "" : "s"} / ${rc} slots, ${episodicCount} episodic slots). ` +
      `Queued background Genesis shard ingestion & discovery cycle (${gapId}); this thread will update automatically once grounded.`
    );
  }
  if (loc === "ja") {
    return (
      `知識ギャップ：${terms} を高信頼に裏付ける検証済み規則または記憶エントリが現在のマウント範囲に見つかりませんでした` +
      `（マウント済み SDMEM001 ${sc} シャード / ${rc} スロット、エピソード ${episodicCount} 件）。` +
      `バックグラウンドの Genesis シャード取得・探索キュー（${gapId}）へ登録済みです。根拠が揃い検証でき次第、自動で追記します。`
    );
  }
  return (
    `知识缺口：当前已挂载的 ${sc} 个 SDMEM001 分片（${rc} 条概念槽位）与 ${episodicCount} 条情景记忆中，` +
    `尚无覆盖 ${terms} 的高置信度依据，也无法归约为可验证的符号命题。` +
    `已将该缺口自动加入后台 Genesis 分片拉取与自省队列（${gapId}），待补齐并校验通过后会主动回填结果。`
  );
}

export class LocalBrowserBrain {
  constructor({ storageRoot = null } = {}) {
    this._injectedStorageRoot = storageRoot;
    this.db = null;
    this.storageMode = "memory";
    this.anchors = new Map();
    this.slots = new Map();
    this.edges = new Map();
    this.dialogue = [];
    this.learningQueue = []; // { id, query, locale, missingConcepts, enqueuedAt, attempts, status }
    this.resolvedGaps = [];
    this.corticalState = new Float32Array(64);
    this.shardStore = null;
    this.meta = {
      worldModelVer: 1,
      hlcCounter: 0,
      sleepCycles: 0,
      cycleCount: 0,
      learningCycles: 0,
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
        if (m.key === "learningQueue" && Array.isArray(m.value)) {
          this.learningQueue = m.value.slice(-32);
        } else {
          this.meta[m.key] = m.value;
        }
      }
      for (const a of ancRows) {
        try {
          unpackAnchor30B(base64ToBytes(a.raw_b64));
          this.anchors.set(a.id, a);
        } catch {
          // Fail-closed: skip corrupted anchor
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

    this.shardStore = new OpfsShardStore({
      storageRoot: this._injectedStorageRoot,
      idbPutFn: this.db ? (row) => idbPut(this.db, "sdmem_shards", row) : null,
      idbGetAllFn: this.db ? () => idbGetAll(this.db, "sdmem_shards") : null,
    });
    await this.shardStore.init();
    for (const shard of this.shardStore.shards.values()) {
      await this._indexShardIntoGraph(shard, false);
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
    if (key !== "learningQueue") this.meta[key] = value;
    if (this.db) {
      await idbPut(this.db, "meta", { key, value }).catch(() => {});
    }
  }

  async _indexShardIntoGraph(shard, persist = true) {
    const groups = shard.extractConceptGroups(512);
    let added = 0;
    for (const grp of groups) {
      const before = this.edgeCount();
      await this._linkConcepts(grp, 0.75, persist);
      added += Math.max(0, this.edgeCount() - before);
    }
    return added;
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

  async _linkConcepts(concepts, weightDelta = 1.0, persist = true) {
    const touched = new Set();
    const limit = Math.min(concepts.length, 10);
    for (let i = 0; i < limit; i++) {
      const a = concepts[i];
      if (!this.edges.has(a)) this.edges.set(a, new Map());
      for (let j = i + 1; j < limit; j++) {
        const b = concepts[j];
        if (a === b) continue;
        if (!this.edges.has(b)) this.edges.set(b, new Map());
        const ma = this.edges.get(a);
        const mb = this.edges.get(b);
        ma.set(b, Number(((ma.get(b) || 0) + weightDelta).toFixed(3)));
        mb.set(a, Number(((mb.get(a) || 0) + weightDelta).toFixed(3)));
        touched.add(a);
        touched.add(b);
      }
    }
    if (persist && this.db) {
      for (const node of touched) {
        const neighbors = Object.fromEntries(this.edges.get(node).entries());
        await idbPut(this.db, "edges", { node, neighbors }).catch(() => {});
      }
    }
  }

  /** Verify SHA-256 + binary format, persist into OPFS/IDB, and index into HippoRAG graph. */
  async ingestShardBytes(id, rawBytes, { expectedSha256 = "", source = "stream" } = {}) {
    if (!this.initialized) await this.init();
    const bytes = typeof rawBytes === "string" ? base64ToBytes(rawBytes) : rawBytes;
    const { shard, entry } = await this.shardStore.putShard(id, bytes, { expectedSha256, source });
    const graphEdgesAdded = await this._indexShardIntoGraph(shard, true);
    return { ok: true, entry, graphEdgesAdded, status: this.status() };
  }

  /** Stream any unmounted shards listed in a Genesis or local-daemon manifest into OPFS. */
  async ingestManifest({
    manifestUrl = "",
    manifestData = null,
    fetchImpl = null,
    inlineShards = null,
    source = "genesis",
  } = {}) {
    if (!this.initialized) await this.init();
    const fn = fetchImpl || (typeof fetch === "function" ? fetch : null);
    let manifest = manifestData;
    if (!manifest && manifestUrl && fn) {
      const resp = await fn(manifestUrl, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status} loading shard manifest`);
      manifest = await resp.json();
    }
    const list = Array.isArray(manifest?.shards) ? manifest.shards : [];
    const ingested = [];
    const skipped = [];
    const errors = [];

    for (const item of list) {
      if (!item || !item.id) continue;
      const expectedSha = String(item.sha256 || "");
      if (this.shardStore.hasShard(item.id, expectedSha)) {
        skipped.push(item.id);
        continue;
      }
      try {
        if (inlineShards && inlineShards[item.id]) {
          const b = typeof inlineShards[item.id] === "string"
            ? base64ToBytes(inlineShards[item.id])
            : inlineShards[item.id];
          const res = await this.ingestShardBytes(item.id, b, { expectedSha256: expectedSha, source });
          ingested.push(res.entry);
          continue;
        }
        const rawUrl = String(item.url || "");
        if (!rawUrl || !fn) continue;
        const resolvedUrl = manifestUrl && !/^https?:\/\//i.test(rawUrl)
          ? new URL(rawUrl, manifestUrl).toString()
          : rawUrl;
        const { shard, entry } = await this.shardStore.streamFromUrl(item.id, resolvedUrl, {
          expectedSha256: expectedSha,
          source,
          fetchImpl: fn,
        });
        await this._indexShardIntoGraph(shard, true);
        ingested.push(entry);
      } catch (err) {
        errors.push({ id: item.id, error: err?.message || String(err) });
      }
    }
    return { ok: true, ingested, skipped, errors, status: this.status() };
  }

  /** Retrieve top-k matching 16K VSA episodic slots, OPFS SDMEM001 v2 hits, and HippoRAG PPR paths. */
  retrieve(
    queryText,
    {
      topK = 4,
      minScore = DEFAULT_MIN_EPISODIC_SCORE,
      minShardScore = DEFAULT_MIN_SHARD_SCORE,
      probeK = 16,
    } = {},
  ) {
    const q = projectTextVSA16K(queryText);
    const hits = [];
    if (q.activeIndices.length > 0) {
      for (const slot of this.slots.values()) {
        const idx = decodeDeltaVarint(base64ToBytes(slot.dv_b64));
        const inter = sparseIntersectionCount(q.activeIndices, idx);
        const jaccard = inter / Math.max(1, q.activeIndices.length + idx.length - inter);
        const cos = slot.proj64_arr ? cosine64(q.proj64, slot.proj64_arr) : 0;
        const sim = Math.max(jaccard * 1.25, 0.58 * jaccard + 0.42 * Math.max(0, cos));
        if (sim >= minScore && inter >= DEFAULT_MIN_EPISODIC_BITS) {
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

    const shardRes = this.shardStore
      ? this.shardStore.queryAll(queryText, { topK, probeK, minScore: minShardScore })
      : { hits: [], slotsScanned: 0, totalVirtualSlots: 0, mountedShards: 0, totalRecords: 0 };

    const seedConcepts = [...q.concepts];
    for (const sh of shardRes.hits.slice(0, 2)) {
      if (Array.isArray(sh.metadata?.tags)) {
        for (const tg of sh.metadata.tags) seedConcepts.push(String(tg).toLowerCase());
      }
    }
    const ppr = runHippoPPR(seedConcepts, this.edges, { topK: 5 });
    return { query: q, hits: hits.slice(0, topK), shardHits: shardRes.hits, shardMeta: shardRes, ppr };
  }

  /** Write a genuine 30B CRC-16 HippocampalAnchor + optional 16K sparse VSA slot to IndexedDB. */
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

  async _enqueueKnowledgeGap(query, missingConcepts, locale) {
    const cleanQ = cleanTurn(query);
    const existing = this.learningQueue.find((g) => g.status === "queued" && cleanTurn(g.query) === cleanQ);
    if (existing) return existing;
    const gapId = `gap-${shortDigestHex(new TextEncoder().encode(`${cleanQ}:${Date.now()}`)).slice(0, 6)}`;
    const item = {
      id: gapId,
      query,
      locale,
      missingConcepts,
      enqueuedAt: Date.now(),
      attempts: 0,
      status: "queued",
    };
    this.learningQueue.push(item);
    if (this.learningQueue.length > 32) this.learningQueue = this.learningQueue.slice(-32);
    await this._saveMeta("learningQueue", this.learningQueue);
    return item;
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

  /**
   * Execute one genuine cognitive turn (ZERO hardcoded Q&A phrase tables, ZERO DB-receipt stubs).
   * Outcomes: `verified_symbolic` | `grounded_recall` | `alias_hit` | `fuzzy_suggest` | `knowledge_gap`.
   */
  async processTurn(
    rawText,
    {
      locale = "zh",
      contextCues = [],
      confirmedAliases = {},
      minShardScore = DEFAULT_MIN_SHARD_SCORE,
      minEpisodicScore = DEFAULT_MIN_EPISODIC_SCORE,
    } = {},
  ) {
    if (!this.initialized) await this.init();
    const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
    const text = String(rawText || "").trim();
    const clean = cleanTurn(text);
    const loc = locale === "en" || locale === "ja" ? locale : "zh";

    // Stage 1: Deterministic recursive-descent AST symbolic & math verification
    const sym = verifySymbolicQuery(text);
    if (sym) {
      const { anchor, proj } = await this.remember(
        `${sym.expression} => ${sym.answer}`,
        { modality: 2, consolidation: 3, saveSlot: true },
      );
      const elapsedMs = Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2));
      const reply = formatSymbolicReply(sym, loc);
      return {
        intent: "verified_symbolic",
        verified: true,
        verification: sym,
        reply,
        fuzzyCandidate: null,
        anchor,
        hits: [],
        shardHits: [],
        ppr: [],
        gap: null,
        traces: [
          { title: `Symbolic AST Verifier (${sym.kind})`, detail: `${sym.detail} · status=${sym.status} · ${elapsedMs} ms` },
          {
            title: "30B HippocampalAnchor",
            detail: `id=${anchor.id} · CRC-16=0x${anchor.crc16.toString(16).padStart(4, "0").toUpperCase()} · active=${proj.activeIndices.length}/${VSA_DIM}`,
          },
        ],
        status: this.status(),
        elapsedMs,
      };
    }

    // Stage 2: Explicit user-confirmed local alias lookup
    if (clean && confirmedAliases[clean]) {
      const target = confirmedAliases[clean];
      const reply =
        loc === "en"
          ? `${text} → ${target.canonical}: ${target.description}`
          : loc === "ja"
            ? `${text} → ${target.canonical}：${target.description}`
            : `${text} → ${target.canonical}：${target.description}`;
      return {
        intent: "alias_hit",
        verified: true,
        reply,
        fuzzyCandidate: null,
        anchor: null,
        hits: [],
        shardHits: [],
        ppr: [],
        gap: null,
        traces: [{ title: "Confirmed Local Alias", detail: `${clean} -> ${target.canonical}` }],
        status: this.status(),
        elapsedMs: Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2)),
      };
    }

    // Stage 3: Pre-write retrieval across OPFS SDMEM001 v2 shards + 16K VSA episodic slots + HippoRAG PPR
    const recalled = this.retrieve(text, {
      topK: 4,
      minScore: minEpisodicScore,
      minShardScore,
    });
    const episodicHits = recalled.hits.filter((h) => cleanTurn(h.text) !== clean);
    const shardHits = recalled.shardHits.filter((h) => h.similarity >= minShardScore && h.matchedTokens >= 1);
    const settle = this._settleRecurrent(recalled.query.proj64, 5);
    const shardSummary = this.shardStore.summary();

    // High-confidence SDMEM001 v2 grounded recall
    if (shardHits.length > 0) {
      const { anchor, proj } = await this.remember(text, { modality: 0, consolidation: 2, saveSlot: true });
      const elapsedMs = Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2));
      const reply = formatGroundedShardReply(shardHits, recalled.ppr, loc);
      const traces = [
        {
          title: `SDMEM001 v2 Recall (${shardSummary.backend.toUpperCase()})`,
          detail: shardHits.map((h) => `${h.shardId}/${h.conceptId}(sim=${h.similarity}, cos=${h.vectorCosine}, tok=${h.matchedTokens})`).join(" · "),
        },
        {
          title: `16K VSA Settling (${this.storageMode})`,
          detail: `active=${proj.activeIndices.length}/${VSA_DIM} · delta=${proj.deltaVarint.length} B · ${settle.steps} steps · ${elapsedMs} ms`,
        },
        {
          title: "30B HippocampalAnchor",
          detail: `id=${anchor.id} · CRC-16=0x${anchor.crc16.toString(16).padStart(4, "0").toUpperCase()}`,
        },
      ];
      if (recalled.ppr.length) {
        traces.push({
          title: "HippoRAG PPR Multi-Hop",
          detail: recalled.ppr.map((p) => `${p.concept}(${p.score})`).join(" · "),
        });
      }
      return {
        intent: "grounded_recall",
        verified: false,
        reply,
        fuzzyCandidate: null,
        anchor,
        hits: episodicHits,
        shardHits,
        ppr: recalled.ppr,
        gap: null,
        traces,
        status: this.status(),
        elapsedMs,
      };
    }

    // High-confidence non-self prior episodic memory recall
    if (episodicHits.length > 0) {
      const top = episodicHits[0];
      const { anchor, proj } = await this.remember(text, { modality: 0, consolidation: 1, saveSlot: true });
      const elapsedMs = Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2));
      const pprChain = recalled.ppr.slice(0, 4).map((p) => p.concept);
      const replyParts = [
        loc === "en"
          ? `Grounded in prior local memory [episodic/${top.id.slice(0, 8)} · sim=${top.similarity.toFixed(2)}, ${top.overlapBits} shared 16K bits]: “${top.text.slice(0, 240)}”`
          : loc === "ja"
            ? `ローカル記憶の関連根拠 [episodic/${top.id.slice(0, 8)} · sim=${top.similarity.toFixed(2)}]：「${top.text.slice(0, 220)}」`
            : `命中历史情景记忆依据 [episodic/${top.id.slice(0, 8)} · sim=${top.similarity.toFixed(2)}，共享 ${top.overlapBits} 维]：「${top.text.slice(0, 220)}」`,
      ];
      if (pprChain.length) {
        replyParts.push(
          loc === "en"
            ? `HippoRAG PPR multi-hop: ${pprChain.join(" → ")}`
            : loc === "ja"
              ? `HippoRAG 多段拡散：${pprChain.join(" → ")}`
              : `HippoRAG 多跳扩展：${pprChain.join(" → ")}`,
        );
      }
      const traces = [
        {
          title: "16K Associative Recall",
          detail: episodicHits.map((h) => `${h.id.slice(0, 8)}(sim=${h.similarity}, bits=${h.overlapBits})`).join(" · "),
        },
        {
          title: `16K VSA Settling (${this.storageMode})`,
          detail: `active=${proj.activeIndices.length}/${VSA_DIM} · ${settle.steps} steps · ${elapsedMs} ms`,
        },
        {
          title: "30B HippocampalAnchor",
          detail: `id=${anchor.id} · CRC-16=0x${anchor.crc16.toString(16).padStart(4, "0").toUpperCase()}`,
        },
      ];
      return {
        intent: "grounded_recall",
        verified: false,
        reply: replyParts.join("\n"),
        fuzzyCandidate: null,
        anchor,
        hits: episodicHits,
        shardHits: [],
        ppr: recalled.ppr,
        gap: null,
        traces,
        status: this.status(),
        elapsedMs,
      };
    }

    // Stage 4: Guarded 3-channel phonetic/subword/context fuzzy recall (only when ungrounded, requires user confirmation)
    const fuzzy = fuzzyRecall(text, contextCues);
    if (fuzzy.length) {
      const top = fuzzy[0];
      const reply =
        loc === "en"
          ? `Uncertain reference “${text}” → candidate ${top.canonical} (${top.description}, score ${top.score}). Confirm to bind locally.`
          : loc === "ja"
            ? `「${text}」の候補：${top.canonical}（${top.description}、score=${top.score}）。確認後にローカルへ紐付けます。`
            : `待确认候选：「${text}」→ ${top.canonical}（${top.description}，score=${top.score}），确认后才会在本机绑定。`;
      return {
        intent: "fuzzy_suggest",
        verified: false,
        reply,
        fuzzyCandidate: { query: clean, displayQuery: text, canonical: top.canonical, description: top.description },
        anchor: null,
        hits: [],
        shardHits: [],
        ppr: [],
        gap: null,
        traces: fuzzy.map((c, idx) => ({
          title: `#${idx + 1} ${c.canonical} · ${c.score}`,
          detail: `Phonetic=${c.phonetic} · Subword=${c.subword} · Context=${c.context}`,
        })),
        status: this.status(),
        elapsedMs: Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2)),
      };
    }

    // Stage 5: Honest Knowledge Gap — record 30B anchor silently in traces, DO NOT emit a DB receipt,
    // and enqueue an autonomous background shard-fetch / discovery learning cycle.
    const missingConcepts = extractMissingConceptLabels(text);
    const saveAsEpisode = text.length >= 16 && missingConcepts.length >= 2;
    const { anchor, proj } = await this.remember(text, { modality: 0, consolidation: 1, saveSlot: saveAsEpisode });
    const gap = await this._enqueueKnowledgeGap(text, missingConcepts, loc);
    const elapsedMs = Number((((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0)).toFixed(2));
    const reply = formatKnowledgeGapReply(missingConcepts, shardSummary, this.slots.size, loc, gap.id);

    const traces = [
      {
        title: "Knowledge Gap Enqueued",
        detail: `id=${gap.id} · missing=[${missingConcepts.join(", ")}] · shards=${shardSummary.shardCount} (${shardSummary.totalRecords} slots, ${shardSummary.backend}) · threshold=${minShardScore}`,
      },
      {
        title: `16K VSA Settling (${this.storageMode})`,
        detail: `active=${proj.activeIndices.length}/${VSA_DIM} · surprise=${settle.surprise} · ${settle.steps} steps · ${elapsedMs} ms`,
      },
      {
        title: "30B HippocampalAnchor (silent)",
        detail: `id=${anchor.id} · CRC-16=0x${anchor.crc16.toString(16).padStart(4, "0").toUpperCase()} · total=${this.anchors.size}`,
      },
    ];
    return {
      intent: "knowledge_gap",
      verified: false,
      reply,
      fuzzyCandidate: null,
      anchor,
      hits: [],
      shardHits: [],
      ppr: recalled.ppr,
      gap,
      traces,
      status: this.status(),
      elapsedMs,
    };
  }

  /**
   * Autonomous background learning cycle:
   *   1. Stream any unmounted Genesis and/or local-daemon `SDMEM001` v2 shards into OPFS.
   *   2. Consolidate concept graph edges if new shards arrived.
   *   3. Re-evaluate every queued `knowledge_gap` against the updated shards & verifier.
   *   4. Emit proactive `gap_resolved` updates ONLY for gaps that now cross strict thresholds.
   */
  async runLearningCycle({
    manifestUrl = "",
    manifestData = null,
    localDaemonBase = "",
    fetchImpl = null,
    inlineShards = null,
    minShardScore = DEFAULT_MIN_SHARD_SCORE,
  } = {}) {
    if (!this.initialized) await this.init();
    this.meta.learningCycles = Number(this.meta.learningCycles || 0) + 1;
    const allIngested = [];
    const errors = [];

    if (manifestData || manifestUrl) {
      try {
        const res = await this.ingestManifest({
          manifestUrl,
          manifestData,
          fetchImpl,
          inlineShards,
          source: "genesis",
        });
        allIngested.push(...res.ingested);
        errors.push(...res.errors);
      } catch (err) {
        errors.push({ id: "genesis-manifest", error: err?.message || String(err) });
      }
    }

    if (localDaemonBase) {
      try {
        const cleanBase = String(localDaemonBase).replace(/\/+$/, "");
        const res = await this.ingestManifest({
          manifestUrl: `${cleanBase}/api/local/shards`,
          fetchImpl,
          source: "local-daemon",
        });
        allIngested.push(...res.ingested);
        errors.push(...res.errors);
      } catch (err) {
        errors.push({ id: "local-daemon-shards", error: err?.message || String(err) });
      }
    }

    if (allIngested.length > 0) {
      await this.runSyntheticSleep();
    }

    const resolved = [];
    for (const gap of this.learningQueue) {
      if (gap.status !== "queued") continue;
      gap.attempts = Number(gap.attempts || 0) + 1;
      const loc = gap.locale === "en" || gap.locale === "ja" ? gap.locale : "zh";
      const sym = verifySymbolicQuery(gap.query);
      if (sym) {
        gap.status = "resolved";
        gap.resolvedAt = Date.now();
        const evt = {
          type: "gap_resolved",
          gapId: gap.id,
          query: gap.query,
          intent: "verified_symbolic",
          reply: formatSymbolicReply(sym, loc),
          traces: [{ title: `Background Gap Resolved (${gap.id})`, detail: sym.detail }],
        };
        resolved.push(evt);
        this.resolvedGaps.push(evt);
        continue;
      }

      const rec = this.retrieve(gap.query, { topK: 3, minShardScore });
      const hits = rec.shardHits.filter((h) => h.similarity >= minShardScore && h.matchedTokens >= 1);
      if (hits.length > 0) {
        gap.status = "resolved";
        gap.resolvedAt = Date.now();
        const body = formatGroundedShardReply(hits, rec.ppr, loc);
        const prefix =
          loc === "en"
            ? `Resolved background knowledge gap (${gap.id}) for “${gap.query}”:\n`
            : loc === "ja"
              ? `バックグラウンド探索で「${gap.query}」（${gap.id}）の根拠を補完しました：\n`
              : `后台分片挂载完成，已补齐「${gap.query}」（${gap.id}）的知识缺口：\n`;
        const evt = {
          type: "gap_resolved",
          gapId: gap.id,
          query: gap.query,
          intent: "grounded_recall",
          shardHits: hits,
          ppr: rec.ppr,
          reply: prefix + body,
          traces: [
            {
              title: `Background Gap Resolved (${gap.id})`,
              detail: hits.map((h) => `${h.shardId}/${h.conceptId}(sim=${h.similarity})`).join(" · "),
            },
          ],
        };
        resolved.push(evt);
        this.resolvedGaps.push(evt);
      }
    }

    await Promise.all([
      this._saveMeta("learningCycles", this.meta.learningCycles),
      this._saveMeta("learningQueue", this.learningQueue),
    ]);

    return {
      ok: true,
      ingested: allIngested,
      resolved,
      pendingCount: this.learningQueue.filter((g) => g.status === "queued").length,
      errors,
      status: this.status(),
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
        if (w >= 1.5) {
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
    const shardSummary = this.shardStore
      ? this.shardStore.summary()
      : { backend: "memory", shardCount: 0, totalRecords: 0, totalBytes: 0, shards: [] };
    return {
      ok: true,
      storageMode: this.storageMode,
      shardBackend: shardSummary.backend,
      shardCount: shardSummary.shardCount,
      shardRecords: shardSummary.totalRecords,
      shardBytes: shardSummary.totalBytes,
      shards: shardSummary.shards,
      pendingGaps: this.learningQueue.filter((g) => g.status === "queued").length,
      resolvedGapCount: this.learningQueue.filter((g) => g.status === "resolved").length,
      learningCycles: Number(this.meta.learningCycles || 0),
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
// 5. Web Worker RPC Bridge (active ONLY inside DedicatedWorkerGlobalScope)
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
          case "ingest_shard":
            result = await brain.ingestShardBytes(payload.id, payload.bytes, payload);
            break;
          case "ingest_manifest":
            result = await brain.ingestManifest(payload);
            break;
          case "learning_cycle":
            result = await brain.runLearningCycle(payload);
            break;
          case "learning_queue":
            result = { queue: brain.learningQueue, status: brain.status() };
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
