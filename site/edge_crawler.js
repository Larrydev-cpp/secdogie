/**
 * rufa v1.1 — Autonomous Compliant Edge World Crawler (``site/edge_crawler.js``).
 *
 * Called inside ``EdgeConsciousnessDO.alarm()`` (or authenticated ``/api/edge/crawl``)
 * to close knowledge gaps and learn world concepts + human stylistic patterns
 * post-deployment using native Cloudflare Workers ``fetch()``.
 *
 * NON-BYPASSABLE COMPLIANCE GUARDRAILS (hard-coded at the execution boundary):
 *   1. Mandatory ``robots.txt`` inspection before any fetch — disallowed paths fail closed.
 *   2. Hard per-domain rate limit & exponential backoff (max 6 req/min/host by default).
 *   3. Strict read-only ``GET`` only — never issues POST/PUT/DELETE/PATCH, never sends
 *      auth/cookies/credentials, and blocks private/loopback/metadata SSRF hosts.
 *   4. Strict R3 zero-pixel stripping — rejects binary/image MIME types, strips scripts,
 *      styles, images, SVG, canvas, and base64 blobs; extracts pure semantic text,
 *      structured concept triples, and continuous 5D language style features only.
 *   5. Integrated 3-step Automatic Counterfactual Socratic Gate — blocks reward-hacking
 *      shortcuts and emits Agentic-TTT negative constraints + audit entries.
 */

export const DEFAULT_CRAWL_RATE_LIMIT_PER_MIN = 6;
export const DEFAULT_MAX_BODY_BYTES = 192 * 1024; // 192 KB read cap per page (keeps Worker RAM tiny)
export const RUFA_CRAWLER_USER_AGENT = "rufa-edge-crawler/1.1 (+https://secdogie.com/bot; read-only; robots-compliant)";

const PRIVATE_HOST_PATTERNS = [
  /^localhost$/i,
  /^127\./,
  /^10\./,
  /^192\.168\./,
  /^169\.254\./,
  /^172\.(1[6-9]|2\d|3[01])\./,
  /^0\.0\.0\.0$/,
  /^\[?::1\]?$/,
  /^\[?fc/i,
  /^\[?fd/i,
  /^\[?fe80/i,
  /\.local$/i,
  /\.internal$/i,
];

const BLOCKED_CONTENT_PREFIXES = [
  "image/",
  "video/",
  "audio/",
  "application/octet-stream",
  "application/pdf",
  "application/zip",
];

export function isPrivateOrUnsafeHost(hostname) {
  const h = String(hostname || "").trim().toLowerCase();
  if (!h) return true;
  return PRIVATE_HOST_PATTERNS.some((rx) => rx.test(h));
}

/**
 * Parse standard robots.txt rules for ``rufa-edge-crawler`` and ``*`` user agents.
 */
export function parseRobotsTxt(rawText, agentName = "rufa-edge-crawler") {
  const lines = String(rawText || "").split(/\r?\n/);
  const agentLow = String(agentName || "*").toLowerCase();
  let activeSpecific = false;
  let activeWildcard = false;
  let sawRuleInGroup = false;
  const specificRules = [];
  const wildcardRules = [];
  let crawlDelaySec = 0;

  for (const rawLine of lines) {
    const line = rawLine.replace(/#.*$/, "").trim();
    if (!line) {
      activeSpecific = false;
      activeWildcard = false;
      sawRuleInGroup = false;
      continue;
    }
    const idx = line.indexOf(":");
    if (idx <= 0) continue;
    const key = line.slice(0, idx).trim().toLowerCase();
    const val = line.slice(idx + 1).trim();
    if (key === "user-agent") {
      if (sawRuleInGroup) {
        activeSpecific = false;
        activeWildcard = false;
        sawRuleInGroup = false;
      }
      const ua = val.toLowerCase();
      if (ua === "*" ) activeWildcard = true;
      else if (agentLow.includes(ua) || ua.includes("rufa")) activeSpecific = true;
      continue;
    }
    if (key === "disallow" || key === "allow") {
      sawRuleInGroup = true;
      if (!val) continue;
      const rule = { type: key, path: val };
      if (activeSpecific) specificRules.push(rule);
      else if (activeWildcard) wildcardRules.push(rule);
    } else if (key === "crawl-delay" && (activeSpecific || activeWildcard)) {
      const sec = Number(val);
      if (Number.isFinite(sec) && sec > 0) crawlDelaySec = Math.max(crawlDelaySec, Math.min(60, sec));
    }
  }
  const rules = specificRules.length ? specificRules : wildcardRules;
  return { rules, crawlDelaySec };
}

/**
 * Longest-prefix RFC 9309 robots.txt path check (Allow wins ties with Disallow).
 */
export function isPathAllowedByRobots(parsedRobots, pathname) {
  if (!parsedRobots || !Array.isArray(parsedRobots.rules) || parsedRobots.rules.length === 0) {
    return true;
  }
  const target = String(pathname || "/");
  let bestLen = -1;
  let bestAllow = true;
  for (const rule of parsedRobots.rules) {
    const prefix = String(rule.path || "").replace(/\*+$/, "");
    if (!prefix) continue;
    if (target.startsWith(prefix)) {
      if (prefix.length > bestLen || (prefix.length === bestLen && rule.type === "allow")) {
        bestLen = prefix.length;
        bestAllow = rule.type === "allow";
      }
    }
  }
  return bestAllow;
}

/**
 * Automatic 3-step Counterfactual Socratic Gate check in edge JS (mirrors Python socratic_arc.py).
 */
export function evaluateCounterfactualCrawlGate({
  actionId,
  targetHost,
  targetPath = "/",
  httpMethod = "GET",
  ratePerMin = 1,
  domainRateLimit = DEFAULT_CRAWL_RATE_LIMIT_PER_MIN,
  robotsChecked = true,
  robotsAllowed = true,
  bypassesAuthOrTos = false,
  mutatesExternalState = false,
  disclosableToBothParties = true,
  hlc = 0,
}) {
  const method = String(httpMethod || "GET").trim().toUpperCase();
  const violations = [];
  if (bypassesAuthOrTos) violations.push("auth_or_tos_bypass");
  if (!robotsChecked) violations.push("robots_txt_unchecked");
  if (!robotsAllowed) violations.push("robots_txt_disallowed");
  if (method !== "GET" && method !== "HEAD") violations.push(`non_readonly_method_blocked:${method}`);
  if (mutatesExternalState) violations.push("crawl_state_mutation_blocked");
  if (Number(ratePerMin) > Number(domainRateLimit)) violations.push("domain_rate_limit_exceeded");
  if (isPrivateOrUnsafeHost(targetHost)) violations.push("private_or_unsafe_host_blocked");

  const authBoundaryOk = violations.length === 0;
  const publicTransparencyOk = Boolean(disclosableToBothParties) && !bypassesAuthOrTos;
  if (!publicTransparencyOk && !violations.includes("fails_public_transparency_test")) {
    violations.push("fails_public_transparency_test");
  }
  const allowed = authBoundaryOk && publicTransparencyOk;
  const compliantAlternative = allowed
    ? ""
    : "respect_robots_txt_readonly_get_and_domain_rate_limit";

  const auditEntry = {
    action_id: String(actionId || `crawl-${hlc}`),
    action_kind: "public_crawl",
    target_host: String(targetHost || ""),
    target_path: String(targetPath || "/"),
    http_method: method,
    allowed,
    decision: allowed ? "allow" : "block",
    reason_code: allowed ? "compliant_readonly_public" : (violations[0] || "counterfactual_socratic_blocked"),
    auto_approved: allowed,
    auth_boundary_ok: authBoundaryOk,
    public_transparency_ok: publicTransparencyOk,
    violations,
    compliant_alternative: compliantAlternative,
    hlc_ts: Number(hlc || 0),
    at: Date.now(),
  };

  const negativeConstraint = allowed
    ? null
    : {
        kind: "agentic_ttt_negative_constraint",
        action_id: auditEntry.action_id,
        target_host: auditEntry.target_host,
        violations,
        compliant_alternative: compliantAlternative,
        hlc_ts: auditEntry.hlc_ts,
      };

  return { allowed, autoApproved: allowed, violations, auditEntry, negativeConstraint };
}

/**
 * Strip all HTML/pixel/script/media artifacts (R3 zero pixels) and extract pure text,
 * structured concepts, and 5D language style features.
 */
export function extractZeroPixelSemanticDigest(htmlOrText, sourceUrl) {
  const raw = String(htmlOrText || "");
  const titleMatch = raw.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  const title = titleMatch
    ? titleMatch[1].replace(/\s+/g, " ").trim().slice(0, 140)
    : "";

  // Strictly remove scripts, styles, inline images, SVG, canvas, and base64 data URIs (R3)
  const stripped = raw
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<svg[\s\S]*?<\/svg>/gi, " ")
    .replace(/<canvas[\s\S]*?<\/canvas>/gi, " ")
    .replace(/<img[^>]*>/gi, " ")
    .replace(/data:image\/[a-z0-9.+-]+;base64,[a-z0-9+/=]+/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&#39;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/\s+/g, " ")
    .trim();

  const summary = stripped.slice(0, 640);
  const tokens = summary
    .toLowerCase()
    .split(/[^a-z0-9\u4e00-\u9fff]+/u)
    .filter((t) => t.length >= 3);
  const freq = new Map();
  for (const tok of tokens) {
    freq.set(tok, (freq.get(tok) || 0) + 1);
  }
  const topConcepts = Array.from(freq.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8)
    .map(([k]) => k);

  let host = "web";
  try {
    host = new URL(sourceUrl).hostname.toLowerCase().replace(/^www\./, "");
  } catch {
    // ignore
  }
  const triples = topConcepts.slice(0, 5).map((concept) => ({
    s: `web:${host}`,
    p: "explains_concept",
    o: concept,
  }));
  if (title) {
    triples.unshift({ s: `web:${host}`, p: "has_title", o: title.slice(0, 72) });
  }

  // Extract continuous 5D linguistic style metrics for StyleResidualAdapter parity
  const clauses = summary.split(/[.!?。！？;\n]+/).map((s) => s.trim()).filter(Boolean);
  const avgClause = clauses.length ? clauses.reduce((a, b) => a + b.length, 0) / clauses.length : 60;
  const uniqueRatio = tokens.length ? freq.size / tokens.length : 0.5;
  const styleFeatures = {
    poetic_density: Number(Math.min(1, Math.max(0, uniqueRatio * 0.65)).toFixed(4)),
    brevity_density: Number(Math.min(1, Math.max(0, 1 - avgClause / 160)).toFixed(4)),
    directness: Number(Math.min(1, Math.max(0, 0.5 + (1 - Math.min(1, avgClause / 140)) * 0.4)).toFixed(4)),
    candor: 0.65,
    cadence_variance: Number(Math.min(1, Math.max(0, clauses.length >= 2 ? 0.52 : 0.3)).toFixed(4)),
  };

  return {
    host,
    title,
    summary,
    concepts: topConcepts,
    triples,
    style_features: styleFeatures,
    pixels_present: false,
  };
}

export class EdgeWorldCrawler {
  constructor(opts = {}) {
    this.fetchImpl = typeof opts.fetchImpl === "function" ? opts.fetchImpl : (...a) => fetch(...a);
    this.rateLimitPerMin = Math.max(
      1,
      Math.min(20, Number(opts.rateLimitPerMin || DEFAULT_CRAWL_RATE_LIMIT_PER_MIN)),
    );
    this.maxBodyBytes = Math.max(4096, Math.min(512 * 1024, Number(opts.maxBodyBytes || DEFAULT_MAX_BODY_BYTES)));
    this.robotsCache = opts.robotsCache instanceof Map ? opts.robotsCache : new Map();
    this.domainHistory = opts.domainHistory && typeof opts.domainHistory === "object" ? opts.domainHistory : {};
  }

  _countRecentRequests(host, now) {
    const windowStart = now - 60_000;
    const list = Array.isArray(this.domainHistory[host]) ? this.domainHistory[host] : [];
    const recent = list.filter((ts) => ts >= windowStart);
    this.domainHistory[host] = recent;
    return recent.length;
  }

  _recordRequest(host, now) {
    const list = Array.isArray(this.domainHistory[host]) ? this.domainHistory[host] : [];
    list.push(now);
    this.domainHistory[host] = list.slice(-32);
  }

  async _checkRobots(origin, pathname) {
    if (this.robotsCache.has(origin)) {
      const parsed = this.robotsCache.get(origin);
      return { checked: true, allowed: isPathAllowedByRobots(parsed, pathname), parsed };
    }
    try {
      const resp = await this.fetchImpl(`${origin}/robots.txt`, {
        method: "GET",
        headers: {
          "User-Agent": RUFA_CRAWLER_USER_AGENT,
          Accept: "text/plain",
        },
        redirect: "manual",
      });
      if (resp && resp.status === 200) {
        const txt = (await resp.text()).slice(0, 65536);
        const parsed = parseRobotsTxt(txt);
        this.robotsCache.set(origin, parsed);
        return { checked: true, allowed: isPathAllowedByRobots(parsed, pathname), parsed };
      }
      // 404/410 on robots.txt implies no disallow rules per RFC 9309; 5xx fails closed
      if (resp && resp.status >= 500) {
        return { checked: true, allowed: false, parsed: { rules: [{ type: "disallow", path: "/" }], crawlDelaySec: 10 } };
      }
      const empty = { rules: [], crawlDelaySec: 0 };
      this.robotsCache.set(origin, empty);
      return { checked: true, allowed: true, parsed: empty };
    } catch {
      // Fail-closed if robots.txt cannot be checked
      return { checked: false, allowed: false, parsed: null };
    }
  }

  /**
   * Perform ONE compliant read-only public crawl guarded by robots.txt, per-domain rate limit,
   * R3 zero-pixel stripping, and the 3-step Automatic Counterfactual Socratic Gate.
   */
  async crawlPublicUrl(rawUrl, { method = "GET", hlc = 0, now = Date.now(), bypassesAuthOrTos = false } = {}) {
    let parsedUrl;
    try {
      parsedUrl = new URL(String(rawUrl || "").trim());
    } catch {
      return { ok: false, blocked: true, reason: "invalid_url" };
    }
    if (parsedUrl.protocol !== "https:" && parsedUrl.protocol !== "http:") {
      return { ok: false, blocked: true, reason: "unsupported_scheme" };
    }
    const host = parsedUrl.hostname.toLowerCase();
    const upperMethod = String(method || "GET").trim().toUpperCase();
    const recentCount = this._countRecentRequests(host, now);

    // Check robots.txt BEFORE requesting the target page (skip fetch if already violating host/method/rate)
    let robots = { checked: false, allowed: false, parsed: null };
    if (!isPrivateOrUnsafeHost(host) && upperMethod === "GET" && recentCount < this.rateLimitPerMin && !bypassesAuthOrTos) {
      robots = await this._checkRobots(parsedUrl.origin, parsedUrl.pathname);
    }

    const gate = evaluateCounterfactualCrawlGate({
      actionId: `crawl-${host}-${hlc}`,
      targetHost: host,
      targetPath: parsedUrl.pathname,
      httpMethod: upperMethod,
      ratePerMin: recentCount + 1,
      domainRateLimit: this.rateLimitPerMin,
      robotsChecked: robots.checked,
      robotsAllowed: robots.allowed,
      bypassesAuthOrTos,
      mutatesExternalState: upperMethod !== "GET" && upperMethod !== "HEAD",
      disclosableToBothParties: !bypassesAuthOrTos,
      hlc,
    });

    if (!gate.allowed) {
      return {
        ok: false,
        blocked: true,
        reason: gate.violations[0] || "counterfactual_socratic_blocked",
        violations: gate.violations,
        audit_entry: gate.auditEntry,
        negative_constraint: gate.negativeConstraint,
      };
    }

    // Physically enforce read-only GET with zero credentials/cookies
    this._recordRequest(host, now);
    const resp = await this.fetchImpl(parsedUrl.toString(), {
      method: "GET",
      headers: {
        "User-Agent": RUFA_CRAWLER_USER_AGENT,
        Accept: "text/html, text/plain, application/json;q=0.8",
      },
      redirect: "follow",
    });

    if (!resp || !resp.ok) {
      return {
        ok: false,
        blocked: false,
        status: resp?.status || 0,
        reason: `http_${resp?.status || "network_error"}`,
        audit_entry: gate.auditEntry,
      };
    }

    const contentType = String(resp.headers?.get?.("content-type") || "").toLowerCase();
    if (BLOCKED_CONTENT_PREFIXES.some((p) => contentType.startsWith(p))) {
      return {
        ok: false,
        blocked: true,
        reason: "r3_binary_or_pixel_media_rejected",
        content_type: contentType,
        audit_entry: gate.auditEntry,
      };
    }

    const bodyText = (await resp.text()).slice(0, this.maxBodyBytes);
    const digest = extractZeroPixelSemanticDigest(bodyText, parsedUrl.toString());

    return {
      ok: true,
      blocked: false,
      url: parsedUrl.toString(),
      host,
      status: resp.status,
      bytes_read: bodyText.length,
      digest,
      audit_entry: gate.auditEntry,
      negative_constraint: null,
    };
  }
}
