"""Deterministic Symbolic, Grid-DSL, Code-Sandbox, and Formal Invariant Verifier Loop.

Provides resource-bounded, network-blocked local execution for candidate hypotheses
proposed by ``UnifiedFrontierReasoner``:

1. **Compositional Symbolic Grid / ARC-style DSL** — pure 2D integer-grid transforms
   composable with DreamCoder compound ``abs_*`` primitives, producing exact cell,
   shape, color-histogram, and bounding-box residuals.
2. **Sandboxed Python AST & Multi-File ``pytest`` Verifier** — strict AST safety gate,
   POSIX ``RLIMIT_CPU`` / ``RLIMIT_AS`` caps, outbound ``socket`` neutralization,
   isolated temporary repo copies, and real ``pytest`` subprocess execution.
3. **Formal Math / Cryptography / Protocol Invariant Checker** — pure-AST exact
   arithmetic evaluator (no ``eval()``) with modular arithmetic, ``modinv``,
   ``crc16_ccitt``, ``blake2b``, ``hmac``, HLC ordering, and exact counterexample
   witness extraction (CEGIS-style witness promotion).
4. **Multi-Node Parallel Branch Search** — partitions disjoint hypothesis branches
   across ``Node 1..N`` with shared first-winner cancellation, optional Ed25519 DID
   branch signatures, and verified-only ``AbstractionLibrary`` Merkle bundle merging.

Strictly zero regular expressions (``re``/``regex``/``fnmatch``), zero third-party
pretrained weights, zero pixel capture (Red Lines R1–R3).
"""
from __future__ import annotations

import ast
import hashlib
import hmac
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, deque
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .hippocampal_anchor import crc16_ccitt

try:
    from secdogie_identity import Allowlist, Identity, sign_payload, verify_payload
except ImportError:  # pragma: no cover - optional in isolated unit runs
    Allowlist = None  # type: ignore[assignment,misc]
    Identity = None  # type: ignore[assignment,misc]
    sign_payload = None  # type: ignore[assignment]
    verify_payload = None  # type: ignore[assignment]

Grid = tuple[tuple[int, ...], ...]

RESIDUAL_VEC_DIM = 16

SAFE_IMPORT_MODULES: frozenset[str] = frozenset(
    {
        "bisect",
        "collections",
        "fractions",
        "functools",
        "hashlib",
        "heapq",
        "hmac",
        "itertools",
        "math",
        "operator",
        "statistics",
    }
)

FORBIDDEN_CALL_NAMES: frozenset[str] = frozenset(
    {
        "__import__",
        "breakpoint",
        "compile",
        "delattr",
        "dir",
        "eval",
        "exec",
        "getattr",
        "globals",
        "input",
        "locals",
        "memoryview",
        "open",
        "setattr",
        "type",
        "vars",
    }
)

_MAX_SAFE_RANGE = 4096
_MAX_SAFE_SHIFT = 256
_MAX_SAFE_INT_BITS = 8192


@dataclass(frozen=True)
class SandboxLimits:
    """Hard resource bounds enforced on candidate symbolic / code verification."""

    timeout_s: float = 3.0
    cpu_seconds: int = 2
    memory_mb: int = 512
    max_ast_nodes: int = 450
    max_grid_cells: int = 4096
    max_program_depth: int = 8
    max_exponent: int = 1024


@dataclass(frozen=True)
class VerificationResidual:
    """Structured diagnostic residual emitted when a candidate fails verification."""

    kind: str
    message: str
    example_index: int = 0
    magnitude: float = 1.0
    witness: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "message": self.message,
            "example_index": self.example_index,
            "magnitude": round(float(self.magnitude), 6),
            "witness": dict(self.witness),
        }


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of running one candidate hypothesis through a deterministic verifier."""

    passed: bool
    score: float
    residuals: tuple[VerificationResidual, ...] = ()
    counterexamples: tuple[dict[str, Any], ...] = ()
    residual_vector: tuple[float, ...] = (0.0,) * RESIDUAL_VEC_DIM
    elapsed_ms: float = 0.0
    timed_out: bool = False
    sandbox_violation: bool = False
    output_value: Any = None
    stdout: str = ""
    stderr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "score": round(float(self.score), 6),
            "residuals": [r.to_dict() for r in self.residuals],
            "counterexamples": [dict(c) for c in self.counterexamples],
            "elapsed_ms": round(float(self.elapsed_ms), 4),
            "timed_out": self.timed_out,
            "sandbox_violation": self.sandbox_violation,
        }


@dataclass(frozen=True)
class CandidateHypothesis:
    """One structured symbolic, DSL, formal, or code-patch candidate to verify."""

    hypothesis_id: str
    domain: str
    ops: tuple[str, ...] = ()
    expanded_ops: tuple[str, ...] = ()
    code: str = ""
    patch_map: dict[str, str] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    prior_score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SignedBranchVerdict:
    """Optional Ed25519 DID-signed record for a node's evaluated winning branch."""

    node_id: str
    peer_did: str
    hypothesis_id: str
    passed: bool
    score: float
    signature: str
    verified_signature: bool


@dataclass(frozen=True)
class BranchSearchReport:
    """Aggregated outcome of single- or multi-node parallel branch verification."""

    solved: bool
    winner: CandidateHypothesis | None
    winner_result: VerificationResult | None
    winner_node_id: str
    attempts: int
    pruned_by_residual: int
    nodes_searched: tuple[str, ...]
    per_node_attempts: dict[str, int]
    best_candidate: CandidateHypothesis | None
    best_result: VerificationResult | None
    residuals: tuple[VerificationResidual, ...]
    merged_abstractions: int = 0
    signed_verdicts: tuple[SignedBranchVerdict, ...] = ()
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "solved": self.solved,
            "winner_id": self.winner.hypothesis_id if self.winner else "",
            "winner_ops": list(self.winner.ops) if self.winner else [],
            "winner_node_id": self.winner_node_id,
            "attempts": self.attempts,
            "pruned_by_residual": self.pruned_by_residual,
            "nodes_searched": list(self.nodes_searched),
            "per_node_attempts": dict(self.per_node_attempts),
            "best_score": round(self.best_result.score, 6) if self.best_result else 0.0,
            "merged_abstractions": self.merged_abstractions,
            "signed_verdicts": len(self.signed_verdicts),
            "elapsed_ms": round(self.elapsed_ms, 4),
        }


# ---------------------------------------------------------------------------
# 1. Compositional Symbolic Grid / ARC-style DSL (Pure 2D Integer Grids)
# ---------------------------------------------------------------------------


def normalize_grid(raw: Sequence[Sequence[int]]) -> Grid:
    """Convert any rectangular 2D sequence of ints into an immutable ``Grid``."""
    rows = tuple(tuple(int(cell) for cell in row) for row in raw)
    if not rows or not rows[0]:
        raise ValueError("grid must be non-empty")
    width = len(rows[0])
    if any(len(r) != width for r in rows):
        raise ValueError("grid rows must have uniform width")
    return rows


def grid_shape(g: Grid) -> tuple[int, int]:
    return (len(g), len(g[0]) if g else 0)


def _dominant_nonzero_color(g: Grid) -> int:
    counts: Counter[int] = Counter()
    for row in g:
        for v in row:
            if v != 0:
                counts[v] += 1
    if not counts:
        return 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _op_rot90(g: Grid) -> Grid:
    h, w = grid_shape(g)
    return tuple(tuple(g[h - 1 - r][c] for r in range(h)) for c in range(w))


def _op_rot180(g: Grid) -> Grid:
    return tuple(row[::-1] for row in g[::-1])


def _op_rot270(g: Grid) -> Grid:
    h, w = grid_shape(g)
    return tuple(tuple(g[r][w - 1 - c] for r in range(h)) for c in range(w))


def _op_flip_h(g: Grid) -> Grid:
    return tuple(row[::-1] for row in g)


def _op_flip_v(g: Grid) -> Grid:
    return g[::-1]


def _op_transpose(g: Grid) -> Grid:
    h, w = grid_shape(g)
    return tuple(tuple(g[r][c] for r in range(h)) for c in range(w))


def _op_gravity_down(g: Grid) -> Grid:
    h, w = grid_shape(g)
    cols: list[list[int]] = []
    for c in range(w):
        nz = [g[r][c] for r in range(h) if g[r][c] != 0]
        cols.append([0] * (h - len(nz)) + nz)
    return tuple(tuple(cols[c][r] for c in range(w)) for r in range(h))


def _op_gravity_up(g: Grid) -> Grid:
    h, w = grid_shape(g)
    cols: list[list[int]] = []
    for c in range(w):
        nz = [g[r][c] for r in range(h) if g[r][c] != 0]
        cols.append(nz + [0] * (h - len(nz)))
    return tuple(tuple(cols[c][r] for c in range(w)) for r in range(h))


def _op_gravity_left(g: Grid) -> Grid:
    w = len(g[0])
    out = []
    for row in g:
        nz = [v for v in row if v != 0]
        out.append(tuple(nz + [0] * (w - len(nz))))
    return tuple(out)


def _op_gravity_right(g: Grid) -> Grid:
    w = len(g[0])
    out = []
    for row in g:
        nz = [v for v in row if v != 0]
        out.append(tuple([0] * (w - len(nz)) + nz))
    return tuple(out)


def _op_shift_right(g: Grid) -> Grid:
    return tuple((0, *row[:-1]) for row in g)


def _op_shift_left(g: Grid) -> Grid:
    return tuple((*row[1:], 0) for row in g)


def _op_shift_down(g: Grid) -> Grid:
    w = len(g[0])
    return ((0,) * w, *g[:-1])


def _op_shift_up(g: Grid) -> Grid:
    w = len(g[0])
    return (*g[1:], (0,) * w)


def _op_mirror_h_concat(g: Grid) -> Grid:
    return tuple((*row, *row[::-1]) for row in g)


def _op_mirror_v_concat(g: Grid) -> Grid:
    return (*g, *g[::-1])


def _op_tile_2x2(g: Grid) -> Grid:
    wide = tuple((*row, *row) for row in g)
    return (*wide, *wide)


def _op_crop_nonzero(g: Grid) -> Grid:
    h, w = grid_shape(g)
    r_min, r_max = h, -1
    c_min, c_max = w, -1
    for r in range(h):
        for c in range(w):
            if g[r][c] != 0:
                r_min = min(r_min, r)
                r_max = max(r_max, r)
                c_min = min(c_min, c)
                c_max = max(c_max, c)
    if r_max < r_min:
        return g
    return tuple(tuple(g[r][c] for c in range(c_min, c_max + 1)) for r in range(r_min, r_max + 1))


def _op_outline_nonzero(g: Grid) -> Grid:
    h, w = grid_shape(g)
    out: list[tuple[int, ...]] = []
    for r in range(h):
        row_out: list[int] = []
        for c in range(w):
            v = g[r][c]
            if v == 0:
                row_out.append(0)
                continue
            on_edge = (
                r == 0
                or r == h - 1
                or c == 0
                or c == w - 1
                or g[r - 1][c] == 0
                or g[r + 1][c] == 0
                or g[r][c - 1] == 0
                or g[r][c + 1] == 0
            )
            row_out.append(v if on_edge else 0)
        out.append(tuple(row_out))
    return tuple(out)


def _op_fill_enclosed(g: Grid) -> Grid:
    h, w = grid_shape(g)
    visited = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for r in range(h):
        for c in (0, w - 1):
            if g[r][c] == 0 and not visited[r][c]:
                visited[r][c] = True
                q.append((r, c))
    for c in range(w):
        for r in (0, h - 1):
            if g[r][c] == 0 and not visited[r][c]:
                visited[r][c] = True
                q.append((r, c))
    while q:
        cr, cc = q.popleft()
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = cr + dr, cc + dc
            if 0 <= nr < h and 0 <= nc < w and not visited[nr][nc] and g[nr][nc] == 0:
                visited[nr][nc] = True
                q.append((nr, nc))
    fill_color = _dominant_nonzero_color(g)
    return tuple(
        tuple(fill_color if (g[r][c] == 0 and not visited[r][c]) else g[r][c] for c in range(w))
        for r in range(h)
    )


def _op_keep_largest_cc(g: Grid) -> Grid:
    h, w = grid_shape(g)
    seen = [[False] * w for _ in range(h)]
    best_cells: list[tuple[int, int]] = []
    for r in range(h):
        for c in range(w):
            if g[r][c] == 0 or seen[r][c]:
                continue
            comp: list[tuple[int, int]] = []
            q: deque[tuple[int, int]] = deque([(r, c)])
            seen[r][c] = True
            while q:
                cr, cc = q.popleft()
                comp.append((cr, cc))
                for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nr, nc = cr + dr, cc + dc
                    if 0 <= nr < h and 0 <= nc < w and not seen[nr][nc] and g[nr][nc] != 0:
                        seen[nr][nc] = True
                        q.append((nr, nc))
            if len(comp) > len(best_cells):
                best_cells = comp
    keep = set(best_cells)
    return tuple(tuple(g[r][c] if (r, c) in keep else 0 for c in range(w)) for r in range(h))


def _op_swap_min_max_color(g: Grid) -> Grid:
    counts: Counter[int] = Counter()
    for row in g:
        for v in row:
            if v != 0:
                counts[v] += 1
    if len(counts) < 2:
        return g
    ordered = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]))
    c_min = ordered[0][0]
    c_max = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    if c_min == c_max:
        return g
    return tuple(
        tuple(c_max if v == c_min else (c_min if v == c_max else v) for v in row)
        for row in g
    )


def _op_recolor_plus1(g: Grid) -> Grid:
    return tuple(tuple(((v % 9) + 1) if v != 0 else 0 for v in row) for row in g)


def _op_invert_binary(g: Grid) -> Grid:
    return tuple(tuple(1 if v == 0 else 0 for v in row) for row in g)


def _op_overlay_flip_h(g: Grid) -> Grid:
    w = len(g[0])
    return tuple(tuple(row[c] if row[c] != 0 else row[w - 1 - c] for c in range(w)) for row in g)


def _op_overlay_flip_v(g: Grid) -> Grid:
    h, w = grid_shape(g)
    return tuple(
        tuple(g[r][c] if g[r][c] != 0 else g[h - 1 - r][c] for c in range(w))
        for r in range(h)
    )


def _op_border_frame(g: Grid) -> Grid:
    h, w = grid_shape(g)
    fc = _dominant_nonzero_color(g)
    return tuple(
        tuple(fc if (r == 0 or r == h - 1 or c == 0 or c == w - 1) else g[r][c] for c in range(w))
        for r in range(h)
    )


def _op_upsample_2x(g: Grid) -> Grid:
    out: list[tuple[int, ...]] = []
    for row in g:
        doubled = tuple(v for v in row for _ in range(2))
        out.append(doubled)
        out.append(doubled)
    return tuple(out)


def _op_downsample_2x(g: Grid) -> Grid:
    h, w = grid_shape(g)
    if h < 2 or w < 2:
        return g
    return tuple(tuple(g[r][c] for c in range(0, w, 2)) for r in range(0, h, 2))


GRID_PRIMITIVES: dict[str, Callable[[Grid], Grid]] = {
    "rot90": _op_rot90,
    "rot180": _op_rot180,
    "rot270": _op_rot270,
    "flip_h": _op_flip_h,
    "flip_v": _op_flip_v,
    "transpose": _op_transpose,
    "gravity_down": _op_gravity_down,
    "gravity_up": _op_gravity_up,
    "gravity_left": _op_gravity_left,
    "gravity_right": _op_gravity_right,
    "shift_right": _op_shift_right,
    "shift_left": _op_shift_left,
    "shift_down": _op_shift_down,
    "shift_up": _op_shift_up,
    "mirror_h_concat": _op_mirror_h_concat,
    "mirror_v_concat": _op_mirror_v_concat,
    "tile_2x2": _op_tile_2x2,
    "crop_nonzero": _op_crop_nonzero,
    "outline_nonzero": _op_outline_nonzero,
    "fill_enclosed": _op_fill_enclosed,
    "keep_largest_cc": _op_keep_largest_cc,
    "swap_min_max_color": _op_swap_min_max_color,
    "recolor_plus1": _op_recolor_plus1,
    "invert_binary": _op_invert_binary,
    "overlay_flip_h": _op_overlay_flip_h,
    "overlay_flip_v": _op_overlay_flip_v,
    "border_frame": _op_border_frame,
    "upsample_2x": _op_upsample_2x,
    "downsample_2x": _op_downsample_2x,
}

# Exact algebraic properties used for lossless redundancy & residual-guided pruning
GRID_STRICT_SHAPE_PRESERVING: frozenset[str] = frozenset(
    {
        "rot180",
        "flip_h",
        "flip_v",
        "gravity_down",
        "gravity_up",
        "gravity_left",
        "gravity_right",
        "shift_right",
        "shift_left",
        "shift_down",
        "shift_up",
        "outline_nonzero",
        "fill_enclosed",
        "keep_largest_cc",
        "swap_min_max_color",
        "recolor_plus1",
        "invert_binary",
        "overlay_flip_h",
        "overlay_flip_v",
        "border_frame",
    }
)
GRID_AREA_PRESERVING: frozenset[str] = GRID_STRICT_SHAPE_PRESERVING | frozenset({"rot90", "rot270", "transpose"})
GRID_NONZERO_COLORSET_PRESERVING: frozenset[str] = frozenset(
    {
        "rot90",
        "rot180",
        "rot270",
        "flip_h",
        "flip_v",
        "transpose",
        "gravity_down",
        "gravity_up",
        "gravity_left",
        "gravity_right",
        "mirror_h_concat",
        "mirror_v_concat",
        "tile_2x2",
        "crop_nonzero",
        "fill_enclosed",
        "swap_min_max_color",
        "overlay_flip_h",
        "overlay_flip_v",
        "upsample_2x",
    }
)
GRID_NONZERO_COUNT_PRESERVING: frozenset[str] = frozenset(
    {
        "rot90",
        "rot180",
        "rot270",
        "flip_h",
        "flip_v",
        "transpose",
        "gravity_down",
        "gravity_up",
        "gravity_left",
        "gravity_right",
        "crop_nonzero",
        "swap_min_max_color",
        "recolor_plus1",
    }
)
GRID_IDEMPOTENT_OPS: frozenset[str] = frozenset(
    {
        "gravity_down",
        "gravity_up",
        "gravity_left",
        "gravity_right",
        "crop_nonzero",
        "fill_enclosed",
        "keep_largest_cc",
        "overlay_flip_h",
        "overlay_flip_v",
        "border_frame",
        "outline_nonzero",
    }
)
GRID_CANCEL_PAIRS: frozenset[tuple[str, str]] = frozenset(
    {
        ("flip_h", "flip_h"),
        ("flip_v", "flip_v"),
        ("transpose", "transpose"),
        ("rot180", "rot180"),
        ("rot90", "rot270"),
        ("rot270", "rot90"),
        ("swap_min_max_color", "swap_min_max_color"),
    }
)


def expand_grid_ops(ops: Sequence[str], library: Any = None) -> tuple[str, ...]:
    """Expand any DreamCoder ``abs_*`` macros inside ``ops`` to base grid primitives."""
    if library is not None and hasattr(library, "expand_ops"):
        return tuple(library.expand_ops(tuple(ops)))
    return tuple(str(o) for o in ops)


def execute_grid_program(
    grid: Sequence[Sequence[int]],
    ops: Sequence[str],
    *,
    library: Any = None,
    limits: SandboxLimits | None = None,
) -> Grid:
    """Execute a symbolic grid program under strict cell-count & depth bounds."""
    lim = limits or SandboxLimits()
    cur = normalize_grid(grid)
    expanded = expand_grid_ops(ops, library=library)
    if len(expanded) > max(lim.max_program_depth * 2, 16):
        raise ValueError(f"grid program length {len(expanded)} exceeds bound")
    for op_name in expanded:
        fn = GRID_PRIMITIVES.get(op_name)
        if fn is None:
            raise ValueError(f"unknown grid primitive: {op_name}")
        cur = fn(cur)
        h, w = grid_shape(cur)
        if h * w > lim.max_grid_cells:
            raise ValueError(f"grid area {h * w} exceeds sandbox limit {lim.max_grid_cells}")
    return cur


def _nonzero_colors(g: Grid) -> set[int]:
    return {v for row in g for v in row if v != 0}


def _nonzero_count(g: Grid) -> int:
    return sum(1 for row in g for v in row if v != 0)


def _nonzero_bbox(g: Grid) -> tuple[int, int, int, int]:
    h, w = grid_shape(g)
    r0, r1, c0, c1 = h, -1, w, -1
    for r in range(h):
        for c in range(w):
            if g[r][c] != 0:
                r0 = min(r0, r)
                r1 = max(r1, r)
                c0 = min(c0, c)
                c1 = max(c1, c)
    if r1 < r0:
        return (0, 0, 0, 0)
    return (r0, c0, r1 - r0 + 1, c1 - c0 + 1)


def verify_grid_hypothesis(
    ops: Sequence[str],
    examples: Sequence[tuple[Sequence[Sequence[int]], Sequence[Sequence[int]]]],
    *,
    library: Any = None,
    limits: SandboxLimits | None = None,
) -> VerificationResult:
    """Deterministically execute ``ops`` on all ``(inp, exp)`` grid examples and return residuals."""
    t0 = time.perf_counter()
    if not examples:
        return VerificationResult(False, 0.0, (VerificationResidual("runtime_error", "no grid examples"),))

    residuals: list[VerificationResidual] = []
    counterexamples: list[dict[str, Any]] = []
    scores: list[float] = []
    vec = [0.0] * RESIDUAL_VEC_DIM
    last_out: Grid | None = None

    for idx, (raw_in, raw_exp) in enumerate(examples):
        exp = normalize_grid(raw_exp)
        try:
            got = execute_grid_program(raw_in, ops, library=library, limits=limits)
        except Exception as exc:  # noqa: BLE001
            residuals.append(
                VerificationResidual(
                    kind="runtime_error",
                    message=str(exc),
                    example_index=idx,
                    magnitude=1.0,
                )
            )
            counterexamples.append({"example_index": idx, "error": str(exc)})
            vec[15] = 1.0
            scores.append(0.0)
            continue

        last_out = got
        gh, gw = grid_shape(got)
        eh, ew = grid_shape(exp)
        gc = _nonzero_colors(got)
        ec = _nonzero_colors(exp)
        gnz = _nonzero_count(got)
        enz = _nonzero_count(exp)

        dh = (eh - gh) / float(max(1, eh, gh))
        dw = (ew - gw) / float(max(1, ew, gw))
        vec[0] += dh
        vec[1] += dw
        vec[2] += 1.0 if (gh == ew and gw == eh and gh != eh) else 0.0
        vec[3] += abs(enz - gnz) / float(max(1, eh * ew))
        missing_colors = sorted(ec - gc)
        extra_colors = sorted(gc - ec)
        color_sym_diff = len(missing_colors) + len(extra_colors)
        vec[4] += color_sym_diff / float(max(1, len(ec | gc)))

        if (gh, gw) != (eh, ew):
            shape_sim = 0.5 * (min(gh, eh) / max(gh, eh) + min(gw, ew) / max(gw, ew))
            color_sim = len(gc & ec) / float(max(1, len(gc | ec)))
            ex_score = 0.35 * shape_sim + 0.15 * color_sim
            scores.append(ex_score)
            mag = 1.0 - ex_score
            residuals.append(
                VerificationResidual(
                    kind="shape_mismatch",
                    message=f"ex[{idx}] got shape {(gh, gw)}, expected {(eh, ew)}",
                    example_index=idx,
                    magnitude=mag,
                    witness={"got_shape": [gh, gw], "exp_shape": [eh, ew]},
                )
            )
            counterexamples.append({"example_index": idx, "got_shape": [gh, gw], "exp_shape": [eh, ew]})
            vec[5] += 1.0
            continue

        total_cells = eh * ew
        mismatches = 0
        mask_mismatches = 0
        first_diff: tuple[int, int, int, int] | None = None
        for r in range(eh):
            for c in range(ew):
                if got[r][c] != exp[r][c]:
                    mismatches += 1
                    if (got[r][c] == 0) != (exp[r][c] == 0):
                        mask_mismatches += 1
                    if first_diff is None:
                        first_diff = (r, c, got[r][c], exp[r][c])

        if mismatches == 0:
            scores.append(1.0)
            continue

        cell_acc = 1.0 - (mismatches / float(total_cells))
        mask_acc = 1.0 - (mask_mismatches / float(total_cells))
        gb = _nonzero_bbox(got)
        eb = _nonzero_bbox(exp)
        vec[6] += mismatches / float(total_cells)
        vec[7] += mask_mismatches / float(total_cells)
        vec[8] += (eb[0] - gb[0]) / float(max(1, eh))
        vec[9] += (eb[1] - gb[1]) / float(max(1, ew))
        vec[10] += (eb[2] - gb[2]) / float(max(1, eh))
        vec[11] += (eb[3] - gb[3]) / float(max(1, ew))
        # Check orientation symmetries between got and exp to guide HRM residual vector
        if _op_flip_h(got) == exp:
            vec[12] += 1.0
        if _op_flip_v(got) == exp:
            vec[13] += 1.0
        if _op_rot90(got) == exp or _op_rot270(got) == exp:
            vec[14] += 1.0

        ex_score = min(0.99, 0.72 * cell_acc + 0.18 * mask_acc + 0.10 * (1.0 if color_sym_diff == 0 else 0.0))
        scores.append(ex_score)
        kind = "color_mismatch" if (mask_mismatches == 0 and color_sym_diff > 0) else "cell_mismatch"
        w_dict: dict[str, Any] = {
            "mismatches": mismatches,
            "mask_mismatches": mask_mismatches,
            "missing_colors": missing_colors,
            "extra_colors": extra_colors,
        }
        if first_diff is not None:
            w_dict["first_diff"] = {
                "r": first_diff[0],
                "c": first_diff[1],
                "got": first_diff[2],
                "exp": first_diff[3],
            }
        residuals.append(
            VerificationResidual(
                kind=kind,
                message=f"ex[{idx}] {mismatches}/{total_cells} cells differ (mask={mask_mismatches})",
                example_index=idx,
                magnitude=mismatches / float(total_cells),
                witness=w_dict,
            )
        )
        counterexamples.append({"example_index": idx, **w_dict})

    n = float(len(examples))
    norm_vec = tuple(round(max(-1.0, min(1.0, v / n)), 5) for v in vec)
    passed = len(residuals) == 0 and len(scores) == len(examples)
    mean_score = 1.0 if passed else (sum(scores) / n)
    return VerificationResult(
        passed=passed,
        score=round(mean_score, 6),
        residuals=tuple(residuals),
        counterexamples=tuple(counterexamples),
        residual_vector=norm_vec,
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        output_value=last_out,
    )


# ---------------------------------------------------------------------------
# 2. Strict AST Safety Gate + Resource-Bounded Python & pytest Sandbox
# ---------------------------------------------------------------------------


def check_ast_safety(code: str, *, limits: SandboxLimits | None = None) -> tuple[bool, str]:
    """Fail-closed static AST gate blocking unsafe imports, dunders, and resource bombs."""
    lim = limits or SandboxLimits()
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"syntax error: {exc.msg} (line {exc.lineno})"

    count = 0
    for node in ast.walk(tree):
        count += 1
        if count > lim.max_ast_nodes:
            return False, f"AST node count exceeds limit ({lim.max_ast_nodes})"
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in SAFE_IMPORT_MODULES:
                    return False, f"blocked import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".", 1)[0]
            if node.level != 0 or mod not in SAFE_IMPORT_MODULES:
                return False, f"blocked from-import: {node.module}"
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                return False, f"blocked dunder attribute: {node.attr}"
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") and node.id.endswith("__"):
                return False, f"blocked dunder name: {node.id}"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALL_NAMES:
                return False, f"blocked builtin call: {node.func.id}"
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            if isinstance(node.right, ast.Constant) and isinstance(node.right.value, (int, float)):
                if abs(node.right.value) > lim.max_exponent:
                    return False, f"exponent exceeds limit ({lim.max_exponent})"
    return True, "ok"


_SANDBOX_CHILD_SCRIPT = r"""
import builtins, json, sys

payload = json.loads(sys.stdin.read())
cpu_s = int(payload.get("cpu_seconds", 2))
mem_mb = int(payload.get("memory_mb", 512))
allowed = set(payload.get("allowed_modules", []))

try:
    import resource
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
    except (ValueError, OSError):
        pass
    try:
        cap = max(mem_mb, 256) * 1024 * 1024
        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard == resource.RLIM_INFINITY or cap <= hard:
            resource.setrlimit(resource.RLIMIT_AS, (cap, hard))
    except (ValueError, OSError):
        pass
except ImportError:
    pass

try:
    import socket
    def _deny_net(*_a, **_kw):
        raise PermissionError("network disabled in sandbox")
    socket.socket = _deny_net
    socket.create_connection = _deny_net
    socket.getaddrinfo = _deny_net
except Exception:
    pass

_real_import = builtins.__import__
def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".", 1)[0]
    if level != 0 or root not in allowed:
        raise ImportError(f"blocked import: {name}")
    return _real_import(name, globals, locals, fromlist, level)

_safe_builtins = {
    k: getattr(builtins, k)
    for k in (
        "abs", "all", "any", "bool", "bytearray", "bytes", "chr", "dict", "divmod",
        "enumerate", "filter", "float", "frozenset", "hex", "int", "isinstance",
        "len", "list", "map", "max", "min", "ord", "pow", "range", "repr",
        "reversed", "round", "set", "slice", "sorted", "str", "sum", "tuple", "zip",
        "AssertionError", "Exception", "IndexError", "KeyError", "TypeError",
        "ValueError", "ZeroDivisionError",
    )
}
_safe_builtins["__import__"] = _safe_import

env = {"__builtins__": _safe_builtins}
failures = []
try:
    exec(compile(payload["code"], "<candidate>", "exec"), env, env)
except Exception as exc:
    print(json.dumps({"ok": False, "passed": 0, "total": max(1, len(payload["assertions"])),
                      "failures": [{"index": -1, "expr": "<code>", "error": f"{type(exc).__name__}: {exc}"}]}))
    sys.exit(0)

assertions = payload["assertions"]
passed_cnt = 0
for idx, expr in enumerate(assertions):
    try:
        exec(compile(expr, f"<assert_{idx}>", "exec"), env, env)
        passed_cnt += 1
    except Exception as exc:
        failures.append({"index": idx, "expr": expr, "error": f"{type(exc).__name__}: {exc}"})

print(json.dumps({"ok": len(failures) == 0, "passed": passed_cnt, "total": len(assertions), "failures": failures}))
"""


def run_sandboxed_python_assertions(
    code: str,
    assertions: Sequence[str],
    *,
    limits: SandboxLimits | None = None,
) -> VerificationResult:
    """Execute candidate Python code against assertions in a resource-bounded offline child process."""
    t0 = time.perf_counter()
    lim = limits or SandboxLimits()

    ok_code, reason = check_ast_safety(code, limits=lim)
    if not ok_code:
        res = VerificationResidual("sandbox_violation", reason, example_index=-1, magnitude=1.0)
        return VerificationResult(
            passed=False,
            score=0.0,
            residuals=(res,),
            sandbox_violation=True,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )
    for idx, expr in enumerate(assertions):
        ok_a, a_reason = check_ast_safety(expr, limits=lim)
        if not ok_a:
            res = VerificationResidual("sandbox_violation", f"assertion[{idx}]: {a_reason}", example_index=idx)
            return VerificationResult(
                passed=False,
                score=0.0,
                residuals=(res,),
                sandbox_violation=True,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            )

    payload = json.dumps(
        {
            "code": code,
            "assertions": list(assertions),
            "cpu_seconds": lim.cpu_seconds,
            "memory_mb": lim.memory_mb,
            "allowed_modules": sorted(SAFE_IMPORT_MODULES),
        }
    )
    clean_env = {"PATH": os.environ.get("PATH", ""), "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _SANDBOX_CHILD_SCRIPT],
            input=payload,
            text=True,
            capture_output=True,
            timeout=lim.timeout_s,
            env=clean_env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        res = VerificationResidual("timeout", f"candidate timed out after {lim.timeout_s:.2f}s", magnitude=1.0)
        return VerificationResult(
            passed=False,
            score=0.0,
            residuals=(res,),
            timed_out=True,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )

    out_line = ""
    for line in reversed(proc.stdout.splitlines()):
        st = line.strip()
        if st.startswith("{") and st.endswith("}"):
            out_line = st
            break
    if not out_line:
        err_msg = (proc.stderr or proc.stdout or f"child exit {proc.returncode}").strip()[:300]
        is_mem_or_cpu = proc.returncode in (-9, -24, 137, 152) or "MemoryError" in err_msg
        kind = "timeout" if proc.returncode in (-24, 152) else ("sandbox_violation" if is_mem_or_cpu else "runtime_error")
        return VerificationResult(
            passed=False,
            score=0.0,
            residuals=(VerificationResidual(kind, err_msg, magnitude=1.0),),
            timed_out=(kind == "timeout"),
            sandbox_violation=(kind == "sandbox_violation"),
            stdout=proc.stdout[:400],
            stderr=proc.stderr[:400],
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )

    data = json.loads(out_line)
    failures = data.get("failures") or []
    passed_cnt = int(data.get("passed", 0))
    total_cnt = max(1, int(data.get("total", len(assertions) or 1)))
    residuals = tuple(
        VerificationResidual(
            kind="sandbox_violation" if "blocked import" in str(f.get("error", "")) or "network disabled" in str(f.get("error", "")) else "assertion_failure",
            message=str(f.get("error", "assertion failed"))[:240],
            example_index=int(f.get("index", 0)),
            magnitude=1.0 / total_cnt,
            witness={"expr": str(f.get("expr", ""))[:180], "error": str(f.get("error", ""))[:200]},
        )
        for f in failures
    )
    has_violation = any(r.kind == "sandbox_violation" for r in residuals)
    score = 1.0 if bool(data.get("ok")) else (passed_cnt / float(total_cnt))
    vec = [0.0] * RESIDUAL_VEC_DIM
    vec[0] = round(1.0 - score, 5)
    vec[1] = 1.0 if has_violation else 0.0
    vec[2] = min(1.0, len(failures) / float(total_cnt))
    return VerificationResult(
        passed=bool(data.get("ok")),
        score=round(score, 6),
        residuals=residuals,
        counterexamples=tuple(r.witness for r in residuals),
        residual_vector=tuple(vec),
        sandbox_violation=has_violation,
        stdout=proc.stdout[:400],
        stderr=proc.stderr[:400],
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
    )


def _is_safe_rel_path(rel_path: str) -> bool:
    if not rel_path or rel_path.startswith("/") or rel_path.startswith("\\"):
        return False
    p = Path(rel_path)
    if p.is_absolute():
        return False
    return ".." not in p.parts


def _parse_pytest_summary_counts(output: str) -> tuple[int, int]:
    """Extract ``(passed, failed_or_error)`` from pytest output using pure string parsing (zero regex)."""
    passed = 0
    failed = 0
    for raw_line in reversed(output.splitlines()):
        line = raw_line.strip().strip("=").strip()
        if not line:
            continue
        if "passed" in line or "failed" in line or "error" in line:
            tokens = line.replace(",", " ").split()
            for i in range(len(tokens) - 1):
                if tokens[i].isdigit():
                    num = int(tokens[i])
                    label = tokens[i + 1].lower()
                    if label == "passed":
                        passed += num
                    elif label in ("failed", "error", "errors"):
                        failed += num
            if passed > 0 or failed > 0:
                return passed, failed
    return passed, failed


def _parse_pytest_failures(output: str) -> list[dict[str, Any]]:
    """Extract failing test nodeids, file:line frames, and assertion lines without regex."""
    items: list[dict[str, Any]] = []
    seen_tests: set[str] = set()
    lines = output.splitlines()
    trace_frames: list[dict[str, Any]] = []
    assert_lines: list[str] = []

    for line in lines:
        st = line.strip()
        if st.startswith("FAILED "):
            body = st[7:].strip()
            nodeid = body.split(" - ", 1)[0].strip()
            reason = body.split(" - ", 1)[1].strip() if " - " in body else ""
            if nodeid and nodeid not in seen_tests:
                seen_tests.add(nodeid)
                items.append({"test": nodeid, "reason": reason[:200]})
        elif st.startswith("ERROR "):
            body = st[6:].strip()
            nodeid = body.split(" - ", 1)[0].strip()
            if nodeid and nodeid not in seen_tests:
                seen_tests.add(nodeid)
                items.append({"test": nodeid, "reason": "collection/runtime error"})
        elif line.startswith("E       ") or line.startswith("E   "):
            msg = line[1:].strip()
            if msg:
                assert_lines.append(msg[:200])
        elif ".py:" in st and ": in " in st:
            head, _, func_part = st.partition(": in ")
            fpath, _, lnum_s = head.rpartition(":")
            if fpath.endswith(".py") and lnum_s.isdigit():
                trace_frames.append({"file": fpath.strip(), "line": int(lnum_s), "func": func_part.strip()})

    if not items and (assert_lines or trace_frames):
        items.append({"test": "<pytest>", "reason": assert_lines[0] if assert_lines else "failure"})
    for idx, item in enumerate(items):
        if idx < len(assert_lines) and not item.get("reason"):
            item["reason"] = assert_lines[idx]
        item["frames"] = trace_frames[:12]
        item["assertions"] = assert_lines[:8]
    return items


_PYTEST_GUARD_SITECUSTOMIZE = """
import os
try:
    import resource
    cpu_s = int(os.environ.get("SD_SANDBOX_CPU", "4"))
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
    except (ValueError, OSError):
        pass
except ImportError:
    pass
try:
    import socket
    _OrigSocket = socket.socket
    class _BlockedSocket(_OrigSocket):
        def __init__(self, *_a, **_kw):
            raise PermissionError("outbound network disabled in SecDogie verifier sandbox")
    def _blocked_net(*_a, **_kw):
        raise PermissionError("outbound network disabled in SecDogie verifier sandbox")
    socket.socket = _BlockedSocket
    socket.create_connection = _blocked_net
    socket.getaddrinfo = _blocked_net
except Exception:
    pass
"""


def run_sandboxed_pytest(
    repo_dir: str | Path,
    patch_map: Mapping[str, str],
    test_paths: Sequence[str] = (),
    *,
    limits: SandboxLimits | None = None,
) -> VerificationResult:
    """Copy a multi-file Python repository to a temp dir, apply ``patch_map``, and run real ``pytest``."""
    t0 = time.perf_counter()
    lim = limits or SandboxLimits(timeout_s=6.0, cpu_seconds=4)
    src = Path(repo_dir).resolve()
    if not src.is_dir():
        return VerificationResult(
            passed=False,
            score=0.0,
            residuals=(VerificationResidual("runtime_error", f"repo_dir not found: {src}"),),
        )

    for rel, content in patch_map.items():
        if not _is_safe_rel_path(rel):
            return VerificationResult(
                passed=False,
                score=0.0,
                residuals=(VerificationResidual("sandbox_violation", f"unsafe patch path: {rel}"),),
                sandbox_violation=True,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            )
        if rel.endswith(".py"):
            try:
                ast.parse(content)
            except SyntaxError as exc:
                return VerificationResult(
                    passed=False,
                    score=0.0,
                    residuals=(VerificationResidual("runtime_error", f"{rel}:{exc.lineno}: {exc.msg}"),),
                    elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
                )

    for tp in test_paths:
        if not _is_safe_rel_path(tp):
            return VerificationResult(
                passed=False,
                score=0.0,
                residuals=(VerificationResidual("sandbox_violation", f"unsafe test path: {tp}"),),
                sandbox_violation=True,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            )

    with tempfile.TemporaryDirectory(prefix="sd_pytest_sbx_") as tmp_root:
        work_repo = Path(tmp_root) / "repo"
        guard_dir = Path(tmp_root) / "guard"
        guard_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            src,
            work_repo,
            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git", "*.pyc"),
        )
        for rel, content in patch_map.items():
            target = (work_repo / rel).resolve()
            if not str(target).startswith(str(work_repo.resolve())):
                return VerificationResult(
                    passed=False,
                    score=0.0,
                    residuals=(VerificationResidual("sandbox_violation", f"path escape: {rel}"),),
                    sandbox_violation=True,
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        (guard_dir / "sitecustomize.py").write_text(_PYTEST_GUARD_SITECUSTOMIZE, encoding="utf-8")

        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "--no-header",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
            *list(test_paths),
        ]
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONPATH": f"{guard_dir}{os.pathsep}{work_repo}",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "SD_SANDBOX_CPU": str(max(1, int(lim.cpu_seconds))),
        }
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(work_repo),
                env=env,
                text=True,
                capture_output=True,
                timeout=lim.timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return VerificationResult(
                passed=False,
                score=0.0,
                residuals=(VerificationResidual("timeout", f"pytest timed out after {lim.timeout_s:.2f}s"),),
                timed_out=True,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            )

    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    passed_cnt, failed_cnt = _parse_pytest_summary_counts(combined)
    ok = proc.returncode == 0 and failed_cnt == 0 and passed_cnt > 0
    total = max(1, passed_cnt + failed_cnt)
    score = 1.0 if ok else (passed_cnt / float(total))
    fail_items = [] if ok else _parse_pytest_failures(combined)
    if not ok and not fail_items:
        fail_items = [{"test": "<pytest>", "reason": combined.strip()[-220:] or f"exit {proc.returncode}"}]

    residuals = tuple(
        VerificationResidual(
            kind="test_failure",
            message=f"{it['test']}: {it.get('reason', '')}".strip(": "),
            example_index=idx,
            magnitude=1.0 / float(max(1, len(fail_items))),
            witness=it,
        )
        for idx, it in enumerate(fail_items)
    )
    vec = [0.0] * RESIDUAL_VEC_DIM
    vec[0] = round(1.0 - score, 5)
    vec[1] = min(1.0, failed_cnt / float(total))
    vec[2] = min(1.0, len(patch_map) / 4.0)
    return VerificationResult(
        passed=ok,
        score=round(score, 6),
        residuals=residuals,
        counterexamples=tuple(fail_items),
        residual_vector=tuple(vec),
        stdout=(proc.stdout or "")[:1200],
        stderr=(proc.stderr or "")[:600],
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
    )


# ---------------------------------------------------------------------------
# 3. Formal Math / Cryptography / Protocol Invariant Evaluator (Pure AST)
# ---------------------------------------------------------------------------


def _safe_is_prime(n: int) -> bool:
    k = int(n)
    if k < 2:
        return False
    if k in (2, 3):
        return True
    if k % 2 == 0 or k % 3 == 0:
        return False
    d = 5
    while d * d <= k:
        if k % d == 0 or k % (d + 2) == 0:
            return False
        d += 6
    return True


def _safe_modinv(a: int, m: int) -> int:
    return pow(int(a), -1, int(m))


def _safe_crc16(data: bytes | str) -> int:
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    return int(crc16_ccitt(raw))


def _safe_blake2b_hex(data: bytes | str, digest_size: int = 16) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    ds = max(1, min(64, int(digest_size)))
    return hashlib.blake2b(raw, digest_size=ds).hexdigest()


def _safe_hmac_sha256_hex(key: bytes | str, msg: bytes | str) -> str:
    kb = key.encode("utf-8") if isinstance(key, str) else bytes(key)
    mb = msg.encode("utf-8") if isinstance(msg, str) else bytes(msg)
    return hmac.new(kb, mb, hashlib.sha256).hexdigest()


def _safe_merkle_pair(a: str, b: str) -> str:
    lo, hi = (str(a), str(b)) if str(a) <= str(b) else (str(b), str(a))
    return hashlib.blake2b(f"{lo}|{hi}".encode(), digest_size=16, person=b"sd-mrkl1").hexdigest()


def _safe_hlc_lt(a: Sequence[int], b: Sequence[int]) -> bool:
    return tuple(int(x) for x in a) < tuple(int(x) for x in b)


def _safe_pow(base: Any, exp: Any, mod: Any = None) -> Any:
    if mod is not None:
        return pow(int(base), int(exp), int(mod))
    if isinstance(exp, (int, float)) and abs(exp) > 1024:
        raise ValueError("exponent exceeds safe bound")
    res = pow(base, exp)
    if isinstance(res, int) and res.bit_length() > _MAX_SAFE_INT_BITS:
        raise ValueError("integer magnitude exceeds safe bound")
    return res


def _safe_range(*args: int) -> range:
    r = range(*(int(a) for a in args))
    if len(r) > _MAX_SAFE_RANGE:
        raise ValueError(f"range length {len(r)} exceeds safe bound {_MAX_SAFE_RANGE}")
    return r


def _safe_bit_count(n: int) -> int:
    return int(n).bit_count()


def _safe_xor_hex(a: str, b: str) -> str:
    ba = bytes.fromhex(str(a))
    bb = bytes.fromhex(str(b))
    if len(ba) != len(bb):
        raise ValueError("xor_hex requires equal-length hex strings")
    return bytes(x ^ y for x, y in zip(ba, bb, strict=True)).hex()


SAFE_FORMAL_FUNCS: dict[str, Callable[..., Any]] = {
    "abs": abs,
    "all": all,
    "any": any,
    "bit_count": _safe_bit_count,
    "blake2b_hex": _safe_blake2b_hex,
    "bool": bool,
    "crc16": _safe_crc16,
    "divmod": divmod,
    "gcd": math.gcd,
    "hlc_lt": _safe_hlc_lt,
    "hmac_sha256_hex": _safe_hmac_sha256_hex,
    "int": int,
    "is_prime": _safe_is_prime,
    "isqrt": math.isqrt,
    "lcm": math.lcm,
    "len": len,
    "max": max,
    "merkle_pair": _safe_merkle_pair,
    "min": min,
    "modinv": _safe_modinv,
    "pow": _safe_pow,
    "range": _safe_range,
    "round": round,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "xor_hex": _safe_xor_hex,
}


def _check_int_size(val: Any) -> Any:
    if isinstance(val, int) and not isinstance(val, bool) and val.bit_length() > _MAX_SAFE_INT_BITS:
        raise ValueError("integer result exceeds safe bit-length bound")
    return val


def _eval_ast_node(node: ast.AST, env: Mapping[str, Any], lim: SandboxLimits, steps: list[int]) -> Any:
    steps[0] += 1
    if steps[0] > max(lim.max_ast_nodes * 16, 4096):
        raise ValueError("expression evaluation step budget exceeded")

    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, env, lim, steps)
    if isinstance(node, ast.Constant):
        return _check_int_size(node.value)
    if isinstance(node, ast.FormattedValue):
        val = _eval_ast_node(node.value, env, lim, steps)
        s = str(val)
        if len(s) > 4096:
            raise ValueError("formatted string value exceeds safe length bound")
        return s
    if isinstance(node, ast.JoinedStr):
        parts = [str(_eval_ast_node(v, env, lim, steps)) for v in node.values]
        joined = "".join(parts)
        if len(joined) > 4096:
            raise ValueError("joined string exceeds safe length bound")
        return joined
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in SAFE_FORMAL_FUNCS:
            return SAFE_FORMAL_FUNCS[node.id]
        raise NameError(f"unknown symbol: {node.id}")
    if isinstance(node, ast.Tuple):
        return tuple(_eval_ast_node(e, env, lim, steps) for e in node.elts)
    if isinstance(node, ast.List):
        return [_eval_ast_node(e, env, lim, steps) for e in node.elts]
    if isinstance(node, ast.Set):
        return {_eval_ast_node(e, env, lim, steps) for e in node.elts}
    if isinstance(node, ast.Dict):
        return {
            _eval_ast_node(k, env, lim, steps): _eval_ast_node(v, env, lim, steps)
            for k, v in zip(node.keys, node.values, strict=True)
            if k is not None
        }
    if isinstance(node, ast.UnaryOp):
        v = _eval_ast_node(node.operand, env, lim, steps)
        if isinstance(node.op, ast.UAdd):
            return +v
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.Not):
            return not v
        if isinstance(node.op, ast.Invert):
            return ~v
        raise ValueError(f"unsupported unary op: {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left, env, lim, steps)
        right = _eval_ast_node(node.right, env, lim, steps)
        op = node.op
        if isinstance(op, ast.Add):
            return _check_int_size(left + right)
        if isinstance(op, ast.Sub):
            return _check_int_size(left - right)
        if isinstance(op, ast.Mult):
            return _check_int_size(left * right)
        if isinstance(op, ast.Div):
            return left / right
        if isinstance(op, ast.FloorDiv):
            return _check_int_size(left // right)
        if isinstance(op, ast.Mod):
            return _check_int_size(left % right)
        if isinstance(op, ast.Pow):
            if isinstance(right, (int, float)) and abs(right) > lim.max_exponent:
                raise ValueError(f"exponent {right} exceeds limit {lim.max_exponent}")
            return _check_int_size(left**right)
        if isinstance(op, ast.BitAnd):
            return left & right
        if isinstance(op, ast.BitOr):
            return left | right
        if isinstance(op, ast.BitXor):
            return left ^ right
        if isinstance(op, ast.LShift):
            if int(right) > _MAX_SAFE_SHIFT or int(right) < 0:
                raise ValueError("shift count out of safe range")
            return _check_int_size(int(left) << int(right))
        if isinstance(op, ast.RShift):
            if int(right) < 0:
                raise ValueError("negative shift count")
            return int(left) >> int(right)
        raise ValueError(f"unsupported binary op: {type(op).__name__}")
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            cur: Any = True
            for val_node in node.values:
                cur = _eval_ast_node(val_node, env, lim, steps)
                if not cur:
                    return cur
            return cur
        if isinstance(node.op, ast.Or):
            cur = False
            for val_node in node.values:
                cur = _eval_ast_node(val_node, env, lim, steps)
                if cur:
                    return cur
            return cur
    if isinstance(node, ast.Compare):
        left = _eval_ast_node(node.left, env, lim, steps)
        for op, comp in zip(node.ops, node.comparators, strict=True):
            right = _eval_ast_node(comp, env, lim, steps)
            ok = False
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, ast.Lt):
                ok = left < right
            elif isinstance(op, ast.LtE):
                ok = left <= right
            elif isinstance(op, ast.Gt):
                ok = left > right
            elif isinstance(op, ast.GtE):
                ok = left >= right
            elif isinstance(op, ast.In):
                ok = left in right
            elif isinstance(op, ast.NotIn):
                ok = left not in right
            else:
                raise ValueError(f"unsupported comparison: {type(op).__name__}")
            if not ok:
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        cond = _eval_ast_node(node.test, env, lim, steps)
        return _eval_ast_node(node.body if cond else node.orelse, env, lim, steps)
    if isinstance(node, ast.Subscript):
        obj = _eval_ast_node(node.value, env, lim, steps)
        if isinstance(node.slice, ast.Slice):
            lo = _eval_ast_node(node.slice.lower, env, lim, steps) if node.slice.lower else None
            hi = _eval_ast_node(node.slice.upper, env, lim, steps) if node.slice.upper else None
            st = _eval_ast_node(node.slice.step, env, lim, steps) if node.slice.step else None
            return obj[slice(lo, hi, st)]
        idx = _eval_ast_node(node.slice, env, lim, steps)
        return obj[idx]
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FORMAL_FUNCS:
            raise ValueError("only whitelisted pure functions may be called")
        fn = SAFE_FORMAL_FUNCS[node.func.id]
        args = [_eval_ast_node(a, env, lim, steps) for a in node.args]
        kwargs = {kw.arg: _eval_ast_node(kw.value, env, lim, steps) for kw in node.keywords if kw.arg}
        return _check_int_size(fn(*args, **kwargs))
    if isinstance(node, (ast.ListComp, ast.GeneratorExp)):
        return list(_eval_comprehension(node.elt, node.generators, env, lim, steps))
    raise ValueError(f"unsupported AST node: {type(node).__name__}")


def _eval_comprehension(
    elt: ast.AST,
    generators: Sequence[ast.comprehension],
    env: Mapping[str, Any],
    lim: SandboxLimits,
    steps: list[int],
) -> list[Any]:
    if not generators:
        return [_eval_ast_node(elt, env, lim, steps)]
    gen = generators[0]
    if not isinstance(gen.target, ast.Name):
        raise ValueError("only simple identifier targets allowed in comprehensions")
    iterable = _eval_ast_node(gen.iter, env, lim, steps)
    out: list[Any] = []
    for count, item in enumerate(iterable):
        if count >= _MAX_SAFE_RANGE:
            raise ValueError("comprehension iteration cap exceeded")
        sub_env = dict(env)
        sub_env[gen.target.id] = item
        if all(bool(_eval_ast_node(cond, sub_env, lim, steps)) for cond in gen.ifs):
            out.extend(_eval_comprehension(elt, generators[1:], sub_env, lim, steps))
    return out


def eval_safe_expr(
    expr: str,
    env: Mapping[str, Any] | None = None,
    *,
    limits: SandboxLimits | None = None,
) -> Any:
    """Safely evaluate one pure Python expression via direct AST interpretation (no ``eval``)."""
    lim = limits or SandboxLimits()
    ok, reason = check_ast_safety(expr, limits=lim)
    if not ok:
        raise ValueError(reason)
    tree = ast.parse(expr, mode="eval")
    steps = [0]
    return _eval_ast_node(tree, env or {}, lim, steps)


def verify_formal_invariant(
    invariants: Sequence[str],
    assignment: Mapping[str, Any],
    domain_cases: Sequence[Mapping[str, Any]] = (),
    *,
    limits: SandboxLimits | None = None,
    stop_on_first: bool = False,
) -> VerificationResult:
    """Verify exact mathematical / cryptographic / protocol invariants across domain cases."""
    t0 = time.perf_counter()
    lim = limits or SandboxLimits()
    if not invariants:
        return VerificationResult(False, 0.0, (VerificationResidual("runtime_error", "no invariants"),))

    cases: list[Mapping[str, Any]] = list(domain_cases) if domain_cases else [{}]
    total_checks = len(invariants) * len(cases)
    passed_checks = 0
    residuals: list[VerificationResidual] = []
    counterexamples: list[dict[str, Any]] = []
    compiled: list[tuple[str, ast.Expression]] = []

    for inv in invariants:
        ok, reason = check_ast_safety(inv, limits=lim)
        if not ok:
            return VerificationResult(
                passed=False,
                score=0.0,
                residuals=(VerificationResidual("sandbox_violation", f"{inv}: {reason}"),),
                sandbox_violation=True,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            )
        compiled.append((inv, ast.parse(inv, mode="eval")))

    for c_idx, case in enumerate(cases):
        merged_env = {**case, **assignment}
        for i_idx, (inv_str, tree) in enumerate(compiled):
            try:
                steps = [0]
                val = _eval_ast_node(tree, merged_env, lim, steps)
                holds = bool(val)
            except Exception as exc:  # noqa: BLE001
                holds = False
                val = f"{type(exc).__name__}: {exc}"
            if holds:
                passed_checks += 1
            else:
                witness = {
                    "case_index": c_idx,
                    "invariant_index": i_idx,
                    "invariant": inv_str,
                    "case": dict(case),
                    "assignment": dict(assignment),
                    "got": val if isinstance(val, (int, float, bool, str)) else repr(val),
                }
                counterexamples.append(witness)
                residuals.append(
                    VerificationResidual(
                        kind="counterexample",
                        message=f"invariant[{i_idx}] falsified on case[{c_idx}]: {inv_str} -> {val}",
                        example_index=c_idx,
                        magnitude=1.0 / float(max(1, total_checks)),
                        witness=witness,
                    )
                )
                if stop_on_first:
                    break
        if stop_on_first and residuals:
            break

    ok_all = len(residuals) == 0 and passed_checks == total_checks
    score = 1.0 if ok_all else (passed_checks / float(max(1, total_checks)))
    vec = [0.0] * RESIDUAL_VEC_DIM
    vec[0] = round(1.0 - score, 5)
    for r in residuals[:12]:
        inv_i = int(r.witness.get("invariant_index", 0))
        vec[1 + (inv_i % (RESIDUAL_VEC_DIM - 1))] = 1.0
    return VerificationResult(
        passed=ok_all,
        score=round(score, 6),
        residuals=tuple(residuals),
        counterexamples=tuple(counterexamples),
        residual_vector=tuple(vec),
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
    )


# ---------------------------------------------------------------------------
# 4. Residual-Guided Verifier Loop & Multi-Node Parallel Mesh Branch Search
# ---------------------------------------------------------------------------


@dataclass
class GridConstraintProfile:
    """Exact domain invariants extracted from training grid examples for lossless pruning."""

    shape_always_same: bool = False
    shape_changes: bool = False
    area_changes: bool = False
    colorset_changes: bool = False
    nonzero_count_changes: bool = False
    target_h_ratio: float | None = None
    target_w_ratio: float | None = None

    @classmethod
    def from_examples(
        cls, examples: Sequence[tuple[Sequence[Sequence[int]], Sequence[Sequence[int]]]]
    ) -> GridConstraintProfile:
        if not examples:
            return cls()
        norm = [(normalize_grid(a), normalize_grid(b)) for a, b in examples]
        same_shape = all(grid_shape(a) == grid_shape(b) for a, b in norm)
        any_shape_chg = any(grid_shape(a) != grid_shape(b) for a, b in norm)
        any_area_chg = any(
            (grid_shape(a)[0] * grid_shape(a)[1]) != (grid_shape(b)[0] * grid_shape(b)[1])
            for a, b in norm
        )
        any_color_chg = any(_nonzero_colors(a) != _nonzero_colors(b) for a, b in norm)
        any_nz_chg = any(_nonzero_count(a) != _nonzero_count(b) for a, b in norm)
        h_ratios = {round(grid_shape(b)[0] / float(grid_shape(a)[0]), 3) for a, b in norm}
        w_ratios = {round(grid_shape(b)[1] / float(grid_shape(a)[1]), 3) for a, b in norm}
        return cls(
            shape_always_same=same_shape,
            shape_changes=any_shape_chg,
            area_changes=any_area_chg,
            colorset_changes=any_color_chg,
            nonzero_count_changes=any_nz_chg,
            target_h_ratio=next(iter(h_ratios)) if len(h_ratios) == 1 else None,
            target_w_ratio=next(iter(w_ratios)) if len(w_ratios) == 1 else None,
        )

    def can_prune_expanded_ops(self, expanded_ops: Sequence[str]) -> str | None:
        """Return a pruning reason if ``expanded_ops`` provably cannot satisfy the examples."""
        if not expanded_ops:
            return "empty_program"
        # Algebraic redundancy: adjacent inverses or repeated idempotent ops
        for i in range(len(expanded_ops) - 1):
            a, b = expanded_ops[i], expanded_ops[i + 1]
            if a == b and a in GRID_IDEMPOTENT_OPS:
                return f"idempotent_repeat:{a}"
            if (a, b) in GRID_CANCEL_PAIRS:
                return f"inverse_cancel:{a}+{b}"
        if self.shape_changes and all(op in GRID_STRICT_SHAPE_PRESERVING for op in expanded_ops):
            return "shape_preserved_when_shape_must_change"
        if self.area_changes and all(op in GRID_AREA_PRESERVING for op in expanded_ops):
            return "area_preserved_when_area_must_change"
        if self.colorset_changes and all(op in GRID_NONZERO_COLORSET_PRESERVING for op in expanded_ops):
            return "colorset_preserved_when_colors_must_change"
        if self.nonzero_count_changes and all(op in GRID_NONZERO_COUNT_PRESERVING for op in expanded_ops):
            return "nonzero_count_preserved_when_count_must_change"
        return None


class SymbolicVerifierLoop:
    """Stateful residual-guided verifier loop supporting single- and multi-node mesh search."""

    def __init__(self, *, limits: SandboxLimits | None = None) -> None:
        self.limits = limits or SandboxLimits()
        self._lock = threading.Lock()
        self.witness_cases: list[dict[str, Any]] = []
        self._witness_seen: set[str] = set()

    def reset_witnesses(self) -> None:
        with self._lock:
            self.witness_cases.clear()
            self._witness_seen.clear()

    def record_witness(self, case: Mapping[str, Any]) -> None:
        key = json.dumps(dict(case), sort_keys=True, default=str)
        with self._lock:
            if key not in self._witness_seen:
                self._witness_seen.add(key)
                self.witness_cases.insert(0, dict(case))
                if len(self.witness_cases) > 32:
                    self.witness_cases.pop()

    def prioritized_cases(self, all_cases: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
        """Order previously falsifying counterexample witnesses first (CEGIS fast refutation)."""
        with self._lock:
            promoted = list(self.witness_cases)
        if not promoted:
            return list(all_cases)
        seen = {json.dumps(dict(c), sort_keys=True, default=str) for c in promoted}
        rest = [c for c in all_cases if json.dumps(dict(c), sort_keys=True, default=str) not in seen]
        return [*promoted, *rest]

    def verify_grid(
        self,
        ops: Sequence[str],
        examples: Sequence[tuple[Sequence[Sequence[int]], Sequence[Sequence[int]]]],
        *,
        library: Any = None,
    ) -> VerificationResult:
        return verify_grid_hypothesis(ops, examples, library=library, limits=self.limits)

    def verify_python(self, code: str, assertions: Sequence[str]) -> VerificationResult:
        return run_sandboxed_python_assertions(code, assertions, limits=self.limits)

    def verify_pytest(
        self,
        repo_dir: str | Path,
        patch_map: Mapping[str, str],
        test_paths: Sequence[str] = (),
    ) -> VerificationResult:
        return run_sandboxed_pytest(repo_dir, patch_map, test_paths, limits=self.limits)

    def verify_formal(
        self,
        invariants: Sequence[str],
        assignment: Mapping[str, Any],
        domain_cases: Sequence[Mapping[str, Any]] = (),
        *,
        stop_on_first: bool = True,
    ) -> VerificationResult:
        ordered = self.prioritized_cases(domain_cases)
        res = verify_formal_invariant(
            invariants,
            assignment,
            ordered,
            limits=self.limits,
            stop_on_first=stop_on_first,
        )
        if not res.passed and res.counterexamples:
            c = res.counterexamples[0].get("case")
            if isinstance(c, Mapping) and c:
                self.record_witness(c)
        return res

    def parallel_mesh_search(
        self,
        candidates: Sequence[CandidateHypothesis],
        verify_fn: Callable[[CandidateHypothesis], VerificationResult],
        *,
        node_ids: Sequence[str] = ("node-1",),
        per_node_budget: int | None = None,
        prune_fn: Callable[[CandidateHypothesis], str | None] | None = None,
        peer_verifiers: Mapping[str, Callable[[CandidateHypothesis], VerificationResult]] | None = None,
        peer_identities: Mapping[str, Any] | None = None,
        hub_abstractions: Any = None,
        peer_abstractions: Mapping[str, Any] | None = None,
        on_residual: Callable[[CandidateHypothesis, VerificationResult], None] | None = None,
        cancel_on_first: bool = True,
    ) -> BranchSearchReport:
        """Explore strictly disjoint hypothesis partitions across ``Node 1..N`` concurrently.

        - Only the first verified winning branch (and verified ``AbstractionLibrary`` Merkle
          bundles from participating nodes) are merged back into ``hub_abstractions``.
        - Setting ``per_node_budget`` models a fixed per-node wall-clock/compute budget so
          ``N`` online nodes cleanly scale aggregate explored hypothesis throughput up to
          ``N * per_node_budget`` while cancelling sibling nodes as soon as a winner verifies.
        """
        t0 = time.perf_counter()
        nodes = tuple(dict.fromkeys(str(n) for n in node_ids if str(n).strip())) or ("node-1",)
        n_nodes = len(nodes)
        cancel_event = threading.Event()

        # Pre-partition disjoint candidate lists across nodes (round-robin preserves prior rank across peers!)
        partitions: dict[str, list[CandidateHypothesis]] = {nid: [] for nid in nodes}
        pruned_count = 0
        kept: list[CandidateHypothesis] = []
        for cand in candidates:
            if prune_fn is not None and prune_fn(cand) is not None:
                pruned_count += 1
                continue
            kept.append(cand)

        for idx, cand in enumerate(kept):
            nid = nodes[idx % n_nodes]
            if per_node_budget is not None and len(partitions[nid]) >= max(1, int(per_node_budget)):
                continue
            partitions[nid].append(cand)

        def _sign_verdict(nid: str, cand: CandidateHypothesis, res: VerificationResult) -> SignedBranchVerdict | None:
            if not peer_identities or nid not in peer_identities or sign_payload is None or verify_payload is None:
                return None
            ident = peer_identities[nid]
            body = {
                "node_id": nid,
                "peer_did": ident.did,
                "hypothesis_id": cand.hypothesis_id,
                "passed": bool(res.passed),
                "score": round(float(res.score), 6),
            }
            signed_obj = sign_payload(ident, body)
            trust = Allowlist({ident.did}) if Allowlist is not None else None
            if trust is None:
                return None
            ok_sig, signer_did = verify_payload(signed_obj, allowlist=trust)
            sig = str(signed_obj.get("sig", "")) if isinstance(signed_obj, dict) else str(signed_obj)
            return SignedBranchVerdict(
                node_id=nid,
                peer_did=ident.did,
                hypothesis_id=cand.hypothesis_id,
                passed=bool(res.passed),
                score=round(float(res.score), 6),
                signature=sig,
                verified_signature=bool(ok_sig and signer_did == ident.did),
            )

        def _run_node(
            nid: str, branch_cands: list[CandidateHypothesis]
        ) -> tuple[
            str,
            int,
            CandidateHypothesis | None,
            VerificationResult | None,
            CandidateHypothesis | None,
            VerificationResult | None,
            list[VerificationResidual],
            SignedBranchVerdict | None,
        ]:
            fn = (peer_verifiers or {}).get(nid, verify_fn)
            tried = 0
            best_c: CandidateHypothesis | None = None
            best_r: VerificationResult | None = None
            collected_res: list[VerificationResidual] = []
            for cand in branch_cands:
                if cancel_on_first and cancel_event.is_set():
                    break
                tried += 1
                res = fn(cand)
                if best_r is None or res.score > best_r.score:
                    best_c = cand
                    best_r = res
                if res.passed:
                    sv = _sign_verdict(nid, cand, res)
                    if sv is not None and not sv.verified_signature:
                        # Fail-closed on invalid DID signature
                        continue
                    if cancel_on_first:
                        cancel_event.set()
                    return (nid, tried, cand, res, best_c, best_r, collected_res, sv)
                if res.residuals and len(collected_res) < 8:
                    collected_res.append(res.residuals[0])
                if on_residual is not None:
                    on_residual(cand, res)
            return (nid, tried, None, None, best_c, best_r, collected_res, None)

        results = []
        if n_nodes == 1:
            results.append(_run_node(nodes[0], partitions[nodes[0]]))
        else:
            with ThreadPoolExecutor(max_workers=n_nodes, thread_name_prefix="sd-mesh") as pool:
                futs: dict[Future[Any], str] = {
                    pool.submit(_run_node, nid, partitions[nid]): nid for nid in nodes
                }
                pending = set(futs.keys())
                while pending:
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    for f in done:
                        outcome = f.result()
                        results.append(outcome)
                        if cancel_on_first and outcome[2] is not None:
                            cancel_event.set()

        winners = [r for r in results if r[2] is not None and r[3] is not None]
        winners.sort(
            key=lambda r: (
                len(r[2].expanded_ops or r[2].ops),
                -r[3].score,
                r[0],
            )
        )
        per_node_attempts = {r[0]: r[1] for r in results}
        total_attempts = sum(per_node_attempts.values())
        all_residuals: list[VerificationResidual] = []
        signed: list[SignedBranchVerdict] = []
        best_c_all: CandidateHypothesis | None = None
        best_r_all: VerificationResult | None = None

        for _nid, _tr, _wc, _wr, bc, br, rlist, sv in results:
            if br is not None and (best_r_all is None or br.score > best_r_all.score):
                best_c_all = bc
                best_r_all = br
            all_residuals.extend(rlist)
            if sv is not None:
                signed.append(sv)

        winner_node = ""
        winner_c: CandidateHypothesis | None = None
        winner_r: VerificationResult | None = None
        merged_abs = 0
        if winners:
            winner_node, _, winner_c, winner_r, _, _, _, _ = winners[0]
            # Merge ONLY verified peer abstractions when a verified solution emerges
            if hub_abstractions is not None and peer_abstractions:
                win_lib = peer_abstractions.get(winner_node)
                if win_lib is not None and win_lib is not hub_abstractions:
                    merged_abs += int(hub_abstractions.merge_merkle_bundle(win_lib.export_merkle_bundle()))

        return BranchSearchReport(
            solved=winner_c is not None,
            winner=winner_c,
            winner_result=winner_r,
            winner_node_id=winner_node,
            attempts=total_attempts,
            pruned_by_residual=pruned_count,
            nodes_searched=nodes,
            per_node_attempts=per_node_attempts,
            best_candidate=winner_c or best_c_all,
            best_result=winner_r or best_r_all,
            residuals=tuple(all_residuals[:16]),
            merged_abstractions=merged_abs,
            signed_verdicts=tuple(signed),
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )


__all__ = [
    "FORBIDDEN_CALL_NAMES",
    "GRID_AREA_PRESERVING",
    "GRID_CANCEL_PAIRS",
    "GRID_IDEMPOTENT_OPS",
    "GRID_NONZERO_COLORSET_PRESERVING",
    "GRID_NONZERO_COUNT_PRESERVING",
    "GRID_PRIMITIVES",
    "GRID_STRICT_SHAPE_PRESERVING",
    "RESIDUAL_VEC_DIM",
    "SAFE_FORMAL_FUNCS",
    "SAFE_IMPORT_MODULES",
    "BranchSearchReport",
    "CandidateHypothesis",
    "Grid",
    "GridConstraintProfile",
    "SandboxLimits",
    "SignedBranchVerdict",
    "SymbolicVerifierLoop",
    "VerificationResidual",
    "VerificationResult",
    "check_ast_safety",
    "eval_safe_expr",
    "execute_grid_program",
    "expand_grid_ops",
    "grid_shape",
    "normalize_grid",
    "run_sandboxed_pytest",
    "run_sandboxed_python_assertions",
    "verify_formal_invariant",
    "verify_grid_hypothesis",
]
