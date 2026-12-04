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
  respondLocalTurn,
  unpackAnchor30B,
} from "./coral-engine.js";

const STORAGE_LOCALE = "secdogie_locale";
const STORAGE_THEME = "secdogie_theme_v1";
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
      name: "SecDogie Studio — Linux x64 / Server",
      size_mb: 44.8,
      url: "https://github.com/Larrydev-cpp/secdogie/releases/latest",
      sha256: "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    },
  ],
};

const COGNITIVE_MODES = ["dmn", "task", "sleep"];

function getInitialTheme() {
  const fromDom = document.documentElement.dataset.theme;
  if (fromDom === "dark" || fromDom === "light") return fromDom;
  try {
    const saved = localStorage.getItem(STORAGE_THEME);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // Ignore storage access errors
  }
  if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

const state = {
  locale: detectInitialLocale(window.location.pathname, localStorage.getItem(STORAGE_LOCALE) || ""),
  theme: getInitialTheme(),
  activeZone: "dialogue",
  cognitiveMode: "dmn",
  focusState: "available", // available | deep_focus
  worldModelVer: 3,
  anchorCount: 14,
  hlcCounter: 1,
  guestComputeEnabled: false,
  mergeWaveAt: 0,
  freshStreamId: null,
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
  ],
  latestAnchorBytes: null,
  latestPulse: null,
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
// Wire Snapshot & Localization
// ---------------------------------------------------------------------------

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
  updateThemeButtonLabels();
  updateApiKeyButton();
  renderDialogueStream();
  renderPulseCanvas();
  renderSyncInspector();
  renderDownloads();
  renderE2EEHistory();
  requestAnimationFrame(() => updateTabIndicator(false));
}

function setLocale(lang) {
  if (!I18N[lang]) return;
  state.locale = lang;
  localStorage.setItem(STORAGE_LOCALE, lang);
  applyLocale();
}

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
  requestAnimationFrame(() => updateTabIndicator(true));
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
  requestAnimationFrame(() => updateTabIndicator(false));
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
    state.freshStreamId = entry.id;
    state.streamItems.push(entry);
    renderDialogueStream();
    window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  }
}

function renderDialogueStream() {
  const onlineCount = state.nodes.filter((n) => n.online).length;
  const statusText = document.getElementById("dialogueStatusText");
  if (statusText) {
    statusText.textContent = t("statusAwakeTpl").replace("{n}", String(onlineCount));
  }
  const statusDot = document.getElementById("dialogueStatusDot");
  if (statusDot) {
    statusDot.className = `status-breath-dot mode-${state.cognitiveMode}`;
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
  if (!stream) return;
  stream.innerHTML = "";
  const freshId = state.freshStreamId;

  for (const item of state.streamItems) {
    if (item.role === "user") {
      const uDiv = document.createElement("div");
      uDiv.className = `stream-user-turn${item.id === freshId ? " is-fresh" : ""}`;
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
    card.className = `stream-card-ali${item.kind === "risk" ? " is-risk" : ""}${item.id === freshId ? " is-fresh" : ""}`;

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
        triggerCoralVortexSync(() => {
          saveConfirmedAlias(item.fuzzyCandidate);
          item.aliasResolved = `${t("aliasSaved")}：${item.fuzzyCandidate.displayQuery} → ${item.fuzzyCandidate.canonical}`;
          renderDialogueStream();
        });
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
  state.freshStreamId = null;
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

  const replyId = `a-${Date.now()}`;
  state.freshStreamId = replyId;
  state.streamItems.push({
    id: replyId,
    role: "ali",
    kind: "dmn",
    provZh: "SecDogie",
    provEn: "SecDogie",
    provJa: "SecDogie",
    text: result.reply,
    ts: nowTimeLabel(),
    fuzzyCandidate: result.fuzzyCandidate,
    traces: [
      { title: "Local Edge Turn", detail: `elapsed=${elapsed} ms · device-local E2EE` },
      ...(result.traces || []),
    ],
  });

  renderDialogueStream();
  renderPulseCanvas();
  renderSyncInspector();
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  await persistE2EETurn(text, result.reply);
}

// ---------------------------------------------------------------------------
// Tab 2 Rendering: Living Pulse + Theme-Aware Super-Additive Topology
// (Animated ocean-current links + Amber slow-breathing Node 4 + Merge tidal wave)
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
  const xs = [95, 275, 455, 645];
  const baseY = 148;
  const recentMerge = Date.now() - state.mergeWaveAt < 1300;

  const parts = [];
  // Upper attachable node bridge arc (celadon animated dashed current)
  parts.push(
    `<path class="topo-bridge-flow" d="M ${xs[0]} 108 C 210 22, 540 22, ${xs[3]} 108" fill="none" stroke="var(--topo-bridge)" stroke-width="1.35" stroke-dasharray="6 6" />`,
  );
  parts.push(
    `<text x="380" y="34" text-anchor="middle" fill="var(--ink-muted)" font-size="11.5" font-family="var(--font-sans)">${t("topologyBridgeHint")}</text>`,
  );

  // Horizontal links between Node 1 -> 2 -> 3 -> 4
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

  // Reconnect merge expanding ripple when Node 4 reconciles back online
  if (recentMerge) {
    parts.push(
      `<circle class="topo-merge-ripple" cx="${xs[3]}" cy="${baseY}" r="42" />`,
    );
    parts.push(
      `<circle class="topo-merge-ripple" cx="${xs[3] - 95}" cy="${baseY}" r="26" style="animation-delay:0.14s;stroke:var(--coral);" />`,
    );
  }

  // Optional dynamically attached extra nodes (Node 5+)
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

  // Base 4 nodes
  baseNodes.forEach((n, idx) => {
    const bd = topo.breakdown[idx];
    const x = xs[idx];
    const isOffline = n.offlineAutonomous && !n.online;
    const pctText = bd ? `${bd.cumulativePct}%` : "--";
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
    parts.push(
      `<g class="topology-node-group" data-node-idx="${idx}">
        ${amberHalo}
        <rect class="topology-node-box" x="${x - 74}" y="${baseY - 40}" width="148" height="82" rx="15" fill="${boxFill}" stroke="${strokeCol}" stroke-width="${isOffline || idx === 0 ? "1.4" : "1.2"}" ${isOffline ? 'stroke-dasharray="5 3.5"' : ""} />
        <circle class="${isOffline ? "topo-amber-dot" : ""}" cx="${x - 56}" cy="${baseY - 21}" r="3.8" fill="${dotCol}" />
        <text x="${x - 46}" y="${baseY - 17}" fill="var(--ink)" font-size="12" font-weight="500" font-family="var(--font-sans)">${n.short}</text>
        <text x="${x + 60}" y="${baseY - 16}" text-anchor="end" fill="${isOffline ? "var(--amber)" : "var(--ink)"}" font-size="14.5" font-family="var(--font-serif)">${pctText}</text>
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
    const shortCap = g.totalMb >= 1024 ? `${gbNow.toFixed(1)} GB` : `${Math.round(g.totalMb)} MB`;
    pill.textContent = g.paused ? `Genesis · ${shortCap} ‖` : `Genesis · ${shortCap}`;
    pill.title = `${g.mountedShards} shards · ${capLabel} / ${g.budgetGb.toFixed(1)} GB · ${g.activeDomain}`;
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
          <strong style="color:${isOffline ? "var(--amber)" : "var(--ink)"};font-weight:500;">${bd ? bd.cumulativePct : topo.effectivePct}%</strong><br />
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

function toggleNode4OfflineMerge() {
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
    renderDialogueStream();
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
    provZh: "记忆整理完成",
    provEn: "Memory settled",
    provJa: "記憶の整理完了",
    zh: `刚完成一轮安静整理，压实了 5 条新记忆，原有理解保持稳定没有回退。`,
    en: `Finished a quiet consolidation pass—5 new memories settled cleanly with no regression.`,
    ja: `静かな整理を一巡終え、新しい記憶 5 件を定着しました。既存の理解に後退はありません。`,
    traces: [{ title: "Synthetic Sleep · Predictive Coding", detail: `world_model_ver -> v${state.worldModelVer} · +5 × 30 B (total ${state.anchorCount} anchors)` }],
  });
  triggerCoralVortexSync(() => {
    renderDialogueStream();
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
  applyTheme(state.theme, false);

  // Follow OS theme automatically only when user hasn't explicitly chosen one
  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener?.("change", (ev) => {
      try {
        if (localStorage.getItem(STORAGE_THEME)) return;
      } catch {
        // ignore
      }
      applyTheme(ev.matches ? "dark" : "light", false);
      renderPulseCanvas();
    });
  }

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
    showWorkspace(false);
  });

  document.getElementById("btnSaveApiKey").addEventListener("click", async () => {
    const provider = document.getElementById("apiProvider").value;
    const rawKey = document.getElementById("apiKeyInput").value;
    await saveLocalEncryptedApiKey(provider, rawKey);
    document.getElementById("apiKeyInput").value = "";
    document.getElementById("step2Modal").classList.add("hidden");
    triggerCoralVortexSync(() => updateApiKeyButton());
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
  document.getElementById("btnSyncVortex").addEventListener("click", () => {
    triggerCoralVortexSync(() => syncFromEdge());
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
  window.addEventListener("resize", () => updateTabIndicator(true), { passive: true });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => updateTabIndicator(true)).catch(() => {});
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
        state.freshStreamId = flushed[flushed.length - 1].id;
        triggerCoralVortexSync(() => renderDialogueStream());
      } else {
        renderDialogueStream();
      }
    }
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
    renderDialogueStream();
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
    triggerCoralVortexSync(() => {
      renderDialogueStream();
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
    triggerCoralVortexSync(() => {
      state.anchorCount += 1;
      refreshWireSnapshot();
      renderPulseCanvas();
      renderSyncInspector();
    });
  });
  document.getElementById("btnMergeOffline").addEventListener("click", () => toggleNode4OfflineMerge());
  document.getElementById("btnClearHistory").addEventListener("click", async () => {
    state.e2eeRecords = [];
    localStorage.removeItem(STORAGE_HISTORY);
    await renderE2EEHistory();
  });

  const params = new URLSearchParams(window.location.search);
  const demoDock = document.getElementById("demoSimDock");
  if (demoDock && params.get("demo") === "1") {
    demoDock.classList.remove("hidden");
  }

  applyLocale();

  if (params.get("onboard") === "step2") {
    showWorkspace(true);
  }
}

boot();
