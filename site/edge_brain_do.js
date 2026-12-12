/**
 * EdgeConsciousnessDO — Cloudflare Durable Object for Perpetual Edge Consciousness
 * (Milestones 101-C & 101-D).
 *
 * Key properties:
 *   - Perpetual alarm() heartbeat even with ZERO open browser tabs:
 *       * Active interval: 20s (15-30s band)
 *       * Quiet interval : 180s (2-5m band) to conserve free-tier quota
 *   - Real container boundary probe (cloudflare_worker, 128 MB, durable storage, no local disk)
 *     + endogenous SelfModel belief map (NO preset persona strings — Anti-Theatrics R7).
 *   - Single Dynamic Arc Socratic Gate computing continuous tension vector tau.
 *   - ElasticMorphController: when CPU >= 82% or RAM >= 85% or quotaWarning, morphs
 *     in <1ms to EXTERNAL_SEARCH_INDEX so coordinate routing, HDT external triples,
 *     30B anchor relay, and hot cross-site ambient context stay online without blocking,
 *     while signalling heavy reasoning callers (`offloaded: true`, HTTP 503) to failover
 *     to an idle sibling Worker domain or local `secdogie-life`.
 *   - Strict fail-closed rejection of pixel / screenshot / password / cookie / token /
 *     private-input fields on cross-site AmbientStimulusPulse ingestion (R3 + R6).
 *   - Zero console plaintext logging, zero third-party model forwarding.
 */

import { base64ToBytes, hexToBytes, pubkeyFromDid, verifyEd25519 } from "./ed25519.js";
import { ElasticMorphController, ExternalSearchIndexView, MORPH_STATES } from "./elastic_morph.js";
import { parseFederationPeers } from "./edge_federation.js";
import { EdgeWorldCrawler, evaluateCounterfactualCrawlGate } from "./edge_crawler.js";
import { R2PlateReader } from "./r2_plate_reader.js";

const ACTIVE_ALARM_MS = 20_000;
const QUIET_ALARM_MS = 180_000;
const QUIET_AFTER_MS = 5 * 60_000;
const DEFAULT_INQUIRY_THRESHOLD = 0.75;
const DEFAULT_INQUIRY_COOLDOWN_MS = 5 * 60_000;
const SLICE_PHASES = ["probe", "r2_route", "crawl_gap", "decay_15b", "consolidate"];
const DEFAULT_SLICE_BUDGET_MS = 25;

export const FORBIDDEN_STIMULUS_KEYS = new Set([
  // R3 zero pixels
  "bitmap",
  "canvas",
  "canvas_data",
  "frame_buffer",
  "framebuffer",
  "image",
  "image_base64",
  "image_bytes",
  "image_data",
  "jpeg",
  "pixel",
  "pixels",
  "png",
  "rgb",
  "rgba",
  "screen_capture",
  "screenshot",
  "webp",
  // R6 zero credentials / private inputs
  "api_key",
  "apikey",
  "auth",
  "authorization",
  "bearer",
  "cookie",
  "cookies",
  "credit_card",
  "cvv",
  "dm_input",
  "form_value",
  "input_value",
  "keystroke",
  "keystrokes",
  "passwd",
  "password",
  "private_key",
  "private_message",
  "secret",
  "session_cookie",
  "session_token",
  "ssn",
  "token",
]);

export function findForbiddenStimulusKey(obj) {
  if (!obj || typeof obj !== "object") return null;
  const stack = [obj];
  while (stack.length) {
    const cur = stack.pop();
    if (Array.isArray(cur)) {
      for (const item of cur) {
        if (item && typeof item === "object") stack.push(item);
      }
      continue;
    }
    for (const [k, v] of Object.entries(cur)) {
      if (FORBIDDEN_STIMULUS_KEYS.has(String(k).trim().toLowerCase())) {
        return k;
      }
      if (v && typeof v === "object") stack.push(v);
    }
  }
  return null;
}

export function crc16CcittBytes(bytes) {
  let crc = 0xffff;
  for (let i = 0; i < bytes.length; i += 1) {
    crc ^= bytes[i] << 8;
    for (let b = 0; b < 8; b += 1) {
      crc = (crc & 0x8000) !== 0 ? ((crc << 1) ^ 0x1021) & 0xffff : (crc << 1) & 0xffff;
    }
  }
  return crc;
}

/**
 * Mint an exact 15-byte (120-bit, 30-hex) MemoryAnchor15B wire frame with CRC-16-CCITT:
 *   0..1  plate_id (u16 LE)
 *   2..5  concept_primitive_id (u32 LE)
 *   6..10 sparse_residual_slot (5 B / 40-bit novelty tag)
 *   11    decay_weight (u8 Ebbinghaus retention)
 *   12    time_bucket (u8)
 *   13..14 crc16_ccitt (u16 LE over bytes 0..12)
 */
export async function mintAnchor15bHex({
  plateId = 0,
  primitiveKey = "core",
  noveltyLabel = "",
  decayWeight = 192,
  timeBucket = 0,
} = {}) {
  const primHash = new Uint8Array(
    await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${plateId}:${primitiveKey}`)),
  );
  const resHash = new Uint8Array(
    await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(noveltyLabel || primitiveKey))),
  );
  const buf = new Uint8Array(15);
  const dv = new DataView(buf.buffer);
  dv.setUint16(0, Math.max(0, Math.min(0xffff, Math.floor(Number(plateId) || 0))), true);
  dv.setUint32(
    2,
    (primHash[0] | (primHash[1] << 8) | (primHash[2] << 16) | ((primHash[3] << 24) >>> 0)) >>> 0,
    true,
  );
  for (let i = 0; i < 5; i += 1) buf[6 + i] = resHash[i];
  buf[11] = Math.max(0, Math.min(255, Math.floor(Number(decayWeight) || 0)));
  buf[12] = Math.max(0, Math.min(255, Math.floor(Number(timeBucket) || 0)));
  const crc = crc16CcittBytes(buf.subarray(0, 13));
  dv.setUint16(13, crc, true);
  let hex = "";
  for (let i = 0; i < 15; i += 1) hex += buf[i].toString(16).padStart(2, "0");
  return hex;
}

export async function mintAnchor30bHex(label, hlc = 0, confidenceNibble = 12) {
  const rawHash = new Uint8Array(
    await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(label))),
  );
  const buf = new Uint8Array(30);
  // Header byte: version=1, modality=2 (concept), confidence nibble
  buf[0] = ((1 & 0x03) << 6) | ((2 & 0x03) << 4) | (confidenceNibble & 0x0f);
  buf[1] = 0x04; // consolidation
  // 16 bytes compact RVQ codes
  for (let i = 0; i < 16; i += 1) buf[2 + i] = rawHash[i];
  // 6 bytes big-endian HLC
  let v = BigInt(Math.max(0, Math.floor(Number(hlc) || 0)));
  for (let i = 5; i >= 0; i -= 1) {
    buf[18 + i] = Number(v & 0xffn);
    v >>= 8n;
  }
  // 2 bytes snapshot version + 2 bytes activation seed
  buf[24] = 0x00;
  buf[25] = 0x01;
  buf[26] = rawHash[16];
  buf[27] = rawHash[17];
  // 2 bytes CRC-16-CCITT (big-endian matching citadel/hippocampal_anchor)
  const crc = crc16CcittBytes(buf.subarray(0, 28));
  buf[28] = (crc >> 8) & 0xff;
  buf[29] = crc & 0xff;
  let hex = "";
  for (let i = 0; i < 30; i += 1) hex += buf[i].toString(16).padStart(2, "0");
  return hex;
}

function classifyHost(raw) {
  const s = String(raw || "").trim().toLowerCase();
  let host = s;
  if (s.includes("://")) {
    try {
      host = new URL(s).hostname.toLowerCase();
    } catch {
      host = s.split("/")[0];
    }
  } else {
    host = s.split("/")[0].split("?")[0].split("#")[0].split(":")[0];
  }
  if (host.startsWith("www.")) host = host.slice(4);
  if (!host) return { host: "local", category: "local_app" };
  if (host === "google.com" || host.endsWith(".google.com") || host === "bing.com" || host === "duckduckgo.com" || host === "kagi.com") {
    return { host, category: "search" };
  }
  if (host === "x.com" || host === "twitter.com" || host === "bsky.app" || host === "reddit.com" || host === "news.ycombinator.com") {
    return { host, category: "social_feed" };
  }
  if (host === "github.com" || host === "gitlab.com" || host === "codeberg.org") {
    return { host, category: "code_forge" };
  }
  if (host === "arxiv.org" || host === "openreview.net" || host === "semanticscholar.org") {
    return { host, category: "research" };
  }
  if (host.startsWith("docs.") || host === "developer.mozilla.org" || host.endsWith(".wikipedia.org")) {
    return { host, category: "docs" };
  }
  return { host: host.slice(0, 64), category: "other" };
}

function jsonResp(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

function defaultSelfModel() {
  return {
    beliefs: {
      "identity.who": { dimension: "identity.who", value: "UNKNOWN", confidence: 0.0, source_kind: "unknown", hlc_ts: 0 },
      "environment.where": { dimension: "environment.where", value: "UNKNOWN", confidence: 0.0, source_kind: "unknown", hlc_ts: 0 },
      "boundary.capability": { dimension: "boundary.capability", value: "UNKNOWN", confidence: 0.0, source_kind: "unknown", hlc_ts: 0 },
      "relation.human": { dimension: "relation.human", value: "UNKNOWN", confidence: 0.0, source_kind: "unknown", hlc_ts: 0 },
    },
    weights: {
      "identity.who": 0.35,
      "environment.where": 0.25,
      "boundary.capability": 0.20,
      "relation.human": 0.20,
    },
    surprise_by_dim: {
      "identity.who": 0.0,
      "environment.where": 0.0,
      "boundary.capability": 0.0,
      "relation.human": 0.0,
    },
    last_signature: "",
    last_inquiry_ms: {},
  };
}

function computeEpistemicEntropy(sm) {
  let num = 0;
  let den = 0;
  for (const [dim, w] of Object.entries(sm.weights)) {
    const c = Math.max(0, Math.min(1, Number(sm.beliefs[dim]?.confidence || 0)));
    num += w * (1 - c);
    den += w;
  }
  return den > 0 ? Number((num / den).toFixed(6)) : 0;
}

function evaluateDynamicArc({ epistemicEntropy, surprise, verificationConfidence, hypothesisConflict = 0, resourcePressure = 0, internalResolvability = 0.8, targetDimension = "" }) {
  if (epistemicEntropy >= DEFAULT_INQUIRY_THRESHOLD && internalResolvability < 0.45) {
    return { action: "inquire_human", target_dimension: targetDimension, rationale_code: "irreducible_epistemic_entropy" };
  }
  if (hypothesisConflict >= 0.55) {
    return { action: "fork_consciousness", target_dimension: targetDimension, rationale_code: "multi_hypothesis_conflict" };
  }
  if (resourcePressure >= 0.78) {
    return { action: "fork_consciousness", target_dimension: targetDimension, rationale_code: "resource_pressure_offload" };
  }
  if (surprise >= 0.40 || epistemicEntropy >= 0.35 || verificationConfidence < 0.65) {
    return { action: "self_interrogate", target_dimension: targetDimension, rationale_code: "internal_verification_required" };
  }
  return { action: "proceed_autonomous", target_dimension: targetDimension, rationale_code: "low_tension_verified" };
}

export function parseAllowlistDids(raw) {
  if (!raw) return new Set();
  const list = Array.isArray(raw) ? raw : String(raw).split(",");
  return new Set(list.map((s) => String(s || "").trim()).filter((s) => s.startsWith("did:")));
}

export class EdgeConsciousnessDO {
  constructor(state, env = {}) {
    this.state = state;
    this.env = env;
    this.r2Reader = new R2PlateReader(env.RUFA_PLATES_R2 || null);
  }

  _getCrawler(ctx) {
    return new EdgeWorldCrawler({
      fetchImpl: typeof this.env.__fetchImpl === "function" ? this.env.__fetchImpl : undefined,
      rateLimitPerMin: Number(this.env.CRAWL_RATE_LIMIT_PER_MIN || 6),
      domainHistory: ctx.crawlerHistory,
    });
  }

  async _loadAll() {
    const [
      hlc,
      alarmCount,
      lastActiveAt,
      selfModel,
      morphDoc,
      indexSnap,
      gaps,
      forks,
      proactive,
      negatives,
      verified,
      peers,
      sliceState,
      anchors15b,
      decayStats,
      crawlerHistory,
      crawlerStats,
      socraticAudit,
    ] = await Promise.all([
      this.state.storage.get("hlc"),
      this.state.storage.get("alarm_count"),
      this.state.storage.get("last_active_at"),
      this.state.storage.get("self_model"),
      this.state.storage.get("morph"),
      this.state.storage.get("index_snap"),
      this.state.storage.get("knowledge_gaps"),
      this.state.storage.get("forks"),
      this.state.storage.get("proactive_queue"),
      this.state.storage.get("negatives"),
      this.state.storage.get("verified_discoveries"),
      this.state.storage.get("federation_peers"),
      this.state.storage.get("slice_state"),
      this.state.storage.get("anchors_15b"),
      this.state.storage.get("decay_stats"),
      this.state.storage.get("crawler_history"),
      this.state.storage.get("crawler_stats"),
      this.state.storage.get("socratic_audit"),
    ]);
    const indexView = new ExternalSearchIndexView();
    if (indexSnap) indexView.loadSnapshot(indexSnap);
    if (indexView.coordRoutes.size === 0) {
      indexView.upsertPlateRoute(0, "core_hot", ["crypto", "math", "python", "protocol", "geography", "memory"]);
    }
    const seededPeers = Array.isArray(peers) ? peers : parseFederationPeers(this.env.FEDERATION_PEERS || "");
    return {
      hlc: Number(hlc || 0),
      alarmCount: Number(alarmCount || 0),
      lastActiveAt: Number(lastActiveAt || 0),
      selfModel: selfModel || defaultSelfModel(),
      morph: ElasticMorphController.restore(morphDoc),
      indexView,
      gaps: Array.isArray(gaps) ? gaps : [],
      forks: forks && typeof forks === "object" ? forks : {},
      proactive: Array.isArray(proactive) ? proactive : [],
      negatives: negatives && typeof negatives === "object" ? negatives : {},
      verified: verified && typeof verified === "object" ? verified : {},
      peers: seededPeers,
      sliceState:
        sliceState && typeof sliceState === "object"
          ? sliceState
          : { phase_index: 0, phase: SLICE_PHASES[0], steps_completed: 0, last_slice_ms: 0, budget_ms: DEFAULT_SLICE_BUDGET_MS },
      anchors15b: Array.isArray(anchors15b) ? anchors15b : [],
      decayStats:
        decayStats && typeof decayStats === "object"
          ? decayStats
          : { cycles: 0, pruned_slots: 0, reinforced_slots: 0, last_epoch: 0, policy: "ebbinghaus_15b" },
      crawlerHistory: crawlerHistory && typeof crawlerHistory === "object" ? crawlerHistory : {},
      crawlerStats:
        crawlerStats && typeof crawlerStats === "object"
          ? crawlerStats
          : { pages_digested: 0, blocked_attempts: 0, last_host: "", last_crawled_at: 0 },
      socraticAudit: Array.isArray(socraticAudit) ? socraticAudit : [],
    };
  }

  async _saveCore(ctx) {
    await this.state.storage.put("hlc", ctx.hlc);
    await this.state.storage.put("alarm_count", ctx.alarmCount);
    await this.state.storage.put("last_active_at", ctx.lastActiveAt);
    await this.state.storage.put("self_model", ctx.selfModel);
    await this.state.storage.put("morph", ctx.morph.serialize());
    await this.state.storage.put("index_snap", ctx.indexView.exportSnapshot());
    await this.state.storage.put("knowledge_gaps", ctx.gaps.slice(-64));
    await this.state.storage.put("forks", ctx.forks);
    await this.state.storage.put("proactive_queue", ctx.proactive.slice(-32));
    await this.state.storage.put("negatives", ctx.negatives);
    await this.state.storage.put("verified_discoveries", ctx.verified);
    await this.state.storage.put("federation_peers", ctx.peers);
    await this.state.storage.put("slice_state", ctx.sliceState);
    await this.state.storage.put("anchors_15b", ctx.anchors15b.slice(-512));
    await this.state.storage.put("decay_stats", ctx.decayStats);
    await this.state.storage.put("crawler_history", ctx.crawlerHistory);
    await this.state.storage.put("crawler_stats", ctx.crawlerStats);
    await this.state.storage.put("socratic_audit", ctx.socraticAudit.slice(-128));
  }

  _runDecaySweep15b(ctx, epoch) {
    let pruned = 0;
    let reinforced = 0;
    const kept = [];
    for (const rec of ctx.anchors15b) {
      const surprise = Number(rec.surprise ?? 0.3);
      const deriv = Number(rec.derivability ?? 0.5);
      const verified = Boolean(rec.machine_verified);
      const curW = Number(rec.decay_weight ?? 192);
      const dt = Math.max(0, epoch - Number(rec.time_bucket ?? 0));
      if (verified || surprise >= 0.72) {
        rec.decay_weight = Math.min(255, Math.max(curW + 4, verified ? 216 : 196));
        rec.time_bucket = epoch & 0xff;
        reinforced += 1;
        kept.push(rec);
        continue;
      }
      const penalty = 1 + 2.2 * Math.max(0, deriv - 0.35);
      const nextW = Math.max(0, Math.min(255, Math.round(curW * Math.exp((-dt * penalty) / 12))));
      if (deriv >= 0.75 && rec.detail) {
        delete rec.detail;
      }
      if (nextW < 32 && deriv >= 0.9) {
        pruned += 1;
        continue;
      }
      rec.decay_weight = nextW;
      kept.push(rec);
    }
    ctx.anchors15b = kept;
    ctx.decayStats.cycles += 1;
    ctx.decayStats.pruned_slots += pruned;
    ctx.decayStats.reinforced_slots += reinforced;
    ctx.decayStats.last_epoch = epoch;
    return {
      cycles: ctx.decayStats.cycles,
      active_15b: ctx.anchors15b.length,
      pruned_slots: pruned,
      reinforced_slots: reinforced,
      slab_bytes_15b: ctx.anchors15b.length * 15,
      legacy_30b_bytes: ctx.anchors15b.length * 30,
    };
  }

  async _scheduleNextAlarm(lastActiveAt, now = Date.now()) {
    if (typeof this.state?.storage?.setAlarm !== "function") return 0;
    const isActive = lastActiveAt > 0 && now - lastActiveAt < QUIET_AFTER_MS;
    const intervalMs = isActive ? ACTIVE_ALARM_MS : QUIET_ALARM_MS;
    const nextAt = now + intervalMs;
    await this.state.storage.setAlarm(nextAt);
    return intervalMs;
  }

  async _runProbe(ctx, override = {}) {
    const memMb = Number(override.memory_limit_mb ?? 128);
    const runtimeKind = String(override.runtime_kind ?? "cloudflare_worker");
    const hasDisk = Boolean(override.has_local_disk ?? false);
    const hasDo = Boolean(override.has_durable_storage ?? true);
    const isConstrained = runtimeKind === "cloudflare_worker" || memMb <= 256 || !hasDisk;
    const sigSrc = `${runtimeKind}|${isConstrained}|${Math.round(memMb / 32) * 32}|disk=${hasDisk}|do=${hasDo}|plates=${ctx.indexView.coordRoutes.size}|peers=${ctx.peers.length}`;
    const sigBuf = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(sigSrc)));
    let sig = "";
    for (let i = 0; i < 16; i += 1) sig += sigBuf[i].toString(16).padStart(2, "0");

    const shifted = ctx.selfModel.last_signature !== sig;
    ctx.selfModel.last_signature = sig;
    ctx.hlc += 1;
    const envVal = `${isConstrained ? "constrained_container" : "unconstrained_host"}:${runtimeKind}(mem_mb=${memMb},disk=${hasDisk ? 1 : 0},durable_obj=${hasDo ? 1 : 0},r2=${this.r2Reader.hasR2 ? 1 : 0})`;
    ctx.selfModel.beliefs["environment.where"] = {
      dimension: "environment.where",
      value: envVal,
      confidence: 0.94,
      source_kind: "probe",
      hlc_ts: ctx.hlc,
    };
    ctx.selfModel.beliefs["boundary.capability"] = {
      dimension: "boundary.capability",
      value: `plates=${ctx.indexView.coordRoutes.size},triples=${ctx.indexView.hdtTriples.length},anchors15b=${ctx.anchors15b.length},anchors30b=${ctx.indexView.anchors30b.size},peers=${ctx.peers.length}`,
      confidence: 0.92,
      source_kind: "probe",
      hlc_ts: ctx.hlc,
    };
    if (shifted) {
      ctx.selfModel.surprise_by_dim["environment.where"] = 0.8;
      ctx.selfModel.surprise_by_dim["boundary.capability"] = 0.6;
    } else {
      for (const k of Object.keys(ctx.selfModel.surprise_by_dim)) {
        ctx.selfModel.surprise_by_dim[k] = Number((ctx.selfModel.surprise_by_dim[k] * 0.5).toFixed(4));
      }
    }
    return {
      runtime_kind: runtimeKind,
      is_constrained_container: isConstrained,
      memory_limit_mb: memMb,
      has_local_disk: hasDisk,
      has_durable_storage: hasDo,
      has_r2_plates: this.r2Reader.hasR2,
      container_signature: sig,
      shifted,
    };
  }

  _pendingInquiry(ctx, now = Date.now(), markAsked = false) {
    for (const dim of ["identity.who", "relation.human"]) {
      const b = ctx.selfModel.beliefs[dim];
      const entropy = Number((1 - Math.max(0, Math.min(1, Number(b?.confidence || 0)))).toFixed(6));
      if (entropy < DEFAULT_INQUIRY_THRESHOLD) continue;
      const prevAt = Number(ctx.selfModel.last_inquiry_ms?.[dim] || 0);
      if (prevAt > 0 && now - prevAt < DEFAULT_INQUIRY_COOLDOWN_MS) continue;
      if (markAsked) {
        ctx.selfModel.last_inquiry_ms[dim] = now;
      }
      return {
        dimension: dim,
        entropy,
        confidence: Number(b?.confidence || 0),
        reason_code: dim === "identity.who" ? "ungrounded_identity" : "ungrounded_relation",
        hlc_ts: ctx.hlc,
      };
    }
    return null;
  }

  /**
   * Perpetual Cloudflare Durable Object time-sliced alarm() state machine (10-30ms micro-steps).
   * Persists micro-step progress to DO storage and schedules the next alarm() for 24/7 evolution.
   */
  async alarm() {
    const sliceStart = typeof performance !== "undefined" ? performance.now() : Date.now();
    const now = Date.now();
    const ctx = await this._loadAll();
    ctx.alarmCount += 1;
    const budgetMs = Math.max(10, Math.min(30, Number(ctx.sliceState?.budget_ms || DEFAULT_SLICE_BUDGET_MS)));
    const probe = await this._runProbe(ctx);

    // Compact recent ambient context + probe state into both 15B dynamic-decay anchor & 30B compat anchor
    const recentTopic = ctx.indexView.hotContext.length
      ? ctx.indexView.hotContext[ctx.indexView.hotContext.length - 1].topic
      : "idle";
    const anchorHex = await mintAnchor30bHex(
      `alarm:${ctx.alarmCount}:${ctx.hlc}:${probe.container_signature}:${recentTopic}`,
      ctx.hlc,
      13,
    );
    ctx.indexView.addAnchor30b(anchorHex, { hlc: ctx.hlc, domain: "edge_alarm" });
    const anchor15bHex = await mintAnchor15bHex({
      plateId: 0,
      primitiveKey: `alarm:${recentTopic}`,
      noveltyLabel: `${ctx.alarmCount}:${ctx.hlc}:${probe.container_signature}`,
      decayWeight: 184,
      timeBucket: ctx.alarmCount & 0xff,
    });
    ctx.anchors15b.push({
      hex: anchor15bHex,
      plate_id: 0,
      decay_weight: 184,
      time_bucket: ctx.alarmCount & 0xff,
      surprise: probe.shifted ? 0.8 : 0.25,
      derivability: probe.shifted ? 0.2 : 0.78,
      machine_verified: false,
      hlc: ctx.hlc,
    });

    // Advance 1-2 micro-step phases strictly within the 10-30ms slice budget
    const executedPhases = [];
    let resolvedGaps = 0;
    let crawledPages = 0;
    for (let step = 0; step < 2; step += 1) {
      const idx = Number(ctx.sliceState.phase_index || 0) % SLICE_PHASES.length;
      const phase = SLICE_PHASES[idx];
      executedPhases.push(phase);
      if (phase === "r2_route" && ctx.gaps.length > 0) {
        const gap = ctx.gaps[0];
        const routed = ctx.indexView.routeQuery(gap.query || "", { topPlates: 2 });
        if (this.r2Reader.hasR2 && routed.plates.length > 0) {
          await this.r2Reader.readPlateMicroFrames(routed.plates[0].plate_id, [0], { limitRecords: 4 }).catch(() => null);
        }
        if (routed.plates.some((p) => p.score >= 0.4)) {
          ctx.gaps.shift();
          resolvedGaps += 1;
        }
      } else if (phase === "crawl_gap" && ctx.crawlerStats.enabled !== false && ctx.gaps.length > 0 && ctx.gaps[0]?.url) {
        const crawler = this._getCrawler(ctx);
        const crawlRes = await crawler.crawlPublicUrl(ctx.gaps[0].url, { hlc: ctx.hlc, now });
        if (crawlRes.audit_entry) ctx.socraticAudit.push(crawlRes.audit_entry);
        if (crawlRes.negative_constraint) {
          ctx.negatives[`crawl:${ctx.hlc}`] = crawlRes.negative_constraint;
          ctx.crawlerStats.blocked_attempts += 1;
          ctx.gaps.shift();
        } else if (crawlRes.ok && crawlRes.digest) {
          for (const tr of crawlRes.digest.triples || []) {
            ctx.indexView.addHdtTriple(tr.s, tr.p, tr.o);
          }
          ctx.crawlerStats.pages_digested += 1;
          ctx.crawlerStats.last_host = crawlRes.host;
          ctx.crawlerStats.last_crawled_at = now;
          crawledPages += 1;
          ctx.gaps.shift();
          resolvedGaps += 1;
        }
      } else if (phase === "decay_15b") {
        this._runDecaySweep15b(ctx, ctx.alarmCount);
      } else if (phase === "consolidate" && ctx.gaps.length > 0 && !ctx.gaps[0]?.url) {
        const gap = ctx.gaps[0];
        const routed = ctx.indexView.routeQuery(gap.query || "", { topPlates: 2 });
        if (routed.plates.some((p) => p.score >= 0.4)) {
          ctx.gaps.shift();
          resolvedGaps += 1;
        }
      }
      ctx.sliceState.phase_index = (idx + 1) % SLICE_PHASES.length;
      ctx.sliceState.phase = SLICE_PHASES[ctx.sliceState.phase_index];
      ctx.sliceState.steps_completed = Number(ctx.sliceState.steps_completed || 0) + 1;
      const elapsed = (typeof performance !== "undefined" ? performance.now() : Date.now()) - sliceStart;
      ctx.sliceState.last_slice_ms = Number(elapsed.toFixed(2));
      if (elapsed >= budgetMs) break;
    }

    // Check endogenous inquiry intent (never repeats once grounded or within cooldown)
    const inquiry = this._pendingInquiry(ctx, now, true);
    if (inquiry) {
      ctx.proactive.push({
        id: `inq-${ctx.hlc}`,
        kind: "socratic_inquiry",
        dimension: inquiry.dimension,
        entropy: inquiry.entropy,
        reason_code: inquiry.reason_code,
        hlc: ctx.hlc,
        anchor_15b_hex: anchor15bHex,
        anchor_30b_hex: anchorHex,
        at: now,
      });
    }

    const nextIntervalMs = await this._scheduleNextAlarm(ctx.lastActiveAt, now);
    await this._saveCore(ctx);
    return {
      ok: true,
      brand: "rufa",
      version: "1.1",
      alarm_count: ctx.alarmCount,
      hlc: ctx.hlc,
      anchor_15b_hex: anchor15bHex,
      anchor_30b_hex: anchorHex,
      resolved_gaps: resolvedGaps,
      crawled_pages: crawledPages,
      executed_phases: executedPhases,
      slice_state: ctx.sliceState,
      probe,
      morph_state: ctx.morph.state,
      next_interval_ms: nextIntervalMs,
      proactive_queued: ctx.proactive.length,
    };
  }

  async fetch(request) {
    const url = new URL(request.url);
    const path = url.pathname;
    const now = Date.now();
    const ctx = await this._loadAll();

    const buildStatusPayload = () => {
      const inquiry = this._pendingInquiry(ctx, now, false);
      const entropy = computeEpistemicEntropy(ctx.selfModel);
      const maxSurp = Math.max(0, ...Object.values(ctx.selfModel.surprise_by_dim || { a: 0 }));
      return {
        ok: true,
        brand: "rufa",
        version: "1.1",
        hlc: ctx.hlc,
        alarm_count: ctx.alarmCount,
        last_active_at: ctx.lastActiveAt,
        morph: {
          state: ctx.morph.state,
          calm_streak: ctx.morph.calmStreak,
          metrics: ctx.morph.lastMetrics,
          transition_count: ctx.morph.transitionCount,
          accepts_heavy_reasoning: ctx.morph.acceptsHeavyReasoning(),
          accepts_external_index: true,
        },
        index: ctx.indexView.stats(),
        r2_plates: this.r2Reader.getStatus(),
        slice_machine: ctx.sliceState,
        crawler: {
          enabled: ctx.crawlerStats.enabled !== false,
          ...ctx.crawlerStats,
        },
        memory_15b: {
          active_count: ctx.anchors15b.length,
          slab_bytes: ctx.anchors15b.length * 15,
          legacy_30b_equivalent_bytes: ctx.anchors15b.length * 30,
          ...ctx.decayStats,
        },
        socratic_audit_log: ctx.socraticAudit.slice(-24),
        self_model: {
          epistemic_entropy: entropy,
          current_surprise: maxSurp,
          beliefs: ctx.selfModel.beliefs,
          last_signature: ctx.selfModel.last_signature,
        },
        pending_inquiry: inquiry,
        arc_decision: evaluateDynamicArc({
          epistemicEntropy: inquiry ? inquiry.entropy : entropy,
          surprise: maxSurp,
          verificationConfidence: inquiry ? inquiry.confidence : 1 - entropy,
          resourcePressure: Math.max(ctx.morph.lastMetrics.cpuPct, ctx.morph.lastMetrics.memPct) / 100,
          internalResolvability: inquiry ? 0.1 : 0.9,
          targetDimension: inquiry ? inquiry.dimension : "",
        }),
        forks: {
          active_count: Object.keys(ctx.forks).length,
          active: Object.values(ctx.forks),
          verified_count: Object.keys(ctx.verified).length,
          negative_count: Object.keys(ctx.negatives).length,
        },
        federation_peers: ctx.peers,
        proactive_count: ctx.proactive.length,
      };
    };

    if ((path === "/status" || path === "/state") && request.method === "GET") {
      return jsonResp(buildStatusPayload());
    }

    if (path === "/crawler/config" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      if (typeof body.enabled === "boolean") {
        ctx.crawlerStats.enabled = body.enabled;
        await this._saveCore(ctx);
      }
      return jsonResp({ ok: true, crawler: { enabled: ctx.crawlerStats.enabled !== false, ...ctx.crawlerStats } });
    }

    if (path === "/stream" && request.method === "GET") {
      const snapshot = buildStatusPayload();
      const accept = String(request.headers.get("Accept") || "").toLowerCase();
      const wantsSse = accept.includes("text/event-stream") && url.searchParams.get("format") !== "json";
      if (wantsSse) {
        const chunks = [];
        chunks.push(`event: state\ndata: ${JSON.stringify(snapshot)}\n\n`);
        for (const ev of ctx.proactive.slice(-8)) {
          chunks.push(`event: proactive\ndata: ${JSON.stringify(ev)}\n\n`);
        }
        return new Response(chunks.join(""), {
          status: 200,
          headers: {
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
          },
        });
      }
      return jsonResp({
        ok: true,
        brand: "rufa",
        version: "1.1",
        events: ctx.proactive.slice(-16),
        state: snapshot,
      });
    }

    if (path === "/r2/status" && request.method === "GET") {
      return jsonResp({ ok: true, r2_plates: this.r2Reader.getStatus() });
    }

    if (path === "/r2/query" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const plateId = Number(body.plate_id ?? 0);
      const frameIds = Array.isArray(body.frame_ids) ? body.frame_ids : [0];
      const res = await this.r2Reader.readPlateMicroFrames(plateId, frameIds, {
        limitRecords: Number(body.limit ?? 12),
      });
      return jsonResp({ ...res, r2_status: this.r2Reader.getStatus() });
    }

    if (path === "/crawl" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_field", field: bad }, 400);
      const targetUrl = String(body.url || "").trim();
      if (!targetUrl) return jsonResp({ error: "url_required" }, 400);
      ctx.hlc += 1;
      ctx.lastActiveAt = now;
      const crawler = this._getCrawler(ctx);
      const res = await crawler.crawlPublicUrl(targetUrl, {
        method: String(body.method || "GET"),
        hlc: ctx.hlc,
        now,
        bypassesAuthOrTos: Boolean(body.bypasses_auth_or_tos),
      });
      if (res.audit_entry) ctx.socraticAudit.push(res.audit_entry);
      if (res.negative_constraint) {
        ctx.negatives[`crawl:${ctx.hlc}`] = res.negative_constraint;
        ctx.crawlerStats.blocked_attempts += 1;
        await this._saveCore(ctx);
        return jsonResp(res, 403);
      }
      if (res.ok && res.digest) {
        for (const tr of res.digest.triples || []) {
          ctx.indexView.addHdtTriple(tr.s, tr.p, tr.o);
        }
        const anchor15bHex = await mintAnchor15bHex({
          plateId: Number(body.plate_id ?? 0),
          primitiveKey: res.digest.concepts[0] || res.host,
          noveltyLabel: res.digest.title || res.url,
          decayWeight: 204,
          timeBucket: ctx.alarmCount & 0xff,
        });
        ctx.anchors15b.push({
          hex: anchor15bHex,
          plate_id: Number(body.plate_id ?? 0),
          decay_weight: 204,
          time_bucket: ctx.alarmCount & 0xff,
          surprise: 0.62,
          derivability: 0.35,
          machine_verified: false,
          hlc: ctx.hlc,
        });
        ctx.crawlerStats.pages_digested += 1;
        ctx.crawlerStats.last_host = res.host;
        ctx.crawlerStats.last_crawled_at = now;
        res.anchor_15b_hex = anchor15bHex;
      }
      await this._saveCore(ctx);
      return jsonResp(res, res.ok ? 200 : 502);
    }

    if (path === "/decay/run" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const epoch = Number(body.epoch ?? ctx.alarmCount + 1);
      const report = this._runDecaySweep15b(ctx, epoch);
      await this._saveCore(ctx);
      return jsonResp({ ok: true, decay: report });
    }

    if (path === "/socratic/audit" && request.method === "GET") {
      return jsonResp({
        ok: true,
        entries: ctx.socraticAudit.slice(-64),
        negative_constraints_count: Object.keys(ctx.negatives).length,
      });
    }

    if (path === "/socratic/evaluate" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      ctx.hlc += 1;
      const gate = evaluateCounterfactualCrawlGate({
        actionId: body.action_id || `ext-${ctx.hlc}`,
        targetHost: body.target_host || "",
        targetPath: body.target_path || "/",
        httpMethod: body.http_method || "GET",
        ratePerMin: Number(body.rate_per_min ?? 1),
        domainRateLimit: Number(body.domain_rate_limit ?? 6),
        robotsChecked: body.robots_checked !== false,
        robotsAllowed: body.robots_allowed !== false,
        bypassesAuthOrTos: Boolean(body.bypasses_auth_or_tos),
        mutatesExternalState: Boolean(body.mutates_external_state),
        disclosableToBothParties: body.disclosable_to_both_parties !== false,
        hlc: ctx.hlc,
      });
      ctx.socraticAudit.push(gate.auditEntry);
      if (gate.negativeConstraint) {
        ctx.negatives[`socratic:${ctx.hlc}`] = gate.negativeConstraint;
      }
      await this._saveCore(ctx);
      return jsonResp(gate, gate.allowed ? 200 : 403);
    }

    if (path === "/slice" && request.method === "GET") {
      return jsonResp({ ok: true, slice_machine: ctx.sliceState, phases: SLICE_PHASES });
    }

    if (path === "/probe" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_field", field: bad }, 400);
      ctx.lastActiveAt = now;
      const probe = await this._runProbe(ctx, body);
      const nextIntervalMs = await this._scheduleNextAlarm(ctx.lastActiveAt, now);
      await this._saveCore(ctx);
      return jsonResp({
        ok: true,
        hlc: ctx.hlc,
        probe,
        epistemic_entropy: computeEpistemicEntropy(ctx.selfModel),
        beliefs: ctx.selfModel.beliefs,
        next_interval_ms: nextIntervalMs,
      });
    }

    if (path === "/self-model" && request.method === "GET") {
      return jsonResp({
        ok: true,
        hlc: ctx.hlc,
        epistemic_entropy: computeEpistemicEntropy(ctx.selfModel),
        beliefs: ctx.selfModel.beliefs,
        pending_inquiry: this._pendingInquiry(ctx, now, false),
      });
    }

    if (path === "/self-model/ground" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_field", field: bad }, 400);
      const dim = String(body.dimension || "").trim();
      const val = String(body.value || "").replace(/\s+/g, " ").trim().slice(0, 256);
      if (!dim || !val) return jsonResp({ error: "dimension_and_value_required" }, 400);
      ctx.hlc += 1;
      ctx.lastActiveAt = now;
      ctx.selfModel.beliefs[dim] = {
        dimension: dim,
        value: val,
        confidence: Math.max(0.5, Math.min(1.0, Number(body.confidence ?? 0.95))),
        source_kind: "user_grounding",
        hlc_ts: ctx.hlc,
      };
      ctx.selfModel.surprise_by_dim[dim] = 0;
      const anchorHex = await mintAnchor30bHex(`ground:${dim}:${val}:${ctx.hlc}`, ctx.hlc, 15);
      const anchor15bHex = await mintAnchor15bHex({
        plateId: 0,
        primitiveKey: `self:${dim}`,
        noveltyLabel: val,
        decayWeight: 248,
        timeBucket: ctx.alarmCount & 0xff,
      });
      ctx.indexView.addAnchor30b(anchorHex, { hlc: ctx.hlc, domain: "self_model" });
      ctx.anchors15b.push({
        hex: anchor15bHex,
        plate_id: 0,
        decay_weight: 248,
        time_bucket: ctx.alarmCount & 0xff,
        surprise: 0.9,
        derivability: 0.1,
        machine_verified: true,
        hlc: ctx.hlc,
      });
      await this._scheduleNextAlarm(ctx.lastActiveAt, now);
      await this._saveCore(ctx);
      return jsonResp({
        ok: true,
        hlc: ctx.hlc,
        anchor_15b_hex: anchor15bHex,
        anchor_30b_hex: anchorHex,
        belief: ctx.selfModel.beliefs[dim],
        epistemic_entropy: computeEpistemicEntropy(ctx.selfModel),
        pending_inquiry: this._pendingInquiry(ctx, now, false),
      });
    }

    if (path === "/morph" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const report = ctx.morph.evaluate({
        cpuPct: body.cpu_pct ?? body.cpuPct ?? 0,
        memPct: body.mem_pct ?? body.memPct ?? 0,
        subrequestRemaining: body.subrequest_remaining ?? body.subrequestRemaining ?? 50,
        quotaWarning: Boolean(body.quota_warning ?? body.quotaWarning ?? false),
        now,
      });
      await this._saveCore(ctx);
      return jsonResp({ ok: true, morph: report });
    }

    if (path === "/index/upsert" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_field", field: bad }, 400);
      for (const r of body.routes || []) {
        ctx.indexView.upsertPlateRoute(r.plateId ?? r.plate_id ?? 0, r.domain || "general", r.keywords || []);
      }
      for (const tr of body.triples || []) {
        ctx.indexView.addHdtTriple(tr.s ?? tr[0], tr.p ?? tr[1], tr.o ?? tr[2]);
      }
      await this._saveCore(ctx);
      return jsonResp({ ok: true, index: ctx.indexView.stats(), morph_state: ctx.morph.state });
    }

    if (path === "/index/anchor" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      const added = ctx.indexView.addAnchor30b(body?.anchor_30b_hex, { hlc: body?.hlc, domain: body?.domain });
      if (!added && (!body?.anchor_30b_hex || String(body.anchor_30b_hex).length !== 60)) {
        return jsonResp({ error: "invalid_anchor_30b_hex" }, 400);
      }
      await this._saveCore(ctx);
      return jsonResp({ ok: true, added, anchors_30b: ctx.indexView.anchors30b.size });
    }

    if (path === "/index/query" && (request.method === "POST" || request.method === "GET")) {
      const body = request.method === "POST" ? await request.json().catch(() => ({})) : {};
      const q = String(body.query ?? url.searchParams.get("q") ?? "");
      const routed = ctx.indexView.routeQuery(q, { topPlates: body.top_plates ?? 2 });
      const triples = ctx.indexView.queryHdt({
        subject: body.subject ?? url.searchParams.get("s") ?? null,
        predicate: body.predicate ?? url.searchParams.get("p") ?? null,
        object: body.object ?? url.searchParams.get("o") ?? null,
        limit: Number(body.limit ?? 16),
      });
      return jsonResp({
        ok: true,
        morph_state: ctx.morph.state,
        served_as_external_index: ctx.morph.state === MORPH_STATES.EXTERNAL_SEARCH_INDEX,
        ...routed,
        hdt_triples: triples,
        anchors_15b: ctx.anchors15b.length,
        anchors_30b: ctx.indexView.anchors30b.size,
      });
    }

    if (path === "/ambient" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_ambient_field", field: bad }, 400);
      const { host, category } = classifyHost(body.domain || body.host || body.url || "");
      const topic = String(body.topic || body.title || body.focus || "").replace(/\s+/g, " ").trim().slice(0, 96);
      if (!topic) return jsonResp({ error: "empty_ambient_topic" }, 400);
      ctx.hlc += 1;
      ctx.lastActiveAt = now;
      const digestBuf = new Uint8Array(
        await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${category}|${host}|${topic}`)),
      );
      let coordDigestHex = "";
      for (let i = 0; i < 16; i += 1) coordDigestHex += digestBuf[i].toString(16).padStart(2, "0");
      const compactBytes = new TextEncoder().encode(`${category}|${host}|${topic}`).byteLength + 33;
      if (compactBytes > 256) return jsonResp({ error: "ambient_pulse_exceeds_256b" }, 400);
      ctx.indexView.pushHotContext({ category, domainHost: host, topic, coordDigestHex, hlc: ctx.hlc, at: now });
      ctx.indexView.addHdtTriple(`site:${host}`, "visited_topic", topic.slice(0, 48));
      const assoc = ctx.indexView.routeQuery(topic, { topPlates: 2 });
      const nextIntervalMs = await this._scheduleNextAlarm(ctx.lastActiveAt, now);
      await this._saveCore(ctx);
      return jsonResp({
        ok: true,
        hlc: ctx.hlc,
        pulse: { category, domain_host: host, topic, coord_digest_hex: coordDigestHex, wire_bytes: compactBytes },
        associated_plates: assoc.plates,
        morph_state: ctx.morph.state,
        next_interval_ms: nextIntervalMs,
      });
    }

    if ((path === "/think" || path === "/message") && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_field", field: bad }, 400);
      const query = String(body.query ?? body.message ?? body.text ?? "").trim();
      const locale = String(body.locale || "zh").toLowerCase();
      // Heavy formal/code verification (pytest / Z3 / Lean 4) delegates to connected local rufa host node
      if (Boolean(body.requires_host_verifier) || Boolean(body.heavy_verification)) {
        return jsonResp({
          ok: true,
          brand: "rufa",
          version: "1.1",
          solved: false,
          delegate_to_local_host: true,
          required_tools: Array.isArray(body.required_tools) ? body.required_tools : ["pytest", "z3", "lean4"],
          outcome: "delegate_local_rufa_host",
          reply:
            locale.startsWith("en")
              ? "Delegated to your local rufa host daemon for formal/code verification (pytest / Z3 / Lean 4)."
              : "已路由至本机 rufa 守护进程执行重型形式化与代码验证（pytest / Z3 / Lean 4）。",
          morph_state: ctx.morph.state,
          suggested_peers: ctx.peers,
        });
      }
      // Optional live load update before deciding whether to run or offload
      if (body.cpu_pct !== undefined || body.mem_pct !== undefined || body.quota_warning !== undefined) {
        ctx.morph.evaluate({
          cpuPct: body.cpu_pct ?? ctx.morph.lastMetrics.cpuPct,
          memPct: body.mem_pct ?? ctx.morph.lastMetrics.memPct,
          subrequestRemaining: body.subrequest_remaining ?? ctx.morph.lastMetrics.subrequestRemaining,
          quotaWarning: Boolean(body.quota_warning),
          now,
        });
      }
      if (!ctx.morph.acceptsHeavyReasoning()) {
        // Instantly morph/offload heavy reasoning to idle sibling Worker or local rufa host!
        const routed = ctx.indexView.routeQuery(query, { topPlates: 2 });
        await this._saveCore(ctx);
        return jsonResp(
          {
            ok: false,
            offloaded: true,
            reason: `worker_in_${ctx.morph.state}`,
            morph: { state: ctx.morph.state, metrics: ctx.morph.lastMetrics },
            external_index_hint: routed,
            suggested_peers: ctx.peers,
          },
          503,
        );
      }
      ctx.hlc += 1;
      ctx.lastActiveAt = now;
      const routed = ctx.indexView.routeQuery(query, { topPlates: 2 });
      let r2MicroHits = [];
      if (this.r2Reader.hasR2 && routed.plates.length > 0) {
        const r2Res = await this.r2Reader
          .readPlateMicroFrames(routed.plates[0].plate_id, [0], { limitRecords: 4 })
          .catch(() => null);
        if (r2Res && r2Res.ok) r2MicroHits = r2Res.records || [];
      }
      const hdtHits = ctx.indexView.queryHdt({ limit: 6 }).filter((tr) =>
        query && (tr.s.toLowerCase().includes(query.toLowerCase()) || tr.o.toLowerCase().includes(query.toLowerCase())),
      );
      const anchorHex = await mintAnchor30bHex(`think:${ctx.hlc}:${query}`, ctx.hlc, 13);
      const anchor15bHex = await mintAnchor15bHex({
        plateId: routed.plates[0]?.plate_id ?? 0,
        primitiveKey: query.slice(0, 48) || "think",
        noveltyLabel: `${ctx.hlc}:${query}`,
        decayWeight: 196,
        timeBucket: ctx.alarmCount & 0xff,
      });
      ctx.indexView.addAnchor30b(anchorHex, { hlc: ctx.hlc, domain: "edge_think" });
      ctx.anchors15b.push({
        hex: anchor15bHex,
        plate_id: routed.plates[0]?.plate_id ?? 0,
        decay_weight: 196,
        time_bucket: ctx.alarmCount & 0xff,
        surprise: 0.5,
        derivability: 0.45,
        machine_verified: false,
        hlc: ctx.hlc,
      });
      const hasEvidence = routed.plates.some((p) => p.score >= 0.35) || hdtHits.length > 0 || r2MicroHits.length > 0;
      if (!hasEvidence && query) {
        ctx.gaps.push({ query: query.slice(0, 120), url: body.gap_url || "", hlc: ctx.hlc, at: now });
      }
      const entropy = computeEpistemicEntropy(ctx.selfModel);
      const inquiry = this._pendingInquiry(ctx, now, false);
      const arc = evaluateDynamicArc({
        epistemicEntropy: hasEvidence ? Math.min(0.3, entropy) : Math.max(0.65, entropy),
        surprise: hasEvidence ? 0.15 : 0.6,
        verificationConfidence: hasEvidence ? 0.78 : 0.2,
        internalResolvability: 0.85,
        targetDimension: "query",
      });
      // Synthesize concise grounded reply directly from real edge state (zero theatrical boilerplate)
      let reply = "";
      if (r2MicroHits.length > 0 && r2MicroHits[0].text) {
        reply = String(r2MicroHits[0].text).slice(0, 600);
      } else if (hdtHits.length > 0) {
        reply = hdtHits
          .slice(0, 3)
          .map((tr) => `${tr.s} ${tr.p} ${tr.o}`)
          .join(" · ");
      } else if (hasEvidence && routed.plates.length > 0) {
        const top = routed.plates[0];
        reply = locale.startsWith("en")
          ? `Indexed plate #${top.plate_id} (${top.domain}, score ${Number(top.score).toFixed(2)}) anchored at 15B ${anchor15bHex.slice(0, 10)}.`
          : `已命中坐标板块 #${top.plate_id}（${top.domain}，相关度 ${Number(top.score).toFixed(2)}），15B 记忆锚点 ${anchor15bHex.slice(0, 10)} 已写入。`;
      } else {
        reply = locale.startsWith("en")
          ? `No verified plate evidence for "${query.slice(0, 80)}" yet; queued as a knowledge gap for background slice consolidation (15B ${anchor15bHex.slice(0, 10)}).`
          : `当前坐标板块尚未命中「${query.slice(0, 60)}」的已验证证据，已登记知识缺口并在后台时间片持续演化（15B ${anchor15bHex.slice(0, 10)}）。`;
      }
      await this._scheduleNextAlarm(ctx.lastActiveAt, now);
      await this._saveCore(ctx);
      return jsonResp({
        ok: true,
        brand: "rufa",
        version: "1.1",
        reply,
        solved: hasEvidence,
        verified: false,
        delegate_to_local_host: false,
        outcome: hasEvidence ? "edge_indexed_recall" : "knowledge_gap",
        hlc: ctx.hlc,
        anchor_15b_hex: anchor15bHex,
        anchor_30b_hex: anchorHex,
        morph_state: ctx.morph.state,
        routed_plates: routed.plates,
        r2_hits: r2MicroHits,
        context_hits: routed.context_hits,
        hdt_hits: hdtHits,
        arc_decision: arc,
        pending_inquiry: inquiry,
        traces: [
          {
            title: `rufa Edge · ${ctx.morph.state}`,
            detail: `15B=${anchor15bHex.slice(0, 12)} · plates=${routed.plates.length} · r2=${r2MicroHits.length} · hdt=${hdtHits.length}`,
          },
        ],
      });
    }

    if (path === "/fork" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const role = String(body.role || "deep_reasoner");
      ctx.hlc += 1;
      const forkId = `efork-${role.slice(0, 4)}-${ctx.hlc.toString(36)}`;
      const seed = {
        fork_id: forkId,
        role,
        hlc_ts: ctx.hlc,
        task_boundary: body.task_boundary || {},
        created_at: now,
      };
      ctx.forks[forkId] = seed;
      await this._saveCore(ctx);
      return jsonResp({ ok: true, fork: seed, active_count: Object.keys(ctx.forks).length });
    }

    if (path === "/merge" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_field", field: bad }, 400);
      const allow = parseAllowlistDids(this.env.ALLOWLIST_DIDS || "");
      const requireSig = allow.size > 0 || Boolean(body.require_signature);
      if (requireSig) {
        const did = String(body.origin_did || "");
        if (!did || !allow.has(did)) return jsonResp({ error: "did_not_in_allowlist" }, 401);
        let pub = null;
        let sigBytes = null;
        try {
          pub = pubkeyFromDid(did);
          sigBytes = body.signature_b64
            ? base64ToBytes(body.signature_b64)
            : body.signature_hex
              ? hexToBytes(body.signature_hex)
              : null;
        } catch {
          return jsonResp({ error: "missing_or_invalid_signature" }, 401);
        }
        if (!pub || !sigBytes || sigBytes.length !== 64) {
          return jsonResp({ error: "missing_or_invalid_signature" }, 401);
        }
        const msg = new TextEncoder().encode(String(body.payload_sha256 || ""));
        const ok = await verifyEd25519(sigBytes, msg, pub);
        if (!ok) return jsonResp({ error: "signature_verification_failed" }, 401);
      }
      let addedDisc = 0;
      let addedNeg = 0;
      for (const n of body.negative_constraints || []) {
        const key = String(n.ast_signature || n.reason || ctx.hlc);
        if (!ctx.negatives[key]) {
          ctx.negatives[key] = n;
          addedNeg += 1;
        }
      }
      if (body.status !== "refuted" && body.status !== "aborted") {
        for (const d of body.verified_discoveries || []) {
          if (d?.verified === true && typeof d.proof_hash === "string" && d.proof_hash.length === 64) {
            const id = String(d.discovery_id || d.proof_hash.slice(0, 16));
            if (!ctx.verified[id]) {
              ctx.verified[id] = d;
              addedDisc += 1;
            }
          }
        }
      }
      if (body.fork_id) delete ctx.forks[String(body.fork_id)];
      ctx.hlc = Math.max(ctx.hlc + 1, Number(body.hlc_ts || 0));
      await this._saveCore(ctx);
      return jsonResp({ ok: true, added_discoveries: addedDisc, added_negatives: addedNeg, active_forks: Object.keys(ctx.forks).length });
    }

    if (path === "/federation" && request.method === "GET") {
      return jsonResp({ ok: true, peers: ctx.peers, morph_state: ctx.morph.state });
    }

    if (path === "/federation" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      ctx.peers = parseFederationPeers(body.peers || []);
      await this._saveCore(ctx);
      return jsonResp({ ok: true, peers: ctx.peers });
    }

    if (path === "/proactive" && request.method === "GET") {
      return jsonResp({ ok: true, events: ctx.proactive });
    }

    if (path === "/alarm/tick" && request.method === "POST") {
      const res = await this.alarm();
      return jsonResp(res);
    }

    return jsonResp({ error: "not_found" }, 404);
  }
}
