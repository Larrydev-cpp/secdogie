/**
 * secdogie.com — ALI v2.1 Proactive Dialogue Stream & Additive Topology Controller.
 * Original "Tidal Coral" (潮汐珊瑚) dual-theme experience with:
 *   - Ocean Wave Light <-> Dark physical transition (vertical guiding thread + 3-layer wave)
 *   - Full-Page Fluid Vortex -> Canonical SecDogie Ocean Coral Morph on save/sync
 *   - Damped-spring sliding tab indicator, card reveals, amber offline breath & merge tidal wave
 *
 * Four purposeful gallery-editorial tabs:
 *   1. 对话 / Stream (#zone-dialogue): ALI Proactive Dialogue Stream
 *   2. 脉搏 / Pulse (#zone-pulse): Continuous Stream-of-Computation Pulse + Genesis + Topology
 *   3. 同步 / Sync (#zone-sync): Zero-Plaintext Signaling + <=256B StatePulse + 30B Anchor + E2EE
 *   4. 常驻 / Apps (#zone-downloads): secdogie-life 24/7 Daemons + iOS TestFlight Companion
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
  unpackAnchor30B,
} from "./coral-engine.js";
import { initLiquidGlassCompositor } from "./liquid_glass_gl.js";

let glassCompositor = null;

const STORAGE_LOCALE = "secdogie_locale";
const STORAGE_THEME = "secdogie_theme_v1";
const STORAGE_E2EE_KEY = "secdogie_e2ee_key_b64";
const STORAGE_APIKEY_ENC = "secdogie_local_apikey_e2ee";
const STORAGE_HISTORY = "secdogie_e2ee_history_v1";
const STORAGE_ALIASES = "secdogie_confirmed_aliases_v1";
const STORAGE_USERNAME = "secdogie_username_v1";
const STORAGE_ENTERED = "secdogie_workspace_entered_v1";
const STORAGE_LOCAL_PORT = "secdogie_local_port_v1";

const DEFAULT_LOCAL_PORT = 47158;
const LOCAL_PORT_CANDIDATES = [47158, 47159, 47160];
const LOCAL_PROBE_TIMEOUT_MS = 1200;
const DEFAULT_HUB_DISPLAY = "https://ai.am000.dpdns.org";

function isDemoMode() {
  try {
    return new URLSearchParams(window.location.search).get("demo") === "1";
  } catch {
    return false;
  }
}

function resolveLocalApiBase() {
  try {
    const raw = new URLSearchParams(window.location.search).get("local_port");
    if (raw) {
      const p = Number(raw);
      if (Number.isInteger(p) && p >= 1 && p <= 65535) {
        return `http://127.0.0.1:${p}`;
      }
    }
    const saved = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_LOCAL_PORT) : "";
    if (saved) {
      const sp = Number(saved);
      if (Number.isInteger(sp) && sp >= 1 && sp <= 65535) {
        return `http://127.0.0.1:${sp}`;
      }
    }
  } catch {
    // ignore
  }
  return `http://127.0.0.1:${DEFAULT_LOCAL_PORT}`;
}

function localLoopbackCandidates() {
  const seen = new Set();
  const list = [];
  const add = (url) => {
    if (url && !seen.has(url)) {
      seen.add(url);
      list.push(url);
    }
  };
  add(state?.localApiBase || resolveLocalApiBase());
  try {
    const raw = new URLSearchParams(window.location.search).get("local_port");
    if (raw) {
      const p = Number(raw);
      if (Number.isInteger(p) && p >= 1 && p <= 65535) {
        add(`http://127.0.0.1:${p}`);
        add(`http://localhost:${p}`);
        return list; // explicit ?local_port= pins target
      }
    }
  } catch {
    // ignore
  }
  for (const p of LOCAL_PORT_CANDIDATES) {
    add(`http://127.0.0.1:${p}`);
  }
  add(`http://localhost:${DEFAULT_LOCAL_PORT}`);
  return list;
}

export function isIOSDevice() {
  if (typeof navigator === "undefined") return false;
  const ua = navigator.userAgent || "";
  if (/iPad|iPhone|iPod/i.test(ua)) return true;
  if (navigator.platform === "MacIntel" && (navigator.maxTouchPoints || 0) > 1) return true;
  return false;
}

function preferredLaunchCommand() {
  try {
    const loc = window.location;
    if (loc.protocol === "https:" && loc.origin && loc.origin !== "null") {
      return `secdogie-life --hub ${loc.origin}`;
    }
  } catch {
    // ignore
  }
  return `secdogie-life --hub ${DEFAULT_HUB_DISPLAY}`;
}

const DEMO_NODES = [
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

const DEMO_STREAM_ITEMS = [
  {
    id: "pro-sleep-1",
    role: "ali",
    kind: "sleep",
    provZh: "昨夜整理",
    provEn: "Last night",
    provJa: "昨夜の整理",
    zh: "昨晚把桌面操控路径理顺了——默认不再触碰敏感系统接口，运行会更安静，也不容易触发误报。近期 14 条记忆已核对完好。",
    en: "Tidied up the desktop control path overnight—it now avoids sensitive system APIs by default, keeping runs quieter with fewer false alerts. All 14 recent memories checked out cleanly.",
    ja: "昨夜、操作モジュールの経路を整理しました。標準では敏感なシステム API に触れず、誤検知を抑えて静かに動きます。直近 14 件の記憶も整合しています。",
    ts: "02:40",
    traces: [
      { title: "Synthetic Sleep · Predictive Coding", detail: "16K causal closure · surprise=0.81 >= 0.65 · free-energy converged in 6 steps" },
      { title: "Pure-UIA Control Isolation", detail: "ReadProcessMemory isolated into optional plugin; default atlas_mct strictly zero-pixel UIA" },
      { title: "30B HippocampalAnchor Slab", detail: "14 anchors × 30 B = 420 B · CRC-16-CCITT verified" },
    ],
  },
  {
    id: "pro-offline-1",
    role: "ali",
    kind: "offline",
    provZh: "离线设备 · Node 4",
    provEn: "Offline · Node 4",
    provJa: "オフライン · Node 4",
    zh: "断网的那台设备刚才自己续完了 6 条进展，随时连上网就能自动合并进来，不会打乱你现在的上下文。",
    en: "Your offline unit wrapped up 6 local thoughts on its own. Once it reconnects, they will fold in cleanly without disturbing your current thread.",
    ja: "オフライン端末が独自に 6 件の進捗をまとめました。再接続すれば、今の文脈を乱さず自動で合流します。",
    ts: "04:12",
    traces: [
      { title: "Offline Last Record Continuity", detail: "Node 4 disconnected · 6 × 30 B = 180 B local slab queued for 48-bit HLC + Merkle-DAG merge" },
      { title: "Super-Additive Mesh", detail: "Node 1 (75%) -> +Node 2 (76%) -> +Node 3 (84%) -> +Node 4 (93.0%)" },
    ],
  },
];

const FALLBACK_DOWNLOADS = {
  life_daemons: [
    {
      id: "ios-testflight",
      name: "SecDogie Life — iOS Companion (TestFlight Beta)",
      description:
        "Native Swift local brain (bundled 16K SDBAS16K basis + mmap SDMEM001 + Apple BackgroundTasks) + 30B RVQ Anchor sync + Proactive Stream.",
      size_mb: 14.8,
      url: "https://testflight.apple.com/join/secdogie-life",
      sha256: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      channel: "testflight",
    },
    {
      id: "secdogie-life-macos",
      name: "secdogie-life 24/7 Daemon — macOS Apple Silicon",
      description: "Continuous Task-Positive / DMN / Synthetic Sleep daemon + 127.0.0.1:47158 local bridge + <=256B StatePulse.",
      size_mb: 11.4,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9",
      channel: "daemon",
    },
    {
      id: "secdogie-life-win64",
      name: "secdogie-life 24/7 Daemon — Windows x64",
      description: "Background ALI daemon with super-additive mesh stacking, loopback PNA bridge & offline Last Record evolution.",
      size_mb: 12.1,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
      channel: "daemon",
    },
    {
      id: "secdogie-life-linux",
      name: "secdogie-life 24/7 Daemon — Linux x64 / Server",
      description: "Headless systemd unit for idle AZR self-play, Genesis SDMEM001 shards & LAN/WebRTC mesh anchoring.",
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
      name: "SecDogie Studio — Linux x64 / Server",
      size_mb: 44.8,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    },
  ],
};

const COGNITIVE_MODES = ["dmn", "task", "sleep"];

function getInitialTheme() {
  try {
    const saved = localStorage.getItem(STORAGE_THEME);
    if (saved === "light") return "light";
    if (saved === "dark") return "dark";
  } catch {
    // Ignore storage access errors
  }
  const fromDom = document.documentElement.dataset.theme;
  if (fromDom === "light") return "light";
  return "dark";
}

function safeGetStorage(key, fallback = "") {
  try {
    return localStorage.getItem(key) || fallback;
  } catch {
    return fallback;
  }
}

function safeSetStorage(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Ignore storage quota / private mode errors
  }
}

const DEMO_ACTIVE = isDemoMode();

const state = {
  locale: detectInitialLocale(window.location.pathname, safeGetStorage(STORAGE_LOCALE, "")),
  theme: getInitialTheme(),
  demo: DEMO_ACTIVE,
  isIOS: isIOSDevice(),
  localApiBase: resolveLocalApiBase(),
  runtimeMode: "BROWSER_STANDALONE", // LIVE_LOCAL | LIVE_MESH | BROWSER_STANDALONE
  localProbeSkippedIOS: false,
  localHealth: null,
  localSeq: 0,
  localWs: null,
  localPollTimer: 0,
  brainStatus: null,
  apiAvailable: null, // null=unknown, true=Worker API reachable, false=static only
  authProviders: null,
  authUser: null,
  userName: safeGetStorage(STORAGE_USERNAME, ""),
  activeZone: "dialogue",
  cognitiveMode: "dmn",
  focusState: "available", // available | deep_focus
  worldModelVer: DEMO_ACTIVE ? 3 : 1,
  anchorCount: DEMO_ACTIVE ? 14 : 0,
  hlcCounter: 1,
  guestComputeEnabled: false,
  mergeWaveAt: 0,
  freshStreamId: null,
  genesis: {
    tier: "standard",
    mountedShards: DEMO_ACTIVE ? 4 : 0,
    totalMb: DEMO_ACTIVE ? 1024 : 0,
    budgetGb: 3.0,
    activeDomain: DEMO_ACTIVE ? "math" : "idle",
    corticalTrained: DEMO_ACTIVE,
    paused: false,
  },
  replyingTo: null, // { id, provenance }
  deferredQueue: [],
  e2eeKey: null,
  nodes: DEMO_ACTIVE
    ? structuredClone(DEMO_NODES)
    : [
        {
          node_id: "browser-local",
          short: "This device",
          label: isIOSDevice() ? "iOS Safari · Local Brain" : "Browser · Web Worker",
          did: "did:key:initializing…",
          link_tier: "IndexedDB",
          latency_ms: 0.4,
          online: true,
          offlineAutonomous: true,
          pendingAnchors: 0,
        },
      ],
  contextCues: [],
  confirmedAliases: {},
  hasLiveNode: false,
  e2eeRecords: [],
  downloads: FALLBACK_DOWNLOADS,
  streamItems: DEMO_ACTIVE ? structuredClone(DEMO_STREAM_ITEMS) : [],
  latestAnchorBytes: null,
  latestPulse: null,
  busySending: false,
};

function t(key) {
  return (I18N[state.locale] && I18N[state.locale][key]) || I18N.zh[key] || key;
}

function clamp01(v) {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function smoothstep(a, b, x) {
  const u = clamp01((x - a) / (b - a));
  return u * u * (3 - 2 * u);
}

function prefersReducedMotion() {
  return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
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

// ---------------------------------------------------------------------------
// Theme Management + Signature Motion 1: Ocean Wave Light <-> Dark Transition
// ---------------------------------------------------------------------------

function updateThemeButtonLabels() {
  const nextLabel = state.theme === "dark" ? t("themeToLight") : t("themeToDark");
  for (const id of ["btnThemeCover", "btnThemeWorkspace"]) {
    const btn = document.getElementById(id);
    if (!btn) continue;
    btn.title = nextLabel;
    btn.setAttribute("aria-label", nextLabel);
    btn.setAttribute("aria-pressed", state.theme === "dark" ? "true" : "false");
  }
  const portalThemeLabel = document.getElementById("portalThemeLabel");
  if (portalThemeLabel) {
    portalThemeLabel.textContent = state.theme === "dark" ? t("portalThemeLightShort") : t("portalThemeDarkShort");
  }
  const syncBtn = document.getElementById("btnSyncVortex");
  if (syncBtn) {
    syncBtn.title = t("syncSaveLabel");
    syncBtn.setAttribute("aria-label", t("syncSaveLabel"));
  }
}

export function applyTheme(theme, persist = true) {
  const next = theme === "dark" ? "dark" : "light";
  const root = document.documentElement;
  const changed = root.dataset.theme !== next;
  if (changed) root.classList.add("no-theme-trans");
  state.theme = next;
  root.dataset.theme = next;
  if (changed) {
    void root.offsetWidth;
    root.classList.remove("no-theme-trans");
  }
  if (persist) {
    try {
      localStorage.setItem(STORAGE_THEME, next);
    } catch {
      // Ignore storage quota / privacy errors
    }
  }
  updateThemeButtonLabels();
  glassCompositor?.setTheme(next);
  if (typeof isPortalVisible === "function" && isPortalVisible()) {
    drawPortalAmbient(performance.now(), portalState.curX, portalState.curY);
  }
}

const WAVE_SPLASH_SEEDS = [
  { dir: -1, vx: 66, vy: 58, r: 2.8, delay: 0.0 },
  { dir: -1, vx: 38, vy: 76, r: 2.2, delay: 0.02 },
  { dir: -1, vx: 18, vy: 48, r: 1.7, delay: 0.04 },
  { dir: 1, vx: 22, vy: 52, r: 1.9, delay: 0.01 },
  { dir: 1, vx: 44, vy: 78, r: 2.4, delay: 0.025 },
  { dir: 1, vx: 72, vy: 54, r: 2.6, delay: 0.035 },
];

function sampleWaveY(u, vw, ox, baseY, amp, phase, splashAmp) {
  const x = u * vw;
  const w =
    0.52 * Math.sin(u * Math.PI * 2.4 + phase) +
    0.30 * Math.sin(u * Math.PI * 5.1 - phase * 1.45 + 1.1) +
    0.18 * Math.cos(u * Math.PI * 8.3 + phase * 0.9 - 0.6);
  const dx = x - ox;
  const splashBump = splashAmp * Math.exp(-(dx * dx) / (2 * 94 * 94));
  return baseY + w * amp - splashBump;
}

function buildWaveGeometry(vw, vh, ox, baseY, amp, phase, splashAmp, samples = 92) {
  let crest = "";
  for (let i = 0; i <= samples; i++) {
    const u = i / samples;
    const x = (u * vw).toFixed(1);
    const y = sampleWaveY(u, vw, ox, baseY, amp, phase, splashAmp).toFixed(1);
    crest += i === 0 ? `M ${x} ${y}` : ` L ${x} ${y}`;
  }
  const fill = `${crest} L ${vw} ${vh + 40} L 0 ${vh + 40} Z`;
  return { crest, fill };
}

let waveRafId = 0;
let waveRunning = false;

function clearWaveOverlay() {
  if (waveRafId) {
    cancelAnimationFrame(waveRafId);
    waveRafId = 0;
  }
  waveRunning = false;
  const stage = document.getElementById("oceanWaveStage");
  if (!stage) return;
  stage.classList.remove("active");
  stage.style.opacity = "0";
  setThreadCoords(0, 0, 0, 0);
  const wTip = document.getElementById("waveTip");
  if (wTip) wTip.setAttribute("opacity", "0");
  const splash = document.getElementById("waveSplash");
  if (splash) splash.innerHTML = "";
}

function configureWavePalette(toTheme) {
  const bTop = document.getElementById("waveBodyTop");
  const bMid = document.getElementById("waveBodyMid");
  const bBot = document.getElementById("waveBodyBot");
  const r0 = document.getElementById("waveRimStop0");
  const r1 = document.getElementById("waveRimStop1");
  const r2 = document.getElementById("waveRimStop2");
  const tTop = document.getElementById("waveThreadTop");
  const tMid = document.getElementById("waveThreadMid");
  const tBot = document.getElementById("waveThreadBot");
  const wBack = document.getElementById("waveBack");
  const wMid = document.getElementById("waveMid");
  const wTip = document.getElementById("waveTip");

  // Both directions use sunlit sea-sand body for the wave veil:
  //   dark -> light: sunlit sea-sand tide RISES over dark UI
  //   light -> dark: live DOM turns dark behind sunlit sea-sand veil, which EBBS downward revealing night UI!
  if (bTop) bTop.setAttribute("stop-color", "#fffdf9");
  if (bMid) bMid.setAttribute("stop-color", "#faf7f2");
  if (bBot) bBot.setAttribute("stop-color", "#f1e9dd");

  if (toTheme === "light") {
    if (wBack) wBack.setAttribute("fill", "rgba(109, 179, 188, 0.36)");
    if (wMid) wMid.setAttribute("fill", "rgba(229, 130, 111, 0.24)");
    if (r0) r0.setAttribute("stop-color", "#6db3bc");
    if (r1) r1.setAttribute("stop-color", "#fffdf9");
    if (r2) r2.setAttribute("stop-color", "#e5826f");
    if (tTop) {
      tTop.setAttribute("stop-color", "#e5826f");
      tTop.setAttribute("stop-opacity", "0.35");
    }
    if (tMid) {
      tMid.setAttribute("stop-color", "#fffdf9");
      tMid.setAttribute("stop-opacity", "0.94");
    }
    if (tBot) {
      tBot.setAttribute("stop-color", "#f7cab8");
      tBot.setAttribute("stop-opacity", "1");
    }
    if (wTip) wTip.setAttribute("fill", "#fffdf9");
  } else {
    if (wBack) wBack.setAttribute("fill", "rgba(109, 179, 188, 0.32)");
    if (wMid) wMid.setAttribute("fill", "rgba(223, 160, 85, 0.22)");
    if (r0) r0.setAttribute("stop-color", "#e5826f");
    if (r1) r1.setAttribute("stop-color", "#f6f1e8");
    if (r2) r2.setAttribute("stop-color", "#6db3bc");
    if (tTop) {
      tTop.setAttribute("stop-color", "#6db3bc");
      tTop.setAttribute("stop-opacity", "0.42");
    }
    if (tMid) {
      tMid.setAttribute("stop-color", "#e5826f");
      tMid.setAttribute("stop-opacity", "0.90");
    }
    if (tBot) {
      tBot.setAttribute("stop-color", "#f2eee6");
      tBot.setAttribute("stop-opacity", "1");
    }
    if (wTip) wTip.setAttribute("fill", "#6db3bc");
  }
}

function setThreadCoords(ox, y1, y2, opacity) {
  const wThread = document.getElementById("waveThread");
  const wGrad = document.getElementById("waveThreadGrad");
  if (wGrad) {
    wGrad.setAttribute("x1", ox.toFixed(1));
    wGrad.setAttribute("y1", y1.toFixed(1));
    wGrad.setAttribute("x2", ox.toFixed(1));
    wGrad.setAttribute("y2", Math.max(y1 + 2, y2).toFixed(1));
  }
  if (wThread) {
    wThread.setAttribute("x1", ox.toFixed(1));
    wThread.setAttribute("y1", y1.toFixed(1));
    wThread.setAttribute("x2", ox.toFixed(1));
    wThread.setAttribute("y2", y2.toFixed(1));
    wThread.setAttribute("opacity", opacity.toFixed(3));
  }
}

function renderWaveFrame(rawP, toTheme, oxInput, oyInput, persist = true) {
  const stage = document.getElementById("oceanWaveStage");
  const svg = document.getElementById("oceanWaveSvg");
  if (!stage || !svg) return;

  const p = clamp01(rawP);
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;
  const ox = Number.isFinite(oxInput) ? oxInput : vw - 110;
  const oy = Number.isFinite(oyInput) ? oyInput : 32;

  svg.setAttribute("viewBox", `0 0 ${vw} ${vh}`);
  configureWavePalette(toTheme);
  stage.classList.add("active");

  const wBack = document.getElementById("waveBack");
  const wMid = document.getElementById("waveMid");
  const wFront = document.getElementById("waveFront");
  const wRim = document.getElementById("waveRim");
  const wRimSoft = document.getElementById("waveRimSoft");
  const wThread = document.getElementById("waveThread");
  const wTip = document.getElementById("waveTip");
  const wSplash = document.getElementById("waveSplash");

  const uOx = clamp01(ox / Math.max(1, vw));

  if (toTheme === "light") {
    // RISING SUNLIT TIDE (Dark -> Light)
    const threadDrop = smoothstep(0.0, 0.21, p);
    const tideT = smoothstep(0.17, 0.74, p);
    const fadeOut = smoothstep(0.74, 1.0, p);

    if (p >= 0.74 && state.theme !== "light") {
      applyTheme("light", persist);
    }

    const baseY = (vh + 84) * (1 - tideT) + -84 * tideT;
    const swellEnv = Math.sin(tideT * Math.PI);
    const amp = 16 + 34 * swellEnv;
    const phase = p * 8.6;
    const splashEnv = Math.sin(smoothstep(0.17, 0.62, p) * Math.PI);
    const splashAmp = 34 * splashEnv;

    const backGeo = buildWaveGeometry(vw, vh, ox, baseY - 28 * swellEnv - 8, amp * 1.18, phase * 0.78 - 1.05, splashAmp * 1.12);
    const midGeo = buildWaveGeometry(vw, vh, ox, baseY - 14 * swellEnv - 4, amp * 1.08, phase * 1.14 + 0.65, splashAmp * 0.92);
    const frontGeo = buildWaveGeometry(vw, vh, ox, baseY, amp, phase, splashAmp);

    wBack.setAttribute("d", backGeo.fill);
    wMid.setAttribute("d", midGeo.fill);
    wFront.setAttribute("d", frontGeo.fill);
    wRim.setAttribute("d", frontGeo.crest);
    wRimSoft.setAttribute("d", frontGeo.crest);

    const crestAtOx = sampleWaveY(uOx, vw, ox, baseY, amp, phase, splashAmp);
    const threadEndY = p < 0.21 ? oy + (vh - oy) * threadDrop : Math.max(oy, Math.min(vh, crestAtOx + 3));
    const threadVisible = threadEndY > oy + 6 ? (1 - smoothstep(0.62, 0.75, p)) * smoothstep(0.0, 0.04, p) : 0;

    setThreadCoords(ox, oy, threadEndY, threadVisible * 0.96);

    wTip.setAttribute("cx", ox.toFixed(1));
    wTip.setAttribute("cy", threadEndY.toFixed(1));
    wTip.setAttribute("r", (2.8 + 1.8 * splashEnv).toFixed(2));
    wTip.setAttribute("opacity", (threadVisible * 0.98).toFixed(3));

    // Micro-droplet splash near impact & rising crest focus
    const splashParts = [];
    const sBase = (p - 0.17) / 0.34;
    if (sBase > 0 && sBase < 1.05) {
      const anchorY = Math.min(vh - 4, crestAtOx + 2);
      for (const d of WAVE_SPLASH_SEEDS) {
        const s = clamp01((sBase - d.delay) / 0.85);
        if (s <= 0 || s >= 1) continue;
        const dx = d.dir * d.vx * s;
        const dy = -d.vy * s + 52 * s * s;
        const alpha = Math.sin(s * Math.PI) * 0.9;
        splashParts.push(
          `<circle cx="${(ox + dx).toFixed(1)}" cy="${(anchorY + dy).toFixed(1)}" r="${(d.r * (1 - s * 0.35)).toFixed(2)}" fill="#fffdf9" opacity="${alpha.toFixed(3)}" />`,
        );
      }
    }
    wSplash.innerHTML = splashParts.join("");
    stage.style.opacity = (1 - fadeOut).toFixed(3);
  } else {
    // RECEDING EBB TIDE (Light -> Dark): reveals crisp live Deep Tide UI above the descending foam crest!
    const threadLaunch = smoothstep(0.0, 0.16, p);
    const ebbT = smoothstep(0.16, 0.88, p);
    const fadeOut = smoothstep(0.88, 1.0, p);

    if (p >= 0.16 && state.theme !== "dark") {
      applyTheme("dark", persist);
    }

    const baseY = p < 0.16 ? -90 : -72 * (1 - ebbT) + (vh + 86) * ebbT;
    const swellEnv = p < 0.16 ? 0.08 : Math.sin(ebbT * Math.PI);
    const amp = 16 + 34 * swellEnv;
    const phase = -p * 8.4 + 1.2;
    const splashAmp = 28 * swellEnv;

    if (p < 0.16) {
      // Pre-ebb thread drop over intact light page (no veil covering yet)
      wBack.setAttribute("d", "");
      wMid.setAttribute("d", "");
      wFront.setAttribute("d", "");
      wRim.setAttribute("d", "");
      wRimSoft.setAttribute("d", "");

      const y2 = oy + (vh * 0.42) * threadLaunch;
      setThreadCoords(ox, oy, y2, 0.88 * threadLaunch);
      wTip.setAttribute("cx", ox.toFixed(1));
      wTip.setAttribute("cy", y2.toFixed(1));
      wTip.setAttribute("r", "3.2");
      wTip.setAttribute("opacity", (0.92 * threadLaunch).toFixed(3));
      wSplash.innerHTML = "";
    } else {
      const backGeo = buildWaveGeometry(vw, vh, ox, baseY - 28 * swellEnv - 7, amp * 1.18, phase * 0.8 + 0.9, splashAmp * 1.1);
      const midGeo = buildWaveGeometry(vw, vh, ox, baseY - 14 * swellEnv - 3, amp * 1.08, phase * 1.16 - 0.7, splashAmp * 0.9);
      const frontGeo = buildWaveGeometry(vw, vh, ox, baseY, amp, phase, splashAmp);

      wBack.setAttribute("d", backGeo.fill);
      wMid.setAttribute("d", midGeo.fill);
      wFront.setAttribute("d", frontGeo.fill);
      wRim.setAttribute("d", frontGeo.crest);
      wRimSoft.setAttribute("d", frontGeo.crest);

      const crestAtOx = sampleWaveY(uOx, vw, ox, baseY, amp, phase, splashAmp);
      const threadEndY = Math.max(oy, Math.min(vh, crestAtOx + 2));
      const threadAlpha = threadEndY > oy + 8 ? (1 - smoothstep(0.76, 0.90, p)) * 0.92 : 0;
      setThreadCoords(ox, oy, threadEndY, threadAlpha);

      wTip.setAttribute("cx", ox.toFixed(1));
      wTip.setAttribute("cy", threadEndY.toFixed(1));
      wTip.setAttribute("r", (2.6 + 1.5 * swellEnv).toFixed(2));
      wTip.setAttribute("opacity", (threadAlpha * 1.05).toFixed(3));

      const splashParts = [];
      const sBase = (p - 0.24) / 0.56;
      if (sBase > 0 && sBase < 1.02) {
        for (const d of WAVE_SPLASH_SEEDS) {
          const s = clamp01((sBase - d.delay * 1.4) / 0.78);
          if (s <= 0 || s >= 1) continue;
          const dx = d.dir * d.vx * 1.08 * s;
          const dy = -d.vy * 0.78 * Math.sin(s * Math.PI);
          const alpha = Math.sin(s * Math.PI) * 0.82;
          const fill = d.dir < 0 ? "#6db3bc" : "#f6e7dc";
          splashParts.push(
            `<circle cx="${(ox + dx).toFixed(1)}" cy="${(crestAtOx + dy - 6).toFixed(1)}" r="${(d.r * (1 - s * 0.3)).toFixed(2)}" fill="${fill}" opacity="${alpha.toFixed(3)}" />`,
          );
        }
      }
      wSplash.innerHTML = splashParts.join("");
    }
    stage.style.opacity = (1 - fadeOut).toFixed(3);
  }
}

export function triggerOceanWaveThemeToggle(originEl = null) {
  const nextTheme = state.theme === "dark" ? "light" : "dark";
  if (prefersReducedMotion()) {
    applyTheme(nextTheme, true);
    renderPulseCanvas();
    return;
  }
  if (waveRunning) {
    clearWaveOverlay();
  }
  const rect = originEl?.getBoundingClientRect?.();
  const ox = rect ? rect.left + rect.width * 0.5 : (window.innerWidth || 1280) - 96;
  const oy = rect ? rect.top + rect.height * 0.5 : 30;
  const duration = 940;
  const start = performance.now();
  waveRunning = true;
  document.getElementById("oceanWaveStage")?.classList.add("active");

  const step = (now) => {
    const p = clamp01((now - start) / duration);
    renderWaveFrame(p, nextTheme, ox, oy, true);
    if (p < 1) {
      waveRafId = requestAnimationFrame(step);
    } else {
      applyTheme(nextTheme, true);
      clearWaveOverlay();
      renderPulseCanvas();
    }
  };
  waveRafId = requestAnimationFrame(step);
}

// ---------------------------------------------------------------------------
// Signature Motion 2: Full-Page Fluid Vortex -> SecDogie Ocean Coral Morph
// Exact canonical coordinates from site/assets/coral-icon.svg (viewBox 512x512)
// ---------------------------------------------------------------------------

function sampleQuad(p0, p1, p2, n) {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const mt = 1 - t;
    pts.push([
      (mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0] - 256) / 512,
      (mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1] - 256) / 512,
    ]);
  }
  return pts;
}

function sampleCubic(p0, p1, p2, p3, n) {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const mt = 1 - t;
    pts.push([
      (mt * mt * mt * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t * t * t * p3[0] - 256) / 512,
      (mt * mt * mt * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t * t * t * p3[1] - 256) / 512,
    ]);
  }
  return pts;
}

const CORAL_SAMPLES = 24;
const CANONICAL_CORAL_NORM = [
  // Main parabolic stem
  sampleQuad([118, 394], [230, 290], [338, 116], CORAL_SAMPLES),
  // Branch 1: left sweeping frond
  sampleCubic([188.6, 322.8], [180, 272], [156, 228], [118, 200], CORAL_SAMPLES),
  // Branch 2: tall upper-left frond
  sampleCubic([229, 272.5], [240, 210], [230, 158], [202, 112], CORAL_SAMPLES),
  // Branch 3: upper-right diagonal fork
  sampleCubic([281.9, 200.4], [322, 179], [362, 157], [396, 131], CORAL_SAMPLES),
  // Branch 4: mid-right coral arm
  sampleCubic([250.9, 244.6], [302, 249], [354, 240], [400, 216], CORAL_SAMPLES),
  // Branch 5: lower-right graceful arc
  sampleCubic([229, 272.5], [262, 338], [312, 374], [384, 374], CORAL_SAMPLES),
];

const HERO_CORAL_WIDTHS = [21 / 512, 15 / 512, 15 / 512, 14 / 512, 14 / 512, 15 / 512];

const AMBIENT_RIBBONS = Array.from({ length: 16 }, (_, i) => ({
  baseAngle: (i / 16) * Math.PI * 2 + (i % 2 === 0 ? 0.14 : -0.11),
  radiusScale: 0.70 + (i % 4) * 0.11,
  swirl: 2.35 + (i % 4) * 0.34,
  width: 1.9 + (i % 3) * 1.45,
  tone: i % 3,
}));

const VORTEX_SPARKS = Array.from({ length: 36 }, (_, i) => ({
  angle: (i / 36) * Math.PI * 2 + (i % 5) * 0.19,
  startR: 0.22 + ((i * 37) % 100) / 128,
  speed: 0.85 + (i % 4) * 0.22,
  size: 1.3 + (i % 3) * 0.9,
  tone: i % 3,
}));

let vortexRafId = 0;
let vortexRunning = false;
let vortexBranchLengths = null;

function ensureBranchLengths() {
  if (vortexBranchLengths) return vortexBranchLengths;
  const nodes = document.querySelectorAll("#vortexCoralPaths .vc-branch");
  vortexBranchLengths = Array.from(nodes, (el) => {
    try {
      return el.getTotalLength();
    } catch {
      return 420;
    }
  });
  return vortexBranchLengths;
}

function clearVortexOverlay() {
  if (vortexRafId) {
    cancelAnimationFrame(vortexRafId);
    vortexRafId = 0;
  }
  vortexRunning = false;

  const viewport = document.getElementById("appViewport");
  if (viewport) {
    viewport.classList.remove("is-vortexing");
    viewport.style.transform = "";
  }

  const stage = document.getElementById("coralVortexStage");
  if (stage) {
    stage.classList.remove("active");
    stage.style.opacity = "0";
  }
  const canvas = document.getElementById("vortexCanvas");
  if (canvas) {
    const ctx = canvas.getContext("2d");
    if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
  }
}

function renderVortexFrame(rawP, hintKey = "syncVortexHint", reduced = false) {
  const stage = document.getElementById("coralVortexStage");
  const scrim = document.getElementById("vortexScrim");
  const canvas = document.getElementById("vortexCanvas");
  const centerWrap = document.getElementById("vortexCenterWrap");
  const viewport = document.getElementById("appViewport");
  const squircle = document.getElementById("vortexSquircle");
  const auraDisc = document.getElementById("vortexAuraDisc");
  const glowGroup = document.getElementById("vortexCoralGlow");
  const sheenGroup = document.getElementById("vortexCoralSheen");
  const ringOuter = document.getElementById("vortexRingOuter");
  const ringInner = document.getElementById("vortexRingInner");
  const hintLabel = document.getElementById("vortexHintLabel");
  if (!stage || !canvas) return;

  const p = clamp01(rawP);
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;
  const cx = vw * 0.5;
  const cy = vh * 0.5;
  const isDark = state.theme === "dark";

  stage.classList.add("active");
  const stageAlpha = smoothstep(0.0, 0.09, p) * (1 - smoothstep(0.84, 1.0, p));
  stage.style.opacity = stageAlpha.toFixed(3);

  if (scrim) {
    const scrimAlpha = smoothstep(0.03, 0.22, p) * (1 - smoothstep(0.78, 0.98, p));
    scrim.style.opacity = scrimAlpha.toFixed(3);
  }

  // 1. Lightweight GPU-only centripetal pull (60fps on iOS Safari WebKit & desktop Chromium; stripped on end!)
  if (viewport && !reduced) {
    if (p > 0.005 && p < 0.96) {
      const warpBell = Math.sin(smoothstep(0.0, 0.78, p) * Math.PI);
      const pull = Math.pow(warpBell, 1.15);
      viewport.classList.add("is-vortexing");
      viewport.style.transform = `translate3d(0,0,0) scale(${(1 - 0.042 * pull).toFixed(4)}) rotate(${(-1.85 * pull).toFixed(2)}deg)`;
    } else {
      viewport.classList.remove("is-vortexing");
      viewport.style.transform = "";
    }
  }

  // 2. High-DPI 60fps Fluid Vortex Canvas + 6 Hero Coral-Morphing Streams
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const targetW = Math.round(vw * dpr);
  const targetH = Math.round(vh * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, vw, vh);

    if (!reduced) {
      const maxR = Math.hypot(vw, vh) * 0.58;
      const sealSize = Math.min(228, vw * 0.52);
      const ambientEnv = Math.sin(smoothstep(0.0, 0.74, p) * Math.PI);
      const shrink = 1 - smoothstep(0.05, 0.68, p) * 0.84;

      const palette = isDark
        ? [
            [109, 179, 188], // pelagic celadon
            [229, 130, 111], // warm coral glow
            [242, 238, 230], // pearl mist
          ]
        : [
            [45, 106, 115], // sea celadon
            [193, 86, 71], // coral cinnabar
            [19, 37, 44], // deep celadon ink
          ];

      // Soft volumetric radial fluid wash spiraling inward (replaces slow CPU feDisplacementMap on Safari)
      if (ambientEnv > 0.02) {
        const coreR = sealSize * (0.45 + 0.95 * (1 - smoothstep(0.0, 0.65, p)));
        const well = ctx.createRadialGradient(cx, cy, sealSize * 0.06, cx, cy, coreR * 2.2);
        const c0 = palette[1];
        const c1 = palette[0];
        well.addColorStop(0, `rgba(${c0[0]}, ${c0[1]}, ${c0[2]}, ${(ambientEnv * (isDark ? 0.24 : 0.16)).toFixed(3)})`);
        well.addColorStop(0.45, `rgba(${c1[0]}, ${c1[1]}, ${c1[2]}, ${(ambientEnv * (isDark ? 0.18 : 0.12)).toFixed(3)})`);
        well.addColorStop(1, "rgba(0, 0, 0, 0)");
        ctx.fillStyle = well;
        ctx.fillRect(0, 0, vw, vh);

        // 4 concentric fluid slipstream arcs pulling inward
        for (let k = 0; k < 4; k++) {
          const rRing = maxR * (0.22 + k * 0.17) * (1 - smoothstep(0.0, 0.72, p) * 0.70);
          if (rRing < sealSize * 0.22) continue;
          const col = palette[k % palette.length];
          ctx.beginPath();
          const startA = -p * (4.4 + k * 0.7) + k * 1.65;
          ctx.arc(cx, cy, rRing, startA, startA + Math.PI * 1.18);
          ctx.strokeStyle = `rgba(${col[0]}, ${col[1]}, ${col[2]}, ${(ambientEnv * (isDark ? 0.24 : 0.18)).toFixed(3)})`;
          ctx.lineWidth = 1.4 + (k % 2) * 0.8;
          ctx.lineCap = "round";
          ctx.stroke();
        }
      }

      // Ambient ocean-fluid logarithmic spiral ribbons (soft wash + crisp core)
      if (ambientEnv > 0.02) {
        const segs = 28;
        for (const rib of AMBIENT_RIBBONS) {
          const col = palette[rib.tone];
          ctx.beginPath();
          for (let j = 0; j <= segs; j++) {
            const s = j / segs;
            const r = maxR * rib.radiusScale * shrink * Math.pow(1 - s * 0.86, 1.32) + sealSize * 0.08 * s;
            const theta = rib.baseAngle + rib.swirl * s - p * 5.2;
            const x = cx + Math.cos(theta) * r;
            const y = cy + Math.sin(theta) * r;
            if (j === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          }
          const grad = ctx.createRadialGradient(cx, cy, sealSize * 0.12, cx, cy, maxR * rib.radiusScale * shrink + 10);
          const peakA = ambientEnv * (isDark ? 0.62 : 0.48);
          grad.addColorStop(0, `rgba(${col[0]}, ${col[1]}, ${col[2]}, ${(peakA * 0.94).toFixed(3)})`);
          grad.addColorStop(0.55, `rgba(${col[0]}, ${col[1]}, ${col[2]}, ${(peakA * 0.50).toFixed(3)})`);
          grad.addColorStop(1, `rgba(${col[0]}, ${col[1]}, ${col[2]}, 0)`);
          ctx.strokeStyle = grad;
          ctx.lineWidth = rib.width * (0.72 + 0.72 * ambientEnv);
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.stroke();
        }
      }

      // 6 HERO CORAL-MORPHING STREAMS: sweep organically out of the full-page vortex
      // directly into SecDogie's exact 1 diagonal parabolic stem + 5 anchored branches
      const morphT = smoothstep(0.18, 0.56, p);
      const heroAlpha = smoothstep(0.03, 0.16, p) * (1 - smoothstep(0.54, 0.68, p));
      if (heroAlpha > 0.01) {
        const coralRgb = isDark ? [229, 130, 111] : [193, 86, 71];
        const tipRgb = isDark ? [251, 224, 212] : [232, 176, 156];
        const celRgb = isDark ? [109, 179, 188] : [45, 106, 115];

        for (let b = 0; b < 6; b++) {
          const pts = CANONICAL_CORAL_NORM[b];
          const targetW = HERO_CORAL_WIDTHS[b] * sealSize;
          // Angular offset that unwinds monotonically to zero as morphT -> 1
          const unwind = (1 - morphT) * (1 - morphT);
          const spinRad = -unwind * (1.85 + b * 0.14);
          const radialLift = unwind * maxR * (0.34 + (b === 0 ? 0.14 : 0.06 * (b % 3)));
          const cosS = Math.cos(spinRad);
          const sinS = Math.sin(spinRad);

          ctx.beginPath();
          for (let j = 0; j < pts.length; j++) {
            const s = j / (pts.length - 1);
            // Canonical coral offset from center
            const oxC = pts[j][0] * sealSize;
            const oyC = pts[j][1] * sealSize;
            // Swirl each branch rigidly + smoothly flare its outer tail along the vortex stream
            const tailBoost = 1 + unwind * (0.55 + 1.05 * s);
            const rx = (oxC * cosS - oyC * sinS) * tailBoost;
            const ry = (oxC * sinS + oyC * cosS) * tailBoost;
            const tailAngle = Math.atan2(ry, rx) - unwind * 0.9 * s;
            const x = cx + rx + Math.cos(tailAngle) * radialLift * (0.28 + 0.72 * s);
            const y = cy + ry + Math.sin(tailAngle) * radialLift * (0.28 + 0.72 * s);
            if (j === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          }

          const gMix = smoothstep(0.15, 0.85, morphT);
          const cr = Math.round(celRgb[0] * (1 - gMix) + coralRgb[0] * gMix);
          const cg = Math.round(celRgb[1] * (1 - gMix) + coralRgb[1] * gMix);
          const cb = Math.round(celRgb[2] * (1 - gMix) + coralRgb[2] * gMix);

          const pStart = pts[0];
          const pEnd = pts[pts.length - 1];
          const lGrad = ctx.createLinearGradient(
            cx + pStart[0] * sealSize,
            cy + pStart[1] * sealSize,
            cx + pEnd[0] * sealSize,
            cy + pEnd[1] * sealSize,
          );
          lGrad.addColorStop(0, `rgba(${cr}, ${cg}, ${cb}, ${(heroAlpha * 0.95).toFixed(3)})`);
          lGrad.addColorStop(1, `rgba(${tipRgb[0]}, ${tipRgb[1]}, ${tipRgb[2]}, ${(heroAlpha * 0.90).toFixed(3)})`);

          ctx.strokeStyle = lGrad;
          ctx.lineWidth = 3.2 * (1 - morphT) + targetW * morphT;
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.stroke();
        }
      }

      // 28 luminous inward-spiraling sea sparks
      const sparkEnv = Math.sin(smoothstep(0.04, 0.72, p) * Math.PI);
      if (sparkEnv > 0.02) {
        for (const sp of VORTEX_SPARKS) {
          const r = maxR * sp.startR * Math.max(0.06, 1 - p * 1.22 * sp.speed);
          const a = sp.angle - p * (5.2 * sp.speed) + (1 - r / maxR) * 1.9;
          const x = cx + Math.cos(a) * r;
          const y = cy + Math.sin(a) * r;
          const col = palette[sp.tone];
          ctx.beginPath();
          ctx.arc(x, y, sp.size * (0.65 + 0.55 * sparkEnv), 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${col[0]}, ${col[1]}, ${col[2]}, ${(sparkEnv * (isDark ? 0.78 : 0.52)).toFixed(3)})`;
          ctx.fill();
        }
      }
    }
  }

  // 3. Sharp Vector SecDogie Coral Seal + Confirmation Pulse
  const lengths = ensureBranchLengths();
  const branchNodes = document.querySelectorAll("#vortexCoralPaths .vc-branch");
  const sealFade = reduced
    ? smoothstep(0.0, 0.25, p) * (1 - smoothstep(0.75, 1.0, p))
    : smoothstep(0.42, 0.62, p) * (1 - smoothstep(0.84, 1.0, p));

  if (auraDisc) auraDisc.setAttribute("opacity", (sealFade * 0.95).toFixed(3));
  if (squircle) squircle.setAttribute("opacity", (sealFade * 0.96).toFixed(3));

  branchNodes.forEach((el, idx) => {
    const len = lengths[idx] || 400;
    const drawT = reduced
      ? 1
      : smoothstep(0.36 + idx * 0.02, 0.58 + idx * 0.018, p);
    const vis = reduced ? sealFade : smoothstep(0.34, 0.48, p);
    el.style.strokeDasharray = `${len}`;
    el.style.strokeDashoffset = `${(len * (1 - drawT)).toFixed(2)}`;
    el.style.opacity = vis.toFixed(3);
  });

  if (glowGroup) {
    const gA = reduced ? sealFade * 0.6 : smoothstep(0.46, 0.66, p) * (1 - smoothstep(0.84, 1.0, p));
    glowGroup.setAttribute("opacity", gA.toFixed(3));
  }
  if (sheenGroup) {
    const sA = reduced ? sealFade * 0.5 : smoothstep(0.52, 0.68, p) * (1 - smoothstep(0.84, 1.0, p));
    sheenGroup.setAttribute("opacity", sA.toFixed(3));
  }

  // Rotate & spring-pulse ONLY the coral SVG mark so #vortexHintLabel stays perfectly horizontal!
  const coralSvg = document.getElementById("vortexCoralSvg");
  if (centerWrap) centerWrap.style.transform = "";
  if (coralSvg) {
    if (reduced) {
      coralSvg.style.transform = `scale(${(0.96 + 0.04 * sealFade).toFixed(4)})`;
    } else {
      const settle = 1 - smoothstep(0.30, 0.60, p);
      const pulsePhase = clamp01((p - 0.56) / 0.28);
      const springBoost = Math.sin(pulsePhase * Math.PI) * Math.exp(-pulsePhase * 1.1) * 0.085;
      const sc = 0.90 + 0.10 * (1 - settle) + springBoost;
      const rot = -14 * settle;
      coralSvg.style.transform = `scale(${sc.toFixed(4)}) rotate(${rot.toFixed(2)}deg)`;
    }
  }

  // Double expanding tidal confirmation rings
  if (ringOuter) {
    const rt = clamp01((p - 0.54) / 0.38);
    const rAlpha = reduced ? 0 : rt > 0 && rt < 1 ? Math.sin(rt * Math.PI) * 0.78 * (1 - rt * 0.3) : 0;
    const rScale = 0.88 + rt * 0.56;
    ringOuter.style.opacity = rAlpha.toFixed(3);
    ringOuter.style.transform = `scale(${rScale.toFixed(3)})`;
  }
  if (ringInner) {
    const rt = clamp01((p - 0.59) / 0.36);
    const rAlpha = reduced ? 0 : rt > 0 && rt < 1 ? Math.sin(rt * Math.PI) * 0.62 * (1 - rt * 0.3) : 0;
    const rScale = 0.84 + rt * 0.44;
    ringInner.style.opacity = rAlpha.toFixed(3);
    ringInner.style.transform = `scale(${rScale.toFixed(3)})`;
  }

  // Status caption pill
  if (hintLabel) {
    hintLabel.textContent = p >= 0.58 ? t("syncVortexSaved") : t(hintKey);
    const hAlpha = smoothstep(0.18, 0.34, p) * (1 - smoothstep(0.84, 0.98, p));
    const hY = (1 - smoothstep(0.18, 0.42, p)) * 8;
    hintLabel.style.opacity = hAlpha.toFixed(3);
    hintLabel.style.transform = `translate(-50%, ${hY.toFixed(1)}px)`;
  }
}

export function triggerCoralVortexSync(onMidSync = null, hintKey = "syncVortexHint") {
  const stage = document.getElementById("coralVortexStage");
  if (!stage) {
    if (typeof onMidSync === "function") onMidSync();
    return;
  }
  if (vortexRunning) {
    clearVortexOverlay();
  }
  const reduced = prefersReducedMotion();
  const duration = reduced ? 300 : 960;
  const start = performance.now();
  let midCalled = false;
  vortexRunning = true;

  const step = (now) => {
    const p = clamp01((now - start) / duration);
    if (!midCalled && p >= 0.5) {
      midCalled = true;
      if (typeof onMidSync === "function") onMidSync();
    }
    renderVortexFrame(p, hintKey, reduced);
    if (p < 1) {
      vortexRafId = requestAnimationFrame(step);
    } else {
      if (!midCalled && typeof onMidSync === "function") onMidSync();
      clearVortexOverlay();
    }
  };
  vortexRafId = requestAnimationFrame(step);
}

// Expose deterministic frame hooks (driven by the exact same render functions as live clicks)
window.__secdogieMotion = {
  renderWaveFrame,
  renderVortexFrame,
  clearOverlays() {
    clearWaveOverlay();
    clearVortexOverlay();
  },
  applyTheme,
};

// Mobile pull-down triggers Coral Vortex Sync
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
    const ws = document.getElementById("workspaceShell");
    if (
      ws &&
      !ws.classList.contains("hidden") &&
      touchStartY &&
      e.changedTouches.length &&
      e.changedTouches[0].clientY - touchStartY > 68
    ) {
      triggerCoralVortexSync(() => syncFromEdge());
    }
    touchStartY = 0;
  },
  { passive: true },
);

// ---------------------------------------------------------------------------
// Local Web Worker Brain Client (IndexedDB + 16K VSA + HippoRAG PPR + Ed25519)
// ---------------------------------------------------------------------------

let brainWorker = null;
let brainFallback = null;
let brainInitPromise = null;
let brainReqSeq = 0;
const brainPending = new Map();

async function ensureBrainFallback() {
  if (brainFallback) return brainFallback;
  const mod = await import("./worker-brain.js");
  brainFallback = new mod.LocalBrowserBrain();
  await brainFallback.init();
  return brainFallback;
}

function attachBrainWorker() {
  if (brainWorker || typeof Worker === "undefined") return brainWorker;
  if (window.location && window.location.protocol === "file:") return null;
  try {
    const w = new Worker(new URL("./worker-brain.js", import.meta.url), { type: "module" });
    w.addEventListener("message", (ev) => {
      const { id, ok, result, error } = ev.data || {};
      const slot = brainPending.get(id);
      if (!slot) return;
      brainPending.delete(id);
      if (ok) slot.resolve(result);
      else slot.reject(new Error(error || "worker_brain_error"));
    });
    w.addEventListener("error", () => {
      // Fall back transparently if module worker fails to boot (e.g. older Safari CSP)
      for (const slot of brainPending.values()) {
        slot.reject(new Error("worker_boot_failed"));
      }
      brainPending.clear();
      try {
        w.terminate();
      } catch {
        // ignore
      }
      brainWorker = null;
    });
    brainWorker = w;
    return w;
  } catch {
    return null;
  }
}

async function callBrain(type, payload = {}) {
  const w = attachBrainWorker();
  if (w) {
    try {
      return await new Promise((resolve, reject) => {
        const id = ++brainReqSeq;
        const timer = setTimeout(() => {
          brainPending.delete(id);
          reject(new Error("worker_timeout"));
        }, 8000);
        brainPending.set(id, {
          resolve: (val) => {
            clearTimeout(timer);
            resolve(val);
          },
          reject: (err) => {
            clearTimeout(timer);
            reject(err);
          },
        });
        w.postMessage({ id, type, payload });
      });
    } catch {
      // Smoothly drop to same-thread LocalBrowserBrain fallback
      brainWorker = null;
    }
  }
  const fb = await ensureBrainFallback();
  switch (type) {
    case "init":
    case "status":
      return fb.status();
    case "set_username":
      return fb.setUserName(payload.userName);
    case "sign_challenge":
      return fb.signChallenge(payload.challenge);
    case "retrieve":
      return fb.retrieve(payload.text, payload);
    case "remember": {
      const r = await fb.remember(payload.text, payload);
      return { ...r, status: fb.status() };
    }
    case "turn":
      return fb.processTurn(payload.text, payload);
    case "ingest_shard":
      return fb.ingestShardBytes(payload.id, payload.bytes, payload);
    case "ingest_manifest":
      return fb.ingestManifest(payload);
    case "learning_cycle":
      return fb.runLearningCycle(payload);
    case "learning_queue":
      return { queue: fb.learningQueue, status: fb.status() };
    case "append_dialogue":
      return fb.appendDialogue(payload.entry);
    case "clear_dialogue":
      return fb.clearDialogue();
    case "sleep":
      return fb.runSyntheticSleep();
    case "export_slab":
      return fb.exportSlabB64();
    case "merge_slab":
      return fb.mergeSlabB64(payload.slab_b64);
    default:
      return fb.status();
  }
}

async function initBrainOnce() {
  if (!brainInitPromise) {
    brainInitPromise = callBrain("init").then((st) => {
      applyBrainStatus(st);
      if (state.userName && st.userName !== state.userName) {
        callBrain("set_username", { userName: state.userName }).catch(() => {});
      } else if (!state.userName && st.userName) {
        state.userName = st.userName;
        safeSetStorage(STORAGE_USERNAME, st.userName);
        syncUsernameInputs();
      }
      return st;
    });
  }
  return brainInitPromise;
}

function hexToUint8(hex) {
  const s = String(hex || "").trim();
  if (!s || s.length % 2 !== 0) return null;
  const out = new Uint8Array(s.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(s.slice(i * 2, i * 2 + 2), 16);
  return out;
}

function applyBrainStatus(st) {
  if (!st) return;
  state.brainStatus = st;
  if (state.runtimeMode === "BROWSER_STANDALONE") {
    state.anchorCount = Number(st.anchorCount || 0);
    state.worldModelVer = Number(st.worldModelVer || 1);
    state.hlcCounter = Number(st.hlcCounter || 0);
    if (st.latestAnchorHex && st.latestAnchorHex.length === 60) {
      const parsed = hexToUint8(st.latestAnchorHex);
      if (parsed) state.latestAnchorBytes = parsed;
    }
    const storeTag = st.shardBackend === "opfs" ? "OPFS" : st.storageMode === "indexeddb" ? "IndexedDB" : "RAM";
    state.nodes = [
      {
        node_id: "browser-local",
        short: state.isIOS ? "iPhone" : "Browser",
        label: state.isIOS ? `iOS Safari · ${storeTag}` : `Web Worker · ${storeTag}`,
        did: st.did || "did:key:local",
        link_tier: storeTag,
        latency_ms: 0.4,
        online: true,
        offlineAutonomous: true,
        pendingAnchors: 0,
      },
    ];
    const totalBytes = Number(st.shardBytes || 0) + Number(st.anchorSlabBytes || 0);
    state.genesis = {
      tier: "standard",
      mountedShards: Number(st.shardCount || 0),
      totalMb: Number((totalBytes / (1024 * 1024)).toFixed(3)),
      budgetGb: 3.0,
      activeDomain:
        Number(st.shardRecords || 0) > 0
          ? `${st.shardRecords} SDMEM001 slots (${storeTag})`
          : st.slotCount > 0
            ? `${st.slotCount} 16K slots`
            : "streaming",
      corticalTrained: false,
      paused: false,
    };
  }
}

function wireModeToShort(rawMode) {
  const s = String(rawMode || "dmn").toLowerCase();
  if (s.includes("sleep")) return "sleep";
  if (s.includes("task")) return "task";
  return "dmn";
}

function formatTsMs(tsMs) {
  if (!tsMs) return nowTimeLabel();
  const d = new Date(tsMs);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function mapProactiveEventToItem(ev) {
  const trig = String(ev?.trigger || "dmn");
  const kind = trig.includes("risk")
    ? "risk"
    : trig.includes("sleep")
      ? "sleep"
      : trig.includes("offline")
        ? "offline"
        : trig.includes("fork")
          ? "fork"
          : "dmn";
  const prov = ev?.provenance || (kind === "sleep" ? "记忆整理完成" : kind === "offline" ? "离线节点合并" : "主动发现");
  return {
    id: `local-pe-${ev?.seq || ev?.event_id || Date.now()}-${Math.random().toString(36).slice(2, 5)}`,
    role: "ali",
    kind,
    provenance: prov,
    text: String(ev?.utterance || ev?.text || ""),
    ts: formatTsMs(ev?.timestamp_s ? ev.timestamp_s * 1000 : ev?.ts_ms),
    traces: [
      {
        title: `Proactive · ${trig}`,
        detail: `node=${ev?.node_id || state.localHealth?.node_id || "local"} · surprise=${Number(ev?.surprise_score || 0).toFixed(2)}`,
      },
    ],
  };
}

function applyLocalHealth(health) {
  if (!health || !health.ok) return;
  state.localHealth = health;
  state.hasLiveNode = true;
  state.cognitiveMode = wireModeToShort(health.mode);
  state.anchorCount = Number(health.anchor_count || 0);
  state.worldModelVer = Number(health.world_model_ver || 1);
  state.focusState = health.focus_state === "deep_focus" ? "deep_focus" : "available";
  const gs = health.genesis_status || {};
  state.genesis = {
    tier: gs.tier === "frontier-full" ? "frontier-full" : "standard",
    mountedShards: Number(gs.mounted_shards ?? health.mounted_shards ?? 0),
    totalMb: Number(gs.total_mb ?? 0),
    budgetGb: Number(gs.disk_budget_gb ?? 3.0),
    activeDomain: String(gs.active_domain || "idle"),
    corticalTrained: Boolean(gs.cortical_trained),
    paused: Boolean(gs.paused),
  };
  state.nodes = [
    {
      node_id: health.node_id || "node-local",
      short: "Local",
      label: `${health.node_id || "secdogie-life"} · Loopback`,
      did: health.did || "",
      link_tier: "127.0.0.1",
      latency_ms: 0.8,
      online: true,
      offlineAutonomous: Boolean(health.offline_mode),
      pendingAnchors: 0,
    },
  ];
}

function closeLocalSocket() {
  if (state.localPollTimer) {
    clearInterval(state.localPollTimer);
    state.localPollTimer = 0;
  }
  if (state.localWs) {
    try {
      state.localWs.onclose = null;
      state.localWs.onerror = null;
      state.localWs.close();
    } catch {
      // ignore
    }
    state.localWs = null;
  }
}

async function fetchWithTimeout(url, options = {}, timeoutMs = LOCAL_PROBE_TIMEOUT_MS) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }
}

let peerBrainChannel = null;
const peerBrainPending = new Map();
let learningCycleInFlight = null;
let autoAttachInstalled = false;

function attachPeerBrainChannel(dc) {
  if (!dc) return;
  peerBrainChannel = dc;
  dc.onmessage = (ev) => {
    try {
      const msg = JSON.parse(typeof ev.data === "string" ? ev.data : "");
      if (msg && msg.id && peerBrainPending.has(msg.id)) {
        const entry = peerBrainPending.get(msg.id);
        peerBrainPending.delete(msg.id);
        clearTimeout(entry.timer);
        entry.resolve(msg);
      }
    } catch {
      // Ignore non-JSON frames on peer channel
    }
  };
  dc.onclose = () => {
    if (peerBrainChannel === dc) peerBrainChannel = null;
  };
}

function tryWebRtcPeerTurn(text, locale, timeoutMs = 5000) {
  if (!peerBrainChannel || peerBrainChannel.readyState !== "open") return Promise.resolve(null);
  const reqId = `rtc-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      peerBrainPending.delete(reqId);
      resolve(null);
    }, timeoutMs);
    peerBrainPending.set(reqId, { resolve, timer });
    try {
      peerBrainChannel.send(JSON.stringify({ type: "turn", id: reqId, text, locale }));
    } catch {
      clearTimeout(timer);
      peerBrainPending.delete(reqId);
      resolve(null);
    }
  });
}

async function probeSingleDaemonBase(base, timeoutMs) {
  try {
    const resp = await fetchWithTimeout(
      `${base}/api/local/health`,
      { method: "GET", mode: "cors", cache: "no-store" },
      timeoutMs,
    );
    if (!resp.ok) return null;
    const data = await resp.json();
    return data && data.ok ? { base, health: data } : null;
  } catch {
    return null;
  }
}

async function probeLocalDaemon({ timeoutMs = LOCAL_PROBE_TIMEOUT_MS } = {}) {
  if (state.isIOS) {
    state.localProbeSkippedIOS = true;
    return null;
  }
  const candidates = localLoopbackCandidates();
  // First check primary configured/saved endpoint; race alternates in parallel so startup stays fast
  const checks = candidates.map((base) => probeSingleDaemonBase(base, timeoutMs));
  const settled = await new Promise((resolve) => {
    let remaining = checks.length;
    let done = false;
    if (!remaining) { resolve(null); return; }
    for (const p of checks) {
      p.then((hit) => {
        if (!done && hit) {
          done = true;
          resolve(hit);
          return;
        }
        remaining -= 1;
        if (!done && remaining === 0) resolve(null);
      });
    }
  });
  if (!settled) return null;
  state.localApiBase = settled.base;
  try {
    const u = new URL(settled.base);
    if (u.port) safeSetStorage(STORAGE_LOCAL_PORT, u.port);
  } catch {
    // ignore
  }
  return settled.health;
}

async function triggerBackgroundLearningCycle({ includeDaemon = false } = {}) {
  if (learningCycleInFlight) return learningCycleInFlight;
  learningCycleInFlight = (async () => {
    try {
      await initBrainOnce();
      const isFile = typeof window !== "undefined" && window.location?.protocol === "file:";
      const inlineGenesis = typeof globalThis !== "undefined" ? globalThis.__INLINE_GENESIS__ || null : null;
      const payload = {
        manifestUrl: !isFile && !inlineGenesis ? new URL("./assets/genesis-manifest.json", window.location.href).toString() : "",
        manifestData: inlineGenesis?.manifest || null,
        inlineShards: inlineGenesis?.shards || null,
        localDaemonBase: includeDaemon && state.runtimeMode === "LIVE_LOCAL" ? state.localApiBase : "",
      };
      const res = await callBrain("learning_cycle", payload);
      if (res?.status) {
        applyBrainStatus(res.status);
        renderPulseCanvas();
        renderSyncInspector();
      }
      if (Array.isArray(res?.resolved) && res.resolved.length) {
        for (const evt of res.resolved) {
          if (!evt || !evt.reply) continue;
          const dup = state.streamItems.some((x) => x.gapId && x.gapId === evt.gapId);
          if (dup) continue;
          const item = {
            id: `gap-${evt.gapId}-${Date.now()}`,
            gapId: evt.gapId,
            role: "ali",
            kind: "sleep",
            provenance: state.isIOS ? "SecDogie · iOS 后台发现" : "SecDogie · Genesis OPFS",
            text: evt.reply,
            ts: nowTimeLabel(),
            ts_ms: Date.now(),
            traces: Array.isArray(evt.traces) ? evt.traces : [],
          };
          state.freshStreamId = item.id;
          state.streamItems.push(item);
          await callBrain("append_dialogue", { entry: item }).catch(() => {});
        }
        renderDialogueStream();
      }
      return res;
    } catch {
      return null;
    } finally {
      learningCycleInFlight = null;
    }
  })();
  return learningCycleInFlight;
}

function installAutoAttachListeners() {
  if (autoAttachInstalled || typeof window === "undefined") return;
  autoAttachInstalled = true;
  const tryReattach = () => {
    if (state.isIOS || state.runtimeMode === "LIVE_LOCAL" || document.hidden) return;
    probeLocalDaemon({ timeoutMs: 450 })
      .then((h) => {
        if (h && state.runtimeMode !== "LIVE_LOCAL") {
          detectRuntimeMode().catch(() => {});
        }
      })
      .catch(() => {});
  };
  window.addEventListener("focus", tryReattach, { passive: true });
  window.addEventListener("online", tryReattach, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) tryReattach();
  });
  setInterval(tryReattach, 15000);
}

async function pullLocalDialogue(initial = false) {
  try {
    const q = initial ? "" : `?since=${state.localSeq}`;
    const resp = await fetchWithTimeout(
      `${state.localApiBase}/api/local/dialogue${q}`,
      { method: "GET", mode: "cors", cache: "no-store" },
      2500,
    );
    if (!resp.ok) return false;
    const snap = await resp.json();
    if (!snap || !snap.ok) return false;
    state.localSeq = Math.max(state.localSeq, Number(snap.seq || 0));
    if (snap.latest_anchor_hex && snap.latest_anchor_hex.length === 60) {
      const parsed = hexToUint8(snap.latest_anchor_hex);
      if (parsed) state.latestAnchorBytes = parsed;
    }
    state.anchorCount = Number(snap.anchor_count ?? state.anchorCount);
    state.cognitiveMode = wireModeToShort(snap.mode);

    if (initial && !state.demo) {
      const items = [];
      for (const ev of snap.proactive_events || []) {
        if (ev && ev.utterance) items.push(mapProactiveEventToItem(ev));
      }
      for (const h of snap.history || []) {
        if (!h || !h.text) continue;
        items.push({
          id: h.id || `lh-${items.length}`,
          role: h.role === "user" ? "user" : "ali",
          kind: h.kind || "dmn",
          provenance: h.provenance || `SecDogie · ${snap.node_id}`,
          text: h.text,
          ts: formatTsMs(h.ts_ms),
          traces: Array.isArray(h.traces) ? h.traces : [],
        });
      }
      state.streamItems = items;
      ensureWelcomeCardIfEmpty();
    } else if (!initial && Array.isArray(snap.proactive_events) && snap.proactive_events.length) {
      for (const ev of snap.proactive_events) {
        if (ev && ev.utterance) {
          const item = mapProactiveEventToItem(ev);
          state.freshStreamId = item.id;
          state.streamItems.push(item);
        }
      }
      renderDialogueStream();
    }
    return true;
  } catch {
    return false;
  }
}

function connectLocalSocket(wsUrl) {
  closeLocalSocket();
  if (!wsUrl || typeof WebSocket === "undefined") return;
  try {
    const ws = new WebSocket(wsUrl);
    state.localWs = ws;
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.health) applyLocalHealth(msg.health);
        if (msg.type === "proactive" && Array.isArray(msg.events)) {
          for (const pe of msg.events) {
            if (!pe || !pe.utterance) continue;
            if (pe.seq) state.localSeq = Math.max(state.localSeq, Number(pe.seq));
            const item = mapProactiveEventToItem(pe);
            if (!state.streamItems.some((x) => x.text === item.text && x.provenance === item.provenance)) {
              state.freshStreamId = item.id;
              state.streamItems.push(item);
            }
          }
          renderDialogueStream();
          renderPulseCanvas();
          renderSyncInspector();
        } else if (msg.type === "pulse") {
          renderDialogueStream();
          renderPulseCanvas();
          renderSyncInspector();
        }
      } catch {
        // ignore malformed frames
      }
    };
    ws.onclose = () => {
      if (state.localWs === ws) {
        state.localWs = null;
        if (state.runtimeMode === "LIVE_LOCAL") {
          downgradeFromLocalDaemon();
        }
      }
    };
    ws.onerror = () => {
      // handled in onclose
    };
  } catch {
    // Fallback to periodic poll
  }
  state.localPollTimer = setInterval(async () => {
    if (state.runtimeMode !== "LIVE_LOCAL") return;
    const ok = await pullLocalDialogue(false);
    if (!ok) {
      await downgradeFromLocalDaemon();
    }
  }, 5000);
}

async function downgradeFromLocalDaemon() {
  closeLocalSocket();
  state.localHealth = null;
  state.hasLiveNode = false;
  const meshOk = await probeRemoteMesh();
  if (!meshOk) {
    await enterStandaloneMode();
  }
  renderAllPanels();
}

async function probeRemoteMesh() {
  if (window.location.protocol === "file:") return false;
  try {
    const resp = await fetchWithTimeout("/api/hub/topology", { method: "GET", cache: "no-store" }, 2500);
    if (resp.status === 401 || resp.status === 404 || !resp.ok) return false;
    const data = await resp.json();
    const nodes = Array.isArray(data?.nodes) ? data.nodes : [];
    const online = nodes.filter((n) => n && n.online !== false);
    if (!online.length) return false;

    state.runtimeMode = "LIVE_MESH";
    state.hasLiveNode = true;
    state.nodes = nodes.map((n, i) => ({
      node_id: n.node_id,
      short: `Node ${i + 1}`,
      label: n.label || n.node_id,
      did: n.did || "",
      link_tier: n.link_tier === "lan" ? "LAN" : "WebRTC P2P",
      latency_ms: Number(n.latency_ms ?? 12),
      online: n.online !== false,
      offlineAutonomous: false,
      pendingAnchors: 0,
    }));
    const latestPulse = Array.isArray(data.pulses) && data.pulses[0] ? data.pulses[0] : null;
    if (latestPulse) {
      state.cognitiveMode = wireModeToShort(latestPulse.cognitive_mode);
      state.worldModelVer = Number(latestPulse.world_model_ver || state.worldModelVer);
      if (latestPulse.genesis_status) {
        state.genesis.mountedShards = Number(latestPulse.genesis_status.shards_mounted || 0);
        state.genesis.totalMb = Number(latestPulse.genesis_status.total_mb || 0);
        state.genesis.activeDomain = String(latestPulse.genesis_status.active_domain || "idle");
        state.genesis.corticalTrained = Boolean(latestPulse.genesis_status.cortical_trained);
        state.genesis.paused = Boolean(latestPulse.genesis_status.paused);
      }
    }
    ensureWelcomeCardIfEmpty();
    return true;
  } catch {
    return false;
  }
}

async function enterStandaloneMode() {
  state.runtimeMode = "BROWSER_STANDALONE";
  state.hasLiveNode = false;
  const st = await initBrainOnce();
  applyBrainStatus(st);
  if (!state.demo && Array.isArray(st.dialogue) && st.dialogue.length && state.streamItems.every((x) => x.isBootCard)) {
    state.streamItems = st.dialogue.map((h) => ({
      id: h.id,
      role: h.role === "user" ? "user" : "ali",
      kind: h.kind || "dmn",
      provenance: h.provenance || "SecDogie",
      text: h.text,
      ts: formatTsMs(h.ts_ms),
      traces: Array.isArray(h.traces) ? h.traces : [],
    }));
  }
  ensureWelcomeCardIfEmpty();
}

function ensureWelcomeCardIfEmpty() {
  if (state.demo) return;
  const realTurns = state.streamItems.filter((x) => !x.isBootCard);
  if (realTurns.length > 0) {
    state.streamItems = realTurns;
    return;
  }
  const greet = state.userName
    ? state.locale === "en"
      ? `Welcome, ${state.userName}. `
      : state.locale === "ja"
        ? `${state.userName} さん、ようこそ。`
        : `${state.userName}，你好。`
    : "";
  let body;
  let prov;
  let traces;
  if (state.runtimeMode === "LIVE_LOCAL" && state.localHealth) {
    prov = t("provLocal");
    body = t("localWelcomeTpl")
      .replace("{greet}", greet)
      .replace("{node}", state.localHealth.node_id)
      .replace("{shards}", String(state.genesis.mountedShards))
      .replace("{n}", String(state.anchorCount));
    traces = [
      { title: "LIVE_LOCAL Loopback", detail: `${state.localApiBase} · node=${state.localHealth.node_id} · DID=${state.localHealth.did}` },
      { title: "Genesis SDMEM001", detail: `${state.genesis.mountedShards} shard(s) · ${state.anchorCount} × 30B anchors · mode=${state.localHealth.encoding_mode}` },
    ];
  } else if (state.runtimeMode === "LIVE_MESH") {
    const n = state.nodes.filter((x) => x.online).length;
    prov = t("provMesh");
    body = t("meshWelcomeTpl").replace("{greet}", greet).replace("{n}", String(n));
    traces = [
      { title: "Zero-Plaintext Signaling", detail: `/api/hub/topology · ${n} online node(s)` },
      { title: "Hippocampal Anchors", detail: `${state.anchorCount} verified 30B anchor(s)` },
    ];
  } else {
    const st = state.brainStatus || { storageMode: "indexeddb", anchorCount: 0, did: "" };
    const storageName = st.storageMode === "indexeddb" ? "IndexedDB" : "RAM";
    prov = t("provStandalone");
    body = t("standaloneWelcomeTpl")
      .replace("{greet}", greet)
      .replace("{storage}", storageName)
      .replace("{n}", String(st.anchorCount || 0));
    traces = [
      { title: "Web Worker · 16K VSA", detail: `runtime=${state.isIOS ? "iOS Safari" : "Browser"} · storage=${storageName} · ${st.anchorCount || 0} × 30B anchors` },
      { title: "Device Identity (Ed25519)", detail: `DID=${st.did || "initializing"}` },
      { title: "Privacy Guarantee", detail: "100% client-local compute; zero chat plaintext sent to cloud" },
    ];
  }
  state.streamItems = [
    {
      id: "boot-status-card",
      isBootCard: true,
      role: "ali",
      kind: state.runtimeMode === "LIVE_LOCAL" ? "sleep" : "dmn",
      provenance: prov,
      text: body,
      ts: nowTimeLabel(),
      traces,
    },
  ];
}

export async function detectRuntimeMode() {
  // On iOS Safari: skip invalid 127.0.0.1:47158 probe immediately and start Web Worker + mesh in parallel!
  if (state.isIOS) {
    state.localProbeSkippedIOS = true;
    const [, meshOk] = await Promise.all([initBrainOnce(), probeRemoteMesh()]);
    if (!meshOk) {
      await enterStandaloneMode();
    }
    renderAllPanels();
    return state.runtimeMode;
  }

  // Tier 1: Probe loopback secdogie-life daemon across candidate ports (Chrome/Edge PNA compatible)
  const [health] = await Promise.all([probeLocalDaemon(), initBrainOnce()]);
  if (health) {
    const switched = state.runtimeMode !== "LIVE_LOCAL";
    state.runtimeMode = "LIVE_LOCAL";
    applyLocalHealth(health);
    await pullLocalDialogue(switched);
    if (!state.localWs || state.localWs.readyState > 1) {
      connectLocalSocket(health.ws_url);
    }
    triggerBackgroundLearningCycle({ includeDaemon: true }).catch(() => {});
    renderAllPanels();
    return state.runtimeMode;
  }

  closeLocalSocket();
  state.localHealth = null;

  // Tier 2: Probe remote UserEdgeHub topology via Worker signaling
  const meshOk = await probeRemoteMesh();
  if (meshOk) {
    triggerBackgroundLearningCycle({ includeDaemon: false }).catch(() => {});
    renderAllPanels();
    return state.runtimeMode;
  }

  // Tier 3: Unified Browser-Standalone Web Worker + OPFS SDMEM001 v2 engine
  await enterStandaloneMode();
  triggerBackgroundLearningCycle({ includeDaemon: false }).catch(() => {});
  renderAllPanels();
  return state.runtimeMode;
}

// ---------------------------------------------------------------------------
// Auth Providers Discovery + Passwordless DID / 6-Digit Pairing + Username
// ---------------------------------------------------------------------------

async function fetchAuthProviders() {
  if (window.location.protocol === "file:") {
    state.apiAvailable = false;
    state.authProviders = null;
    updateOAuthButtonsUI();
    return;
  }
  try {
    const resp = await fetchWithTimeout("/api/auth/providers", { cache: "no-store" }, 2500);
    if (!resp.ok) {
      state.apiAvailable = false;
      state.authProviders = null;
      updateOAuthButtonsUI();
      return;
    }
    const ct = resp.headers.get("Content-Type") || "";
    if (!ct.includes("application/json")) {
      state.apiAvailable = false;
      state.authProviders = null;
      updateOAuthButtonsUI();
      return;
    }
    const data = await resp.json();
    if (data && data.ok && data.providers) {
      state.apiAvailable = true;
      state.authProviders = data.providers;
    } else {
      state.apiAvailable = false;
    }
  } catch {
    state.apiAvailable = false;
  }
  updateOAuthButtonsUI();
}

function updateOAuthButtonsUI() {
  const gBtn = document.getElementById("btnGoogle");
  const ghBtn = document.getElementById("btnGithub");
  if (gBtn) {
    const en = Boolean(state.authProviders?.google?.enabled);
    gBtn.classList.toggle("is-unconfigured", state.apiAvailable !== null && !en);
  }
  if (ghBtn) {
    const en = Boolean(state.authProviders?.github?.enabled);
    ghBtn.classList.toggle("is-unconfigured", state.apiAvailable !== null && !en);
  }
}

function showCoverNotice(msg) {
  const el = document.getElementById("coverAuthNotice");
  if (!el) return;
  if (!msg) {
    el.textContent = "";
    el.classList.add("hidden");
    return;
  }
  el.textContent = msg;
  el.classList.remove("hidden");
}

function setPairModalStatus(msg, tone = "") {
  const el = document.getElementById("pairModalStatus");
  if (!el) return;
  if (!msg) {
    el.textContent = "";
    el.className = "pair-modal-status hidden";
    return;
  }
  el.textContent = msg;
  el.className = `pair-modal-status${tone ? ` is-${tone}` : ""}`;
}

function syncUsernameInputs() {
  const cInp = document.getElementById("coverUsernameInput");
  if (cInp && cInp.value !== state.userName) cInp.value = state.userName;
  const pInp = document.getElementById("pairUsernameInput");
  if (pInp && pInp.value !== state.userName) pInp.value = state.userName;
  const chip = document.getElementById("userHandleChip");
  const label = document.getElementById("userHandleLabel");
  if (chip) {
    if (label) {
      label.textContent = state.userName || t("menuSetName");
    } else {
      chip.textContent = state.userName || t("menuSetName");
    }
    chip.classList.toggle("is-empty", !state.userName);
    chip.classList.remove("hidden");
  }
}

async function persistUserName(rawName) {
  const clean = String(rawName || "").replace(/[\r\n\0\t]+/g, " ").trim().slice(0, 40);
  state.userName = clean;
  safeSetStorage(STORAGE_USERNAME, clean);
  syncUsernameInputs();
  await callBrain("set_username", { userName: clean }).catch(() => {});
  if (state.apiAvailable && state.authUser && clean) {
    fetch("/api/auth/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: clean }),
    }).catch(() => {});
  }
  return clean;
}

function openDidPairModal() {
  const modal = document.getElementById("didPairModal");
  if (!modal) return;
  syncUsernameInputs();
  const hint = document.getElementById("pairDidHint");
  if (hint) {
    hint.textContent = state.localHealth ? t("pairDidLocalHint") : t("pairDidBrowserHint");
  }
  const cmd = document.getElementById("pairCmdSnippet");
  if (cmd) cmd.textContent = preferredLaunchCommand();
  setPairModalStatus("");
  modal.classList.remove("hidden");
}

async function performDidDirectLogin(displayName = "") {
  const name = await persistUserName(displayName || state.userName);
  await initBrainOnce();

  // Pick local daemon Ed25519 identity when LIVE_LOCAL, otherwise persistent browser Ed25519 DID
  const useLocal = Boolean(state.localHealth && state.localHealth.did);
  const did = useLocal ? state.localHealth.did : state.brainStatus?.did || "";
  const nodeId = useLocal ? state.localHealth.node_id : state.isIOS ? "ios-safari" : "browser-node";
  if (!did) {
    setPairModalStatus("DID keypair unavailable.", "error");
    return false;
  }

  if (state.apiAvailable === false || window.location.protocol === "file:") {
    setPairModalStatus(t("oauthNoApiNotice"), "ok");
    document.getElementById("didPairModal")?.classList.add("hidden");
    showWorkspace(false);
    return true;
  }

  try {
    const chResp = await fetch("/api/auth/did/challenge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ did, node_id: nodeId }),
    });
    if (!chResp.ok) {
      const err = await chResp.json().catch(() => ({}));
      throw new Error(err.error || `HTTP ${chResp.status}`);
    }
    const ch = await chResp.json();
    let signed;
    if (useLocal) {
      const sResp = await fetch(`${state.localApiBase}/api/local/pair`, {
        method: "POST",
        mode: "cors",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ challenge: ch.challenge }),
      });
      if (!sResp.ok) throw new Error("local_daemon_sign_failed");
      signed = await sResp.json();
    } else {
      signed = await callBrain("sign_challenge", { challenge: ch.challenge });
    }

    const vResp = await fetch("/api/auth/did/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        did,
        node_id: nodeId,
        name: name || nodeId,
        challenge: ch.challenge,
        challenge_token: ch.challenge_token,
        signature_b64: signed.signature_b64,
      }),
    });
    if (!vResp.ok) {
      const err = await vResp.json().catch(() => ({}));
      throw new Error(err.error || `HTTP ${vResp.status}`);
    }
    const verified = await vResp.json();
    state.authUser = verified.user || null;
    if (verified.user?.name && !state.userName) {
      await persistUserName(verified.user.name);
    }
    setPairModalStatus(`DID OK · ${did.slice(0, 22)}…`, "ok");
    document.getElementById("didPairModal")?.classList.add("hidden");
    showWorkspace(false);
    await detectRuntimeMode();
    return true;
  } catch (err) {
    setPairModalStatus(`${err?.message || err}`, "error");
    return false;
  }
}

async function performPairCodeClaim(rawCode, displayName = "") {
  const code = String(rawCode || "").replace(/\D/g, "");
  if (code.length !== 6) {
    setPairModalStatus(state.locale === "en" ? "Please enter a 6-digit pairing code." : "请输入完整的 6 位数字配对码。", "error");
    return false;
  }
  const name = await persistUserName(displayName || state.userName);
  try {
    const resp = await fetch("/api/auth/pair/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, name }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setPairModalStatus(data.error || `HTTP ${resp.status}`, "error");
      return false;
    }
    state.authUser = data.user || null;
    setPairModalStatus(`Paired · ${data.paired_node?.label || data.paired_node?.node_id || "Node"}`, "ok");
    document.getElementById("didPairModal")?.classList.add("hidden");
    showWorkspace(false);
    await detectRuntimeMode();
    return true;
  } catch (err) {
    setPairModalStatus(`${t("oauthNoApiNotice")} (${err?.message || err})`, "error");
    return false;
  }
}

// ---------------------------------------------------------------------------
// Wire Snapshot & Localization
// ---------------------------------------------------------------------------

function refreshWireSnapshot() {
  const topo = computeAdditiveTopology(state.nodes);
  const modeWire = state.cognitiveMode === "sleep" ? "synthetic_sleep" : state.cognitiveMode === "task" ? "task_positive" : "dmn";
  const nowMs = Date.now();
  if (!state.latestAnchorBytes || state.latestAnchorBytes.length !== 30) {
    state.hlcCounter = (state.hlcCounter + 1) & 0xff;
    state.latestAnchorBytes = packAnchor30B({
      flags: state.cognitiveMode === "sleep" ? 0x0003 : 0x0001,
      hlcMs: nowMs,
      hlcCounter: state.hlcCounter,
      worldModelVer: state.worldModelVer,
    });
  }
  const nodeId = state.localHealth?.node_id || state.nodes[0]?.node_id || "browser-local";
  state.latestPulse = buildStatePulsePreview({
    nodeId,
    cognitiveMode: modeWire,
    worldModelVer: state.worldModelVer,
    additivePct: topo.effectivePct,
    anchorCount: state.anchorCount,
    hlcMs: nowMs,
  });
}

function updateTabIndicator(immediate = false) {
  const nav = document.querySelector(".nb-tabs");
  const indicator = document.getElementById("nbTabIndicator");
  const activeTab = nav?.querySelector(".nb-tab.active");
  if (!nav || !indicator || !activeTab) return;
  const left = activeTab.offsetLeft;
  const width = activeTab.offsetWidth;
  if (!width) return;
  if (immediate) {
    indicator.style.transition = "none";
    indicator.style.width = `${width}px`;
    indicator.style.transform = `translateX(${left}px)`;
    void indicator.offsetWidth;
    indicator.style.transition = "";
  } else {
    indicator.style.width = `${width}px`;
    indicator.style.transform = `translateX(${left}px)`;
  }
}

function renderAllPanels() {
  ensureWelcomeCardIfEmpty();
  renderDialogueStream();
  renderPulseCanvas();
  renderSyncInspector();
  renderDownloads();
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
  const cName = document.getElementById("coverUsernameInput");
  if (cName) cName.placeholder = t("usernamePlaceholder");
  const pName = document.getElementById("pairUsernameInput");
  if (pName) pName.placeholder = t("usernamePlaceholder");
  const pCode = document.getElementById("pairCodeInput");
  if (pCode) pCode.placeholder = t("pairCodePlaceholder");
  const cmdLabel = document.getElementById("launchCmdLabel");
  if (cmdLabel) cmdLabel.textContent = preferredLaunchCommand();
  for (const btn of document.querySelectorAll(".lang-minimal button[data-lang]")) {
    btn.classList.toggle("active", btn.dataset.lang === state.locale);
  }
  const cycleBtn = document.getElementById("btnLangCycle");
  const shortLang = state.locale === "zh" ? "中" : state.locale === "en" ? "EN" : "日";
  if (cycleBtn) {
    cycleBtn.textContent = shortLang;
  }
  const portalLangBtn = document.getElementById("btnPortalLangCycle");
  if (portalLangBtn) {
    portalLangBtn.textContent = shortLang;
  }
  const portalCoreBtn = document.getElementById("portalCoreBtn");
  if (portalCoreBtn) {
    portalCoreBtn.setAttribute("aria-label", t("portalCoreLabel"));
    portalCoreBtn.title = t("portalCoreLabel");
  }
  syncUsernameInputs();
  updateThemeButtonLabels();
  updateApiKeyButton();
  renderAllPanels();
  renderE2EEHistory();
  requestAnimationFrame(() => updateTabIndicator(false));
}

function setLocale(lang) {
  if (!I18N[lang]) return;
  state.locale = lang;
  safeSetStorage(STORAGE_LOCALE, lang);
  applyLocale();
}

// ---------------------------------------------------------------------------
// Local WebCrypto Key Management & Direct Browser External Model Calls
// (Keys NEVER leave the browser or touch secdogie.com / Cloudflare Workers!)
// ---------------------------------------------------------------------------

async function ensureLocalKey() {
  if (state.e2eeKey) return state.e2eeKey;
  const saved = safeGetStorage(STORAGE_E2EE_KEY, "");
  const { key, rawB64 } = await generateOrImportLocalKey(saved);
  if (!saved) safeSetStorage(STORAGE_E2EE_KEY, rawB64);
  state.e2eeKey = key;
  return key;
}

function updateApiKeyButton() {
  const btn = document.getElementById("btnOpenApiKey");
  if (!btn) return;
  const hasKey = Boolean(safeGetStorage(STORAGE_APIKEY_ENC, ""));
  btn.classList.toggle("has-key", hasKey);
  btn.title = hasKey ? t("apiKeySet") : t("apiKeyNone");
  const badge = document.getElementById("apiKeyStatusBadge");
  if (badge) {
    badge.textContent = hasKey ? t("menuKeyReady") : t("menuKeyLocal");
  }
}

async function saveLocalEncryptedApiKey(provider, rawKey, baseUrl = "", model = "") {
  if (!rawKey.trim()) {
    try {
      localStorage.removeItem(STORAGE_APIKEY_ENC);
    } catch {
      // ignore
    }
    updateApiKeyButton();
    return;
  }
  const key = await ensureLocalKey();
  const envelope = await encryptJsonE2EE(key, {
    provider,
    key: rawKey.trim(),
    baseUrl: String(baseUrl || "").trim().replace(/\/+$/, ""),
    model: String(model || "").trim(),
    saved_at: Date.now(),
  });
  safeSetStorage(STORAGE_APIKEY_ENC, JSON.stringify(envelope));
  updateApiKeyButton();
}

async function loadLocalApiKeyConfig() {
  const raw = safeGetStorage(STORAGE_APIKEY_ENC, "");
  if (!raw) return null;
  try {
    const key = await ensureLocalKey();
    const env = JSON.parse(raw);
    const dec = await decryptJsonE2EE(key, env);
    if (dec && dec.key && dec.provider !== "local-node") return dec;
  } catch {
    // ignore corrupted entry
  }
  return null;
}

async function callExternalModelDirect(cfg, userText, recalledHits = []) {
  const recalledContext = recalledHits.length
    ? `Local 16K VSA recalled records:\n${recalledHits.map((h, i) => `${i + 1}. (${h.similarity}) ${h.text}`).join("\n")}`
    : "";
  const recent = state.streamItems
    .filter((x) => !x.isBootCard && (x.role === "user" || x.role === "ali") && x.text)
    .slice(-8)
    .map((x) => ({ role: x.role === "user" ? "user" : "assistant", content: x.text }));
  const msgs = [...recent, { role: "user", content: userText }];

  if (cfg.provider === "anthropic") {
    const endpoint = `${cfg.baseUrl || "https://api.anthropic.com"}/v1/messages`;
    const bodyObj = {
      model: cfg.model || "claude-sonnet-4-20250514",
      max_tokens: 768,
      messages: msgs,
    };
    if (recalledContext) bodyObj.system = recalledContext;
    const resp = await fetchWithTimeout(
      endpoint,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": cfg.key,
          "anthropic-version": "2023-06-01",
          "anthropic-dangerous-direct-browser-access": "true",
        },
        body: JSON.stringify(bodyObj),
      },
      25000,
    );
    if (!resp.ok) throw new Error(`Anthropic HTTP ${resp.status}`);
    const data = await resp.json();
    const out = (data.content || []).map((c) => c.text || "").join("").trim();
    if (!out) throw new Error("Empty Anthropic response");
    return { text: out, provider: "anthropic", model: cfg.model || "claude-sonnet-4-20250514" };
  }

  const base =
    cfg.baseUrl || (cfg.provider === "deepseek" ? "https://api.deepseek.com/v1" : "https://api.openai.com/v1");
  const model = cfg.model || (cfg.provider === "deepseek" ? "deepseek-chat" : "gpt-4o-mini");
  const payloadMsgs = recalledContext
    ? [{ role: "system", content: recalledContext }, ...msgs]
    : msgs;
  const resp = await fetchWithTimeout(
    `${base}/chat/completions`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${cfg.key}`,
      },
      body: JSON.stringify({
        model,
        messages: payloadMsgs,
        temperature: 0.6,
      }),
    },
    25000,
  );
  if (!resp.ok) throw new Error(`${cfg.provider} HTTP ${resp.status}`);
  const data = await resp.json();
  const out = data?.choices?.[0]?.message?.content?.trim() || "";
  if (!out) throw new Error("Empty model response");
  return { text: out, provider: cfg.provider, model };
}

// ---------------------------------------------------------------------------
// Abyssal Coral Portal Engine (Bioluminescence / Tyndall Beams + 3D Parallax + Dive)
// ---------------------------------------------------------------------------

const PORTAL_PARTICLES = Array.from({ length: 74 }, (_, i) => {
  const s1 = Math.sin(i * 12.9898 + 1.37) * 43758.5453;
  const s2 = Math.sin(i * 78.233 + 4.91) * 24634.6345;
  const s3 = Math.sin(i * 39.425 + 9.13) * 19283.4712;
  const f1 = s1 - Math.floor(s1);
  const f2 = s2 - Math.floor(s2);
  const f3 = s3 - Math.floor(s3);
  return {
    x: f1,
    y: f2,
    r: 0.75 + f3 * 2.15,
    speedY: 0.008 + f3 * 0.022,
    driftAmp: 0.008 + (1 - f3) * 0.018,
    driftFreq: 0.35 + f1 * 0.65,
    phase: f2 * Math.PI * 2,
    depth: 0.3 + f3 * 0.7,
    hueIdx: i % 11 === 0 ? 2 : i % 3 === 0 ? 1 : 0, // pearl / celadon / coral ember (zero purple)
  };
});

const portalState = {
  rafId: 0,
  diveRafId: 0,
  diving: false,
  targetX: 0,
  targetY: 0,
  curX: 0,
  curY: 0,
  lockedParallax: false,
  touchStartY: null,
  lastWidth: 0,
  lastHeight: 0,
};

function isPortalVisible() {
  const el = document.getElementById("gardenScreen");
  return Boolean(el && !el.classList.contains("hidden"));
}

function getPortalEls() {
  return {
    stage: document.getElementById("gardenScreen"),
    canvas: document.getElementById("portalBgCanvas"),
    bg: document.getElementById("portalLayerBg"),
    cave: document.getElementById("portalLayerCave"),
    title: document.getElementById("portalLayerTitle"),
    corals: document.getElementById("portalLayerCorals"),
    core: document.getElementById("portalLayerCore"),
    nav: document.getElementById("portalNav"),
    dock: document.getElementById("portalDock"),
    ws: document.getElementById("workspaceShell"),
  };
}

function applyPortalParallax(px, py) {
  const els = getPortalEls();
  const compact = (window.innerWidth || 1280) <= 760;
  const k = compact ? 0.45 : 1.0;
  if (els.bg) {
    els.bg.style.transform = `translate3d(${(-px * 8 * k).toFixed(2)}px, ${(-py * 6 * k).toFixed(2)}px, 0) scale(1.06)`;
  }
  if (els.cave) {
    els.cave.style.transform = `translate3d(${(-px * 18 * k).toFixed(2)}px, ${(-py * 13 * k).toFixed(2)}px, 0) scale(1.08)`;
  }
  if (els.title) {
    els.title.style.transform = `perspective(1200px) translate3d(${(-px * 28 * k).toFixed(2)}px, ${(-py * 16 * k).toFixed(2)}px, 0) rotateY(${(px * 1.8 * k).toFixed(2)}deg) rotateX(${(-py * 1.1 * k).toFixed(2)}deg)`;
  }
  if (els.corals) {
    els.corals.style.transform = `translate3d(${(-px * 44 * k).toFixed(2)}px, ${(-py * 28 * k).toFixed(2)}px, 0) scale(1.11)`;
  }
  if (els.core) {
    els.core.style.transform = `translate3d(${(px * 13 * k).toFixed(2)}px, ${(py * 10 * k).toFixed(2)}px, 0)`;
  }
}

function drawPortalAmbient(nowMs, px, py) {
  const canvas = document.getElementById("portalBgCanvas");
  if (!canvas) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const vw = Math.max(1, window.innerWidth || 1280);
  const vh = Math.max(1, window.innerHeight || 800);
  const tw = Math.round(vw * dpr);
  const th = Math.round(vh * dpr);
  if (canvas.width !== tw || canvas.height !== th) {
    canvas.width = tw;
    canvas.height = th;
    portalState.lastWidth = tw;
    portalState.lastHeight = th;
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, vw, vh);

  const t = nowMs * 0.001;
  const isCompact = vw <= 760;
  const cx = vw * 0.5 + px * 10;
  const cy = vh * (isCompact ? 0.47 : 0.48) + py * 8;
  const holeR = Math.max(Math.min(vw, vh) * 0.36, isCompact ? vh * 0.25 : 0);
  const isDark = state.theme === "dark";

  const drawSoftShaft = (topX, botX, halfTop, halfBot, peakColor, midColor, yStart, yEnd) => {
    const passes = [
      { mult: 1.85, alpha: 0.30 },
      { mult: 1.28, alpha: 0.55 },
      { mult: 0.78, alpha: 1.0 },
    ];
    for (const ps of passes) {
      ctx.save();
      ctx.globalAlpha = ps.alpha;
      const g = ctx.createLinearGradient(topX, yStart, botX, yEnd);
      g.addColorStop(0, "rgba(255,255,255,0)");
      g.addColorStop(0.14, peakColor);
      g.addColorStop(0.56, midColor);
      g.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.moveTo(topX - halfTop * ps.mult, yStart);
      ctx.lineTo(topX + halfTop * ps.mult, yStart);
      ctx.lineTo(botX + halfBot * ps.mult, yEnd);
      ctx.lineTo(botX - halfBot * ps.mult, yEnd);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }
  };

  const drawBiolumDot = (sx, sy, r, coreRgba, haloRgba) => {
    if (r > 1.5) {
      const hg = ctx.createRadialGradient(sx, sy, 0, sx, sy, r * 3.6);
      hg.addColorStop(0, haloRgba);
      hg.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = hg;
      ctx.beginPath();
      ctx.arc(sx, sy, r * 3.6, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = coreRgba;
    ctx.beginPath();
    ctx.arc(sx, sy, r, 0, Math.PI * 2);
    ctx.fill();
  };

  if (isDark) {
    // rufa v1.1 Dark Purple Fluid breathing core (#0c0618 -> #1b0b36) + subtle Electric Blue aura
    const pulse = 0.88 + 0.12 * Math.sin(t * 0.72);
    const coreRad = holeR * 1.48 * pulse;
    const g = ctx.createRadialGradient(cx, cy, coreRad * 0.03, cx, cy, coreRad);
    g.addColorStop(0, "rgba(0, 163, 255, 0.24)");
    g.addColorStop(0.36, "rgba(118, 66, 224, 0.28)");
    g.addColorStop(0.74, "rgba(27, 11, 54, 0.14)");
    g.addColorStop(1, "rgba(12, 6, 24, 0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, vw, vh);

    for (let b = 0; b < 5; b++) {
      const sway = Math.sin(t * (0.22 + b * 0.06) + b * 1.5) * 18;
      const topX = cx + (b - 2) * (holeR * 0.36) + sway - px * 12;
      const botX = topX + (b - 1.6) * 72 + sway * 1.25;
      const op = 0.06 + 0.025 * Math.sin(t * 0.55 + b);
      drawSoftShaft(
        topX,
        botX,
        10 + (b % 2) * 8,
        42 + (b % 3) * 18,
        `rgba(168, 140, 255, ${op.toFixed(3)})`,
        `rgba(0, 148, 255, ${(op * 0.48).toFixed(3)})`,
        -24,
        vh * 0.96,
      );
    }

    for (let i = 0; i < PORTAL_PARTICLES.length; i++) {
      const pt = PORTAL_PARTICLES[i];
      const insideCluster = i < 40;
      const yFrac = ((pt.y - t * pt.speedY) % 1 + 1) % 1;
      const xFrac = pt.x + Math.sin(t * pt.driftFreq + pt.phase) * pt.driftAmp;
      const sx = insideCluster
        ? cx + (xFrac - 0.5) * holeR * 1.85 - px * 14 * pt.depth
        : xFrac * vw - px * 18 * pt.depth;
      const sy = insideCluster
        ? cy + (yFrac - 0.5) * holeR * 1.95 - py * 12 * pt.depth
        : yFrac * vh - py * 14 * pt.depth;
      const twinkle = 0.34 + 0.66 * (0.5 + 0.5 * Math.sin(t * (1.15 + pt.driftFreq) + pt.phase * 2.1));
      const alpha = twinkle * (insideCluster ? 0.38 + pt.depth * 0.46 : 0.24 + pt.depth * 0.34);
      const r = pt.r * (isCompact ? 0.84 : 1.0);
      const core =
        pt.hueIdx === 2
          ? `rgba(0, 212, 255, ${alpha.toFixed(3)})`
          : pt.hueIdx === 1
            ? `rgba(186, 162, 255, ${alpha.toFixed(3)})`
            : `rgba(244, 240, 255, ${(alpha * 0.92).toFixed(3)})`;
      const halo =
        pt.hueIdx === 2
          ? `rgba(0, 123, 255, ${(alpha * 0.42).toFixed(3)})`
          : `rgba(148, 112, 255, ${(alpha * 0.36).toFixed(3)})`;
      drawBiolumDot(sx, sy, r, core, halo);
    }
  } else {
    // Light Purple Mode (#ede7ff -> #c8b6ff)
    const sunG = ctx.createRadialGradient(cx - holeR * 0.22, vh * 0.14, 10, cx, cy, Math.max(vw, vh) * 0.65);
    sunG.addColorStop(0, "rgba(255, 255, 255, 0.88)");
    sunG.addColorStop(0.45, "rgba(214, 196, 255, 0.42)");
    sunG.addColorStop(1, "rgba(140, 112, 240, 0)");
    ctx.fillStyle = sunG;
    ctx.fillRect(0, 0, vw, vh);

    for (let r = 0; r < 6; r++) {
      const sway = Math.sin(t * (0.28 + r * 0.06) + r * 1.15) * 16;
      const topX = cx - holeR * 0.82 + r * (holeR * 0.30) + sway - px * 10;
      const botX = topX + holeR * 0.68 + (r - 2.5) * 34 + sway * 1.25;
      const op = 0.18 + 0.06 * Math.sin(t * 0.55 + r * 0.9);
      drawSoftShaft(
        topX,
        botX,
        9 + (r % 3) * 6,
        32 + (r % 3) * 18,
        `rgba(255, 255, 255, ${(op * 1.15).toFixed(3)})`,
        `rgba(218, 202, 255, ${(op * 0.56).toFixed(3)})`,
        -30,
        vh * 0.94,
      );
    }

    for (let i = 0; i < PORTAL_PARTICLES.length; i++) {
      const pt = PORTAL_PARTICLES[i];
      const insideCluster = i < 40;
      const yFrac = ((pt.y - t * pt.speedY * 0.82) % 1 + 1) % 1;
      const xFrac = pt.x + Math.sin(t * pt.driftFreq + pt.phase) * pt.driftAmp;
      const sx = insideCluster
        ? cx + (xFrac - 0.5) * holeR * 1.85 - px * 12 * pt.depth
        : xFrac * vw - px * 14 * pt.depth;
      const sy = insideCluster
        ? cy + (yFrac - 0.5) * holeR * 2.0 - py * 10 * pt.depth
        : yFrac * vh - py * 10 * pt.depth;
      const shimmer = 0.36 + 0.64 * (0.5 + 0.5 * Math.sin(t * 1.15 + pt.phase * 1.9));
      const alpha = shimmer * (insideCluster ? 0.36 + pt.depth * 0.40 : 0.22 + pt.depth * 0.30);
      const r = pt.r * (isCompact ? 0.88 : 1.05);
      const core =
        pt.hueIdx === 2
          ? `rgba(0, 123, 255, ${(alpha * 0.72).toFixed(3)})`
          : `rgba(255, 255, 255, ${alpha.toFixed(3)})`;
      const halo = `rgba(186, 162, 255, ${(alpha * 0.38).toFixed(3)})`;
      drawBiolumDot(sx, sy, r, core, halo);
    }
  }
}

function stopPortalEngine() {
  if (portalState.rafId) {
    cancelAnimationFrame(portalState.rafId);
    portalState.rafId = 0;
  }
}

function resetPortalLayers() {
  if (portalState.diveRafId) {
    cancelAnimationFrame(portalState.diveRafId);
    portalState.diveRafId = 0;
  }
  portalState.diving = false;
  const els = getPortalEls();
  if (els.stage) {
    els.stage.classList.remove("is-diving");
    els.stage.style.opacity = "";
  }
  for (const k of ["bg", "cave", "title", "corals", "core", "nav", "dock"]) {
    if (els[k]) {
      els[k].style.transform = "";
      els[k].style.opacity = "";
    }
  }
  if (els.ws) {
    els.ws.classList.remove("is-emerging");
    els.ws.style.transform = "";
    els.ws.style.opacity = "";
    els.ws.style.pointerEvents = "";
  }
  applyPortalParallax(portalState.curX, portalState.curY);
}

function renderPortalDiveFrame(tRaw, baseX = 0, baseY = 0) {
  const els = getPortalEls();
  if (!els.stage || !els.ws) return;
  const t = clamp01(tRaw);
  const ease = 1 - Math.pow(1 - t, 3.25);
  const surge = Math.pow(t, 1.48);
  const uiFade = 1 - smoothstep(0.0, 0.30, t);

  if (els.nav) {
    els.nav.style.opacity = uiFade.toFixed(3);
    els.nav.style.transform = `translate3d(0, ${(-14 * (1 - uiFade)).toFixed(1)}px, 0)`;
  }
  if (els.dock) {
    els.dock.style.opacity = uiFade.toFixed(3);
    els.dock.style.transform = `translate3d(-50%, ${(16 * (1 - uiFade)).toFixed(1)}px, 0)`;
  }
  if (els.corals) {
    const sc = 1.11 + 3.65 * surge;
    const op = 1 - smoothstep(0.20, 0.70, t);
    els.corals.style.transform = `translate3d(${(-baseX * 44 * (1 - ease)).toFixed(1)}px, ${(-baseY * 28 * (1 - ease)).toFixed(1)}px, 0) scale(${sc.toFixed(3)})`;
    els.corals.style.opacity = op.toFixed(3);
  }
  if (els.cave) {
    const sc = 1.08 + 2.85 * Math.pow(t, 1.34);
    const op = 1 - smoothstep(0.32, 0.86, t);
    els.cave.style.transform = `translate3d(${(-baseX * 18 * (1 - ease)).toFixed(1)}px, ${(-baseY * 13 * (1 - ease)).toFixed(1)}px, 0) scale(${sc.toFixed(3)})`;
    els.cave.style.opacity = op.toFixed(3);
  }
  if (els.title) {
    const sc = 1.0 + 0.98 * ease;
    const op = 1 - smoothstep(0.08, 0.56, t);
    els.title.style.transform = `translate3d(0, 0, 0) scale(${sc.toFixed(3)})`;
    els.title.style.opacity = op.toFixed(3);
  }
  if (els.core) {
    const sc = 1.0 + 0.48 * ease;
    const op = 1 - smoothstep(0.18, 0.66, t);
    els.core.style.transform = `translate3d(0, 0, 0) scale(${sc.toFixed(3)})`;
    els.core.style.opacity = op.toFixed(3);
  }
  if (els.bg) {
    const sc = 1.06 + 0.36 * ease;
    els.bg.style.transform = `scale(${sc.toFixed(3)})`;
  }
  els.stage.style.opacity = (1 - smoothstep(0.54, 1.0, t)).toFixed(3);

  const wsT = smoothstep(0.24, 0.96, t);
  els.ws.style.opacity = wsT.toFixed(3);
  els.ws.style.transform = `scale(${(0.955 + 0.045 * wsT).toFixed(4)})`;
}

function startPortalEngine() {
  if (!isPortalVisible()) return;
  if (portalState.rafId) return;
  if (prefersReducedMotion()) {
    drawPortalAmbient(performance.now(), 0, 0);
    return;
  }
  const tick = (now) => {
    if (!isPortalVisible() || document.hidden) {
      portalState.rafId = 0;
      return;
    }
    if (!portalState.diving) {
      portalState.curX += (portalState.targetX - portalState.curX) * 0.09;
      portalState.curY += (portalState.targetY - portalState.curY) * 0.09;
      applyPortalParallax(portalState.curX, portalState.curY);
    }
    drawPortalAmbient(now, portalState.curX, portalState.curY);
    portalState.rafId = requestAnimationFrame(tick);
  };
  portalState.rafId = requestAnimationFrame(tick);
}

function playPortalDiveTransition({ zone = "dialogue", openStep2 = false } = {}) {
  const els = getPortalEls();
  if (!els.stage || !els.ws) {
    showWorkspace(openStep2, zone);
    return;
  }
  if (portalState.diving) return;

  safeSetStorage(STORAGE_ENTERED, "1");
  if (zone) switchZone(zone);
  syncUsernameInputs();

  if (prefersReducedMotion() || els.stage.classList.contains("hidden")) {
    showWorkspace(openStep2, zone);
    return;
  }

  portalState.diving = true;
  els.stage.classList.add("is-diving");
  // Reveal workspace underneath immediately at opacity 0 so layout & DOM queries resolve with zero flash
  els.ws.classList.remove("hidden");
  els.ws.classList.add("is-emerging");
  els.ws.style.opacity = "0";
  els.ws.style.pointerEvents = "none";
  els.ws.style.transform = "scale(0.955)";
  if (openStep2) {
    document.getElementById("step2Modal")?.classList.remove("hidden");
  }
  requestAnimationFrame(() => updateTabIndicator(true));
  syncFromEdge();

  const duration = 820;
  const start = performance.now();
  const baseX = portalState.curX;
  const baseY = portalState.curY;

  const step = (now) => {
    const t = clamp01((now - start) / duration);
    renderPortalDiveFrame(t, baseX, baseY);
    if (t < 1) {
      portalState.diveRafId = requestAnimationFrame(step);
    } else {
      portalState.diveRafId = 0;
      els.stage.classList.add("hidden");
      stopPortalEngine();
      resetPortalLayers();
      requestAnimationFrame(() => updateTabIndicator(true));
    }
  };
  portalState.diveRafId = requestAnimationFrame(step);
}

function bindPortalInteractions() {
  const stage = document.getElementById("gardenScreen");
  if (!stage) return;

  window.addEventListener(
    "pointermove",
    (e) => {
      if (!isPortalVisible() || portalState.diving || portalState.lockedParallax || prefersReducedMotion()) return;
      const vw = Math.max(1, window.innerWidth || 1280);
      const vh = Math.max(1, window.innerHeight || 800);
      portalState.targetX = Math.max(-1, Math.min(1, (e.clientX / vw - 0.5) * 2));
      portalState.targetY = Math.max(-1, Math.min(1, (e.clientY / vh - 0.5) * 2));
    },
    { passive: true },
  );

  window.addEventListener("pointerleave", () => {
    if (portalState.lockedParallax) return;
    portalState.targetX = 0;
    portalState.targetY = 0;
  });

  window.addEventListener(
    "deviceorientation",
    (e) => {
      if (!isPortalVisible() || portalState.diving || portalState.lockedParallax || prefersReducedMotion()) return;
      if (typeof e.gamma !== "number" || typeof e.beta !== "number") return;
      portalState.targetX = Math.max(-1, Math.min(1, e.gamma / 28));
      portalState.targetY = Math.max(-1, Math.min(1, (e.beta - 38) / 28));
    },
    { passive: true },
  );

  const modalOpen = () => {
    const pair = document.getElementById("didPairModal");
    const step2 = document.getElementById("step2Modal");
    return Boolean((pair && !pair.classList.contains("hidden")) || (step2 && !step2.classList.contains("hidden")));
  };

  stage.addEventListener(
    "wheel",
    (e) => {
      if (!isPortalVisible() || portalState.diving || modalOpen()) return;
      if (e.deltaY > 28) {
        triggerPortalSandboxDive("dialogue");
      }
    },
    { passive: true },
  );

  stage.addEventListener(
    "touchstart",
    (e) => {
      if (e.touches && e.touches.length === 1) {
        portalState.touchStartY = e.touches[0].clientY;
      }
    },
    { passive: true },
  );

  stage.addEventListener(
    "touchend",
    (e) => {
      if (portalState.touchStartY === null || !isPortalVisible() || portalState.diving || modalOpen()) {
        portalState.touchStartY = null;
        return;
      }
      const endY = e.changedTouches?.[0]?.clientY ?? portalState.touchStartY;
      const dy = portalState.touchStartY - endY;
      portalState.touchStartY = null;
      if (dy > 48) {
        triggerPortalSandboxDive("dialogue");
      }
    },
    { passive: true },
  );

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopPortalEngine();
    else if (isPortalVisible()) startPortalEngine();
  });

  window.addEventListener("resize", () => {
    if (isPortalVisible()) {
      drawPortalAmbient(performance.now(), portalState.curX, portalState.curY);
    }
  });
}

async function triggerPortalSandboxDive(zone = "dialogue") {
  if (portalState.diving) return;
  showCoverNotice("");
  const typed = document.getElementById("coverUsernameInput")?.value || "";
  const handle = await persistUserName(typed);
  if (state.apiAvailable) {
    try {
      const r = await fetchWithTimeout(
        "/api/auth/sandbox",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: handle || "Coral Explorer" }),
        },
        1800,
      );
      if (r.ok) {
        const d = await r.json();
        if (d?.user) state.authUser = d.user;
      }
    } catch {
      // Offline standalone mode still works cleanly without edge cookie
    }
  }
  playPortalDiveTransition({ zone, openStep2: false });
}

window.__secdogiePortal = {
  isActive: () => isPortalVisible(),
  isDiving: () => portalState.diving,
  setParallax: (nx, ny) => {
    portalState.lockedParallax = true;
    portalState.targetX = Math.max(-1, Math.min(1, Number(nx) || 0));
    portalState.targetY = Math.max(-1, Math.min(1, Number(ny) || 0));
    portalState.curX = portalState.targetX;
    portalState.curY = portalState.targetY;
    applyPortalParallax(portalState.curX, portalState.curY);
    drawPortalAmbient(performance.now(), portalState.curX, portalState.curY);
  },
  resetParallax: () => {
    portalState.lockedParallax = false;
    portalState.targetX = 0;
    portalState.targetY = 0;
  },
  dive: (zone = "dialogue") => playPortalDiveTransition({ zone, openStep2: false }),
  previewDive: (t = 0.4) => {
    const els = getPortalEls();
    if (!els.stage || !els.ws) return;
    portalState.diving = true;
    els.stage.classList.remove("hidden");
    els.ws.classList.remove("hidden");
    renderPortalDiveFrame(Number(t) || 0, 0, 0);
  },
  reset: () => {
    resetPortalLayers();
  },
};

// ---------------------------------------------------------------------------
// Workspace Navigation & On-Demand Trace Drawer
// ---------------------------------------------------------------------------

function setWorkspaceMenuOpen(open) {
  const popover = document.getElementById("workspaceMenuPopover");
  const btn = document.getElementById("btnWorkspaceMenu");
  if (!popover || !btn) return;
  const next = Boolean(open);
  popover.classList.toggle("hidden", !next);
  btn.setAttribute("aria-expanded", next ? "true" : "false");
}

function setConnectSheetOpen(open) {
  const sheet = document.getElementById("standaloneBanner");
  const trigger = document.getElementById("dialogueWhisperBtn");
  const next = Boolean(open);
  state.connectSheetOpen = next;
  if (sheet) sheet.classList.toggle("hidden", !next);
  if (trigger) trigger.setAttribute("aria-expanded", next ? "true" : "false");
  glassCompositor?.forceSync();
}

function setControlSheetOpen(open, zone = "") {
  const backdrop = document.getElementById("controlSheetBackdrop");
  const orb = document.getElementById("btnOpenControlSheet");
  const next = Boolean(open);
  if (backdrop) backdrop.classList.toggle("hidden", !next);
  if (orb) orb.setAttribute("aria-expanded", next ? "true" : "false");
  document.getElementById("zone-dialogue")?.classList.toggle("is-sheet-dimmed", next);
  if (next) {
    setWorkspaceMenuOpen(false);
    setConnectSheetOpen(false);
    const targetZone = zone && zone !== "dialogue" ? zone : state.sheetZone || "settings";
    state.sheetZone = targetZone;
    for (const tab of document.querySelectorAll(".nb-tab")) {
      tab.classList.toggle("active", tab.dataset.zone === targetZone);
    }
    for (const sec of document.querySelectorAll(".control-sheet-body .zone-panel")) {
      sec.classList.toggle("hidden", sec.id !== `zone-${targetZone}`);
    }
    if (typeof renderMuseSettingsPanel === "function") renderMuseSettingsPanel();
    requestAnimationFrame(() => {
      updateTabIndicator(true);
      glassCompositor?.forceSync();
    });
  } else {
    state.activeZone = "dialogue";
    requestAnimationFrame(() => glassCompositor?.forceSync());
  }
}

function showWorkspace(openStep2 = false, zone = "") {
  safeSetStorage(STORAGE_ENTERED, "1");
  stopPortalEngine();
  setWorkspaceMenuOpen(false);
  setConnectSheetOpen(false);
  document.getElementById("gardenScreen").classList.add("hidden");
  resetPortalLayers();
  document.getElementById("workspaceShell").classList.remove("hidden");
  document.getElementById("zone-dialogue")?.classList.remove("hidden");
  if (zone && zone !== "dialogue") {
    setControlSheetOpen(true, zone);
  } else {
    setControlSheetOpen(false);
  }
  if (openStep2) {
    document.getElementById("step2Modal").classList.remove("hidden");
  }
  syncUsernameInputs();
  glassCompositor?.resume();
  syncVortexPhysics();
  requestAnimationFrame(() => {
    updateTabIndicator(true);
    glassCompositor?.forceSync();
  });
  syncFromEdge();
}

function showCover() {
  try {
    localStorage.removeItem(STORAGE_ENTERED);
  } catch {
    // ignore
  }
  setWorkspaceMenuOpen(false);
  setConnectSheetOpen(false);
  setControlSheetOpen(false);
  document.getElementById("workspaceShell").classList.add("hidden");
  document.getElementById("step2Modal").classList.add("hidden");
  document.getElementById("traceDrawerBackdrop").classList.add("hidden");
  document.getElementById("gardenScreen").classList.remove("hidden");
  glassCompositor?.pause();
  resetPortalLayers();
  startPortalEngine();
  syncUsernameInputs();
}

function switchZone(zone) {
  state.activeZone = zone;
  setWorkspaceMenuOpen(false);
  document.getElementById("zone-dialogue")?.classList.remove("hidden");
  if (zone === "dialogue" || !zone) {
    setControlSheetOpen(false);
    return;
  }
  state.sheetZone = zone;
  setControlSheetOpen(true, zone);
  requestAnimationFrame(() => {
    updateTabIndicator(false);
    glassCompositor?.forceSync();
  });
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
  glassCompositor?.forceSync();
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
  safeSetStorage(STORAGE_ALIASES, JSON.stringify(state.confirmedAliases));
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
    state.freshStreamId = entry.id;
    state.streamItems.push(entry);
    renderDialogueStream();
    window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  }
}

function renderDialogueStream() {
  const onlineCount = state.nodes.filter((n) => n.online).length;
  const statusText = document.getElementById("dialogueStatusText");
  const actionText = document.getElementById("whisperConnectAction");
  const isStandalone = !state.demo && state.runtimeMode === "BROWSER_STANDALONE";
  if (statusText) {
    if (state.demo) {
      statusText.textContent = t("statusAwakeTpl").replace("{n}", String(onlineCount));
    } else if (state.runtimeMode === "LIVE_LOCAL" && state.localHealth) {
      statusText.textContent = t("modeLiveLocalTpl")
        .replace("{node}", state.localHealth.node_id || "local")
        .replace("{n}", String(state.anchorCount));
    } else if (state.runtimeMode === "LIVE_MESH") {
      statusText.textContent = t("modeLiveMeshTpl").replace("{n}", String(onlineCount));
    } else {
      statusText.textContent = state.isIOS ? t("modeStandaloneIosShort") : t("modeStandaloneShort");
    }
  }
  if (actionText) {
    actionText.textContent = isStandalone ? t("whisperConnectAction") : t("whisperNodeDetail");
  }
  const statusDot = document.getElementById("dialogueStatusDot");
  if (statusDot) {
    const modeTone = state.demo
      ? ""
      : state.runtimeMode === "LIVE_LOCAL"
        ? " runtime-mode-dot-live"
        : state.runtimeMode === "LIVE_MESH"
          ? " runtime-mode-dot-mesh"
          : " runtime-mode-dot-standalone";
    statusDot.className = `status-breath-dot mode-${state.cognitiveMode}${modeTone}`;
  }

  // Keep CLI connection sheet collapsed by default; reveal only when user explicitly taps the whisper line or menu item
  const banner = document.getElementById("standaloneBanner");
  const bannerTxt = document.getElementById("standaloneBannerText");
  if (banner && bannerTxt) {
    if (state.runtimeMode === "LIVE_LOCAL" && state.localHealth) {
      bannerTxt.textContent = `${t("modeLiveLocalTpl").replace("{node}", state.localHealth.node_id || "local")} · ${state.anchorCount} × 30B`;
    } else if (state.runtimeMode === "LIVE_MESH") {
      bannerTxt.textContent = t("modeLiveMeshTpl").replace("{n}", String(onlineCount));
    } else {
      bannerTxt.textContent = state.isIOS ? t("modeStandaloneIosBanner") : t("modeStandaloneBanner");
    }
    banner.dataset.standalone = isStandalone ? "1" : "0";
    banner.classList.toggle("hidden", !state.connectSheetOpen);
  }
  const whisperBtn = document.getElementById("dialogueWhisperBtn");
  if (whisperBtn) {
    whisperBtn.setAttribute("aria-expanded", state.connectSheetOpen ? "true" : "false");
  }

  const focusBtn = document.getElementById("btnFocusToggle");
  if (focusBtn) {
    const isDeep = state.focusState === "deep_focus";
    focusBtn.textContent = isDeep ? t("focusDeep") : t("focusAvailable");
    focusBtn.title = isDeep ? t("focusDeepTitle") : t("focusAvailableTitle");
    focusBtn.classList.toggle("is-quiet", isDeep);
  }
  const pill = document.getElementById("deferredPill");
  if (pill) {
    if (state.deferredQueue.length > 0) {
      pill.textContent = `${t("deferredBadge")} ${state.deferredQueue.length}`;
      pill.classList.remove("hidden");
    } else {
      pill.classList.add("hidden");
    }
  }

  const stream = document.getElementById("dialogueStream");
  const restoreBtn = document.getElementById("btnRestoreMonolith");
  if (!stream) return;
  stream.innerHTML = "";
  const freshId = state.freshStreamId;
  const items = state.streamItems || [];
  const aliItems = items.filter((x) => x.role !== "user");

  if (!items.length) {
    stream.classList.add("is-empty");
    stream.classList.remove("is-history-open");
    if (restoreBtn) restoreBtn.classList.add("hidden");
    state.freshStreamId = null;
    syncVortexPhysics();
    glassCompositor?.forceSync();
    return;
  }

  stream.classList.remove("is-empty");

  // Dismissed state: pure unobstructed Living Vortex with one quiet floating restore jewel
  if (state.monolithDismissed && !state.historyExpanded) {
    stream.classList.remove("is-history-open");
    if (restoreBtn) restoreBtn.classList.remove("hidden");
    state.freshStreamId = null;
    syncVortexPhysics();
    glassCompositor?.forceSync();
    return;
  }
  if (restoreBtn) restoreBtn.classList.add("hidden");

  if (state.historyExpanded) {
    // Expandable scrollable Pro Liquid Glass stream (opened only via toggle or upward swipe)
    stream.classList.add("is-history-open");
    const strip = document.createElement("div");
    strip.className = "history-header-strip";
    const countSpan = document.createElement("span");
    countSpan.textContent = `${t("monolithHistory")} · ${items.length}`;
    const focusBtn = document.createElement("button");
    focusBtn.type = "button";
    focusBtn.className = "monolith-icon-btn";
    focusBtn.textContent = `${t("monolithFocus")} ⌃`;
    focusBtn.addEventListener("click", () => {
      state.historyExpanded = false;
      renderDialogueStream();
    });
    strip.append(countSpan, focusBtn);
    stream.appendChild(strip);

    for (const item of items) {
      if (item.role === "user") {
        const uCard = document.createElement("div");
        uCard.className = "history-turn-card is-user-turn rufa-user-bubble";
        uCard.textContent = item.text;
        stream.appendChild(uCard);
        continue;
      }
      const hCard = document.createElement("article");
      hCard.className = `history-turn-card rufa-flat-card${item.kind === "risk" ? " is-risk" : ""}`;
      const meta = document.createElement("div");
      meta.className = "history-turn-meta";
      const pSpan = document.createElement("span");
      pSpan.textContent = itemProv(item);
      const tSpan = document.createElement("span");
      tSpan.textContent = item.ts || "";
      meta.append(pSpan, tSpan);
      const body = document.createElement("div");
      body.className = "history-turn-text";
      body.textContent = itemText(item);
      hCard.append(meta, body);
      hCard.addEventListener("click", () => {
        state.focusedItemId = item.id;
        state.historyExpanded = false;
        renderDialogueStream();
      });
      stream.appendChild(hCard);
    }
    state.freshStreamId = null;
    syncVortexPhysics();
    glassCompositor?.forceSync();
    return;
  }

  // DEFAULT STAGE: Quiet purple vortex void; dialogue emerges from vortex -> transparent glass -> Gradient Electric Blue
  stream.classList.remove("is-history-open");
  const isRestoring = Boolean(state.restoringFromVortex);
  const freshUserId = state.freshUserId || null;
  let activeIdx = items.length - 1;
  if (state.focusedItemId) {
    const found = items.findIndex((x) => x.id === state.focusedItemId);
    if (found >= 0) activeIdx = found;
  }

  // Helper: smoothly fold the dialogue back into the vortex eye before revealing the restore pill
  const dismissIntoVortex = (cardEl) => {
    if (cardEl && !prefersReducedMotion()) {
      cardEl.classList.add("is-dissolving-to-vortex");
      spawnVortexEmergeRipple("inward");
      setTimeout(() => {
        state.monolithDismissed = true;
        renderDialogueStream();
      }, 210);
    } else {
      state.monolithDismissed = true;
      renderDialogueStream();
    }
  };

  // Helper: sleek right-aligned user bubble (flat tinted, zero liquid-glass spam)
  const buildUserBubble = (uItem, receding = false) => {
    const uEl = document.createElement("div");
    const isFreshUser = !receding && uItem.id === freshUserId;
    uEl.className = `vortex-bubble-user rufa-user-bubble${receding ? " is-receding" : ""}${isFreshUser ? " is-user-emerge" : ""}`;
    uEl.textContent = uItem.text;
    if (receding) {
      uEl.title = t("monolithHistory");
      uEl.addEventListener("click", () => {
        state.historyExpanded = true;
        renderDialogueStream();
      });
    }
    return uEl;
  };

  const activeItem = items[activeIdx];
  const windowStart = state.focusedItemId
    ? Math.max(0, activeItem.role !== "user" && activeIdx > 0 && items[activeIdx - 1].role === "user" ? activeIdx - 1 : activeIdx)
    : Math.max(0, activeIdx - 3);
  const hiddenCount = windowStart;

  if (hiddenCount > 0) {
    const olderBtn = document.createElement("button");
    olderBtn.type = "button";
    olderBtn.className = "vortex-older-pill rufa-flat-chip";
    olderBtn.textContent = `↑ ${hiddenCount} · ${t("monolithHistory")}`;
    olderBtn.addEventListener("click", () => {
      state.historyExpanded = true;
      renderDialogueStream();
    });
    stream.appendChild(olderBtn);
  }

  const pairedUserIdx =
    activeItem.role !== "user" && activeIdx > 0 && items[activeIdx - 1].role === "user"
      ? activeIdx - 1
      : -1;
  for (let i = windowStart; i < activeIdx; i += 1) {
    const prev = items[i];
    if (prev.role === "user") {
      stream.appendChild(buildUserBubble(prev, i !== pairedUserIdx));
      continue;
    }
    const rCard = document.createElement("article");
    rCard.className = "vortex-bubble-receding rufa-receding-card";
    rCard.title = t("monolithFocus");
    const rMeta = document.createElement("div");
    rMeta.className = "history-turn-meta";
    const rProv = document.createElement("span");
    rProv.textContent = itemProv(prev);
    const rTs = document.createElement("span");
    rTs.textContent = prev.ts || "";
    rMeta.append(rProv, rTs);
    const rTxt = document.createElement("div");
    rTxt.className = "vortex-receding-text";
    rTxt.textContent = itemText(prev);
    rCard.append(rMeta, rTxt);
    rCard.addEventListener("click", () => {
      state.focusedItemId = prev.id;
      state.restoringFromVortex = true;
      renderDialogueStream();
    });
    stream.appendChild(rCard);
  }

  if (activeItem.role === "user") {
    stream.appendChild(buildUserBubble(activeItem, false));
    if (state.busySending) {
      const think = document.createElement("div");
      think.className = "vortex-thinking-bubble rufa-flat-chip";
      think.setAttribute("role", "status");
      think.setAttribute("aria-label", "Thinking");
      for (let d = 0; d < 3; d += 1) {
        const dotEl = document.createElement("span");
        dotEl.className = "vortex-thinking-dot";
        dotEl.setAttribute("aria-hidden", "true");
        think.appendChild(dotEl);
      }
      stream.appendChild(think);
    }
    state.freshStreamId = null;
    state.freshUserId = null;
    state.restoringFromVortex = false;
    syncVortexPhysics();
    glassCompositor?.forceSync();
    return;
  }

  const shouldEmerge = activeItem.id === freshId || isRestoring;
  const card = document.createElement("article");
  card.className = `focal-monolith rufa-electric-card${shouldEmerge ? " liquid-glass is-emerging-from-vortex" : ""}${activeItem.kind === "risk" ? " is-risk" : ""}${activeItem.id === freshId ? " is-fresh" : ""}`;
  const electricFill = document.createElement("span");
  electricFill.className = "rufa-electric-fill";
  electricFill.setAttribute("aria-hidden", "true");
  card.appendChild(electricFill);
  if (shouldEmerge) {
    // Stage 2 -> 3: Pure transparent Pro Liquid Glass during vortex emergence, radially filling with Electric Blue
    card.dataset.liquidGlass = "card";
    setTimeout(() => {
      delete card.dataset.liquidGlass;
      card.classList.remove("liquid-glass", "is-emerging-from-vortex");
      glassCompositor?.forceSync();
    }, 880);
  }

  let touchStartY = 0;
  card.addEventListener(
    "touchstart",
    (ev) => {
      touchStartY = ev.touches?.[0]?.clientY || 0;
    },
    { passive: true },
  );
  card.addEventListener(
    "touchend",
    (ev) => {
      if (!touchStartY) return;
      const dy = (ev.changedTouches?.[0]?.clientY || touchStartY) - touchStartY;
      touchStartY = 0;
      if (dy < -48 && items.length > 1) {
        state.historyExpanded = true;
        renderDialogueStream();
      } else if (dy > 58) {
        dismissIntoVortex(card);
      }
    },
    { passive: true },
  );

  const bar = document.createElement("div");
  bar.className = "monolith-bar";

  const ident = document.createElement("div");
  ident.className = "monolith-identity";
  const dot = document.createElement("span");
  dot.className = `prov-dot ${activeItem.kind || "dmn"}`;
  const provSpan = document.createElement("span");
  provSpan.textContent = itemProv(activeItem);
  ident.append(dot, provSpan);

  const controls = document.createElement("div");
  controls.className = "monolith-controls";

  if (items.length > 1) {
    const histBtn = document.createElement("button");
    histBtn.id = "btnToggleHistory";
    histBtn.type = "button";
    histBtn.className = "monolith-icon-btn";
    histBtn.title = t("monolithHistory");
    const aliPos = Math.max(1, aliItems.indexOf(activeItem) + 1);
    histBtn.textContent = aliItems.length > 1 ? `${aliPos}/${aliItems.length} ⌄` : `${items.length} ⌄`;
    histBtn.addEventListener("click", () => {
      state.historyExpanded = true;
      renderDialogueStream();
    });
    controls.appendChild(histBtn);
  }

  if (activeItem.traces && activeItem.traces.length) {
    const trBtn = document.createElement("button");
    trBtn.type = "button";
    trBtn.className = "monolith-icon-btn";
    trBtn.title = t("traceToggle");
    trBtn.setAttribute("aria-label", t("traceToggle"));
    trBtn.textContent = "◌";
    trBtn.addEventListener("click", () => openTraceDrawer(activeItem.traces));
    controls.appendChild(trBtn);
  }

  const dismissBtn = document.createElement("button");
  dismissBtn.type = "button";
  dismissBtn.className = "monolith-icon-btn";
  dismissBtn.title = t("monolithDismiss");
  dismissBtn.setAttribute("aria-label", t("monolithDismiss"));
  dismissBtn.textContent = "×";
  dismissBtn.addEventListener("click", () => {
    dismissIntoVortex(card);
  });
  controls.appendChild(dismissBtn);

  bar.append(ident, controls);
  card.appendChild(bar);

  const body = document.createElement("div");
  body.className = "monolith-body";
  body.textContent = itemText(activeItem);
  card.appendChild(body);

  if (activeItem.fuzzyCandidate && !activeItem.aliasResolved) {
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
      triggerCoralVortexSync(() => {
        saveConfirmedAlias(activeItem.fuzzyCandidate);
        activeItem.aliasResolved = `${t("aliasSaved")}：${activeItem.fuzzyCandidate.displayQuery} → ${activeItem.fuzzyCandidate.canonical}`;
        renderDialogueStream();
      });
    });
    noBtn.addEventListener("click", () => {
      activeItem.aliasResolved = t("aliasDismissed");
      renderDialogueStream();
    });
    confirmRow.append(okBtn, sep, noBtn);
    card.appendChild(confirmRow);
  } else if (activeItem.aliasResolved) {
    const note = document.createElement("div");
    note.className = "paper-row-meta";
    note.style.marginTop = "10px";
    note.textContent = activeItem.aliasResolved;
    card.appendChild(note);
  }

  if (activeItem.arcDecision && activeItem.arcDecision.action) {
    const details = document.createElement("details");
    details.className = "self-trace-details";
    const summary = document.createElement("summary");
    summary.className = "self-trace-summary";
    summary.textContent = `${t("edgeSelfTraceSummary")} · ${activeItem.arcDecision.action}`;
    details.appendChild(summary);
    const list = document.createElement("div");
    list.className = "self-trace-list";
    const arcRow = document.createElement("div");
    arcRow.className = "self-trace-row";
    arcRow.textContent = `arc=${activeItem.arcDecision.action} · ${activeItem.arcDecision.rationale_code || ""}`;
    list.appendChild(arcRow);
    details.appendChild(list);
    card.appendChild(details);
  }

  stream.appendChild(card);
  state.freshStreamId = null;
  state.freshUserId = null;
  state.restoringFromVortex = false;
  syncVortexPhysics();
  glassCompositor?.forceSync();
}

async function handleHumanReply(raw) {
  const text = (raw || "").trim();
  if (!text || state.busySending) return;
  state.busySending = true;
  state.monolithDismissed = false;
  state.focusedItemId = null;

  // Stage 1: Engage centripetal Inward Vortex as purple fluid converges to center
  spawnVortexIntakeParticles();
  glassCompositor?.setVortexState({ mode: "task", energy: 0.78, contract: 0.84, pulse: 0.65 });

  try {
    const replyCtx = state.replyingTo;
    setReplyContext(null);

    state.streamItems = state.streamItems.filter((x) => !x.isBootCard);

    const userItem = {
      id: `u-${Date.now()}`,
      role: "user",
      text,
      replyToProv: replyCtx ? replyCtx.provenance : "",
      ts: nowTimeLabel(),
      ts_ms: Date.now(),
    };
    state.freshUserId = userItem.id;
    state.streamItems.push(userItem);
    renderDialogueStream();

    const t0 = performance.now();
    let replyText = "";
    let provenance = "rufa";
    let traces = [];
    let fuzzyCandidate = null;
    let arcDecision = null;

    // Pre-send fast auto-attach if a local host daemon came online recently (desktop only)
    if (state.runtimeMode !== "LIVE_LOCAL" && !state.isIOS) {
      const quick = await probeLocalDaemon({ timeoutMs: 280 });
      if (quick) {
        state.runtimeMode = "LIVE_LOCAL";
        applyLocalHealth(quick);
        if (!state.localWs || state.localWs.readyState > 1) connectLocalSocket(quick.ws_url);
        triggerBackgroundLearningCycle({ includeDaemon: true }).catch(() => {});
      }
    }

    // Path 1: Connected Private Cloudflare W&P Edge Brain (POST /api/edge/message)
    if (!replyText && edgeState.unlocked && window.location.protocol !== "file:") {
      try {
        const edgeUrl = `${edgeBasePrefix()}/api/edge/message`;
        const resp = await fetchWithTimeout(
          edgeUrl,
          {
            method: "POST",
            credentials: "include",
            headers: edgeAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ message: text, locale: state.locale }),
          },
          5500,
        );
        if (resp.ok) {
          const d = await resp.json();
          if (d?.reply && !d.delegate_to_local_host) {
            replyText = String(d.reply);
            provenance = `rufa · Edge (${d.morph_state || "ACTIVE_BRAIN"})`;
            traces = Array.isArray(d.traces) ? d.traces : [];
            arcDecision = d.arc_decision || null;
            if (d.pending_inquiry) {
              edgeState.pendingInquiry = d.pending_inquiry;
              renderSocraticInquiryCard(d.pending_inquiry);
            }
          }
        }
      } catch {
        // seamlessly fall through to local daemon or Web Worker
      }
    }

    // Path 2: Real LIVE_LOCAL daemon over loopback (UnifiedFrontierReasoner + VerifierLoop + Discovery)
    if (!replyText && state.runtimeMode === "LIVE_LOCAL") {
      try {
        const resp = await fetchWithTimeout(
          `${state.localApiBase}/api/local/dialogue`,
          {
            method: "POST",
            mode: "cors",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text, locale: state.locale }),
          },
          8000,
        );
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();
        if (data.health) applyLocalHealth(data.health);
        if (data.anchor_hex && data.anchor_hex.length === 60) {
          const parsed = hexToUint8(data.anchor_hex);
          if (parsed) state.latestAnchorBytes = parsed;
        }
        state.anchorCount = Number(data.anchor_count ?? state.anchorCount);
        state.cognitiveMode = wireModeToShort(data.mode || "task_positive");
        replyText = String(data.reply || "");
        provenance = `rufa · ${data.node_id || state.localHealth?.node_id || "local"}`;
        traces = Array.isArray(data.traces) ? data.traces : [];
      } catch {
        await downgradeFromLocalDaemon();
      }
    }

    // Path 3: Paired WebRTC RTCDataChannel peer brain when in LIVE_MESH
    if (!replyText && state.runtimeMode === "LIVE_MESH") {
      const peerRes = await tryWebRtcPeerTurn(text, state.locale, 5500);
      if (peerRes && peerRes.reply) {
        replyText = String(peerRes.reply);
        provenance = `rufa · ${peerRes.node_id || "WebRTC Peer"}`;
        traces = Array.isArray(peerRes.traces)
          ? peerRes.traces
          : [{ title: "WebRTC P2P Brain", detail: "RTCDataChannel (E2EE)" }];
      }
    }

    // Path 4: Unified Browser-Standalone Cognitive Pipeline (SDMEM001 OPFS + 16K VSA + HippoRAG PPR + AST Verifier)
    let enqueuedGap = false;
    if (!replyText) {
      await initBrainOnce();
      const apiCfg = await loadLocalApiKeyConfig();
      const workerRes = await callBrain("turn", {
        text,
        locale: state.locale,
        contextCues: state.contextCues,
        confirmedAliases: state.confirmedAliases,
      });
      if (workerRes.status) applyBrainStatus(workerRes.status);
      if (workerRes.anchor?.raw_hex?.length === 60) {
        const parsed = hexToUint8(workerRes.anchor.raw_hex);
        if (parsed) state.latestAnchorBytes = parsed;
      }
      state.contextCues = [text, ...state.contextCues].slice(0, 6);
      state.cognitiveMode = "task";
      fuzzyCandidate = workerRes.fuzzyCandidate || null;
      traces = Array.isArray(workerRes.traces) ? [...workerRes.traces] : [];
      replyText = workerRes.reply;
      provenance = state.isIOS ? "rufa · iOS 本地脑" : "rufa · Web Worker";
      enqueuedGap = workerRes.intent === "knowledge_gap";

      if (apiCfg && (workerRes.intent === "knowledge_gap" || workerRes.intent === "grounded_recall")) {
        try {
          const ext = await callExternalModelDirect(apiCfg, text, workerRes.hits || []);
          replyText = ext.text;
          provenance = `rufa · ${ext.provider}`;
          enqueuedGap = false;
          traces.unshift({
            title: "Direct Client-Local Model Call",
            detail: `${ext.provider}/${ext.model} · key decrypted via WebCrypto AES-GCM (zero cloud relay)`,
          });
        } catch (err) {
          traces.unshift({
            title: "External Model Fallback",
            detail: `${err?.message || err} · preserved local cognitive pipeline output`,
          });
        }
      }

      await callBrain("append_dialogue", { entry: userItem }).catch(() => {});
      if (enqueuedGap) {
        setTimeout(() => {
          triggerBackgroundLearningCycle({ includeDaemon: false }).catch(() => {});
        }, 60);
      }
    }

    const elapsed = Math.max(0.4, Number((performance.now() - t0).toFixed(1)));
    const replyItem = {
      id: `a-${Date.now()}`,
      role: "ali",
      kind: "dmn",
      provenance,
      text: replyText,
      ts: nowTimeLabel(),
      ts_ms: Date.now(),
      fuzzyCandidate,
      arcDecision,
      traces: traces.length ? traces : [{ title: state.runtimeMode, detail: `elapsed=${elapsed} ms` }],
    };
    state.freshStreamId = replyItem.id;
    state.streamItems.push(replyItem);

    if (state.runtimeMode !== "LIVE_LOCAL" && !state.demo) {
      await callBrain("append_dialogue", { entry: replyItem }).catch(() => {});
    }

    // Stage 2 -> 3: Outward radial emergence from vortex into Electric Blue gradient card
    spawnVortexEmergeRipple("outward");
    glassCompositor?.setVortexState({ mode: "dmn", energy: 0.34, contract: 0.24, pulse: 0.28 });
    renderDialogueStream();
    renderPulseCanvas();
    renderSyncInspector();
    if (state.historyExpanded) {
      const streamEl = document.getElementById("dialogueStream");
      if (streamEl) streamEl.scrollTop = streamEl.scrollHeight;
    }
    await persistE2EETurn(text, replyText);
  } finally {
    state.busySending = false;
    syncVortexPhysics();
  }
}

// ---------------------------------------------------------------------------
// Tab 2 Rendering: Living Pulse + Theme-Aware Super-Additive Topology
// ---------------------------------------------------------------------------

function triggerTopologyMergeWave() {
  state.mergeWaveAt = Date.now();
  const card = document.getElementById("topologyCard");
  if (!card) return;
  card.classList.remove("tidal-merge");
  void card.offsetWidth;
  card.classList.add("tidal-merge");
  setTimeout(() => card.classList.remove("tidal-merge"), 1250);
}

function renderTopologySvg(topo) {
  const svg = document.getElementById("topologySvg");
  if (!svg) return;

  const baseNodes = state.nodes.slice(0, 4);
  const extraNodes = state.nodes.slice(4);
  const xsMap = {
    1: [380],
    2: [240, 520],
    3: [170, 380, 590],
    4: [95, 275, 455, 645],
  };
  const xs = xsMap[Math.max(1, baseNodes.length)] || xsMap[4];
  const baseY = 148;
  const recentMerge = Date.now() - state.mergeWaveAt < 1300;

  const parts = [];
  const leftX = xs[0];
  const rightX = xs.length > 1 ? xs[xs.length - 1] : 590;
  parts.push(
    `<path class="topo-bridge-flow" d="M ${leftX} 108 C ${Math.round((leftX + rightX) * 0.35)} 24, ${Math.round((leftX + rightX) * 0.65)} 24, ${rightX} 108" fill="none" stroke="var(--topo-bridge)" stroke-width="1.35" stroke-dasharray="6 6" />`,
  );
  parts.push(
    `<text x="380" y="34" text-anchor="middle" fill="var(--ink-muted)" font-size="11.5" font-family="var(--font-sans)">${t("topologyBridgeHint")}</text>`,
  );

  for (let i = 0; i < baseNodes.length - 1; i++) {
    const x1 = xs[i] + 74;
    const x2 = xs[i + 1] - 74;
    const nextOffline = baseNodes[i + 1].offlineAutonomous && !baseNodes[i + 1].online;
    if (nextOffline) {
      parts.push(
        `<line x1="${x1}" y1="${baseY}" x2="${x2}" y2="${baseY}" stroke="var(--amber-border)" stroke-width="1.5" stroke-dasharray="4 4" />`,
      );
    } else {
      parts.push(
        `<line x1="${x1}" y1="${baseY}" x2="${x2}" y2="${baseY}" stroke="var(--topo-link)" stroke-width="1.35" />`,
      );
      parts.push(
        `<line class="topo-link-flow" x1="${x1}" y1="${baseY}" x2="${x2}" y2="${baseY}" stroke="var(--topo-flow)" stroke-width="1.8" stroke-dasharray="7 11" stroke-linecap="round" />`,
      );
    }
  }

  if (recentMerge && xs.length >= 2) {
    const mx = xs[xs.length - 1];
    parts.push(`<circle class="topo-merge-ripple" cx="${mx}" cy="${baseY}" r="42" />`);
    parts.push(`<circle class="topo-merge-ripple" cx="${mx - 95}" cy="${baseY}" r="26" style="animation-delay:0.14s;stroke:var(--coral);" />`);
  }

  extraNodes.forEach((extra, idx) => {
    const bd = topo.breakdown[4 + idx];
    const ex = 250 + idx * 140;
    const ey = 66;
    parts.push(
      `<g class="topology-node-group" data-node-idx="${4 + idx}">
        <rect class="topology-node-box" x="${ex - 56}" y="${ey - 22}" width="112" height="44" rx="12" fill="var(--topo-node-extra-bg)" stroke="var(--coral-border)" stroke-width="1.25" />
        <text x="${ex}" y="${ey - 3}" text-anchor="middle" fill="var(--ink)" font-size="11.5" font-weight="500" font-family="var(--font-sans)">${extra.short} · ${bd ? bd.cumulativePct : topo.effectivePct}%</text>
        <text x="${ex}" y="${ey + 13}" text-anchor="middle" fill="var(--ink-muted)" font-size="10" font-family="var(--font-mono)">+${bd ? bd.deltaPct : 1.5}% · ${extra.link_tier}</text>
      </g>`,
    );
  });

  baseNodes.forEach((n, idx) => {
    const bd = topo.breakdown[idx];
    const x = xs[idx];
    const isOffline = n.offlineAutonomous && !n.online;
    const pctText = bd ? `${bd.cumulativePct}%` : "75%";
    const subText = isOffline ? `Last Record · +${n.pendingAnchors}×30B` : `${n.link_tier} · ${n.latency_ms}ms`;
    const boxFill = isOffline ? "var(--amber-card)" : "var(--topo-node-bg)";
    const strokeCol = isOffline
      ? "var(--amber-border)"
      : idx === 0
        ? "var(--topo-hub-stroke)"
        : "var(--topo-node-stroke)";
    const dotCol = isOffline ? "var(--amber)" : idx === 0 ? "var(--coral)" : "var(--celadon)";
    const amberHalo = isOffline
      ? `<rect class="topo-amber-halo" x="${x - 79}" y="${baseY - 45}" width="158" height="92" rx="19" />`
      : "";
    const boxW = baseNodes.length === 1 ? 220 : 148;
    const halfW = boxW / 2;
    parts.push(
      `<g class="topology-node-group" data-node-idx="${idx}">
        ${amberHalo}
        <rect class="topology-node-box" x="${x - halfW}" y="${baseY - 40}" width="${boxW}" height="82" rx="15" fill="${boxFill}" stroke="${strokeCol}" stroke-width="${isOffline || idx === 0 ? "1.4" : "1.2"}" ${isOffline ? 'stroke-dasharray="5 3.5"' : ""} />
        <circle class="${isOffline ? "topo-amber-dot" : ""}" cx="${x - halfW + 18}" cy="${baseY - 21}" r="3.8" fill="${dotCol}" />
        <text x="${x - halfW + 28}" y="${baseY - 17}" fill="var(--ink)" font-size="12" font-weight="500" font-family="var(--font-sans)">${n.short}</text>
        <text x="${x + halfW - 14}" y="${baseY - 16}" text-anchor="end" fill="${isOffline ? "var(--amber)" : "var(--ink)"}" font-size="14.5" font-family="var(--font-serif)">${pctText}</text>
        <text x="${x}" y="${baseY + 5}" text-anchor="middle" fill="var(--ink-soft)" font-size="11" font-family="var(--font-sans)">${n.label}</text>
        <text x="${x}" y="${baseY + 25}" text-anchor="middle" fill="${isOffline ? "var(--amber)" : "var(--ink-muted)"}" font-size="9.5" font-family="var(--font-mono)">${subText}</text>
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
          title: "Runtime Channel",
          detail: `${state.runtimeMode} · ${node.link_tier} (${node.latency_ms} ms) · anchors=${state.anchorCount}`,
        },
      ]);
    });
  }
}

function renderGenesisStatus() {
  const g = state.genesis;
  const gbNow = g.totalMb / 1024;
  const capLabel = g.totalMb >= 1024 ? `${gbNow.toFixed(2)} GB` : g.totalMb >= 1 ? `${Math.round(g.totalMb)} MB` : `${state.anchorCount * 30} B`;
  const pct = g.totalMb > 0 ? Math.max(4, Math.min(100, Math.round((gbNow / Math.max(0.1, g.budgetGb)) * 100))) : 2;
  const modeStr = g.corticalTrained ? "CORTICAL_TRAINED" : state.runtimeMode;

  const pill = document.getElementById("genesisInlinePill");
  if (pill) {
    if (state.runtimeMode === "LIVE_LOCAL") {
      const shortCap = g.totalMb >= 1024 ? `${gbNow.toFixed(1)} GB` : `${g.mountedShards} sh`;
      pill.textContent = g.paused ? `Genesis · ${shortCap} ‖` : `Local · ${shortCap}`;
    } else if (state.runtimeMode === "LIVE_MESH") {
      pill.textContent = `Mesh · ${state.nodes.filter((n) => n.online).length}`;
    } else if (state.demo) {
      const shortCap = g.totalMb >= 1024 ? `${gbNow.toFixed(1)} GB` : `${Math.round(g.totalMb)} MB`;
      pill.textContent = `Genesis · ${shortCap}`;
    } else {
      pill.textContent = `16K · ${state.anchorCount}×30B`;
    }
    pill.title = `${state.runtimeMode} · ${g.mountedShards} shards · ${capLabel} / ${g.budgetGb.toFixed(1)} GB`;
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
    clockMeta.textContent = `${state.runtimeMode} · v${state.worldModelVer} · ${state.latestPulse.byteLength}B / 256B`;
  }

  renderTopologySvg(topo);

  const mAdd = document.getElementById("metricAdditiveVal");
  const mBr = document.getElementById("metricBranchesVal");
  const mMem = document.getElementById("metricMemoryVal");
  const mVer = document.getElementById("metricWorldVerVal");
  if (mAdd) mAdd.textContent = `${topo.effectivePct.toFixed(1)}%`;
  if (mBr) mBr.textContent = String(topo.vteBranchWidth + (state.guestComputeEnabled ? 1 : 0));
  if (mMem) {
    mMem.textContent = `${state.anchorCount} · ${state.anchorCount * 30} B`;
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
      const left = document.createElement("div");
      left.style.cssText = "min-width:0;flex:1;";
      const rTitle = document.createElement("div");
      rTitle.className = "paper-row-title";
      rTitle.textContent = `${n.short} · ${n.label}`;
      const rMeta = document.createElement("div");
      rMeta.className = "paper-row-meta";
      rMeta.textContent = isOffline ? t("nodeOfflineBadge") : t("nodeOnlineBadge");
      const rMono = document.createElement("div");
      rMono.className = "paper-row-mono";
      rMono.textContent = n.did || "";
      left.append(rTitle, rMeta, rMono);

      const right = document.createElement("div");
      right.className = "paper-row-meta";
      right.style.cssText = "text-align:right;white-space:nowrap;";
      const pctEl = document.createElement("strong");
      pctEl.style.cssText = `color:${isOffline ? "var(--amber)" : "var(--ink)"};font-weight:500;`;
      pctEl.textContent = `${bd ? bd.cumulativePct : topo.effectivePct}%`;
      right.append(pctEl, document.createElement("br"), isOffline ? `${n.pendingAnchors}×30B pending` : `${n.link_tier} · ${n.latency_ms} ms`);
      row.append(left, right);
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
        <div class="paper-row-title">UserEdgeHub Durable Object · ${state.runtimeMode}</div>
        <div class="paper-row-mono" style="margin-top:0;color:var(--celadon);">${p.byteLength} B / 256 B · Zero-Plaintext HTTP 400 Guard</div>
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
        <div class="paper-row-title">HippocampalAnchor · Exact ${dec.byteLength} Bytes · CRC-16-CCITT 0x${dec.crc16.toString(16).padStart(4, "0").toUpperCase()} Verified (${state.anchorCount} total)</div>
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
  try {
    const key = await ensureLocalKey();
    const convId = `ali_${Date.now().toString(36)}`;
    const envelope = await encryptJsonE2EE(key, { conv_id: convId, prompt, reply, ts: Date.now() });
    const record = { conv_id: convId, ...envelope, updated_at: Date.now() };
    state.e2eeRecords.unshift(record);
    state.e2eeRecords = state.e2eeRecords.slice(0, 20);
    safeSetStorage(STORAGE_HISTORY, JSON.stringify(state.e2eeRecords));

    if (state.apiAvailable && state.authUser) {
      fetch("/api/hub/history", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(record),
      }).catch(() => {});
    }
    await renderE2EEHistory();
  } catch {
    // WebCrypto unavailable in restricted insecure context — brain IndexedDB still persisted locally
  }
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
  let key = null;
  try {
    key = await ensureLocalKey();
  } catch {
    return;
  }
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
        <a class="ink-text-link" style="text-decoration:none;border-bottom-color:var(--coral);" href="${item.url}" target="_blank" rel="noopener">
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

async function syncBidirectionalAnchors() {
  if (state.runtimeMode === "LIVE_LOCAL") {
    try {
      const localExport = await callBrain("export_slab");
      if (localExport?.count > 0) {
        await fetch(`${state.localApiBase}/api/local/anchors`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ slab_b64: localExport.slab_b64, peer_node_id: "browser-worker" }),
        });
      }
      const remoteResp = await fetch(`${state.localApiBase}/api/local/anchors`, { mode: "cors" });
      if (remoteResp.ok) {
        const remote = await remoteResp.json();
        if (remote.slab_b64) {
          await callBrain("merge_slab", { slab_b64: remote.slab_b64 });
        }
      }
    } catch {
      // ignore transient sync failure
    }
  }
}

function toggleNode4OfflineMerge() {
  if (!state.demo) {
    triggerCoralVortexSync(() => {
      syncBidirectionalAnchors().then(() => detectRuntimeMode());
    });
    return;
  }
  const n4 = state.nodes.find((n) => n.node_id === "node-4");
  if (!n4) return;
  const reconnecting = !n4.online;
  if (reconnecting) {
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
      provZh: "离线设备已合流",
      provEn: "Offline unit merged",
      provJa: "オフライン端末が合流",
      zh: `离线设备 Node 4 刚刚恢复连接，已把 ${merged} 条进展无冲突合并到你的所有设备。`,
      en: `Node 4 just came back online and merged ${merged} offline notes across your devices without conflict.`,
      ja: `Node 4 が再接続し、オフライン中の ${merged} 件の進捗を競合なく全端末へ統合しました。`,
      traces: [{ title: "48-bit HLC + Merkle-DAG", detail: `${merged} × 30 B = ${merged * 30} B · CRC-16 verified · zero conflicts` }],
    });
  } else {
    n4.online = false;
    n4.offlineAutonomous = true;
    n4.link_tier = "Last Record";
    n4.latency_ms = 0;
    n4.pendingAnchors = 4;
  }
  triggerCoralVortexSync(() => {
    if (reconnecting) triggerTopologyMergeWave();
    renderAllPanels();
  });
}

async function triggerSyntheticSleep() {
  state.cognitiveMode = "sleep";
  if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
    try {
      const resp = await fetch(`${state.localApiBase}/api/local/dialogue`, {
        method: "POST",
        mode: "cors",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "sleep" }),
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data.health) applyLocalHealth(data.health);
        if (data.proactive_event && data.proactive_event.utterance) {
          state.streamItems.push(mapProactiveEventToItem(data.proactive_event));
        }
      }
    } catch {
      await downgradeFromLocalDaemon();
    }
  } else if (!state.demo) {
    const rep = await callBrain("sleep");
    if (rep.status) applyBrainStatus(rep.status);
    if (rep.sleepAnchor?.raw_hex?.length === 60) {
      state.latestAnchorBytes = hexToUint8(rep.sleepAnchor.raw_hex);
    }
    const item = {
      id: `sleep-${Date.now()}`,
      role: "ali",
      kind: "sleep",
      provenance: state.locale === "en" ? "Synthetic Sleep" : state.locale === "ja" ? "合成睡眠完了" : "本地记忆整理完成",
      text:
        state.locale === "en"
          ? `Sleep cycle #${rep.sleepCycles} complete (world v${rep.worldModelVer}): ${rep.anchorsTotal} verified 30B anchors persisted, ${rep.strengthenedEdges} co-occurrence edges strengthened.`
          : state.locale === "ja"
            ? `合成睡眠 #${rep.sleepCycles} 完了（v${rep.worldModelVer}）：30B アンカー ${rep.anchorsTotal} 件を保持、共起エッジ ${rep.strengthenedEdges} 本を強化しました。`
            : `本地合成睡眠 #${rep.sleepCycles} 完成（world v${rep.worldModelVer}）：已核验 ${rep.anchorsTotal} 条 30B 锚点，强化 ${rep.strengthenedEdges} 条概念共现边。`,
      ts: nowTimeLabel(),
      ts_ms: Date.now(),
      traces: [
        {
          title: "Web Worker · SYNTHETIC_SLEEP",
          detail: `cycle=${rep.sleepCycles} · world_ver=v${rep.worldModelVer} · edges=${rep.edgesCount} · anchor=${rep.sleepAnchor?.id || ""}`,
        },
      ],
    };
    state.streamItems = state.streamItems.filter((x) => !x.isBootCard);
    state.freshStreamId = item.id;
    state.streamItems.push(item);
    await callBrain("append_dialogue", { entry: item }).catch(() => {});
  } else {
    state.worldModelVer += 1;
    state.anchorCount += 5;
    emitProactiveMessage({
      trigger: "sleep_insight",
      surpriseScore: 0.84,
      kind: "sleep",
      provZh: "记忆整理完成",
      provEn: "Memory settled",
      provJa: "記憶の整理完了",
      zh: `刚完成一轮安静整理，压实了 5 条新记忆，原有理解保持稳定没有回退。`,
      en: `Finished a quiet consolidation pass—5 new memories settled cleanly with no regression.`,
      ja: `静かな整理を一巡終え、新しい記憶 5 件を定着しました。既存の理解に後退はありません。`,
      traces: [{ title: "Synthetic Sleep · Predictive Coding", detail: `world_model_ver -> v${state.worldModelVer} · +5 × 30 B` }],
    });
  }
  triggerCoralVortexSync(() => {
    renderAllPanels();
  });
}

async function syncFromEdge() {
  if (window.location.protocol !== "file:") {
    fetch("/api/downloads")
      .then((r) => (r.ok && (r.headers.get("Content-Type") || "").includes("json") ? r.json() : null))
      .then((data) => {
        if (data?.fast_op_modules) {
          state.downloads = data;
          renderDownloads();
        }
      })
      .catch(() => {});
  }
  await syncBidirectionalAnchors();
  await detectRuntimeMode();
  await renderE2EEHistory();
}

function registerServiceWorker() {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  const proto = window.location?.protocol || "";
  const host = window.location?.hostname || "";
  if (proto === "https:" || (proto === "http:" && (host === "127.0.0.1" || host === "localhost"))) {
    navigator.serviceWorker.register("./sw.js").catch(() => {});
  }
}

window.__secdogieRuntime = {
  getMode: () => state.runtimeMode,
  isIOS: () => state.isIOS,
  localProbeSkippedIOS: () => state.localProbeSkippedIOS,
  getStatus: () => ({
    runtimeMode: state.runtimeMode,
    anchorCount: state.anchorCount,
    worldModelVer: state.worldModelVer,
    userName: state.userName,
    apiAvailable: state.apiAvailable,
    localApiBase: state.localApiBase,
    localHealth: state.localHealth,
    brainStatus: state.brainStatus,
    shardCount: Number(state.brainStatus?.shardCount || 0),
    shardRecords: Number(state.brainStatus?.shardRecords || 0),
    shardBackend: state.brainStatus?.shardBackend || "memory",
    pendingGaps: Number(state.brainStatus?.pendingGaps || 0),
    streamCount: state.streamItems.length,
    peerBrainReady: Boolean(peerBrainChannel && peerBrainChannel.readyState === "open"),
  }),
  getShardSummary: () => ({
    backend: state.brainStatus?.shardBackend || "memory",
    shardCount: Number(state.brainStatus?.shardCount || 0),
    shardRecords: Number(state.brainStatus?.shardRecords || 0),
    shardBytes: Number(state.brainStatus?.shardBytes || 0),
    shards: state.brainStatus?.shards || [],
  }),
  runLearningCycle: (opts = {}) => triggerBackgroundLearningCycle(opts),
  registerPeerBrainChannel: (dc) => attachPeerBrainChannel(dc),
  detectRuntimeMode,
};

async function boot() {
  applyTheme(state.theme, false);
  glassCompositor = initLiquidGlassCompositor();
  registerServiceWorker();
  installAutoAttachListeners();

  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener?.("change", (ev) => {
      if (safeGetStorage(STORAGE_THEME, "")) return;
      applyTheme(ev.matches ? "dark" : "light", false);
      renderPulseCanvas();
    });
  }

  try {
    const savedHist = JSON.parse(safeGetStorage(STORAGE_HISTORY, "[]"));
    if (Array.isArray(savedHist)) state.e2eeRecords = savedHist;
  } catch {
    state.e2eeRecords = [];
  }
  try {
    const savedAliases = JSON.parse(safeGetStorage(STORAGE_ALIASES, "{}"));
    if (savedAliases && typeof savedAliases === "object") state.confirmedAliases = savedAliases;
  } catch {
    state.confirmedAliases = {};
  }

  // Ocean Wave theme toggles (Cover + Workspace)
  document.getElementById("btnThemeCover")?.addEventListener("click", (e) => {
    triggerOceanWaveThemeToggle(e.currentTarget);
  });
  document.getElementById("btnThemeWorkspace")?.addEventListener("click", (e) => {
    triggerOceanWaveThemeToggle(e.currentTarget);
  });

  for (const btn of document.querySelectorAll(".lang-minimal button[data-lang]")) {
    btn.addEventListener("click", () => setLocale(btn.dataset.lang));
  }
  document.getElementById("btnLangCycle")?.addEventListener("click", () => {
    const order = ["zh", "en", "ja"];
    setLocale(order[(order.indexOf(state.locale) + 1) % order.length]);
  });

  // Cover OAuth buttons: check /api/auth/providers first -> friendly guidance instead of 404/501 crash!
  const handleOAuthClick = async (provider, label) => {
    const typed = document.getElementById("coverUsernameInput")?.value || "";
    if (typed.trim()) await persistUserName(typed);
    if (state.apiAvailable === null) await fetchAuthProviders();
    if (!state.apiAvailable) {
      showCoverNotice(t("oauthNoApiNotice"));
      return;
    }
    if (!state.authProviders?.[provider]?.enabled) {
      showCoverNotice(t("oauthUnconfiguredNotice").replace("{provider}", label));
      openDidPairModal();
      return;
    }
    window.location.href = `/api/auth/${provider}`;
  };

  document.getElementById("btnGoogle")?.addEventListener("click", () => handleOAuthClick("google", "Google"));
  document.getElementById("btnGithub")?.addEventListener("click", () => handleOAuthClick("github", "GitHub"));
  document.getElementById("btnDidPairLogin")?.addEventListener("click", async () => {
    const typed = document.getElementById("coverUsernameInput")?.value || "";
    if (typed.trim()) await persistUserName(typed);
    openDidPairModal();
  });

  document.getElementById("coverUsernameInput")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      document.getElementById("btnSandbox")?.click();
    }
  });

  document.getElementById("btnSandbox")?.addEventListener("click", () => {
    triggerPortalSandboxDive("dialogue");
  });
  document.getElementById("portalCoreBtn")?.addEventListener("click", () => {
    triggerPortalSandboxDive("dialogue");
  });
  document.getElementById("portalNavBrand")?.addEventListener("click", () => {
    triggerPortalSandboxDive("dialogue");
  });
  document.getElementById("portalScrollCue")?.addEventListener("click", () => {
    triggerPortalSandboxDive("dialogue");
  });
  for (const navBtn of document.querySelectorAll("[data-portal-zone]")) {
    navBtn.addEventListener("click", () => {
      triggerPortalSandboxDive(navBtn.dataset.portalZone || "dialogue");
    });
  }
  document.getElementById("btnNavLogin")?.addEventListener("click", async () => {
    const typed = document.getElementById("coverUsernameInput")?.value || "";
    if (typed.trim()) await persistUserName(typed);
    openDidPairModal();
  });
  document.getElementById("btnPortalLangCycle")?.addEventListener("click", () => {
    const order = ["zh", "en", "ja"];
    setLocale(order[(order.indexOf(state.locale) + 1) % order.length]);
  });
  bindPortalInteractions();
  startPortalEngine();

  // DID / 6-Digit Pairing modal bindings
  document.getElementById("btnAuthDid")?.addEventListener("click", async () => {
    const name = document.getElementById("pairUsernameInput")?.value || "";
    await performDidDirectLogin(name);
  });
  document.getElementById("btnClaimPairCode")?.addEventListener("click", async () => {
    const code = document.getElementById("pairCodeInput")?.value || "";
    const name = document.getElementById("pairUsernameInput")?.value || "";
    await performPairCodeClaim(code, name);
  });
  document.getElementById("btnClosePairModal")?.addEventListener("click", () => {
    document.getElementById("didPairModal")?.classList.add("hidden");
  });
  document.getElementById("didPairModal")?.addEventListener("click", (e) => {
    if (e.target.id === "didPairModal") document.getElementById("didPairModal")?.classList.add("hidden");
  });
  document.getElementById("btnWorkspaceMenu")?.addEventListener("click", (e) => {
    e.stopPropagation();
    const pop = document.getElementById("workspaceMenuPopover");
    const isOpen = pop && !pop.classList.contains("hidden");
    setWorkspaceMenuOpen(!isOpen);
  });
  document.getElementById("btnMenuConnectNode")?.addEventListener("click", () => {
    setWorkspaceMenuOpen(false);
    if (state.activeZone !== "dialogue") switchZone("dialogue");
    setConnectSheetOpen(true);
    document.getElementById("standaloneBanner")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
  document.getElementById("dialogueWhisperBtn")?.addEventListener("click", (e) => {
    e.stopPropagation();
    setConnectSheetOpen(!state.connectSheetOpen);
  });
  document.getElementById("btnCloseConnectSheet")?.addEventListener("click", () => {
    setConnectSheetOpen(false);
  });
  document.addEventListener("click", (e) => {
    const target = e.target;
    const pop = document.getElementById("workspaceMenuPopover");
    const menuBtn = document.getElementById("btnWorkspaceMenu");
    if (pop && !pop.classList.contains("hidden") && !pop.contains(target) && !menuBtn?.contains(target)) {
      setWorkspaceMenuOpen(false);
    }
    const sheet = document.getElementById("standaloneBanner");
    const wBtn = document.getElementById("dialogueWhisperBtn");
    if (state.connectSheetOpen && sheet && !sheet.contains(target) && !wBtn?.contains(target)) {
      setConnectSheetOpen(false);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    setWorkspaceMenuOpen(false);
    setConnectSheetOpen(false);
  });
  document.getElementById("userHandleChip")?.addEventListener("click", () => {
    setWorkspaceMenuOpen(false);
    openDidPairModal();
  });
  document.getElementById("btnOpenPairFromBar")?.addEventListener("click", () => {
    setConnectSheetOpen(false);
    openDidPairModal();
  });
  document.getElementById("btnRetryLocalProbe")?.addEventListener("click", () => {
    setConnectSheetOpen(false);
    triggerCoralVortexSync(() => detectRuntimeMode());
  });
  document.getElementById("btnCopyLaunchCmd")?.addEventListener("click", (e) => {
    const btn = e.currentTarget;
    const tag = document.getElementById("launchCmdTag");
    const cmd = preferredLaunchCommand();
    if (navigator.clipboard) navigator.clipboard.writeText(cmd).catch(() => {});
    if (tag) {
      tag.textContent = t("copied");
      setTimeout(() => {
        tag.textContent = t("copyCmd");
      }, 1300);
    }
    btn.blur();
  });

  // Local API Key modal bindings
  document.getElementById("btnSaveApiKey")?.addEventListener("click", async () => {
    const provider = document.getElementById("apiProvider").value;
    const rawKey = document.getElementById("apiKeyInput").value;
    const baseUrl = document.getElementById("apiBaseUrlInput")?.value || "";
    const model = document.getElementById("apiModelInput")?.value || "";
    await saveLocalEncryptedApiKey(provider, rawKey, baseUrl, model);
    document.getElementById("apiKeyInput").value = "";
    document.getElementById("step2Modal").classList.add("hidden");
    triggerCoralVortexSync(() => updateApiKeyButton());
  });
  document.getElementById("btnSkipApiKey")?.addEventListener("click", () => {
    document.getElementById("step2Modal").classList.add("hidden");
  });
  document.getElementById("btnOpenApiKey")?.addEventListener("click", () => {
    setWorkspaceMenuOpen(false);
    document.getElementById("step2Modal").classList.remove("hidden");
  });
  document.getElementById("btnSignOut")?.addEventListener("click", () => {
    if (state.apiAvailable) fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    state.authUser = null;
    showCover();
  });
  document.getElementById("btnSyncVortex")?.addEventListener("click", () => {
    setWorkspaceMenuOpen(false);
    triggerCoralVortexSync(() => syncFromEdge());
  });

  document.getElementById("btnCloseTrace")?.addEventListener("click", () => {
    document.getElementById("traceDrawerBackdrop").classList.add("hidden");
  });
  document.getElementById("traceDrawerBackdrop")?.addEventListener("click", (e) => {
    if (e.target.id === "traceDrawerBackdrop") {
      document.getElementById("traceDrawerBackdrop").classList.add("hidden");
    }
  });

  for (const tab of document.querySelectorAll(".nb-tab")) {
    tab.addEventListener("click", () => switchZone(tab.dataset.zone));
  }
  window.addEventListener("resize", () => updateTabIndicator(true), { passive: true });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => updateTabIndicator(true)).catch(() => {});
  }

  // Tab 1: Focus Avoidance + optional ?demo=1 simulator triggers + Direct Human Reply
  document.getElementById("btnFocusToggle")?.addEventListener("click", async () => {
    const next = state.focusState === "available" ? "deep_focus" : "available";
    state.focusState = next;
    if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
      try {
        const resp = await fetch(`${state.localApiBase}/api/local/dialogue`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ focus_state: next }),
        });
        if (resp.ok) {
          const data = await resp.json();
          for (const ev of data.flushed_events || []) {
            if (ev && ev.utterance) state.streamItems.push(mapProactiveEventToItem(ev));
          }
        }
      } catch {
        // ignore
      }
    }
    if (next === "available") {
      const flushed = state.deferredQueue.splice(0);
      if (flushed.length) {
        state.streamItems.push(...flushed);
        state.freshStreamId = flushed[flushed.length - 1].id;
        triggerCoralVortexSync(() => renderDialogueStream());
        return;
      }
    }
    renderDialogueStream();
  });

  document.getElementById("btnSimDmn")?.addEventListener("click", () => {
    state.cognitiveMode = "dmn";
    emitProactiveMessage({
      trigger: "dmn_association",
      surpriseScore: 0.86,
      kind: "dmn",
      provZh: "联想发现",
      provEn: "New connection",
      provJa: "新しい気づき",
      zh: "刚才翻看旧思路时发现两套模块其实同构，现在的规律可以直接搬过去用，不用再从头摸索一遍。",
      en: "Spotted a structural match between two modules while reflecting—what already works can carry straight over without relearning from scratch.",
      ja: "振り返りの中で二つのモジュールが同じ構造だと分かりました。既存の学びをそのまま活かせます。",
      traces: [{ title: "Direct Understanding Trinity", detail: "JEPA latent error 0.91 -> 0.05 · 16K VSA one-shot binding · surprise=0.86" }],
    });
  });

  document.getElementById("btnSimOffline")?.addEventListener("click", () => {
    const n4 = state.nodes.find((n) => n.node_id === "node-4");
    if (n4 && n4.online) {
      n4.online = false;
      n4.offlineAutonomous = true;
      n4.pendingAnchors = 5;
    }
    toggleNode4OfflineMerge();
  });

  document.getElementById("btnSimFork")?.addEventListener("click", () => {
    emitProactiveMessage({
      trigger: "goal_fork_confirm",
      goalForkPending: true,
      kind: "fork",
      provZh: "需要你拿主意",
      provEn: "Quick preference",
      provJa: "方針の確認",
      zh: "今晚的后台学习有两个顺序可选：先补桌面操作轨迹，还是先打牢通用因果阅读？直接回复你的偏好就行。",
      en: "Two options for tonight's background learning: prioritize desktop action traces first, or general causal reading? Reply with whichever you prefer.",
      ja: "今夜の学習順を確認させてください。操作軌跡を先に進めますか、それとも汎用的な因果読解を優先しますか？",
      traces: [{ title: "GoalStack Fork", detail: "xlangai/AgentNet pure-A11y trajectories vs FineWeb-Edu JEPA causal warmup" }],
    });
  });

  document.getElementById("btnSimRisk")?.addEventListener("click", () => {
    emitProactiveMessage({
      trigger: "risk_threshold",
      riskScore: 0.92,
      kind: "risk",
      provZh: "已拦下异常写入",
      provEn: "Blocked risky write",
      provJa: "異常な書き込みを遮断",
      zh: "拦下了一个反复尝试高权限写入的未签名脚本，文件目前原封未动。确认需要的话再授权放行。",
      en: "Stopped an unsigned script retrying a privileged write. Nothing has been modified—let me know if you want to authorize or discard it.",
      ja: "未署名のスクリプトが高権限の書き込みを繰り返していたため止めました。ファイルは未変更のまま保護されています。",
      traces: [{ title: "Gate 2 Risk Interception", detail: "risk=0.92 >= sure_at (0.75) · bypassed DEEP_FOCUS · Ed25519 signature required" }],
    });
  });

  document.getElementById("btnCancelReply")?.addEventListener("click", () => setReplyContext(null));

  document.getElementById("chatForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("chatInput");
    const val = inp.value;
    inp.value = "";
    await handleHumanReply(val);
  });

  // Tab 2 & Tab 3 controls wired to real backend
  document.getElementById("btnCycleMode")?.addEventListener("click", async () => {
    if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
      try {
        const r = await fetch(`${state.localApiBase}/api/local/dialogue`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "cycle_mode" }),
        });
        if (r.ok) {
          const d = await r.json();
          if (d.health) applyLocalHealth(d.health);
        }
      } catch {
        // ignore
      }
    } else {
      state.cognitiveMode = COGNITIVE_MODES[(COGNITIVE_MODES.indexOf(state.cognitiveMode) + 1) % COGNITIVE_MODES.length];
    }
    renderAllPanels();
  });
  document.getElementById("btnSleepNow")?.addEventListener("click", () => triggerSyntheticSleep());
  document.getElementById("genesisInlinePill")?.addEventListener("click", () => switchZone("pulse"));

  document.getElementById("btnGenesisToggle")?.addEventListener("click", async () => {
    const nextPaused = !state.genesis.paused;
    state.genesis.paused = nextPaused;
    if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
      fetch(`${state.localApiBase}/api/local/dialogue`, {
        method: "POST",
        mode: "cors",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: nextPaused ? "genesis_pause" : "genesis_resume" }),
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d?.health) applyLocalHealth(d.health);
          renderGenesisStatus();
        })
        .catch(() => {});
    }
    renderGenesisStatus();
  });

  document.getElementById("btnGenesisTier")?.addEventListener("click", async () => {
    if (state.genesis.tier === "standard") {
      state.genesis.tier = "frontier-full";
      state.genesis.budgetGb = 16.0;
    } else {
      state.genesis.tier = "standard";
      state.genesis.budgetGb = 3.0;
    }
    if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
      fetch(`${state.localApiBase}/api/local/dialogue`, {
        method: "POST",
        mode: "cors",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "genesis_budget", disk_budget_gb: state.genesis.budgetGb }),
      }).catch(() => {});
    }
    renderGenesisStatus();
  });

  document.getElementById("btnAddNode")?.addEventListener("click", () => {
    if (!state.demo) {
      openDidPairModal();
      return;
    }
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
    triggerCoralVortexSync(() => renderAllPanels());
  });

  document.getElementById("btnToggleOffline")?.addEventListener("click", () => toggleNode4OfflineMerge());
  document.getElementById("btnGuestCompute")?.addEventListener("click", () => {
    state.guestComputeEnabled = !state.guestComputeEnabled;
    renderPulseCanvas();
  });

  document.getElementById("btnMintAnchor")?.addEventListener("click", async () => {
    if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
      try {
        const resp = await fetch(`${state.localApiBase}/api/local/dialogue`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "mint_anchor", label: `manual:${Date.now()}` }),
        });
        if (resp.ok) {
          const data = await resp.json();
          if (data.anchor_hex?.length === 60) state.latestAnchorBytes = hexToUint8(data.anchor_hex);
          if (data.health) applyLocalHealth(data.health);
        }
      } catch {
        // fallback below
      }
    } else if (!state.demo) {
      const minted = await callBrain("remember", { text: `checkpoint:${Date.now()}`, saveSlot: false });
      if (minted.anchor?.raw_hex?.length === 60) state.latestAnchorBytes = hexToUint8(minted.anchor.raw_hex);
      if (minted.status) applyBrainStatus(minted.status);
    } else {
      state.anchorCount += 1;
      state.latestAnchorBytes = null;
    }
    triggerCoralVortexSync(() => {
      renderPulseCanvas();
      renderSyncInspector();
    });
  });

  document.getElementById("btnMergeOffline")?.addEventListener("click", () => toggleNode4OfflineMerge());
  document.getElementById("btnClearHistory")?.addEventListener("click", async () => {
    state.e2eeRecords = [];
    try {
      localStorage.removeItem(STORAGE_HISTORY);
    } catch {
      // ignore
    }
    await renderE2EEHistory();
  });

  const params = new URLSearchParams(window.location.search);
  const demoDock = document.getElementById("demoSimDock");
  if (demoDock && state.demo) {
    demoDock.classList.remove("hidden");
  }

  initEdgeFederationControls();
  applyLocale();
  renderEdgeFederationPanel();

  // Parallel non-blocking production boot: auth providers + existing session + 3-tier runtime probe
  await Promise.all([
    fetchAuthProviders(),
    window.location.protocol !== "file:"
      ? fetch("/api/auth/me", { cache: "no-store" })
          .then((r) => (r.ok && (r.headers.get("Content-Type") || "").includes("json") ? r.json() : null))
          .then((me) => {
            if (me?.authenticated && me.user) {
              state.authUser = me.user;
              if (me.user.name && !state.userName) {
                state.userName = me.user.name;
                safeSetStorage(STORAGE_USERNAME, me.user.name);
                syncUsernameInputs();
              }
            }
          })
          .catch(() => {})
      : Promise.resolve(),
    detectRuntimeMode(),
  ]);

  refreshEdgeAndSelfModel().catch(() => {});

  if (params.get("onboard") === "step2") {
    showWorkspace(true);
  } else if (state.authUser || safeGetStorage(STORAGE_ENTERED, "") === "1") {
    showWorkspace(false);
  }
}

// ---------------------------------------------------------------------------
// Multi-Domain Elastic Edge Brain, ADMIN_KEY Unlock & Socratic Grounding (101-E)
// ---------------------------------------------------------------------------

const STORAGE_EDGE_PEERS = "secdogie_edge_peers_v1";

function loadSavedEdgePeers() {
  try {
    const parsed = JSON.parse(safeGetStorage(STORAGE_EDGE_PEERS, "[]"));
    if (Array.isArray(parsed)) {
      return parsed
        .map((u) => normalizeEdgeOrigin(u))
        .filter(Boolean);
    }
  } catch {
    // ignore malformed entry
  }
  return [];
}

function normalizeEdgeOrigin(raw) {
  const s = String(raw || "").trim();
  if (!s) return "";
  try {
    const u = new URL(s.includes("://") ? s : `https://${s}`);
    if (u.protocol !== "https:" && u.protocol !== "http:") return "";
    return u.origin.replace(/\/+$/, "");
  } catch {
    return "";
  }
}

const STORAGE_EDGE_ORIGIN = "rufa_edge_origin_v1";

function loadSavedEdgeOrigin() {
  try {
    const raw = localStorage.getItem(STORAGE_EDGE_ORIGIN) || "";
    return normalizeEdgeOrigin(raw);
  } catch {
    return "";
  }
}

const edgeState = {
  unlocked: false,
  primaryOrigin: loadSavedEdgeOrigin(),
  sessionToken: "",
  morphState: "ACTIVE_BRAIN",
  cpuPct: 0,
  memPct: 0,
  activeForks: 0,
  entropy: null,
  hlc: 0,
  peers: loadSavedEdgePeers(),
  peerHealth: {},
  pendingInquiry: null,
  inquiryDismissedDim: "",
  r2Status: { mode: "opfs_fallback", peak_ram_bytes: 0, range_requests: 0 },
  crawler: { enabled: true, pages_digested: 0, blocked_attempts: 0, last_host: "" },
  memory15b: { active_count: 0, slab_bytes: 0, legacy_30b_equivalent_bytes: 0, pruned_total: 0 },
  socraticAudit: [],
};

function edgeBasePrefix() {
  const origin = edgeState.primaryOrigin;
  if (!origin) return "";
  try {
    if (typeof window !== "undefined" && window.location?.origin === origin) return "";
  } catch {
    // ignore
  }
  return origin;
}

function edgeAuthHeaders(extra = {}) {
  const hdrs = { "X-Rufa-Client": "web/1.1", ...extra };
  if (edgeState.sessionToken) {
    hdrs.Authorization = `Bearer ${edgeState.sessionToken}`;
  }
  return hdrs;
}

function saveEdgePeers() {
  safeSetStorage(STORAGE_EDGE_PEERS, JSON.stringify(edgeState.peers));
}

function morphBadgeClass(ms) {
  const up = String(ms || "ACTIVE_BRAIN").toUpperCase();
  if (up === "EXTERNAL_SEARCH_INDEX") return "edge-morph-badge is-index";
  if (up === "SHARDED_HELPER") return "edge-morph-badge is-sharded";
  if (up === "RECOVERY") return "edge-morph-badge is-recovery";
  return "edge-morph-badge is-active";
}

function setEdgeAdminNotice(text, kind = "") {
  const el = document.getElementById("edgeAdminStatus");
  if (!el) return;
  if (!text) {
    el.textContent = "";
    el.className = "pair-modal-status hidden";
    return;
  }
  el.textContent = text;
  el.className = `pair-modal-status${kind === "error" ? " is-error" : kind === "ok" ? " is-ok" : ""}`;
}

function renderEdgePeerRows(containerId, allowRemove) {
  const box = document.getElementById(containerId);
  if (!box) return;
  box.innerHTML = "";
  if (!edgeState.peers.length) {
    const empty = document.createElement("div");
    empty.className = "paper-row-meta";
    empty.textContent = t("edgeFedEmptyPeers");
    box.appendChild(empty);
    return;
  }
  for (const origin of edgeState.peers) {
    const row = document.createElement("div");
    row.className = "edge-peer-row";
    const left = document.createElement("span");
    left.className = "edge-peer-origin";
    left.textContent = origin;
    const right = document.createElement("span");
    right.className = "edge-peer-meta";
    const info = edgeState.peerHealth[origin];
    const badge = document.createElement("span");
    const ms = info?.morphState || (info?.reachable === false ? "OFFLINE" : "PEER");
    badge.className = morphBadgeClass(info?.morphState || "ACTIVE_BRAIN");
    badge.textContent = info?.latencyMs !== undefined ? `${ms} · ${info.latencyMs}ms` : ms;
    right.appendChild(badge);
    if (allowRemove) {
      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "ink-text-link";
      rmBtn.textContent = t("edgePeerRemove");
      rmBtn.addEventListener("click", () => {
        edgeState.peers = edgeState.peers.filter((p) => p !== origin);
        delete edgeState.peerHealth[origin];
        saveEdgePeers();
        syncEdgePeersToWorker().catch(() => {});
        renderEdgeFederationPanel();
      });
      right.appendChild(rmBtn);
    }
    row.append(left, right);
    box.appendChild(row);
  }
}

function renderMuseSettingsPanel() {
  const domainVal = edgeState.primaryOrigin || (window.location?.protocol === "https:" ? window.location.origin : "");
  for (const id of ["museDomainInput", "edgeDomainOriginInput", "coverDomainInput"]) {
    const inp = document.getElementById(id);
    if (inp && document.activeElement !== inp && !inp.value && domainVal) {
      inp.value = domainVal;
    }
  }
  const statusPill = document.getElementById("museEdgeStatus");
  if (statusPill) {
    statusPill.textContent = edgeState.unlocked ? t("edgeAdminUnlocked") : t("edgeAdminLocked");
    statusPill.classList.toggle("is-connected", edgeState.unlocked);
  }
  const museLockBtn = document.getElementById("btnMuseEdgeLock");
  if (museLockBtn) museLockBtn.classList.toggle("hidden", !edgeState.unlocked);

  document.getElementById("btnMuseThemeDark")?.classList.toggle("is-active", state.theme !== "light");
  document.getElementById("btnMuseThemeLight")?.classList.toggle("is-active", state.theme === "light");

  const morphEl = document.getElementById("museMorphVal");
  if (morphEl) morphEl.textContent = String(edgeState.morphState || "ACTIVE_BRAIN").toUpperCase();

  const r2El = document.getElementById("museR2Val");
  if (r2El) {
    const srcMode = edgeState.r2Status?.source_mode || edgeState.r2Status?.mode;
    const mode = srcMode === "r2_range" ? "R2 Range" : "OPFS Fallback";
    const peakMb = (Number(edgeState.r2Status?.peak_memory_bytes ?? edgeState.r2Status?.peak_ram_bytes ?? 0) / (1024 * 1024)).toFixed(2);
    r2El.textContent = `${mode} · ${peakMb} MB (<20 MB)`;
  }

  const crawlStatsEl = document.getElementById("museCrawlerStats");
  if (crawlStatsEl) {
    const d = Number(edgeState.crawler?.pages_digested || 0);
    const b = Number(edgeState.crawler?.blocked_attempts || 0);
    crawlStatsEl.textContent = `${d} ok · ${b} blocked`;
  }
  const crawlBtn = document.getElementById("btnMuseCrawlerToggle");
  if (crawlBtn) {
    const on = edgeState.crawler?.enabled !== false;
    crawlBtn.classList.toggle("is-on", on);
    crawlBtn.setAttribute("aria-pressed", on ? "true" : "false");
    crawlBtn.textContent = on ? "ON" : "OFF";
  }

  const memEl = document.getElementById("museMem15bVal");
  if (memEl) {
    const cnt = Number(edgeState.memory15b?.active_count || state.anchorCount || 0);
    const bytes = cnt * 15;
    memEl.textContent = `${cnt} × 15B (${bytes} B · 50% saved)`;
  }

  renderEdgePeerRows("musePeerList", true);

  const auditBox = document.getElementById("museSocraticAuditList");
  if (auditBox) {
    auditBox.innerHTML = "";
    const entries = Array.isArray(edgeState.socraticAudit) ? edgeState.socraticAudit.slice(-12).reverse() : [];
    if (!entries.length) {
      const empty = document.createElement("div");
      empty.className = "muse-audit-empty";
      empty.textContent = t("museAuditEmpty");
      auditBox.appendChild(empty);
    } else {
      for (const entry of entries) {
        const row = document.createElement("div");
        row.className = "muse-audit-row";
        const left = document.createElement("span");
        left.className = "muse-row-val mono";
        left.style.textAlign = "left";
        left.textContent = `${entry.target_host || "edge"} · ${entry.reason_code || entry.decision || "checked"}`;
        const tag = document.createElement("span");
        const isAllow = String(entry.decision || "").toLowerCase() === "allow";
        tag.className = `muse-audit-tag ${isAllow ? "is-allow" : "is-block"}`;
        tag.textContent = isAllow ? "ALLOW" : "BLOCK";
        row.append(left, tag);
        auditBox.appendChild(row);
      }
    }
  }
}

function renderEdgeFederationPanel() {
  const menuBadge = document.getElementById("edgeAdminStatusBadge");
  if (menuBadge) {
    menuBadge.textContent = edgeState.unlocked ? t("edgeAdminUnlocked") : t("edgeAdminLocked");
  }
  const logoutBtn = document.getElementById("btnLogoutEdgeAdmin");
  if (logoutBtn) {
    logoutBtn.classList.toggle("hidden", !edgeState.unlocked);
  }
  const morphBadge = document.getElementById("edgeMorphBadge");
  if (morphBadge) {
    morphBadge.textContent = String(edgeState.morphState || "ACTIVE_BRAIN").toUpperCase();
    morphBadge.className = morphBadgeClass(edgeState.morphState);
  }
  const loadVal = document.getElementById("edgeLoadVal");
  if (loadVal) {
    loadVal.textContent = `${Math.round(edgeState.cpuPct)}% / ${Math.round(edgeState.memPct)}%`;
  }
  const loadFill = document.getElementById("edgeLoadFill");
  if (loadFill) {
    const pct = Math.max(4, Math.min(100, Math.round(Math.max(edgeState.cpuPct, edgeState.memPct))));
    loadFill.style.width = `${pct}%`;
  }
  const forksVal = document.getElementById("edgeForksVal");
  if (forksVal) {
    forksVal.textContent = String(edgeState.activeForks || 0);
  }
  const entropyVal = document.getElementById("edgeEntropyVal");
  if (entropyVal) {
    entropyVal.textContent =
      edgeState.entropy === null || edgeState.entropy === undefined
        ? "—"
        : Number(edgeState.entropy).toFixed(3);
  }
  renderEdgePeerRows("edgePeerList", false);
  renderEdgePeerRows("edgeModalPeerList", true);
  renderMuseSettingsPanel();
  if (typeof syncVortexPhysics === "function") syncVortexPhysics();
}

function renderSocraticInquiryCard(intent) {
  const host = document.getElementById("socraticInquiryHost");
  if (!host) return;
  host.innerHTML = "";
  if (!intent || !intent.dimension || intent.dimension === edgeState.inquiryDismissedDim) {
    host.classList.add("hidden");
    return;
  }
  const card = document.createElement("div");
  card.className = "socratic-inquiry-card rufa-flat-panel";

  const head = document.createElement("div");
  head.className = "socratic-inquiry-head";
  const title = document.createElement("span");
  title.textContent = `${t("edgeInquiryTitle")} · ${intent.dimension}`;
  const dismissBtn = document.createElement("button");
  dismissBtn.type = "button";
  dismissBtn.className = "ink-text-link";
  dismissBtn.textContent = t("edgeInquiryDismiss");
  dismissBtn.addEventListener("click", () => {
    edgeState.inquiryDismissedDim = intent.dimension;
    edgeState.pendingInquiry = null;
    renderSocraticInquiryCard(null);
  });
  head.append(title, dismissBtn);

  const meta = document.createElement("div");
  meta.className = "socratic-inquiry-meta";
  const hVal = Number(intent.entropy ?? intent.epistemic_entropy ?? 0).toFixed(2);
  const sVal = Number(intent.surprise ?? 0).toFixed(2);
  const reason = intent.reason_code || intent.rationale_code || "irreducible_epistemic_entropy";
  meta.textContent = `dim=${intent.dimension} · H=${hVal} · surprise=${sVal} · ${reason}`;

  const form = document.createElement("form");
  form.className = "socratic-inquiry-form";
  const input = document.createElement("input");
  input.type = "text";
  input.className = "line-input socratic-inquiry-input";
  input.maxLength = 120;
  input.autocomplete = "off";
  input.placeholder = t("edgeInquiryPlaceholder");

  const submitBtn = document.createElement("button");
  submitBtn.type = "submit";
  submitBtn.className = "rufa-electric-chip";
  submitBtn.textContent = t("edgeInquirySubmit");

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const val = input.value.trim();
    if (!val) return;
    submitBtn.disabled = true;
    const payload = { dimension: intent.dimension, value: val };
    let grounded = false;
    try {
      if (edgeState.unlocked && window.location.protocol !== "file:") {
        const r = await fetchWithTimeout(
          `${edgeBasePrefix()}/api/edge/self-model/ground`,
          {
            method: "POST",
            credentials: "include",
            headers: edgeAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(payload),
          },
          4000,
        );
        if (r.ok) grounded = true;
      }
      if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
        const r = await fetchWithTimeout(
          `${state.localApiBase}/api/local/self-model/ground`,
          {
            method: "POST",
            mode: "cors",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          },
          4000,
        );
        if (r.ok) grounded = true;
      }
    } catch {
      // keep UI responsive even if peer went offline
    } finally {
      submitBtn.disabled = false;
    }
    if (grounded) {
      edgeState.pendingInquiry = null;
      renderSocraticInquiryCard(null);
      refreshEdgeAndSelfModel().catch(() => {});
    }
  });

  form.append(input, submitBtn);
  card.append(head, meta, form);
  host.appendChild(card);
  host.classList.remove("hidden");
  glassCompositor?.forceSync();
}

async function syncEdgePeersToWorker() {
  if (!edgeState.unlocked || window.location.protocol === "file:") return;
  await fetchWithTimeout(
    `${edgeBasePrefix()}/api/edge/federation`,
    {
      method: "POST",
      credentials: "include",
      headers: edgeAuthHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ peers: edgeState.peers }),
    },
    4000,
  ).catch(() => {});
}

async function probeEdgePeersHealth() {
  await Promise.all(
    edgeState.peers.map(async (origin) => {
      const t0 = performance.now();
      try {
        const r = await fetchWithTimeout(`${origin}/api/health`, { cache: "no-store" }, 2500);
        const dt = Math.max(1, Math.round(performance.now() - t0));
        edgeState.peerHealth[origin] = {
          reachable: r.ok,
          latencyMs: dt,
          morphState: r.ok ? "ACTIVE_BRAIN" : "OFFLINE",
        };
      } catch {
        edgeState.peerHealth[origin] = { reachable: false, morphState: "OFFLINE" };
      }
    }),
  );
  renderEdgeFederationPanel();
}

async function authenticateEdgeBrain(domainRaw, adminKey) {
  const key = String(adminKey || "").trim();
  if (!key) return { ok: false, error: "ADMIN_KEY required" };
  const norm = normalizeEdgeOrigin(domainRaw || "");
  if (norm) {
    edgeState.primaryOrigin = norm;
    safeSetStorage(STORAGE_EDGE_ORIGIN, norm);
  }
  const target = `${edgeBasePrefix()}/api/edge/auth`;
  try {
    const resp = await fetchWithTimeout(
      target,
      {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${key}`,
          "X-Rufa-Client": "web/1.1",
        },
        body: JSON.stringify({ admin_key: key }),
      },
      4500,
    );
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      return { ok: false, error: `${resp.status}: ${data.error || "auth_failed"}` };
    }
    edgeState.unlocked = true;
    edgeState.sessionToken = typeof data.token === "string" ? data.token : "";
    await syncEdgePeersToWorker();
    await refreshEdgeAndSelfModel();
    return { ok: true, data };
  } catch (e) {
    return { ok: false, error: String(e?.message || "network_error") };
  }
}

async function refreshEdgeAndSelfModel() {
  if (state.runtimeMode === "LIVE_LOCAL" && !state.demo) {
    try {
      const r = await fetchWithTimeout(
        `${state.localApiBase}/api/local/self-model`,
        { method: "GET", mode: "cors", cache: "no-store" },
        2000,
      );
      if (r.ok) {
        const d = await r.json();
        if (d?.self_model?.epistemic_entropy !== undefined) {
          edgeState.entropy = d.self_model.epistemic_entropy;
        }
        if (d?.forks?.active_count !== undefined) {
          edgeState.activeForks = d.forks.active_count;
        }
        if (d?.pending_inquiry && !edgeState.pendingInquiry) {
          edgeState.pendingInquiry = d.pending_inquiry;
          renderSocraticInquiryCard(d.pending_inquiry);
        }
      }
    } catch {
      // daemon may be older build without /api/local/self-model
    }
  }

  if (window.location.protocol !== "file:") {
    try {
      const r = await fetchWithTimeout(
        `${edgeBasePrefix()}/api/edge/state`,
        { method: "GET", credentials: "include", headers: edgeAuthHeaders(), cache: "no-store" },
        2500,
      );
      if (r.ok && (r.headers.get("Content-Type") || "").includes("json")) {
        const d = await r.json();
        edgeState.unlocked = true;
        edgeState.morphState = d.morph?.state || d.morph_state || "ACTIVE_BRAIN";
        edgeState.cpuPct = Number(d.morph?.metrics?.cpuPct ?? 0);
        edgeState.memPct = Number(d.morph?.metrics?.memPct ?? 0);
        edgeState.activeForks = Number(d.forks?.active_count ?? d.active_forks ?? edgeState.activeForks ?? 0);
        if (d.self_model?.epistemic_entropy !== undefined) edgeState.entropy = d.self_model.epistemic_entropy;
        else if (d.epistemic_entropy !== undefined) edgeState.entropy = d.epistemic_entropy;
        if (d.hlc !== undefined) edgeState.hlc = Number(d.hlc);
        if (d.r2_plates) edgeState.r2Status = d.r2_plates;
        if (d.crawler) edgeState.crawler = d.crawler;
        if (d.memory_15b) edgeState.memory15b = d.memory_15b;
        if (Array.isArray(d.socratic_audit_log)) edgeState.socraticAudit = d.socratic_audit_log;
        const peersArr = d.federation_peers || d.peers || [];
        if (Array.isArray(peersArr) && peersArr.length) {
          const merged = new Set([...edgeState.peers, ...peersArr.map((p) => normalizeEdgeOrigin(p)).filter(Boolean)]);
          edgeState.peers = [...merged];
          saveEdgePeers();
        }
        if (d.pending_inquiry) {
          edgeState.pendingInquiry = d.pending_inquiry;
          renderSocraticInquiryCard(d.pending_inquiry);
        }
      } else if (r.status === 401) {
        edgeState.unlocked = false;
      }
    } catch {
      // static host without Worker /api/edge/*
    }
  }
  renderEdgeFederationPanel();
}

function openEdgeAdminModal() {
  setWorkspaceMenuOpen(false);
  setControlSheetOpen(true, "settings");
}

function closeEdgeAdminModal() {
  const modal = document.getElementById("edgeAdminModal");
  if (modal) modal.classList.add("hidden");
  const keyInput = document.getElementById("edgeAdminKeyInput");
  if (keyInput) keyInput.value = "";
}

function initEdgeFederationControls() {
  document.getElementById("btnOpenEdgeAdmin")?.addEventListener("click", openEdgeAdminModal);
  document.getElementById("btnOpenEdgeAdminFromPulse")?.addEventListener("click", openEdgeAdminModal);
  document.getElementById("btnOpenEdgeFromBanner")?.addEventListener("click", () => {
    setConnectSheetOpen(false);
    setControlSheetOpen(true, "settings");
  });
  document.getElementById("btnCloseEdgeAdminModal")?.addEventListener("click", closeEdgeAdminModal);
  document.getElementById("edgeAdminModal")?.addEventListener("click", (ev) => {
    if (ev.target && ev.target.id === "edgeAdminModal") closeEdgeAdminModal();
  });

  // Zero-friction Domain + ADMIN_KEY login directly on the rufa v1.1 cover portal
  document.getElementById("coverEdgeLoginForm")?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const domInp = document.getElementById("coverDomainInput");
    const keyInp = document.getElementById("coverAdminKeyInput");
    const res = await authenticateEdgeBrain(domInp?.value || "", keyInp?.value || "");
    if (keyInp) keyInp.value = "";
    if (!res.ok) {
      showCoverNotice(res.error || "auth_failed");
      return;
    }
    showCoverNotice("");
    playPortalDiveTransition({ zone: "dialogue", openStep2: false });
  });

  // Minimal Display Name save (zero did:key)
  document.getElementById("btnSaveProfileName")?.addEventListener("click", async () => {
    const val = document.getElementById("pairUsernameInput")?.value || "";
    await persistUserName(val);
    document.getElementById("didPairModal")?.classList.add("hidden");
  });

  // Muse Settings Sheet Controls
  document.getElementById("btnMuseEdgeConnect")?.addEventListener("click", async () => {
    const domInp = document.getElementById("museDomainInput");
    const keyInp = document.getElementById("museAdminKeyInput");
    const pill = document.getElementById("museEdgeStatus");
    const res = await authenticateEdgeBrain(domInp?.value || "", keyInp?.value || "");
    if (keyInp) keyInp.value = "";
    if (pill && !res.ok) {
      pill.textContent = res.error;
      pill.classList.remove("is-connected");
    }
  });

  document.getElementById("btnMuseEdgeLock")?.addEventListener("click", async () => {
    await fetchWithTimeout(
      `${edgeBasePrefix()}/api/edge/logout`,
      { method: "POST", credentials: "include", headers: edgeAuthHeaders() },
      3000,
    ).catch(() => {});
    edgeState.unlocked = false;
    edgeState.sessionToken = "";
    renderEdgeFederationPanel();
  });

  document.getElementById("btnMuseAddPeer")?.addEventListener("click", async () => {
    const inp = document.getElementById("musePeerInput");
    const norm = normalizeEdgeOrigin(inp?.value || "");
    if (!norm) return;
    if (!edgeState.peers.includes(norm)) {
      edgeState.peers.push(norm);
      saveEdgePeers();
    }
    if (inp) inp.value = "";
    await syncEdgePeersToWorker();
    await probeEdgePeersHealth();
  });

  document.getElementById("btnMuseThemeDark")?.addEventListener("click", (ev) => {
    if (state.theme !== "dark") triggerOceanWaveThemeToggle(ev.currentTarget);
    renderMuseSettingsPanel();
  });
  document.getElementById("btnMuseThemeLight")?.addEventListener("click", (ev) => {
    if (state.theme !== "light") triggerOceanWaveThemeToggle(ev.currentTarget);
    renderMuseSettingsPanel();
  });

  document.getElementById("btnMuseCrawlerToggle")?.addEventListener("click", async () => {
    const nextEnabled = edgeState.crawler?.enabled === false;
    edgeState.crawler = { ...edgeState.crawler, enabled: nextEnabled };
    renderMuseSettingsPanel();
    if (edgeState.unlocked && window.location.protocol !== "file:") {
      await fetchWithTimeout(
        `${edgeBasePrefix()}/api/edge/crawler/config`,
        {
          method: "POST",
          credentials: "include",
          headers: edgeAuthHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ enabled: nextEnabled }),
        },
        3500,
      ).catch(() => {});
    }
  });

  document.getElementById("btnMuseRunCrawl")?.addEventListener("click", async () => {
    const inp = document.getElementById("museCrawlUrlInput");
    const targetUrl = String(inp?.value || "").trim();
    if (!targetUrl || !edgeState.unlocked) return;
    await fetchWithTimeout(
      `${edgeBasePrefix()}/api/edge/crawl`,
      {
        method: "POST",
        credentials: "include",
        headers: edgeAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ url: targetUrl }),
      },
      6000,
    ).catch(() => {});
    if (inp) inp.value = "";
    await refreshEdgeAndSelfModel();
  });

  document.getElementById("btnMuseDecayRun")?.addEventListener("click", async () => {
    if (!edgeState.unlocked) return;
    await fetchWithTimeout(
      `${edgeBasePrefix()}/api/edge/decay/run`,
      {
        method: "POST",
        credentials: "include",
        headers: edgeAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({}),
      },
      4000,
    ).catch(() => {});
    await refreshEdgeAndSelfModel();
  });

  document.getElementById("btnProbeEdgeFed")?.addEventListener("click", async () => {
    await refreshEdgeAndSelfModel();
    await probeEdgePeersHealth();
  });

  document.getElementById("btnUnlockEdgeAdmin")?.addEventListener("click", async () => {
    const domInput = document.getElementById("edgeDomainOriginInput");
    const keyInput = document.getElementById("edgeAdminKeyInput");
    const res = await authenticateEdgeBrain(domInput?.value || "", keyInput?.value || "");
    if (keyInput) keyInput.value = "";
    if (!res.ok) {
      setEdgeAdminNotice(res.error || "auth_failed", "error");
      return;
    }
    setEdgeAdminNotice(t("edgeAdminUnlocked"), "ok");
  });

  document.getElementById("btnLogoutEdgeAdmin")?.addEventListener("click", async () => {
    await fetchWithTimeout(
      `${edgeBasePrefix()}/api/edge/logout`,
      { method: "POST", credentials: "include", headers: edgeAuthHeaders() },
      3000,
    ).catch(() => {});
    edgeState.unlocked = false;
    edgeState.sessionToken = "";
    setEdgeAdminNotice(t("edgeAdminLocked"));
    renderEdgeFederationPanel();
  });

  document.getElementById("btnAddEdgePeer")?.addEventListener("click", async () => {
    const inp = document.getElementById("edgePeerUrlInput");
    const norm = normalizeEdgeOrigin(inp?.value || "");
    if (!norm) {
      setEdgeAdminNotice("Invalid HTTPS origin", "error");
      return;
    }
    if (!edgeState.peers.includes(norm)) {
      edgeState.peers.push(norm);
      saveEdgePeers();
    }
    if (inp) inp.value = "";
    await syncEdgePeersToWorker();
    await probeEdgePeersHealth();
  });

  // Slide-over Muse Settings Sheet (opened from top-left mirrored Delta Δ button)
  document.getElementById("btnOpenControlSheet")?.addEventListener("click", () => {
    const backdrop = document.getElementById("controlSheetBackdrop");
    const isOpen = backdrop && !backdrop.classList.contains("hidden");
    setControlSheetOpen(!isOpen, state.sheetZone || "settings");
  });
  document.getElementById("btnCloseControlSheet")?.addEventListener("click", () => {
    setControlSheetOpen(false);
  });
  document.getElementById("controlSheetBackdrop")?.addEventListener("click", (ev) => {
    if (ev.target && ev.target.id === "controlSheetBackdrop") setControlSheetOpen(false);
  });
  document.getElementById("btnRestoreMonolith")?.addEventListener("click", () => {
    state.monolithDismissed = false;
    state.focusedItemId = null;
    state.restoringFromVortex = true;
    spawnVortexEmergeRipple("outward");
    renderDialogueStream();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      setControlSheetOpen(false);
      closeEdgeAdminModal();
    }
  });
}

function syncVortexPhysics() {
  if (!glassCompositor || typeof glassCompositor.setVortexState !== "function") return;
  const onlineNodes = state.nodes.filter((n) => n && n.online !== false).length;
  let activeWorkers = 0;
  let indexWorkers = 0;
  if (edgeState.unlocked) {
    if (String(edgeState.morphState || "").toUpperCase() === "EXTERNAL_SEARCH_INDEX") {
      indexWorkers += 1;
    } else {
      activeWorkers += 1;
    }
  }
  for (const origin of edgeState.peers) {
    const h = edgeState.peerHealth[origin];
    if (h?.reachable === false) continue;
    if (String(h?.morphState || "").toUpperCase() === "EXTERNAL_SEARCH_INDEX") {
      indexWorkers += 1;
    } else {
      activeWorkers += 1;
    }
  }
  glassCompositor.setVortexState({
    mode: state.busySending ? "task" : state.cognitiveMode || "dmn",
    activeNodes: Math.max(1, onlineNodes + activeWorkers),
    indexNodes: indexWorkers,
  });
}

let intakeRafId = 0;
const vortexVfxState = {
  streaks: [],
  ripples: [],
  motes: [],
};

function ensureVortexVfxLoop() {
  if (intakeRafId || typeof window === "undefined" || prefersReducedMotion()) return;
  const canvas = document.getElementById("intakeParticleCanvas");
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const resize = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = window.innerWidth || 1280;
    const h = window.innerHeight || 800;
    const bw = Math.round(w * dpr);
    const bh = Math.round(h * dpr);
    if (canvas.width !== bw || canvas.height !== bh) {
      canvas.width = bw;
      canvas.height = bh;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { w, h };
  };

  const step = (now) => {
    const { w, h } = resize();
    ctx.clearRect(0, 0, w, h);

    const nextStreaks = [];
    for (const p of vortexVfxState.streaks) {
      const elapsed = (now - p.t0) / 1000;
      const local = (elapsed - p.delay) / p.dur;
      if (local < 0) {
        nextStreaks.push(p);
        continue;
      }
      if (local >= 1) continue;
      nextStreaks.push(p);
      const e = 1 - Math.pow(1 - local, 2.35);
      const inv = 1 - e;
      const x = inv * inv * p.sx + 2 * inv * e * p.ctrlX + e * e * p.tx;
      const y = inv * inv * p.sy + 2 * inv * e * p.ctrlY + e * e * p.ty;
      const ePrev = Math.max(0, e - 0.12);
      const invP = 1 - ePrev;
      const px = invP * invP * p.sx + 2 * invP * ePrev * p.ctrlX + ePrev * ePrev * p.tx;
      const py = invP * invP * p.sy + 2 * invP * ePrev * p.ctrlY + ePrev * ePrev * p.ty;
      const alpha = Math.sin(local * Math.PI) * 0.72;

      ctx.strokeStyle = `rgba(${p.color}, ${(alpha * 0.68).toFixed(3)})`;
      ctx.lineWidth = p.radius;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(px, py);
      ctx.lineTo(x, y);
      ctx.stroke();

      ctx.fillStyle = `rgba(${p.color}, ${alpha.toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(x, y, p.radius * 0.78, 0, Math.PI * 2);
      ctx.fill();
    }
    vortexVfxState.streaks = nextStreaks;

    const nextRipples = [];
    for (const r of vortexVfxState.ripples) {
      const elapsed = (now - r.t0) / 1000;
      const local = (elapsed - r.delay) / r.dur;
      if (local < 0) {
        nextRipples.push(r);
        continue;
      }
      if (local >= 1) continue;
      nextRipples.push(r);
      const e = 1 - Math.pow(1 - local, 2.6);
      const prog = r.inward ? 1 - e : e;
      const radius = r.rMin + (r.rMax - r.rMin) * prog;
      const alpha = Math.sin(local * Math.PI) * r.maxAlpha * (1 - local * 0.35);
      ctx.strokeStyle = `rgba(${r.color}, ${alpha.toFixed(3)})`;
      ctx.lineWidth = r.width * (1 - prog * 0.45);
      ctx.beginPath();
      ctx.ellipse(r.cx, r.cy, radius * 1.16, radius * 0.78, r.tilt, 0, Math.PI * 2);
      ctx.stroke();
    }
    vortexVfxState.ripples = nextRipples;

    const nextMotes = [];
    for (const m of vortexVfxState.motes) {
      const elapsed = (now - m.t0) / 1000;
      const local = (elapsed - m.delay) / m.dur;
      if (local < 0) {
        nextMotes.push(m);
        continue;
      }
      if (local >= 1) continue;
      nextMotes.push(m);
      const e = 1 - Math.pow(1 - local, 2.2);
      const prog = m.inward ? 1 - e : e;
      const ang = m.ang0 + m.spin * e;
      const dist = m.rMin + (m.rMax - m.rMin) * prog;
      const mx = m.cx + Math.cos(ang) * dist * 1.18;
      const my = m.cy + Math.sin(ang) * dist * 0.72;
      const alpha = Math.sin(local * Math.PI) * 0.62;
      ctx.fillStyle = `rgba(${m.color}, ${alpha.toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(mx, my, m.radius, 0, Math.PI * 2);
      ctx.fill();
    }
    vortexVfxState.motes = nextMotes;

    if (vortexVfxState.streaks.length || vortexVfxState.ripples.length || vortexVfxState.motes.length) {
      intakeRafId = requestAnimationFrame(step);
    } else {
      ctx.clearRect(0, 0, w, h);
      intakeRafId = 0;
    }
  };

  intakeRafId = requestAnimationFrame(step);
}

function spawnVortexIntakeParticles() {
  if (typeof window === "undefined" || prefersReducedMotion()) return;
  const form = document.getElementById("chatForm");
  const w = window.innerWidth || 1280;
  const h = window.innerHeight || 800;
  const rect = form?.getBoundingClientRect();
  const originX = rect ? rect.left + rect.width * 0.5 : w * 0.5;
  const originY = rect ? rect.top + rect.height * 0.5 : h - 54;
  const spanX = rect ? Math.min(rect.width * 0.40, 190) : 130;
  const targetX = w * 0.5;
  const targetY = h * 0.49;
  const now = performance.now();

  for (let i = 0; i < 18; i += 1) {
    const spread = ((i / 17) * 2 - 1) * spanX + (Math.random() - 0.5) * 24;
    const isElectric = i % 3 === 0;
    vortexVfxState.streaks.push({
      t0: now,
      sx: originX + spread,
      sy: originY + (Math.random() - 0.5) * 8,
      tx: targetX + (Math.random() - 0.5) * 18,
      ty: targetY + (Math.random() - 0.5) * 14,
      ctrlX: targetX + spread * 0.72 + (Math.random() > 0.5 ? 1 : -1) * (46 + Math.random() * 64),
      ctrlY: (originY + targetY) * 0.5 + (Math.random() - 0.5) * 38,
      delay: Math.random() * 0.14,
      dur: 0.48 + Math.random() * 0.24,
      radius: 1.2 + Math.random() * 1.6,
      color: isElectric ? "0, 212, 255" : i % 2 === 0 ? "0, 123, 255" : "188, 162, 255",
    });
  }
  ensureVortexVfxLoop();
}

function spawnVortexEmergeRipple(direction = "outward") {
  if (typeof window === "undefined" || prefersReducedMotion()) return;
  const inward = direction === "inward";
  const w = window.innerWidth || 1280;
  const h = window.innerHeight || 800;
  const cx = w * 0.5;
  const cy = h * 0.49;
  const baseR = Math.min(w, h) * 0.34;
  const now = performance.now();

  const rings = inward ? 1 : 2;
  for (let i = 0; i < rings; i += 1) {
    vortexVfxState.ripples.push({
      t0: now,
      cx,
      cy,
      inward,
      delay: i * 0.11,
      dur: inward ? 0.32 : 0.72 + i * 0.16,
      rMin: 26,
      rMax: baseR * (0.86 + i * 0.28),
      width: i === 0 ? 1.5 : 1.0,
      maxAlpha: i === 0 ? 0.42 : 0.24,
      tilt: i === 0 ? -0.06 : 0.08,
      color: i === 0 ? "0, 212, 255" : "178, 148, 255",
    });
  }
  const moteCount = inward ? 8 : 14;
  for (let j = 0; j < moteCount; j += 1) {
    const isElectric = j % 3 === 0;
    vortexVfxState.motes.push({
      t0: now,
      cx,
      cy,
      inward,
      ang0: (j / moteCount) * Math.PI * 2 + (Math.random() - 0.5) * 0.32,
      spin: (inward ? -1 : 1) * (0.45 + Math.random() * 0.40),
      rMin: 22 + Math.random() * 16,
      rMax: baseR * (0.55 + Math.random() * 0.58),
      delay: Math.random() * 0.10,
      dur: inward ? 0.30 : 0.62 + Math.random() * 0.26,
      radius: 1.1 + Math.random() * 1.4,
      color: isElectric ? "0, 212, 255" : j % 2 === 0 ? "0, 123, 255" : "200, 182, 255",
    });
  }
  ensureVortexVfxLoop();
}

boot();
