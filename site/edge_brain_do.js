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

const ACTIVE_ALARM_MS = 20_000;
const QUIET_ALARM_MS = 180_000;
const QUIET_AFTER_MS = 5 * 60_000;
const DEFAULT_INQUIRY_THRESHOLD = 0.75;
const DEFAULT_INQUIRY_COOLDOWN_MS = 5 * 60_000;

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
  }

  async _loadAll() {
    const [hlc, alarmCount, lastActiveAt, selfModel, morphDoc, indexSnap, gaps, forks, proactive, negatives, verified, peers] =
      await Promise.all([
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
    const envVal = `${isConstrained ? "constrained_container" : "unconstrained_host"}:${runtimeKind}(mem_mb=${memMb},disk=${hasDisk ? 1 : 0},durable_obj=${hasDo ? 1 : 0})`;
    ctx.selfModel.beliefs["environment.where"] = {
      dimension: "environment.where",
      value: envVal,
      confidence: 0.94,
      source_kind: "probe",
      hlc_ts: ctx.hlc,
    };
    ctx.selfModel.beliefs["boundary.capability"] = {
      dimension: "boundary.capability",
      value: `plates=${ctx.indexView.coordRoutes.size},triples=${ctx.indexView.hdtTriples.length},anchors=${ctx.indexView.anchors30b.size},peers=${ctx.peers.length}`,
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
    return { runtime_kind: runtimeKind, is_constrained_container: isConstrained, memory_limit_mb: memMb, has_local_disk: hasDisk, has_durable_storage: hasDo, container_signature: sig, shifted };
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
   * Perpetual Cloudflare Durable Object alarm() heartbeat (runs with 0 open tabs).
   */
  async alarm() {
    const now = Date.now();
    const ctx = await this._loadAll();
    ctx.alarmCount += 1;
    const probe = await this._runProbe(ctx);

    // Compact recent ambient context + probe state into a real 30B CRC-16 HippocampalAnchor
    const recentTopic = ctx.indexView.hotContext.length
      ? ctx.indexView.hotContext[ctx.indexView.hotContext.length - 1].topic
      : "idle";
    const anchorHex = await mintAnchor30bHex(
      `alarm:${ctx.alarmCount}:${ctx.hlc}:${probe.container_signature}:${recentTopic}`,
      ctx.hlc,
      13,
    );
    ctx.indexView.addAnchor30b(anchorHex, { hlc: ctx.hlc, domain: "edge_alarm" });

    // Drain up to 1 pending knowledge_gap via local HDT/route index check
    let resolvedGaps = 0;
    if (ctx.gaps.length > 0) {
      const gap = ctx.gaps[0];
      const routed = ctx.indexView.routeQuery(gap.query || "", { topPlates: 2 });
      if (routed.plates.some((p) => p.score >= 0.4)) {
        ctx.gaps.shift();
        resolvedGaps = 1;
      }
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
        anchor_30b_hex: anchorHex,
        at: now,
      });
    }

    const nextIntervalMs = await this._scheduleNextAlarm(ctx.lastActiveAt, now);
    await this._saveCore(ctx);
    return {
      ok: true,
      alarm_count: ctx.alarmCount,
      hlc: ctx.hlc,
      anchor_30b_hex: anchorHex,
      resolved_gaps: resolvedGaps,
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

    if (path === "/status" && request.method === "GET") {
      const inquiry = this._pendingInquiry(ctx, now, false);
      const entropy = computeEpistemicEntropy(ctx.selfModel);
      const maxSurp = Math.max(0, ...Object.values(ctx.selfModel.surprise_by_dim || { a: 0 }));
      return jsonResp({
        ok: true,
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
      });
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
      ctx.indexView.addAnchor30b(anchorHex, { hlc: ctx.hlc, domain: "self_model" });
      await this._scheduleNextAlarm(ctx.lastActiveAt, now);
      await this._saveCore(ctx);
      return jsonResp({
        ok: true,
        hlc: ctx.hlc,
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

    if (path === "/think" && request.method === "POST") {
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== "object") return jsonResp({ error: "invalid_json" }, 400);
      const bad = findForbiddenStimulusKey(body);
      if (bad) return jsonResp({ error: "forbidden_field", field: bad }, 400);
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
        // Instantly morph/offload heavy reasoning to idle sibling Worker or local secdogie-life!
        const routed = ctx.indexView.routeQuery(String(body.query || ""), { topPlates: 2 });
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
      const query = String(body.query || "").trim();
      const routed = ctx.indexView.routeQuery(query, { topPlates: 2 });
      const hdtHits = ctx.indexView.queryHdt({ limit: 6 }).filter((tr) =>
        query && (tr.s.toLowerCase().includes(query.toLowerCase()) || tr.o.toLowerCase().includes(query.toLowerCase())),
      );
      const anchorHex = await mintAnchor30bHex(`think:${ctx.hlc}:${query}`, ctx.hlc, 13);
      ctx.indexView.addAnchor30b(anchorHex, { hlc: ctx.hlc, domain: "edge_think" });
      const hasEvidence = routed.plates.some((p) => p.score >= 0.35) || hdtHits.length > 0;
      if (!hasEvidence && query) {
        ctx.gaps.push({ query: query.slice(0, 120), hlc: ctx.hlc, at: now });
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
      await this._scheduleNextAlarm(ctx.lastActiveAt, now);
      await this._saveCore(ctx);
      return jsonResp({
        ok: true,
        solved: hasEvidence,
        verified: false,
        outcome: hasEvidence ? "edge_indexed_recall" : "knowledge_gap",
        hlc: ctx.hlc,
        anchor_30b_hex: anchorHex,
        morph_state: ctx.morph.state,
        routed_plates: routed.plates,
        context_hits: routed.context_hits,
        hdt_hits: hdtHits,
        arc_decision: arc,
        pending_inquiry: inquiry,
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
