"""HippoRAG Multi-Hop Personalized PageRank (PPR) Associative Graph over 30B Anchors.

Inspired by *HippoRAG: Neurobiologically Inspired Long-Term Memory for Large Language Models*
(arXiv:2405.14831): builds a sparse weighted concept co-occurrence & causal relation graph
above ``HippocampalAnchorStore`` (30-byte anchors) and ``ProductKeyMemoryLayer``.

In a **single step** of sparse Personalized PageRank power iteration, SecDogie diffuses
activation across 3–5 causal hops (``AST:calls``, ``MATH:implies``, ``CAUSAL:causes``,
``CO_OCCURS``) without multi-round LLM prompting or gradient retraining. When PPR uncovers
a high-surprise non-obvious association at distance >= 3 hops, it feeds directly into
``ProactiveUtteranceScheduler`` so ALI speaks up with the discovery.

Supports commutative, idempotent edge export & merge for cross-device Merkle-DAG sync.
Strictly zero regular expressions, zero third-party pretrained weights (Red Lines R1–R2).
"""
from __future__ import annotations

import hashlib
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class ConceptEdge:
    """One typed weighted link in the hippocampal-neocortical concept graph."""

    src: str
    dst: str
    relation: str = "co_occurs"
    weight: float = 1.0
    anchor_id: str = ""
    origin_node: str = "local"

    def edge_key(self) -> tuple[str, str, str]:
        return (self.src, self.dst, self.relation)

    def to_dict(self) -> dict[str, Any]:
        return {
            "src": self.src,
            "dst": self.dst,
            "relation": self.relation,
            "weight": round(float(self.weight), 4),
            "anchor_id": self.anchor_id,
            "origin_node": self.origin_node,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConceptEdge:
        return cls(
            src=str(data["src"]),
            dst=str(data["dst"]),
            relation=str(data.get("relation", "co_occurs")),
            weight=float(data.get("weight", 1.0)),
            anchor_id=str(data.get("anchor_id", "")),
            origin_node=str(data.get("origin_node", "remote")),
        )


@dataclass(frozen=True)
class PPRNodeHit:
    concept_id: str
    ppr_score: float
    min_hops: int
    surprise_score: float
    path: tuple[str, ...]
    anchor_ids: tuple[str, ...]


@dataclass(frozen=True)
class MultiHopPPRResult:
    seeds: tuple[str, ...]
    hits: tuple[PPRNodeHit, ...]
    iterations: int
    converged: bool
    top_surprise_hit: PPRNodeHit | None


class HippoPPRGraph:
    """Sparse concept co-occurrence & causal graph supporting 3–5 hop Personalized PageRank."""

    def __init__(self, *, surprise_threshold: float = 0.65) -> None:
        self.surprise_threshold = float(surprise_threshold)
        self._nodes: dict[str, int] = {}
        self._id_to_node: list[str] = []
        self._edges: dict[tuple[str, str, str], ConceptEdge] = {}
        # Adjacency: node -> dict[neighbor, total_weight]
        self._adj: dict[str, dict[str, float]] = {}
        self._node_anchors: dict[str, set[str]] = {}

    def __len__(self) -> int:
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    def _ensure_node(self, concept_id: str) -> int:
        cid = str(concept_id).strip()
        idx = self._nodes.get(cid)
        if idx is None:
            idx = len(self._id_to_node)
            self._nodes[cid] = idx
            self._id_to_node.append(cid)
            self._adj[cid] = {}
            self._node_anchors[cid] = set()
        return idx

    def add_edge(
        self,
        src: str,
        dst: str,
        *,
        relation: str = "co_occurs",
        weight: float = 1.0,
        anchor_id: str = "",
        origin_node: str = "local",
        bidirectional: bool = True,
        reverse_weight_ratio: float = 0.72,
        epistemic_origin: int = 0,
    ) -> None:
        """Insert or strengthen one typed causal/co-occurrence link in a single pass."""
        from .provenance import require_local_verified_origin

        require_local_verified_origin(epistemic_origin, context="HippoPPRGraph.add_edge")
        s = str(src).strip()
        d = str(dst).strip()
        if not s or not d or s == d:
            return
        w = max(0.05, float(weight))
        self._ensure_node(s)
        self._ensure_node(d)
        if anchor_id:
            self._node_anchors[s].add(anchor_id)
            self._node_anchors[d].add(anchor_id)

        key = (s, d, relation)
        prev = self._edges.get(key)
        new_w = max(prev.weight, w) if prev is not None else w
        self._edges[key] = ConceptEdge(
            src=s,
            dst=d,
            relation=relation,
            weight=new_w,
            anchor_id=anchor_id or (prev.anchor_id if prev else ""),
            origin_node=origin_node,
        )
        self._adj[s][d] = max(self._adj[s].get(d, 0.0), new_w)
        if bidirectional:
            rw = new_w * float(reverse_weight_ratio)
            self._adj[d][s] = max(self._adj[d].get(s, 0.0), rw)

    def add_causal_triple(
        self,
        premise: str,
        operator: str,
        conclusion: str,
        *,
        anchor_id: str = "",
        origin_node: str = "local",
        weight: float = 1.0,
        epistemic_origin: int = 0,
    ) -> None:
        """Record a single-pass ``premise --(operator)--> conclusion`` link."""
        self.add_edge(
            premise,
            conclusion,
            relation=operator,
            weight=weight,
            anchor_id=anchor_id,
            origin_node=origin_node,
            bidirectional=True,
            epistemic_origin=epistemic_origin,
        )

    def add_document_concepts(
        self,
        concepts: Sequence[str],
        *,
        anchor_id: str = "",
        origin_node: str = "local",
        window: int = 2,
        epistemic_origin: int = 0,
    ) -> None:
        """One-pass sliding-window co-occurrence links for concepts extracted from one record."""
        from .provenance import require_local_verified_origin

        require_local_verified_origin(epistemic_origin, context="HippoPPRGraph.add_document_concepts")
        uniq = [str(c).strip() for c in concepts if str(c).strip()]
        for i, a in enumerate(uniq):
            for j in range(i + 1, min(len(uniq), i + 1 + window)):
                if a != uniq[j]:
                    self.add_edge(
                        a,
                        uniq[j],
                        relation="co_occurs",
                        weight=0.9,
                        anchor_id=anchor_id,
                        origin_node=origin_node,
                        epistemic_origin=epistemic_origin,
                    )

    def one_hop_neighbors(self, seed_concepts: Sequence[str], *, top_k: int = 8) -> list[tuple[str, float]]:
        """Direct 1-hop baseline lookup (for apples-to-apples comparison against multi-hop PPR)."""
        seeds = {str(s).strip() for s in seed_concepts if str(s).strip() in self._nodes}
        scores: dict[str, float] = {}
        for s in seeds:
            for nb, w in self._adj.get(s, {}).items():
                if nb in seeds:
                    continue
                scores[nb] = scores.get(nb, 0.0) + w
        return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[: max(1, int(top_k))]

    def _bfs_shortest_paths(self, seeds: Sequence[str], *, max_depth: int = 8) -> dict[str, tuple[int, tuple[str, ...]]]:
        dist: dict[str, tuple[int, tuple[str, ...]]] = {}
        q: deque[tuple[str, int, tuple[str, ...]]] = deque()
        for s in seeds:
            if s in self._nodes and s not in dist:
                dist[s] = (0, (s,))
                q.append((s, 0, (s,)))
        while q:
            cur, d, path = q.popleft()
            if d >= max_depth:
                continue
            for nb in self._adj.get(cur, ()):
                if nb not in dist:
                    nxt_path = (*path, nb)
                    dist[nb] = (d + 1, nxt_path)
                    q.append((nb, d + 1, nxt_path))
        return dist

    def multi_hop_ppr(
        self,
        seed_concepts: Sequence[str],
        *,
        damping: float = 0.86,
        max_iters: int = 40,
        tol: float = 1e-6,
        top_k: int = 10,
        exclude_seeds: bool = True,
        min_hops_filter: int = 1,
    ) -> MultiHopPPRResult:
        """Single-step sparse Personalized PageRank diffusing across 3–5+ causal hops."""
        valid_seeds = tuple(dict.fromkeys(str(s).strip() for s in seed_concepts if str(s).strip() in self._nodes))
        n = len(self._id_to_node)
        if not valid_seeds or n == 0:
            return MultiHopPPRResult(valid_seeds, (), 0, True, None)

        # Build compact COO transition arrays (out-degree row-normalized)
        src_idx: list[int] = []
        dst_idx: list[int] = []
        probs: list[float] = []
        dangling: list[int] = []
        for u_id, u_name in enumerate(self._id_to_node):
            nbrs = self._adj.get(u_name)
            if not nbrs:
                dangling.append(u_id)
                continue
            total_w = sum(nbrs.values())
            if total_w <= 1e-12:
                dangling.append(u_id)
                continue
            inv = 1.0 / total_w
            for v_name, w in nbrs.items():
                src_idx.append(u_id)
                dst_idx.append(self._nodes[v_name])
                probs.append(w * inv)

        src_arr = np.asarray(src_idx, dtype=np.int64)
        dst_arr = np.asarray(dst_idx, dtype=np.int64)
        prob_arr = np.asarray(probs, dtype=np.float64)
        dang_arr = np.asarray(dangling, dtype=np.int64)

        personal = np.zeros(n, dtype=np.float64)
        seed_w = 1.0 / len(valid_seeds)
        for s in valid_seeds:
            personal[self._nodes[s]] = seed_w

        p = personal.copy()
        alpha = max(0.1, min(0.97, float(damping)))
        converged = False
        iters = 0
        for it in range(1, max(1, int(max_iters)) + 1):
            iters = it
            p_next = (1.0 - alpha) * personal
            if src_arr.size > 0:
                np.add.at(p_next, dst_arr, alpha * p[src_arr] * prob_arr)
            if dang_arr.size > 0:
                p_next += alpha * float(np.sum(p[dang_arr])) * personal
            diff = float(np.sum(np.abs(p_next - p)))
            p = p_next
            if diff <= tol:
                converged = True
                break

        bfs = self._bfs_shortest_paths(valid_seeds, max_depth=8)
        seed_set = set(valid_seeds)
        mean_non_seed = float(np.mean([p[i] for i in range(n) if self._id_to_node[i] not in seed_set] or [1e-6]))

        hits: list[PPRNodeHit] = []
        for idx, cname in enumerate(self._id_to_node):
            if exclude_seeds and cname in seed_set:
                continue
            hop_info = bfs.get(cname)
            if hop_info is None:
                continue
            hops, path = hop_info
            if hops < min_hops_filter:
                continue
            score = float(p[idx])
            if score <= 0.0:
                continue
            # Surprise peaks when a distant (>= 3 hop) node receives concentrated PPR mass
            ratio = score / max(1e-9, mean_non_seed)
            hop_bonus = 0.30 if hops <= 1 else (0.58 if hops == 2 else min(1.35, 0.72 + 0.18 * (hops - 2)))
            surprise = min(1.0, round(float(np.tanh(0.48 * ratio) * hop_bonus), 4))
            hits.append(
                PPRNodeHit(
                    concept_id=cname,
                    ppr_score=round(score, 6),
                    min_hops=hops,
                    surprise_score=surprise,
                    path=path,
                    anchor_ids=tuple(sorted(self._node_anchors.get(cname, ())))[:4],
                )
            )
        hits.sort(key=lambda h: h.ppr_score, reverse=True)
        top_hits = tuple(hits[: max(1, int(top_k))])
        deep_surprises = [h for h in top_hits if h.min_hops >= 3 and h.surprise_score >= self.surprise_threshold]
        deep_surprises.sort(key=lambda h: (h.surprise_score, h.ppr_score), reverse=True)
        return MultiHopPPRResult(
            seeds=valid_seeds,
            hits=top_hits,
            iterations=iters,
            converged=converged,
            top_surprise_hit=deep_surprises[0] if deep_surprises else None,
        )

    def emit_proactive_insights(self, result: MultiHopPPRResult, scheduler: Any) -> Any:
        """Push high-surprise >=3-hop HippoRAG discovery into ``ProactiveUtteranceScheduler``."""
        hit = result.top_surprise_hit
        if hit is None or scheduler is None or not hasattr(scheduler, "consider"):
            return None
        chain = " -> ".join(hit.path)
        text = (
            f"HippoRAG 多跳扩散发现 {hit.min_hops} 跳隐藏因果关联：{chain}"
            f"（PPR={hit.ppr_score:.4f}，惊奇度 {hit.surprise_score:.2f}）。"
        )
        _dec, ev = scheduler.consider(
            candidate_text=text,
            surprise_score=hit.surprise_score,
            provenance=f"DMN 自省 · HippoRAG {hit.min_hops} 跳关联",
            anchor_ids=hit.anchor_ids,
            metadata={"ppr_score": hit.ppr_score, "min_hops": hit.min_hops, "path": list(hit.path)},
        )
        return ev

    def export_edges(self) -> list[dict[str, Any]]:
        return [self._edges[k].to_dict() for k in sorted(self._edges.keys())]

    def merge_edges(self, edges: Iterable[dict[str, Any] | ConceptEdge]) -> int:
        """Commutative idempotent edge merge for cross-device Merkle-DAG sync."""
        added = 0
        for item in edges:
            e = item if isinstance(item, ConceptEdge) else ConceptEdge.from_dict(item)
            key = e.edge_key()
            if key not in self._edges:
                added += 1
            self.add_edge(
                e.src,
                e.dst,
                relation=e.relation,
                weight=e.weight,
                anchor_id=e.anchor_id,
                origin_node=e.origin_node,
                bidirectional=True,
            )
        return added

    def merkle_digest_hex(self) -> str:
        """Deterministic order-independent graph digest across synced nodes."""
        h = hashlib.blake2b(digest_size=16, person=b"sd-hppr1")
        for key in sorted(self._edges.keys()):
            e = self._edges[key]
            h.update(f"{e.src}|{e.relation}|{e.dst}|{e.weight:.3f}".encode())
        return h.hexdigest()


__all__ = [
    "ConceptEdge",
    "HippoPPRGraph",
    "MultiHopPPRResult",
    "PPRNodeHit",
]
