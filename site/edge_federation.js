/**
 * Multi-Domain Edge Federation Router (Milestone 101-C).
 *
 * Coordinates N user-owned Cloudflare Worker domains (e.g. ai.am000.dpdns.org,
 * edge2.example.org, edge3.example.org) alongside an optional local
 * `secdogie-life` daemon:
 *   - Tracks each peer's real-time morph state, CPU/RAM headroom, latency & DID.
 *   - Routes heavy reasoning ONLY to healthy ACTIVE_BRAIN workers or local daemon,
 *     transparently offloading whenever a Worker morphs to EXTERNAL_SEARCH_INDEX.
 *   - Fans out disjoint consciousness-fork branches concurrently with Early-Stop
 *     Cancellation (AbortController) once any peer passes deterministic checks.
 *   - Broadcasts winning 30B CRC-16 HippocampalAnchors across sibling domains.
 *
 * Strictly zero third-party model forwarding, zero hardcoded secrets (R1-R7).
 */

import { MORPH_STATES } from "./elastic_morph.js";

export function normalizeOriginUrl(raw) {
  const s = String(raw || "").trim().replace(/\/+$/, "");
  if (!s) return "";
  try {
    const u = new URL(s.includes("://") ? s : `https://${s}`);
    if (u.protocol !== "https:" && u.protocol !== "http:") return "";
    return `${u.protocol}//${u.host}`;
  } catch {
    return "";
  }
}

export function parseFederationPeers(rawList) {
  const items = Array.isArray(rawList)
    ? rawList
    : String(rawList || "")
        .split(",")
        .map((x) => x.trim());
  const out = [];
  const seen = new Set();
  for (const item of items) {
    const norm = normalizeOriginUrl(item);
    if (norm && !seen.has(norm)) {
      seen.add(norm);
      out.push(norm);
    }
  }
  return out;
}

export class EdgeFederationRouter {
  constructor({ peers = [], localDaemonUrl = "" } = {}) {
    /** @type {Map<string, object>} */
    this.peers = new Map();
    for (const entry of peers) {
      if (typeof entry === "string") {
        this.registerPeer({ url: entry });
      } else if (entry && typeof entry === "object") {
        this.registerPeer(entry);
      }
    }
    this.localDaemonUrl = normalizeOriginUrl(localDaemonUrl);
  }

  registerPeer({
    url,
    label = "",
    kind = "edge_worker", // "edge_worker" | "local_daemon"
    did = "",
    morphState = MORPH_STATES.ACTIVE_BRAIN,
    cpuPct = 0,
    memPct = 0,
    activeForks = 0,
    latencyMs = 0,
    healthy = true,
  }) {
    const norm = normalizeOriginUrl(url);
    if (!norm) throw new Error(`Invalid federation peer URL: ${url}`);
    const existing = this.peers.get(norm);
    const rec = {
      url: norm,
      label: String(label || existing?.label || new URL(norm).host),
      kind: kind === "local_daemon" ? "local_daemon" : "edge_worker",
      did: String(did || existing?.did || ""),
      morphState: Object.values(MORPH_STATES).includes(morphState) ? morphState : MORPH_STATES.ACTIVE_BRAIN,
      cpuPct: Number(cpuPct) || 0,
      memPct: Number(memPct) || 0,
      activeForks: Math.max(0, Number(activeForks) || 0),
      latencyMs: Math.max(0, Number(latencyMs) || 0),
      healthy: Boolean(healthy),
      lastProbeAt: Date.now(),
    };
    this.peers.set(norm, rec);
    return rec;
  }

  removePeer(url) {
    const norm = normalizeOriginUrl(url);
    return norm ? this.peers.delete(norm) : false;
  }

  updatePeerHealth(url, patch = {}) {
    const norm = normalizeOriginUrl(url);
    const cur = this.peers.get(norm);
    if (!cur) return null;
    const next = {
      ...cur,
      ...patch,
      url: norm,
      lastProbeAt: Date.now(),
    };
    if (patch.morphState && !Object.values(MORPH_STATES).includes(patch.morphState)) {
      next.morphState = cur.morphState;
    }
    this.peers.set(norm, next);
    return next;
  }

  listPeers() {
    return [...this.peers.values()].map((p) => ({ ...p }));
  }

  /**
   * Select peers capable of heavy reasoning (ACTIVE_BRAIN workers + local daemons),
   * sorted by headroom (lowest load + local affinity).
   */
  selectHeavyReasoners() {
    return [...this.peers.values()]
      .filter(
        (p) =>
          p.healthy &&
          (p.kind === "local_daemon" || p.morphState === MORPH_STATES.ACTIVE_BRAIN),
      )
      .sort((a, b) => {
        const loadA = Math.max(a.cpuPct, a.memPct) + (a.kind === "local_daemon" ? -10 : 0);
        const loadB = Math.max(b.cpuPct, b.memPct) + (b.kind === "local_daemon" ? -10 : 0);
        return loadA - loadB || a.latencyMs - b.latencyMs;
      });
  }

  /**
   * Select peers serving sub-ms external coordinate / HDT index queries (includes morphed workers!).
   */
  selectIndexNodes() {
    return [...this.peers.values()]
      .filter((p) => p.healthy)
      .sort((a, b) => {
        const prefA = a.morphState === MORPH_STATES.EXTERNAL_SEARCH_INDEX ? 0 : 1;
        const prefB = b.morphState === MORPH_STATES.EXTERNAL_SEARCH_INDEX ? 0 : 1;
        return prefA - prefB || a.latencyMs - b.latencyMs;
      });
  }

  async probePeer(url, { fetchImpl = globalThis.fetch, headers = {}, timeoutMs = 4000 } = {}) {
    const norm = normalizeOriginUrl(url);
    if (!norm) return null;
    const t0 = performance.now();
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const peer = this.peers.get(norm);
      const endpoint = peer?.kind === "local_daemon" ? `${norm}/api/local/health` : `${norm}/api/edge/status`;
      const resp = await fetchImpl(endpoint, { method: "GET", headers, signal: ctrl.signal });
      const latencyMs = Number((performance.now() - t0).toFixed(2));
      if (!resp.ok) {
        return this.updatePeerHealth(norm, { healthy: false, latencyMs, lastStatus: resp.status });
      }
      const data = await resp.json().catch(() => ({}));
      const morphState =
        peer?.kind === "local_daemon"
          ? MORPH_STATES.ACTIVE_BRAIN
          : data?.morph?.state || MORPH_STATES.ACTIVE_BRAIN;
      return this.registerPeer({
        url: norm,
        kind: peer?.kind || "edge_worker",
        did: data?.did || peer?.did || "",
        morphState,
        cpuPct: data?.morph?.metrics?.cpuPct ?? 0,
        memPct: data?.morph?.metrics?.memPct ?? 0,
        activeForks: data?.forks?.active_count ?? 0,
        latencyMs,
        healthy: true,
      });
    } catch {
      return this.updatePeerHealth(norm, {
        healthy: false,
        latencyMs: Number((performance.now() - t0).toFixed(2)),
      });
    } finally {
      clearTimeout(timer);
    }
  }

  /**
   * Dispatch a single heavy reasoning task with automatic failover off morphed/overloaded workers.
   */
  async routeHeavyTask(
    payload,
    { fetchImpl = globalThis.fetch, authHeadersForPeer = () => ({}) } = {},
  ) {
    const candidates = this.selectHeavyReasoners();
    if (!candidates.length) {
      return { ok: false, error: "no_active_brain_peers", attempted: [] };
    }
    const attempted = [];
    for (const peer of candidates) {
      attempted.push(peer.url);
      const endpoint = peer.kind === "local_daemon" ? `${peer.url}/api/local/dialogue` : `${peer.url}/api/edge/think`;
      try {
        const resp = await fetchImpl(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json", ...authHeadersForPeer(peer) },
          body: JSON.stringify(payload),
        });
        const data = await resp.json().catch(() => ({}));
        // If remote worker just morphed under overload (HTTP 503/429 offload signal), immediately failover!
        if (data?.offloaded || data?.morph?.state === MORPH_STATES.EXTERNAL_SEARCH_INDEX || resp.status === 503) {
          this.updatePeerHealth(peer.url, {
            morphState: data?.morph?.state || MORPH_STATES.EXTERNAL_SEARCH_INDEX,
            cpuPct: data?.morph?.metrics?.cpuPct ?? 90,
            memPct: data?.morph?.metrics?.memPct ?? 90,
          });
          continue;
        }
        if (resp.ok) {
          return { ok: true, served_by: peer.url, kind: peer.kind, attempted, result: data };
        }
      } catch {
        this.updatePeerHealth(peer.url, { healthy: false });
      }
    }
    return { ok: false, error: "all_active_brain_peers_offloaded_or_failed", attempted };
  }

  /**
   * Parallel fan-out across disjoint branches with Early-Stop Cancellation on first verified hit,
   * then broadcast the winning 30B anchor to all sibling domains.
   */
  async dispatchParallelBranches(
    branches,
    {
      fetchImpl = globalThis.fetch,
      authHeadersForPeer = () => ({}),
      broadcastAnchor = true,
    } = {},
  ) {
    const targets = this.selectHeavyReasoners();
    if (!targets.length || !branches.length) {
      return { solved: false, winner: null, cancelled: 0, broadcast_count: 0, peers_used: [] };
    }
    const controllers = branches.map(() => new AbortController());
    let winner = null;
    let cancelled = 0;

    const runs = branches.map((branch, idx) => {
      const peer = targets[idx % targets.length];
      const ctrl = controllers[idx];
      const endpoint = peer.kind === "local_daemon" ? `${peer.url}/api/local/dialogue` : `${peer.url}/api/edge/think`;
      return Promise.resolve()
        .then(async () => {
          const resp = await fetchImpl(endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json", ...authHeadersForPeer(peer) },
            body: JSON.stringify({ ...branch, branch_index: idx }),
            signal: ctrl.signal,
          });
          if (!resp.ok) return { ok: false, peer: peer.url, branch_index: idx };
          const data = await resp.json().catch(() => ({}));
          if (data?.offloaded) {
            this.updatePeerHealth(peer.url, { morphState: MORPH_STATES.EXTERNAL_SEARCH_INDEX });
            return { ok: false, offloaded: true, peer: peer.url, branch_index: idx };
          }
          const isVerified = Boolean(data?.verified || data?.solved);
          if (isVerified && !winner) {
            winner = { peer: peer.url, branch_index: idx, data };
            for (let j = 0; j < controllers.length; j += 1) {
              if (j !== idx && !controllers[j].signal.aborted) {
                controllers[j].abort();
                cancelled += 1;
              }
            }
          }
          return { ok: true, verified: isVerified, peer: peer.url, branch_index: idx, data };
        })
        .catch(() => ({ ok: false, aborted: ctrl.signal.aborted, peer: peer.url, branch_index: idx }));
    });

    const settled = await Promise.all(runs);
    let broadcastCount = 0;
    const anchorHex = winner?.data?.anchor_30b_hex || "";
    if (broadcastAnchor && winner && anchorHex.length === 60) {
      const others = [...this.peers.values()].filter((p) => p.healthy && p.url !== winner.peer && p.kind === "edge_worker");
      await Promise.all(
        others.map(async (peer) => {
          try {
            const r = await fetchImpl(`${peer.url}/api/edge/index/anchor`, {
              method: "POST",
              headers: { "Content-Type": "application/json", ...authHeadersForPeer(peer) },
              body: JSON.stringify({ anchor_30b_hex: anchorHex, hlc: winner.data.hlc || 0, domain: "federation_sync" }),
            });
            if (r.ok) broadcastCount += 1;
          } catch {
            // best-effort sibling anchor sync
          }
        }),
      );
    }

    return {
      solved: Boolean(winner),
      winner,
      cancelled,
      broadcast_count: broadcastCount,
      peers_used: [...new Set(settled.map((s) => s.peer))],
      outcomes: settled,
    };
  }
}
