"""Phase D.1: High-Density Pure-Principle Offline Corpus ETL (``etl_corpus.py``).

Adapts the four curated public high-density knowledge streams specified in
``docs/MASTER_ENGINEERING_PLAN.md`` through ``citadel``'s strict ``CorpusGate``:

1. ``nvidia/OpenCodeReasoning-2`` (Python / C++ code reasoning with ``pass_rate`` filtering)
2. ``bigcode/the-stack-v2`` (full-repo source extracted via deterministic AST ``CodeGraph``)
3. ``project-numina/NuminaMath-LEAN`` & ``nvidia/OpenMathReasoning`` (formal math & Lean 4 proofs)
4. ``TextbookReasoning`` / ``OpenStax`` (first-principles STEM textbook derivations)
5. Public-domain classical poetry & aphorisms (high-entropy concept compression)

Every single record MUST pass ``CorpusGate.admit()``; conversational chitchat filler,
broken syntax, and unverified code without executable assertions are rejected fail-closed.
"""
from __future__ import annotations

import ast
import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from secdogie_citadel.codegraph import CodeGraph
from secdogie_citadel.cortex.corpus import (
    CAT_CODE_QUADRUPLE,
    CAT_DENSE_APHORISM,
    CAT_FIRST_PRINCIPLES,
    CAT_FORMAL_MATH,
    SEED_HIGH_DENSITY_CORPUS,
    CorpusEntry,
    CorpusGate,
)


@dataclass(frozen=True)
class DatasetSpec:
    """Declarative metadata for one supported public high-density corpus source."""

    source_id: str
    hf_repo: str
    category: str
    description: str
    min_pass_rate: float = 0.0


# Strictly banned pixel/image keys stripped fail-closed during real OS A11y trajectory ETL (R3)
FORBIDDEN_PIXEL_FIELDS: frozenset[str] = frozenset(
    {
        "screenshot",
        "screenshots",
        "screenshot_b64",
        "image",
        "images",
        "image_bytes",
        "pixels",
        "frame_rgb",
        "png_b64",
        "jpg_b64",
        "bitmap",
    }
)

DATASET_REGISTRY: dict[str, DatasetSpec] = {
    "open_code_reasoning_2": DatasetSpec(
        source_id="open_code_reasoning_2",
        hf_repo="nvidia/OpenCodeReasoning-2",
        category=CAT_CODE_QUADRUPLE,
        description="1.4M Python + 1.1M C++ verifiable code reasoning & repair samples with pass_rate",
        min_pass_rate=0.5,
    ),
    "the_stack_v2": DatasetSpec(
        source_id="the_stack_v2",
        hf_repo="bigcode/the-stack-v2",
        category=CAT_CODE_QUADRUPLE,
        description="Repository-level source code turned into AST ego-subgraph quadruples via CodeGraph",
    ),
    "numina_math_lean": DatasetSpec(
        source_id="numina_math_lean",
        hf_repo="project-numina/NuminaMath-LEAN",
        category=CAT_FORMAL_MATH,
        description="100K machine-verifiable Lean 4 competition math proofs",
    ),
    "open_math_reasoning": DatasetSpec(
        source_id="open_math_reasoning",
        hf_repo="nvidia/OpenMathReasoning",
        category=CAT_FORMAL_MATH,
        description="306K AoPS problems + 1.7M tool-integrated reasoning solutions",
    ),
    "megamath": DatasetSpec(
        source_id="megamath",
        hf_repo="LLM360/MegaMath",
        category=CAT_FORMAL_MATH,
        description="371.6B formal math derivation pairs for 16K VSA one-shot structural binding",
    ),
    "finemath": DatasetSpec(
        source_id="finemath",
        hf_repo="HuggingFaceTB/finemath",
        category=CAT_FORMAL_MATH,
        description="54B high-density step-by-step mathematical derivations",
    ),
    "proof_pile_2": DatasetSpec(
        source_id="proof_pile_2",
        hf_repo="EleutherAI/proof-pile-2",
        category=CAT_FORMAL_MATH,
        description="55B algebraic, proof-assistant, and LaTeX mathematical structures",
    ),
    "fineweb_edu": DatasetSpec(
        source_id="fineweb_edu",
        hf_repo="HuggingFaceFW/fineweb-edu",
        category=CAT_FIRST_PRINCIPLES,
        description="1.3T educational STEM corpus filtered via CorpusGate for JEPA causal representation",
    ),
    "textbook_reasoning": DatasetSpec(
        source_id="textbook_reasoning",
        hf_repo="TextbookReasoning",
        category=CAT_FIRST_PRINCIPLES,
        description="651K university STEM textbook derivations and invariant proofs",
    ),
    "openstax": DatasetSpec(
        source_id="openstax",
        hf_repo="OpenStax",
        category=CAT_FIRST_PRINCIPLES,
        description="CC-licensed university textbook first-principles chapters",
    ),
    "agentnet": DatasetSpec(
        source_id="agentnet",
        hf_repo="xlangai/AgentNet",
        category=CAT_FIRST_PRINCIPLES,
        description="22.6K cross-OS desktop AccessibilityTree(t)->Action->AccessibilityTree(t+1) trajectories (zero pixels)",
    ),
    "opengcua": DatasetSpec(
        source_id="opengcua",
        hf_repo="OpenGCUA",
        category=CAT_FIRST_PRINCIPLES,
        description="Desktop GUI semantic AccessibilityTree transition corpus (screenshots stripped fail-closed)",
    ),
    "android_control": DatasetSpec(
        source_id="android_control",
        hf_repo="AndroidControl",
        category=CAT_FIRST_PRINCIPLES,
        description="15K+ mobile AccessibilityTree semantic action transitions (screenshots stripped fail-closed)",
    ),
    "workarena_pp": DatasetSpec(
        source_id="workarena_pp",
        hf_repo="WorkArena++",
        category=CAT_FIRST_PRINCIPLES,
        description="Real enterprise DOM/AccessibilityTree workflow trajectories (zero pixels)",
    ),
    "passive_shadow_obs": DatasetSpec(
        source_id="passive_shadow_obs",
        hf_repo="local/secdogie-life-shadow",
        category=CAT_FIRST_PRINCIPLES,
        description="Local 24/7 passive desktop accessibility cadence & utterance-timing trajectories (zero cloud upload)",
    ),
    "dense_aphorisms": DatasetSpec(
        source_id="dense_aphorisms",
        hf_repo="public-domain/aphorisms",
        category=CAT_DENSE_APHORISM,
        description="Classical poetry and scientific/philosophical maxims for conceptual compression",
    ),
}


def strip_pixel_fields(raw: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Recursively remove any screenshot/image/pixel fields fail-closed (Red Line R3)."""
    stripped = 0
    clean: dict[str, Any] = {}
    for k, v in raw.items():
        if str(k).lower() in FORBIDDEN_PIXEL_FIELDS:
            stripped += 1
            continue
        if isinstance(v, dict):
            sub_clean, sub_n = strip_pixel_fields(v)
            clean[k] = sub_clean
            stripped += sub_n
        else:
            clean[k] = v
    return clean, stripped


def normalize_external_record(source_id: str, raw: dict[str, Any]) -> CorpusEntry | None:
    """Convert one raw dataset record into a ``CorpusEntry`` ready for ``CorpusGate``."""
    spec = DATASET_REGISTRY.get(source_id)
    if spec is None:
        return None

    if source_id == "open_code_reasoning_2":
        pass_rate = float(raw.get("pass_rate", 1.0))
        if pass_rate < spec.min_pass_rate:
            return None
        code = str(raw.get("code") or raw.get("solution") or "").strip()
        problem = str(raw.get("spec") or raw.get("question") or raw.get("problem") or "").strip()
        tests = str(raw.get("assertions") or raw.get("tests") or raw.get("unit_tests") or "").strip()
        return CorpusEntry(
            category=CAT_CODE_QUADRUPLE,
            title=str(raw.get("title") or raw.get("id") or "open_code_reasoning_2"),
            spec=problem,
            content=code,
            assertions=tests,
            language=str(raw.get("language") or "python"),
            tags=("open_code_reasoning_2", f"pass_rate:{round(pass_rate, 2)}"),
        )

    if source_id in ("numina_math_lean", "open_math_reasoning", "megamath", "finemath", "proof_pile_2"):
        stmt = str(raw.get("formal_statement") or raw.get("axiom") or raw.get("problem") or raw.get("theorem") or "").strip()
        op = str(raw.get("operator") or "").strip()
        proof = str(raw.get("formal_proof") or raw.get("conclusion") or raw.get("solution") or raw.get("proof") or raw.get("text") or "").strip()
        if stmt and op and proof:
            combined = f"Premise: {stmt} | Operator: {op} => Conclusion: {proof}"
        else:
            combined = f"{stmt} => {proof}".strip(" =>")
        return CorpusEntry(
            category=CAT_FORMAL_MATH,
            title=str(raw.get("title") or raw.get("id") or source_id),
            content=combined,
            language="lean4" if source_id == "numina_math_lean" else "math",
            tags=(source_id,),
        )

    if source_id in ("fineweb_edu", "textbook_reasoning", "openstax"):
        question = str(raw.get("question") or raw.get("principle") or "").strip()
        answer = str(raw.get("answer") or raw.get("derivation") or raw.get("content") or raw.get("text") or "").strip()
        body = f"Invariant: {question} -> {answer}" if question and answer else (answer or question)
        return CorpusEntry(
            category=CAT_FIRST_PRINCIPLES,
            title=str(raw.get("title") or raw.get("chapter") or source_id),
            content=body,
            language=str(raw.get("language") or "en"),
            tags=(source_id,),
        )

    if source_id in ("agentnet", "opengcua", "android_control", "workarena_pp", "passive_shadow_obs"):
        # Strictly strip ALL screenshot / image / pixel fields fail-closed (Red Line R3)
        clean, stripped_n = strip_pixel_fields(raw)
        a11y_before = clean.get("a11y_before") or clean.get("accessibility_tree_before") or clean.get("tree_t") or ""
        action = clean.get("action") or clean.get("semantic_action") or ""
        a11y_after = clean.get("a11y_after") or clean.get("accessibility_tree_after") or clean.get("tree_t1") or ""
        if isinstance(a11y_before, (dict, list)):
            a11y_before = json.dumps(a11y_before, ensure_ascii=False, sort_keys=True)
        if isinstance(action, (dict, list)):
            action = json.dumps(action, ensure_ascii=False, sort_keys=True)
        if isinstance(a11y_after, (dict, list)):
            a11y_after = json.dumps(a11y_after, ensure_ascii=False, sort_keys=True)
        before_s = str(a11y_before).strip()
        act_s = str(action).strip()
        after_s = str(a11y_after).strip()
        if not (before_s and act_s and after_s):
            return None
        body = f"Invariant A11yTransition: Tree(t)={before_s} -> Action={act_s} -> Tree(t+1)={after_s}"
        return CorpusEntry(
            category=CAT_FIRST_PRINCIPLES,
            title=str(clean.get("title") or clean.get("id") or f"{source_id}:transition"),
            content=body,
            language="a11y",
            tags=(source_id, "zero_pixel_a11y", f"pixels_stripped:{stripped_n}"),
        )

    if source_id == "dense_aphorisms":
        return CorpusEntry(
            category=CAT_DENSE_APHORISM,
            title=str(raw.get("title") or "aphorism"),
            content=str(raw.get("content") or raw.get("text") or "").strip(),
            language=str(raw.get("language") or "zh"),
            tags=("dense_aphorism",),
        )

    if source_id == "the_stack_v2":
        return CorpusEntry(
            category=CAT_CODE_QUADRUPLE,
            title=str(raw.get("title") or raw.get("path") or "the_stack_v2"),
            spec=str(raw.get("spec") or ""),
            content=str(raw.get("content") or raw.get("code") or ""),
            assertions=str(raw.get("assertions") or ""),
            language=str(raw.get("language") or "python"),
            tags=("the_stack_v2",),
        )
    return None


def extract_repo_quadruples(repo_root: str | Path, *, max_entries: int = 256) -> list[CorpusEntry]:
    """Extract verified ``(spec, ast_subgraph, code, test_assertions)`` quadruples from a Python repo.

    Uses ``CodeGraph`` to pair each defined function with its 1-hop AST dependency neighborhood
    and matching ``test_*`` functions from the repository's test files.
    """
    root = Path(repo_root).resolve()
    cg = CodeGraph()
    cg.build(root)

    # Collect test functions by symbol tokens they reference
    test_sources: list[tuple[str, str]] = []
    for py_file in sorted(root.rglob("test_*.py")):
        try:
            src = py_file.read_text(encoding="utf-8")
            tree = ast.parse(src)
        except (OSError, SyntaxError):
            continue
        lines = src.splitlines()
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                seg = "\n".join(lines[node.lineno - 1 : getattr(node, "end_lineno", node.lineno)])
                test_sources.append((node.name, seg))

    quadruples: list[CorpusEntry] = []
    snap = cg._snap  # noqa: SLF001 - intentional offline ETL read
    for node in snap.nodes.values():
        if len(quadruples) >= max_entries:
            break
        if node.kind not in ("function", "async_function") or node.name.startswith("test_") or node.name.startswith("_"):
            continue
        src_path = root / node.file_path
        if not src_path.exists():
            continue
        try:
            lines = src_path.read_text(encoding="utf-8").splitlines()
            fn_code = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        except OSError:
            continue

        # Find a matching test referencing this function name
        matching_tests = [seg for _tname, seg in test_sources if node.name in seg]
        if not matching_tests:
            continue

        ego = cg.query_ego_graph(node.node_id, hops=1, max_nodes=8)
        neighbors = ", ".join(n.qualname for n in ego.nodes if n.node_id != node.node_id)[:180]
        spec = (
            f"Function {node.qualname}{node.signature} in {node.file_path}. "
            f"{node.docstring_head or 'Implement verified repository symbol.'} "
            f"AST neighbors: {neighbors or 'standalone'}."
        )
        quadruples.append(
            CorpusEntry(
                category=CAT_CODE_QUADRUPLE,
                title=f"repo:{node.qualname}",
                spec=spec,
                content=fn_code,
                assertions="\n\n".join(matching_tests[:2]),
                language="python",
                tags=("the_stack_v2", "codegraph_ego", node.file_path),
            )
        )
    return quadruples


def iter_jsonl_file(path: str | Path) -> Iterator[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s:
                yield json.loads(s)


DEFAULT_MAX_POETICS_RATIO: float = 0.05


@dataclass(frozen=True)
class ETLReport:
    total_seen: int
    admitted: int
    rejected: int
    by_category: dict[str, int]
    output_jsonl: str
    manifest_path: str
    sha256: str
    poetics_ratio: float = 0.0
    poetics_capped: int = 0


def run_high_density_etl(
    *,
    output_dir: str | Path,
    source_streams: dict[str, Iterable[dict[str, Any]]] | None = None,
    repo_roots: Iterable[str | Path] = (),
    include_seeds: bool = True,
    min_density: float = 0.45,
    max_poetics_ratio: float = DEFAULT_MAX_POETICS_RATIO,
    enforce_poetics_cap: bool | None = None,
) -> ETLReport:
    """Run the full offline high-density corpus ETL through ``CorpusGate`` and write manifest.

    Enforces the Stage-3 pure-principle ratio cap (default ``max_poetics_ratio=0.05``, i.e.
    ``CAT_DENSE_APHORISM`` <= 5% of total admitted corpus) automatically on production-scale
    batches (``>= 20`` non-poetics entries) or whenever ``enforce_poetics_cap=True``.
    """
    staging = CorpusGate(min_density=min_density)
    seen = 0
    rejected = 0

    if include_seeds:
        for entry in SEED_HIGH_DENSITY_CORPUS:
            seen += 1
            if not staging.admit(entry).accepted:
                rejected += 1

    for src_id, stream in (source_streams or {}).items():
        for raw in stream:
            seen += 1
            entry = normalize_external_record(src_id, raw)
            if entry is None:
                rejected += 1
                continue
            if not staging.admit(entry).accepted:
                rejected += 1

    for repo in repo_roots:
        for entry in extract_repo_quadruples(repo):
            seen += 1
            if not staging.admit(entry).accepted:
                rejected += 1

    # Order-independent <= 5% Poetics/Aphorisms cap so classical poetry acts purely as
    # conceptual compression rather than diluting code/math/first-principles reasoning.
    non_poetics = [e for e in staging.entries if e.category != CAT_DENSE_APHORISM]
    poetics = [e for e in staging.entries if e.category == CAT_DENSE_APHORISM]

    clamped_ratio = max(0.0, min(0.99, float(max_poetics_ratio)))
    should_cap = enforce_poetics_cap if enforce_poetics_cap is not None else (len(non_poetics) >= 20)
    poetics_capped = 0
    if should_cap and poetics:
        max_allowed = int((len(non_poetics) * clamped_ratio) / max(1e-9, 1.0 - clamped_ratio))
        if len(poetics) > max_allowed:
            poetics_capped = len(poetics) - max_allowed
            poetics = poetics[:max_allowed]
            rejected += poetics_capped

    gate = CorpusGate(min_density=min_density)
    for entry in non_poetics + poetics:
        gate.admit(entry)

    admitted = len(gate.entries)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "high_density_corpus.jsonl"
    gate.save_jsonl(jsonl_path)

    digest = hashlib.sha256(jsonl_path.read_bytes()).hexdigest()
    by_cat: dict[str, int] = {}
    for e in gate.entries:
        by_cat[e.category] = by_cat.get(e.category, 0) + 1
    poetics_ratio = round(by_cat.get(CAT_DENSE_APHORISM, 0) / max(1, admitted), 4)

    manifest_path = out_dir / "corpus_manifest.json"
    manifest = {
        "total_seen": seen,
        "admitted": admitted,
        "rejected": rejected,
        "by_category": by_cat,
        "poetics_ratio": poetics_ratio,
        "poetics_capped": poetics_capped,
        "max_poetics_ratio": clamped_ratio,
        "output_jsonl": str(jsonl_path.name),
        "sha256": digest,
        "datasets_supported": sorted(DATASET_REGISTRY.keys()),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return ETLReport(
        total_seen=seen,
        admitted=admitted,
        rejected=rejected,
        by_category=by_cat,
        output_jsonl=str(jsonl_path),
        manifest_path=str(manifest_path),
        sha256=digest,
        poetics_ratio=poetics_ratio,
        poetics_capped=poetics_capped,
    )


__all__ = [
    "DATASET_REGISTRY",
    "DEFAULT_MAX_POETICS_RATIO",
    "DatasetSpec",
    "ETLReport",
    "extract_repo_quadruples",
    "iter_jsonl_file",
    "normalize_external_record",
    "run_high_density_etl",
]
