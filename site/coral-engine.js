/**
 * SecDogie Coral Edge Engine (Browser / Cloudflare Workers Pure-JS Runtime).
 *
 * Mirrors citadel/cortex/ternary_core.py and citadel/mind/fuzzy_recall.py with
 * ZERO third-party weights and ZERO cloud plaintext exposure:
 *   1. 1.58-bit Ternary Multiplication-Free Forward Kernel + 2-bit packer/unpacker.
 *   2. Three-Channel Fuzzy Associative Recall (Phonetic Skeleton + Char 2/3-gram + Context).
 *   3. WebCrypto AES-GCM-256 Client-Side E2EE for Conversation History & Optional Local API Keys.
 */

// ---------------------------------------------------------------------------
// 1. 1.58-Bit Ternary Multiplication-Free Core (JS / Edge)
// ---------------------------------------------------------------------------

export function packTernary2Bit(weightsInt8) {
  const n = weightsInt8.length;
  const out = new Uint8Array(Math.ceil(n / 4));
  for (let i = 0; i < n; i++) {
    const v = weightsInt8[i];
    const code = v > 0 ? 1 : v < 0 ? 2 : 0;
    out[i >> 2] |= code << ((i & 3) * 2);
  }
  return out;
}

export function unpackTernary2Bit(packedBytes, totalWeights) {
  const out = new Int8Array(totalWeights);
  for (let i = 0; i < totalWeights; i++) {
    const code = (packedBytes[i >> 2] >> ((i & 3) * 2)) & 0x03;
    out[i] = code === 1 ? 1 : code === 2 ? -1 : 0;
  }
  return out;
}

/**
 * SDT158 v2 Stage 1: 5-in-1 Base-3 byte packing (3^5 = 243 <= 256 -> 1.60 bits/weight, 10x vs FP16).
 */
export function packTernary5In1(weightsInt8) {
  const n = weightsInt8.length;
  const nBytes = Math.ceil(n / 5);
  const out = new Uint8Array(nBytes);
  const pow3 = [1, 3, 9, 27, 81];
  for (let i = 0; i < nBytes; i++) {
    let acc = 0;
    const base = i * 5;
    for (let k = 0; k < 5 && base + k < n; k++) {
      const v = weightsInt8[base + k];
      const trit = v > 0 ? 1 : v < 0 ? 2 : 0;
      acc += trit * pow3[k];
    }
    out[i] = acc;
  }
  return out;
}

export function unpackTernary5In1(packedBytes, totalWeights) {
  const out = new Int8Array(totalWeights);
  const map = [0, 1, -1];
  let idx = 0;
  for (let i = 0; i < packedBytes.length && idx < totalWeights; i++) {
    let v = packedBytes[i];
    for (let k = 0; k < 5 && idx < totalWeights; k++) {
      out[idx++] = map[v % 3];
      v = (v / 3) | 0;
    }
  }
  return out;
}

/**
 * 16,384-dim Kanerva Sparse Coordinate Delta-Varint (unsigned LEB128) codec (~175 B/entry).
 */
export function encodeDeltaVarint(sortedUint16) {
  const bytes = [];
  let prev = 0;
  for (let i = 0; i < sortedUint16.length; i++) {
    let delta = sortedUint16[i] - prev;
    prev = sortedUint16[i];
    while (delta >= 0x80) {
      bytes.push((delta & 0x7f) | 0x80);
      delta >>>= 7;
    }
    bytes.push(delta);
  }
  return new Uint8Array(bytes);
}

export function decodeDeltaVarint(rawBytes) {
  const out = [];
  let acc = 0;
  let val = 0;
  let shift = 0;
  for (let i = 0; i < rawBytes.length; i++) {
    const b = rawBytes[i];
    val |= (b & 0x7f) << shift;
    if ((b & 0x80) === 0) {
      acc += val;
      out.push(acc);
      val = 0;
      shift = 0;
    } else {
      shift += 7;
    }
  }
  return new Uint16Array(out);
}

export function sparseIntersectionCount(aSorted, bSorted) {
  let i = 0;
  let j = 0;
  let hits = 0;
  while (i < aSorted.length && j < bSorted.length) {
    if (aSorted[i] === bSorted[j]) {
      hits++;
      i++;
      j++;
    } else if (aSorted[i] < bSorted[j]) {
      i++;
    } else {
      j++;
    }
  }
  return hits;
}

/**
 * Multiplication-free ternary matrix-vector forward: y = scale * (sum_{W=+1} x - sum_{W=-1} x) + bias.
 */
export function ternaryMatVecMulFree(x, weightsInt8, outDim, inDim, scale = 1.0, bias = null) {
  const y = new Float32Array(outDim);
  for (let r = 0; r < outDim; r++) {
    const rowOff = r * inDim;
    let acc = 0.0;
    for (let c = 0; c < inDim; c++) {
      const w = weightsInt8[rowOff + c];
      if (w === 1) acc += x[c];
      else if (w === -1) acc -= x[c];
    }
    y[r] = acc * scale + (bias ? bias[r] : 0.0);
  }
  return y;
}

export function runTernaryBenchmark(inDim = 128, hiddenDim = 256, outDim = 32) {
  // Deterministic PRNG (Mulberry32) so benchmark is repeatable without external deps
  let seed = 158158;
  const rand = () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const makeWeights = (rows, cols) => {
    const w = new Int8Array(rows * cols);
    for (let i = 0; i < w.length; i++) {
      const r = rand();
      w[i] = r < 0.22 ? 1 : r < 0.44 ? -1 : 0;
    }
    return w;
  };
  const w1 = makeWeights(hiddenDim, inDim);
  const w2 = makeWeights(outDim, hiddenDim);
  const p1 = packTernary2Bit(w1);
  const p2 = packTernary2Bit(w2);
  const x = new Float32Array(inDim);
  for (let i = 0; i < inDim; i++) x[i] = rand() * 2 - 1;

  const t0 = performance.now();
  const h = ternaryMatVecMulFree(x, w1, hiddenDim, inDim, 0.12);
  let active = 0;
  for (let i = 0; i < h.length; i++) {
    if (h[i] <= 0) h[i] = 0;
    else active++;
  }
  const y = ternaryMatVecMulFree(h, w2, outDim, hiddenDim, 0.12);
  const elapsedMs = performance.now() - t0;

  const totalParams = w1.length + w2.length;
  const packedBytes = p1.length + p2.length;
  return {
    totalParams,
    packedBytes,
    fp32Bytes: totalParams * 4,
    compressionRatio: Number(((totalParams * 4) / packedBytes).toFixed(1)),
    activationSparsity: Number((1 - active / hiddenDim).toFixed(3)),
    elapsedMs: Number(elapsedMs.toFixed(3)),
    topScore: Number(Math.max(...y).toFixed(4)),
  };
}

// ---------------------------------------------------------------------------
// 2. Three-Channel Fuzzy Associative Recall (Mirrors citadel/mind/fuzzy_recall.py)
// ---------------------------------------------------------------------------

const VOWELS = new Set(["a", "e", "i", "o", "u", "y"]);

export function englishPhoneticSkeleton(text) {
  const s = (text || "").toLowerCase().replace(/[^a-z]/g, "");
  if (!s) return "";
  const out = [];
  for (let i = 0; i < s.length; ) {
    const ch = s[i];
    const nxt = s[i + 1] || "";
    if (i === 0 && VOWELS.has(ch)) {
      out.push("A");
      i++;
      continue;
    }
    if (VOWELS.has(ch)) {
      i++;
      continue;
    }
    let code = "";
    if (ch === "p" && nxt === "h") {
      code = "F";
      i += 2;
    } else if (ch === "g" && nxt === "h") {
      code = i < 3 ? "K" : "";
      i += 2;
    } else if (ch === "c" && (nxt === "h" || nxt === "k")) {
      code = "K";
      i += 2;
    } else if (ch === "s" && nxt === "h") {
      code = "S";
      i += 2;
    } else if (ch === "t" && nxt === "h") {
      code = "T";
      i += 2;
    } else if (ch === "h") {
      code = i === 0 ? "H" : "";
      i++;
    } else if ("gkcqx".includes(ch)) {
      code = "K";
      i++;
    } else if ("bp".includes(ch)) {
      code = "P";
      i++;
    } else if ("fv".includes(ch)) {
      code = "F";
      i++;
    } else if ("dt".includes(ch)) {
      code = "T";
      i++;
    } else if ("sz".includes(ch)) {
      code = "S";
      i++;
    } else if ("mn".includes(ch)) {
      code = "N";
      i++;
    } else {
      code = ch.toUpperCase();
      i++;
    }
    if (code && out[out.length - 1] !== code) out.push(code);
  }
  return out.join("");
}

function editDistance(a, b) {
  if (a === b) return 0;
  const prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      cur.push(Math.min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost));
    }
    for (let j = 0; j <= b.length; j++) prev[j] = cur[j];
  }
  return prev[b.length];
}

function charNgrams(text) {
  const s = (text || "").toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff]/g, "");
  const grams = new Set();
  for (let i = 0; i < s.length - 1; i++) grams.add(s.slice(i, i + 2));
  for (let i = 0; i < s.length - 2; i++) grams.add(s.slice(i, i + 3));
  return grams;
}

export const DEFAULT_ENTITIES = [
  {
    canonical: "Higgsfield",
    tags: ["视频生成", "ai视频", "video", "generation", "ai工具"],
    description: "AI video generation platform",
  },
  {
    canonical: "Cloudflare",
    tags: ["边缘计算", "workers", "durable objects", "cdn", "edge", "https"],
    description: "Global edge Workers & Durable Objects platform",
  },
  {
    canonical: "BitNet",
    tags: ["1.58bit", "三值", "稀疏", "ternary", "quantization", "模型"],
    description: "1.58-bit ternary sparse neural network core",
  },
  {
    canonical: "WebRTC",
    tags: ["p2p", "点对点", "信令", "隧道", "signaling"],
    description: "Peer-to-peer real-time encrypted data channel",
  },
  {
    canonical: "Ed25519",
    tags: ["签名", "gate2", "did", "crypto", "密钥"],
    description: "Edwards-curve digital signature scheme",
  },
  {
    canonical: "SecDogie",
    tags: ["珊瑚", "伴侣", "多节点", "桌面代理", "coral"],
    description: "Local-first distributed AI companion",
  },
  {
    canonical: "PySide6",
    tags: ["桌面", "gui", "qt", "python"],
    description: "Official Qt6 for Python desktop UI toolkit",
  },
];

export function fuzzyRecall(query, contextCues = [], entities = DEFAULT_ENTITIES) {
  const clean = (query || "").trim().toLowerCase().replace(/[.…?!。？！]+$/g, "");
  if (!clean) return [];
  const qa = englishPhoneticSkeleton(clean);
  const gq = charNgrams(clean);
  const cuesLow = contextCues.map((c) => (c || "").toLowerCase()).filter(Boolean);

  const ranked = [];
  for (const ent of entities) {
    const tb = englishPhoneticSkeleton(ent.canonical);
    let pSim = 0;
    if (qa && tb) {
      if (qa === tb) pSim = 1.0;
      else {
        const [shortS, longS] = qa.length <= tb.length ? [qa, tb] : [tb, qa];
        const pref = shortS.length >= 2 && longS.startsWith(shortS) ? 0.72 + 0.25 * (shortS.length / longS.length) : 0;
        const edit = Math.max(0, 1 - editDistance(qa, tb) / Math.max(qa.length, tb.length));
        pSim = Math.max(pref, edit);
      }
    }
    const gt = charNgrams(ent.canonical);
    let inter = 0;
    for (const g of gq) if (gt.has(g)) inter++;
    const dice = gq.size + gt.size ? (2 * inter) / (gq.size + gt.size) : 0;
    const contain = inter / Math.max(1, Math.min(gq.size, gt.size));
    const sSim = Math.min(1, Math.max(dice, 0.72 * contain + 0.28 * dice));
    if (Math.max(pSim, sSim) < 0.22) continue;

    let cSim = 0;
    const blob = `${ent.canonical} ${ent.tags.join(" ")} ${ent.description}`.toLowerCase();
    for (const cue of cuesLow) {
      if (blob.includes(cue) || ent.tags.some((t) => cue.includes(t) || t.includes(cue))) {
        cSim = Math.max(cSim, 0.92);
      }
    }
    let score = cuesLow.length
      ? 0.42 * pSim + 0.36 * sSim + 0.22 * cSim
      : (0.42 * pSim + 0.36 * sSim) / 0.78;
    if (cSim >= 0.5 && Math.max(pSim, sSim) >= 0.45) {
      score = Math.min(1, score + 0.18 * cSim);
    }
    ranked.push({
      canonical: ent.canonical,
      description: ent.description,
      score: Number(score.toFixed(4)),
      phonetic: Number(pSim.toFixed(3)),
      subword: Number(sSim.toFixed(3)),
      context: Number(cSim.toFixed(3)),
    });
  }
  ranked.sort((a, b) => b.score - a.score || b.context - a.context);
  return ranked.slice(0, 3);
}

// ---------------------------------------------------------------------------
// 3. Client-Side WebCrypto AES-GCM-256 E2EE Helpers
// ---------------------------------------------------------------------------

function toB64(bytes) {
  let s = "";
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  for (let i = 0; i < arr.length; i++) s += String.fromCharCode(arr[i]);
  return btoa(s);
}

function fromB64(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export async function generateOrImportLocalKey(existingRawB64 = "") {
  if (existingRawB64) {
    const raw = fromB64(existingRawB64);
    const key = await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, true, [
      "encrypt",
      "decrypt",
    ]);
    return { key, rawB64: existingRawB64 };
  }
  const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, [
    "encrypt",
    "decrypt",
  ]);
  const raw = new Uint8Array(await crypto.subtle.exportKey("raw", key));
  return { key, rawB64: toB64(raw) };
}

export async function encryptJsonE2EE(key, payloadObj) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encoded = new TextEncoder().encode(JSON.stringify(payloadObj));
  const cipher = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, encoded);
  return {
    alg: "AES-GCM-256",
    iv_b64: toB64(iv),
    ciphertext_b64: toB64(new Uint8Array(cipher)),
  };
}

export async function decryptJsonE2EE(key, envelope) {
  const iv = fromB64(envelope.iv_b64);
  const ct = fromB64(envelope.ciphertext_b64);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, ct);
  return JSON.parse(new TextDecoder().decode(plain));
}
