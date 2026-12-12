/**
 * Elastic Morph State Machine & Lightweight External Search Index View (Milestone 101-C).
 *
 * Keeps Cloudflare Workers alive under strict free/standard CPU & 128 MB RAM limits:
 *   - ACTIVE_BRAIN          (cpu < 65% && mem < 70% && subrequests sufficient): full edge reasoning.
 *   - SHARDED_HELPER        (cpu 65-82% || mem 70-85%): 1-hop plate lookup + fast refutation only.
 *   - EXTERNAL_SEARCH_INDEX (cpu >= 82% || mem >= 85% || quotaWarning): sheds reasoning loops in <1ms,
 *                           morphs into a sub-ms coordinate routing table + HDT triple index +
 *                           30B HippocampalAnchor relay + hot cross-site ambient context cache.
 *   - RECOVERY              (3 consecutive heartbeats with cpu < 50% && mem < 55%): hysteresis ramp
 *                           back to ACTIVE_BRAIN without oscillation.
 *
 * Zero external weights, zero pixels, zero plaintext logging (R1-R7).
 */

export const MORPH_STATES = Object.freeze({
  ACTIVE_BRAIN: "ACTIVE_BRAIN",
  SHARDED_HELPER: "SHARDED_HELPER",
  EXTERNAL_SEARCH_INDEX: "EXTERNAL_SEARCH_INDEX",
  RECOVERY: "RECOVERY",
});

export const DEFAULT_MORPH_THRESHOLDS = Object.freeze({
  helperCpuPct: 65,
  helperMemPct: 70,
  indexCpuPct: 82,
  indexMemPct: 85,
  recoverCpuPct: 50,
  recoverMemPct: 55,
  recoverStreakRequired: 3,
  minSubrequestHeadroom: 8,
});

function clampPct(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return 0;
  return Math.max(0, Math.min(100, n));
}

function fnv1aTokenHash(str) {
  let h = 0x811c9dc5;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

export function extractIndexTokens(text) {
  const s = String(text || "").toLowerCase();
  const out = [];
  let cur = "";
  for (let i = 0; i < s.length; i += 1) {
    const code = s.charCodeAt(i);
    const isAsciiWord =
      (code >= 97 && code <= 122) ||
      (code >= 48 && code <= 57) ||
      code === 95 ||
      code === 45;
    const isCjk = code >= 0x4e00 && code <= 0x9fff;
    if (isAsciiWord) {
      cur += s[i];
    } else {
      if (cur.length >= 2) out.push(cur);
      cur = "";
      if (isCjk) out.push(s[i]);
    }
  }
  if (cur.length >= 2) out.push(cur);
  return out;
}

/**
 * Lightweight, sub-millisecond external coordinate / HDT / 30B anchor index
 * that stays 100% online even when a Worker morphs into EXTERNAL_SEARCH_INDEX.
 */
export class ExternalSearchIndexView {
  constructor({ maxRoutes = 512, maxTriples = 2048, maxAnchors = 1024, maxContext = 128 } = {}) {
    this.maxRoutes = maxRoutes;
    this.maxTriples = maxTriples;
    this.maxAnchors = maxAnchors;
    this.maxContext = maxContext;
    /** @type {Map<string, { plateId: number, domain: string, centroidTag: string, tokens: string[], updatedAt: number }>} */
    this.coordRoutes = new Map();
    /** @type {Array<{ s: string, p: string, o: string }>} */
    this.hdtTriples = [];
    /** @type {Set<string>} */
    this._tripleKeys = new Set();
    /** @type {Map<string, { hex: string, hlc: number, domain: string }>} */
    this.anchors30b = new Map();
    /** @type {Array<{ category: string, domainHost: string, topic: string, coordDigestHex: string, hlc: number, at: number }>} */
    this.hotContext = [];
  }

  upsertPlateRoute(plateId, domain, keywords = []) {
    const key = `p:${plateId}`;
    const toks = Array.isArray(keywords)
      ? keywords.flatMap((k) => extractIndexTokens(k))
      : extractIndexTokens(keywords);
    const uniq = [...new Set(toks)].slice(0, 64);
    const centroidTag = (fnv1aTokenHash(`${plateId}:${domain}:${uniq.slice(0, 8).join(",")}`) >>> 0)
      .toString(16)
      .padStart(8, "0");
    this.coordRoutes.set(key, {
      plateId: Number(plateId),
      domain: String(domain || "general"),
      centroidTag,
      tokens: uniq,
      updatedAt: Date.now(),
    });
    if (this.coordRoutes.size > this.maxRoutes) {
      const oldest = this.coordRoutes.keys().next().value;
      if (oldest !== undefined) this.coordRoutes.delete(oldest);
    }
  }

  addHdtTriple(s, p, o) {
    const ts = String(s || "").trim();
    const tp = String(p || "").trim();
    const to = String(o || "").trim();
    if (!ts || !tp || !to) return false;
    const key = `${ts}\u001f${tp}\u001f${to}`;
    if (this._tripleKeys.has(key)) return false;
    this._tripleKeys.add(key);
    this.hdtTriples.push({ s: ts, p: tp, o: to });
    if (this.hdtTriples.length > this.maxTriples) {
      const dropped = this.hdtTriples.shift();
      if (dropped) this._tripleKeys.delete(`${dropped.s}\u001f${dropped.p}\u001f${dropped.o}`);
    }
    return true;
  }

  addAnchor30b(hex, { hlc = 0, domain = "edge" } = {}) {
    const norm = String(hex || "").trim().toLowerCase();
    if (norm.length !== 60) return false;
    for (let i = 0; i < norm.length; i += 1) {
      const c = norm.charCodeAt(i);
      const isHex = (c >= 48 && c <= 57) || (c >= 97 && c <= 102);
      if (!isHex) return false;
    }
    if (this.anchors30b.has(norm)) return false;
    this.anchors30b.set(norm, { hex: norm, hlc: Number(hlc) || 0, domain: String(domain || "edge") });
    if (this.anchors30b.size > this.maxAnchors) {
      const oldest = this.anchors30b.keys().next().value;
      if (oldest !== undefined) this.anchors30b.delete(oldest);
    }
    return true;
  }

  pushHotContext(item) {
    this.hotContext.push({
      category: String(item.category || "other"),
      domainHost: String(item.domainHost || item.domain_host || "local"),
      topic: String(item.topic || "").slice(0, 96),
      coordDigestHex: String(item.coordDigestHex || item.coord_digest_hex || ""),
      hlc: Number(item.hlc || 0),
      at: Number(item.at || Date.now()),
    });
    if (this.hotContext.length > this.maxContext) {
      this.hotContext.splice(0, this.hotContext.length - this.maxContext);
    }
  }

  routeQuery(queryText, { topPlates = 2 } = {}) {
    const t0 = performance.now();
    const qToks = new Set(extractIndexTokens(queryText));
    const scored = [];
    for (const r of this.coordRoutes.values()) {
      let overlap = 0;
      for (const tok of r.tokens) {
        if (qToks.has(tok)) overlap += 1;
      }
      const denom = Math.max(1, Math.sqrt(Math.max(1, qToks.size) * Math.max(1, r.tokens.length)));
      const score = overlap / denom;
      if (score > 0 || scored.length < topPlates) {
        scored.push({ plateId: r.plateId, domain: r.domain, centroidTag: r.centroidTag, score: Number(score.toFixed(4)) });
      }
    }
    scored.sort((a, b) => b.score - a.score || a.plateId - b.plateId);
    const contextHits = [];
    for (let i = this.hotContext.length - 1; i >= 0 && contextHits.length < 4; i -= 1) {
      const ctx = this.hotContext[i];
      const cToks = extractIndexTokens(`${ctx.category} ${ctx.domainHost} ${ctx.topic}`);
      if (cToks.some((t) => qToks.has(t))) {
        contextHits.push(ctx);
      }
    }
    return {
      plates: scored.slice(0, Math.max(1, Number(topPlates) || 2)),
      context_hits: contextHits,
      elapsed_ms: Number((performance.now() - t0).toFixed(4)),
    };
  }

  queryHdt({ subject = null, predicate = null, object = null, limit = 16 } = {}) {
    const out = [];
    for (let i = 0; i < this.hdtTriples.length && out.length < limit; i += 1) {
      const tr = this.hdtTriples[i];
      if (subject !== null && subject !== "" && tr.s !== subject) continue;
      if (predicate !== null && predicate !== "" && tr.p !== predicate) continue;
      if (object !== null && object !== "" && tr.o !== object) continue;
      out.push(tr);
    }
    return out;
  }

  exportSnapshot() {
    return {
      routes: [...this.coordRoutes.values()],
      triples: this.hdtTriples.slice(),
      anchors: [...this.anchors30b.values()],
      hotContext: this.hotContext.slice(),
    };
  }

  loadSnapshot(snap) {
    if (!snap || typeof snap !== "object") return;
    this.coordRoutes.clear();
    for (const r of snap.routes || []) {
      this.coordRoutes.set(`p:${r.plateId}`, r);
    }
    this.hdtTriples = [];
    this._tripleKeys.clear();
    for (const tr of snap.triples || []) {
      this.addHdtTriple(tr.s, tr.p, tr.o);
    }
    this.anchors30b.clear();
    for (const a of snap.anchors || []) {
      this.addAnchor30b(a.hex, { hlc: a.hlc, domain: a.domain });
    }
    this.hotContext = Array.isArray(snap.hotContext) ? snap.hotContext.slice(-this.maxContext) : [];
  }

  stats() {
    return {
      plate_routes: this.coordRoutes.size,
      hdt_triples: this.hdtTriples.length,
      anchors_30b: this.anchors30b.size,
      hot_context_items: this.hotContext.length,
    };
  }
}

/**
 * Deterministic hysteresis state machine governing Worker elastic morphing.
 */
export class ElasticMorphController {
  constructor(thresholds = {}) {
    this.thresholds = { ...DEFAULT_MORPH_THRESHOLDS, ...thresholds };
    this.state = MORPH_STATES.ACTIVE_BRAIN;
    this.calmStreak = 0;
    this.lastMetrics = { cpuPct: 0, memPct: 0, subrequestRemaining: 50, quotaWarning: false };
    this.lastTransitionAt = Date.now();
    this.lastTransitionMs = 0;
    this.transitionCount = 0;
    this.history = [];
  }

  static restore(doc, thresholds = {}) {
    const ctrl = new ElasticMorphController(thresholds);
    if (doc && typeof doc === "object") {
      if (Object.values(MORPH_STATES).includes(doc.state)) ctrl.state = doc.state;
      ctrl.calmStreak = Math.max(0, Number(doc.calmStreak || 0));
      if (doc.lastMetrics && typeof doc.lastMetrics === "object") {
        ctrl.lastMetrics = { ...ctrl.lastMetrics, ...doc.lastMetrics };
      }
      ctrl.lastTransitionAt = Number(doc.lastTransitionAt || Date.now());
      ctrl.transitionCount = Number(doc.transitionCount || 0);
    }
    return ctrl;
  }

  serialize() {
    return {
      state: this.state,
      calmStreak: this.calmStreak,
      lastMetrics: { ...this.lastMetrics },
      lastTransitionAt: this.lastTransitionAt,
      transitionCount: this.transitionCount,
    };
  }

  acceptsHeavyReasoning() {
    return this.state === MORPH_STATES.ACTIVE_BRAIN;
  }

  acceptsSingleHopLookup() {
    return this.state === MORPH_STATES.ACTIVE_BRAIN || this.state === MORPH_STATES.SHARDED_HELPER || this.state === MORPH_STATES.RECOVERY;
  }

  acceptsExternalIndex() {
    return true; // ALWAYS responsive even at 100% overload
  }

  evaluate({ cpuPct = 0, memPct = 0, subrequestRemaining = 50, quotaWarning = false, now = Date.now() } = {}) {
    const t0 = performance.now();
    const cpu = clampPct(cpuPct);
    const mem = clampPct(memPct);
    const sub = Math.max(0, Number(subrequestRemaining));
    const qWarn = Boolean(quotaWarning);
    const th = this.thresholds;
    const prev = this.state;

    this.lastMetrics = { cpuPct: cpu, memPct: mem, subrequestRemaining: sub, quotaWarning: qWarn };

    const critical = cpu >= th.indexCpuPct || mem >= th.indexMemPct || qWarn || sub <= 2;
    const elevated = cpu >= th.helperCpuPct || mem >= th.helperMemPct || sub < th.minSubrequestHeadroom;
    const calm = cpu < th.recoverCpuPct && mem < th.recoverMemPct && !qWarn && sub >= th.minSubrequestHeadroom;

    let next = prev;
    let reason = "steady";

    if (critical) {
      next = MORPH_STATES.EXTERNAL_SEARCH_INDEX;
      this.calmStreak = 0;
      reason = qWarn ? "quota_warning" : cpu >= th.indexCpuPct ? "cpu_overload" : mem >= th.indexMemPct ? "mem_overload" : "subrequest_exhausted";
    } else if (elevated) {
      next = MORPH_STATES.SHARDED_HELPER;
      this.calmStreak = 0;
      reason = "moderate_pressure";
    } else if (prev === MORPH_STATES.EXTERNAL_SEARCH_INDEX || prev === MORPH_STATES.SHARDED_HELPER || prev === MORPH_STATES.RECOVERY) {
      if (calm) {
        this.calmStreak += 1;
        if (this.calmStreak >= th.recoverStreakRequired) {
          next = MORPH_STATES.ACTIVE_BRAIN;
          this.calmStreak = 0;
          reason = "hysteresis_recovered";
        } else {
          next = MORPH_STATES.RECOVERY;
          reason = `recovery_heartbeat_${this.calmStreak}_of_${th.recoverStreakRequired}`;
        }
      } else {
        this.calmStreak = 0;
        next = prev === MORPH_STATES.RECOVERY ? MORPH_STATES.SHARDED_HELPER : prev;
        reason = "awaiting_calm_headroom";
      }
    } else {
      this.calmStreak = 0;
      next = MORPH_STATES.ACTIVE_BRAIN;
      reason = "healthy";
    }

    const morphMs = Number((performance.now() - t0).toFixed(4));
    const changed = next !== prev;
    if (changed) {
      this.state = next;
      this.lastTransitionAt = now;
      this.lastTransitionMs = morphMs;
      this.transitionCount += 1;
      this.history.push({ from: prev, to: next, reason, cpuPct: cpu, memPct: mem, morphMs, at: now });
      if (this.history.length > 32) this.history.shift();
    }

    return {
      prev_state: prev,
      state: this.state,
      changed,
      reason,
      calm_streak: this.calmStreak,
      recover_streak_required: th.recoverStreakRequired,
      morph_ms: morphMs,
      accepts_heavy_reasoning: this.acceptsHeavyReasoning(),
      accepts_single_hop: this.acceptsSingleHopLookup(),
      accepts_external_index: this.acceptsExternalIndex(),
      offload_required: this.state === MORPH_STATES.EXTERNAL_SEARCH_INDEX || this.state === MORPH_STATES.SHARDED_HELPER,
      metrics: { ...this.lastMetrics },
      transition_count: this.transitionCount,
    };
  }
}
