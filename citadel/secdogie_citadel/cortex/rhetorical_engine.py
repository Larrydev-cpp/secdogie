"""Adaptive Style Residual + Cross-Plate Structural Metaphor Engine (``rhetorical_engine.py``).

Replaces rigid assistant phrasing modules with two zero-persona, R1–R7 pure mechanisms:
  1. **Adaptive Style Residual (``StyleResidualAdapter``)** — tracks continuous 5D
     stylistic coordinates (``poetic_density``, ``brevity_density``, ``directness``,
     ``candor``, ``cadence_variance``) directly from user/context structural signals
     (sentence pacing, token length distribution, punctuation rhythm) with ZERO
     preset persona strings and ZERO regular expressions (passes ``test_no_text.py``).
  2. **Cross-Plate Structural Metaphor Engine (``CrossPlateMetaphorEngine``)** —
     performs 16,384-dim VSA structural analogy mapping
     ``SourcePlate ⊗ Relation⁻¹ ⊗ TargetPlate`` across distant knowledge plates to
     retrieve structurally isomorphic relation subgraphs, emitting non-cliché original
     metaphors and structured long-form ``RhetoricalBlueprint`` skeletons plus a
     ``PluggableLanguageRenderer`` protocol (ready for pure R1 ``SDT158`` decoders).

Strictly obeys R1–R7: zero pretrained weights, zero regex, zero pixels, zero preset personas.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import numpy as np

VSA_METAPHOR_DIM = 16384


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def _bipolar_16k(seed_key: str, *, dim: int = VSA_METAPHOR_DIM) -> np.ndarray:
    """Deterministic 16,384-dim {-1, +1} VSA hypervector generated purely via BLAKE2b (R1)."""
    # Expand compact deterministic stream using 64-byte keyed blocks (fast & portable)
    seed = hashlib.blake2b(seed_key.encode("utf-8"), digest_size=32, person=b"rf-vsa16").digest()
    rng = np.random.default_rng(int.from_bytes(seed[:8], "little"))
    return rng.choice(np.array([-1.0, 1.0], dtype=np.float32), size=dim)


def _permute_rel(vec: np.ndarray, steps: int = 1) -> np.ndarray:
    """Unitary cyclic shift representing directional relational binding (invertible via -steps)."""
    return np.roll(vec, steps)


def _normalize(vec: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(vec))
    if n <= 1e-9:
        return np.zeros_like(vec)
    return (vec / n).astype(np.float32)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def _split_clauses_no_regex(text: str) -> list[str]:
    """Split utterance into clauses purely via character scanning (zero regex — R2)."""
    delimiters = frozenset({".", "!", "?", ";", "。", "！", "？", "；", "\n"})
    clauses: list[str] = []
    buf: list[str] = []
    for ch in text:
        if ch in delimiters:
            piece = "".join(buf).strip()
            if piece:
                clauses.append(piece)
            buf.clear()
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        clauses.append(tail)
    return clauses


def _split_tokens_no_regex(text: str) -> list[str]:
    """Whitespace & punctuation token splitter using pure char scans (zero regex — R2)."""
    tokens: list[str] = []
    buf: list[str] = []
    for ch in text:
        if ch.isalnum() or ch in ("_", "-", "'"):
            buf.append(ch)
        else:
            if buf:
                tokens.append("".join(buf))
                buf.clear()
    if buf:
        tokens.append("".join(buf))
    return tokens


@dataclass(frozen=True)
class StyleVector:
    """Continuous 5D stylistic space (no discrete personas, no hardcoded templates)."""

    poetic_density: float = 0.40
    brevity_density: float = 0.50
    directness: float = 0.65
    candor: float = 0.70
    cadence_variance: float = 0.45

    def as_tuple(self) -> tuple[float, float, float, float, float]:
        return (
            round(_clamp01(self.poetic_density), 4),
            round(_clamp01(self.brevity_density), 4),
            round(_clamp01(self.directness), 4),
            round(_clamp01(self.candor), 4),
            round(_clamp01(self.cadence_variance), 4),
        )

    def residual_from(self, baseline: StyleVector) -> tuple[float, float, float, float, float]:
        a = self.as_tuple()
        b = baseline.as_tuple()
        return tuple(round(x - y, 4) for x, y in zip(a, b, strict=True))  # type: ignore[return-value]

    def to_dict(self) -> dict[str, float]:
        p, br, d, c, cv = self.as_tuple()
        return {
            "poetic_density": p,
            "brevity_density": br,
            "directness": d,
            "candor": c,
            "cadence_variance": cv,
        }


class StyleResidualAdapter:
    """Continuously tracks user/context style residuals via EMA on structural text metrics."""

    def __init__(self, *, baseline: StyleVector | None = None, ema_alpha: float = 0.38) -> None:
        self.baseline = baseline or StyleVector()
        self.current = self.baseline
        self.ema_alpha = max(0.05, min(0.95, float(ema_alpha)))
        self.observations: int = 0

    def extract_observation(self, text: str) -> StyleVector:
        """Infer continuous 5D style coordinates from pure structural properties of ``text``."""
        cleaned = str(text or "").strip()
        if not cleaned:
            return self.current

        clauses = _split_clauses_no_regex(cleaned)
        tokens = _split_tokens_no_regex(cleaned)
        n_chars = max(1, len(cleaned))
        n_tokens = max(1, len(tokens))

        # 1. Brevity / abbreviation density: short message length + uppercase acronyms + slash/dot shorthands
        short_toks = sum(1 for tok in tokens if len(tok) <= 3 or (tok.isupper() and len(tok) >= 2))
        shorthand_punct = sum(1 for ch in cleaned if ch in ("/", "·", "→", ":", "-"))
        len_brevity = 1.0 / (1.0 + math.exp((n_chars - 90.0) / 35.0))
        brevity = _clamp01(0.50 * len_brevity + 0.35 * (short_toks / n_tokens) + 0.15 * min(1.0, shorthand_punct / 4.0))

        # 2. Cadence variance: coefficient of variation across clause lengths (short-long rhythm)
        if len(clauses) >= 2:
            lens = [max(1, len(c)) for c in clauses]
            mean_l = sum(lens) / len(lens)
            var_l = sum((x - mean_l) ** 2 for x in lens) / len(lens)
            cv_raw = math.sqrt(var_l) / max(1.0, mean_l)
            cadence_var = _clamp01(cv_raw / 0.85)
        else:
            cadence_var = _clamp01(0.25 + 0.20 * min(1.0, cleaned.count(",") / 3.0))

        # 3. Poetic density: newline/stanza breaks, rhythmic comma/dash pauses, lexical diversity
        unique_ratio = len({t.lower() for t in tokens}) / n_tokens
        line_breaks = cleaned.count("\n")
        pause_marks = sum(1 for ch in cleaned if ch in (",", "，", "—", "…", "；", "、"))
        poetic = _clamp01(
            0.35 * unique_ratio
            + 0.30 * min(1.0, pause_marks / max(2.0, len(clauses) * 1.5))
            + 0.25 * min(1.0, line_breaks / 3.0)
            + 0.10 * cadence_var
        )

        # 4. Directness: concise clauses + low hedge-punctuation + crisp declarative/imperative ending
        avg_clause_chars = sum(len(c) for c in clauses) / max(1, len(clauses))
        directness = _clamp01(1.0 - min(0.75, avg_clause_chars / 140.0) + 0.18 * brevity)

        # 5. Candor: sharp contrast/questioning energy & low filler verbosity
        contrast_marks = sum(1 for ch in cleaned if ch in ("?", "？", "!", "！", ":"))
        candor = _clamp01(0.52 + 0.28 * directness + 0.20 * min(1.0, contrast_marks / 3.0))

        return StyleVector(
            poetic_density=poetic,
            brevity_density=brevity,
            directness=directness,
            candor=candor,
            cadence_variance=cadence_var,
        )

    def observe_utterance(
        self,
        text: str,
        *,
        explicit_residual: Mapping[str, float] | None = None,
    ) -> StyleVector:
        """Update continuous style residual from an utterance and optional explicit offsets."""
        obs = self.extract_observation(text)
        a = self.ema_alpha
        cur = self.current
        poetic = (1.0 - a) * cur.poetic_density + a * obs.poetic_density
        brevity = (1.0 - a) * cur.brevity_density + a * obs.brevity_density
        direct = (1.0 - a) * cur.directness + a * obs.directness
        candor = (1.0 - a) * cur.candor + a * obs.candor
        cadence = (1.0 - a) * cur.cadence_variance + a * obs.cadence_variance

        if explicit_residual:
            poetic += float(explicit_residual.get("poetic_density", 0.0))
            brevity += float(explicit_residual.get("brevity_density", 0.0))
            direct += float(explicit_residual.get("directness", 0.0))
            candor += float(explicit_residual.get("candor", 0.0))
            cadence += float(explicit_residual.get("cadence_variance", 0.0))

        self.current = StyleVector(
            poetic_density=_clamp01(poetic),
            brevity_density=_clamp01(brevity),
            directness=_clamp01(direct),
            candor=_clamp01(candor),
            cadence_variance=_clamp01(cadence),
        )
        self.observations += 1
        return self.current

    def residual(self) -> tuple[float, float, float, float, float]:
        return self.current.residual_from(self.baseline)

    def modulate_clauses(self, clauses: Sequence[str], *, style: StyleVector | None = None) -> str:
        """Shape clause pacing and compression continuously from the active ``StyleVector``."""
        st = style or self.current
        clean = [str(c).strip() for c in clauses if str(c).strip()]
        if not clean:
            return ""
        # High brevity + directness compresses clause count and uses tight punctuation
        if st.brevity_density >= 0.72 and st.directness >= 0.65:
            kept = clean[: max(1, min(len(clean), 2))]
            return " — ".join(kept) if st.poetic_density >= 0.55 else "; ".join(kept)
        # High poetic density + cadence variance alternates paragraph/line cadence
        if st.poetic_density >= 0.65:
            sep = "\n" if st.cadence_variance >= 0.48 else " — "
            return sep.join(clean)
        # Balanced analytical flow
        return " ".join(c if c.endswith((".", "!", "?", "。", "！", "？")) else f"{c}." for c in clean)


@dataclass(frozen=True)
class PlateRelationSubgraph:
    """Compact structural relation graph stored for one coordinate plate."""

    plate_id: int
    domain: str
    triples: tuple[tuple[str, str, str], ...]
    plate_vector: np.ndarray = field(repr=False)
    relation_signature: np.ndarray = field(repr=False)


@dataclass(frozen=True)
class CrossPlateMetaphor:
    """Isomorphic structural analogy mapped between two distant coordinate plates."""

    source_plate_id: int
    source_domain: str
    target_plate_id: int
    target_domain: str
    relation_key: str
    structural_similarity: float
    plate_distance: float
    entity_mappings: tuple[tuple[str, str], ...]
    source_triples: tuple[tuple[str, str, str], ...]
    target_triples: tuple[tuple[str, str, str], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_plate_id": self.source_plate_id,
            "source_domain": self.source_domain,
            "target_plate_id": self.target_plate_id,
            "target_domain": self.target_domain,
            "relation_key": self.relation_key,
            "structural_similarity": round(self.structural_similarity, 6),
            "plate_distance": round(self.plate_distance, 6),
            "entity_mappings": [[a, b] for a, b in self.entity_mappings],
            "source_triples": [list(t) for t in self.source_triples],
            "target_triples": [list(t) for t in self.target_triples],
        }


@dataclass(frozen=True)
class RhetoricalBlueprint:
    """Long-form structural rhetorical skeleton decoupled from surface decoding."""

    thesis: str
    style: StyleVector
    metaphor: CrossPlateMetaphor | None
    evidence_beats: tuple[str, ...]
    cadence_curve: tuple[float, ...]
    structural_bridge: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "thesis": self.thesis,
            "style": self.style.to_dict(),
            "metaphor": self.metaphor.to_dict() if self.metaphor else None,
            "evidence_beats": list(self.evidence_beats),
            "cadence_curve": [round(x, 4) for x in self.cadence_curve],
            "structural_bridge": self.structural_bridge,
        }


@runtime_checkable
class PluggableLanguageRenderer(Protocol):
    """Pluggable decoding interface (ready for future R1 pure SDT158 literary decoders)."""

    def render(self, blueprint: RhetoricalBlueprint) -> str:
        ...


class BlueprintClauseRenderer:
    """Deterministic reference renderer turning a ``RhetoricalBlueprint`` into styled prose."""

    def __init__(self, adapter: StyleResidualAdapter | None = None) -> None:
        self.adapter = adapter or StyleResidualAdapter()

    def render(self, blueprint: RhetoricalBlueprint) -> str:
        clauses: list[str] = [blueprint.thesis]
        if blueprint.structural_bridge:
            clauses.append(blueprint.structural_bridge)
        clauses.extend(blueprint.evidence_beats)
        return self.adapter.modulate_clauses(clauses, style=blueprint.style)


class CrossPlateMetaphorEngine:
    """16K VSA cross-plate structural analogy mapper (``SourcePlate ⊗ Relation⁻¹ ⊗ TargetPlate``)."""

    def __init__(self, *, dim: int = VSA_METAPHOR_DIM) -> None:
        self.dim = int(dim)
        self._plates: dict[int, PlateRelationSubgraph] = {}
        self._symbol_cache: dict[str, np.ndarray] = {}

    def _sym(self, key: str) -> np.ndarray:
        vec = self._symbol_cache.get(key)
        if vec is None:
            vec = _bipolar_16k(key, dim=self.dim)
            self._symbol_cache[key] = vec
        return vec

    def _encode_relation_triple(self, s: str, p: str, o: str) -> np.ndarray:
        vs = self._sym(f"ent:{s.lower()}")
        vp = self._sym(f"rel:{p.lower()}")
        vo = self._sym(f"ent:{o.lower()}")
        # Directional VSA triple binding: S ⊗ perm(+1, R) ⊗ perm(+2, O)
        return (vs * _permute_rel(vp, 1) * _permute_rel(vo, 2)).astype(np.float32)

    def _encode_abstract_relation_pattern(self, triples: Sequence[tuple[str, str, str]]) -> np.ndarray:
        """Role-invariant relational pattern vector capturing graph topology across domains."""
        acc = np.zeros(self.dim, dtype=np.float32)
        node_degree: dict[str, int] = {}
        for s, _p, o in triples:
            node_degree[s] = node_degree.get(s, 0) + 1
            node_degree[o] = node_degree.get(o, 0) + 1
        for s, p, o in triples:
            rel_v = self._sym(f"rel:{p.lower()}")
            deg_s = self._sym(f"deg_s:{min(node_degree[s], 6)}")
            deg_o = self._sym(f"deg_o:{min(node_degree[o], 6)}")
            acc += rel_v * _permute_rel(deg_s, 1) * _permute_rel(deg_o, 2)
        return _normalize(acc)

    def register_plate(
        self,
        plate_id: int,
        domain: str,
        triples: Sequence[tuple[str, str, str]],
    ) -> PlateRelationSubgraph:
        """Index a knowledge plate's relational subgraph into 16K VSA space."""
        norm_triples = tuple((str(s).strip(), str(p).strip(), str(o).strip()) for s, p, o in triples)
        if not norm_triples:
            raise ValueError("register_plate requires at least one (S, P, O) relation triple")
        plate_acc = self._sym(f"plate:{int(plate_id)}:{domain.lower()}").copy()
        for s, p, o in norm_triples:
            plate_acc += self._encode_relation_triple(s, p, o)
        plate_vec = _normalize(plate_acc)
        rel_sig = self._encode_abstract_relation_pattern(norm_triples)
        entry = PlateRelationSubgraph(
            plate_id=int(plate_id),
            domain=str(domain),
            triples=norm_triples,
            plate_vector=plate_vec,
            relation_signature=rel_sig,
        )
        self._plates[int(plate_id)] = entry
        return entry

    def compute_analogy_vector(
        self,
        source_plate_id: int,
        relation_key: str,
        target_plate_id: int,
    ) -> np.ndarray:
        """Exact 16K VSA cross-plate operator: ``SourcePlate ⊗ Relation⁻¹ ⊗ TargetPlate``."""
        src = self._plates[int(source_plate_id)]
        tgt = self._plates[int(target_plate_id)]
        rel_inv = _permute_rel(self._sym(f"rel:{relation_key.lower()}"), -1)
        return _normalize(src.plate_vector * rel_inv * tgt.plate_vector)

    def synthesize_metaphor(
        self,
        source_plate_id: int,
        *,
        relation_key: str = "",
        min_plate_distance: float = 0.50,
    ) -> CrossPlateMetaphor | None:
        """Find the highest-isomorphism relation subgraph in a *distant* knowledge plate."""
        if int(source_plate_id) not in self._plates:
            return None
        src = self._plates[int(source_plate_id)]
        src_rels = {p.lower(): (s, p, o) for s, p, o in src.triples}
        focus_rel = relation_key.lower().strip() if relation_key else src.triples[0][1].lower()
        rel_inv = _permute_rel(self._sym(f"rel:{focus_rel}"), -1)

        best: tuple[float, PlateRelationSubgraph, float, list[tuple[str, str]]] | None = None
        for pid, cand in self._plates.items():
            if pid == src.plate_id:
                continue
            plate_dist = max(0.0, min(1.0, 1.0 - abs(_cosine(src.plate_vector, cand.plate_vector))))
            if plate_dist < min_plate_distance:
                continue
            # Structural isomorphism score via role-invariant VSA relation signature + cross-plate binding resonance
            sig_sim = _cosine(src.relation_signature, cand.relation_signature)
            analogy_vec = _normalize(src.plate_vector * rel_inv * cand.plate_vector)
            # Check how strongly the cross-plate analogy vector aligns with candidate relational bindings
            cand_rel_vec = _normalize(
                sum((self._encode_relation_triple(s, p, o) for s, p, o in cand.triples), np.zeros(self.dim, dtype=np.float32))
            )
            bind_res = abs(_cosine(analogy_vec, cand_rel_vec))
            # Match isomorphic edges sharing relation predicates
            mappings: list[tuple[str, str]] = []
            seen_pairs: set[tuple[str, str]] = set()
            for cs, cp, co in cand.triples:
                matched_src = src_rels.get(cp.lower())
                if matched_src is not None:
                    for pair in ((matched_src[0], cs), (matched_src[2], co)):
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            mappings.append(pair)
            if not mappings and cand.triples:
                s0, _p0, o0 = src.triples[0]
                cs0, _cp0, co0 = cand.triples[0]
                mappings.extend([(s0, cs0), (o0, co0)])

            rel_overlap = len({p.lower() for _, p, _ in src.triples} & {p.lower() for _, p, _ in cand.triples}) / max(
                1, len({p.lower() for _, p, _ in src.triples})
            )
            score = 0.55 * max(0.0, sig_sim) + 0.35 * rel_overlap + 0.10 * min(1.0, bind_res * 16.0)
            if best is None or score > best[0]:
                best = (score, cand, plate_dist, mappings)

        if best is None:
            return None
        score, cand, plate_dist, mappings = best
        return CrossPlateMetaphor(
            source_plate_id=src.plate_id,
            source_domain=src.domain,
            target_plate_id=cand.plate_id,
            target_domain=cand.domain,
            relation_key=focus_rel,
            structural_similarity=float(score),
            plate_distance=float(plate_dist),
            entity_mappings=tuple(mappings),
            source_triples=src.triples,
            target_triples=cand.triples,
        )

    def build_blueprint(
        self,
        *,
        thesis: str,
        source_plate_id: int,
        evidence_beats: Sequence[str] = (),
        relation_key: str = "",
        style: StyleVector | None = None,
        renderer: PluggableLanguageRenderer | None = None,
    ) -> tuple[RhetoricalBlueprint, str]:
        """Build a ``RhetoricalBlueprint`` and optionally render via a pluggable renderer."""
        st = style or StyleVector()
        metaphor = self.synthesize_metaphor(source_plate_id, relation_key=relation_key)
        bridge = ""
        if metaphor and metaphor.entity_mappings:
            pair_parts = [f"{a} <-> {b}" for a, b in metaphor.entity_mappings[:3]]
            bridge = f"[{metaphor.source_domain} -> {metaphor.target_domain} | {metaphor.relation_key}: {', '.join(pair_parts)}]"

        n_beats = max(1, len(evidence_beats) + (2 if bridge else 1))
        cadence = tuple(
            round(_clamp01(0.45 + 0.35 * st.cadence_variance * math.sin((i + 1) * 1.3)), 4)
            for i in range(n_beats)
        )
        blueprint = RhetoricalBlueprint(
            thesis=str(thesis).strip(),
            style=st,
            metaphor=metaphor,
            evidence_beats=tuple(str(b).strip() for b in evidence_beats if str(b).strip()),
            cadence_curve=cadence,
            structural_bridge=bridge,
        )
        active_renderer = renderer or BlueprintClauseRenderer()
        rendered = active_renderer.render(blueprint)
        return blueprint, rendered


__all__ = [
    "VSA_METAPHOR_DIM",
    "BlueprintClauseRenderer",
    "CrossPlateMetaphor",
    "CrossPlateMetaphorEngine",
    "PlateRelationSubgraph",
    "PluggableLanguageRenderer",
    "RhetoricalBlueprint",
    "StyleResidualAdapter",
    "StyleVector",
]
