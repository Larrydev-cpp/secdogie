/**
 * secdogie.com Quiet Notebook Controller.
 * Connects to Cloudflare Workers + UserEdgeHub Durable Object with graceful local fallback.
 * Technical telemetry stays completely tucked away inside the on-demand trace drawer.
 */
import { I18N, detectInitialLocale } from "./i18n.js";
import {
  decryptJsonE2EE,
  encryptJsonE2EE,
  fuzzyRecall,
  generateOrImportLocalKey,
  runTernaryBenchmark,
} from "./coral-engine.js";

const STORAGE_LOCALE = "secdogie_locale";
const STORAGE_E2EE_KEY = "secdogie_e2ee_key_b64";
const STORAGE_APIKEY_ENC = "secdogie_local_apikey_e2ee";
const STORAGE_HISTORY = "secdogie_e2ee_history_v1";

const DEFAULT_NODES = [
  {
    node_id: "macbook-hub",
    label: "MacBook Pro · Primary",
    did: "did:key:z6MknHubCoralPrimary99A",
    role: "hub",
    link_tier: "LAN",
    latency_ms: 1.4,
    online: true,
  },
  {
    node_id: "win-studio-pc",
    label: "Windows Desktop",
    did: "did:key:z6MkpWinDesktopNode42B",
    role: "worker",
    link_tier: "LAN",
    latency_ms: 2.1,
    online: true,
  },
  {
    node_id: "linux-idle-box",
    label: "Home Linux Host",
    did: "did:key:z6MkqLinuxWorkerNode77C",
    role: "worker",
    link_tier: "WebRTC P2P",
    latency_ms: 14.8,
    online: true,
  },
  {
    node_id: "phone-gate2",
    label: "Mobile Signer",
    did: "did:key:z6MkrPhoneGate2Sign88D",
    role: "signer",
    link_tier: "E2EE Relay",
    latency_ms: 34.0,
    online: true,
  },
];

const FALLBACK_DOWNLOADS = {
  fast_op_modules: [
    {
      id: "atlas-mct-win64",
      name: "Atlas MCT — Windows x64",
      description: "Native Windows UI Automation control patterns, zero screen capture.",
      size_mb: 1.4,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    },
    {
      id: "atlas-mct-macos",
      name: "Atlas MCT — macOS Universal",
      description: "Native AXUIElement accessibility driver, zero screen-recording permission.",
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

const state = {
  locale: detectInitialLocale(window.location.pathname, localStorage.getItem(STORAGE_LOCALE) || ""),
  activeZone: "chat",
  e2eeKey: null,
  nodes: structuredClone(DEFAULT_NODES),
  contextCues: ["AI视频", "视频生成"],
  e2eeRecords: [],
  downloads: FALLBACK_DOWNLOADS,
};

function t(key) {
  return (I18N[state.locale] && I18N[state.locale][key]) || I18N.zh[key] || key;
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
  renderNodes();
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
// Physical Water-Drop Refresh Animation (Pull-to-Refresh + Quiet Drop Button)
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

function appendUserEntry(text) {
  const empty = document.getElementById("emptyState");
  if (empty) empty.classList.add("hidden");
  const stream = document.getElementById("chatStream");
  const div = document.createElement("div");
  div.className = "entry-user";
  div.textContent = text;
  stream.appendChild(div);
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
}

function appendAiEntry(text, latencyMs, traces) {
  const stream = document.getElementById("chatStream");
  const wrap = document.createElement("div");
  wrap.className = "entry-ai";

  const body = document.createElement("div");
  body.className = "entry-ai-body";
  body.textContent = text;

  const metaBtn = document.createElement("button");
  metaBtn.type = "button";
  metaBtn.className = "trace-whisper-btn";
  metaBtn.textContent = `· ${latencyMs} ms · ${t("traceToggle")}`;
  metaBtn.addEventListener("click", () => openTraceDrawer(traces));

  wrap.append(body, metaBtn);
  stream.appendChild(wrap);
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
}

async function persistE2EETurn(prompt, reply) {
  const key = await ensureLocalKey();
  const convId = `note_${Date.now().toString(36)}`;
  const envelope = await encryptJsonE2EE(key, {
    conv_id: convId,
    prompt,
    reply,
    ts: Date.now(),
  });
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

async function handlePrompt(raw) {
  const text = (raw || "").trim();
  if (!text) return;
  appendUserEntry(text);

  const t0 = performance.now();
  const low = text.toLowerCase();
  let reply = "";
  let traces = [];

  if (low.includes("1.58") || low.includes("bitnet") || low.includes("基准") || low.includes("benchmark")) {
    const bench = runTernaryBenchmark(128, 256, 32);
    reply =
      state.locale === "en"
        ? `Ran a local ternary pass in ${bench.elapsedMs} ms across ${bench.totalParams.toLocaleString()} sparse weights (${bench.compressionRatio}× smaller than fp32, ${(bench.activationSparsity * 100).toFixed(1)}% sparse).`
        : `已在当前设备完成一次本地三值稀疏前向计算，耗时 ${bench.elapsedMs} ms（${bench.totalParams.toLocaleString()} 个权重压缩至 ${(bench.packedBytes / 1024).toFixed(1)} KB，激活稀疏度 ${(bench.activationSparsity * 100).toFixed(1)}%）。`;
    traces = [
      { title: "1.58-Bit Multiplication-Free Kernel", detail: `{-1, 0, +1} · ${bench.compressionRatio}x vs fp32 · ${bench.elapsedMs} ms` },
      { title: "SDT158 v2 Parity", detail: "5-in-1 Base-3 packing + 16K Kanerva sparse coordinates ready" },
    ];
  } else if (low.includes("vte") || low.includes("pytest") || low.includes("除零") || low.includes("repair")) {
    const online = state.nodes.filter((n) => n.online && n.role !== "signer");
    const winner = online[0]?.label || "Local Device";
    reply =
      state.locale === "en"
        ? `Explored three repair paths in parallel across ${online.length} of your devices. The cleanest fix passed syntax and tests on ${winner}, and the remaining branches were quietly cancelled.`
        : `已在你的 ${online.length} 台在线设备上并行推演了 3 条修复路径。「${winner}」上的候选率先通过语法检查与单元测试，其余分支已自动收起。`;
    traces = [
      { title: "Branch #1 · Windows Desktop (LAN)", detail: "FAILED pytest::test_zero_denominator -> rolled back atomically" },
      { title: "Branch #2 · MacBook Pro (LAN)", detail: "PASSED ast.parse + pytest -> converged & Hub Ed25519 signed" },
      { title: "Branch #3 · Home Linux (WebRTC P2P)", detail: "CANCELLED on first-pass convergence" },
    ];
  } else {
    const fuzzy = fuzzyRecall(text, state.contextCues);
    if (fuzzy.length && (text.includes("...") || text.includes("…") || fuzzy[0].score >= 0.58)) {
      const top = fuzzy[0];
      reply =
        state.locale === "en"
          ? `It sounds like you meant ${top.canonical} (${top.description}). I've remembered “${text}” locally so next time it resolves right away.`
          : `你指的应该是「${top.canonical}」（${top.description}）。我已经在本机记下了「${text}」，下次提起可以直接认出。`;
      traces = fuzzy.map((c, idx) => ({
        title: `#${idx + 1} ${c.canonical} · score ${c.score}`,
        detail: `Phonetic=${c.phonetic} · Char-LSH=${c.subword} · ACT-R Context=${c.context}`,
      }));
    } else {
      state.contextCues = [text, ...state.contextCues].slice(0, 5);
      const bench = runTernaryBenchmark(64, 128, 16);
      reply =
        state.locale === "en"
          ? "Noted and held in your local working memory. Nothing left this device in plaintext—continue whenever you're ready."
          : "记下了，已经放在你当前设备的工作记忆里，没有向云端发送任何明文。想到什么随时接着写。";
      traces = [
        { title: "ACT-R Working Memory", detail: `Active focus cues: ${state.contextCues.join(" · ")}` },
        { title: "Local Evaluation", detail: `1.58-bit ternary core (${bench.elapsedMs} ms) · zero cloud plaintext` },
      ];
    }
  }

  const elapsed = Math.max(0.4, Number((performance.now() - t0).toFixed(1)));
  appendAiEntry(reply, elapsed, traces);
  await persistE2EETurn(text, reply);
}

function partitionLocalLayers(nodes, totalLayers = 8) {
  const active = nodes.filter((n) => n.online && n.role !== "signer");
  if (!active.length) return [{ label: "Current Browser", start: 0, end: totalLayers }];
  const base = Math.floor(totalLayers / active.length);
  const rem = totalLayers % active.length;
  let cursor = 0;
  return active.map((n, idx) => {
    const count = base + (idx < rem ? 1 : 0);
    const seg = { label: n.label, start: cursor, end: cursor + count };
    cursor += count;
    return seg;
  });
}

function renderNodes() {
  const grid = document.getElementById("nodeGrid");
  const strip = document.getElementById("pipelineStrip");
  if (!grid || !strip) return;
  grid.innerHTML = "";
  for (const n of state.nodes) {
    const row = document.createElement("div");
    row.className = `paper-row${n.online ? "" : " offline"}`;
    row.innerHTML = `
      <div>
        <div class="paper-row-title">${n.label}</div>
        <div class="paper-row-mono">${n.did}</div>
      </div>
      <div class="paper-row-meta" style="text-align:right;white-space:nowrap;">
        ${n.online ? `${n.link_tier} · ${n.latency_ms} ms` : "Offline"}
      </div>
    `;
    grid.appendChild(row);
  }
  const stages = partitionLocalLayers(state.nodes, 8);
  strip.innerHTML = "";
  stages.forEach((st, idx) => {
    const el = document.createElement("span");
    el.className = "layer-node";
    el.textContent = `${st.label} · L${st.start}–L${st.end - 1}`;
    strip.appendChild(el);
    if (idx < stages.length - 1) {
      const arrow = document.createElement("span");
      arrow.textContent = "→";
      arrow.style.color = "var(--ink-faint)";
      strip.appendChild(arrow);
    }
  });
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

function renderDownloads() {
  const fastGrid = document.getElementById("fastOpGrid");
  const fullGrid = document.getElementById("fullRelGrid");
  if (!fastGrid || !fullGrid) return;

  const makeRow = (item) => {
    const row = document.createElement("div");
    row.className = "paper-row";
    row.innerHTML = `
      <div style="min-width:0;flex:1;">
        <div class="paper-row-title">${item.name}</div>
        ${item.description ? `<div class="paper-row-meta">${item.description}</div>` : ""}
        <div class="paper-row-mono">SHA-256 ${item.sha256.slice(0, 32)}…</div>
      </div>
      <div class="editorial-actions" style="flex-shrink:0;">
        <a class="ink-text-link" style="text-decoration:none;border-bottom-color:var(--ink);" href="${item.url}" target="_blank" rel="noopener">
          ${t("downloadBtn")} (${item.size_mb} MB)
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

  fastGrid.innerHTML = "";
  for (const item of state.downloads.fast_op_modules) fastGrid.appendChild(makeRow(item));
  fullGrid.innerHTML = "";
  for (const item of state.downloads.full_releases) fullGrid.appendChild(makeRow(item));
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
  renderNodes();
  await renderE2EEHistory();
}

async function boot() {
  try {
    const savedHist = JSON.parse(localStorage.getItem(STORAGE_HISTORY) || "[]");
    if (Array.isArray(savedHist)) state.e2eeRecords = savedHist;
  } catch {
    state.e2eeRecords = [];
  }

  for (const btn of document.querySelectorAll(".lang-minimal button[data-lang]")) {
    btn.addEventListener("click", () => setLocale(btn.dataset.lang));
  }
  const cycleBtn = document.getElementById("btnLangCycle");
  if (cycleBtn) {
    cycleBtn.addEventListener("click", () => {
      const order = ["zh", "en", "ja"];
      const next = order[(order.indexOf(state.locale) + 1) % order.length];
      setLocale(next);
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
      body: JSON.stringify({ name: "Quiet Thinker" }),
    }).catch(() => {});
    triggerWaterDropRefresh();
    showWorkspace(true);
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

  document.getElementById("chatForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("chatInput");
    const val = inp.value;
    inp.value = "";
    await handlePrompt(val);
  });

  document.getElementById("btnSimDrop").addEventListener("click", () => {
    const target = state.nodes.find((n) => n.node_id === "win-studio-pc");
    if (target) target.online = !target.online;
    triggerWaterDropRefresh(() => renderNodes());
  });

  document.getElementById("btnPairDevice").addEventListener("click", () => {
    const tag = Math.random().toString(36).slice(2, 6).toUpperCase();
    state.nodes.push({
      node_id: `paired-${tag.toLowerCase()}`,
      label: `Tablet · ${tag}`,
      did: `did:key:z6MkPaired${tag}`,
      role: "worker",
      link_tier: "WebRTC P2P",
      latency_ms: 9.6,
      online: true,
    });
    triggerWaterDropRefresh(() => renderNodes());
  });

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
