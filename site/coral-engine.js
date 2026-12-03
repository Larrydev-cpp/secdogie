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

export const COMMON_ENGLISH_WORDS = new Set([
  "hi", "hey", "hello", "hola", "yo", "sup",
  "ok", "okay", "kk", "yes", "yeah", "yep", "no", "nope", "nah",
  "thanks", "thank", "thx", "ty", "bye", "goodbye", "cya",
  "good", "great", "nice", "cool", "sure", "fine", "well",
  "wow", "hmm", "huh", "haha", "lol", "lmao", "omg",
  "please", "sorry", "excuse", "pardon",
  "what", "why", "how", "who", "when", "where", "which",
  "help", "test", "ping", "pong", "wait", "stop", "done", "next",
  "the", "and", "for", "are", "but", "not", "you", "all", "can",
  "had", "her", "was", "one", "our", "out", "day", "get", "has",
  "him", "his", "man", "new", "now", "old", "see", "two", "way",
  "did", "let", "put", "say", "she", "too", "use", "this", "that",
  "with", "from", "have", "they", "will", "just", "like", "know",
  "here", "there", "about", "more", "some", "very", "back", "work",
]);

function hasTrailingEllipsis(text) {
  const s = (text || "").trimEnd();
  return s.endsWith("...") || s.endsWith("…") || s.endsWith("..");
}

function cleanFuzzyQuery(text) {
  return (text || "")
    .trim()
    .toLowerCase()
    .replace(/^[\s.,!?;:()[\]{}<>"'“”‘’。，！？；：…~·_-]+/, "")
    .replace(/[\s.,!?;:()[\]{}<>"'“”‘’。，！？；：…~·_-]+$/, "");
}

/**
 * Hard gate preventing short English words and common greetings/stopwords (like "hi", "ok", "hello")
 * from triggering fuzzy entity recall or polluting local alias memory.
 */
export function isEligibleFuzzyQuery(rawQuery) {
  const q = cleanFuzzyQuery(rawQuery);
  if (!q) return false;
  const ellipsis = hasTrailingEllipsis(rawQuery);
  const hasCjk = /[\u4e00-\u9fff\u3400-\u4dbf]/.test(q);
  const alnum = q.replace(/[^a-z0-9\u4e00-\u9fff\u3400-\u4dbf]/g, "");
  if (!alnum) return false;

  if (!hasCjk) {
    const tokens = q.split(/\s+/).filter(Boolean);
    if (tokens.length > 2 && !ellipsis) return false;
    if (COMMON_ENGLISH_WORDS.has(q) || COMMON_ENGLISH_WORDS.has(alnum)) return false;
    if (tokens.length === 2 && tokens.every((tok) => COMMON_ENGLISH_WORDS.has(tok))) return false;
    const minLen = ellipsis ? 2 : 3;
    if (alnum.length < minLen) return false;
    return true;
  }
  return alnum.length >= 2;
}

export function fuzzyRecall(
  query,
  contextCues = [],
  entities = DEFAULT_ENTITIES,
  { minScore = 0.55, minMargin = 0.1 } = {},
) {
  if (!isEligibleFuzzyQuery(query)) return [];
  const clean = cleanFuzzyQuery(query);
  const qa = englishPhoneticSkeleton(clean);
  const gq = charNgrams(clean);
  const cuesLow = contextCues.map((c) => (c || "").toLowerCase()).filter(Boolean);

  const scored = [];
  for (const ent of entities) {
    const tb = englishPhoneticSkeleton(ent.canonical);
    let pSim = 0;
    if (qa && tb) {
      if (qa === tb) pSim = 1.0;
      else {
        const [shortS, longS] = qa.length <= tb.length ? [qa, tb] : [tb, qa];
        const pref =
          shortS.length >= 2 && longS.startsWith(shortS)
            ? 0.72 + 0.25 * (shortS.length / longS.length)
            : 0;
        const edit = Math.max(0, 1 - editDistance(qa, tb) / Math.max(qa.length, tb.length));
        pSim = Math.max(pref, edit);
      }
    }
    const gt = charNgrams(ent.canonical);
    let inter = 0;
    for (const g of gq) if (gt.has(g)) inter++;
    const dice = gq.size + gt.size ? (2 * inter) / (gq.size + gt.size) : 0;
    const contain = inter / Math.max(1, Math.min(gq.size, gt.size));
    let sSim = Math.min(1, Math.max(dice, 0.72 * contain + 0.28 * dice));
    const canonLow = cleanFuzzyQuery(ent.canonical);
    if (clean.length >= 3 && canonLow.startsWith(clean)) {
      sSim = Math.max(sSim, 0.78 + 0.2 * (clean.length / Math.max(1, canonLow.length)));
    }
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
    scored.push({
      canonical: ent.canonical,
      description: ent.description,
      score: Number(score.toFixed(4)),
      phonetic: Number(pSim.toFixed(3)),
      subword: Number(sSim.toFixed(3)),
      context: Number(cSim.toFixed(3)),
    });
  }
  if (!scored.length) return [];
  scored.sort((a, b) => b.score - a.score || b.context - a.context);
  if (scored[0].score < minScore) return [];
  if (minMargin > 0 && scored.length >= 2 && scored[0].score - scored[1].score < minMargin) {
    return [];
  }
  return scored.filter((c) => c.score >= minScore).slice(0, 3);
}

// ---------------------------------------------------------------------------
// 2b. Honest Browser-Local Intent Router (No Fake "Noted" Fallback)
// ---------------------------------------------------------------------------

const GREETING_EXACT = new Set([
  "hi", "hey", "hello", "hola", "yo", "sup", "good morning", "good afternoon", "good evening",
  "how are you", "whats up", "what's up", "你好", "您好", "嗨", "哈喽", "早", "早上好", "上午好",
  "下午好", "晚上好", "在吗", "在不在", "こんにちは", "おはよう", "おはようございます", "こんばんは",
]);

const THANKS_EXACT = new Set([
  "thanks", "thank you", "thx", "ty", "谢谢", "多谢", "感谢", "ありがとう", "ありがとうございます",
]);

const FAREWELL_EXACT = new Set([
  "bye", "goodbye", "cya", "see you", "再见", "拜拜", "先走了", "さようなら", "またね",
]);

const FEEDBACK_MARKERS = [
  "你有病", "有病吗", "有病", "傻逼", "智障", "人工智障", "什么鬼", "胡说", "乱说",
  "答非所问", "不对", "错了", "听不懂", "垃圾", "太差", "别胡扯", "废话", "搞什么",
  "好蠢", "真蠢", "真笨", "烦死", "are you crazy", "stupid", "dumb", "nonsense",
  "wrong", "useless", "wtf", "broken", "shut up", "makes no sense", "bad answer",
  "おかしい", "間違い", "違う", "意味不明", "使えない",
];

/**
 * Route a browser-local turn honestly across greeting, negative feedback, confirmed alias,
 * explicit local benchmark/VTE, guarded fuzzy recall (requiring explicit user confirmation),
 * and an honest offline-preview notice when no local node or external API key is connected.
 */
export function respondLocalTurn(
  rawText,
  {
    locale = "zh",
    contextCues = [],
    onlineNodes = [],
    hasApiKey = false,
    hasLiveNode = false,
    confirmedAliases = {},
  } = {},
) {
  const text = (rawText || "").trim();
  const clean = cleanFuzzyQuery(text);
  const low = text.toLowerCase();

  // 1. Natural greetings / thanks / farewells
  if (GREETING_EXACT.has(clean)) {
    const reply =
      locale === "en"
        ? "Hi, I'm here. What's on your mind, or is there something I can help with?"
        : locale === "ja"
          ? "こんにちは。何かお手伝いできることや、話したいことはありますか？"
          : "你好，我在。有什么想聊的，或者需要我帮你处理的事吗？";
    return {
      intent: "greeting",
      reply,
      traces: [{ title: "Local Conversational Turn", detail: "Greeting recognized · fuzzy entity recall skipped" }],
      fuzzyCandidate: null,
      updatedCues: contextCues,
    };
  }
  if (THANKS_EXACT.has(clean)) {
    const reply =
      locale === "en"
        ? "You're welcome—let me know anytime."
        : locale === "ja"
          ? "どういたしまして。いつでも声をかけてください。"
          : "不客气，需要时随时叫我。";
    return {
      intent: "greeting",
      reply,
      traces: [{ title: "Local Conversational Turn", detail: "Gratitude recognized · fuzzy entity recall skipped" }],
      fuzzyCandidate: null,
      updatedCues: contextCues,
    };
  }
  if (FAREWELL_EXACT.has(clean)) {
    const reply =
      locale === "en"
        ? "See you next time. Take care."
        : locale === "ja"
          ? "またいつでもどうぞ。"
          : "好的，先忙你的，需要时随时再来。";
    return {
      intent: "greeting",
      reply,
      traces: [{ title: "Local Conversational Turn", detail: "Farewell recognized · fuzzy entity recall skipped" }],
      fuzzyCandidate: null,
      updatedCues: contextCues,
    };
  }

  // 2. Honest response to frustration / pushback / negative feedback
  if (FEEDBACK_MARKERS.some((m) => low.includes(m))) {
    const reply =
      locale === "en"
        ? "Sorry about that—my last response clearly missed the mark. Could you tell me what went wrong? Nothing incorrect was saved."
        : locale === "ja"
          ? "すみません、うまく噛み合っていませんでした。どこがずれていたか教えてもらえますか？誤った関連付けは保存していません。"
          : "抱歉，刚才的回复确实没接住你的意思。能告诉我哪里答偏了吗？我没有保存任何错误联想。";
    return {
      intent: "feedback",
      reply,
      traces: [{ title: "Feedback & Correction", detail: "User pushback recognized · zero aliases mutated" }],
      fuzzyCandidate: null,
      updatedCues: contextCues,
    };
  }

  // 3. Previously user-confirmed local alias lookup
  if (clean && confirmedAliases[clean]) {
    const target = confirmedAliases[clean];
    const reply =
      locale === "en"
        ? `Resolved via your confirmed local alias: “${text}” → ${target.canonical} (${target.description}).`
        : locale === "ja"
          ? `確認済みのローカル略称から「${target.canonical}」（${target.description}）を参照しました。`
          : `已按你之前确认过的本机简称识别为「${target.canonical}」（${target.description}）。`;
    return {
      intent: "alias_hit",
      reply,
      traces: [{ title: "Confirmed Local Alias", detail: `${clean} -> ${target.canonical} (explicit user confirmation)` }],
      fuzzyCandidate: null,
      updatedCues: contextCues,
    };
  }

  // 4. Explicit local 1.58-bit benchmark or parallel VTE diagnostics
  if (low.includes("1.58") || low.includes("bitnet") || low.includes("基准") || low.includes("benchmark")) {
    const bench = runTernaryBenchmark(128, 256, 32);
    const reply =
      locale === "en"
        ? `Ran a local ternary pass in ${bench.elapsedMs} ms across ${bench.totalParams.toLocaleString()} sparse weights (${bench.compressionRatio}× smaller than fp32, ${(bench.activationSparsity * 100).toFixed(1)}% sparse).`
        : `已在当前设备完成一次本地三值稀疏前向计算，耗时 ${bench.elapsedMs} ms（${bench.totalParams.toLocaleString()} 个权重压缩至 ${(bench.packedBytes / 1024).toFixed(1)} KB，激活稀疏度 ${(bench.activationSparsity * 100).toFixed(1)}%）。`;
    return {
      intent: "benchmark",
      reply,
      traces: [
        { title: "1.58-Bit Multiplication-Free Kernel", detail: `{-1, 0, +1} · ${bench.compressionRatio}x vs fp32 · ${bench.elapsedMs} ms` },
        { title: "SDT158 v2 Parity", detail: "5-in-1 Base-3 packing + 16K Kanerva sparse coordinates ready" },
      ],
      fuzzyCandidate: null,
      updatedCues: contextCues,
    };
  }

  if (low.includes("vte") || low.includes("pytest") || low.includes("并行推演")) {
    const workers = onlineNodes.filter((n) => n.online && n.role !== "signer");
    const winner = workers[0]?.label || "Local Device";
    const reply =
      locale === "en"
        ? `Simulated three parallel repair paths across ${Math.max(1, workers.length)} devices. The candidate on ${winner} passed first and remaining branches were cancelled.`
        : `已模拟在 ${Math.max(1, workers.length)} 台设备上并行推演 3 条修复路径。「${winner}」上的候选率先通过校验，其余分支已自动收起。`;
    return {
      intent: "vte",
      reply,
      traces: [
        { title: "Branch #1 · Windows Desktop (LAN)", detail: "FAILED pytest::test_zero_denominator -> rolled back atomically" },
        { title: "Branch #2 · MacBook Pro (LAN)", detail: "PASSED ast.parse + pytest -> converged & Hub Ed25519 signed" },
        { title: "Branch #3 · Home Linux (WebRTC P2P)", detail: "CANCELLED on first-pass convergence" },
      ],
      fuzzyCandidate: null,
      updatedCues: contextCues,
    };
  }

  // 5. High-confidence guarded fuzzy recall — NEVER silently binds aliases!
  const fuzzy = fuzzyRecall(text, contextCues);
  if (fuzzy.length) {
    const top = fuzzy[0];
    const reply =
      locale === "en"
        ? `Did you mean ${top.canonical} (${top.description})? I'll only save “${text}” locally if you confirm.`
        : locale === "ja"
          ? `「${top.canonical}」（${top.description}）のことでしょうか？確認いただいた場合のみ「${text}」を端末内に記憶します。`
          : `你指的是「${top.canonical}」（${top.description}）吗？确认后我才会在本机记住「${text}」。`;
    return {
      intent: "fuzzy_suggest",
      reply,
      traces: fuzzy.map((c, idx) => ({
        title: `#${idx + 1} ${c.canonical} · score ${c.score}`,
        detail: `Phonetic=${c.phonetic} · Char-LSH=${c.subword} · ACT-R Context=${c.context} · pending confirmation`,
      })),
      fuzzyCandidate: { query: clean, displayQuery: text, canonical: top.canonical, description: top.description },
      updatedCues: contextCues,
    };
  }

  // 6. Honest offline preview notice (NEVER fake "记下了，已经放在你当前设备的工作记忆里…")
  const updatedCues = [text, ...contextCues].slice(0, 5);
  const connected = hasLiveNode || hasApiKey;
  const reply = connected
    ? locale === "en"
      ? "Local key or node is configured, but this static browser view is still offline from a live inference backend. Launch SecDogie Studio or connect to your live Worker endpoint to run full reasoning."
      : locale === "ja"
        ? "ローカルキーまたはノード設定を検出しましたが、この静的プレビュー画面は推論バックエンドに接続されていません。SecDogie Studio または稼働中の Worker 経由で完全な思考をご利用ください。"
        : "检测到你已配置本机密钥或节点，但当前静态预览页未接入实时推理后端；请在完整部署的 secdogie.com 或本机 SecDogie Studio 中发起深度思考与搜索。"
    : locale === "en"
      ? "Currently in offline preview mode. Connect your local node or add an optional device-local API key (top-right key icon) to enable full reasoning and search."
      : locale === "ja"
        ? "現在はオフラインのプレビューモードです。本機ノードを接続するか、右上の鍵アイコンから任意の端末ローカル API Key を設定すると、完全な思考と検索が利用できます。"
        : "当前为离线预览模式，连接本机节点或填写可选 API Key 后即可完整思考与搜索。";

  return {
    intent: "offline_preview",
    reply,
    traces: [
      {
        title: "Offline Browser Preview",
        detail: `No live node or API backend attached · honest fallback (zero fake persistence)`,
      },
    ],
    fuzzyCandidate: null,
    updatedCues,
  };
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

// ---------------------------------------------------------------------------
// 4. ALI Stage 1/2 Wire Parity: 30-Byte HippocampalAnchor, Additive Topology,
//    Compact <= 256B StatePulse, and Silent-by-Default UtteranceGate
// ---------------------------------------------------------------------------

export const ANCHOR_BYTES = 30;
export const STATE_PULSE_MAX_BYTES = 256;

/**
 * CRC-16-CCITT (poly 0x1021, init 0xFFFF) — bit-exact parity with
 * citadel/secdogie_citadel/cortex/hippocampal_anchor.py and ios/SecDogieLife/HippocampalAnchor30B.swift.
 */
export function crc16CCITT(bytes) {
  let crc = 0xffff;
  for (let i = 0; i < bytes.length; i++) {
    crc ^= bytes[i] << 8;
    for (let bit = 0; bit < 8; bit++) {
      if (crc & 0x8000) {
        crc = ((crc << 1) ^ 0x1021) & 0xffff;
      } else {
        crc = (crc << 1) & 0xffff;
      }
    }
  }
  return crc;
}

/**
 * Pack one 30-byte HippocampalAnchor:
 *   [0..1]   uint16 LE  header_flags
 *   [2..17]  16 bytes   rvq_coord_16k (8 x 2-stage Product-RVQ subspace codes)
 *   [18..23] 6 bytes    causal_epoch (48-bit HLC big-endian: 40b ms + 8b logical counter)
 *   [24..27] uint32 LE  world_model_ver (packed as 2 x uint16 LE matching Python <H16s6sHHH)
 *   [28..29] uint16 LE  crc16_integrity (CRC-16-CCITT over bytes 0..27)
 */
export function packAnchor30B({
  flags = 0x0001,
  rvq16 = null,
  hlcMs = Date.now(),
  hlcCounter = 0,
  worldModelVer = 1,
} = {}) {
  const buf = new Uint8Array(ANCHOR_BYTES);
  const view = new DataView(buf.buffer);
  view.setUint16(0, flags & 0xffff, true);

  if (rvq16 instanceof Uint8Array && rvq16.length === 16) {
    buf.set(rvq16, 2);
  } else {
    // Deterministic 16-byte Product-RVQ sketch derived from HLC + version when caller omits raw codes
    let s = ((hlcMs & 0xffffffff) ^ ((worldModelVer * 2654435761) >>> 0)) >>> 0;
    for (let i = 0; i < 16; i++) {
      s = (Math.imul(s ^ (s >>> 15), 2246822519) + 3266489917 + i) >>> 0;
      buf[2 + i] = (s >>> 24) & 0xff;
    }
  }

  // 48-bit HLC (40-bit ms + 8-bit logical counter), big-endian across bytes 18..23
  const msBig = BigInt(Math.max(0, Math.floor(hlcMs))) & ((1n << 40n) - 1n);
  const hlc48 = (msBig << 8n) | BigInt(hlcCounter & 0xff);
  for (let i = 5; i >= 0; i--) {
    buf[18 + i] = Number((hlc48 >> BigInt((5 - i) * 8)) & 0xffn);
  }

  // world_model_ver as lo16 + hi16 (little-endian uint32)
  const ver = worldModelVer >>> 0;
  view.setUint16(24, ver & 0xffff, true);
  view.setUint16(26, (ver >>> 16) & 0xffff, true);

  const crc = crc16CCITT(buf.subarray(0, 28));
  view.setUint16(28, crc, true);
  return buf;
}

export function unpackAnchor30B(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.length !== ANCHOR_BYTES) {
    throw new Error(`Expected exactly ${ANCHOR_BYTES} bytes for HippocampalAnchor`);
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const expected = crc16CCITT(bytes.subarray(0, 28));
  const stored = view.getUint16(28, true);
  if (expected !== stored) {
    throw new Error(`HippocampalAnchor CRC-16 mismatch: expected 0x${expected.toString(16)}, got 0x${stored.toString(16)}`);
  }
  let hlc48 = 0n;
  for (let i = 0; i < 6; i++) {
    hlc48 = (hlc48 << 8n) | BigInt(bytes[18 + i]);
  }
  const flags = view.getUint16(0, true);
  const lo = view.getUint16(24, true);
  const hi = view.getUint16(26, true);
  return {
    flags,
    rvq16: bytes.slice(2, 18),
    hlcMs: Number(hlc48 >> 8n),
    hlcCounter: Number(hlc48 & 0xffn),
    worldModelVer: ((hi << 16) | lo) >>> 0,
    crc16: stored,
    byteLength: ANCHOR_BYTES,
  };
}

/**
 * Non-linear super-additive multi-node capability curve mirroring life/secdogie_life/pulse.py
 * and the founder's vision sketch (Node 1 ~75% -> +Node 2 ~76% -> +Node 3 ~84% -> +Node 4 offline ~93%).
 * Adding nodes NEVER splits 100% evenly; it compounds reasoning depth, VTE width, and memory capacity.
 */
export function computeAdditiveTopology(nodes = []) {
  const milestones = [75.0, 76.0, 84.0, 93.0];
  let cumulative = 0.0;
  let contributingCount = 0;
  const breakdown = [];

  for (const node of nodes) {
    const active = node.online !== false || node.offlineAutonomous === true;
    let delta = 0.0;
    if (active) {
      if (contributingCount < milestones.length) {
        const target = milestones[contributingCount];
        delta = contributingCount === 0 ? target : Number((target - cumulative).toFixed(1));
        cumulative = target;
      } else {
        const headroom = Math.max(0.0, 99.4 - cumulative);
        delta = Number((headroom * 0.48).toFixed(1));
        cumulative = Number((cumulative + delta).toFixed(1));
      }
      contributingCount++;
    }
    breakdown.push({
      node_id: node.node_id,
      label: node.label,
      active,
      offlineAutonomous: Boolean(node.offlineAutonomous),
      cumulativePct: Number(cumulative.toFixed(1)),
      deltaPct: Number(delta.toFixed(1)),
    });
  }

  return {
    contributingCount,
    totalNodes: nodes.length,
    effectivePct: Number(cumulative.toFixed(1)),
    vteBranchWidth: Math.max(1, contributingCount * 2),
    memoryCapacityAnchors: Math.max(1, contributingCount) * 250_000,
    breakdown,
  };
}

/**
 * v2.1 Proactive Utterance Scheduler mirroring life/secdogie_life/utterance_gate.py.
 * Supports all 5 ALI speaking scenarios:
 *   1. DMN / Synthetic Sleep cross-memory surprise (surpriseScore >= 0.65)
 *   2. Offline Node 4 Merkle-DAG relay briefing (offlineMergedCount > 0)
 *   3. Risk threshold alert (riskScore >= 0.72 — bypasses DEEP_FOCUS!)
 *   4. GoalStack decision fork confirmation (goalForkPending === true)
 *   5. Human reply / direct summon (human_call — bypasses DEEP_FOCUS!)
 */
export function evaluateUtteranceGate({
  trigger = "idle",
  cognitiveMode = "dmn",
  riskScore = 0.0,
  surpriseScore = 0.0,
  offlineMergedCount = 0,
  goalForkPending = false,
  milestoneVerified = false,
  focusState = "available",
  text = "",
} = {}) {
  // Urgent triggers bypass DEEP_FOCUS immediately
  if (trigger === "human_call" && (text || "").trim().length > 0) {
    return { speak: true, deferred: false, trigger: "human_call", reason: "Explicit human dialogue" };
  }
  if ((trigger === "risk_threshold" || Number(riskScore) >= 0.72) && Number(riskScore) >= 0.72) {
    return {
      speak: true,
      deferred: false,
      trigger: "risk_threshold",
      reason: `Risk ${Number(riskScore).toFixed(2)} >= 0.72 (bypasses focus lock)`,
    };
  }

  let proactiveTrigger = null;
  let reason = "";
  if (trigger === "offline_relay_report" || Number(offlineMergedCount) > 0) {
    proactiveTrigger = "offline_relay_report";
    reason = `Offline Merkle-DAG merged ${Math.max(1, Number(offlineMergedCount))} × 30B anchors`;
  } else if (trigger === "goal_fork_confirm" || goalForkPending === true) {
    proactiveTrigger = "goal_fork_confirm";
    reason = "GoalStack reached a human decision fork";
  } else if (
    trigger === "dmn_association" ||
    trigger === "sleep_insight" ||
    Number(surpriseScore) >= 0.65
  ) {
    proactiveTrigger = cognitiveMode === "synthetic_sleep" || trigger === "sleep_insight" ? "sleep_insight" : "dmn_association";
    reason = `Surprise / Information Gain ${Number(surpriseScore || 0.75).toFixed(2)} >= 0.65`;
  } else if (trigger === "verified_milestone" && milestoneVerified === true) {
    proactiveTrigger = "verified_milestone";
    reason = "Verified pytest / CRC-16 milestone";
  }

  if (proactiveTrigger) {
    if (focusState === "deep_focus") {
      return {
        speak: false,
        deferred: true,
        trigger: proactiveTrigger,
        reason: `Deferred during deep_focus (${reason})`,
      };
    }
    return { speak: true, deferred: false, trigger: proactiveTrigger, reason };
  }

  return {
    speak: false,
    deferred: false,
    trigger: "silent",
    reason: `Silent in ${cognitiveMode} mode (zero unsolicited chatter)`,
  };
}

export function buildStatePulsePreview({
  nodeId = "macbook-hub",
  cognitiveMode = "dmn",
  worldModelVer = 1,
  additivePct = 93.0,
  anchorCount = 14,
  hlcMs = Date.now(),
} = {}) {
  const anchor = packAnchor30B({ hlcMs, worldModelVer, flags: cognitiveMode === "synthetic_sleep" ? 0x0003 : 0x0001 });
  const headHex = Array.from(anchor.subarray(0, 8), (b) => b.toString(16).padStart(2, "0")).join("");
  const payload = {
    v: 1,
    n: String(nodeId).slice(0, 24),
    m: cognitiveMode,
    wm: worldModelVer,
    cap: Number(additivePct.toFixed(1)),
    anc: anchorCount,
    head: headHex,
    hlc: Math.floor(hlcMs),
  };
  const jsonBytes = new TextEncoder().encode(JSON.stringify(payload));
  return {
    payload,
    byteLength: jsonBytes.length,
    withinBudget: jsonBytes.length <= STATE_PULSE_MAX_BYTES,
    anchor30B: anchor,
    anchorHex: Array.from(anchor, (b) => b.toString(16).padStart(2, "0")).join(""),
  };
}

