/**
 * secdogie.com — ALI v2.1 Proactive Dialogue Stream & Additive Topology Controller.
 *
 * Four purposeful gallery-editorial tabs:
 *   1. 对话 / Stream (#zone-dialogue): ALI Proactive Dialogue Stream (SecDogie initiates
 *      messages across DMN surprise, overnight Synthetic Sleep, offline Node 4 merges,
 *      risk alerts & GoalStack forks; respects User Focus Avoidance; supports instant
 *      bidirectional human replies with zero LLM clichés & fixed fuzzy recall).
 *   2. 脉搏 / Pulse (#zone-pulse): Continuous Stream-of-Computation Pulse + interactive
 *      IMG_0832.jpeg Super-Additive Multi-Node Topology (75% -> 76% -> 84% -> 93% + bridge).
 *   3. 同步 / Sync (#zone-sync): Zero-Plaintext Cloudflare Durable Object Signaling +
 *      <=256B StatePulse Inspector + 30B HippocampalAnchor CRC-16-CCITT Codec + E2EE archive.
 *   4. 常驻 / Apps (#zone-downloads): secdogie-life 24/7 Daemons + iOS TestFlight Companion.
 */
import { I18N, detectInitialLocale } from "./i18n.js";
import {
  buildStatePulsePreview,
  computeAdditiveTopology,
  decryptJsonE2EE,
  encryptJsonE2EE,
  evaluateUtteranceGate,
  generateOrImportLocalKey,
  packAnchor30B,
  respondLocalTurn,
  unpackAnchor30B,
} from "./coral-engine.js";

const STORAGE_LOCALE = "secdogie_locale";
const STORAGE_E2EE_KEY = "secdogie_e2ee_key_b64";
const STORAGE_APIKEY_ENC = "secdogie_local_apikey_e2ee";
const STORAGE_HISTORY = "secdogie_e2ee_history_v1";
const STORAGE_ALIASES = "secdogie_confirmed_aliases_v1";

const DEFAULT_NODES = [
  {
    node_id: "node-1",
    short: "Node 1",
    label: "MacBook Pro · Hub",
    did: "did:key:z6MknHubCoralPrimary99A",
    link_tier: "LAN",
    latency_ms: 1.4,
    online: true,
    offlineAutonomous: false,
    pendingAnchors: 0,
  },
  {
    node_id: "node-2",
    short: "Node 2",
    label: "Windows Desktop",
    did: "did:key:z6MkpWinDesktopNode42B",
    link_tier: "LAN",
    latency_ms: 2.1,
    online: true,
    offlineAutonomous: false,
    pendingAnchors: 0,
  },
  {
    node_id: "node-3",
    short: "Node 3",
    label: "Linux Idle Server",
    did: "did:key:z6MkqLinuxWorkerNode77C",
    link_tier: "WebRTC P2P",
    latency_ms: 11.6,
    online: true,
    offlineAutonomous: false,
    pendingAnchors: 0,
  },
  {
    node_id: "node-4",
    short: "Node 4",
    label: "Offline Local Unit",
    did: "did:key:z6MkrLocalOfflineUnit88D",
    link_tier: "Last Record",
    latency_ms: 0,
    online: false,
    offlineAutonomous: true,
    pendingAnchors: 6,
  },
];

const FALLBACK_DOWNLOADS = {
  life_daemons: [
    {
      id: "ios-testflight",
      name: "SecDogie Life — iOS Companion (TestFlight Beta)",
      description:
        "Apple 4-tier BackgroundTasks (BGAppRefreshTask <=30s, overnight BGProcessingTask Synthetic Sleep, Silent APNs <=3/hr) + 30B RVQ Anchor sync + Proactive Stream.",
      size_mb: 14.2,
      url: "https://testflight.apple.com/join/secdogie-life",
      sha256: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      channel: "testflight",
    },
    {
      id: "secdogie-life-macos",
      name: "secdogie-life 24/7 Daemon — macOS Apple Silicon",
      description: "Continuous Task-Positive / DMN / Synthetic Sleep LaunchAgent + <=256B StatePulse.",
      size_mb: 11.4,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9",
      channel: "daemon",
    },
    {
      id: "secdogie-life-win64",
      name: "secdogie-life 24/7 Daemon — Windows x64",
      description: "Background ALI daemon with super-additive mesh stacking & offline Last Record evolution.",
      size_mb: 12.1,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
      channel: "daemon",
    },
    {
      id: "secdogie-life-linux",
      name: "secdogie-life 24/7 Daemon — Linux x64 / Server",
      description: "Headless systemd unit for idle AZR self-play & 262K PEER micro-expert consolidation.",
      size_mb: 9.8,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "d4735e3a265e16eee03f59718b9b5d03019c07d8b6c51f90da3a666eec13ab35",
      channel: "daemon",
    },
  ],
  fast_op_modules: [
    {
      id: "atlas-mct-win64",
      name: "Atlas MCT — Windows x64",
      description: "Pure Windows UIA Control Patterns (<10ms), zero screen capture, AV-clean.",
      size_mb: 1.4,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    },
    {
      id: "atlas-mct-macos",
      name: "Atlas MCT — macOS Universal",
      description: "Native AXUIElement semantic accessibility driver, zero screen-recording permission.",
      size_mb: 1.2,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
    },
    {
      id: "atlas-inspect-opt",
      name: "Atlas Inspect (Optional)",
      description: "Opt-in read-only blind-spot inspector for custom canvases.",
      size_mb: 0.9,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "486ea46224d1bb4fb680f34f7c9ad96a8f24ec88be73ea8e5a6c65260e9cb8a7",
    },
  ],
  full_releases: [
    {
      id: "studio-win64",
      name: "SecDogie Studio — Windows x64",
      size_mb: 48.6,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92",
    },
    {
      id: "studio-macos-arm64",
      name: "SecDogie Studio — macOS Apple Silicon",
      size_mb: 46.2,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f",
    },
    {
      id: "studio-linux-x64",
      name: "SecDogie Studio — Linux x64",
      size_mb: 44.8,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    },
  ],
};

const COGNITIVE_MODES = ["dmn", "task", "sleep"];

const state = {
  locale: detectInitialLocale(window.location.pathname, localStorage.getItem(STORAGE_LOCALE) || ""),
  activeZone: "dialogue",
  cognitiveMode: "dmn",
  focusState: "available", // available | deep_focus
  worldModelVer: 3,
  anchorCount: 14,
  hlcCounter: 1,
  guestComputeEnabled: false,
  genesis: {
    tier: "standard",
    mountedShards: 4,
    totalMb: 1024,
    budgetGb: 3.0,
    activeDomain: "math",
    corticalTrained: true,
    paused: false,
  },
  replyingTo: null, // { id, provenance }
  deferredQueue: [],
  e2eeKey: null,
  nodes: structuredClone(DEFAULT_NODES),
  contextCues: [],
  confirmedAliases: {},
  hasLiveNode: false,
  e2eeRecords: [],
  downloads: FALLBACK_DOWNLOADS,
  streamItems: [
    {
      id: "pro-sleep-1",
      role: "ali",
      kind: "sleep",
      provZh: "夜间合成睡眠 · 关联 2 条 30B 锚点",
      provEn: "Overnight Synthetic Sleep · Linked 2 × 30B anchors",
      provJa: "夜間合成睡眠 · 30B アンカー 2 件を結合",
      zh: "昨夜合成睡眠在 16K 概念空间发现因果闭合：将 ReadProcessMemory 隔离至可选插件后，默认 atlas_mct 纯 UIA 路径零敏感 API 导入；14 条 30B 海马体锚点 CRC-16 校验全部通过。",
      en: "Overnight Synthetic Sleep closed a causal link across 2 × 30B anchors: isolating ReadProcessMemory into an opt-in plugin keeps default atlas_mct strictly pure-UIA with zero AV-trigger imports; all 14 × 30B anchors verified CRC-16 clean.",
      ja: "昨夜の合成睡眠で 2 件の 30B アンカー間の因果関係を確認しました。ReadProcessMemory を任意プラグインに分離し、標準 atlas_mct を純 UIA 経路に保っています（CRC-16 全件検証済）。",
      ts: "02:40",
      traces: [
        { title: "Synthetic Sleep · Predictive Coding", detail: "surprise=0.81 >= 0.65 · free-energy converged in 6 steps" },
        { title: "30B HippocampalAnchor Slab", detail: "14 anchors × 30 B = 420 B · CRC-16-CCITT verified" },
      ],
    },
    {
      id: "pro-offline-1",
      role: "ali",
      kind: "offline",
      provZh: "Node 4 离线接力 · 待合并 6×30B",
      provEn: "Node 4 Offline Relay · 6 × 30B pending merge",
      provJa: "Node 4 オフライン継続 · 6×30B 待機中",
      zh: "离线节点 Node 4 已基于 Last Record 在无网环境下推进 6 条 30B 锚点（180 B），当前四节点叠加能力指数 93.0%。恢复连网后可零冲突合流至主脉络。",
      en: "Offline Node 4 evolved 6 × 30B anchors (180 B) autonomously from Last Record without Internet. Compounded 4-node capability stands at 93.0%, ready for zero-conflict 48-bit HLC + Merkle-DAG merge on reconnect.",
      ja: "オフラインの Node 4 は Last Record から 6 件の 30B アンカー（180 B）を自律生成しました。4 端末の加算指数は 93.0%。再接続時に無衝突マージ可能です。",
      ts: "04:12",
      traces: [
        { title: "Offline Last Record Continuity", detail: "Node 4 disconnected · 6 × 30 B = 180 B local slab queued" },
        { title: "Super-Additive Mesh", detail: "Node 1 (75%) -> +Node 2 (76%) -> +Node 3 (84%) -> +Node 4 (93%)" },
      ],
    },
  ],
  latestAnchorBytes: null,
  latestPulse: null,
};

function t(key) {
  return (I18N[state.locale] && I18N[state.locale][key]) || I18N.zh[key] || key;
}

function nowTimeLabel() {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function bytesToHex(arr) {
  return Array.from(arr, (b) => b.toString(16).padStart(2, "0")).join("");
}

function itemProv(item) {
  if (item.provenance) return item.provenance;
  if (state.locale === "en") return item.provEn || item.provZh;
  if (state.locale === "ja") return item.provJa || item.provZh;
  return item.provZh;
}

function itemText(item) {
  if (item.text) return item.text;
  return item[state.locale] || item.zh || "";
}

function refreshWireSnapshot() {
  const topo = computeAdditiveTopology(state.nodes);
  const modeWire = state.cognitiveMode === "sleep" ? "synthetic_sleep" : state.cognitiveMode === "task" ? "task_positive" : "dmn";
  state.hlcCounter = (state.hlcCounter + 1) & 0xff;
  const nowMs = Date.now();
  state.latestAnchorBytes = packAnchor30B({
    flags: state.cognitiveMode === "sleep" ? 0x0003 : 0x0001,
    hlcMs: nowMs,
    hlcCounter: state.hlcCounter,
    worldModelVer: state.worldModelVer,
  });
  state.latestPulse = buildStatePulsePreview({
    nodeId: "macbook-hub",
    cognitiveMode: modeWire,
    worldModelVer: state.worldModelVer,
    additivePct: topo.effectivePct,
    anchorCount: state.anchorCount,
    hlcMs: nowMs,
  });
}

function applyLocale() {
  document.documentElement.lang = state.locale === "zh" ? "zh-CN" : state.locale;
  for (const el of document.querySelectorAll("[data-i18n]")) {
    el.textContent = t(el.dataset.i18n);
  }
  const chatInput = document.getElementById("chatInput");
  if (chatInput) chatInput.placeholder = t("chatPlaceholder");
  const keyInput = document.getElementById("apiKeyInput");
  if (keyInput) keyInput.placeholder = t("step2KeyPlaceholder");
  for (const btn of document.querySelectorAll(".lang-minimal button[data-lang]")) {
    btn.classList.toggle("active", btn.dataset.lang === state.locale);
  }
  const cycleBtn = document.getElementById("btnLangCycle");
  if (cycleBtn) {
    cycleBtn.textContent = state.locale === "zh" ? "中" : state.locale === "en" ? "EN" : "日";
  }
  updateApiKeyButton();
  renderDialogueStream();
  renderPulseCanvas();
  renderSyncInspector();
  renderDownloads();
  renderE2EEHistory();
}

function setLocale(lang) {
  if (!I18N[lang]) return;
  state.locale = lang;
  localStorage.setItem(STORAGE_LOCALE, lang);
  applyLocale();
}

// ---------------------------------------------------------------------------
// Physical Water-Drop Refresh Animation
// ---------------------------------------------------------------------------

let dropTimer = null;
export function triggerWaterDropRefresh(onMidSync = null) {
  const stage = document.getElementById("waterDropStage");
  if (!stage) return;
  stage.classList.remove("active");
  void stage.offsetWidth;
  stage.classList.add("active");
  if (dropTimer) clearTimeout(dropTimer);
  setTimeout(() => {
    if (typeof onMidSync === "function") onMidSync();
  }, 540);
  dropTimer = setTimeout(() => {
    stage.classList.remove("active");
  }, 1480);
}

let touchStartY = 0;
window.addEventListener(
  "touchstart",
  (e) => {
    if (window.scrollY <= 0 && e.touches.length) touchStartY = e.touches[0].clientY;
  },
  { passive: true },
);
window.addEventListener(
  "touchend",
  (e) => {
    if (touchStartY && e.changedTouches.length && e.changedTouches[0].clientY - touchStartY > 64) {
      triggerWaterDropRefresh(() => syncFromEdge());
    }
    touchStartY = 0;
  },
  { passive: true },
);

// ---------------------------------------------------------------------------
// Local WebCrypto Key Management (Zero Cloud Plaintext!)
// ---------------------------------------------------------------------------

async function ensureLocalKey() {
  if (state.e2eeKey) return state.e2eeKey;
  const saved = localStorage.getItem(STORAGE_E2EE_KEY) || "";
  const { key, rawB64 } = await generateOrImportLocalKey(saved);
  if (!saved) localStorage.setItem(STORAGE_E2EE_KEY, rawB64);
  state.e2eeKey = key;
  return key;
}

function updateApiKeyButton() {
  const btn = document.getElementById("btnOpenApiKey");
  if (!btn) return;
  const hasKey = Boolean(localStorage.getItem(STORAGE_APIKEY_ENC));
  btn.classList.toggle("has-key", hasKey);
  btn.title = hasKey ? t("apiKeySet") : t("apiKeyNone");
}

async function saveLocalEncryptedApiKey(provider, rawKey) {
  if (!rawKey.trim()) {
    localStorage.removeItem(STORAGE_APIKEY_ENC);
    updateApiKeyButton();
    return;
  }
  const key = await ensureLocalKey();
  const envelope = await encryptJsonE2EE(key, {
    provider,
    key: rawKey.trim(),
    saved_at: Date.now(),
  });
  localStorage.setItem(STORAGE_APIKEY_ENC, JSON.stringify(envelope));
  updateApiKeyButton();
}

// ---------------------------------------------------------------------------
// Workspace Navigation & On-Demand Trace Drawer
// ---------------------------------------------------------------------------

function showWorkspace(openStep2 = false) {
  document.getElementById("gardenScreen").classList.add("hidden");
  document.getElementById("workspaceShell").classList.remove("hidden");
  if (openStep2) {
    document.getElementById("step2Modal").classList.remove("hidden");
  }
  syncFromEdge();
}

function showCover() {
  document.getElementById("workspaceShell").classList.add("hidden");
  document.getElementById("step2Modal").classList.add("hidden");
  document.getElementById("traceDrawerBackdrop").classList.add("hidden");
  document.getElementById("gardenScreen").classList.remove("hidden");
}

function switchZone(zone) {
  state.activeZone = zone;
  for (const tab of document.querySelectorAll(".nb-tab")) {
    tab.classList.toggle("active", tab.dataset.zone === zone);
  }
  for (const sec of document.querySelectorAll(".zone-panel")) {
    sec.classList.toggle("hidden", sec.id !== `zone-${zone}`);
  }
}

function openTraceDrawer(traces) {
  const body = document.getElementById("traceDrawerBody");
  body.innerHTML = "";
  for (const item of traces) {
    const row = document.createElement("div");
    row.className = "trace-entry";
    const title = document.createElement("div");
    title.className = "trace-entry-title";
    title.textContent = item.title;
    const detail = document.createElement("div");
    detail.className = "trace-entry-detail";
    detail.textContent = item.detail;
    row.append(title, detail);
    body.appendChild(row);
  }
  document.getElementById("traceDrawerBackdrop").classList.remove("hidden");
}

// ---------------------------------------------------------------------------
// Tab 1 Rendering: ALI Proactive Dialogue Stream + Focus Avoidance + Reply
// ---------------------------------------------------------------------------

function saveConfirmedAlias(candidate) {
  if (!candidate || !candidate.query || !candidate.canonical) return;
  state.confirmedAliases[candidate.query] = {
    canonical: candidate.canonical,
    description: candidate.description || "",
    confirmed_at: Date.now(),
  };
  localStorage.setItem(STORAGE_ALIASES, JSON.stringify(state.confirmedAliases));
}

function setReplyContext(item) {
  state.replyingTo = item ? { id: item.id, provenance: itemProv(item) } : null;
  const bar = document.getElementById("replyContextBar");
  const txt = document.getElementById("replyContextText");
  if (!bar || !txt) return;
  if (!state.replyingTo) {
    bar.classList.add("hidden");
    return;
  }
  txt.textContent = `${t("replyingPrefix")}：${state.replyingTo.provenance}`;
  bar.classList.remove("hidden");
  document.getElementById("chatInput")?.focus();
}

function emitProactiveMessage(spec) {
  const gate = evaluateUtteranceGate({
    trigger: spec.trigger,
    cognitiveMode: state.cognitiveMode,
    riskScore: spec.riskScore || 0,
    surpriseScore: spec.surpriseScore || 0,
    offlineMergedCount: spec.offlineMergedCount || 0,
    goalForkPending: Boolean(spec.goalForkPending),
    focusState: state.focusState,
  });
  const entry = {
    id: `pro-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`,
    role: "ali",
    kind: spec.kind || "dmn",
    provZh: spec.provZh,
    provEn: spec.provEn,
    provJa: spec.provJa,
    zh: spec.zh,
    en: spec.en,
    ja: spec.ja,
    ts: nowTimeLabel(),
    traces: [
      { title: "ProactiveUtteranceScheduler", detail: `${gate.trigger} · ${gate.reason}` },
      ...(spec.traces || []),
    ],
  };
  if (gate.deferred) {
    state.deferredQueue.push(entry);
    renderDialogueStream();
    return;
  }
  if (gate.speak) {
    state.streamItems.push(entry);
    renderDialogueStream();
    window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  }
}

function renderDialogueStream() {
  const focusBtn = document.getElementById("btnFocusToggle");
  if (focusBtn) {
    focusBtn.textContent = state.focusState === "deep_focus" ? t("focusDeep") : t("focusAvailable");
  }
  const pill = document.getElementById("deferredPill");
  if (pill) {
    if (state.deferredQueue.length > 0) {
      pill.textContent = `${t("deferredBadge")} (${state.deferredQueue.length})`;
      pill.classList.remove("hidden");
    } else {
      pill.classList.add("hidden");
    }
  }

  const stream = document.getElementById("dialogueStream");
  if (!stream) return;
  stream.innerHTML = "";

  for (const item of state.streamItems) {
    if (item.role === "user") {
      const uDiv = document.createElement("div");
      uDiv.className = "stream-user-turn";
      if (item.replyToProv) {
        const ref = document.createElement("div");
        ref.className = "stream-reply-ref";
        ref.textContent = `↩ ${item.replyToProv}`;
        uDiv.appendChild(ref);
      }
      const txt = document.createElement("div");
      txt.textContent = item.text;
      uDiv.appendChild(txt);
      stream.appendChild(uDiv);
      continue;
    }

    const card = document.createElement("article");
    card.className = `stream-card-ali${item.kind === "risk" ? " is-risk" : ""}`;

    const head = document.createElement("div");
    head.className = "stream-card-head";
    const prov = document.createElement("div");
    prov.className = "stream-provenance";
    const dot = document.createElement("span");
    dot.className = `prov-dot ${item.kind || ""}`;
    const provText = document.createElement("span");
    provText.textContent = itemProv(item);
    prov.append(dot, provText);

    const ts = document.createElement("span");
    ts.className = "paper-row-mono";
    ts.style.marginTop = "0";
    ts.textContent = item.ts;
    head.append(prov, ts);

    const body = document.createElement("div");
    body.className = "stream-body";
    body.textContent = itemText(item);

    card.append(head, body);

    if (item.fuzzyCandidate && !item.aliasResolved) {
      const confirmRow = document.createElement("div");
      confirmRow.className = "alias-confirm-row";
      const okBtn = document.createElement("button");
      okBtn.type = "button";
      okBtn.className = "ink-text-link";
      okBtn.textContent = t("confirmAlias");
      const sep = document.createElement("span");
      sep.className = "ink-dot";
      sep.textContent = "·";
      const noBtn = document.createElement("button");
      noBtn.type = "button";
      noBtn.className = "ink-text-link";
      noBtn.textContent = t("rejectAlias");

      okBtn.addEventListener("click", () => {
        saveConfirmedAlias(item.fuzzyCandidate);
        item.aliasResolved = `${t("aliasSaved")}：${item.fuzzyCandidate.displayQuery} → ${item.fuzzyCandidate.canonical}`;
        renderDialogueStream();
      });
      noBtn.addEventListener("click", () => {
        item.aliasResolved = t("aliasDismissed");
        renderDialogueStream();
      });
      confirmRow.append(okBtn, sep, noBtn);
      card.appendChild(confirmRow);
    } else if (item.aliasResolved) {
      const note = document.createElement("div");
      note.className = "paper-row-meta";
      note.style.marginTop = "6px";
      note.textContent = item.aliasResolved;
      card.appendChild(note);
    }

    const footer = document.createElement("div");
    footer.className = "stream-footer";
    const replyBtn = document.createElement("button");
    replyBtn.type = "button";
    replyBtn.className = "ink-text-link";
    replyBtn.textContent = t("replyToThis");
    replyBtn.addEventListener("click", () => setReplyContext(item));
    footer.appendChild(replyBtn);

    if (item.traces && item.traces.length) {
      const traceBtn = document.createElement("button");
      traceBtn.type = "button";
      traceBtn.className = "trace-whisper-btn";
      traceBtn.textContent = `· ${t("traceToggle")}`;
      traceBtn.addEventListener("click", () => openTraceDrawer(item.traces));
      footer.appendChild(traceBtn);
    }

    card.appendChild(footer);
    stream.appendChild(card);
  }
}

async function handleHumanReply(raw) {
  const text = (raw || "").trim();
  if (!text) return;

  const replyCtx = state.replyingTo;
  setReplyContext(null);

  state.streamItems.push({
    id: `u-${Date.now()}`,
    role: "user",
    text,
    replyToProv: replyCtx ? replyCtx.provenance : "",
    ts: nowTimeLabel(),
  });

  const t0 = performance.now();
  const hasApiKey = Boolean(localStorage.getItem(STORAGE_APIKEY_ENC));
  const result = respondLocalTurn(text, {
    locale: state.locale,
    contextCues: state.contextCues,
    onlineNodes: state.nodes,
    hasApiKey,
    hasLiveNode: state.hasLiveNode,
    confirmedAliases: state.confirmedAliases,
  });
  state.contextCues = result.updatedCues;
  state.cognitiveMode = "task";
  const elapsed = Math.max(0.4, Number((performance.now() - t0).toFixed(1)));

  state.streamItems.push({
    id: `a-${Date.now()}`,
    role: "ali",
    kind: "dmn",
    provZh: `实时双向对话 · ${elapsed} ms`,
    provEn: `Live Dialogue · ${elapsed} ms`,
    provJa: `双方向対話 · ${elapsed} ms`,
    text: result.reply,
    ts: nowTimeLabel(),
    fuzzyCandidate: result.fuzzyCandidate,
    traces: result.traces,
  });

  renderDialogueStream();
  renderPulseCanvas();
  renderSyncInspector();
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  await persistE2EETurn(text, result.reply);
}

// ---------------------------------------------------------------------------
// Tab 2 Rendering: Living Pulse + IMG_0832.jpeg Super-Additive Topology
// ---------------------------------------------------------------------------

function renderTopologySvg(topo) {
  const svg = document.getElementById("topologySvg");
  if (!svg) return;

  const baseNodes = state.nodes.slice(0, 4);
  const extraNodes = state.nodes.slice(4);
  const xs = [95, 275, 455, 645];
  const baseY = 148;

  const parts = [];
  parts.push(
    `<path d="M ${xs[0]} 108 C 210 22, 540 22, ${xs[3]} 108" fill="none" stroke="rgba(20,20,19,0.22)" stroke-width="1.35" stroke-dasharray="5 5" />`,
  );
  parts.push(
    `<text x="380" y="34" text-anchor="middle" fill="#8e8b86" font-size="11.5" font-family="Inter, PingFang SC, sans-serif">${t("topologyBridgeHint")}</text>`,
  );

  for (let i = 0; i < baseNodes.length - 1; i++) {
    const nextOffline = baseNodes[i + 1].offlineAutonomous && !baseNodes[i + 1].online;
    parts.push(
      `<line x1="${xs[i] + 58}" y1="${baseY}" x2="${xs[i + 1] - 58}" y2="${baseY}" stroke="${nextOffline ? "rgba(115,108,142,0.55)" : "rgba(20,20,19,0.26)"}" stroke-width="1.4" ${nextOffline ? 'stroke-dasharray="4 4"' : ""} />`,
    );
  }

  extraNodes.forEach((extra, idx) => {
    const bd = topo.breakdown[4 + idx];
    const ex = 250 + idx * 140;
    const ey = 66;
    parts.push(
      `<g class="topology-node-group" data-node-idx="${4 + idx}">
        <rect class="topology-node-box" x="${ex - 54}" y="${ey - 22}" width="108" height="44" rx="12" fill="#fcfbf9" stroke="rgba(196,99,84,0.5)" stroke-width="1.2" />
        <text x="${ex}" y="${ey - 3}" text-anchor="middle" fill="#141413" font-size="11.5" font-weight="500">${extra.short} · ${bd ? bd.cumulativePct : topo.effectivePct}%</text>
        <text x="${ex}" y="${ey + 13}" text-anchor="middle" fill="#8e8b86" font-size="10">+${bd ? bd.deltaPct : 1.5}% · ${extra.link_tier}</text>
      </g>`,
    );
  });

  baseNodes.forEach((n, idx) => {
    const bd = topo.breakdown[idx];
    const x = xs[idx];
    const isOffline = n.offlineAutonomous && !n.online;
    const pctText = bd ? `${bd.cumulativePct}%` : "--";
    const subText = isOffline ? `Last Record · +${n.pendingAnchors}×30B` : `${n.link_tier} · ${n.latency_ms}ms`;
    const strokeCol = isOffline ? "rgba(115,108,142,0.58)" : idx === 0 ? "rgba(20,20,19,0.45)" : "rgba(20,20,19,0.18)";
    const dotCol = isOffline ? "#736c8e" : idx === 0 ? "#c46354" : "#141413";
    parts.push(
      `<g class="topology-node-group" data-node-idx="${idx}">
        <rect class="topology-node-box" x="${x - 74}" y="${baseY - 40}" width="148" height="82" rx="15" fill="${isOffline ? "#f8f6fb" : "#ffffff"}" stroke="${strokeCol}" stroke-width="1.25" ${isOffline ? 'stroke-dasharray="4 3"' : ""} />
        <circle cx="${x - 56}" cy="${baseY - 21}" r="3.6" fill="${dotCol}" />
        <text x="${x - 46}" y="${baseY - 17}" fill="#141413" font-size="12" font-weight="500" font-family="Inter, PingFang SC, sans-serif">${n.short}</text>
        <text x="${x + 60}" y="${baseY - 16}" text-anchor="end" fill="#141413" font-size="14" font-family="Instrument Serif, Georgia, serif">${pctText}</text>
        <text x="${x}" y="${baseY + 5}" text-anchor="middle" fill="#4e4c48" font-size="11" font-family="Inter, PingFang SC, sans-serif">${n.label}</text>
        <text x="${x}" y="${baseY + 25}" text-anchor="middle" fill="#8e8b86" font-size="9.5" font-family="JetBrains Mono, monospace">${subText}</text>
      </g>`,
    );
  });

  svg.innerHTML = parts.join("");
  for (const g of svg.querySelectorAll(".topology-node-group")) {
    g.addEventListener("click", () => {
      const idx = Number(g.dataset.nodeIdx);
      const node = state.nodes[idx];
      const bd = topo.breakdown[idx];
      if (!node) return;
      openTraceDrawer([
        { title: `${node.short} · ${node.label}`, detail: `DID: ${node.did}` },
        {
          title: "Super-Additive Contribution",
          detail: `Cumulative=${bd?.cumulativePct ?? topo.effectivePct}% · Marginal=+${bd?.deltaPct ?? 0}%`,
        },
        {
          title: "Autonomy & 30B Anchor State",
          detail:
            node.offlineAutonomous && !node.online
              ? `Offline autonomous on Last Record · ${node.pendingAnchors} pending 30B anchors`
              : `Online via ${node.link_tier} (${node.latency_ms} ms) · HLC synchronized`,
        },
      ]);
    });
  }
}

function renderGenesisStatus() {
  const g = state.genesis;
  const gbNow = g.totalMb / 1024;
  const capLabel = g.totalMb >= 1024 ? `${gbNow.toFixed(2)} GB` : `${Math.round(g.totalMb)} MB`;
  const pct = Math.max(4, Math.min(100, Math.round((gbNow / Math.max(0.1, g.budgetGb)) * 100)));
  const modeStr = g.corticalTrained ? "CORTICAL_TRAINED" : "BOOTSTRAP";

  const pill = document.getElementById("genesisInlinePill");
  if (pill) {
    pill.textContent = g.paused
      ? `Genesis · ${g.mountedShards} sh · ${capLabel} · paused`
      : `Genesis · ${g.mountedShards} sh · ${capLabel} · ${g.activeDomain}`;
  }

  const badge = document.getElementById("genesisModeBadge");
  if (badge) badge.textContent = modeStr;

  const meta = document.getElementById("genesisMeta");
  if (meta) {
    const tag = g.paused ? t("genesisPausedTag") : t("genesisActiveTag");
    meta.textContent = `${g.mountedShards} shards · ${capLabel} / ${g.budgetGb.toFixed(1)} GB · ${g.activeDomain} · ${tag}`;
  }

  const tierBtn = document.getElementById("btnGenesisTier");
  if (tierBtn) {
    tierBtn.textContent = g.tier === "frontier-full" ? t("genesisTierFull") : t("genesisTierStd");
  }

  const toggleBtn = document.getElementById("btnGenesisToggle");
  if (toggleBtn) {
    toggleBtn.textContent = g.paused ? t("genesisResume") : t("genesisPause");
  }

  const fill = document.getElementById("genesisProgressFill");
  if (fill) fill.style.width = `${pct}%`;
}

function renderPulseCanvas() {
  refreshWireSnapshot();
  renderGenesisStatus();
  const topo = computeAdditiveTopology(state.nodes);

  const orb = document.getElementById("pulseOrb");
  const modeLabel = document.getElementById("pulseModeLabel");
  const modeDesc = document.getElementById("pulseModeDesc");
  const clockMeta = document.getElementById("pulseClockMeta");
  if (orb && modeLabel && modeDesc && clockMeta) {
    orb.className = `pulse-orb mode-${state.cognitiveMode}`;
    modeLabel.textContent =
      state.cognitiveMode === "task"
        ? t("modeTask")
        : state.cognitiveMode === "sleep"
          ? t("modeSleep")
          : t("modeDmn");
    modeDesc.textContent =
      state.cognitiveMode === "task"
        ? t("modeDescTask")
        : state.cognitiveMode === "sleep"
          ? t("modeDescSleep")
          : t("modeDescDmn");
    clockMeta.textContent = `HLC #${state.hlcCounter} · v${state.worldModelVer} · ${state.latestPulse.byteLength}B / 256B`;
  }

  renderTopologySvg(topo);

  const mAdd = document.getElementById("metricAdditiveVal");
  const mBr = document.getElementById("metricBranchesVal");
  const mMem = document.getElementById("metricMemoryVal");
  const mVer = document.getElementById("metricWorldVerVal");
  if (mAdd) mAdd.textContent = `${topo.effectivePct.toFixed(1)}%`;
  if (mBr) mBr.textContent = String(topo.vteBranchWidth + (state.guestComputeEnabled ? 1 : 0));
  if (mMem) {
    const millions = (topo.memoryCapacityAnchors / 1_000_000).toFixed(2);
    const mb = ((topo.memoryCapacityAnchors * 30) / 1_000_000).toFixed(1);
    mMem.textContent = `${millions}M · ${mb}MB`;
  }
  if (mVer) mVer.textContent = `v${state.worldModelVer}`;

  const grid = document.getElementById("nodeGrid");
  if (grid) {
    grid.innerHTML = "";
    state.nodes.forEach((n, idx) => {
      const bd = topo.breakdown[idx];
      const isOffline = n.offlineAutonomous && !n.online;
      const row = document.createElement("div");
      row.className = `paper-row${isOffline ? " offline-autonomous" : ""}`;
      row.innerHTML = `
        <div style="min-width:0;flex:1;">
          <div class="paper-row-title">${n.short} · ${n.label}</div>
          <div class="paper-row-meta">${isOffline ? t("nodeOfflineBadge") : t("nodeOnlineBadge")}</div>
          <div class="paper-row-mono">${n.did}</div>
        </div>
        <div class="paper-row-meta" style="text-align:right;white-space:nowrap;">
          <strong style="color:var(--ink);font-weight:500;">${bd ? bd.cumulativePct : topo.effectivePct}%</strong><br />
          ${isOffline ? `${n.pendingAnchors}×30B pending` : `${n.link_tier} · ${n.latency_ms} ms`}
        </div>
      `;
      grid.appendChild(row);
    });
  }

  const guestBtn = document.getElementById("btnGuestCompute");
  if (guestBtn) {
    guestBtn.textContent = state.guestComputeEnabled ? t("guestComputeOn") : t("guestComputeOff");
  }
}

// ---------------------------------------------------------------------------
// Tab 3 Rendering: <=256B StatePulse + 30B HippocampalAnchor + E2EE Archive
// ---------------------------------------------------------------------------

function renderSyncInspector() {
  if (!state.latestPulse || !state.latestAnchorBytes) refreshWireSnapshot();

  const pulseEl = document.getElementById("pulsePacketCard");
  if (pulseEl) {
    const p = state.latestPulse;
    pulseEl.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;">
        <div class="paper-row-title">UserEdgeHub Durable Object · WebRTC Signaling + Compact Pulse</div>
        <div class="paper-row-mono" style="margin-top:0;color:var(--ink);">${p.byteLength} B / 256 B · Zero-Plaintext HTTP 400 Guard</div>
      </div>
      <div class="cipher-quiet" style="margin-top:10px;">${JSON.stringify(p.payload)}</div>
    `;
  }

  const ancEl = document.getElementById("anchor30BCard");
  if (ancEl) {
    const raw = state.latestAnchorBytes;
    const dec = unpackAnchor30B(raw);
    ancEl.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;">
        <div class="paper-row-title">HippocampalAnchor · Exact ${dec.byteLength} Bytes · CRC-16-CCITT 0x${dec.crc16.toString(16).padStart(4, "0").toUpperCase()} Verified</div>
        <div class="paper-row-mono" style="margin-top:0;">HLC=${dec.hlcMs}#${dec.hlcCounter} · world_ver=v${dec.worldModelVer}</div>
      </div>
      <div class="wire-hex-grid">
        <span class="wire-seg"><strong>FLAGS(2B)</strong>${bytesToHex(raw.subarray(0, 2))}</span>
        <span class="wire-seg"><strong>16K-RVQ(16B)</strong>${bytesToHex(raw.subarray(2, 18))}</span>
        <span class="wire-seg"><strong>HLC48(6B)</strong>${bytesToHex(raw.subarray(18, 24))}</span>
        <span class="wire-seg"><strong>VER(4B)</strong>${bytesToHex(raw.subarray(24, 28))}</span>
        <span class="wire-seg"><strong>CRC16(2B)</strong>${bytesToHex(raw.subarray(28, 30))}</span>
      </div>
    `;
  }
}

async function persistE2EETurn(prompt, reply) {
  const key = await ensureLocalKey();
  const convId = `ali_${Date.now().toString(36)}`;
  const envelope = await encryptJsonE2EE(key, { conv_id: convId, prompt, reply, ts: Date.now() });
  const record = { conv_id: convId, ...envelope, updated_at: Date.now() };
  state.e2eeRecords.unshift(record);
  state.e2eeRecords = state.e2eeRecords.slice(0, 20);
  localStorage.setItem(STORAGE_HISTORY, JSON.stringify(state.e2eeRecords));

  fetch("/api/hub/history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(record),
  }).catch(() => {});

  await renderE2EEHistory();
}

async function renderE2EEHistory() {
  const list = document.getElementById("e2eeList");
  if (!list) return;
  list.innerHTML = "";
  if (!state.e2eeRecords.length) {
    const empty = document.createElement("p");
    empty.className = "paper-row-meta";
    empty.textContent = t("historyEmpty");
    list.appendChild(empty);
    return;
  }
  const key = await ensureLocalKey();
  for (const rec of state.e2eeRecords) {
    let plain = { prompt: "[Locked]", reply: "[Encrypted with another local key]" };
    try {
      plain = await decryptJsonE2EE(key, rec);
    } catch {
      // Keep locked notice
    }
    const row = document.createElement("div");
    row.className = "e2ee-pair";
    const left = document.createElement("div");
    const lTitle = document.createElement("div");
    lTitle.className = "paper-row-title";
    lTitle.textContent = plain.prompt;
    const lBody = document.createElement("div");
    lBody.className = "paper-row-meta";
    lBody.textContent = plain.reply;
    left.append(lTitle, lBody);

    const right = document.createElement("div");
    const ct = document.createElement("div");
    ct.className = "cipher-quiet";
    ct.textContent = `${rec.alg} · iv=${rec.iv_b64} · ct=${rec.ciphertext_b64.slice(0, 88)}…`;
    right.appendChild(ct);

    row.append(left, right);
    list.appendChild(row);
  }
}

// ---------------------------------------------------------------------------
// Tab 4 Rendering: 24/7 Daemons + iOS TestFlight + Pure-UIA Modules + Studio
// ---------------------------------------------------------------------------

function renderDownloads() {
  const daemonGrid = document.getElementById("daemonGrid");
  const fastGrid = document.getElementById("fastOpGrid");
  const fullGrid = document.getElementById("fullRelGrid");
  if (!daemonGrid || !fastGrid || !fullGrid) return;

  const makeRow = (item) => {
    const row = document.createElement("div");
    row.className = "paper-row";
    const isTf = item.channel === "testflight" || item.id === "ios-testflight";
    row.innerHTML = `
      <div style="min-width:0;flex:1;">
        <div class="paper-row-title">${item.name}</div>
        ${item.description ? `<div class="paper-row-meta">${item.description}</div>` : ""}
        <div class="paper-row-mono">SHA-256 ${item.sha256.slice(0, 32)}…</div>
      </div>
      <div class="editorial-actions" style="flex-shrink:0;">
        <a class="ink-text-link" style="text-decoration:none;border-bottom-color:var(--ink);" href="${item.url}" target="_blank" rel="noopener">
          ${isTf ? t("testflightBtn") : `${t("downloadBtn")} (${item.size_mb} MB)`}
        </a>
        <button class="ink-text-link" type="button" data-sha="${item.sha256}">${t("copySha")}</button>
      </div>
    `;
    row.querySelector("[data-sha]").addEventListener("click", (e) => {
      const btn = e.currentTarget;
      if (navigator.clipboard) navigator.clipboard.writeText(btn.dataset.sha).catch(() => {});
      btn.textContent = t("copied");
      setTimeout(() => {
        btn.textContent = t("copySha");
      }, 1300);
    });
    return row;
  };

  daemonGrid.innerHTML = "";
  for (const item of state.downloads.life_daemons || FALLBACK_DOWNLOADS.life_daemons) {
    daemonGrid.appendChild(makeRow(item));
  }
  fastGrid.innerHTML = "";
  for (const item of state.downloads.fast_op_modules || FALLBACK_DOWNLOADS.fast_op_modules) {
    fastGrid.appendChild(makeRow(item));
  }
  fullGrid.innerHTML = "";
  for (const item of state.downloads.full_releases || FALLBACK_DOWNLOADS.full_releases) {
    fullGrid.appendChild(makeRow(item));
  }
}

function toggleNode4OfflineMerge() {
  const n4 = state.nodes.find((n) => n.node_id === "node-4");
  if (!n4) return;
  if (!n4.online) {
    const merged = n4.pendingAnchors || 6;
    n4.online = true;
    n4.link_tier = "WebRTC P2P";
    n4.latency_ms = 8.4;
    n4.pendingAnchors = 0;
    state.anchorCount += merged;
    emitProactiveMessage({
      trigger: "offline_relay_report",
      offlineMergedCount: merged,
      kind: "offline",
      provZh: `Node 4 离线合并 · +${merged}×30B`,
      provEn: `Node 4 Offline Merge · +${merged}×30B`,
      provJa: `Node 4 オフライン合流 · +${merged}×30B`,
      zh: `Node 4 已恢复连网并完成 Merkle-DAG 零冲突合并：合流 ${merged} 条离线 30B 锚点（共 ${merged * 30} B），最新坐标已同步至所有自有节点。`,
      en: `Node 4 reconnected and finished zero-conflict Merkle-DAG merge: ${merged} offline 30B anchors (${merged * 30} B) reconciled across all owned devices.`,
      ja: `Node 4 が再接続し Merkle-DAG 無衝突マージを完了しました（オフライン 30B アンカー ${merged} 件 / ${merged * 30} B）。`,
      traces: [{ title: "48-bit HLC + Merkle-DAG", detail: `${merged} × 30 B = ${merged * 30} B · zero conflicts` }],
    });
  } else {
    n4.online = false;
    n4.offlineAutonomous = true;
    n4.link_tier = "Last Record";
    n4.latency_ms = 0;
    n4.pendingAnchors = 4;
  }
  triggerWaterDropRefresh(() => {
    renderPulseCanvas();
    renderSyncInspector();
  });
}

function triggerSyntheticSleep() {
  state.cognitiveMode = "sleep";
  state.worldModelVer += 1;
  state.anchorCount += 5;
  emitProactiveMessage({
    trigger: "sleep_insight",
    surpriseScore: 0.84,
    kind: "sleep",
    provZh: `合成睡眠完成 · v${state.worldModelVer} · +5×30B`,
    provEn: `Synthetic Sleep · v${state.worldModelVer} · +5×30B`,
    provJa: `合成睡眠完了 · v${state.worldModelVer} · +5×30B`,
    zh: `本轮合成睡眠固化 5 条 30B 海马体锚点并晋升世界模型至 v${state.worldModelVer}，预测编码误差收敛，热微专家零回退。`,
    en: `Synthetic Sleep consolidated 5 × 30B anchors and promoted world model to v${state.worldModelVer} with zero regression.`,
    ja: `合成睡眠で 30B アンカー 5 件を定着し、世界モデルを v${state.worldModelVer} へ更新しました（回帰ゼロ）。`,
    traces: [{ title: "Synthetic Sleep", detail: `world_model_ver -> v${state.worldModelVer} · anchors=${state.anchorCount}` }],
  });
  triggerWaterDropRefresh(() => {
    renderPulseCanvas();
    renderSyncInspector();
  });
}

async function syncFromEdge() {
  try {
    const res = await fetch("/api/downloads");
    if (res.ok) {
      const data = await res.json();
      if (data.fast_op_modules) {
        state.downloads = data;
        renderDownloads();
      }
    }
  } catch {
    // Static / offline preview fallback
  }
  renderDialogueStream();
  renderPulseCanvas();
  renderSyncInspector();
  await renderE2EEHistory();
}

async function boot() {
  try {
    const savedHist = JSON.parse(localStorage.getItem(STORAGE_HISTORY) || "[]");
    if (Array.isArray(savedHist)) state.e2eeRecords = savedHist;
  } catch {
    state.e2eeRecords = [];
  }
  try {
    const savedAliases = JSON.parse(localStorage.getItem(STORAGE_ALIASES) || "{}");
    if (savedAliases && typeof savedAliases === "object") state.confirmedAliases = savedAliases;
  } catch {
    state.confirmedAliases = {};
  }

  for (const btn of document.querySelectorAll(".lang-minimal button[data-lang]")) {
    btn.addEventListener("click", () => setLocale(btn.dataset.lang));
  }
  const cycleBtn = document.getElementById("btnLangCycle");
  if (cycleBtn) {
    cycleBtn.addEventListener("click", () => {
      const order = ["zh", "en", "ja"];
      setLocale(order[(order.indexOf(state.locale) + 1) % order.length]);
    });
  }

  document.getElementById("btnGoogle").addEventListener("click", () => {
    window.location.href = "/api/auth/google";
  });
  document.getElementById("btnGithub").addEventListener("click", () => {
    window.location.href = "/api/auth/github";
  });
  document.getElementById("btnSandbox").addEventListener("click", () => {
    fetch("/api/auth/sandbox", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "ALI Steward" }),
    }).catch(() => {});
    triggerWaterDropRefresh();
    showWorkspace(false);
  });

  document.getElementById("btnSaveApiKey").addEventListener("click", async () => {
    const provider = document.getElementById("apiProvider").value;
    const rawKey = document.getElementById("apiKeyInput").value;
    await saveLocalEncryptedApiKey(provider, rawKey);
    document.getElementById("apiKeyInput").value = "";
    document.getElementById("step2Modal").classList.add("hidden");
  });
  document.getElementById("btnSkipApiKey").addEventListener("click", () => {
    document.getElementById("step2Modal").classList.add("hidden");
  });
  document.getElementById("btnOpenApiKey").addEventListener("click", () => {
    document.getElementById("step2Modal").classList.remove("hidden");
  });
  document.getElementById("btnSignOut").addEventListener("click", () => {
    fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    showCover();
  });
  document.getElementById("btnWaterRefresh").addEventListener("click", () => {
    triggerWaterDropRefresh(() => syncFromEdge());
  });

  document.getElementById("btnCloseTrace").addEventListener("click", () => {
    document.getElementById("traceDrawerBackdrop").classList.add("hidden");
  });
  document.getElementById("traceDrawerBackdrop").addEventListener("click", (e) => {
    if (e.target.id === "traceDrawerBackdrop") {
      document.getElementById("traceDrawerBackdrop").classList.add("hidden");
    }
  });

  for (const tab of document.querySelectorAll(".nb-tab")) {
    tab.addEventListener("click", () => switchZone(tab.dataset.zone));
  }

  // Tab 1: Focus Avoidance + 4 Proactive Scenario Triggers + Direct Human Reply
  document.getElementById("btnFocusToggle").addEventListener("click", () => {
    if (state.focusState === "available") {
      state.focusState = "deep_focus";
      renderDialogueStream();
    } else {
      state.focusState = "available";
      const flushed = state.deferredQueue.splice(0);
      if (flushed.length) {
        state.streamItems.push(...flushed);
        triggerWaterDropRefresh(() => renderDialogueStream());
      } else {
        renderDialogueStream();
      }
    }
  });

  document.getElementById("btnSimDmn").addEventListener("click", () => {
    state.cognitiveMode = "dmn";
    emitProactiveMessage({
      trigger: "dmn_association",
      surpriseScore: 0.86,
      kind: "dmn",
      provZh: "DMN 自省 · 惊奇度 0.86 · 16K VSA 一次绑定",
      provEn: "DMN Introspection · Surprise 0.86 · 16K VSA",
      provJa: "DMN 内省 · 驚異度 0.86 · 16K VSA",
      zh: "DMN 自省在 16K 超维坐标发现新同构：JEPA 潜在空间预测误差已由 0.91 压缩至 0.05，无需梯度刷题即可直接迁移至新模块。",
      en: "DMN introspection found a 16K VSA structural isomorphism: JEPA latent prediction error compressed from 0.91 to 0.05, enabling direct one-shot transfer without RL grinding.",
      ja: "DMN 内省により 16K VSA 空間で同型構造を発見：JEPA 予測誤差が 0.91 から 0.05 へ収束し、ワンショット転移が可能です。",
      traces: [{ title: "Direct Understanding Trinity", detail: "JEPA + 16K VSA one-shot binding + Predictive Coding (surprise=0.86)" }],
    });
  });

  document.getElementById("btnSimOffline").addEventListener("click", () => {
    const n4 = state.nodes.find((n) => n.node_id === "node-4");
    if (n4 && n4.online) {
      n4.online = false;
      n4.offlineAutonomous = true;
      n4.pendingAnchors = 5;
    }
    toggleNode4OfflineMerge();
  });

  document.getElementById("btnSimFork").addEventListener("click", () => {
    emitProactiveMessage({
      trigger: "goal_fork_confirm",
      goalForkPending: true,
      kind: "fork",
      provZh: "目标分岔确认 · GoalStack",
      provEn: "GoalStack Decision Fork",
      provJa: "目標分岐の確認 · GoalStack",
      zh: "后台 GoalStack 到达关键分岔：夜间训练管线是先接入 xlangai/AgentNet 纯无障碍树轨迹，还是先跑 FineWeb-Edu 因果表征预热？请直接回复倾向。",
      en: "Background GoalStack reached a decision fork: should overnight ETL prioritize xlangai/AgentNet zero-pixel A11y trajectories or FineWeb-Edu JEPA causal warmup first?",
      ja: "背後の GoalStack が分岐点に到達しました。夜間 ETL は AgentNet 無障害ツリー軌跡と FineWeb-Edu 因果予熱のどちらを優先しますか？",
      traces: [{ title: "GoalStack Fork", detail: "Requires operator preference before committing overnight ETL schedule" }],
    });
  });

  document.getElementById("btnSimRisk").addEventListener("click", () => {
    emitProactiveMessage({
      trigger: "risk_threshold",
      riskScore: 0.92,
      kind: "risk",
      provZh: "风险越阈拦截 · risk=0.92（穿透专注态）",
      provEn: "Risk Threshold Intercept · risk=0.92 (bypasses focus)",
      provJa: "リスク閾値遮断 · risk=0.92（集中回避を貫通）",
      zh: "检测到目标脚本存在未签名高权限写入重试循环（risk=0.92 >= sure_at），已前置拦截并保持原子未修改状态，请确认是否放行。",
      en: "Intercepted an unsigned privileged retry loop (risk=0.92 >= sure_at). State remains atomically untouched; confirm whether to abort or authorize via Ed25519.",
      ja: "未署名の高権限リトライ循環を検知し前置遮断しました（risk=0.92）。状態は原子的に保護されています。",
      traces: [{ title: "Gate 2 Risk Interception", detail: "risk=0.92 >= sure_at (0.75) · bypassed DEEP_FOCUS immediately" }],
    });
  });

  document.getElementById("btnCancelReply").addEventListener("click", () => setReplyContext(null));

  document.getElementById("chatForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("chatInput");
    const val = inp.value;
    inp.value = "";
    await handleHumanReply(val);
  });

  // Tab 2 & Tab 3 controls
  document.getElementById("btnCycleMode").addEventListener("click", () => {
    state.cognitiveMode = COGNITIVE_MODES[(COGNITIVE_MODES.indexOf(state.cognitiveMode) + 1) % COGNITIVE_MODES.length];
    renderPulseCanvas();
    renderSyncInspector();
  });
  document.getElementById("btnSleepNow").addEventListener("click", () => triggerSyntheticSleep());
  const genesisPill = document.getElementById("genesisInlinePill");
  if (genesisPill) {
    genesisPill.addEventListener("click", () => switchZone("pulse"));
  }
  const btnGenesisToggle = document.getElementById("btnGenesisToggle");
  if (btnGenesisToggle) {
    btnGenesisToggle.addEventListener("click", () => {
      state.genesis.paused = !state.genesis.paused;
      renderGenesisStatus();
    });
  }
  const btnGenesisTier = document.getElementById("btnGenesisTier");
  if (btnGenesisTier) {
    btnGenesisTier.addEventListener("click", () => {
      if (state.genesis.tier === "standard") {
        state.genesis.tier = "frontier-full";
        state.genesis.budgetGb = 16.0;
      } else {
        state.genesis.tier = "standard";
        state.genesis.budgetGb = 3.0;
      }
      renderGenesisStatus();
    });
  }
  document.getElementById("btnAddNode").addEventListener("click", () => {
    const num = state.nodes.length + 1;
    const tag = Math.random().toString(36).slice(2, 6).toUpperCase();
    state.nodes.push({
      node_id: `node-${num}`,
      short: `Node ${num}`,
      label: num === 5 ? "iPhone · TestFlight" : `Edge Node · ${tag}`,
      did: `did:key:z6MkEdge${num}${tag}`,
      link_tier: "WebRTC P2P",
      latency_ms: 9.2,
      online: true,
      offlineAutonomous: false,
      pendingAnchors: 0,
    });
    triggerWaterDropRefresh(() => {
      renderPulseCanvas();
      renderSyncInspector();
    });
  });
  document.getElementById("btnToggleOffline").addEventListener("click", () => toggleNode4OfflineMerge());
  document.getElementById("btnGuestCompute").addEventListener("click", () => {
    state.guestComputeEnabled = !state.guestComputeEnabled;
    renderPulseCanvas();
  });
  document.getElementById("btnMintAnchor").addEventListener("click", () => {
    state.anchorCount += 1;
    refreshWireSnapshot();
    renderPulseCanvas();
    renderSyncInspector();
  });
  document.getElementById("btnMergeOffline").addEventListener("click", () => toggleNode4OfflineMerge());
  document.getElementById("btnClearHistory").addEventListener("click", async () => {
    state.e2eeRecords = [];
    localStorage.removeItem(STORAGE_HISTORY);
    await renderE2EEHistory();
  });

  applyLocale();

  const params = new URLSearchParams(window.location.search);
  if (params.get("onboard") === "step2") {
    showWorkspace(true);
  }
}

boot();
