/**
 * SecDogie — Pure-JS Bit-Exact `SDMEM001` v2 Binary Shard Reader/Writer,
 * RFC 7693 BLAKE2b (with personalization), and OPFS Streaming Store.
 *
 * Bit-for-bit compatible with:
 *   - `citadel/secdogie_citadel/cortex/memory_layer.py` (`StreamingShardWriter`, `MmapMemoryShard`, `_hash_vec`)
 *   - `ios/SecDogieLife/Sources/SecDogieLife/MmapMemoryShard.swift` & `Blake2b.swift`
 *
 * Zero external npm dependencies; runs inside Web Workers, browser main thread,
 * single-file HTML bundle (`docs/index.html`), and Node.js `node --test`.
 */
import { packTernary5In1, unpackTernary5In1 } from "./coral-engine.js";

export const SDMEM_MAGIC = "SDMEM001";
export const SDMEM_HEADER_BYTES = 44; // <8sIIIIIIIQ
const U64_MASK = 0xffffffffffffffffn;
const UTF8_ENC = new TextEncoder();
const UTF8_DEC = new TextDecoder("utf-8", { fatal: false });

// ---------------------------------------------------------------------------
// 1. RFC 7693 BLAKE2b (64-bit ARX, full personalization support)
// ---------------------------------------------------------------------------

const BLAKE2B_IV = [
  0x6a09e667f3bcc908n, 0xbb67ae8584caa73bn,
  0x3c6ef372fe94f82bn, 0xa54ff53a5f1d36f1n,
  0x510e527fade682d1n, 0x9b05688c2b3e6c1fn,
  0x1f83d9abfb41bd6bn, 0x5be0cd19137e2179n,
];

const BLAKE2B_SIGMA = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
  [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
  [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
  [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
  [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
  [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
  [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
  [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
  [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
  [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
];

function rotr64(x, n) {
  const b = BigInt(n);
  return ((x >> b) | (x << (64n - b))) & U64_MASK;
}

function readU64LE(bytes, off) {
  let v = 0n;
  for (let i = 7; i >= 0; i--) {
    v = (v << 8n) | BigInt(bytes[off + i]);
  }
  return v;
}

function blake2bCompress(h, block, tLo, tHi, isLast) {
  const v = new Array(16);
  for (let i = 0; i < 8; i++) {
    v[i] = h[i];
    v[i + 8] = BLAKE2B_IV[i];
  }
  v[12] ^= tLo;
  v[13] ^= tHi;
  if (isLast) v[14] ^= U64_MASK;

  const m = new Array(16);
  for (let i = 0; i < 16; i++) {
    m[i] = readU64LE(block, i * 8);
  }

  for (let r = 0; r < 12; r++) {
    const s = BLAKE2B_SIGMA[r % 10];
    const G = (a, b, c, d, x, y) => {
      v[a] = (v[a] + v[b] + x) & U64_MASK;
      v[d] = rotr64(v[d] ^ v[a], 32);
      v[c] = (v[c] + v[d]) & U64_MASK;
      v[b] = rotr64(v[b] ^ v[c], 24);
      v[a] = (v[a] + v[b] + y) & U64_MASK;
      v[d] = rotr64(v[d] ^ v[a], 16);
      v[c] = (v[c] + v[d]) & U64_MASK;
      v[b] = rotr64(v[b] ^ v[c], 63);
    };
    G(0, 4, 8, 12, m[s[0]], m[s[1]]);
    G(1, 5, 9, 13, m[s[2]], m[s[3]]);
    G(2, 6, 10, 14, m[s[4]], m[s[5]]);
    G(3, 7, 11, 15, m[s[6]], m[s[7]]);
    G(0, 5, 10, 15, m[s[8]], m[s[9]]);
    G(1, 6, 11, 12, m[s[10]], m[s[11]]);
    G(2, 7, 8, 13, m[s[12]], m[s[13]]);
    G(3, 4, 9, 14, m[s[14]], m[s[15]]);
  }
  for (let i = 0; i < 8; i++) {
    h[i] ^= v[i] ^ v[i + 8];
  }
}

/**
 * Pure-JS RFC 7693 BLAKE2b supporting `digestSize` (1..64) and `person` (0..16 bytes).
 * Matches Python `hashlib.blake2b(data, digest_size=digestSize, person=person).digest()`.
 */
export function blake2b(input, { digestSize = 16, person = null, salt = null } = {}) {
  if (digestSize < 1 || digestSize > 64) {
    throw new RangeError(`blake2b digestSize must be 1..64, got ${digestSize}`);
  }
  const data = typeof input === "string" ? UTF8_ENC.encode(input) : new Uint8Array(input);
  const param = new Uint8Array(64);
  param[0] = digestSize;
  param[1] = 0; // key length
  param[2] = 1; // fanout
  param[3] = 1; // depth
  if (salt) {
    const sb = typeof salt === "string" ? UTF8_ENC.encode(salt) : new Uint8Array(salt);
    if (sb.length > 16) throw new RangeError("blake2b salt exceeds 16 bytes");
    param.set(sb, 32);
  }
  if (person) {
    const pb = typeof person === "string" ? UTF8_ENC.encode(person) : new Uint8Array(person);
    if (pb.length > 16) throw new RangeError("blake2b person exceeds 16 bytes");
    param.set(pb, 48);
  }

  const h = new Array(8);
  for (let i = 0; i < 8; i++) {
    h[i] = BLAKE2B_IV[i] ^ readU64LE(param, i * 8);
  }

  const block = new Uint8Array(128);
  if (data.length === 0) {
    blake2bCompress(h, block, 0n, 0n, true);
  } else {
    let tLo = 0n;
    let tHi = 0n;
    for (let off = 0; off < data.length; off += 128) {
      const rem = data.length - off;
      const isLast = rem <= 128;
      const chunkLen = isLast ? rem : 128;
      block.fill(0);
      block.set(data.subarray(off, off + chunkLen), 0);
      const prevLo = tLo;
      tLo = (tLo + BigInt(chunkLen)) & U64_MASK;
      if (tLo < prevLo) tHi = (tHi + 1n) & U64_MASK;
      blake2bCompress(h, block, tLo, tHi, isLast);
    }
  }

  const out = new Uint8Array(digestSize);
  for (let i = 0; i < digestSize; i++) {
    const w = h[i >> 3];
    out[i] = Number((w >> BigInt((i & 7) * 8)) & 0xffn);
  }
  return out;
}

// ---------------------------------------------------------------------------
// 2. Canonical Tokenization & Bit-Exact `_hash_vec` (mirrors memory_layer.py)
// ---------------------------------------------------------------------------

/** Mirrors `citadel/secdogie_citadel/cortex/ternary_core.py:_tokenize_coord`. */
export function tokenizeSDMEM(text) {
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

/**
 * Deterministic balanced signed unit vector matching Python `memory_layer._hash_vec`.
 * Uses BLAKE2b-128 with `person = salt` (default `"sd-pkkey"`) and 8 LCG steps per token.
 */
export function hashVecSDMEM(text, dim, salt = "sd-pkkey") {
  const toks = tokenizeSDMEM(text);
  const vec = new Float32Array(dim);
  if (!toks.length || dim <= 0) return vec;
  const dimBig = BigInt(dim);
  const personBytes = typeof salt === "string" ? UTF8_ENC.encode(salt) : salt;

  for (const tok of toks) {
    const digest = blake2b(tok, { digestSize: 16, person: personBytes });
    const s0 = readU64LE(digest, 0);
    const s1 = readU64LE(digest, 8);
    let state = s0 ^ 0x9e3779b97f4a7c15n;
    for (let k = 0n; k < 8n; k++) {
      state = (state * 6364136223846793005n + s1 + k) & U64_MASK;
      const idx = Number((state >> 16n) % dimBig);
      const sign = (state >> 63n) === 0n ? 1.0 : -1.0;
      vec[idx] += sign;
    }
  }

  let normSq = 0;
  for (let i = 0; i < dim; i++) normSq += vec[i] * vec[i];
  const norm = Math.sqrt(normSq);
  if (norm > 1e-8) {
    for (let i = 0; i < dim; i++) vec[i] = Math.fround(vec[i] / norm);
  }
  return vec;
}

export async function sha256HexBytes(bytes) {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  const digest = await crypto.subtle.digest("SHA-256", arr);
  const view = new Uint8Array(digest);
  let hex = "";
  for (let i = 0; i < view.length; i++) {
    hex += view[i].toString(16).padStart(2, "0");
  }
  return hex;
}

function quantizeTernaryAbsmean(vec) {
  const n = vec.length;
  let sumAbs = 0;
  for (let i = 0; i < n; i++) sumAbs += Math.abs(vec[i]);
  const scale = n > 0 ? sumAbs / n : 0;
  const inv = scale > 1e-8 ? 1 / scale : 0;
  const q = new Int8Array(n);
  for (let i = 0; i < n; i++) {
    const r = Math.round(vec[i] * inv);
    q[i] = r > 1 ? 1 : r < -1 ? -1 : r;
  }
  return { ternary: q, scale: scale > 1e-8 ? scale : 1.0 };
}

function extractConceptSet(text) {
  const raw = tokenizeSDMEM(text);
  const stop = new Set([
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "what", "who",
    "how", "why", "can", "you", "your", "about", "into", "tell", "explain", "is", "in", "of",
    "to", "a", "an", "on", "at", "by", "or", "as", "it", "be", "do",
    "的", "了", "吗", "呢", "啊", "吧", "呀", "请", "问", "一", "下", "个", "和", "与", "是", "在", "有", "我", "你", "他", "它", "这", "那",
  ]);
  const out = new Set();
  for (let i = 0; i < raw.length; i++) {
    const tok = raw[i];
    const cp = tok.codePointAt(0) || 0;
    const isCjk = cp > 127;
    if (isCjk) {
      if (!stop.has(tok)) out.add(tok);
      // Add CJK character bigrams so multi-character Chinese concepts score sharply
      if (i + 1 < raw.length && (raw[i + 1].codePointAt(0) || 0) > 127) {
        out.add(tok + raw[i + 1]);
      }
    } else if (tok.length >= 2 && !stop.has(tok)) {
      out.add(tok);
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// 3. `SdmemV2Shard` Binary Reader (supports SDMEM001 v1 & v2)
// ---------------------------------------------------------------------------

export class SdmemV2Shard {
  constructor(bytes, { id = "shard", sha256 = "" } = {}) {
    const buf = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
    if (buf.byteLength < SDMEM_HEADER_BYTES) {
      throw new Error(`SDMEM001 shard too short (${buf.byteLength} B < ${SDMEM_HEADER_BYTES} B)`);
    }
    const magic = UTF8_DEC.decode(buf.subarray(0, 8));
    if (magic !== SDMEM_MAGIC) {
      throw new Error(`Invalid SDMEM magic: expected "${SDMEM_MAGIC}", got "${magic}"`);
    }
    const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
    const version = dv.getUint32(8, true);
    if (version !== 1 && version !== 2) {
      throw new Error(`Unsupported SDMEM001 version: ${version}`);
    }
    const numSubkeys = dv.getUint32(12, true);
    const keyDim = dv.getUint32(16, true);
    const valueDim = dv.getUint32(20, true);
    const nRecs = dv.getUint32(24, true);
    const pkKLen = dv.getUint32(28, true);
    const pkVLen = dv.getUint32(32, true);
    const metaBytes = Number(dv.getBigUint64(36, true));

    if (numSubkeys === 0 || keyDim === 0 || keyDim % 2 !== 0 || valueDim === 0) {
      throw new Error(`Invalid SDMEM001 geometry: subkeys=${numSubkeys}, keyDim=${keyDim}, valDim=${valueDim}`);
    }
    const expectedPkK = Math.ceil(keyDim / 5);
    const expectedPkV = Math.ceil(valueDim / 5);
    if (pkKLen < expectedPkK || pkVLen < expectedPkV) {
      throw new Error(`Invalid SDMEM001 packed lengths: k=${pkKLen}, v=${pkVLen}`);
    }

    const halfDim = keyDim / 2;
    const cbCount = numSubkeys * halfDim;
    const cbBytes = cbCount * 4;
    const c1Off = SDMEM_HEADER_BYTES;
    const c2Off = c1Off + cbBytes;
    const rowsOff = c2Off + cbBytes;
    const stride = 10 + 4 + pkKLen + pkVLen; // <IfH (10) + <f (4) + pkK + pkV
    const rowsBytes = nRecs * stride;

    let slotIndexOff = 0;
    let metaOffsetTableOff = 0;
    let metaBlobOff = 0;
    let requiredBytes = 0;

    if (version === 2) {
      slotIndexOff = rowsOff + rowsBytes;
      metaOffsetTableOff = slotIndexOff + nRecs * 8; // nRecs * <II
      metaBlobOff = metaOffsetTableOff + nRecs * 12; // nRecs * <QI
      requiredBytes = metaBlobOff + metaBytes;
    } else {
      metaBlobOff = rowsOff + rowsBytes;
      requiredBytes = metaBlobOff + metaBytes;
    }

    if (buf.byteLength < requiredBytes) {
      throw new Error(`Truncated SDMEM001 v${version} shard: have ${buf.byteLength} B, need ${requiredBytes} B`);
    }

    this.id = String(id);
    this.sha256 = String(sha256 || "");
    this.bytes = buf;
    this.byteLength = buf.byteLength;
    this.dv = dv;
    this.version = version;
    this.numSubkeys = numSubkeys;
    this.virtualSlots = numSubkeys * numSubkeys;
    this.keyDim = keyDim;
    this.halfDim = halfDim;
    this.valueDim = valueDim;
    this.recordCount = nRecs;
    this.pkKLen = pkKLen;
    this.pkVLen = pkVLen;
    this.metaBytes = metaBytes;
    this.stride = stride;
    this.rowsOff = rowsOff;
    this.slotIndexOff = slotIndexOff;
    this.metaOffsetTableOff = metaOffsetTableOff;
    this.metaBlobOff = metaBlobOff;

    // Decode little-endian float32 codebooks safely regardless of byte alignment
    this.c1 = new Float32Array(cbCount);
    this.c2 = new Float32Array(cbCount);
    for (let i = 0; i < cbCount; i++) {
      this.c1[i] = dv.getFloat32(c1Off + i * 4, true);
      this.c2[i] = dv.getFloat32(c2Off + i * 4, true);
    }

    this._v1MetaCache = null;
    if (version === 1) {
      const jsonStr = UTF8_DEC.decode(buf.subarray(metaBlobOff, metaBlobOff + metaBytes));
      this._v1MetaCache = jsonStr ? JSON.parse(jsonStr) : [];
    }
    this._metaCache = new Map();
    this._conceptCache = new Map();
  }

  static async fromVerifiedBytes(bytes, { id = "shard", expectedSha256 = "" } = {}) {
    const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
    const actualSha = await sha256HexBytes(arr);
    if (expectedSha256 && actualSha.toLowerCase() !== String(expectedSha256).toLowerCase()) {
      throw new Error(`SDMEM001 SHA-256 mismatch for "${id}": expected ${expectedSha256}, got ${actualSha}`);
    }
    return new SdmemV2Shard(arr, { id, sha256: actualSha });
  }

  readMeta(rowIdx) {
    if (rowIdx < 0 || rowIdx >= this.recordCount) return null;
    if (this._metaCache.has(rowIdx)) return this._metaCache.get(rowIdx);
    let obj;
    if (this.version === 2) {
      const entryOff = this.metaOffsetTableOff + rowIdx * 12;
      const relOff = Number(this.dv.getBigUint64(entryOff, true));
      const len = this.dv.getUint32(entryOff + 8, true);
      const start = this.metaBlobOff + relOff;
      if (start + len > this.byteLength) return null;
      obj = JSON.parse(UTF8_DEC.decode(this.bytes.subarray(start, start + len)));
    } else {
      obj = this._v1MetaCache?.[rowIdx] || null;
    }
    if (this._metaCache.size < 4096) this._metaCache.set(rowIdx, obj);
    return obj;
  }

  readRow(rowIdx) {
    const off = this.rowsOff + rowIdx * this.stride;
    const slotId = this.dv.getUint32(off, true);
    const keyScale = this.dv.getFloat32(off + 4, true);
    const flags = this.dv.getUint16(off + 8, true);
    const valueScale = this.dv.getFloat32(off + 10, true);
    const pkKStart = off + 14;
    const pkVStart = pkKStart + this.pkKLen;
    const keyTernary = unpackTernary5In1(this.bytes.subarray(pkKStart, pkKStart + this.pkKLen), this.keyDim);
    const valTernary = unpackTernary5In1(this.bytes.subarray(pkVStart, pkVStart + this.pkVLen), this.valueDim);
    return { slotId, keyScale, flags, valueScale, keyTernary, valTernary };
  }

  /** Binary search all row indices mapped to `targetSlotId` in the v2 sorted index. */
  findRowsForSlot(targetSlotId) {
    if (this.version === 1) {
      const rows = [];
      for (let r = 0; r < this.recordCount; r++) {
        if (this.dv.getUint32(this.rowsOff + r * this.stride, true) === targetSlotId) rows.push(r);
      }
      return rows;
    }
    let lo = 0;
    let hi = this.recordCount;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      const sid = this.dv.getUint32(this.slotIndexOff + mid * 8, true);
      if (sid < targetSlotId) lo = mid + 1;
      else hi = mid;
    }
    const rows = [];
    for (let i = lo; i < this.recordCount; i++) {
      const sid = this.dv.getUint32(this.slotIndexOff + i * 8, true);
      if (sid !== targetSlotId) break;
      rows.push(this.dv.getUint32(this.slotIndexOff + i * 8 + 4, true));
    }
    return rows;
  }

  /** Return all candidate row indices using top-K 2D Product-Key routing. */
  _candidateRowsForVector(qUnit, probeK) {
    // For compact browser shards (virtualSlots <= 256 or recordCount <= 256), scan every
    // populated row deterministically via the sorted index so short queries never miss a slot.
    if (this.recordCount <= 256 && probeK * probeK >= this.virtualSlots) {
      const all = new Array(this.recordCount);
      for (let i = 0; i < this.recordCount; i++) all[i] = i;
      return { rows: all, slotsScanned: this.virtualSlots };
    }

    const ns = this.numSubkeys;
    const hd = this.halfDim;
    const kSub = Math.min(ns, Math.max(4, Math.ceil(Math.sqrt(Math.max(1, probeK * 2)))));

    const s1 = new Array(ns);
    const s2 = new Array(ns);
    for (let i = 0; i < ns; i++) {
      let d1 = 0;
      let d2 = 0;
      const base = i * hd;
      for (let j = 0; j < hd; j++) {
        d1 += this.c1[base + j] * qUnit[j];
        d2 += this.c2[base + j] * qUnit[hd + j];
      }
      s1[i] = [d1, i];
      s2[i] = [d2, i];
    }
    s1.sort((a, b) => b[0] - a[0]);
    s2.sort((a, b) => b[0] - a[0]);

    const pairs = [];
    for (let a = 0; a < kSub; a++) {
      for (let b = 0; b < kSub; b++) {
        pairs.push([s1[a][0] + s2[b][0], s1[a][1] * ns + s2[b][1]]);
      }
    }
    pairs.sort((a, b) => b[0] - a[0]);
    const limit = Math.min(pairs.length, Math.max(probeK * 2, 32));
    const rows = [];
    for (let i = 0; i < limit; i++) {
      const hits = this.findRowsForSlot(pairs[i][1]);
      for (const r of hits) rows.push(r);
    }
    return { rows, slotsScanned: limit };
  }

  _conceptsForRow(rowIdx, meta) {
    if (this._conceptCache.has(rowIdx)) return this._conceptCache.get(rowIdx);
    const m = meta?.m || {};
    const parts = [
      String(meta?.c || "").replace(/[:_-]+/g, " "),
      String(m.title || ""),
      Array.isArray(m.tags) ? m.tags.join(" ") : "",
      String(m.domain || ""),
      String(m.summary || ""),
      String(m.summary_zh || ""),
    ];
    const titleTags = extractConceptSet(
      [String(meta?.c || "").replace(/[:_-]+/g, " "), String(m.title || ""), Array.isArray(m.tags) ? m.tags.join(" ") : ""].join(" "),
    );
    const full = extractConceptSet(parts.join(" "));
    const rec = { titleTags, full };
    if (this._conceptCache.size < 4096) this._conceptCache.set(rowIdx, rec);
    return rec;
  }

  /** Export graph concept edges from shard metadata for HippoRAG PPR indexing. */
  extractConceptGroups(maxRecords = 512) {
    const groups = [];
    const n = Math.min(this.recordCount, maxRecords);
    for (let r = 0; r < n; r++) {
      const meta = this.readMeta(r);
      if (!meta) continue;
      const m = meta.m || {};
      const items = [];
      if (Array.isArray(m.tags)) {
        for (const tg of m.tags) {
          const clean = String(tg || "").trim().toLowerCase();
          if (clean.length >= 2 || (clean.codePointAt(0) || 0) > 127) items.push(clean);
        }
      }
      if (m.domain) items.push(String(m.domain).trim().toLowerCase());
      if (items.length >= 2) groups.push(items.slice(0, 10));
    }
    return groups;
  }

  /**
   * Query the shard with a text string or precomputed unit Float32Array vector.
   * Combines exact dequantized 5-in-1 ternary cosine similarity with grounded
   * concept-token overlap (for text queries) while keeping strict false-positive rejection.
   */
  queryVector(queryVec, { topK = 5, probeK = 16, minScore = 0.0, queryConcepts = null } = {}) {
    if (queryVec.length !== this.keyDim) {
      throw new Error(`Query vector dim ${queryVec.length} != shard keyDim ${this.keyDim}`);
    }
    let qn = 0;
    for (let i = 0; i < queryVec.length; i++) qn += queryVec[i] * queryVec[i];
    qn = Math.sqrt(qn);
    if (qn <= 1e-8) {
      return { hits: [], slotsScanned: 0, totalVirtualSlots: this.virtualSlots, scanFraction: 0 };
    }
    const qUnit = new Float32Array(this.keyDim);
    for (let i = 0; i < this.keyDim; i++) qUnit[i] = queryVec[i] / qn;

    const { rows, slotsScanned } = this._candidateRowsForVector(qUnit, probeK);
    const scored = [];
    const qSet = queryConcepts && queryConcepts.size ? queryConcepts : null;

    for (const r of rows) {
      const row = this.readRow(r);
      let dot = 0;
      let knSq = 0;
      for (let i = 0; i < this.keyDim; i++) {
        const kv = row.keyTernary[i]; // scale cancels in cosine similarity!
        if (kv !== 0) {
          dot += kv > 0 ? qUnit[i] : -qUnit[i];
          knSq += 1;
        }
      }
      const vecCos = knSq > 0 ? dot / Math.sqrt(knSq) : 0;
      const meta = this.readMeta(r);
      if (!meta) continue;

      let finalScore = vecCos;
      let matchedTokens = 0;
      if (qSet) {
        const cs = this._conceptsForRow(r, meta);
        let titleHits = 0;
        let bodyHits = 0;
        for (const tok of qSet) {
          if (cs.titleTags.has(tok)) {
            titleHits++;
            bodyHits++;
          } else if (cs.full.has(tok)) {
            bodyHits++;
          }
        }
        matchedTokens = bodyHits;
        const covTitle = titleHits / qSet.size;
        const covFull = bodyHits / qSet.size;
        if (matchedTokens === 0) {
          // Pure hash-collision dampening: forbid unrelated queries from crossing threshold on cosine noise alone
          finalScore = vecCos * 0.55;
        } else {
          const lexBoost = Math.min(0.85, 0.55 * covTitle + 0.30 * covFull);
          finalScore = Math.min(1.0, Math.max(vecCos, 0.52 * Math.max(0, vecCos) + 0.68 * lexBoost));
        }
      }

      if (finalScore >= minScore) {
        scored.push({
          shardId: this.id,
          rowIdx: r,
          slotId: row.slotId,
          conceptId: String(meta.c || ""),
          salience: Number(meta.w ?? 1.0),
          similarity: Number(finalScore.toFixed(4)),
          vectorCosine: Number(vecCos.toFixed(4)),
          matchedTokens,
          metadata: meta.m && typeof meta.m === "object" ? meta.m : {},
        });
      }
    }

    scored.sort((a, b) => b.similarity - a.similarity || b.matchedTokens - a.matchedTokens || b.salience - a.salience);
    return {
      hits: scored.slice(0, topK),
      slotsScanned,
      totalVirtualSlots: this.virtualSlots,
      scanFraction: Number((slotsScanned / Math.max(1, this.virtualSlots)).toFixed(4)),
    };
  }

  queryText(queryText, { topK = 5, probeK = 16, minScore = 0.0, salt = "sd-pkkey" } = {}) {
    const qVec = hashVecSDMEM(queryText, this.keyDim, salt);
    const qConcepts = extractConceptSet(queryText);
    return this.queryVector(qVec, { topK, probeK, minScore, queryConcepts: qConcepts });
  }
}

// ---------------------------------------------------------------------------
// 4. Pure-JS `SDMEM001` v2 Binary Encoder (for round-trip & local emission)
// ---------------------------------------------------------------------------

function makeDeterministicCodebook(numSubkeys, halfDim, seed) {
  let s = (seed >>> 0) || 1;
  const nextU32 = () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
  const cb = new Float32Array(numSubkeys * halfDim);
  for (let i = 0; i < numSubkeys; i++) {
    let nSq = 0;
    for (let j = 0; j < halfDim; j++) {
      const u1 = Math.max(1e-7, nextU32());
      const u2 = nextU32();
      const g = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
      cb[i * halfDim + j] = g;
      nSq += g * g;
    }
    const norm = Math.sqrt(nSq) + 1e-8;
    for (let j = 0; j < halfDim; j++) cb[i * halfDim + j] /= norm;
  }
  return cb;
}

/**
 * Encode an array of `{ conceptId, keyText, valueText, salience?, flags?, metadata? }`
 * into a standards-compliant `SDMEM001` v2 binary Uint8Array readable by Python `MmapMemoryShard`.
 */
export function encodeSdmemV2Shard(
  records,
  { numSubkeys = 8, keyDim = 64, valueDim = 64, seed = 241209 } = {},
) {
  if (keyDim % 2 !== 0) throw new Error("keyDim must be even");
  const halfDim = keyDim / 2;
  const c1 = makeDeterministicCodebook(numSubkeys, halfDim, seed);
  const c2 = makeDeterministicCodebook(numSubkeys, halfDim, seed ^ 0x9e3779b9);
  const pkKLen = Math.ceil(keyDim / 5);
  const pkVLen = Math.ceil(valueDim / 5);
  const stride = 10 + 4 + pkKLen + pkVLen;
  const nRecs = records.length;

  const rowChunks = [];
  const metaChunks = [];
  const slotPairs = [];
  const metaOffsets = [];
  let metaTotal = 0;

  for (let i = 0; i < nRecs; i++) {
    const rec = records[i];
    const kVec = rec.keyVec || hashVecSDMEM(rec.keyText || rec.conceptId || "", keyDim, "sd-pkkey");
    const vVec = rec.valueVec || hashVecSDMEM(rec.valueText || rec.keyText || "", valueDim, "sd-pkval");

    let bestL = 0;
    let bestLScore = -1e9;
    let bestR = 0;
    let bestRScore = -1e9;
    for (let k = 0; k < numSubkeys; k++) {
      let dl = 0;
      let dr = 0;
      const base = k * halfDim;
      for (let j = 0; j < halfDim; j++) {
        dl += c1[base + j] * kVec[j];
        dr += c2[base + j] * kVec[halfDim + j];
      }
      if (dl > bestLScore) { bestLScore = dl; bestL = k; }
      if (dr > bestRScore) { bestRScore = dr; bestR = k; }
    }
    const sid = (bestL * numSubkeys + bestR) >>> 0;
    const { ternary: kt, scale: ks } = quantizeTernaryAbsmean(kVec);
    const { ternary: vt, scale: vs } = quantizeTernaryAbsmean(vVec);
    const pkK = packTernary5In1(kt);
    const pkV = packTernary5In1(vt);

    const row = new Uint8Array(stride);
    const rdv = new DataView(row.buffer);
    rdv.setUint32(0, sid, true);
    rdv.setFloat32(4, ks, true);
    rdv.setUint16(8, (rec.flags ?? 0) & 0xffff, true);
    rdv.setFloat32(10, vs, true);
    row.set(pkK.subarray(0, pkKLen), 14);
    row.set(pkV.subarray(0, pkVLen), 14 + pkKLen);
    rowChunks.push(row);

    const metaObj = {
      s: sid,
      c: String(rec.conceptId || `rec:${i}`),
      w: Number((rec.salience ?? 1.0).toFixed(4)),
      m: rec.metadata && typeof rec.metadata === "object" ? rec.metadata : {},
    };
    const mBytes = UTF8_ENC.encode(JSON.stringify(metaObj));
    metaOffsets.push([metaTotal, mBytes.byteLength]);
    metaChunks.push(mBytes);
    metaTotal += mBytes.byteLength;
    slotPairs.push([sid, i]);
  }

  slotPairs.sort((a, b) => a[0] - b[0] || a[1] - b[1]);

  const cbBytes = numSubkeys * halfDim * 4;
  const totalBytes =
    SDMEM_HEADER_BYTES +
    cbBytes * 2 +
    nRecs * stride +
    nRecs * 8 +
    nRecs * 12 +
    metaTotal;
  const out = new Uint8Array(totalBytes);
  const dv = new DataView(out.buffer);
  out.set(UTF8_ENC.encode(SDMEM_MAGIC), 0);
  dv.setUint32(8, 2, true);
  dv.setUint32(12, numSubkeys, true);
  dv.setUint32(16, keyDim, true);
  dv.setUint32(20, valueDim, true);
  dv.setUint32(24, nRecs, true);
  dv.setUint32(28, pkKLen, true);
  dv.setUint32(32, pkVLen, true);
  dv.setBigUint64(36, BigInt(metaTotal), true);

  let pos = SDMEM_HEADER_BYTES;
  for (let i = 0; i < c1.length; i++, pos += 4) dv.setFloat32(pos, c1[i], true);
  for (let i = 0; i < c2.length; i++, pos += 4) dv.setFloat32(pos, c2[i], true);
  for (const r of rowChunks) { out.set(r, pos); pos += r.byteLength; }
  for (const [sid, rIdx] of slotPairs) {
    dv.setUint32(pos, sid, true);
    dv.setUint32(pos + 4, rIdx, true);
    pos += 8;
  }
  for (const [rel, len] of metaOffsets) {
    dv.setBigUint64(pos, BigInt(rel), true);
    dv.setUint32(pos + 8, len, true);
    pos += 12;
  }
  for (const mb of metaChunks) { out.set(mb, pos); pos += mb.byteLength; }
  return out;
}

// ---------------------------------------------------------------------------
// 5. Real OPFS Streaming Shard Store (with IndexedDB / Memory fallback)
// ---------------------------------------------------------------------------

const OPFS_DIR_NAME = "secdogie-sdmem-v2";
const OPFS_INDEX_FILE = "manifest.json";

function sanitizeShardId(id) {
  return String(id || "shard").replace(/[^a-zA-Z0-9._-]/g, "_").slice(0, 96);
}

/**
 * Persistent `SDMEM001` v2 shard store preferring the Origin Private File System (OPFS)
 * for streaming binary shards without RAM bloat, falling back cleanly to IndexedDB or memory.
 * Accepts an optional injectable `storageRoot` (for deterministic Node tests).
 */
export class OpfsShardStore {
  constructor({ storageRoot = null, idbPutFn = null, idbGetAllFn = null } = {}) {
    this._injectedRoot = storageRoot;
    this._idbPut = idbPutFn;
    this._idbGetAll = idbGetAllFn;
    this._dir = null;
    this.backend = "memory";
    this.index = new Map(); // shardId -> { id, sha256, bytes, records, source, mountedAt }
    this.shards = new Map(); // shardId -> SdmemV2Shard
  }

  async init() {
    try {
      const root =
        this._injectedRoot ||
        (typeof navigator !== "undefined" && navigator.storage && typeof navigator.storage.getDirectory === "function"
          ? await navigator.storage.getDirectory()
          : null);
      if (root && typeof root.getDirectoryHandle === "function") {
        this._dir = await root.getDirectoryHandle(OPFS_DIR_NAME, { create: true });
        this.backend = "opfs";
        await this._loadFromOpfs();
        return this.summary();
      }
    } catch {
      this._dir = null;
    }

    if (this._idbGetAll) {
      try {
        const rows = await this._idbGetAll();
        this.backend = "indexeddb";
        for (const r of rows || []) {
          if (!r || !r.id || !r.bytes) continue;
          try {
            const raw = r.bytes instanceof Uint8Array ? r.bytes : new Uint8Array(r.bytes);
            const shard = await SdmemV2Shard.fromVerifiedBytes(raw, {
              id: r.id,
              expectedSha256: r.sha256 || "",
            });
            this.shards.set(shard.id, shard);
            this.index.set(shard.id, {
              id: shard.id,
              sha256: shard.sha256,
              bytes: shard.byteLength,
              records: shard.recordCount,
              source: r.source || "indexeddb",
              mountedAt: r.mountedAt || Date.now(),
            });
          } catch {
            // Fail-closed: skip corrupted or tampered shard
          }
        }
        return this.summary();
      } catch {
        this.backend = "memory";
      }
    }
    this.backend = "memory";
    return this.summary();
  }

  async _loadFromOpfs() {
    if (!this._dir) return;
    let savedIndex = [];
    try {
      const fh = await this._dir.getFileHandle(OPFS_INDEX_FILE);
      const file = await fh.getFile();
      const parsed = JSON.parse(await file.text());
      if (Array.isArray(parsed?.shards)) savedIndex = parsed.shards;
    } catch {
      savedIndex = [];
    }
    for (const meta of savedIndex) {
      if (!meta || !meta.id) continue;
      const safe = sanitizeShardId(meta.id);
      try {
        const fh = await this._dir.getFileHandle(`${safe}.sdmem`);
        const file = await fh.getFile();
        const raw = new Uint8Array(await file.arrayBuffer());
        const shard = await SdmemV2Shard.fromVerifiedBytes(raw, {
          id: meta.id,
          expectedSha256: meta.sha256 || "",
        });
        this.shards.set(shard.id, shard);
        this.index.set(shard.id, {
          id: shard.id,
          sha256: shard.sha256,
          bytes: shard.byteLength,
          records: shard.recordCount,
          source: meta.source || "opfs",
          mountedAt: meta.mountedAt || Date.now(),
        });
      } catch {
        // Fail-closed: tampered or truncated OPFS shard is rejected on load
      }
    }
  }

  async _flushOpfsIndex() {
    if (!this._dir) return;
    const fh = await this._dir.getFileHandle(OPFS_INDEX_FILE, { create: true });
    const w = await fh.createWritable();
    await w.write(UTF8_ENC.encode(JSON.stringify({ shards: Array.from(this.index.values()) })));
    await w.close();
  }

  /** Verify SHA-256 + binary header, persist atomically to OPFS/IDB, and mount in RAM index. */
  async putShard(id, rawBytes, { expectedSha256 = "", source = "stream" } = {}) {
    const cleanId = sanitizeShardId(id);
    const arr = rawBytes instanceof Uint8Array ? rawBytes : new Uint8Array(rawBytes);
    const shard = await SdmemV2Shard.fromVerifiedBytes(arr, {
      id: cleanId,
      expectedSha256,
    });
    const entry = {
      id: cleanId,
      sha256: shard.sha256,
      bytes: shard.byteLength,
      records: shard.recordCount,
      source,
      mountedAt: Date.now(),
    };

    if (this._dir) {
      const fh = await this._dir.getFileHandle(`${cleanId}.sdmem`, { create: true });
      const w = await fh.createWritable();
      await w.write(arr);
      await w.close();
      this.index.set(cleanId, entry);
      await this._flushOpfsIndex();
    } else if (this._idbPut) {
      this.index.set(cleanId, entry);
      await this._idbPut({ ...entry, bytes: arr }).catch(() => {});
    } else {
      this.index.set(cleanId, entry);
    }

    this.shards.set(cleanId, shard);
    return { shard, entry };
  }

  /** Stream a remote/local `.sdmem` URL chunk-by-chunk, verify SHA-256, and commit to OPFS. */
  async streamFromUrl(id, url, { expectedSha256 = "", source = "genesis", fetchImpl = null, maxBytes = 64 * 1024 * 1024 } = {}) {
    const fn = fetchImpl || (typeof fetch === "function" ? fetch : null);
    if (!fn) throw new Error("fetch unavailable for shard streaming");
    const resp = await fn(url, { cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status} fetching shard ${id}`);

    let raw;
    if (resp.body && typeof resp.body.getReader === "function") {
      const reader = resp.body.getReader();
      const chunks = [];
      let total = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const part = value instanceof Uint8Array ? value : new Uint8Array(value);
        total += part.byteLength;
        if (total > maxBytes) {
          await reader.cancel().catch(() => {});
          throw new Error(`Shard ${id} exceeds stream budget (${total} > ${maxBytes})`);
        }
        chunks.push(part);
      }
      raw = new Uint8Array(total);
      let off = 0;
      for (const c of chunks) {
        raw.set(c, off);
        off += c.byteLength;
      }
    } else {
      raw = new Uint8Array(await resp.arrayBuffer());
      if (raw.byteLength > maxBytes) {
        throw new Error(`Shard ${id} exceeds stream budget (${raw.byteLength} > ${maxBytes})`);
      }
    }
    return this.putShard(id, raw, { expectedSha256, source });
  }

  hasShard(id, expectedSha256 = "") {
    const cleanId = sanitizeShardId(id);
    const meta = this.index.get(cleanId);
    if (!meta || !this.shards.has(cleanId)) return false;
    if (expectedSha256 && meta.sha256.toLowerCase() !== String(expectedSha256).toLowerCase()) return false;
    return true;
  }

  queryAll(queryText, { topK = 4, probeK = 16, minScore = 0.42 } = {}) {
    const allHits = [];
    let slotsScanned = 0;
    let totalVirtual = 0;
    for (const shard of this.shards.values()) {
      const res = shard.queryText(queryText, { topK, probeK, minScore });
      slotsScanned += res.slotsScanned;
      totalVirtual += res.totalVirtualSlots;
      for (const h of res.hits) allHits.push(h);
    }
    allHits.sort((a, b) => b.similarity - a.similarity || b.matchedTokens - a.matchedTokens || b.salience - a.salience);
    return {
      hits: allHits.slice(0, topK),
      slotsScanned,
      totalVirtualSlots: totalVirtual,
      mountedShards: this.shards.size,
      totalRecords: this.totalRecords(),
    };
  }

  totalRecords() {
    let n = 0;
    for (const s of this.shards.values()) n += s.recordCount;
    return n;
  }

  totalBytes() {
    let b = 0;
    for (const s of this.shards.values()) b += s.byteLength;
    return b;
  }

  summary() {
    return {
      backend: this.backend,
      shardCount: this.shards.size,
      totalRecords: this.totalRecords(),
      totalBytes: this.totalBytes(),
      shards: Array.from(this.index.values()),
    };
  }
}
