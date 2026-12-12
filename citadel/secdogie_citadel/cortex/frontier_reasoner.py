"""Unified Frontier Reasoner fusing SDMEM001, HippoRAG PPR, DreamCoder, HRM, VSA & muPC/TTT.

End-to-end deterministic reasoning backbone uniting the standalone modules from
``secdogie_citadel.cortex`` and ``secdogie_citadel.mind`` with the resource-bounded
``SymbolicVerifierLoop``:

1. **SDMEM001 v2 mmap recall** (``MultiShardMemoryPool`` / ``ProductKeyMemoryLayer``)
2. **HippoRAG PPR multi-hop evidence graph** (``HippoPPRGraph``)
3. **DreamCoder abstraction library** (``AbstractionLibrary`` Wake-Sleep MDL macros)
4. **HRM dual-clock planner** (``HRMRecurrentCore`` slow-H / fast-L equilibrium)
5. **Episode-VSA one-shot state binding** (128-byte orthogonal bipolar coordinate + cleanup)
6. **muPC / Agentic-TTT fast-weight adaptation** (``MuPCNetwork`` + ``AgenticTTTEngine``
   with trust-region clip ``0.08`` and **bit-exact snapshot rollback on failure**)

Strictly zero third-party pretrained weights (R1), zero regular expressions (R2),
zero pixel capture (R3), zero cloud plaintext (R6).
"""
from __future__ import annotations

import ast
import hashlib
import itertools
import math
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from secdogie_citadel.mind.abstraction_library import AbstractionLibrary, SleepAbstractionReport

from .episode_vsa import CleanupCodebook, bind_episode, decode_episode
from .hippo_ppr import HippoPPRGraph, MultiHopPPRResult
from .hrm_recurrent import HRMReasoningResult, HRMRecurrentCore
from .memory_layer import MultiShardMemoryPool
from .mupc_ttt import (
    MUPC_TRUST_REGION_CLIP,
    AgenticTTTEngine,
    MuPCNetwork,
    TTTAdaptationReport,
    TTTPolicy,
)
from .verifier_loop import (
    GRID_PRIMITIVES,
    SAFE_FORMAL_FUNCS,
    CandidateHypothesis,
    GridConstraintProfile,
    SandboxLimits,
    SymbolicVerifierLoop,
    VerificationResidual,
    VerificationResult,
    eval_safe_expr,
    expand_grid_ops,
)

DEFAULT_LATENT_DIM = 64
_OP_VOCAB_HEAD = 32
QUERY_GROUNDING_FLOOR = 0.35


# ---------------------------------------------------------------------------
# Zero-regex deterministic tokenization & dense feature projection
# ---------------------------------------------------------------------------


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0x3040 <= code <= 0x30FF
        or 0xAC00 <= code <= 0xD7AF
    )


def extract_concept_tokens(text: str, *, max_tokens: int = 24) -> tuple[str, ...]:
    """Extract deterministic ASCII/identifier and CJK bi-gram tokens without regex (R2)."""
    if not text:
        return ()
    tokens: list[str] = []
    seen: set[str] = set()
    ascii_buf: list[str] = []
    cjk_buf: list[str] = []

    def _flush_ascii() -> None:
        if not ascii_buf:
            return
        tok = "".join(ascii_buf).strip("._-:/").lower()
        ascii_buf.clear()
        if len(tok) >= 2 and tok not in seen:
            seen.add(tok)
            tokens.append(tok)

    def _flush_cjk() -> None:
        if not cjk_buf:
            return
        run = "".join(cjk_buf)
        cjk_buf.clear()
        if len(run) == 1:
            if run not in seen:
                seen.add(run)
                tokens.append(run)
            return
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in seen:
                seen.add(bg)
                tokens.append(bg)
                if len(tokens) >= max_tokens:
                    return

    for ch in text:
        if ch.isascii() and (ch.isalnum() or ch in ("_", "-", ".", ":")):
            _flush_cjk()
            ascii_buf.append(ch)
        elif _is_cjk(ch):
            _flush_ascii()
            cjk_buf.append(ch)
        else:
            _flush_ascii()
            _flush_cjk()
        if len(tokens) >= max_tokens:
            break
    _flush_ascii()
    _flush_cjk()
    return tuple(tokens[:max_tokens])


def _hash_unit_vec(tag: str, dim: int = DEFAULT_LATENT_DIM) -> np.ndarray:
    """Deterministic blake2b bipolar projection scaled to unit L2 norm."""
    out = np.empty(dim, dtype=np.float32)
    filled = 0
    block = 0
    raw_tag = tag.encode("utf-8", errors="ignore")
    while filled < dim:
        digest = hashlib.blake2b(raw_tag + block.to_bytes(2, "little"), digest_size=64, person=b"sd-ufrv1").digest()
        for byte in digest:
            out[filled] = (float(byte) - 127.5) / 127.5
            filled += 1
            if filled >= dim:
                break
        block += 1
    nrm = float(np.linalg.norm(out))
    return (out / nrm).astype(np.float32) if nrm > 1e-8 else out


def encode_task_vector(
    label: str,
    *,
    dim: int = DEFAULT_LATENT_DIM,
    tokens: Sequence[str] = (),
    residual_vec: Sequence[float] = (),
    memory_hits: Sequence[dict[str, Any]] = (),
    ppr_hits: Sequence[dict[str, Any]] = (),
) -> np.ndarray:
    """Project prompt/tokens + SDMEM recall + HippoRAG PPR + residuals into one ``dim`` vector."""
    acc = _hash_unit_vec(f"TASK:{label}", dim) * 0.65
    for tok in tokens[:16]:
        acc = acc + 0.18 * _hash_unit_vec(f"TOK:{tok}", dim)
    for mh in memory_hits[:4]:
        cid = str(mh.get("concept_id", ""))
        sim = float(mh.get("similarity", 0.5))
        if cid:
            acc = acc + (0.28 * sim) * _hash_unit_vec(f"MEM:{cid}", dim)
    for ph in ppr_hits[:5]:
        cid = str(ph.get("concept_id", ""))
        sc = float(ph.get("ppr_score", 0.1))
        if cid:
            acc = acc + (0.35 * min(1.0, sc * 3.0)) * _hash_unit_vec(f"PPR:{cid}", dim)
    if residual_vec:
        r_arr = np.asarray(residual_vec, dtype=np.float32).ravel()
        take = min(dim, r_arr.size)
        acc[:take] = acc[:take] + 0.55 * r_arr[:take]
    nrm = float(np.linalg.norm(acc))
    return (acc / nrm).astype(np.float32) if nrm > 1e-8 else acc


def _ops_target_vector(ops: Sequence[str], out_dim: int = _OP_VOCAB_HEAD) -> np.ndarray:
    """Encode an operator/tag tuple into a compact dense target vector for MuPC / Agentic-TTT."""
    tgt = np.zeros(out_dim, dtype=np.float32)
    for pos, op in enumerate(ops[:8]):
        digest = hashlib.blake2b(op.encode("utf-8"), digest_size=8, person=b"sd-optgt").digest()
        i1 = digest[0] % out_dim
        i2 = digest[1] % out_dim
        weight = 1.0 / (1.0 + 0.15 * pos)
        tgt[i1] += weight
        tgt[i2] += 0.5 * weight
    nrm = float(np.linalg.norm(tgt))
    return (tgt / nrm).astype(np.float32) if nrm > 1e-8 else tgt


# ---------------------------------------------------------------------------
# Public task / result contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FrontierTask:
    """Structured task submitted to ``UnifiedFrontierReasoner.solve``."""

    task_id: str
    domain: str  # "grid" | "code_fix" | "formal" | "query"
    prompt: str = ""
    # Grid domain
    examples: tuple[tuple[Sequence[Sequence[int]], Sequence[Sequence[int]]], ...] = ()
    held_out_examples: tuple[tuple[Sequence[Sequence[int]], Sequence[Sequence[int]]], ...] = ()
    allowed_ops: tuple[str, ...] = ()
    max_depth: int = 3
    # Code-fix domain (real multi-file pytest)
    repo_dir: str | Path | None = None
    test_paths: tuple[str, ...] = ()
    hidden_test_paths: tuple[str, ...] = ()
    candidate_files: tuple[str, ...] = ()
    # Formal math / crypto / protocol invariant domain
    invariants: tuple[str, ...] = ()
    free_vars: tuple[str, ...] = ()
    domain_values: Mapping[str, Sequence[Any]] = field(default_factory=dict)
    domain_cases: tuple[Mapping[str, Any], ...] = ()
    held_out_cases: tuple[Mapping[str, Any], ...] = ()
    # Shared search & evidence parameters
    seed_concepts: tuple[str, ...] = ()
    budget: int = 64
    node_ids: tuple[str, ...] = ("node-1",)
    locale: str = "zh"


@dataclass(frozen=True)
class FrontierReasoningResult:
    """Complete verified reasoning outcome and 6-stage telemetry."""

    task_id: str
    domain: str
    solved: bool
    verified: bool
    answer: str
    solution_ops: tuple[str, ...] = ()
    expanded_ops: tuple[str, ...] = ()
    compressed_ops: tuple[str, ...] = ()
    patch_map: dict[str, str] = field(default_factory=dict)
    witness: dict[str, Any] = field(default_factory=dict)
    pass_at_1: bool = False
    score: float = 0.0
    attempts: int = 0
    pruned_by_residual: int = 0
    memory_hits: tuple[dict[str, Any], ...] = ()
    ppr_hits: tuple[dict[str, Any], ...] = ()
    abstractions_used: tuple[str, ...] = ()
    hrm_steps: int = 0
    hrm_h_updates: int = 0
    hrm_l_updates: int = 0
    hrm_converged: bool = False
    hrm_residual: float = 0.0
    vsa_coord_hex: str = ""
    vsa_slots: dict[str, str] = field(default_factory=dict)
    ttt_triggered: bool = False
    ttt_committed: bool = False
    ttt_rolled_back: bool = False
    ttt_reason: str = "not_run"
    node_winner: str = ""
    nodes_searched: tuple[str, ...] = ()
    per_node_attempts: dict[str, int] = field(default_factory=dict)
    merged_abstractions: int = 0
    residuals: tuple[dict[str, Any], ...] = ()
    traces: tuple[dict[str, str], ...] = ()
    elapsed_ms: float = 0.0
    outcome: str = ""
    knowledge_gap: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "domain": self.domain,
            "solved": self.solved,
            "verified": self.verified,
            "outcome": self.outcome,
            "answer": self.answer,
            "knowledge_gap": dict(self.knowledge_gap) if self.knowledge_gap is not None else None,
            "solution_ops": list(self.solution_ops),
            "expanded_ops": list(self.expanded_ops),
            "compressed_ops": list(self.compressed_ops),
            "patch_files": sorted(self.patch_map.keys()),
            "witness": dict(self.witness),
            "pass_at_1": self.pass_at_1,
            "score": round(float(self.score), 6),
            "attempts": self.attempts,
            "pruned_by_residual": self.pruned_by_residual,
            "memory_hits": list(self.memory_hits),
            "ppr_hits": list(self.ppr_hits),
            "abstractions_used": list(self.abstractions_used),
            "hrm": {
                "steps": self.hrm_steps,
                "h_updates": self.hrm_h_updates,
                "l_updates": self.hrm_l_updates,
                "converged": self.hrm_converged,
                "residual": round(float(self.hrm_residual), 5),
            },
            "vsa": {
                "coord_hex": self.vsa_coord_hex,
                "slots": dict(self.vsa_slots),
            },
            "ttt": {
                "triggered": self.ttt_triggered,
                "committed": self.ttt_committed,
                "rolled_back": self.ttt_rolled_back,
                "reason": self.ttt_reason,
            },
            "mesh": {
                "node_winner": self.node_winner,
                "nodes_searched": list(self.nodes_searched),
                "per_node_attempts": dict(self.per_node_attempts),
                "merged_abstractions": self.merged_abstractions,
            },
            "residuals": list(self.residuals[:8]),
            "traces": list(self.traces),
            "elapsed_ms": round(float(self.elapsed_ms), 4),
        }


# ---------------------------------------------------------------------------
# AST surgical mutation generator for multi-file Python bug-fixing
# ---------------------------------------------------------------------------

_COMPARE_SWAPS: dict[type[ast.cmpop], tuple[tuple[str, str], ...]] = {
    ast.Lt: (("<=", "Lt->LtE"), (">", "Lt->Gt"), (">=", "Lt->GtE")),
    ast.LtE: (("<", "LtE->Lt"), (">=", "LtE->GtE"), (">", "LtE->Gt")),
    ast.Gt: ((">=", "Gt->GtE"), ("<", "Gt->Lt"), ("<=", "Gt->LtE")),
    ast.GtE: ((">", "GtE->Gt"), ("<=", "GtE->LtE"), ("<", "GtE->Lt")),
    ast.Eq: (("!=" , "Eq->NotEq"),),
    ast.NotEq: (("==", "NotEq->Eq"),),
}

_BINOP_SWAPS: dict[type[ast.operator], tuple[tuple[str, str], ...]] = {
    ast.Add: (("-", "Add->Sub"),),
    ast.Sub: (("+", "Sub->Add"),),
    ast.Mult: (("//", "Mult->FloorDiv"), ("+", "Mult->Add")),
    ast.FloorDiv: (("/", "FloorDiv->Div"), ("*", "FloorDiv->Mult"), ("%", "FloorDiv->Mod")),
    ast.Div: (("//", "Div->FloorDiv"),),
    ast.Mod: (("//", "Mod->FloorDiv"), ("-", "Mod->Sub")),
    ast.BitAnd: (("|", "BitAnd->BitOr"), ("^", "BitAnd->BitXor")),
    ast.BitOr: (("&", "BitOr->BitAnd"), ("^", "BitOr->BitXor")),
    ast.BitXor: (("&", "BitXor->BitAnd"), ("|", "BitXor->BitOr")),
    ast.LShift: ((">>", "LShift->RShift"),),
    ast.RShift: (("<<", "RShift->LShift"),),
}

_AUGOP_SWAPS: dict[type[ast.operator], tuple[tuple[str, str], ...]] = {
    ast.Add: (("-=", "AugAdd->AugSub"),),
    ast.Sub: (("+=", "AugSub->AugAdd"),),
    ast.BitOr: (("^=", "AugOr->AugXor"), ("&=", "AugOr->AugAnd")),
    ast.BitXor: (("|=", "AugXor->AugOr"),),
    ast.BitAnd: (("|=", "AugAnd->AugOr"),),
}

_OP_TOKEN_STR: dict[type[ast.AST], str] = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.FloorDiv: "//",
    ast.Div: "/",
    ast.Mod: "%",
    ast.BitAnd: "&",
    ast.BitOr: "|",
    ast.BitXor: "^",
    ast.LShift: "<<",
    ast.RShift: ">>",
}

_HEX_MASK_REPAIRS: dict[int, tuple[str, ...]] = {
    0x7F: ("0xFF",),
    0x7FFF: ("0xFFFF",),
    0xFF: ("0xFFFF",),
    0xFE: ("0xFF",),
    0xFFFE: ("0xFFFF",),
}


def _line_col_to_offset(lines: list[str], lineno: int, col: int) -> int:
    return sum(len(lines[i]) for i in range(lineno - 1)) + col


def _replace_span(src: str, start: int, end: int, repl: str) -> str:
    return src[:start] + repl + src[end:]


def _generate_file_ast_repairs(
    rel_path: str,
    src: str,
    *,
    hot_lines: set[int],
    hot_funcs: set[str],
    mined_tags: set[str],
) -> list[tuple[float, str, str, tuple[str, ...]]]:
    """Generate deterministic minimal single-site AST repair mutations for one ``.py`` file.

    Returns ``(priority, rel_path, patched_src, repair_tags)``.
    """
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    lines = src.splitlines(keepends=True)

    # Track enclosing function name per line
    line_func: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lo = getattr(node, "lineno", 0)
            hi = getattr(node, "end_lineno", lo)
            for ln in range(lo, hi + 1):
                line_func[ln] = node.name

    out: list[tuple[float, str, str, tuple[str, ...]]] = []
    seen_src: set[str] = {src}

    def _emit(base_prio: float, node: ast.AST, patched: str, tag: str) -> None:
        if patched in seen_src:
            return
        try:
            ast.parse(patched)
        except SyntaxError:
            return
        seen_src.add(patched)
        ln = getattr(node, "lineno", 0)
        prio = base_prio
        if ln in hot_lines:
            prio += 2.2
        elif any(abs(ln - hl) <= 3 for hl in hot_lines):
            prio += 1.1
        fn_name = line_func.get(ln, "")
        if fn_name and fn_name in hot_funcs:
            prio += 0.9
        if tag in mined_tags:
            prio += 1.65
        out.append((prio, rel_path, patched, (tag, f"file:{rel_path}")))

    for node in ast.walk(tree):
        if not hasattr(node, "lineno") or not hasattr(node, "end_lineno"):
            continue
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
            op_cls = type(node.ops[0])
            swaps = _COMPARE_SWAPS.get(op_cls, ())
            old_tok = _OP_TOKEN_STR.get(op_cls)
            if swaps and old_tok:
                l_end = _line_col_to_offset(lines, node.left.end_lineno, node.left.end_col_offset)
                r_start = _line_col_to_offset(lines, node.comparators[0].lineno, node.comparators[0].col_offset)
                mid = src[l_end:r_start]
                pos = mid.find(old_tok)
                if pos >= 0:
                    for idx, (new_tok, label) in enumerate(swaps):
                        patched = _replace_span(src, l_end + pos, l_end + pos + len(old_tok), new_tok)
                        _emit(1.4 - 0.25 * idx, node, patched, f"ast:Compare:{label}")

        elif isinstance(node, ast.BinOp):
            op_cls = type(node.op)
            swaps = _BINOP_SWAPS.get(op_cls, ())
            old_tok = _OP_TOKEN_STR.get(op_cls)
            if swaps and old_tok:
                l_end = _line_col_to_offset(lines, node.left.end_lineno, node.left.end_col_offset)
                r_start = _line_col_to_offset(lines, node.right.lineno, node.right.col_offset)
                mid = src[l_end:r_start]
                pos = mid.find(old_tok)
                if pos >= 0:
                    for idx, (new_tok, label) in enumerate(swaps):
                        patched = _replace_span(src, l_end + pos, l_end + pos + len(old_tok), new_tok)
                        _emit(1.3 - 0.25 * idx, node, patched, f"ast:BinOp:{label}")

        elif isinstance(node, ast.AugAssign):
            op_cls = type(node.op)
            swaps = _AUGOP_SWAPS.get(op_cls, ())
            old_base = _OP_TOKEN_STR.get(op_cls)
            if swaps and old_base:
                old_tok = f"{old_base}="
                l_end = _line_col_to_offset(lines, node.target.end_lineno, node.target.end_col_offset)
                r_start = _line_col_to_offset(lines, node.value.lineno, node.value.col_offset)
                mid = src[l_end:r_start]
                pos = mid.find(old_tok)
                if pos >= 0:
                    for idx, (new_tok, label) in enumerate(swaps):
                        patched = _replace_span(src, l_end + pos, l_end + pos + len(old_tok), new_tok)
                        _emit(1.35 - 0.2 * idx, node, patched, f"ast:AugAssign:{label}")

        elif isinstance(node, ast.BoolOp) and len(node.values) == 2:
            old_tok = "and" if isinstance(node.op, ast.And) else "or"
            new_tok = "or" if old_tok == "and" else "and"
            l_end = _line_col_to_offset(lines, node.values[0].end_lineno, node.values[0].end_col_offset)
            r_start = _line_col_to_offset(lines, node.values[1].lineno, node.values[1].col_offset)
            mid = src[l_end:r_start]
            pos = mid.find(old_tok)
            if pos >= 0:
                patched = _replace_span(src, l_end + pos, l_end + pos + len(old_tok), new_tok)
                _emit(1.1, node, patched, f"ast:BoolOp:{old_tok}->{new_tok}")

        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("min", "max"):
                repl = "max" if node.func.id == "min" else "min"
                s0 = _line_col_to_offset(lines, node.func.lineno, node.func.col_offset)
                s1 = _line_col_to_offset(lines, node.func.end_lineno, node.func.end_col_offset)
                patched = _replace_span(src, s0, s1, repl)
                _emit(1.25, node, patched, f"ast:Call:{node.func.id}->{repl}")

        elif isinstance(node, ast.Constant):
            s0 = _line_col_to_offset(lines, node.lineno, node.col_offset)
            s1 = _line_col_to_offset(lines, node.end_lineno, node.end_col_offset)
            if isinstance(node.value, bool):
                repl = "False" if node.value else "True"
                patched = _replace_span(src, s0, s1, repl)
                _emit(1.05, node, patched, f"ast:Bool:{node.value}->{repl}")
            elif isinstance(node.value, int):
                val = node.value
                if val in _HEX_MASK_REPAIRS:
                    for repl in _HEX_MASK_REPAIRS[val]:
                        patched = _replace_span(src, s0, s1, repl)
                        _emit(1.15, node, patched, f"ast:Mask:{hex(val)}->{repl}")
                elif -16 <= val <= 16:
                    for delta, dlabel in ((1, "+1"), (-1, "-1")):
                        nv = val + delta
                        if nv < 0 and val == 0:
                            continue
                        patched = _replace_span(src, s0, s1, str(nv))
                        _emit(0.85, node, patched, f"ast:Const:off_by_one:{dlabel}")

        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.USub)):
            s0 = _line_col_to_offset(lines, node.lineno, node.col_offset)
            op0 = _line_col_to_offset(lines, node.operand.lineno, node.operand.col_offset)
            op1 = _line_col_to_offset(lines, node.operand.end_lineno, node.operand.end_col_offset)
            s1 = _line_col_to_offset(lines, node.end_lineno, node.end_col_offset)
            patched = _replace_span(src, s0, s1, src[op0:op1])
            label = "drop_not" if isinstance(node.op, ast.Not) else "drop_neg"
            _emit(0.95, node, patched, f"ast:Unary:{label}")

    out.sort(key=lambda item: (-item[0], item[1], item[3]))
    return out


# ---------------------------------------------------------------------------
# Formal structural tags (general inductive bias for DreamCoder Wake-Sleep)
# ---------------------------------------------------------------------------


def _formal_assignment_tags(assignment: Mapping[str, Any]) -> tuple[str, ...]:
    """Compute pure structural tags for a candidate assignment (zero task hardcoding)."""
    tags: list[str] = []
    int_vals = [v for v in assignment.values() if isinstance(v, int) and not isinstance(v, bool)]
    if not int_vals:
        return ("formal:non_int",)
    if all(v > 0 for v in int_vals):
        tags.append("formal:all_pos")
    if all(v % 2 == 1 for v in int_vals):
        tags.append("formal:all_odd")
    elif any(v % 2 == 1 for v in int_vals):
        tags.append("formal:has_odd")
    if all(v >= 2 and _is_small_prime(v) for v in int_vals):
        tags.append("formal:all_prime")
    elif any(v >= 2 and _is_small_prime(v) for v in int_vals):
        tags.append("formal:has_prime")
    if len(int_vals) >= 2:
        if all(math.gcd(abs(a), abs(b)) == 1 for a, b in itertools.combinations(int_vals, 2)):
            tags.append("formal:pairwise_coprime")
        if int_vals == sorted(int_vals) and len(set(int_vals)) == len(int_vals):
            tags.append("formal:strictly_inc")
        if int_vals[0] > int_vals[-1]:
            tags.append("formal:descending")
    if any(v > 0 and (v & (v - 1)) == 0 for v in int_vals):
        tags.append("formal:has_pow2")
    if any(v % 3 == 1 for v in int_vals):
        tags.append("formal:mod3_eq1")
    return tuple(tags) if tags else ("formal:generic",)


def _is_small_prime(n: int) -> bool:
    if n < 2:
        return False
    if n in (2, 3):
        return True
    if n % 2 == 0 or n % 3 == 0:
        return False
    d = 5
    while d * d <= n:
        if n % d == 0 or n % (d + 2) == 0:
            return False
        d += 6
    return True


# ---------------------------------------------------------------------------
# Zero-regex verifiable expression extractor for live interactive queries
# ---------------------------------------------------------------------------

_EXPR_ALLOWED_CHARS = frozenset("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_+-*/%()[]{},.<>=!&|^~'\" ")
_MATH_OP_CHARS = frozenset("+-*/%<>=!&|^")


def _extract_verifiable_expression(text: str) -> tuple[str, str] | None:
    """Extract an optional verifiable Python/math expression or 1-var equation without regex.

    Returns ``(mode, expr)`` where ``mode`` is ``"eval"`` or ``"solve_eq"``, or ``None``
    for normal prose queries so natural-language requests are never misclassified.
    """
    raw = (text or "").strip().strip("?？!！。;；")
    if not raw or len(raw) > 220:
        return None
    # Normalize common Unicode math symbols cleanly
    norm = (
        raw.replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("（", "(")
        .replace("）", ")")
        .replace("，", ",")
        .replace("‘", "'")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
    )

    # Collect maximal ASCII expression-compatible spans
    spans: list[str] = []
    buf: list[str] = []
    for ch in norm:
        if ch in _EXPR_ALLOWED_CHARS:
            buf.append(ch)
        else:
            if buf:
                spans.append("".join(buf).strip())
                buf.clear()
    if buf:
        spans.append("".join(buf).strip())

    # Try full string first, then candidate spans with leading English prose words trimmed
    candidates: list[str] = []
    for sp in sorted(spans, key=len, reverse=True):
        s = sp.strip(" .,:;")
        if not s:
            continue
        candidates.append(s)
        words = s.split()
        for start_i in range(1, min(len(words), 6)):
            tail = " ".join(words[start_i:]).strip(" .,:;")
            if tail:
                candidates.append(tail)
        for end_i in range(len(words) - 1, max(0, len(words) - 5), -1):
            head = " ".join(words[:end_i]).strip(" .,:;")
            if head:
                candidates.append(head)

    seen: set[str] = set()
    for cand in candidates:
        if cand in seen or len(cand) < 3:
            continue
        seen.add(cand)
        # Skip single-word tokens, versions like V2.2.0, URLs, file paths, dashed IDs
        if "://" in cand or cand.endswith(".py") or cand.endswith(".js"):
            continue

        # Check single '=' equation (not '==', '!=', '<=', '>=')
        eq_positions = [
            i
            for i, c in enumerate(cand)
            if c == "="
            and (i == 0 or cand[i - 1] not in "=!<>")
            and (i + 1 == len(cand) or cand[i + 1] != "=")
        ]
        if len(eq_positions) == 1:
            pos = eq_positions[0]
            lhs = cand[:pos].strip()
            rhs = cand[pos + 1 :].strip()
            if lhs and rhs:
                try:
                    tl = ast.parse(lhs, mode="eval")
                    tr = ast.parse(rhs, mode="eval")
                except SyntaxError:
                    continue
                names = {
                    n.id
                    for t in (tl, tr)
                    for n in ast.walk(t)
                    if isinstance(n, ast.Name) and n.id not in SAFE_FORMAL_FUNCS
                }
                if len(names) == 1:
                    var_name = next(iter(names))
                    if len(var_name) == 1 and var_name.isalpha():
                        return ("solve_eq", f"{lhs} = {rhs}")
                elif len(names) == 0:
                    return ("eval", f"({lhs}) == ({rhs})")
            continue

        has_math_op = any(c in _MATH_OP_CHARS for c in cand)
        has_safe_call = "(" in cand and any(f"{fn}(" in cand for fn in SAFE_FORMAL_FUNCS)
        if not (has_math_op or has_safe_call):
            continue
        # Reject hyphenated prose like "zero-pixel" or "node-1"
        try:
            tree = ast.parse(cand, mode="eval")
        except SyntaxError:
            continue
        body = tree.body
        if not isinstance(body, (ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp, ast.Call)):
            continue
        unknown = [
            n.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and n.id not in SAFE_FORMAL_FUNCS
        ]
        if unknown:
            continue
        # Require at least one numeric constant or safe function call
        has_num = any(
            isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)
            for n in ast.walk(tree)
        )
        if not (has_num or has_safe_call):
            continue
        return ("eval", cand)
    return None


def _solve_single_var_equation(eq_str: str, limits: SandboxLimits) -> tuple[str, list[int]] | None:
    """Solve a 1-variable integer equation ``lhs = rhs`` via verified exact AST evaluation."""
    lhs, rhs = eq_str.split("=", 1)
    lhs, rhs = lhs.strip(), rhs.strip()
    tl = ast.parse(lhs, mode="eval")
    tr = ast.parse(rhs, mode="eval")
    names = {
        n.id
        for t in (tl, tr)
        for n in ast.walk(t)
        if isinstance(n, ast.Name) and n.id not in SAFE_FORMAL_FUNCS
    }
    if len(names) != 1:
        return None
    var = next(iter(names))
    roots: list[int] = []
    # Exact linear shortcut if f(x) = lhs - rhs is affine over {-1, 0, 1}
    try:
        f0 = eval_safe_expr(f"({lhs}) - ({rhs})", {var: 0}, limits=limits)
        f1 = eval_safe_expr(f"({lhs}) - ({rhs})", {var: 1}, limits=limits)
        fm1 = eval_safe_expr(f"({lhs}) - ({rhs})", {var: -1}, limits=limits)
        if (
            isinstance(f0, int)
            and isinstance(f1, int)
            and isinstance(fm1, int)
            and (f1 - f0) == (f0 - fm1)
            and (f1 - f0) != 0
        ):
            slope = f1 - f0
            if (-f0) % slope == 0:
                cand = (-f0) // slope
                if bool(eval_safe_expr(f"({lhs}) == ({rhs})", {var: cand}, limits=limits)):
                    return (var, [cand])
    except Exception:  # noqa: BLE001
        pass

    for x_val in range(-512, 513):
        try:
            if bool(eval_safe_expr(f"({lhs}) == ({rhs})", {var: x_val}, limits=limits)):
                roots.append(x_val)
                if len(roots) >= 8:
                    break
        except Exception:  # noqa: BLE001
            continue
    return (var, roots) if roots else None


# ---------------------------------------------------------------------------
# UnifiedFrontierReasoner
# ---------------------------------------------------------------------------


class UnifiedFrontierReasoner:
    """Single end-to-end reasoning backbone fusing all 6 non-repetitive intelligence modules."""

    def __init__(
        self,
        *,
        memory_pool: Any = None,
        ppr_graph: HippoPPRGraph | None = None,
        abstractions: AbstractionLibrary | None = None,
        hrm: HRMRecurrentCore | None = None,
        mupc: MuPCNetwork | None = None,
        ttt: AgenticTTTEngine | None = None,
        codebook: CleanupCodebook | None = None,
        verifier_loop: SymbolicVerifierLoop | None = None,
        node_id: str = "node-local",
        dim: int = DEFAULT_LATENT_DIM,
        limits: SandboxLimits | None = None,
        seed: int = 261012,
        on_knowledge_gap: Any = None,
    ) -> None:
        self.node_id = str(node_id)
        self.dim = int(dim)
        self.limits = limits or SandboxLimits()
        self.memory_pool = memory_pool if memory_pool is not None else MultiShardMemoryPool()
        self.ppr_graph = ppr_graph if ppr_graph is not None else HippoPPRGraph()
        if abstractions is not None:
            self.abstractions = abstractions
        else:
            from secdogie_citadel.mind.abstraction_library import AbstractionLibrary

            self.abstractions = AbstractionLibrary(node_id=self.node_id)
        self.hrm = hrm if hrm is not None else HRMRecurrentCore(dim=self.dim, inner_steps=4, min_steps=2, max_steps=32, seed=seed)
        self.mupc = mupc if mupc is not None else MuPCNetwork((self.dim, 48, _OP_VOCAB_HEAD), seed=seed + 17)
        self.ttt = ttt if ttt is not None else AgenticTTTEngine(
            self.mupc,
            TTTPolicy(
                surprise_threshold=0.22,
                max_local_steps=8,
                local_lr=0.06,
                trust_region_clip=MUPC_TRUST_REGION_CLIP,
            ),
        )
        self.codebook = codebook if codebook is not None else CleanupCodebook()
        self.verifier = verifier_loop if verifier_loop is not None else SymbolicVerifierLoop(limits=self.limits)
        from secdogie_citadel.mind.working_memory import ShadowRolloutBuffer

        self.shadow_buffer = ShadowRolloutBuffer(memory_backing=self.memory_pool)
        self.on_knowledge_gap = on_knowledge_gap
        self._state_lock = threading.Lock()
        self.pending_knowledge_gaps: list[dict[str, Any]] = []
        self._gap_ids_seen: set[str] = set()
        # Verified Episode-VSA structural signature -> operator-sequence priors (for pass@1 transfer)
        self._episodic_priors: dict[tuple[str, str], list[tuple[str, ...]]] = {}
        self._episodic_vsa_coords: list[tuple[str, bytes, tuple[str, ...]]] = []

    def _mounted_shard_count(self) -> int:
        pool = self.memory_pool
        if pool is None:
            return 0
        try:
            return int(len(pool)) if hasattr(pool, "__len__") else int(getattr(pool, "shard_count", 0) or 0)
        except Exception:  # noqa: BLE001
            return 0

    def _enqueue_knowledge_gap(
        self,
        query: str,
        tokens: Sequence[str],
        *,
        best_similarity: float,
        similarity_floor: float,
        locale: str,
    ) -> dict[str, Any]:
        """Record an ungrounded query for asynchronous Genesis shard / discovery lookup."""
        norm_q = " ".join((query or "").strip().lower().split())
        gap_id = hashlib.blake2b(norm_q.encode("utf-8"), digest_size=6, person=b"sd-kgap").hexdigest()
        gap = {
            "gap_id": f"gap-{gap_id}",
            "query": (query or "").strip()[:240],
            "missing_concepts": list(tokens[:8]),
            "mounted_shards": self._mounted_shard_count(),
            "best_similarity": round(float(best_similarity), 4),
            "similarity_floor": round(float(similarity_floor), 4),
            "locale": locale,
            "action": "enqueue_genesis_shard_or_discovery",
            "enqueued": True,
            "ts_unix": round(time.time(), 3),
        }
        is_new = False
        with self._state_lock:
            if gap_id not in self._gap_ids_seen:
                self._gap_ids_seen.add(gap_id)
                self.pending_knowledge_gaps.append(gap)
                if len(self.pending_knowledge_gaps) > 256:
                    evicted = self.pending_knowledge_gaps.pop(0)
                    ev_id = str(evicted.get("gap_id", "")).removeprefix("gap-")
                    self._gap_ids_seen.discard(ev_id)
                is_new = True
        if is_new and callable(self.on_knowledge_gap):
            try:
                self.on_knowledge_gap(dict(gap))
            except Exception:  # noqa: BLE001
                pass
        return gap

    def drain_knowledge_gaps(self) -> list[dict[str, Any]]:
        """Return and clear pending background Genesis/discovery lookup requests."""
        with self._state_lock:
            items = [dict(g) for g in self.pending_knowledge_gaps]
            self.pending_knowledge_gaps.clear()
            self._gap_ids_seen.clear()
        return items

    def _record_episodic_prior(self, domain: str, signature: str, ops: Sequence[str]) -> None:
        """Bind a verified structural signature -> operator sequence in Episode-VSA prior memory."""
        op_tup = tuple(str(o) for o in ops if o)
        if not signature or not op_tup:
            return
        sig_coord = bind_episode(
            {"domain": domain, "sig": signature[:80], "len": str(len(op_tup))},
            codebook=self.codebook,
        )
        key = (domain, signature)
        with self._state_lock:
            lst = self._episodic_priors.setdefault(key, [])
            if op_tup in lst:
                lst.remove(op_tup)
            lst.insert(0, op_tup)
            del lst[6:]
            self._episodic_vsa_coords.append((domain, sig_coord, op_tup))
            if len(self._episodic_vsa_coords) > 256:
                del self._episodic_vsa_coords[:-256]

    def _score_episodic_and_memory_prior(
        self,
        domain: str,
        signature: str,
        ops: Sequence[str],
        mem_hits: Sequence[dict[str, Any]],
        ppr_hits: Sequence[dict[str, Any]],
    ) -> float:
        """Prior-guided candidate bonus from Episode-VSA signatures, SDMEM001 hits & PPR edges."""
        op_tup = tuple(ops)
        if not op_tup:
            return 0.0
        bonus = 0.0
        with self._state_lock:
            exact_list = list(self._episodic_priors.get((domain, signature), ()))
            vsa_hist = list(self._episodic_vsa_coords[-48:])
        for rank, prev_ops in enumerate(exact_list):
            if op_tup == prev_ops:
                bonus += 4.5 / (1.0 + 0.35 * rank)
                break
            overlap = len(set(op_tup) & set(prev_ops)) / float(max(len(set(op_tup)), len(set(prev_ops))))
            if overlap >= 0.5:
                bonus += 0.9 * overlap

        # Episode-VSA 128-byte Hamming similarity bonus over recent verified episodes
        if vsa_hist and signature:
            q_coord = bind_episode(
                {"domain": domain, "sig": signature[:80], "len": str(len(op_tup))},
                codebook=self.codebook,
            )
            q_arr = np.frombuffer(q_coord, dtype=np.uint8)
            for dom, p_coord, p_ops in vsa_hist:
                if dom != domain or p_ops != op_tup:
                    continue
                p_arr = np.frombuffer(p_coord, dtype=np.uint8)
                diff_bits = int(np.unpackbits(np.bitwise_xor(q_arr, p_arr)).sum())
                sim = 1.0 - (2.0 * diff_bits) / float(max(1, q_arr.size * 8))
                if sim > 0.25:
                    bonus += 1.6 * sim
                    break

        # SDMEM001 episodic recall prior: boost ops explicitly grounded in high-sim shard hits
        if mem_hits:
            op_set_low = {o.lower() for o in op_tup}
            for mh in mem_hits[:3]:
                msim = float(mh.get("similarity", 0.0))
                if msim < 0.30:
                    continue
                hay = f"{mh.get('concept_id', '')} {mh.get('summary', '')}".lower()
                matched = sum(1 for o in op_set_low if len(o) >= 4 and o in hay)
                if matched:
                    bonus += min(2.2, 0.85 * msim * matched)

        # HippoRAG PPR causal transition bonus
        if ppr_hits:
            ppr_map = {str(p.get("concept_id", "")).lower(): float(p.get("ppr_score", 0.0)) for p in ppr_hits}
            for o in op_tup:
                sc = ppr_map.get(o.lower(), 0.0)
                if sc > 0.0:
                    bonus += min(0.6, 1.5 * sc)

        return round(bonus, 5)

    # --- Stage 1: SDMEM001 v2 mmap recall ---

    def _stage_memory_recall(self, query_text: str, *, top_k: int = 4) -> tuple[dict[str, Any], ...]:
        pool = self.memory_pool
        if pool is None or not query_text.strip():
            return ()
        try:
            count = len(pool) if hasattr(pool, "__len__") else int(getattr(pool, "shard_count", 0) or 0)
            if count <= 0:
                return ()
            if hasattr(pool, "query_text"):
                res = pool.query_text(query_text, top_k=top_k, probe_k=8)
                hits = getattr(res, "hits", res)
            elif hasattr(pool, "lookup_text"):
                hits = pool.lookup_text(query_text, top_k=top_k)
            else:
                return ()
        except TypeError:
            try:
                res = pool.query_text(query_text, top_k=top_k)
                hits = getattr(res, "hits", res)
            except Exception:  # noqa: BLE001
                return ()
        except Exception:  # noqa: BLE001
            return ()

        out: list[dict[str, Any]] = []
        for h in hits or ():
            sim = float(getattr(h, "similarity", 0.0) or 0.0)
            if sim < 0.20:
                continue
            meta = getattr(h, "metadata", None) or {}
            cid = str(getattr(h, "concept_id", "") or "")
            summary = str(meta.get("summary") or meta.get("text") or meta.get("value") or cid).strip()[:220]
            item: dict[str, Any] = {
                "concept_id": cid,
                "slot_id": int(getattr(h, "slot_id", 0) or 0),
                "similarity": round(sim, 4),
                "summary": summary,
            }
            if meta.get("hdt_triple"):
                item["hdt_triple"] = list(meta["hdt_triple"])
            out.append(item)
        return tuple(out)

    # --- Stage 2: HippoRAG PPR multi-hop evidence graph ---

    def _stage_hippo_ppr(
        self,
        tokens: Sequence[str],
        seed_concepts: Sequence[str],
        mem_hits: Sequence[dict[str, Any]],
        *,
        top_k: int = 6,
    ) -> tuple[MultiHopPPRResult, tuple[dict[str, Any], ...]]:
        seeds = list(dict.fromkeys([*seed_concepts, *(m["concept_id"] for m in mem_hits if m.get("concept_id")), *tokens]))
        if not seeds or len(self.ppr_graph) == 0:
            empty = MultiHopPPRResult((), (), 0, True, None)
            return empty, ()
        ppr_res = self.ppr_graph.multi_hop_ppr(seeds, top_k=top_k)
        dicts = tuple(
            {
                "concept_id": h.concept_id,
                "ppr_score": h.ppr_score,
                "min_hops": h.min_hops,
                "surprise_score": h.surprise_score,
                "path": list(h.path),
            }
            for h in ppr_res.hits
        )
        return ppr_res, dicts

    # --- Stage 3: DreamCoder abstraction library lookup ---

    def _active_grid_macros(self, allowed_base: set[str]) -> list[tuple[str, tuple[str, ...], float]]:
        macros: list[tuple[str, tuple[str, ...], float]] = []
        for spec in self.abstractions.primitives:
            if not spec.sub_ops:
                continue
            exp = expand_grid_ops((spec.prim_id,), library=self.abstractions)
            if len(exp) >= 2 and all(op in allowed_base for op in exp):
                score = float(spec.compression_gain) + 0.35 * float(spec.support) + 0.2 * len(exp)
                macros.append((spec.prim_id, exp, score))
        macros.sort(key=lambda item: (-item[2], -len(item[1]), item[0]))
        return macros

    def _mined_domain_tags(self, prefix: str) -> set[str]:
        tags: set[str] = set()
        for spec in self.abstractions.primitives:
            for tok in self.abstractions.expand_ops(spec.sub_ops):
                if tok.startswith(prefix):
                    tags.add(tok)
        return tags

    def _mined_tag_patterns(self, prefix: str) -> list[tuple[frozenset[str], float]]:
        pats: list[tuple[frozenset[str], float]] = []
        for spec in self.abstractions.primitives:
            exp = [t for t in self.abstractions.expand_ops(spec.sub_ops) if t.startswith(prefix)]
            if exp:
                pats.append((frozenset(exp), float(spec.compression_gain) + 0.3 * float(spec.support)))
        return pats

    def _mined_tag_sequences(self, prefix: str) -> list[tuple[str, tuple[str, ...], float]]:
        """Return compound DreamCoder tag tuples ``(prim_id, tags, weight)`` sorted by MDL gain."""
        seqs: list[tuple[str, tuple[str, ...], float]] = []
        for spec in self.abstractions.primitives:
            exp = tuple(t for t in self.abstractions.expand_ops(spec.sub_ops) if t.startswith(prefix))
            if len(exp) >= 2:
                weight = float(spec.compression_gain) + 0.35 * float(spec.support)
                seqs.append((spec.prim_id, exp, weight))
        seqs.sort(key=lambda item: (-item[2], -len(item[1]), item[0]))
        return seqs

    # --- Stage 4: HRM dual-clock latent planning ---

    def _stage_hrm_plan(
        self,
        problem_vec: np.ndarray,
        *,
        subgoal_labels: Sequence[str] = (),
        complexity_ops: int = 2,
        primitive_shortcuts: int = 0,
    ) -> HRMReasoningResult:
        subgoals = tuple(_hash_unit_vec(f"SG:{s}", self.dim) for s in subgoal_labels[:8])
        return self.hrm.solve(
            problem_vec,
            subgoal_vecs=subgoals,
            complexity_ops=max(1, int(complexity_ops)),
            primitive_shortcuts=int(primitive_shortcuts),
        )

    def _score_ops_neural(self, hrm_vec: np.ndarray, ops: Sequence[str]) -> float:
        """Score a candidate operator tuple with current MuPCNetwork (slow + fast 1.58b weights)."""
        logits = self.mupc.predict_logits(hrm_vec, use_fast=True)
        tgt = _ops_target_vector(ops, out_dim=logits.size)
        return float(np.dot(logits, tgt))

    # --- Stage 5: Episode-VSA 128-byte one-shot state binding ---

    def _stage_vsa_bind(self, slots: Mapping[str, str]) -> tuple[str, dict[str, str]]:
        cleaned = {k: str(v)[:80] for k, v in slots.items() if k and str(v).strip()}
        if not cleaned:
            cleaned = {"action": "reason", "outcome": "empty"}
        # Respect strict 6-slot SNR budget
        limited = dict(list(cleaned.items())[:6])
        coord = bind_episode(limited, codebook=self.codebook)
        decoded = decode_episode(coord, self.codebook, roles=tuple(limited.keys()))
        recovered = {role: match.value for role, match in decoded.items() if match.matched}
        return coord.hex(), recovered

    # --- Stage 6: Agentic-TTT fast-weight adaptation with bit-exact rollback ---

    def _commit_or_rollback_ttt(
        self,
        pre_snapshot: list[tuple[np.ndarray, np.ndarray, float]],
        *,
        solved: bool,
        support_pairs: Sequence[tuple[np.ndarray, np.ndarray]],
        enable_ttt: bool,
        force_probe_on_failure: bool = False,
    ) -> TTTAdaptationReport:
        if not enable_ttt or not support_pairs:
            if not solved:
                self.mupc.restore_fast_weights(pre_snapshot)
            return TTTAdaptationReport(
                triggered=False,
                initial_error=0.0,
                post_adapt_error=0.0,
                surprise_score=0.0,
                local_steps_run=0,
                committed=False,
                rolled_back=False,
                reason="disabled_or_no_support",
                elapsed_ms=0.0,
            )

        if solved:
            # Verify post-adaptation weights stay finite & actually reduce/maintain alignment on the solved trace
            def _verify_net(net: MuPCNetwork) -> bool:
                for x, _y in support_pairs:
                    out = net.predict_logits(x, use_fast=True)
                    if not bool(np.all(np.isfinite(out))):
                        return False
                return True

            rep = self.ttt.adapt_episode(support_pairs, verifier=_verify_net, force=True)
            if not rep.committed:
                self.mupc.restore_fast_weights(pre_snapshot)
            return rep

        # Episode FAILED verification: optionally run failing-branch TTT probe under strict verifier=False
        # and GUARANTEE bit-exact restoration to pre_snapshot!
        if force_probe_on_failure:
            rep = self.ttt.adapt_episode(support_pairs, verifier=lambda _n: False, force=True)
            self.mupc.restore_fast_weights(pre_snapshot)
            return TTTAdaptationReport(
                triggered=rep.triggered,
                initial_error=rep.initial_error,
                post_adapt_error=rep.post_adapt_error,
                surprise_score=rep.surprise_score,
                local_steps_run=rep.local_steps_run,
                committed=False,
                rolled_back=True,
                reason="rolled_back_verification_failed",
                elapsed_ms=rep.elapsed_ms,
            )
        self.mupc.restore_fast_weights(pre_snapshot)
        return TTTAdaptationReport(
            triggered=True,
            initial_error=1.0,
            post_adapt_error=1.0,
            surprise_score=1.0,
            local_steps_run=0,
            committed=False,
            rolled_back=True,
            reason="rolled_back_verification_failed",
            elapsed_ms=0.0,
        )

    # --- Sleep & multi-node state sync ---

    def run_sleep_abstraction(
        self,
        *,
        min_support: int = 2,
        min_len: int = 2,
        max_len: int = 6,
        max_new: int = 8,
    ) -> SleepAbstractionReport:
        """Consolidate verified Wake traces into compound DreamCoder primitives."""
        return self.abstractions.run_abstraction_sleep(
            min_support=min_support,
            min_len=min_len,
            max_len=max_len,
            max_new=max_new,
        )

    def merge_peer_state(self, peer: UnifiedFrontierReasoner) -> dict[str, int]:
        """Commutatively merge verified DreamCoder primitives & HippoRAG PPR edges from a peer."""
        added_prims = self.abstractions.merge_merkle_bundle(peer.abstractions.export_merkle_bundle())
        added_edges = self.ppr_graph.merge_edges(peer.ppr_graph.export_edges())
        return {"primitives_added": added_prims, "edges_added": added_edges}

    # --- Main Unified Entry Point ---

    def solve(
        self,
        task: FrontierTask,
        *,
        enable_verifier_loop: bool = True,
        enable_dreamcoder: bool = True,
        enable_ttt: bool = True,
        record_trace: bool = True,
        peer_identities: Mapping[str, Any] | None = None,
        peer_abstractions: Mapping[str, Any] | None = None,
    ) -> FrontierReasoningResult:
        """Solve ``task`` end-to-end across all 6 cognitive stages with deterministic verification."""
        if task.domain == "grid":
            return self._solve_grid(
                task,
                enable_verifier_loop=enable_verifier_loop,
                enable_dreamcoder=enable_dreamcoder,
                enable_ttt=enable_ttt,
                record_trace=record_trace,
                peer_identities=peer_identities,
                peer_abstractions=peer_abstractions,
            )
        if task.domain == "code_fix":
            return self._solve_code_fix(
                task,
                enable_verifier_loop=enable_verifier_loop,
                enable_dreamcoder=enable_dreamcoder,
                enable_ttt=enable_ttt,
                record_trace=record_trace,
                peer_identities=peer_identities,
                peer_abstractions=peer_abstractions,
            )
        if task.domain == "formal":
            return self._solve_formal(
                task,
                enable_verifier_loop=enable_verifier_loop,
                enable_dreamcoder=enable_dreamcoder,
                enable_ttt=enable_ttt,
                record_trace=record_trace,
                peer_identities=peer_identities,
                peer_abstractions=peer_abstractions,
            )
        return self.reason_query(
            task.prompt,
            task_id=task.task_id,
            seed_concepts=task.seed_concepts,
            locale=task.locale,
            enable_ttt=enable_ttt,
        )

    # -----------------------------------------------------------------------
    # Domain A: Compositional Symbolic Grid / ARC-style Rule Synthesis
    # -----------------------------------------------------------------------

    def _solve_grid(
        self,
        task: FrontierTask,
        *,
        enable_verifier_loop: bool,
        enable_dreamcoder: bool,
        enable_ttt: bool,
        record_trace: bool,
        peer_identities: Mapping[str, Any] | None,
        peer_abstractions: Mapping[str, Any] | None,
    ) -> FrontierReasoningResult:
        t0 = time.perf_counter()
        pre_snap = self.mupc.snapshot_fast_weights()
        tokens = extract_concept_tokens(f"{task.task_id} {task.prompt}")
        mem_hits = self._stage_memory_recall(task.prompt or task.task_id, top_k=3)
        _ppr_raw, ppr_hits = self._stage_hippo_ppr(tokens, task.seed_concepts, mem_hits, top_k=5)

        base_ops = tuple(op for op in (task.allowed_ops or tuple(GRID_PRIMITIVES.keys())) if op in GRID_PRIMITIVES)
        allowed_set = set(base_ops)
        macros = self._active_grid_macros(allowed_set) if enable_dreamcoder else []
        macro_ids = tuple(m[0] for m in macros)
        macro_exp_map = {m[0]: m[1] for m in macros}

        # Stage 4: Initial HRM dual-clock plan
        p_vec = encode_task_vector(
            task.task_id,
            dim=self.dim,
            tokens=tokens,
            memory_hits=mem_hits,
            ppr_hits=ppr_hits,
        )
        hrm_res = self._stage_hrm_plan(
            p_vec,
            subgoal_labels=(*macro_ids[:4], *base_ops[:4]),
            complexity_ops=max(1, task.max_depth - (1 if macros else 0)),
            primitive_shortcuts=len(macros),
        )
        hrm_state = (0.5 * hrm_res.latent_h + 0.5 * hrm_res.latent_l).astype(np.float32)

        profile = GridConstraintProfile.from_examples(task.examples)
        profile_sig = profile.signature()
        nodes = tuple(task.node_ids) if task.node_ids else (self.node_id,)
        per_node_budget = 1 if not enable_verifier_loop else max(1, int(task.budget))
        total_cap = per_node_budget * len(nodes)

        def _expand(ops: tuple[str, ...]) -> tuple[str, ...]:
            out: list[str] = []
            for tok in ops:
                if tok in macro_exp_map:
                    out.extend(macro_exp_map[tok])
                else:
                    out.append(tok)
            return tuple(out)

        # Build deduplicated, structural-invariant + DreamCoder + Episode-VSA + SDMEM + neural ranked queue
        candidates: list[CandidateHypothesis] = []
        seen_expanded: set[tuple[str, ...]] = set()
        pruned_pre = 0
        macro_score_map = {m[0]: min(0.45, 0.08 * float(m[2])) for m in macros}

        def _push(ops: tuple[str, ...], bonus: float) -> None:
            nonlocal pruned_pre
            exp = _expand(ops)
            if exp in seen_expanded:
                return
            seen_expanded.add(exp)
            if enable_verifier_loop:
                reason = profile.can_prune_expanded_ops(exp)
                if reason is not None:
                    pruned_pre += 1
                    return
            struct_sc = profile.structural_prior_score(exp)
            epi_sc = self._score_episodic_and_memory_prior("grid", profile_sig, exp, mem_hits, ppr_hits)
            macro_boost = sum(macro_score_map.get(tok, 0.0) for tok in ops)
            neural = self._score_ops_neural(hrm_state, ops)
            cid = f"g:{'+'.join(ops)}"
            candidates.append(
                CandidateHypothesis(
                    hypothesis_id=cid,
                    domain="grid",
                    ops=ops,
                    expanded_ops=exp,
                    prior_score=bonus + struct_sc + epi_sc + macro_boost + 0.12 * neural,
                )
            )

        # Prior-guided MDL ordering (balanced bonuses so structural invariants separate real matches):
        # 1) Single mined macros and single base ops
        for mid in macro_ids:
            _push((mid,), bonus=2.45)
        for op in base_ops:
            _push((op,), bonus=2.40)

        # 2) Depth-2 combinations involving DreamCoder macros (compresses 3-4+ base steps to depth 2!)
        if enable_dreamcoder and macro_ids and task.max_depth >= 2:
            for m1 in macro_ids:
                for m2 in macro_ids:
                    _push((m1, m2), bonus=2.55)
            for m1 in macro_ids:
                for op in base_ops:
                    _push((m1, op), bonus=2.28)
                    _push((op, m1), bonus=2.24)

        # 3) Depth-2 base primitive compositions
        if task.max_depth >= 2:
            for a in base_ops:
                for b in base_ops:
                    _push((a, b), bonus=2.36)

        # 4) Depth-3 compositions (macros + base first, then bounded base triples)
        if task.max_depth >= 3 and len(candidates) < max(total_cap * 3, 256):
            if enable_dreamcoder and macro_ids:
                for m1 in macro_ids[:6]:
                    for a in base_ops[:12]:
                        for b in base_ops[:12]:
                            _push((m1, a, b), bonus=1.70)
                            _push((a, b, m1), bonus=1.65)
                            if len(candidates) >= max(total_cap * 4, 480):
                                break
                        if len(candidates) >= max(total_cap * 4, 480):
                            break
            limit_triples = max(total_cap * 4, 640)
            for a in base_ops:
                if len(candidates) >= limit_triples:
                    break
                for b in base_ops:
                    if len(candidates) >= limit_triples:
                        break
                    for c in base_ops:
                        _push((a, b, c), bonus=1.0)
                        if len(candidates) >= limit_triples:
                            break

        candidates.sort(key=lambda c: (-c.prior_score, len(c.ops), c.ops))

        # Iterative residual-guided refinement when verifier_loop is active
        total_attempts = 0
        pruned_total = pruned_pre
        best_cand: CandidateHypothesis | None = None
        best_res: VerificationResult | None = None
        winner_cand: CandidateHypothesis | None = None
        winner_res: VerificationResult | None = None
        winner_node = ""
        per_node_attempts: dict[str, int] = {nid: 0 for nid in nodes}
        merged_abs = 0
        collected_residuals: list[VerificationResidual] = []
        partial_support: list[tuple[np.ndarray, np.ndarray]] = []
        first_tried_passed = False

        def _verify_train_and_heldout(cand: CandidateHypothesis) -> VerificationResult:
            r_train = self.verifier.verify_grid(cand.expanded_ops or cand.ops, task.examples)
            if not r_train.passed:
                return r_train
            if task.held_out_examples:
                r_test = self.verifier.verify_grid(cand.expanded_ops or cand.ops, task.held_out_examples)
                if not r_test.passed:
                    return VerificationResult(
                        passed=False,
                        score=min(0.95, 0.5 + 0.45 * r_test.score),
                        residuals=r_test.residuals,
                        counterexamples=r_test.counterexamples,
                        residual_vector=r_test.residual_vector,
                        elapsed_ms=r_train.elapsed_ms + r_test.elapsed_ms,
                    )
            return r_train

        if not enable_verifier_loop:
            # Strict pass@1 single-node baseline (no residual loop, 1 candidate)
            if candidates:
                c0 = candidates[0]
                r0 = _verify_train_and_heldout(c0)
                total_attempts = 1
                per_node_attempts[nodes[0]] = 1
                best_cand, best_res = c0, r0
                if r0.passed:
                    winner_cand, winner_res, winner_node = c0, r0, nodes[0]
                    first_tried_passed = True
                elif r0.residuals:
                    collected_residuals.extend(r0.residuals[:4])
        else:
            # Round 1: Evaluate initial probe batch across Node 1..N (1/3 of budget, min 12)
            probe_per_node = min(per_node_budget, max(8, per_node_budget // 3))
            probe_count = probe_per_node * len(nodes)
            round1_pool = candidates[:probe_count]
            remainder_pool = candidates[probe_count:]
            residual_hints: list[tuple[CandidateHypothesis, VerificationResult]] = []

            def _on_res(c: CandidateHypothesis, r: VerificationResult) -> None:
                if r.score >= 0.42:
                    residual_hints.append((c, r))

            rep1 = self.verifier.parallel_mesh_search(
                round1_pool,
                _verify_train_and_heldout,
                node_ids=nodes,
                per_node_budget=probe_per_node,
                peer_identities=peer_identities,
                hub_abstractions=self.abstractions if record_trace else None,
                peer_abstractions=peer_abstractions,
                on_residual=_on_res,
            )
            total_attempts += rep1.attempts
            pruned_total += rep1.pruned_by_residual
            merged_abs += rep1.merged_abstractions
            for nid, cnt in rep1.per_node_attempts.items():
                per_node_attempts[nid] = per_node_attempts.get(nid, 0) + cnt
            best_cand, best_res = rep1.best_candidate, rep1.best_result
            collected_residuals.extend(rep1.residuals[:6])

            if rep1.solved and rep1.winner is not None and rep1.winner_result is not None:
                winner_cand = rep1.winner
                winner_res = rep1.winner_result
                winner_node = rep1.winner_node_id
                first_tried_passed = bool(
                    round1_pool and rep1.winner.hypothesis_id == round1_pool[0].hypothesis_id
                )
            elif per_node_budget > probe_per_node:
                # Feed exact verification residuals back into HRM + Agentic-TTT to steer Round 2!
                rem_per_node = per_node_budget - probe_per_node
                boosted_queue: list[CandidateHypothesis] = []
                if best_res is not None:
                    res_vec = best_res.residual_vector
                    p_vec_ref = encode_task_vector(
                        task.task_id,
                        dim=self.dim,
                        tokens=tokens,
                        residual_vec=res_vec,
                        memory_hits=mem_hits,
                        ppr_hits=ppr_hits,
                    )
                    hrm_res = self._stage_hrm_plan(
                        p_vec_ref,
                        subgoal_labels=(*(best_cand.ops if best_cand else ()), *macro_ids[:3]),
                        complexity_ops=max(2, task.max_depth),
                        primitive_shortcuts=len(macros),
                    )
                    hrm_state = (0.5 * hrm_res.latent_h + 0.5 * hrm_res.latent_l).astype(np.float32)

                # Residual-triggered targeted extensions from top partial-match prefixes
                residual_hints.sort(key=lambda pair: -pair[1].score)
                for prefix_c, prefix_r in residual_hints[:6]:
                    rv = prefix_r.residual_vector
                    tail_ops: list[str] = []
                    if rv[12] > 0.5:
                        tail_ops.append("flip_h")
                    if rv[13] > 0.5:
                        tail_ops.append("flip_v")
                    if rv[14] > 0.5:
                        tail_ops.extend(("rot90", "rot270"))
                    if any(res.kind == "color_mismatch" for res in prefix_r.residuals):
                        tail_ops.extend(("recolor_plus1", "swap_min_max_color", "invert_binary"))
                    if any(res.kind == "shape_mismatch" for res in prefix_r.residuals):
                        tail_ops.extend(("crop_nonzero", "mirror_h_concat", "mirror_v_concat", "tile_2x2", "upsample_2x", "downsample_2x", "rot90", "transpose"))
                    if prefix_r.score >= 0.65:
                        tail_ops.extend(macro_ids[:4])
                        tail_ops.extend(base_ops[:12])
                    partial_support.append((hrm_state, _ops_target_vector(prefix_c.ops)))
                    for top_op in dict.fromkeys(tail_ops):
                        if top_op not in allowed_set and top_op not in macro_exp_map:
                            continue
                        ext_ops = (*prefix_c.ops, top_op)
                        ext_exp = _expand(ext_ops)
                        if len(ext_exp) > max(task.max_depth * 2, 6):
                            continue
                        if ext_exp in seen_expanded:
                            continue
                        seen_expanded.add(ext_exp)
                        if profile.can_prune_expanded_ops(ext_exp) is not None:
                            pruned_total += 1
                            continue
                        boosted_queue.append(
                            CandidateHypothesis(
                                hypothesis_id=f"g_ref:{'+'.join(ext_ops)}",
                                domain="grid",
                                ops=ext_ops,
                                expanded_ops=ext_exp,
                                prior_score=5.0 + prefix_r.score,
                            )
                        )

                # Run speculative local TTT re-ranking step if partial support exists (atomic rollback if unsolved!)
                if enable_ttt and partial_support:
                    self.ttt.adapt_episode(partial_support[:4], force=False)
                # Re-score remainder pool with refined HRM + TTT fast weights
                rem_scored = sorted(
                    remainder_pool,
                    key=lambda c: (-(c.prior_score + 0.25 * self._score_ops_neural(hrm_state, c.ops)), len(c.ops), c.ops),
                )
                round2_pool = [*boosted_queue, *rem_scored]
                rep2 = self.verifier.parallel_mesh_search(
                    round2_pool,
                    _verify_train_and_heldout,
                    node_ids=nodes,
                    per_node_budget=rem_per_node,
                    peer_identities=peer_identities,
                    hub_abstractions=self.abstractions if record_trace else None,
                    peer_abstractions=peer_abstractions,
                )
                total_attempts += rep2.attempts
                pruned_total += rep2.pruned_by_residual
                merged_abs += rep2.merged_abstractions
                for nid, cnt in rep2.per_node_attempts.items():
                    per_node_attempts[nid] = per_node_attempts.get(nid, 0) + cnt
                if rep2.best_result is not None and (best_res is None or rep2.best_result.score > best_res.score):
                    best_cand, best_res = rep2.best_candidate, rep2.best_result
                collected_residuals.extend(rep2.residuals[:6])
                if rep2.solved and rep2.winner is not None and rep2.winner_result is not None:
                    winner_cand = rep2.winner
                    winner_res = rep2.winner_result
                    winner_node = rep2.winner_node_id

        solved = winner_cand is not None and winner_res is not None and winner_res.passed
        sol_ops = winner_cand.ops if solved and winner_cand else ()
        exp_ops = (winner_cand.expanded_ops or winner_cand.ops) if solved and winner_cand else ()
        comp_ops, _shortcuts = self.abstractions.compress_ops(exp_ops) if (solved and exp_ops) else ((), 0)
        abs_used = tuple(t for t in (*sol_ops, *comp_ops) if t.startswith("abs_"))
        abs_used = tuple(dict.fromkeys(abs_used))

        # Stage 6: Commit or bit-exact rollback TTT fast weights
        final_support = (
            [(hrm_state, _ops_target_vector(sol_ops))]
            if solved
            else (partial_support[:2] or [(hrm_state, _ops_target_vector(best_cand.ops if best_cand else ("noop",)))])
        )
        ttt_rep = self._commit_or_rollback_ttt(
            pre_snap,
            solved=solved,
            support_pairs=final_support,
            enable_ttt=enable_ttt,
            force_probe_on_failure=enable_verifier_loop and not solved,
        )

        # Record verified Wake trace & HippoRAG causal links ONLY when verified!
        if solved and record_trace and exp_ops:
            self.abstractions.record_verified_trace(task.task_id, exp_ops, verified=True)
            self._record_episodic_prior("grid", profile_sig, exp_ops)
            for i in range(len(exp_ops) - 1):
                self.ppr_graph.add_causal_triple(exp_ops[i], "grid:then", exp_ops[i + 1], origin_node=winner_node or self.node_id)
            self.ppr_graph.add_causal_triple(task.task_id, "solved_by", "+".join(comp_ops or exp_ops), origin_node=winner_node or self.node_id)

        # Stage 5: Episode-VSA 128-byte one-shot state binding
        vsa_hex, vsa_slots = self._stage_vsa_bind(
            {
                "action": "synthesize_grid",
                "object_class": "grid_program",
                "entity": task.task_id,
                "param": "+".join(sol_ops) if sol_ops else "unsolved",
                "tool": winner_node or nodes[0],
                "outcome": "verified" if solved else "rolled_back",
            }
        )

        answer = (
            f"Verified grid program: {' -> '.join(sol_ops)} (expanded: {' -> '.join(exp_ops)})"
            if solved
            else f"No grid program verified within budget ({total_attempts} attempts, best={best_res.score if best_res else 0.0:.2f})."
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
        traces = (
            {"title": "SDMEM001 + HippoRAG PPR", "detail": f"mem_hits={len(mem_hits)} · ppr_hits={len(ppr_hits)}"},
            {"title": "DreamCoder + HRM", "detail": f"macros={len(macros)} · steps={hrm_res.steps_taken} (H={hrm_res.h_updates}/L={hrm_res.l_updates}) · res={hrm_res.final_residual:.4f}"},
            {"title": "Verifier + Agentic-TTT", "detail": f"solved={solved} · attempts={total_attempts} · pruned={pruned_total} · ttt={ttt_rep.reason}"},
        )
        return FrontierReasoningResult(
            task_id=task.task_id,
            domain="grid",
            solved=solved,
            verified=solved,
            answer=answer,
            solution_ops=sol_ops,
            expanded_ops=exp_ops,
            compressed_ops=comp_ops,
            pass_at_1=first_tried_passed,
            score=1.0 if solved else (best_res.score if best_res else 0.0),
            attempts=total_attempts,
            pruned_by_residual=pruned_total,
            memory_hits=mem_hits,
            ppr_hits=ppr_hits,
            abstractions_used=abs_used,
            hrm_steps=hrm_res.steps_taken,
            hrm_h_updates=hrm_res.h_updates,
            hrm_l_updates=hrm_res.l_updates,
            hrm_converged=hrm_res.converged,
            hrm_residual=hrm_res.final_residual,
            vsa_coord_hex=vsa_hex,
            vsa_slots=vsa_slots,
            ttt_triggered=ttt_rep.triggered,
            ttt_committed=ttt_rep.committed,
            ttt_rolled_back=ttt_rep.rolled_back,
            ttt_reason=ttt_rep.reason,
            node_winner=winner_node,
            nodes_searched=nodes,
            per_node_attempts=per_node_attempts,
            merged_abstractions=merged_abs,
            residuals=tuple(r.to_dict() for r in collected_residuals[:8]),
            traces=traces,
            elapsed_ms=elapsed_ms,
        )

    # -----------------------------------------------------------------------
    # Domain B: Multi-File Python Bug-Fixing (Real pytest Verification)
    # -----------------------------------------------------------------------

    def _solve_code_fix(
        self,
        task: FrontierTask,
        *,
        enable_verifier_loop: bool,
        enable_dreamcoder: bool,
        enable_ttt: bool,
        record_trace: bool,
        peer_identities: Mapping[str, Any] | None,
        peer_abstractions: Mapping[str, Any] | None,
    ) -> FrontierReasoningResult:
        t0 = time.perf_counter()
        pre_snap = self.mupc.snapshot_fast_weights()
        if task.repo_dir is None:
            return FrontierReasoningResult(task.task_id, "code_fix", False, False, "missing repo_dir")
        repo_path = Path(task.repo_dir).resolve()
        tokens = extract_concept_tokens(f"{task.task_id} {task.prompt}")
        mem_hits = self._stage_memory_recall(task.prompt or task.task_id, top_k=3)
        _ppr_raw, ppr_hits = self._stage_hippo_ppr(tokens, task.seed_concepts, mem_hits, top_k=5)

        # Baseline pytest execution to capture exact failing tests & traceback frames
        base_res = self.verifier.verify_pytest(repo_path, {}, task.test_paths)
        base_failed_tests = {str(r.witness.get("test", "")) for r in base_res.residuals if r.witness.get("test")}
        hot_lines_by_file: dict[str, set[int]] = {}
        hot_funcs_by_file: dict[str, set[str]] = {}
        if enable_verifier_loop:
            for r in base_res.residuals:
                for fr in r.witness.get("frames", []) or ():
                    fp = str(fr.get("file", "")).replace("\\", "/")
                    ln = int(fr.get("line", 0) or 0)
                    fn = str(fr.get("func", ""))
                    if fp:
                        hot_lines_by_file.setdefault(fp, set()).add(ln)
                        if fn:
                            hot_funcs_by_file.setdefault(fp, set()).add(fn)

        if task.candidate_files:
            rel_files = [str(f).replace("\\", "/") for f in task.candidate_files]
        else:
            rel_files = sorted(
                str(p.relative_to(repo_path)).replace("\\", "/")
                for p in repo_path.rglob("*.py")
                if not p.name.startswith("test_") and "__pycache__" not in p.parts
            )

        mined_ast_tags = self._mined_domain_tags("ast:") if enable_dreamcoder else set()
        p_vec = encode_task_vector(
            task.task_id,
            dim=self.dim,
            tokens=tokens,
            residual_vec=base_res.residual_vector,
            memory_hits=mem_hits,
            ppr_hits=ppr_hits,
        )
        hrm_res = self._stage_hrm_plan(
            p_vec,
            subgoal_labels=rel_files[:6],
            complexity_ops=max(2, len(rel_files) * 2),
            primitive_shortcuts=len(mined_ast_tags),
        )
        hrm_state = (0.5 * hrm_res.latent_h + 0.5 * hrm_res.latent_l).astype(np.float32)

        raw_muts: list[tuple[float, str, str, tuple[str, ...]]] = []
        for rf in rel_files:
            fp = repo_path / rf
            if not fp.is_file():
                continue
            src = fp.read_text(encoding="utf-8")
            hl = set(hot_lines_by_file.get(rf, set()))
            hf = set(hot_funcs_by_file.get(rf, set()))
            # Also match by basename when pytest prints relative paths
            bn = Path(rf).name
            for k, v in hot_lines_by_file.items():
                if k.endswith(f"/{bn}") or k == bn:
                    hl |= v
            for k, v in hot_funcs_by_file.items():
                if k.endswith(f"/{bn}") or k == bn:
                    hf |= v
            raw_muts.extend(
                _generate_file_ast_repairs(
                    rf,
                    src,
                    hot_lines=hl if enable_verifier_loop else set(),
                    hot_funcs=hf if enable_verifier_loop else set(),
                    mined_tags=mined_ast_tags,
                )
            )

        # Deterministic neural tie-break ordering
        raw_muts.sort(
            key=lambda m: (
                -(m[0] + 0.12 * self._score_ops_neural(hrm_state, m[3])),
                m[1],
                m[3],
            )
        )
        single_cands = [
            CandidateHypothesis(
                hypothesis_id=f"cf:{idx}:{rf}:{tags[0]}",
                domain="code_fix",
                ops=tags,
                expanded_ops=tags,
                patch_map={rf: patched},
                prior_score=prio,
                metadata={"file": rf},
            )
            for idx, (prio, rf, patched, tags) in enumerate(raw_muts)
        ]

        nodes = tuple(task.node_ids) if task.node_ids else (self.node_id,)
        per_node_budget = 1 if not enable_verifier_loop else max(1, int(task.budget))
        total_attempts = 0
        pruned_total = 0
        per_node_attempts: dict[str, int] = {nid: 0 for nid in nodes}
        winner_cand: CandidateHypothesis | None = None
        winner_res: VerificationResult | None = None
        winner_node = ""
        best_cand: CandidateHypothesis | None = None
        best_res: VerificationResult | None = base_res
        merged_abs = 0
        first_tried_passed = False
        collected_residuals = list(base_res.residuals[:4])

        # Track single-file patches that strictly reduce/improve failing test set for multi-file synthesis!
        improving_by_file: dict[str, list[tuple[float, CandidateHypothesis]]] = {}
        imp_lock = threading.Lock()

        def _verify_patch(cand: CandidateHypothesis) -> VerificationResult:
            r_pub = self.verifier.verify_pytest(repo_path, cand.patch_map, task.test_paths)
            if r_pub.passed and task.hidden_test_paths:
                r_hid = self.verifier.verify_pytest(repo_path, cand.patch_map, task.hidden_test_paths)
                if not r_hid.passed:
                    return VerificationResult(
                        passed=False,
                        score=min(0.95, 0.6 + 0.35 * r_hid.score),
                        residuals=r_hid.residuals,
                        counterexamples=r_hid.counterexamples,
                        residual_vector=r_hid.residual_vector,
                        elapsed_ms=r_pub.elapsed_ms + r_hid.elapsed_ms,
                    )
            return r_pub

        def _record_partial(cand: CandidateHypothesis, res: VerificationResult) -> None:
            if len(cand.patch_map) != 1:
                return
            rf = next(iter(cand.patch_map.keys()))
            cur_failed = {str(r.witness.get("test", "")) for r in res.residuals if r.witness.get("test")}
            fixed_some = bool(base_failed_tests - cur_failed)
            if res.score > base_res.score or fixed_some:
                gain = (res.score - base_res.score) + 0.5 * len(base_failed_tests - cur_failed)
                with imp_lock:
                    lst = improving_by_file.setdefault(rf, [])
                    lst.append((gain, cand))
                    lst.sort(key=lambda item: -item[0])
                    del lst[3:]

        if base_res.passed and (not task.hidden_test_paths or self.verifier.verify_pytest(repo_path, {}, task.hidden_test_paths).passed):
            winner_cand = CandidateHypothesis("cf:noop", "code_fix", ("noop",), ("noop",), {})
            winner_res = base_res
            winner_node = nodes[0]
            first_tried_passed = True
        elif not enable_verifier_loop:
            if single_cands:
                c0 = single_cands[0]
                r0 = _verify_patch(c0)
                total_attempts = 1
                per_node_attempts[nodes[0]] = 1
                best_cand, best_res = c0, r0
                if r0.passed:
                    winner_cand, winner_res, winner_node = c0, r0, nodes[0]
                    first_tried_passed = True
                elif r0.residuals:
                    collected_residuals.extend(r0.residuals[:4])
        else:
            # Round 1: Propose top compound DreamCoder AST macro multi-file hypotheses first (when
            # >=2 files have distinct failing traces / candidate repairs), followed by localized single-file patches.
            macro_joint_cands: list[CandidateHypothesis] = []
            if enable_dreamcoder and len(rel_files) >= 2 and single_cands:
                mined_seqs = self._mined_tag_sequences("ast:")
                by_tag: dict[str, list[CandidateHypothesis]] = {}
                for sc in single_cands:
                    if sc.ops:
                        by_tag.setdefault(sc.ops[0], []).append(sc)
                seen_joint: set[tuple[str, ...]] = set()
                for prim_id, tag_seq, m_weight in mined_seqs:
                    if len(tag_seq) != 2:
                        continue
                    ta, tb = tag_seq
                    la = by_tag.get(ta, ())
                    lb = by_tag.get(tb, ())
                    best_pair: tuple[float, CandidateHypothesis, CandidateHypothesis] | None = None
                    for ca in la[:4]:
                        fa = str(ca.metadata.get("file", ""))
                        for cb in lb[:4]:
                            fb = str(cb.metadata.get("file", ""))
                            if not fa or not fb or fa == fb:
                                continue
                            joint_sc = m_weight + ca.prior_score + cb.prior_score
                            if best_pair is None or joint_sc > best_pair[0]:
                                best_pair = (joint_sc, ca, cb)
                    if best_pair is not None:
                        jsc, ca, cb = best_pair
                        jkey = tuple(sorted((ca.hypothesis_id, cb.hypothesis_id)))
                        if jkey in seen_joint:
                            continue
                        seen_joint.add(jkey)
                        macro_joint_cands.append(
                            CandidateHypothesis(
                                hypothesis_id=f"cf_macro:{prim_id}:{ca.ops[0]}+{cb.ops[0]}",
                                domain="code_fix",
                                ops=(prim_id, ca.ops[0], cb.ops[0]),
                                expanded_ops=(ca.ops[0], cb.ops[0]),
                                patch_map={**ca.patch_map, **cb.patch_map},
                                prior_score=8.0 + jsc,
                                metadata={"macro": prim_id},
                            )
                        )
                macro_joint_cands.sort(key=lambda c: (-c.prior_score, c.hypothesis_id))
                del macro_joint_cands[2:]

            r1_pool = [*macro_joint_cands, *single_cands]
            r1_budget = per_node_budget if len(rel_files) < 2 else max(2, int(math.ceil(per_node_budget * 0.72)))
            rep1 = self.verifier.parallel_mesh_search(
                r1_pool,
                _verify_patch,
                node_ids=nodes,
                per_node_budget=r1_budget,
                peer_identities=peer_identities,
                hub_abstractions=self.abstractions if record_trace else None,
                peer_abstractions=peer_abstractions,
                on_residual=_record_partial,
            )
            total_attempts += rep1.attempts
            pruned_total += rep1.pruned_by_residual
            merged_abs += rep1.merged_abstractions
            for nid, cnt in rep1.per_node_attempts.items():
                per_node_attempts[nid] = per_node_attempts.get(nid, 0) + cnt
            if rep1.best_result is not None and rep1.best_result.score > (best_res.score if best_res else -1.0):
                best_cand, best_res = rep1.best_candidate, rep1.best_result
            collected_residuals.extend(rep1.residuals[:4])

            if rep1.solved and rep1.winner is not None and rep1.winner_result is not None:
                winner_cand, winner_res, winner_node = rep1.winner, rep1.winner_result, rep1.winner_node_id
                first_tried_passed = bool(
                    r1_pool and rep1.winner.hypothesis_id == r1_pool[0].hypothesis_id
                )
            elif len(rel_files) >= 2 and per_node_budget > r1_budget:
                # Round 2: Residual-guided multi-file patch composition!
                # First compose single-file patches that strictly fixed disjoint failing tests;
                # non-improving patches from files that already had clear hits are pruned.
                rem_budget = per_node_budget - r1_budget
                combo_cands: list[CandidateHypothesis] = []
                if len(improving_by_file) >= 2:
                    files_imp = sorted(improving_by_file.keys())
                    for fa, fb in itertools.combinations(files_imp, 2):
                        for ga, ca in improving_by_file[fa]:
                            for gb, cb in improving_by_file[fb]:
                                merged_patch = {**ca.patch_map, **cb.patch_map}
                                ops_pair = (ca.ops[0], cb.ops[0])
                                combo_cands.append(
                                    CandidateHypothesis(
                                        hypothesis_id=f"cf_pair:{fa}+{fb}:{ca.ops[0]}+{cb.ops[0]}",
                                        domain="code_fix",
                                        ops=ops_pair,
                                        expanded_ops=ops_pair,
                                        patch_map=merged_patch,
                                        prior_score=4.0 + ga + gb,
                                    )
                                )
                    # Also handle 3-file bug combos if 3 files independently improved
                    if len(improving_by_file) >= 3:
                        top_each = [improving_by_file[f][0][1] for f in files_imp[:3]]
                        mp: dict[str, str] = {}
                        for c in top_each:
                            mp.update(c.patch_map)
                        ops3 = tuple(c.ops[0] for c in top_each)
                        combo_cands.insert(
                            0,
                            CandidateHypothesis(
                                hypothesis_id=f"cf_triple:{'+'.join(files_imp[:3])}",
                                domain="code_fix",
                                ops=ops3,
                                expanded_ops=ops3,
                                patch_map=mp,
                                prior_score=6.0,
                            ),
                        )
                    pruned_total += max(0, len(single_cands) - len(combo_cands))
                else:
                    # Fallback pairwise composition of top localized mutations across distinct files
                    by_file_top: dict[str, list[CandidateHypothesis]] = {}
                    for sc in single_cands:
                        rf = str(sc.metadata.get("file", ""))
                        lst = by_file_top.setdefault(rf, [])
                        if len(lst) < 3:
                            lst.append(sc)
                    # Include any single improving file first
                    for rf, ilist in improving_by_file.items():
                        by_file_top[rf] = [c for _, c in ilist[:2]] + [
                            c for c in by_file_top.get(rf, []) if c.hypothesis_id not in {x.hypothesis_id for _, x in ilist[:2]}
                        ][:2]
                    fkeys = sorted(by_file_top.keys())
                    for fa, fb in itertools.combinations(fkeys, 2):
                        for ca in by_file_top[fa]:
                            for cb in by_file_top[fb]:
                                ops_pair = (ca.ops[0], cb.ops[0])
                                combo_cands.append(
                                    CandidateHypothesis(
                                        hypothesis_id=f"cf_fb:{fa}+{fb}:{ca.ops[0]}+{cb.ops[0]}",
                                        domain="code_fix",
                                        ops=ops_pair,
                                        expanded_ops=ops_pair,
                                        patch_map={**ca.patch_map, **cb.patch_map},
                                        prior_score=ca.prior_score + cb.prior_score,
                                    )
                                )

                # Feed Round-1 residual back into HRM before Round-2 verification
                if best_res is not None:
                    p_ref = encode_task_vector(
                        task.task_id,
                        dim=self.dim,
                        tokens=tokens,
                        residual_vec=best_res.residual_vector,
                        memory_hits=mem_hits,
                        ppr_hits=ppr_hits,
                    )
                    hrm_res = self._stage_hrm_plan(
                        p_ref,
                        subgoal_labels=tuple(sorted(improving_by_file.keys()) or rel_files[:4]),
                        complexity_ops=max(2, len(rel_files)),
                        primitive_shortcuts=len(mined_ast_tags),
                    )
                    hrm_state = (0.5 * hrm_res.latent_h + 0.5 * hrm_res.latent_l).astype(np.float32)

                # Also include untried single-file candidates after high-priority combos
                tried_r1 = r1_budget * len(nodes)
                r2_pool = [*sorted(combo_cands, key=lambda c: -c.prior_score), *single_cands[tried_r1:]]
                rep2 = self.verifier.parallel_mesh_search(
                    r2_pool,
                    _verify_patch,
                    node_ids=nodes,
                    per_node_budget=rem_budget,
                    peer_identities=peer_identities,
                    hub_abstractions=self.abstractions if record_trace else None,
                    peer_abstractions=peer_abstractions,
                )
                total_attempts += rep2.attempts
                pruned_total += rep2.pruned_by_residual
                merged_abs += rep2.merged_abstractions
                for nid, cnt in rep2.per_node_attempts.items():
                    per_node_attempts[nid] = per_node_attempts.get(nid, 0) + cnt
                if rep2.best_result is not None and rep2.best_result.score > (best_res.score if best_res else -1.0):
                    best_cand, best_res = rep2.best_candidate, rep2.best_result
                collected_residuals.extend(rep2.residuals[:4])
                if rep2.solved and rep2.winner is not None and rep2.winner_result is not None:
                    winner_cand, winner_res, winner_node = rep2.winner, rep2.winner_result, rep2.winner_node_id

        solved = winner_cand is not None and winner_res is not None and winner_res.passed
        patch_map = dict(winner_cand.patch_map) if solved and winner_cand else {}
        sol_ops = winner_cand.ops if solved and winner_cand else ()
        comp_ops, _ = self.abstractions.compress_ops(sol_ops) if (solved and sol_ops) else ((), 0)
        abs_used = tuple(t for t in sol_ops if t in mined_ast_tags) + tuple(t for t in comp_ops if t.startswith("abs_"))
        abs_used = tuple(dict.fromkeys(abs_used))

        support = [(hrm_state, _ops_target_vector(sol_ops if solved else (best_cand.ops if best_cand else ("ast:none",))))]
        ttt_rep = self._commit_or_rollback_ttt(
            pre_snap,
            solved=solved,
            support_pairs=support,
            enable_ttt=enable_ttt,
            force_probe_on_failure=enable_verifier_loop and not solved,
        )
        if solved and record_trace and sol_ops:
            ast_only = tuple(t for t in sol_ops if t.startswith("ast:"))
            code_sample = next(iter(patch_map.values()), "")
            self.abstractions.record_verified_trace(
                task.task_id,
                ast_only if len(ast_only) >= 2 else (ast_only[0], "ast:pytest_pass") if ast_only else sol_ops,
                code=code_sample,
                verified=True,
            )
            for pf in sorted(patch_map.keys()):
                self.ppr_graph.add_causal_triple(task.task_id, "patched_file", pf, origin_node=winner_node or self.node_id)

        vsa_hex, vsa_slots = self._stage_vsa_bind(
            {
                "action": "repair_python",
                "object_class": "code_patch",
                "entity": task.task_id,
                "param": ",".join(sorted(patch_map.keys())) if patch_map else "none",
                "tool": "pytest_sandbox",
                "outcome": "verified" if solved else "rolled_back",
            }
        )
        answer = (
            f"Verified pytest patch across {', '.join(sorted(patch_map.keys()))} ({', '.join(sol_ops)})"
            if solved
            else f"No passing pytest patch found in {total_attempts} attempt(s) (best={best_res.score if best_res else 0.0:.2f})."
        )
        traces = (
            {"title": "SDMEM001 + HippoRAG PPR", "detail": f"mem_hits={len(mem_hits)} · ppr_hits={len(ppr_hits)}"},
            {"title": "DreamCoder AST + HRM", "detail": f"mined_tags={len(mined_ast_tags)} · steps={hrm_res.steps_taken} · res={hrm_res.final_residual:.4f}"},
            {"title": "Pytest Sandbox + TTT", "detail": f"solved={solved} · attempts={total_attempts} · pruned={pruned_total} · ttt={ttt_rep.reason}"},
        )
        return FrontierReasoningResult(
            task_id=task.task_id,
            domain="code_fix",
            solved=solved,
            verified=solved,
            answer=answer,
            solution_ops=sol_ops,
            expanded_ops=sol_ops,
            compressed_ops=comp_ops,
            patch_map=patch_map,
            pass_at_1=first_tried_passed,
            score=1.0 if solved else (best_res.score if best_res else 0.0),
            attempts=total_attempts,
            pruned_by_residual=pruned_total,
            memory_hits=mem_hits,
            ppr_hits=ppr_hits,
            abstractions_used=abs_used,
            hrm_steps=hrm_res.steps_taken,
            hrm_h_updates=hrm_res.h_updates,
            hrm_l_updates=hrm_res.l_updates,
            hrm_converged=hrm_res.converged,
            hrm_residual=hrm_res.final_residual,
            vsa_coord_hex=vsa_hex,
            vsa_slots=vsa_slots,
            ttt_triggered=ttt_rep.triggered,
            ttt_committed=ttt_rep.committed,
            ttt_rolled_back=ttt_rep.rolled_back,
            ttt_reason=ttt_rep.reason,
            node_winner=winner_node,
            nodes_searched=nodes,
            per_node_attempts=per_node_attempts,
            merged_abstractions=merged_abs,
            residuals=tuple(r.to_dict() for r in collected_residuals[:8]),
            traces=traces,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )

    # -----------------------------------------------------------------------
    # Domain C: Formal Math / Cryptography / Protocol Invariant Verification
    # -----------------------------------------------------------------------

    def _solve_formal(
        self,
        task: FrontierTask,
        *,
        enable_verifier_loop: bool,
        enable_dreamcoder: bool,
        enable_ttt: bool,
        record_trace: bool,
        peer_identities: Mapping[str, Any] | None,
        peer_abstractions: Mapping[str, Any] | None,
    ) -> FrontierReasoningResult:
        t0 = time.perf_counter()
        pre_snap = self.mupc.snapshot_fast_weights()
        self.verifier.reset_witnesses()

        tokens = extract_concept_tokens(f"{task.task_id} {task.prompt} {' '.join(task.invariants)}")
        mem_hits = self._stage_memory_recall(task.prompt or task.task_id, top_k=3)
        _ppr_raw, ppr_hits = self._stage_hippo_ppr(tokens, task.seed_concepts, mem_hits, top_k=5)
        mined_pats = self._mined_tag_patterns("formal:") if enable_dreamcoder else []

        p_vec = encode_task_vector(
            task.task_id,
            dim=self.dim,
            tokens=tokens,
            memory_hits=mem_hits,
            ppr_hits=ppr_hits,
        )
        hrm_res = self._stage_hrm_plan(
            p_vec,
            subgoal_labels=task.invariants[:6],
            complexity_ops=max(2, len(task.invariants) + len(task.free_vars)),
            primitive_shortcuts=len(mined_pats),
        )
        hrm_state = (0.5 * hrm_res.latent_h + 0.5 * hrm_res.latent_l).astype(np.float32)

        vars_list = list(task.free_vars)
        value_lists = [list(task.domain_values.get(v, ())) for v in vars_list]
        nodes = tuple(task.node_ids) if task.node_ids else (self.node_id,)
        per_node_budget = 1 if not enable_verifier_loop else max(1, int(task.budget))
        cap_build = max(per_node_budget * len(nodes) * 6, 1500)

        candidates: list[CandidateHypothesis] = []
        if not vars_list:
            candidates.append(CandidateHypothesis("f:0", "formal", ("formal:ground",), ("formal:ground",), params={}))
        elif all(value_lists):
            for idx, combo in enumerate(itertools.product(*value_lists)):
                if idx >= cap_build:
                    break
                assign = dict(zip(vars_list, combo, strict=True))
                tags = _formal_assignment_tags(assign)
                tag_set = set(tags)
                macro_bonus = 0.0
                for pat_set, weight in mined_pats:
                    if pat_set.issubset(tag_set):
                        macro_bonus += weight
                neural = self._score_ops_neural(hrm_state, tags) if enable_verifier_loop else 0.0
                candidates.append(
                    CandidateHypothesis(
                        hypothesis_id=f"f:{idx}:{','.join(f'{k}={v}' for k, v in assign.items())}",
                        domain="formal",
                        ops=tags,
                        expanded_ops=tags,
                        params=assign,
                        prior_score=macro_bonus + 0.10 * neural,
                    )
                )
        if enable_dreamcoder and mined_pats:
            candidates.sort(key=lambda c: (-c.prior_score, c.hypothesis_id))

        cegis_fast_refuted = 0
        cegis_lock = threading.Lock()

        def _verify_assign(cand: CandidateHypothesis) -> VerificationResult:
            nonlocal cegis_fast_refuted
            # CEGIS fast witness check: if a previously recorded counterexample refutes cand on check 0, count pruning!
            res = self.verifier.verify_formal(
                task.invariants,
                cand.params,
                task.domain_cases,
                stop_on_first=enable_verifier_loop,
            )
            if not res.passed and enable_verifier_loop and len(task.domain_cases) > 1 and res.counterexamples:
                if int(res.counterexamples[0].get("case_index", 0)) == 0 and len(self.verifier.witness_cases) > 0:
                    with cegis_lock:
                        cegis_fast_refuted += 1
            if res.passed and task.held_out_cases:
                r_hold = self.verifier.verify_formal(
                    task.invariants,
                    cand.params,
                    task.held_out_cases,
                    stop_on_first=True,
                )
                if not r_hold.passed:
                    return VerificationResult(
                        passed=False,
                        score=0.85,
                        residuals=r_hold.residuals,
                        counterexamples=r_hold.counterexamples,
                        residual_vector=r_hold.residual_vector,
                        elapsed_ms=res.elapsed_ms + r_hold.elapsed_ms,
                    )
            return res

        total_attempts = 0
        per_node_attempts = {nid: 0 for nid in nodes}
        winner_cand: CandidateHypothesis | None = None
        winner_res: VerificationResult | None = None
        winner_node = ""
        best_res: VerificationResult | None = None
        merged_abs = 0
        first_tried_passed = False
        collected_residuals: list[VerificationResidual] = []

        if not enable_verifier_loop:
            if candidates:
                c0 = candidates[0]
                r0 = _verify_assign(c0)
                total_attempts = 1
                per_node_attempts[nodes[0]] = 1
                best_res = r0
                if r0.passed:
                    winner_cand, winner_res, winner_node = c0, r0, nodes[0]
                    first_tried_passed = True
                elif r0.residuals:
                    collected_residuals.extend(r0.residuals[:4])
        else:
            rep = self.verifier.parallel_mesh_search(
                candidates,
                _verify_assign,
                node_ids=nodes,
                per_node_budget=per_node_budget,
                peer_identities=peer_identities,
                hub_abstractions=self.abstractions if record_trace else None,
                peer_abstractions=peer_abstractions,
            )
            total_attempts = rep.attempts
            per_node_attempts = dict(rep.per_node_attempts)
            best_res = rep.best_result
            merged_abs = rep.merged_abstractions
            collected_residuals.extend(rep.residuals[:6])
            if rep.solved and rep.winner is not None and rep.winner_result is not None:
                winner_cand, winner_res, winner_node = rep.winner, rep.winner_result, rep.winner_node_id
                first_tried_passed = bool(
                    candidates and rep.winner.hypothesis_id == candidates[0].hypothesis_id
                )
            elif best_res is not None:
                # Re-settle HRM on accumulated counterexample residual for diagnostic telemetry
                p_ref = encode_task_vector(
                    task.task_id,
                    dim=self.dim,
                    tokens=tokens,
                    residual_vec=best_res.residual_vector,
                    memory_hits=mem_hits,
                    ppr_hits=ppr_hits,
                )
                hrm_res = self._stage_hrm_plan(
                    p_ref,
                    subgoal_labels=task.invariants[:4],
                    complexity_ops=max(2, len(task.invariants)),
                    primitive_shortcuts=len(mined_pats),
                )

        solved = winner_cand is not None and winner_res is not None and winner_res.passed
        witness = dict(winner_cand.params) if solved and winner_cand else {}
        sol_ops = winner_cand.ops if solved and winner_cand else ()
        comp_ops, _ = self.abstractions.compress_ops(sol_ops) if (solved and sol_ops) else ((), 0)
        abs_used = tuple(t for t in comp_ops if t.startswith("abs_"))

        support = [(hrm_state, _ops_target_vector(sol_ops if solved else ("formal:none",)))]
        ttt_rep = self._commit_or_rollback_ttt(
            pre_snap,
            solved=solved,
            support_pairs=support,
            enable_ttt=enable_ttt,
            force_probe_on_failure=enable_verifier_loop and not solved,
        )
        if solved and record_trace and len(sol_ops) >= 2:
            self.abstractions.record_verified_trace(task.task_id, sol_ops, verified=True)
            self.ppr_graph.add_causal_triple(task.task_id, "satisfies", "+".join(sol_ops[:3]), origin_node=winner_node or self.node_id)

        vsa_hex, vsa_slots = self._stage_vsa_bind(
            {
                "action": "verify_formal",
                "object_class": "invariant",
                "entity": task.task_id,
                "param": ",".join(f"{k}={v}" for k, v in sorted(witness.items())) if witness else "none",
                "tool": "cegis_ast",
                "outcome": "verified" if solved else "rolled_back",
            }
        )
        answer = (
            f"Verified formal invariant witness: {witness}"
            if solved
            else f"No witness satisfied all invariants in {total_attempts} attempt(s) (cegis_fast_refuted={cegis_fast_refuted})."
        )
        traces = (
            {"title": "SDMEM001 + HippoRAG PPR", "detail": f"mem_hits={len(mem_hits)} · ppr_hits={len(ppr_hits)}"},
            {"title": "DreamCoder + HRM", "detail": f"patterns={len(mined_pats)} · steps={hrm_res.steps_taken} · res={hrm_res.final_residual:.4f}"},
            {"title": "CEGIS Verifier + TTT", "detail": f"solved={solved} · attempts={total_attempts} · fast_refuted={cegis_fast_refuted} · ttt={ttt_rep.reason}"},
        )
        return FrontierReasoningResult(
            task_id=task.task_id,
            domain="formal",
            solved=solved,
            verified=solved,
            answer=answer,
            solution_ops=sol_ops,
            expanded_ops=sol_ops,
            compressed_ops=comp_ops,
            witness=witness,
            pass_at_1=first_tried_passed,
            score=1.0 if solved else (best_res.score if best_res else 0.0),
            attempts=total_attempts,
            pruned_by_residual=cegis_fast_refuted,
            memory_hits=mem_hits,
            ppr_hits=ppr_hits,
            abstractions_used=abs_used,
            hrm_steps=hrm_res.steps_taken,
            hrm_h_updates=hrm_res.h_updates,
            hrm_l_updates=hrm_res.l_updates,
            hrm_converged=hrm_res.converged,
            hrm_residual=hrm_res.final_residual,
            vsa_coord_hex=vsa_hex,
            vsa_slots=vsa_slots,
            ttt_triggered=ttt_rep.triggered,
            ttt_committed=ttt_rep.committed,
            ttt_rolled_back=ttt_rep.rolled_back,
            ttt_reason=ttt_rep.reason,
            node_winner=winner_node,
            nodes_searched=nodes,
            per_node_attempts=per_node_attempts,
            merged_abstractions=merged_abs,
            residuals=tuple(r.to_dict() for r in collected_residuals[:8]),
            traces=traces,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )

    # -----------------------------------------------------------------------
    # Domain D: Live Interactive Query Reasoning (Node + LifeDaemon default)
    # -----------------------------------------------------------------------

    def reason_query(
        self,
        text: str,
        *,
        task_id: str = "query",
        seed_concepts: Sequence[str] = (),
        locale: str = "zh",
        enable_ttt: bool = True,
        ingest_concepts: bool = True,
    ) -> FrontierReasoningResult:
        """Run the full 6-stage frontier reasoning pipeline on a live user query."""
        t0 = time.perf_counter()
        pre_snap = self.mupc.snapshot_fast_weights()
        cleaned = (text or "").strip()
        loc = locale if locale in ("zh", "en", "ja") else "zh"

        tokens = extract_concept_tokens(cleaned)
        # Stage 1: SDMEM001 v2 mmap recall
        mem_hits = self._stage_memory_recall(cleaned, top_k=3)
        # Stage 2: HippoRAG PPR multi-hop recall BEFORE ingesting current tokens so prior links surface
        _ppr_raw, ppr_hits = self._stage_hippo_ppr(tokens, seed_concepts, mem_hits, top_k=5)
        if ingest_concepts and len(tokens) >= 2:
            self.ppr_graph.add_document_concepts(tokens[:10], origin_node=self.node_id)

        # Stage 3: DreamCoder library consultation
        lib_count = len(self.abstractions)
        abs_hits: list[str] = []
        tok_set = set(tokens)
        for spec in self.abstractions.primitives:
            if any(op.lower() in tok_set for op in spec.sub_ops):
                abs_hits.append(spec.prim_id)

        # Stage 4: HRM dual-clock settling
        p_vec = encode_task_vector(
            cleaned or task_id,
            dim=self.dim,
            tokens=tokens,
            memory_hits=mem_hits,
            ppr_hits=ppr_hits,
        )
        hrm_res = self._stage_hrm_plan(
            p_vec,
            subgoal_labels=(*(m["concept_id"] for m in mem_hits[:2]), *(p["concept_id"] for p in ppr_hits[:2]), *tokens[:3]),
            complexity_ops=max(2, min(12, len(tokens) + len(ppr_hits))),
            primitive_shortcuts=len(abs_hits),
        )
        hrm_state = (0.5 * hrm_res.latent_h + 0.5 * hrm_res.latent_l).astype(np.float32)

        # Symbolic / formal verifier check when query contains an exact expression or equation
        extracted = _extract_verifiable_expression(cleaned)
        verified_sym = False
        sym_witness: dict[str, Any] = {}
        sym_ops: tuple[str, ...] = ()
        answer = ""
        attempts = 0
        residuals: list[dict[str, Any]] = []

        if extracted is not None:
            mode, expr = extracted
            attempts = 1
            if mode == "eval":
                try:
                    val = eval_safe_expr(expr, {}, limits=self.limits)
                    verified_sym = True
                    sym_witness = {"mode": "eval", "expression": expr, "value": val}
                    sym_ops = ("sym:ast_parse", "sym:exact_eval")
                    if isinstance(val, bool):
                        if loc == "en":
                            answer = f"Symbolically verified `{expr}` -> **{val}**."
                        elif loc == "ja":
                            answer = f"記号検証結果：`{expr}` -> **{val}**。"
                        else:
                            answer = f"确定性符号验证：`{expr}` -> **{val}**。"
                    else:
                        if loc == "en":
                            answer = f"Verified exact result: `{expr}` = **{val}**."
                        elif loc == "ja":
                            answer = f"検証済み厳密計算：`{expr}` = **{val}**。"
                        else:
                            answer = f"确定性符号计算：`{expr}` = **{val}**。"
                except Exception as exc:  # noqa: BLE001
                    residuals.append(VerificationResidual("runtime_error", f"{expr}: {exc}").to_dict())
            elif mode == "solve_eq":
                try:
                    solved_eq = _solve_single_var_equation(expr, self.limits)
                    if solved_eq is not None:
                        var, roots = solved_eq
                        verified_sym = True
                        sym_witness = {"mode": "solve_eq", "equation": expr, "var": var, "roots": roots}
                        sym_ops = ("sym:ast_parse", "sym:solve_1var", "sym:verify_eq")
                        r_str = str(roots[0]) if len(roots) == 1 else ", ".join(str(r) for r in roots)
                        if loc == "en":
                            answer = f"Verified exact solution for `{expr}`: **{var} = {r_str}**."
                        elif loc == "ja":
                            answer = f"方程式 `{expr}` の検証済み解：**{var} = {r_str}**。"
                        else:
                            answer = f"确定性方程求解 `{expr}`：**{var} = {r_str}**（已回代验证）。"
                    else:
                        residuals.append(VerificationResidual("counterexample", f"no integer root in [-512, 512] for {expr}").to_dict())
                except Exception as exc:  # noqa: BLE001
                    residuals.append(VerificationResidual("runtime_error", f"{expr}: {exc}").to_dict())

        # Grounded SDMEM001 v2/v4 + HippoRAG multi-hop synthesis when no direct symbolic expression solved it
        floor = QUERY_GROUNDING_FLOOR
        best_sim = float(mem_hits[0].get("similarity", 0.0)) if mem_hits else 0.0
        q_tok_set = {t for t in tokens if len(t) >= 2}

        def _is_grounded_hit(mh: Mapping[str, Any]) -> bool:
            sim = float(mh.get("similarity", 0.0))
            if sim < floor:
                return False
            if not q_tok_set or sim >= 0.65 or mh.get("hdt_triple"):
                return True
            hit_toks = set(extract_concept_tokens(f"{mh.get('concept_id', '')} {mh.get('summary', '')}"))
            return bool(q_tok_set & hit_toks)

        grounded_hits = [m for m in mem_hits if _is_grounded_hit(m)]
        grounded_mem = bool(grounded_hits) and not verified_sym
        deep_ppr = [p for p in ppr_hits if int(p.get("min_hops", 0)) >= 2]
        gap_payload: dict[str, Any] | None = None

        if verified_sym:
            outcome = "verified_symbolic"
        elif grounded_mem:
            outcome = "grounded_recall"
            top_m = grounded_hits[0]
            top_cid = str(top_m.get("concept_id") or f"slot:{top_m.get('slot_id', 0)}")
            top_sim = float(top_m.get("similarity", 0.0))
            cite = f"[SDMEM001:{top_cid} · sim={top_sim:.2f}]"
            extra_hop = ""
            if deep_ppr:
                chain = " -> ".join(deep_ppr[0]["path"])
                extra_hop = (
                    f" Multi-hop PPR path: {chain}."
                    if loc == "en"
                    else (f" 多段PPR経路：{chain}。" if loc == "ja" else f" 多跳关联脉络：{chain}。")
                )
            elif ppr_hits:
                linked = ", ".join(str(p.get("concept_id", "")) for p in ppr_hits[:3] if p.get("concept_id"))
                if linked:
                    extra_hop = (
                        f" Related graph concepts: {linked}."
                        if loc == "en"
                        else (f" 関連概念：{linked}。" if loc == "ja" else f" 关联概念：{linked}。")
                    )
            extra_cite = ""
            if len(grounded_hits) > 1:
                sec = grounded_hits[1]
                sec_cid = str(sec.get("concept_id") or f"slot:{sec.get('slot_id', 0)}")
                sec_sim = float(sec.get("similarity", 0.0))
                extra_cite = (
                    f" Supporting evidence [SDMEM001:{sec_cid} · sim={sec_sim:.2f}]: {sec['summary']}"
                    if loc == "en"
                    else (
                        f" 補助根拠 [SDMEM001:{sec_cid} · sim={sec_sim:.2f}]：{sec['summary']}"
                        if loc == "ja"
                        else f" 佐证 [SDMEM001:{sec_cid} · sim={sec_sim:.2f}]：{sec['summary']}"
                    )
                )
            answer = f"{top_m['summary']} {cite}{extra_hop}{extra_cite}".strip()
        else:
            outcome = "knowledge_gap"
            gap_payload = self._enqueue_knowledge_gap(
                cleaned,
                tokens,
                best_similarity=best_sim,
                similarity_floor=floor,
                locale=loc,
            )
            mounted = int(gap_payload["mounted_shards"])
            missing_str = ", ".join(gap_payload["missing_concepts"][:6]) if gap_payload["missing_concepts"] else (cleaned[:48] or "empty")
            gid = str(gap_payload["gap_id"])
            if loc == "en":
                answer = (
                    f"[knowledge_gap:{gid}] No mounted SDMEM001 shard meets the grounding threshold "
                    f"(sim >= {floor:.2f}; best={best_sim:.2f}, mounted_shards={mounted}) "
                    f"for concepts [{missing_str}]. Queued background Genesis shard / discovery lookup."
                )
            elif loc == "ja":
                answer = (
                    f"[knowledge_gap:{gid}] マウント済み SDMEM001 シャード（{mounted} 件）に閾値 "
                    f"sim >= {floor:.2f}（最高 {best_sim:.2f}）を満たす根拠がありません"
                    f"（未網羅概念：[{missing_str}]）。バックグラウンドの Genesis/発見キューへ登録しました。"
                )
            else:
                answer = (
                    f"[knowledge_gap:{gid}] 当前已挂载的 {mounted} 个 SDMEM001 分片中缺少达到置信阈值 "
                    f"（sim >= {floor:.2f}，当前最高 {best_sim:.2f}）的依据（缺失概念：[{missing_str}]），"
                    f"已自动加入后台 Genesis 分片 / 自主发现检索队列。"
                )

        # Stage 6: Only commit Agentic-TTT on symbolically verified outcome; otherwise rollback cleanly
        if verified_sym:
            ttt_rep = self._commit_or_rollback_ttt(
                pre_snap,
                solved=True,
                support_pairs=[(hrm_state, _ops_target_vector(sym_ops))],
                enable_ttt=enable_ttt,
            )
            self.abstractions.record_verified_trace(f"q:{expr[:32]}", sym_ops, verified=True)
        elif extracted is not None and not verified_sym:
            ttt_rep = self._commit_or_rollback_ttt(
                pre_snap,
                solved=False,
                support_pairs=[(hrm_state, _ops_target_vector(("sym:failed",)))],
                enable_ttt=enable_ttt,
                force_probe_on_failure=True,
            )
        else:
            ttt_rep = TTTAdaptationReport(False, 0.0, 0.0, 0.0, 0, False, False, "no_symbolic_update", 0.0)

        # Stage 5: Episode-VSA 128-byte one-shot binding
        vsa_hex, vsa_slots = self._stage_vsa_bind(
            {
                "action": "verify_expr" if verified_sym else ("recall_mem" if grounded_mem else "enqueue_gap"),
                "object_class": "symbolic" if verified_sym else ("evidence" if grounded_mem else "knowledge_gap"),
                "entity": tokens[0] if tokens else "utterance",
                "param": (
                    str(sym_witness.get("value", sym_witness.get("roots", "")))[:40]
                    or (str(grounded_hits[0]["concept_id"])[:40] if grounded_mem else (gap_payload["gap_id"] if gap_payload else f"hrm:{hrm_res.steps_taken}"))
                ),
                "tool": self.node_id,
                "outcome": outcome,
            }
        )

        traces = (
            {
                "title": "UnifiedFrontierReasoner · Recall",
                "detail": (
                    f"SDMEM001={len(mem_hits)} (grounded={len(grounded_hits)}, floor={floor:.2f}) "
                    f"· HippoRAG_PPR={len(ppr_hits)} (nodes={len(self.ppr_graph)}) · DreamCoder={lib_count}"
                ),
            },
            {
                "title": "HRM Dual-Clock + Episode-VSA",
                "detail": (
                    f"steps={hrm_res.steps_taken} (H={hrm_res.h_updates}/L={hrm_res.l_updates}) "
                    f"· res={hrm_res.final_residual:.4f} · vsa={vsa_hex[:16]}… (128B)"
                ),
            },
            {
                "title": "Symbolic Verifier + Agentic-TTT",
                "detail": (
                    f"outcome={outcome} · verified={verified_sym} · attempts={attempts} · ttt={ttt_rep.reason}"
                    + (f" · rolled_back={ttt_rep.rolled_back}" if ttt_rep.rolled_back else "")
                    + (f" · gap={gap_payload['gap_id']}" if gap_payload else "")
                ),
            },
        )
        solved_flag = bool(verified_sym or grounded_mem)
        score = 1.0 if verified_sym else (float(grounded_hits[0]["similarity"]) if grounded_mem else 0.0)
        return FrontierReasoningResult(
            task_id=task_id,
            domain="query",
            solved=solved_flag,
            verified=verified_sym,
            answer=answer,
            solution_ops=sym_ops,
            expanded_ops=sym_ops,
            compressed_ops=self.abstractions.compress_ops(sym_ops)[0] if sym_ops else (),
            witness=sym_witness,
            pass_at_1=solved_flag,
            score=score,
            attempts=attempts,
            pruned_by_residual=0,
            memory_hits=tuple(grounded_hits) if grounded_mem else mem_hits,
            ppr_hits=ppr_hits,
            abstractions_used=tuple(abs_hits),
            hrm_steps=hrm_res.steps_taken,
            hrm_h_updates=hrm_res.h_updates,
            hrm_l_updates=hrm_res.l_updates,
            hrm_converged=hrm_res.converged,
            hrm_residual=hrm_res.final_residual,
            vsa_coord_hex=vsa_hex,
            vsa_slots=vsa_slots,
            ttt_triggered=ttt_rep.triggered,
            ttt_committed=ttt_rep.committed,
            ttt_rolled_back=ttt_rep.rolled_back,
            ttt_reason=ttt_rep.reason,
            node_winner=self.node_id if solved_flag else "",
            nodes_searched=(self.node_id,),
            per_node_attempts={self.node_id: attempts},
            residuals=tuple(residuals),
            traces=traces,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            outcome=outcome,
            knowledge_gap=gap_payload,
        )


    def rollout_counterfactual(
        self,
        seed_rvq: bytes | Sequence[int],
        seed_tree_hash: bytes | str,
        max_depth: int = 4,
        budget_ms: float = 15.0,
        *,
        mode: Any = "dmn",
        actions: Sequence[Any] = (),
        tree_snapshot: Any = None,
        tree_assertions: Sequence[Mapping[str, Any]] = (),
        transition_fn: Any = None,
        world_graph: Any = None,
        parent_hlc: int = 0,
        taint_local_private: bool = False,
        uncertainty_threshold: float = 0.55,
    ) -> Any:
        """Execute DMN-only 16K counterfactual rollout pruned by ``self.verifier`` into volatile ``self.shadow_buffer``."""
        from secdogie_citadel.mind.world import rollout_counterfactual as _rollout_cf

        return _rollout_cf(
            seed_rvq,
            seed_tree_hash,
            max_depth=max_depth,
            budget_ms=budget_ms,
            mode=mode,
            actions=actions,
            tree_snapshot=tree_snapshot,
            tree_assertions=tree_assertions,
            transition_fn=transition_fn,
            world_graph=world_graph,
            verifier=self.verifier,
            shadow_buffer=self.shadow_buffer,
            parent_hlc=parent_hlc,
            taint_local_private=taint_local_private,
            uncertainty_threshold=uncertainty_threshold,
        )


from secdogie_citadel.mind.world import (  # noqa: E402
    CounterfactualAction,
    CounterfactualNode,
    CounterfactualRolloutReport,
    rollout_counterfactual,
)

__all__ = [
    "DEFAULT_LATENT_DIM",
    "QUERY_GROUNDING_FLOOR",
    "CounterfactualAction",
    "CounterfactualNode",
    "CounterfactualRolloutReport",
    "FrontierReasoningResult",
    "FrontierTask",
    "UnifiedFrontierReasoner",
    "encode_task_vector",
    "extract_concept_tokens",
    "rollout_counterfactual",
]
