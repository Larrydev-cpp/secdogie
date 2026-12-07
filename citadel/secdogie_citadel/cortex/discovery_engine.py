"""24/7 Machine-Verified Autonomous Discovery Engine for SecDogie ALI.

Implements a 4-stage closed discovery loop inspired by The Station & Busy Beaver
autonomous research, strictly obeying R1–R6 (zero third-party pretrained weights,
zero regex/keyword blocklists, zero pixels, zero unexecuted/hallucinated proofs):

1. **Pattern Compressor** — Mines recurring algebraic, combinatorial, modular,
   bound, and protocol regularities from active ``DiscoverySeed`` observations,
   mounted ``SDMEM001`` v2 memory shards, ``DreamCoder`` AST abstractions, and
   prior verified lemmas in ``DiscoveryArchive``.
2. **Conjecture Proposer** — Uses ``HRMRecurrentCore`` dual-clock reasoning,
   ``Episode-VSA`` 128-byte one-shot binding, and ``MuPCNetwork`` 1.58-bit fast
   weights to synthesize explicit, executable AST/Python conjectures, tighter
   bounds, or constructive objects (never vague prose).
3. **Adversarial Falsifier (Falsify-First)** — Attacks every conjecture with
   boundary values, classic number-theoretic traps, strict-improvement checks,
   and seeded randomized counterexample search. Refuted conjectures become
   persistent negative constraints and trigger an ``AgenticTTTEngine`` fast-weight
   update so dead ends are never repeated.
4. **Deterministic Formal Verifier ("No Execution, No Publish")** — Actually
   executes candidate invariants, identities, and constructive witnesses inside
   the resource-bounded offline sandbox (``run_sandboxed_python_assertions``),
   combined with exact rational polynomial expansion and modular residue proofs.
   Optional pluggable external backends auto-detect local ``lean`` (Lean 4,
   rejecting any ``sorry`` / ``axiom`` cheat via comment-aware lexer) and ``z3``
   without failing when absent.

Verified breakthroughs are archived into an append-only hash-chained
``DiscoveryArchive`` (JSONL + ``SDMEM001`` v2 mmap index + 30-byte CRC-16
``HippocampalAnchor`` slab), promoted as reusable ``DreamCoder`` primitives,
and support 3-role multi-node specialization over the ``life/`` mesh:
Node A (Proposer) -> Node B (Falsifier) -> Node C (Verifier).
"""
from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.util
import itertools
import json
import math
import random
import shutil
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from .corpus import extract_ast_signature
from .episode_vsa import bind_episode
from .frontier_reasoner import encode_task_vector, extract_concept_tokens
from .hippo_ppr import HippoPPRGraph
from .hippocampal_anchor import (
    MODALITY_PRINCIPLE,
    HippocampalAnchor,
    RVQ16KQuantizer,
    crc16_ccitt,
    pack_header_flags,
)
from .hrm_recurrent import HRMRecurrentCore
from .memory_layer import MultiShardMemoryPool, StreamingShardWriter
from .mupc_ttt import AgenticTTTEngine, MuPCNetwork, TTTPolicy
from .verifier_loop import (
    SAFE_FORMAL_FUNCS,
    SandboxLimits,
    check_ast_safety,
    eval_safe_expr,
    run_sandboxed_python_assertions,
)

if TYPE_CHECKING:
    from secdogie_citadel.mind.abstraction_library import AbstractionLibrary

try:
    from secdogie_identity import Allowlist, Identity, sign_payload, verify_payload
except ImportError:  # pragma: no cover - optional in isolated unit runs
    Allowlist = None  # type: ignore[assignment,misc]
    Identity = None  # type: ignore[assignment,misc]
    sign_payload = None  # type: ignore[assignment]
    verify_payload = None  # type: ignore[assignment]


_LEAN_FORBIDDEN_TOKENS: frozenset[str] = frozenset(
    {
        "sorry",
        "sorryAx",
        "admit",
        "axiom",
        "unsafe",
        "implemented_by",
        "extern",
        "native_decide",
        "partial",
    }
)

_CLASSIC_TRAP_INTS: tuple[int, ...] = (
    0,
    1,
    -1,
    2,
    -2,
    3,
    -3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    15,
    16,
    17,
    23,
    24,
    25,
    29,
    31,
    32,
    33,
    39,
    40,
    41,
    42,
    49,
    63,
    64,
    65,
    80,
    81,
    83,
    97,
    100,
    121,
    127,
    128,
    129,
    255,
    256,
    512,
    1000,
)

_FEATURE_DIM = 64


# ---------------------------------------------------------------------------
# Pure-AST helpers & canonical hashing (zero regex — strict R2 compliance)
# ---------------------------------------------------------------------------


def _blake_hex(payload: str, *, person: bytes, digest_size: int = 12) -> str:
    return hashlib.blake2b(payload.encode("utf-8"), digest_size=digest_size, person=person).hexdigest()


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def _sha256_canonical(obj: Any) -> str:
    return hashlib.sha256(_canonical_json(obj).encode("utf-8")).hexdigest()


def _canonical_ast_signature(expr: str) -> str:
    """Alpha-renamed canonical AST signature for deduplication & negative constraints."""
    src = (expr or "").strip()
    if not src:
        return ""
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError:
        try:
            tree = ast.parse(src, mode="exec")
        except SyntaxError:
            return f"invalid:{_blake_hex(src, person=b'sd-dsyn', digest_size=8)}"
    mapping: dict[str, str] = {}
    parts: list[str] = []

    def _visit(node: ast.AST) -> None:
        cls = type(node).__name__
        if isinstance(node, ast.Name):
            if node.id in SAFE_FORMAL_FUNCS or node.id in ("target", "True", "False", "None"):
                parts.append(f"F({node.id})")
            else:
                alias = mapping.setdefault(node.id, f"v{len(mapping)}")
                parts.append(f"V({alias})")
            return
        if isinstance(node, ast.Constant):
            parts.append(f"C({type(node.value).__name__}:{node.value!r})")
            return
        parts.append(f"{cls}(")
        for child in ast.iter_child_nodes(node):
            _visit(child)
            parts.append(",")
        parts.append(")")

    _visit(tree)
    return _blake_hex("".join(parts), person=b"sd-dast", digest_size=12)


def _ast_node_count(expr: str) -> int:
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        try:
            tree = ast.parse(expr, mode="exec")
        except SyntaxError:
            return 999
    return sum(1 for _ in ast.walk(tree))


def _extract_ast_ops(expr: str) -> tuple[str, ...]:
    """Extract deterministic symbolic operator trace from a verified AST expression."""
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        try:
            tree = ast.parse(expr, mode="exec")
        except SyntaxError:
            return ()
    ops: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp):
            ops.append(f"bin:{type(node.op).__name__.lower()}")
        elif isinstance(node, ast.UnaryOp):
            ops.append(f"un:{type(node.op).__name__.lower()}")
        elif isinstance(node, ast.Compare):
            for op in node.ops:
                ops.append(f"cmp:{type(op).__name__.lower()}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            ops.append(f"call:{node.func.id}")
    return tuple(ops[:16]) or ("const_rule",)


def _is_lean_ident_start(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ch == "_"


def _is_lean_ident_cont(ch: str) -> bool:
    return _is_lean_ident_start(ch) or ("0" <= ch <= "9") or ch in ("'", "!")


def check_lean_source_clean(source: str) -> tuple[bool, str]:
    """Verify Lean 4 source contains zero ``sorry`` / ``axiom`` / unsafe cheats.

    Uses a deterministic single-pass character lexer (zero regex — R2 compliant)
    that strips ``--`` line comments, nested ``/- ... -/`` block comments, and
    double-quoted string literals before inspecting Lean identifiers.
    """
    if not source or not source.strip():
        return False, "empty_lean_source"
    n = len(source)
    i = 0
    block_depth = 0
    in_string = False
    has_theorem_or_def = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if block_depth > 0:
            if ch == "/" and nxt == "-":
                block_depth += 1
                i += 2
            elif ch == "-" and nxt == "/":
                block_depth -= 1
                i += 2
            else:
                i += 1
            continue

        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
            elif ch == '"':
                in_string = False
                i += 1
            else:
                i += 1
            continue

        if ch == "-" and nxt == "-":
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            continue

        if ch == "/" and nxt == "-":
            block_depth = 1
            i += 2
            continue

        if ch == '"':
            in_string = True
            i += 1
            continue

        if _is_lean_ident_start(ch):
            j = i + 1
            while j < n and _is_lean_ident_cont(source[j]):
                j += 1
            tok = source[i:j]
            if tok in _LEAN_FORBIDDEN_TOKENS:
                return False, f"forbidden_lean_token:{tok}"
            if tok in ("theorem", "lemma", "example", "def"):
                has_theorem_or_def = True
            i = j
            continue

        i += 1

    if block_depth > 0:
        return False, "unclosed_lean_block_comment"
    if in_string:
        return False, "unclosed_lean_string"
    if not has_theorem_or_def:
        return False, "missing_lean_declaration"
    return True, "clean"


def detect_external_provers() -> dict[str, dict[str, Any]]:
    """Auto-detect optional local Lean 4 and Z3 installations without failing if absent."""
    lean_path = shutil.which("lean")
    z3_cli = shutil.which("z3")
    z3_py = importlib.util.find_spec("z3") is not None
    return {
        "lean4": {"available": bool(lean_path), "binary": lean_path or ""},
        "z3": {"available": bool(z3_py or z3_cli), "python_pkg": z3_py, "binary": z3_cli or ""},
    }


def verify_lean4_source(
    source: str,
    *,
    timeout_sec: float = 10.0,
    lean_bin: str | None = None,
) -> dict[str, Any]:
    """Optionally verify Lean 4 source via local ``lean`` binary, rejecting all cheats."""
    clean, reason = check_lean_source_clean(source)
    binary = lean_bin if lean_bin is not None else shutil.which("lean")
    if not clean:
        return {
            "available": bool(binary),
            "verified": False,
            "cheat_rejected": True,
            "reason": reason,
        }
    if not binary:
        return {
            "available": False,
            "verified": False,
            "cheat_rejected": False,
            "reason": "lean_not_installed",
        }
    with tempfile.TemporaryDirectory(prefix="sd_lean_") as td:
        fpath = Path(td) / "discovery.lean"
        fpath.write_text(source, encoding="utf-8")
        try:
            proc = subprocess.run(
                [binary, str(fpath)],
                capture_output=True,
                text=True,
                timeout=max(0.5, float(timeout_sec)),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "available": True,
                "verified": False,
                "cheat_rejected": False,
                "reason": "lean_timeout",
            }
        except OSError as exc:
            return {
                "available": False,
                "verified": False,
                "cheat_rejected": False,
                "reason": f"lean_exec_error:{type(exc).__name__}",
            }
    ok = proc.returncode == 0
    return {
        "available": True,
        "verified": ok,
        "cheat_rejected": False,
        "returncode": proc.returncode,
        "stdout": proc.stdout[:400],
        "stderr": proc.stderr[:400],
        "reason": "lean4_verified" if ok else "lean4_failed",
    }


def verify_z3_smt2(
    smt_query: str,
    *,
    timeout_sec: float = 5.0,
    z3_bin: str | None = None,
) -> dict[str, Any]:
    """Optionally verify an SMT-LIB2 negated conjecture via local Z3 (expects ``unsat``)."""
    src = (smt_query or "").strip()
    if not src:
        return {"available": False, "verified": False, "reason": "empty_smt_query"}
    # Try Python z3 first when no explicit CLI override is passed
    if z3_bin is None and importlib.util.find_spec("z3") is not None:
        try:
            z3_mod = importlib.import_module("z3")
            solver = z3_mod.Solver()
            solver.set("timeout", max(100, int(timeout_sec * 1000)))
            solver.from_string(src)
            status = str(solver.check())
            return {
                "available": True,
                "verified": status == "unsat",
                "status": status,
                "backend": "z3_python",
                "reason": "z3_unsat" if status == "unsat" else f"z3_{status}",
            }
        except Exception as exc:  # pragma: no cover - depends on local z3 build
            return {
                "available": True,
                "verified": False,
                "backend": "z3_python",
                "reason": f"z3_error:{type(exc).__name__}",
            }
    binary = z3_bin if z3_bin is not None else shutil.which("z3")
    if not binary:
        return {"available": False, "verified": False, "reason": "z3_not_installed"}
    with tempfile.TemporaryDirectory(prefix="sd_z3_") as td:
        fpath = Path(td) / "query.smt2"
        fpath.write_text(src, encoding="utf-8")
        try:
            proc = subprocess.run(
                [binary, f"-T:{max(1, int(math.ceil(timeout_sec)))}", str(fpath)],
                capture_output=True,
                text=True,
                timeout=max(1.0, float(timeout_sec) + 1.0),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"available": True, "verified": False, "backend": "z3_cli", "reason": "z3_timeout"}
        except OSError as exc:
            return {
                "available": False,
                "verified": False,
                "backend": "z3_cli",
                "reason": f"z3_exec_error:{type(exc).__name__}",
            }
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    first = lines[0] if lines else ""
    return {
        "available": True,
        "verified": proc.returncode == 0 and first == "unsat",
        "status": first,
        "backend": "z3_cli",
        "stdout": proc.stdout[:400],
        "stderr": proc.stderr[:400],
        "reason": "z3_unsat" if (proc.returncode == 0 and first == "unsat") else f"z3_{first or 'error'}",
    }


# ---------------------------------------------------------------------------
# Exact rational algebra: Newton interpolation, Gaussian elimination & CAS
# ---------------------------------------------------------------------------


def _solve_linear_fraction(
    matrix: list[list[Fraction]],
    rhs: list[Fraction],
) -> list[Fraction] | None:
    """Exact Gaussian elimination over Q (zero floating-point drift)."""
    n = len(rhs)
    if n == 0 or len(matrix) != n:
        return None
    aug = [list(matrix[r]) + [rhs[r]] for r in range(n)]
    for col in range(n):
        pivot = -1
        for r in range(col, n):
            if aug[r][col] != 0:
                pivot = r
                break
        if pivot < 0:
            return None
        if pivot != col:
            aug[col], aug[pivot] = aug[pivot], aug[col]
        piv_val = aug[col][col]
        for c in range(col, n + 1):
            aug[col][c] /= piv_val
        for r in range(n):
            if r != col and aug[r][col] != 0:
                factor = aug[r][col]
                for c in range(col, n + 1):
                    aug[r][c] -= factor * aug[col][c]
    return [aug[r][n] for r in range(n)]


def _fit_exact_univariate_poly(
    xs: Sequence[int],
    ys: Sequence[int],
    *,
    max_degree: int = 4,
) -> list[Fraction] | None:
    """Fit exact lowest-degree rational polynomial with >=1 overdetermined check point."""
    # Deduplicate xs, check consistency
    by_x: dict[int, int] = {}
    for x, y in zip(xs, ys, strict=True):
        if x in by_x and by_x[x] != y:
            return None
        by_x[x] = y
    pts = sorted(by_x.items())
    if len(pts) < 3:
        return None
    cap_deg = min(max_degree, len(pts) - 2)
    for deg in range(0, cap_deg + 1):
        need = deg + 1
        sub = pts[:need]
        mat = [[Fraction(x ** p) for p in range(need)] for x, _ in sub]
        vec = [Fraction(y) for _, y in sub]
        coeffs = _solve_linear_fraction(mat, vec)
        if coeffs is None:
            continue
        # Verify on ALL remaining held-out observed points with ZERO residual
        ok = True
        for x, y in pts[need:]:
            val = sum(coeffs[p] * (x ** p) for p in range(need))
            if val != Fraction(y):
                ok = False
                break
        if ok:
            while len(coeffs) > 1 and coeffs[-1] == 0:
                coeffs.pop()
            return coeffs
    return None


def _format_univariate_poly(var: str, coeffs: Sequence[Fraction]) -> str:
    """Format exact rational polynomial ``sum(c_k * var**k)`` as clean integer Python expr."""
    if not coeffs:
        return "0"
    denom = 1
    for c in coeffs:
        denom = math.lcm(denom, c.denominator)
    ints = [int(c * denom) for c in coeffs]

    # Try clean factoring of small integer roots r in [-3, 3] for readable MDL expressions
    deg = len(ints) - 1
    if deg >= 2 and ints[-1] != 0:
        # Check common integer factor of numerator
        g = math.gcd(*[abs(k) for k in ints if k != 0])
        # Build standard descending polynomial
        work = list(ints)
        roots: list[int] = []
        for r in (0, 1, -1, 2, -2, 3, -3):
            while len(work) > 1 and sum(work[k] * (r ** k) for k in range(len(work))) == 0:
                roots.append(r)
                # Synthetic division by (var - r)
                new_len = len(work) - 1
                q = [0] * new_len
                rem = 0
                for k in range(len(work) - 1, 0, -1):
                    cur = work[k] + rem * r
                    q[k - 1] = cur
                    rem = cur
                work = q
        if len(roots) >= 2 and len(work) <= 2:
            factors: list[str] = []
            if len(work) == 1:
                lead = work[0]
                if lead != 1:
                    factors.append(str(lead))
            else:
                b0, b1 = work[0], work[1]
                lin_term = f"{b1} * {var}" if b1 not in (1, -1) else (var if b1 == 1 else f"-{var}")
                if b0 > 0:
                    factors.append(f"({lin_term} + {b0})")
                elif b0 < 0:
                    factors.append(f"({lin_term} - {-b0})")
                else:
                    factors.append(lin_term)
            for r in roots:
                if r == 0:
                    factors.append(var)
                elif r > 0:
                    factors.append(f"({var} - {r})")
                else:
                    factors.append(f"({var} + {-r})")
            prod = " * ".join(factors) if factors else str(g)
            if denom == 1:
                return prod
            return f"({prod}) // {denom}"

    terms: list[str] = []
    for p in range(len(ints) - 1, -1, -1):
        k = ints[p]
        if k == 0:
            continue
        sign = "-" if k < 0 else "+"
        ak = abs(k)
        if p == 0:
            body = str(ak)
        elif p == 1:
            body = var if ak == 1 else f"{ak} * {var}"
        else:
            pw = " * ".join([var] * p) if p <= 3 else f"{var} ** {p}"
            body = pw if ak == 1 else f"{ak} * {pw}"
        if not terms:
            terms.append(f"-{body}" if sign == "-" else body)
        else:
            terms.append(f"{sign} {body}")
    numer = " ".join(terms) if terms else "0"
    if denom == 1:
        return numer
    return f"({numer}) // {denom}"


def _fit_exact_bivariate_poly(
    xs: Sequence[int],
    ys: Sequence[int],
    zs: Sequence[int],
    vx: str,
    vy: str,
) -> str | None:
    """Fit exact rational polynomial up to degree 2 in two integer variables."""
    pts_map: dict[tuple[int, int], int] = {}
    for x, y, z in zip(xs, ys, zs, strict=True):
        key = (x, y)
        if key in pts_map and pts_map[key] != z:
            return None
        pts_map[key] = z
    pts = sorted(pts_map.items())
    # Linear basis first: 1, x, y; then quadratic: 1, x, y, x*y, x^2, y^2
    bases: list[tuple[tuple[str, Any], ...]] = [
        (("1", lambda x, y: 1), (vx, lambda x, y: x), (vy, lambda x, y: y)),
        (
            ("1", lambda x, y: 1),
            (vx, lambda x, y: x),
            (vy, lambda x, y: y),
            (f"{vx} * {vy}", lambda x, y: x * y),
            (f"{vx} * {vx}", lambda x, y: x * x),
            (f"{vy} * {vy}", lambda x, y: y * y),
        ),
    ]
    for basis in bases:
        need = len(basis)
        if len(pts) < need + 2:
            continue
        # Pick linearly independent subset greedily up to 30 points
        chosen: list[tuple[tuple[int, int], int]] = []
        coeffs: list[Fraction] | None = None
        for comb in itertools.combinations(pts[: min(len(pts), 12)], need):
            mat = [[Fraction(fn(x, y)) for _, fn in basis] for (x, y), _ in comb]
            vec = [Fraction(z) for _, z in comb]
            sol = _solve_linear_fraction(mat, vec)
            if sol is not None:
                chosen = list(comb)
                coeffs = sol
                break
        if coeffs is None or not chosen:
            continue
        if all(
            sum(coeffs[i] * basis[i][1](x, y) for i in range(need)) == Fraction(z)
            for (x, y), z in pts
        ):
            denom = 1
            for c in coeffs:
                denom = math.lcm(denom, c.denominator)
            ints = [int(c * denom) for c in coeffs]
            terms: list[str] = []
            for k, (label, _) in zip(ints, basis, strict=True):
                if k == 0:
                    continue
                sign = "-" if k < 0 else "+"
                ak = abs(k)
                if label == "1":
                    body = str(ak)
                else:
                    body = label if ak == 1 else f"{ak} * {label}"
                if not terms:
                    terms.append(f"-{body}" if sign == "-" else body)
                else:
                    terms.append(f"{sign} {body}")
            numer = " ".join(terms) if terms else "0"
            return numer if denom == 1 else f"({numer}) // {denom}"
    return None


PolyMap = dict[tuple[int, ...], Fraction]


def _poly_add(a: PolyMap, b: PolyMap, sign: int = 1) -> PolyMap:
    out = dict(a)
    for mono, c in b.items():
        val = out.get(mono, Fraction(0)) + sign * c
        if val == 0:
            out.pop(mono, None)
        else:
            out[mono] = val
    return out


def _poly_mul(a: PolyMap, b: PolyMap) -> PolyMap:
    out: PolyMap = {}
    for m1, c1 in a.items():
        for m2, c2 in b.items():
            mono = tuple(e1 + e2 for e1, e2 in zip(m1, m2, strict=True))
            val = out.get(mono, Fraction(0)) + c1 * c2
            if val == 0:
                out.pop(mono, None)
            else:
                out[mono] = val
    return out


def _poly_eval_int(p: PolyMap, vals: Sequence[int]) -> Fraction:
    total = Fraction(0)
    for mono, c in p.items():
        term = c
        for v, e in zip(vals, mono, strict=True):
            if e:
                term *= v ** e
        total += term
    return total


def _is_exact_integer_valued_poly(p: PolyMap, n_vars: int, max_checks: int = 256) -> bool:
    """Verify whether rational polynomial ``p`` takes integer values for ALL integer inputs.

    By Lagrange/Pólya integrality, a polynomial of degree ``d`` with common denominator ``L``
    is integer-valued on all of Z^n iff ``L * p(x) ≡ 0 (mod L)`` for every ``x in {0..L-1}^n``.
    """
    denom = 1
    for c in p.values():
        denom = math.lcm(denom, c.denominator)
    if denom == 1:
        return True
    if n_vars == 0:
        return False
    if denom ** n_vars > max_checks:
        return False
    scaled = {m: int(c * denom) for m, c in p.items()}
    for tup in itertools.product(range(denom), repeat=n_vars):
        acc = 0
        for mono, k in scaled.items():
            term = k
            for v, e in zip(tup, mono, strict=True):
                if e:
                    term *= pow(v, e, denom)
            acc = (acc + term) % denom
        if acc != 0:
            return False
    return True


def _expand_poly_ast(
    node: ast.AST,
    var_index: Mapping[str, int],
    *,
    allow_exact_floordiv: bool = True,
) -> PolyMap | None:
    """Symbolically expand an AST expression into a multivariate polynomial over Q."""
    nv = len(var_index)
    zero_mono = (0,) * nv
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return {} if node.value == 0 else {zero_mono: Fraction(node.value)}
    if isinstance(node, ast.Name) and node.id in var_index:
        m = [0] * nv
        m[var_index[node.id]] = 1
        return {tuple(m): Fraction(1)}
    if isinstance(node, ast.UnaryOp):
        inner = _expand_poly_ast(node.operand, var_index, allow_exact_floordiv=allow_exact_floordiv)
        if inner is None:
            return None
        if isinstance(node.op, ast.UAdd):
            return inner
        if isinstance(node.op, ast.USub):
            return {m: -c for m, c in inner.items()}
        return None
    if isinstance(node, ast.BinOp):
        left = _expand_poly_ast(node.left, var_index, allow_exact_floordiv=allow_exact_floordiv)
        right = _expand_poly_ast(node.right, var_index, allow_exact_floordiv=allow_exact_floordiv)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return _poly_add(left, right, 1)
        if isinstance(node.op, ast.Sub):
            return _poly_add(left, right, -1)
        if isinstance(node.op, ast.Mult):
            if len(left) * len(right) > 128:
                return None
            return _poly_mul(left, right)
        if isinstance(node.op, ast.Pow):
            if set(right.keys()) <= {zero_mono}:
                exp_f = right.get(zero_mono, Fraction(0))
                if exp_f.denominator == 1 and 0 <= int(exp_f) <= 6:
                    exp_i = int(exp_f)
                    acc: PolyMap = {zero_mono: Fraction(1)}
                    for _ in range(exp_i):
                        acc = _poly_mul(acc, left)
                        if len(acc) > 128:
                            return None
                    return acc
            return None
        if isinstance(node.op, ast.FloorDiv) and allow_exact_floordiv:
            if set(right.keys()) <= {zero_mono}:
                den = right.get(zero_mono, Fraction(0))
                if den.denominator == 1 and den > 0:
                    divided = {m: c / den for m, c in left.items()}
                    if _is_exact_integer_valued_poly(divided, nv):
                        return divided
            return None
    return None


def _try_prove_universal_poly_identity(expr: str, free_vars: tuple[str, ...]) -> dict[str, Any] | None:
    """Attempt exact universal symbolic proof of ``lhs == rhs`` over all integers Z^k."""
    try:
        tree = ast.parse(expr, mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(tree, ast.Compare) or len(tree.ops) != 1 or not isinstance(tree.ops[0], ast.Eq):
        return None
    var_idx = {v: i for i, v in enumerate(free_vars)}
    lp = _expand_poly_ast(tree.left, var_idx)
    rp = _expand_poly_ast(tree.comparators[0], var_idx)
    if lp is None or rp is None:
        return None
    diff = _poly_add(lp, rp, -1)
    if diff:
        return None
    return {
        "certificate": "symbolic_polynomial_identity_over_Z",
        "vars": list(free_vars),
        "canonical_monomials": {str(list(k)): str(v) for k, v in sorted(lp.items())},
    }


def _try_prove_universal_modular_law(
    expr: str,
    free_vars: tuple[str, ...],
    *,
    max_residues: int = 1024,
) -> dict[str, Any] | None:
    """Attempt exact universal proof of ``P(x) % m == r`` over all integers Z^k."""
    try:
        tree = ast.parse(expr, mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(tree, ast.Compare) or len(tree.ops) != 1 or not isinstance(tree.ops[0], ast.Eq):
        return None
    lhs, rhs = tree.left, tree.comparators[0]
    if not isinstance(lhs, ast.BinOp) or not isinstance(lhs.op, ast.Mod):
        return None
    if not (
        isinstance(lhs.right, ast.Constant)
        and isinstance(lhs.right.value, int)
        and not isinstance(lhs.right.value, bool)
        and lhs.right.value >= 2
    ):
        return None
    if not (
        isinstance(rhs, ast.Constant)
        and isinstance(rhs.value, int)
        and not isinstance(rhs.value, bool)
    ):
        return None
    modulus = int(lhs.right.value)
    target_rem = int(rhs.value)
    if target_rem < 0 or target_rem >= modulus:
        return None
    var_idx = {v: i for i, v in enumerate(free_vars)}
    poly = _expand_poly_ast(lhs.left, var_idx, allow_exact_floordiv=False)
    if poly is None:
        return None
    # All coefficients must be integers in Z[x]
    if any(c.denominator != 1 for c in poly.values()):
        return None
    nv = len(free_vars)
    if nv == 0 or (modulus ** nv) > max_residues:
        return None
    checked = 0
    for tup in itertools.product(range(modulus), repeat=nv):
        val = int(_poly_eval_int(poly, tup))
        if (val % modulus) != target_rem:
            return None
        checked += 1
    return {
        "certificate": "universal_modular_residue_proof_over_Z",
        "vars": list(free_vars),
        "modulus": modulus,
        "remainder": target_rem,
        "residue_classes_checked": checked,
    }


def _to_smt2_expr(node: ast.AST, free_vars: set[str]) -> str | None:
    """Translate pure integer polynomial/comparison AST into SMT-LIB2 syntax."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return str(node.value) if node.value >= 0 else f"(- {-node.value})"
    if isinstance(node, ast.Name) and node.id in free_vars:
        return node.id
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _to_smt2_expr(node.operand, free_vars)
        return f"(- {inner})" if inner is not None else None
    if isinstance(node, ast.BinOp):
        l_s = _to_smt2_expr(node.left, free_vars)
        r_s = _to_smt2_expr(node.right, free_vars)
        if l_s is None or r_s is None:
            return None
        if isinstance(node.op, ast.Add):
            return f"(+ {l_s} {r_s})"
        if isinstance(node.op, ast.Sub):
            return f"(- {l_s} {r_s})"
        if isinstance(node.op, ast.Mult):
            return f"(* {l_s} {r_s})"
        if isinstance(node.op, ast.FloorDiv):
            return f"(div {l_s} {r_s})"
        if isinstance(node.op, ast.Mod):
            return f"(mod {l_s} {r_s})"
        if isinstance(node.op, ast.Pow) and isinstance(node.right, ast.Constant) and isinstance(node.right.value, int):
            k = node.right.value
            if 0 <= k <= 5:
                if k == 0:
                    return "1"
                if k == 1:
                    return l_s
                return "(* " + " ".join([l_s] * k) + ")"
        return None
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        l_s = _to_smt2_expr(node.left, free_vars)
        r_s = _to_smt2_expr(node.comparators[0], free_vars)
        if l_s is None or r_s is None:
            return None
        op = node.ops[0]
        sym = {
            ast.Eq: "=",
            ast.Lt: "<",
            ast.LtE: "<=",
            ast.Gt: ">",
            ast.GtE: ">=",
        }.get(type(op))
        if sym is None:
            return None
        return f"({sym} {l_s} {r_s})"
    return None


def build_smt2_query(
    expr: str,
    free_vars: tuple[str, ...],
    domain_ranges: Mapping[str, tuple[int, int]] | None = None,
) -> str:
    """Build an SMT-LIB2 query checking whether ``not expr`` is ``unsat``."""
    try:
        tree = ast.parse(expr, mode="eval").body
    except SyntaxError:
        return ""
    body = _to_smt2_expr(tree, set(free_vars))
    if not body:
        return ""
    lines = ["(set-logic NIA)"]
    for v in free_vars:
        lines.append(f"(declare-const {v} Int)")
        if domain_ranges and v in domain_ranges:
            lo, hi = domain_ranges[v]
            lo_s = str(lo) if lo >= 0 else f"(- {-lo})"
            hi_s = str(hi) if hi >= 0 else f"(- {-hi})"
            lines.append(f"(assert (>= {v} {lo_s}))")
            lines.append(f"(assert (<= {v} {hi_s}))")
    lines.append(f"(assert (not {body}))")
    lines.append("(check-sat)")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Constructive witness synthesizer (deterministic bounded backtracking)
# ---------------------------------------------------------------------------


def _search_sidon_set(size: int, max_elem: int, *, time_budget_sec: float = 0.5) -> list[int] | None:
    """Synthesize a Golomb ruler / Sidon set of cardinality ``size`` in ``[0, max_elem]``.

    A Sidon set satisfies: all pairwise sums ``a + b`` (for ``a <= b``) are distinct
    (equivalently, all positive pairwise differences ``b - a`` are distinct).
    """
    if size <= 0 or max_elem < 0:
        return None
    if size == 1:
        return [0]
    deadline = time.perf_counter() + max(0.05, time_budget_sec)
    chosen = [0]
    used_diffs: set[int] = set()

    def _bt(start: int) -> list[int] | None:
        if len(chosen) == size:
            return list(chosen)
        if time.perf_counter() > deadline:
            return None
        rem = size - len(chosen)
        # Need at least rem distinct remaining positive gaps -> lower bound on upper tail
        min_tail = rem * (rem - 1) // 2
        limit = max_elem - min_tail
        for cand in range(start, limit + 1):
            new_diffs: list[int] = []
            conflict = False
            for prev in chosen:
                d = cand - prev
                if d in used_diffs:
                    conflict = True
                    break
                new_diffs.append(d)
            if conflict:
                continue
            chosen.append(cand)
            used_diffs.update(new_diffs)
            res = _bt(cand + 1)
            if res is not None:
                return res
            chosen.pop()
            for d in new_diffs:
                used_diffs.remove(d)
        return None

    return _bt(1)


def _search_modular_inverse_table(modulus: int) -> dict[int, int] | None:
    """Construct exact multiplicative inverse table for every unit in (Z / mZ)*."""
    if modulus < 2 or modulus > 512:
        return None
    table: dict[int, int] = {}
    for a in range(1, modulus):
        if math.gcd(a, modulus) == 1:
            table[a] = pow(a, -1, modulus)
    return table if table else None


# ---------------------------------------------------------------------------
# Core Data Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DiscoverySeed:
    """Explicit executable research seed problem for autonomous discovery."""

    seed_id: str
    domain: str  # number_theory | combinatorics | algebra | protocol_invariant | constructive | sdmem_mined
    title: str
    description: str = ""
    free_vars: tuple[str, ...] = ("n",)
    observations: tuple[dict[str, Any], ...] = ()
    target_expr: str = ""  # optional ground-truth reference evaluator over free_vars for unseen domain testing
    domain_ranges: dict[str, tuple[int, int]] = field(default_factory=dict)
    extra_cases: tuple[dict[str, Any], ...] = ()
    baseline_bound_expr: str = ""
    bound_direction: str = "exact_identity"  # exact_identity | tighter_upper | tighter_lower | divisibility | invariant | constructive_witness
    constructive_spec: dict[str, Any] = field(default_factory=dict)
    exhaustive_limit: int = 600
    seed_concepts: tuple[str, ...] = ()
    z3_enabled: bool = True
    lean_source: str = ""


@dataclass(frozen=True)
class ExtractedPattern:
    """Structural regularity mined by Stage 1 (Pattern Compressor)."""

    pattern_id: str
    seed_id: str
    kind: str  # identity | tighter_upper_bound | tighter_lower_bound | divisibility | protocol_invariant | constructive_witness
    formula_expr: str
    predicate_expr: str
    free_vars: tuple[str, ...]
    support_count: int
    mdl_ratio: float
    source: str  # newton_poly | bivariate_poly | modular_gcd | bound_envelope | exp_bitlen | protocol_scan | constructive_bt | archive_lemma
    cited_discoveries: tuple[str, ...] = ()
    witness_obj: Any = None
    python_check_code: str = ""
    sub_ops: tuple[str, ...] = ()
    summary: str = ""


@dataclass(frozen=True)
class CandidateConjecture:
    """Explicit, executable conjecture synthesized by Stage 2 (Conjecture Proposer)."""

    conjecture_id: str
    seed_id: str
    kind: str
    expression: str  # executable boolean predicate expression
    formula_expr: str  # closed-form / bound / witness expression
    free_vars: tuple[str, ...]
    ast_signature: str
    sub_ops: tuple[str, ...]
    vsa_binding_hex: str  # 128-byte Episode-VSA binding
    hrm_steps: int
    hrm_score: float
    proposer_node: str
    cited_discoveries: tuple[str, ...] = ()
    baseline_bound_expr: str = ""
    witness_obj: Any = None
    python_check_code: str = ""
    lean_source: str = ""
    smt_query: str = ""
    strict_improvement_required: bool = False
    signature_envelope: dict[str, Any] | None = None

    def signing_body(self) -> dict[str, Any]:
        return {
            "role": "proposer",
            "conjecture_id": self.conjecture_id,
            "seed_id": self.seed_id,
            "kind": self.kind,
            "expression": self.expression,
            "formula_expr": self.formula_expr,
            "ast_signature": self.ast_signature,
            "proposer_node": self.proposer_node,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "conjecture_id": self.conjecture_id,
            "seed_id": self.seed_id,
            "kind": self.kind,
            "expression": self.expression,
            "formula_expr": self.formula_expr,
            "free_vars": list(self.free_vars),
            "ast_signature": self.ast_signature,
            "sub_ops": list(self.sub_ops),
            "vsa_binding_hex": self.vsa_binding_hex,
            "hrm_steps": self.hrm_steps,
            "hrm_score": round(float(self.hrm_score), 5),
            "proposer_node": self.proposer_node,
            "cited_discoveries": list(self.cited_discoveries),
            "baseline_bound_expr": self.baseline_bound_expr,
            "strict_improvement_required": self.strict_improvement_required,
            "signed": self.signature_envelope is not None,
        }


@dataclass(frozen=True)
class FalsificationVerdict:
    """Outcome of Stage 3 (Adversarial Falsifier — Falsify-First)."""

    conjecture_id: str
    ast_signature: str
    expression: str
    refuted: bool
    cases_tested: int
    counterexample: dict[str, Any] | None
    reason: str
    strategy_used: str
    falsifier_node: str
    elapsed_ms: float
    negative_constraint_hash: str = ""
    ttt_updated: bool = False
    signature_envelope: dict[str, Any] | None = None

    def signing_body(self) -> dict[str, Any]:
        return {
            "role": "falsifier",
            "conjecture_id": self.conjecture_id,
            "ast_signature": self.ast_signature,
            "refuted": self.refuted,
            "cases_tested": self.cases_tested,
            "reason": self.reason,
            "falsifier_node": self.falsifier_node,
            "negative_constraint_hash": self.negative_constraint_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "conjecture_id": self.conjecture_id,
            "ast_signature": self.ast_signature,
            "expression": self.expression,
            "refuted": self.refuted,
            "cases_tested": self.cases_tested,
            "counterexample": dict(self.counterexample) if self.counterexample is not None else None,
            "reason": self.reason,
            "strategy_used": self.strategy_used,
            "falsifier_node": self.falsifier_node,
            "elapsed_ms": round(float(self.elapsed_ms), 3),
            "negative_constraint_hash": self.negative_constraint_hash,
            "ttt_updated": self.ttt_updated,
            "signed": self.signature_envelope is not None,
        }


@dataclass(frozen=True)
class FormalVerificationVerdict:
    """Outcome of Stage 4 (Deterministic Formal Verifier — No Execution, No Publish)."""

    conjecture_id: str
    verified: bool
    backend: str
    proof_method: str
    cases_verified: int
    witness: dict[str, Any]
    proof_hash: str
    external_backends_checked: dict[str, dict[str, Any]]
    verifier_node: str
    elapsed_ms: float
    failure_reason: str = ""
    signature_envelope: dict[str, Any] | None = None

    def signing_body(self) -> dict[str, Any]:
        return {
            "role": "verifier",
            "conjecture_id": self.conjecture_id,
            "verified": self.verified,
            "backend": self.backend,
            "proof_method": self.proof_method,
            "cases_verified": self.cases_verified,
            "proof_hash": self.proof_hash,
            "verifier_node": self.verifier_node,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "conjecture_id": self.conjecture_id,
            "verified": self.verified,
            "backend": self.backend,
            "proof_method": self.proof_method,
            "cases_verified": self.cases_verified,
            "witness": dict(self.witness),
            "proof_hash": self.proof_hash,
            "external_backends_checked": dict(self.external_backends_checked),
            "verifier_node": self.verifier_node,
            "elapsed_ms": round(float(self.elapsed_ms), 3),
            "failure_reason": self.failure_reason,
            "signed": self.signature_envelope is not None,
        }


@dataclass(frozen=True)
class VerifiedDiscoveryRecord:
    """Immutable, hash-chained, machine-verified record in ``DiscoveryArchive``."""

    discovery_id: str
    seed_id: str
    domain: str
    title: str
    kind: str
    expression: str
    formula_expr: str
    free_vars: tuple[str, ...]
    ast_signature: str
    sub_ops: tuple[str, ...]
    cited_discoveries: tuple[str, ...]
    baseline_bound_expr: str
    proof_hash: str
    backend: str
    proof_method: str
    cases_verified: int
    falsification_cases_survived: int
    witness: dict[str, Any]
    anchor_30b_hex: str
    anchor_id: str
    vsa_binding_hex: str
    promoted_primitive_id: str
    surprise_score: float
    mdl_gain: float
    proposer_node: str
    falsifier_node: str
    verifier_node: str
    created_at: float
    hlc_seq: int
    prev_hash: str
    content_hash: str
    verdict_signatures: dict[str, Any] = field(default_factory=dict)

    def core_body(self) -> dict[str, Any]:
        return {
            "discovery_id": self.discovery_id,
            "seed_id": self.seed_id,
            "domain": self.domain,
            "title": self.title,
            "kind": self.kind,
            "expression": self.expression,
            "formula_expr": self.formula_expr,
            "free_vars": list(self.free_vars),
            "ast_signature": self.ast_signature,
            "sub_ops": list(self.sub_ops),
            "cited_discoveries": list(self.cited_discoveries),
            "baseline_bound_expr": self.baseline_bound_expr,
            "proof_hash": self.proof_hash,
            "backend": self.backend,
            "proof_method": self.proof_method,
            "cases_verified": self.cases_verified,
            "falsification_cases_survived": self.falsification_cases_survived,
            "witness": self.witness,
            "anchor_30b_hex": self.anchor_30b_hex,
            "anchor_id": self.anchor_id,
            "vsa_binding_hex": self.vsa_binding_hex,
            "promoted_primitive_id": self.promoted_primitive_id,
            "surprise_score": round(float(self.surprise_score), 4),
            "mdl_gain": round(float(self.mdl_gain), 4),
            "proposer_node": self.proposer_node,
            "falsifier_node": self.falsifier_node,
            "verifier_node": self.verifier_node,
            "prev_hash": self.prev_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        d = self.core_body()
        d["created_at"] = round(float(self.created_at), 3)
        d["hlc_seq"] = self.hlc_seq
        d["content_hash"] = self.content_hash
        d["verdict_signatures"] = dict(self.verdict_signatures)
        return d

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VerifiedDiscoveryRecord:
        rec = cls(
            discovery_id=str(data["discovery_id"]),
            seed_id=str(data["seed_id"]),
            domain=str(data["domain"]),
            title=str(data["title"]),
            kind=str(data["kind"]),
            expression=str(data["expression"]),
            formula_expr=str(data["formula_expr"]),
            free_vars=tuple(str(v) for v in data.get("free_vars", ())),
            ast_signature=str(data["ast_signature"]),
            sub_ops=tuple(str(o) for o in data.get("sub_ops", ())),
            cited_discoveries=tuple(str(c) for c in data.get("cited_discoveries", ())),
            baseline_bound_expr=str(data.get("baseline_bound_expr", "")),
            proof_hash=str(data["proof_hash"]),
            backend=str(data["backend"]),
            proof_method=str(data["proof_method"]),
            cases_verified=int(data["cases_verified"]),
            falsification_cases_survived=int(data.get("falsification_cases_survived", 0)),
            witness=dict(data.get("witness", {})),
            anchor_30b_hex=str(data["anchor_30b_hex"]),
            anchor_id=str(data["anchor_id"]),
            vsa_binding_hex=str(data.get("vsa_binding_hex", "")),
            promoted_primitive_id=str(data.get("promoted_primitive_id", "")),
            surprise_score=float(data.get("surprise_score", 0.0)),
            mdl_gain=float(data.get("mdl_gain", 0.0)),
            proposer_node=str(data.get("proposer_node", "node-local")),
            falsifier_node=str(data.get("falsifier_node", "node-local")),
            verifier_node=str(data.get("verifier_node", "node-local")),
            created_at=float(data.get("created_at", 0.0)),
            hlc_seq=int(data.get("hlc_seq", 0)),
            prev_hash=str(data.get("prev_hash", "")),
            content_hash=str(data["content_hash"]),
            verdict_signatures=dict(data.get("verdict_signatures", {})),
        )
        expected = _sha256_canonical(rec.core_body())
        if rec.content_hash != expected:
            raise ValueError(f"VerifiedDiscoveryRecord content_hash mismatch for {rec.discovery_id}")
        raw_anc = bytes.fromhex(rec.anchor_30b_hex)
        if len(raw_anc) != 30:
            raise ValueError(f"Discovery 30B anchor must be 30 bytes, got {len(raw_anc)}")
        HippocampalAnchor.from_bytes(raw_anc)  # validates CRC-16-CCITT
        return rec


@dataclass(frozen=True)
class DiscoveryTickReport:
    """Summary emitted after one bounded autonomous discovery tick."""

    seed_id: str
    patterns_mined: int
    candidates_proposed: int
    skipped_negative: int
    falsified_count: int
    verified_count: int
    published: tuple[VerifiedDiscoveryRecord, ...]
    refutations: tuple[FalsificationVerdict, ...]
    verifications: tuple[FormalVerificationVerdict, ...]
    promoted_primitives: tuple[str, ...]
    ttt_negative_updates: int
    budget_exhausted: bool
    elapsed_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed_id": self.seed_id,
            "patterns_mined": self.patterns_mined,
            "candidates_proposed": self.candidates_proposed,
            "skipped_negative": self.skipped_negative,
            "falsified_count": self.falsified_count,
            "verified_count": self.verified_count,
            "published": [r.to_dict() for r in self.published],
            "refutations": [f.to_dict() for f in self.refutations],
            "promoted_primitives": list(self.promoted_primitives),
            "ttt_negative_updates": self.ttt_negative_updates,
            "budget_exhausted": self.budget_exhausted,
            "elapsed_ms": round(float(self.elapsed_ms), 3),
        }


@dataclass(frozen=True)
class MeshDiscoveryReport:
    """Outcome of a 3-node specialized discovery cycle (Proposer -> Falsifier -> Verifier)."""

    seed_id: str
    proposer_node: str
    falsifier_node: str
    verifier_node: str
    proposed_count: int
    falsified_count: int
    verified_count: int
    signature_rejections: int
    published: tuple[VerifiedDiscoveryRecord, ...]
    refutations: tuple[FalsificationVerdict, ...]
    merged_to_nodes: tuple[str, ...]
    elapsed_ms: float


# ---------------------------------------------------------------------------
# Persistent Discovery Archive (JSONL + SDMEM001 v2 + 30B Anchor Slab)
# ---------------------------------------------------------------------------


class DiscoveryArchive:
    """Append-only, hash-chained archive of machine-verified discoveries & negative constraints.

    Persists:
    - ``discoveries.jsonl`` — append-only hash-chained verified records
    - ``negative_constraints.jsonl`` — append-only refuted AST signatures + counterexamples
    - ``discovery_anchors.sd30`` — raw 30-byte CRC-16 ``HippocampalAnchor`` digest slab
    - ``discoveries.sdmem`` — atomic ``SDMEM001`` v2 mmap index mounted in ``MultiShardMemoryPool``
    """

    def __init__(
        self,
        archive_dir: str | Path | None = None,
        *,
        node_id: str = "node-local",
        memory_pool: MultiShardMemoryPool | None = None,
        shard_num_subkeys: int = 16,
    ) -> None:
        self.archive_dir = Path(archive_dir) if archive_dir is not None else None
        self.node_id = node_id
        self.memory_pool = memory_pool
        self.shard_num_subkeys = max(8, int(shard_num_subkeys))
        self.shard_id = f"discovery-{node_id}"
        self._records: list[VerifiedDiscoveryRecord] = []
        self._by_id: dict[str, VerifiedDiscoveryRecord] = {}
        self._by_ast_sig: dict[str, VerifiedDiscoveryRecord] = {}
        self._negatives: dict[str, dict[str, Any]] = {}
        self._hlc_seq: int = 0
        self._chain_head: str = "0" * 64
        if self.archive_dir is not None:
            self.load()

    @property
    def jsonl_path(self) -> Path | None:
        return self.archive_dir / "discoveries.jsonl" if self.archive_dir is not None else None

    @property
    def negatives_path(self) -> Path | None:
        return self.archive_dir / "negative_constraints.jsonl" if self.archive_dir is not None else None

    @property
    def anchors_path(self) -> Path | None:
        return self.archive_dir / "discovery_anchors.sd30" if self.archive_dir is not None else None

    @property
    def sdmem_path(self) -> Path | None:
        return self.archive_dir / "discoveries.sdmem" if self.archive_dir is not None else None

    def __len__(self) -> int:
        return len(self._records)

    @property
    def chain_head(self) -> str:
        return self._chain_head

    @property
    def negative_count(self) -> int:
        return len(self._negatives)

    def next_seq(self) -> int:
        self._hlc_seq += 1
        return self._hlc_seq

    def all_records(self) -> tuple[VerifiedDiscoveryRecord, ...]:
        return tuple(self._records)

    def has_verified_signature(self, ast_sig: str) -> bool:
        return ast_sig in self._by_ast_sig

    def has_negative(self, ast_sig: str) -> bool:
        return ast_sig in self._negatives

    def get_negative(self, ast_sig: str) -> dict[str, Any] | None:
        item = self._negatives.get(ast_sig)
        return dict(item) if item is not None else None

    def verify_chain(self) -> bool:
        """Verify tamper-evident hash chain and 30B CRC-16 anchors across all records."""
        prev = "0" * 64
        for rec in self._records:
            if rec.prev_hash != prev:
                return False
            if _sha256_canonical(rec.core_body()) != rec.content_hash:
                return False
            if len(rec.proof_hash) != 64:
                return False
            raw = bytes.fromhex(rec.anchor_30b_hex)
            if len(raw) != 30:
                return False
            HippocampalAnchor.from_bytes(raw)
            prev = rec.content_hash
        return prev == self._chain_head

    def _rebuild_sdmem_index(self) -> None:
        if self.sdmem_path is None or not self._records:
            return
        self.archive_dir.mkdir(parents=True, exist_ok=True)  # type: ignore[union-attr]
        writer = StreamingShardWriter(
            self.sdmem_path,
            num_subkeys=self.shard_num_subkeys,
            key_dim=64,
            value_dim=64,
            seed=251205,
        )
        try:
            for rec in self._records:
                key_text = f"{rec.domain} {rec.title} {rec.kind} {rec.formula_expr} {rec.expression}"
                val_text = f"{rec.expression} | proof={rec.proof_hash[:16]} | method={rec.proof_method}"
                writer.write_text_record(
                    rec.discovery_id,
                    key_text,
                    val_text,
                    salience=max(0.5, min(2.0, rec.surprise_score + 0.5)),
                    metadata={
                        "discovery_id": rec.discovery_id,
                        "seed_id": rec.seed_id,
                        "domain": rec.domain,
                        "title": rec.title,
                        "expression": rec.expression,
                        "formula_expr": rec.formula_expr,
                        "proof_hash": rec.proof_hash,
                        "anchor_id": rec.anchor_id,
                        "summary": f"[{rec.domain}] {rec.title}: {rec.expression} (proof {rec.proof_hash[:12]})",
                    },
                )
            entry = writer.finalize()
        except Exception:
            writer.abort()
            raise
        if self.memory_pool is not None:
            self.memory_pool.mount_shard(
                self.shard_id,
                self.sdmem_path,
                expected_sha256=entry.sha256,
                domain="discovery",
            )

    def append(self, record: VerifiedDiscoveryRecord) -> bool:
        """Append a machine-verified record (fail-closed if proof/hash/anchor invalid)."""
        if not record.proof_hash or len(record.proof_hash) != 64:
            raise ValueError("Refusing to archive discovery without deterministic 64-hex proof_hash")
        if record.cases_verified < 1 and "symbolic" not in record.proof_method and "modular" not in record.proof_method:
            raise ValueError("Refusing to archive unexecuted discovery (cases_verified < 1)")
        raw_anc = bytes.fromhex(record.anchor_30b_hex)
        if len(raw_anc) != 30:
            raise ValueError("Discovery record must carry a valid 30B HippocampalAnchor digest")
        HippocampalAnchor.from_bytes(raw_anc)

        # Idempotent by discovery_id or canonical ast_signature
        if record.discovery_id in self._by_id or record.ast_signature in self._by_ast_sig:
            return False

        # Re-link prev_hash & content_hash cleanly onto this archive's append-only chain
        linked = VerifiedDiscoveryRecord(
            discovery_id=record.discovery_id,
            seed_id=record.seed_id,
            domain=record.domain,
            title=record.title,
            kind=record.kind,
            expression=record.expression,
            formula_expr=record.formula_expr,
            free_vars=record.free_vars,
            ast_signature=record.ast_signature,
            sub_ops=record.sub_ops,
            cited_discoveries=record.cited_discoveries,
            baseline_bound_expr=record.baseline_bound_expr,
            proof_hash=record.proof_hash,
            backend=record.backend,
            proof_method=record.proof_method,
            cases_verified=record.cases_verified,
            falsification_cases_survived=record.falsification_cases_survived,
            witness=record.witness,
            anchor_30b_hex=record.anchor_30b_hex,
            anchor_id=record.anchor_id,
            vsa_binding_hex=record.vsa_binding_hex,
            promoted_primitive_id=record.promoted_primitive_id,
            surprise_score=record.surprise_score,
            mdl_gain=record.mdl_gain,
            proposer_node=record.proposer_node,
            falsifier_node=record.falsifier_node,
            verifier_node=record.verifier_node,
            created_at=record.created_at,
            hlc_seq=max(record.hlc_seq, self.next_seq()),
            prev_hash=self._chain_head,
            content_hash="",
            verdict_signatures=record.verdict_signatures,
        )
        ch = _sha256_canonical(linked.core_body())
        final_rec = VerifiedDiscoveryRecord(**{**linked.__dict__, "content_hash": ch})

        self._records.append(final_rec)
        self._by_id[final_rec.discovery_id] = final_rec
        self._by_ast_sig[final_rec.ast_signature] = final_rec
        self._chain_head = final_rec.content_hash

        if self.archive_dir is not None:
            self.archive_dir.mkdir(parents=True, exist_ok=True)
            assert self.jsonl_path is not None and self.anchors_path is not None
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(final_rec.to_dict(), ensure_ascii=False) + "\n")
            with self.anchors_path.open("ab") as afh:
                afh.write(raw_anc)
            self._rebuild_sdmem_index()
        return True

    def record_negative(self, verdict: FalsificationVerdict) -> bool:
        """Persist a refuted conjecture signature + counterexample to avoid repeat work."""
        if not verdict.refuted or not verdict.ast_signature:
            return False
        if verdict.ast_signature in self._negatives:
            return False
        entry = {
            "ast_signature": verdict.ast_signature,
            "conjecture_id": verdict.conjecture_id,
            "expression": verdict.expression,
            "reason": verdict.reason,
            "strategy_used": verdict.strategy_used,
            "counterexample": verdict.counterexample,
            "falsifier_node": verdict.falsifier_node,
            "negative_constraint_hash": verdict.negative_constraint_hash,
            "recorded_at": round(time.time(), 3),
        }
        self._negatives[verdict.ast_signature] = entry
        if self.negatives_path is not None:
            self.archive_dir.mkdir(parents=True, exist_ok=True)  # type: ignore[union-attr]
            with self.negatives_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return True

    def load(self) -> int:
        """Reload verified archive JSONL, negative constraints, and mount SDMEM001 shard."""
        self._records.clear()
        self._by_id.clear()
        self._by_ast_sig.clear()
        self._negatives.clear()
        self._hlc_seq = 0
        self._chain_head = "0" * 64

        if self.jsonl_path is not None and self.jsonl_path.exists():
            for line in self.jsonl_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                rec = VerifiedDiscoveryRecord.from_dict(json.loads(line))
                if rec.prev_hash != self._chain_head:
                    raise ValueError(f"DiscoveryArchive hash chain break at {rec.discovery_id}")
                self._records.append(rec)
                self._by_id[rec.discovery_id] = rec
                self._by_ast_sig[rec.ast_signature] = rec
                self._chain_head = rec.content_hash
                self._hlc_seq = max(self._hlc_seq, rec.hlc_seq)

        if self.negatives_path is not None and self.negatives_path.exists():
            for line in self.negatives_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                item = json.loads(line)
                sig = str(item.get("ast_signature", ""))
                if sig:
                    self._negatives[sig] = item

        if self.sdmem_path is not None and self.sdmem_path.exists() and self.memory_pool is not None:
            self.memory_pool.mount_shard(self.shard_id, self.sdmem_path, domain="discovery")
        elif self._records and self.sdmem_path is not None:
            self._rebuild_sdmem_index()
        return len(self._records)

    def query(self, text: str, *, top_k: int = 5, domain: str = "") -> list[VerifiedDiscoveryRecord]:
        """Retrieve relevant prior verified discoveries via SDMEM001 shard + token overlap."""
        if not self._records:
            return []
        scores: dict[str, float] = {}
        if self.memory_pool is not None and len(self.memory_pool) > 0:
            res = self.memory_pool.query_text(text, top_k=max(top_k, 5), probe_k=8)
            for hit in res.hits:
                did = str((hit.metadata or {}).get("discovery_id") or hit.concept_id)
                if did in self._by_id:
                    scores[did] = max(scores.get(did, 0.0), float(hit.similarity) + 0.25)
        q_toks = set(extract_concept_tokens(text))
        for rec in self._records:
            r_toks = set(extract_concept_tokens(f"{rec.domain} {rec.title} {rec.kind} {rec.formula_expr}"))
            overlap = len(q_toks & r_toks) / max(1, len(q_toks | r_toks)) if q_toks else 0.0
            dom_bonus = 0.35 if (domain and rec.domain == domain) else 0.0
            total = scores.get(rec.discovery_id, 0.0) + overlap + dom_bonus
            if total > 0.0 or not q_toks:
                scores[rec.discovery_id] = total
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
        return [self._by_id[did] for did, _ in ranked if did in self._by_id]

    def export_verified_bundle(self) -> dict[str, Any]:
        return {
            "schema": "secdogie.discovery_bundle.v1",
            "node_id": self.node_id,
            "chain_head": self._chain_head,
            "records": [r.to_dict() for r in self._records],
            "negatives": list(self._negatives.values()),
        }

    def merge_verified_bundle(
        self,
        bundle: Mapping[str, Any],
        *,
        require_did_signatures: bool = False,
        allowed_dids: set[str] | None = None,
    ) -> dict[str, int]:
        """Merge ONLY verified discovery records + negative constraints from a peer bundle."""
        added_records = 0
        rejected_records = 0
        added_negatives = 0
        for raw in bundle.get("records", ()):
            try:
                rec = VerifiedDiscoveryRecord.from_dict(raw)
            except (ValueError, KeyError, TypeError):
                rejected_records += 1
                continue
            if require_did_signatures:
                sigs = rec.verdict_signatures or {}
                v_env = sigs.get("verifier")
                if not v_env or not allowed_dids or verify_payload is None or Allowlist is None:
                    rejected_records += 1
                    continue
                ok, signer = verify_payload(v_env, allowlist=Allowlist(allowed_dids))
                if not ok or not signer or not v_env.get("verified"):
                    rejected_records += 1
                    continue
            if self.append(rec):
                added_records += 1
        for neg in bundle.get("negatives", ()):
            sig = str(neg.get("ast_signature", ""))
            if sig and sig not in self._negatives:
                fv = FalsificationVerdict(
                    conjecture_id=str(neg.get("conjecture_id", "")),
                    ast_signature=sig,
                    expression=str(neg.get("expression", "")),
                    refuted=True,
                    cases_tested=1,
                    counterexample=neg.get("counterexample"),
                    reason=str(neg.get("reason", "peer_refutation")),
                    strategy_used=str(neg.get("strategy_used", "peer_sync")),
                    falsifier_node=str(neg.get("falsifier_node", "peer")),
                    elapsed_ms=0.0,
                    negative_constraint_hash=str(neg.get("negative_constraint_hash", "")),
                )
                if self.record_negative(fv):
                    added_negatives += 1
        return {
            "added_records": added_records,
            "rejected_records": rejected_records,
            "added_negatives": added_negatives,
        }


# ---------------------------------------------------------------------------
# Autonomous Discovery Engine (4-stage closed loop + 3-node role split)
# ---------------------------------------------------------------------------


def _sign_if_possible(identity: Any | None, body: dict[str, Any]) -> dict[str, Any] | None:
    if identity is None or sign_payload is None:
        return None
    return sign_payload(identity, body)


def _verify_envelope(
    envelope: dict[str, Any] | None,
    expected_body: Mapping[str, Any],
    *,
    allowed_dids: set[str] | None = None,
) -> tuple[bool, str]:
    if envelope is None:
        return False, "missing_signature"
    if not allowed_dids:
        return False, "empty_allowlist"
    if verify_payload is None or Allowlist is None:
        return False, "identity_module_unavailable"
    ok, signer_did = verify_payload(envelope, allowlist=Allowlist(allowed_dids))
    if not ok or not signer_did:
        return False, "invalid_signature"
    for k, v in expected_body.items():
        if envelope.get(k) != v:
            return False, f"body_mismatch:{k}"
    return True, signer_did


class AutonomousDiscoveryEngine:
    """24/7 machine-verified autonomous discovery engine wired into SecDogie's cortex."""

    def __init__(
        self,
        *,
        node_id: str = "node-local",
        archive_dir: str | Path | None = None,
        archive: DiscoveryArchive | None = None,
        memory_pool: MultiShardMemoryPool | None = None,
        abstractions: AbstractionLibrary | None = None,
        quantizer: RVQ16KQuantizer | None = None,
        ppr_graph: HippoPPRGraph | None = None,
        hrm: HRMRecurrentCore | None = None,
        mupc_net: MuPCNetwork | None = None,
        ttt: AgenticTTTEngine | None = None,
        limits: SandboxLimits | None = None,
        identity: Any | None = None,
        seed: int = 251205,
    ) -> None:
        self.node_id = node_id
        self.memory_pool = memory_pool if memory_pool is not None else MultiShardMemoryPool()
        if abstractions is None:
            from secdogie_citadel.mind.abstraction_library import AbstractionLibrary as _AbsLib

            self.abstractions: AbstractionLibrary = _AbsLib(node_id=node_id)
        else:
            self.abstractions = abstractions
        self.quantizer = quantizer or RVQ16KQuantizer(codebook_size=64, seed=16384)
        self.ppr_graph = ppr_graph if ppr_graph is not None else HippoPPRGraph()
        self.hrm = hrm or HRMRecurrentCore(dim=_FEATURE_DIM, min_steps=2, max_steps=10, seed=seed)
        self.mupc_net = mupc_net or MuPCNetwork([_FEATURE_DIM, 32, 2], seed=seed)
        self.ttt = ttt or AgenticTTTEngine(
            self.mupc_net,
            policy=TTTPolicy(
                surprise_threshold=0.05,
                max_local_steps=4,
                local_lr=0.14,
                trust_region_clip=0.30,
                max_fast_norm=3.0,
            ),
        )
        self.limits = limits or SandboxLimits(
            timeout_s=2.5,
            cpu_seconds=2,
            memory_mb=256,
            max_ast_nodes=320,
        )
        self.identity = identity
        self.archive = archive or DiscoveryArchive(
            archive_dir,
            node_id=node_id,
            memory_pool=self.memory_pool,
        )
        self._seed_queue: list[DiscoverySeed] = []
        self._cycle_counter: int = 0
        self._ttt_negative_updates: int = 0

    @property
    def pending_seeds(self) -> tuple[DiscoverySeed, ...]:
        return tuple(self._seed_queue)

    @property
    def ttt_negative_updates(self) -> int:
        return self._ttt_negative_updates

    def enqueue_seed(self, seed: DiscoverySeed) -> None:
        self._seed_queue.append(seed)

    def _candidate_vec(self, expr: str, kind: str, domain: str) -> np.ndarray:
        return encode_task_vector(f"{domain} {kind} {expr}", dim=_FEATURE_DIM)

    # ------------------------------------------------------------------
    # Stage 1: Pattern Compressor
    # ------------------------------------------------------------------

    def _mine_ambient_seed(self) -> DiscoverySeed | None:
        """Synthesize a bounded research seed from existing DreamCoder / archive records."""
        recs = self.archive.all_records()
        if recs:
            # Look for a verified exact identity over integer n and test parity/divisibility
            for rec in reversed(recs):
                if rec.free_vars == ("n",) and rec.kind == "identity" and rec.formula_expr:
                    obs = []
                    for n_val in range(0, 12):
                        try:
                            val = eval_safe_expr(rec.formula_expr, {"n": n_val}, limits=self.limits)
                        except Exception:
                            obs = []
                            break
                        if isinstance(val, int) and not isinstance(val, bool):
                            obs.append({"n": n_val, "target": 2 * val})
                    if len(obs) >= 8:
                        return DiscoverySeed(
                            seed_id=f"ambient-double-{rec.discovery_id[:8]}",
                            domain=rec.domain,
                            title=f"Scaled parity consequence of {rec.title}",
                            free_vars=("n",),
                            observations=tuple(obs),
                            target_expr=f"2 * ({rec.formula_expr})",
                            domain_ranges={"n": (0, 60)},
                            bound_direction="divisibility",
                            seed_concepts=(rec.domain, rec.title, rec.formula_expr),
                        )
        # Fallback: inspect mounted SDMEM001 shards or DreamCoder trace lengths
        if len(self.abstractions) > 0 or len(self.memory_pool) > 0:
            obs = tuple({"n": k, "target": k * (k - 1) // 2} for k in range(1, 10))
            return DiscoverySeed(
                seed_id=f"ambient-mesh-edges-{self._cycle_counter + 1}",
                domain="combinatorics",
                title="Complete peer mesh undirected link count",
                free_vars=("n",),
                observations=obs,
                target_expr="(n * (n - 1)) // 2",
                domain_ranges={"n": (0, 80)},
                baseline_bound_expr="n * n",
                bound_direction="tighter_upper",
                seed_concepts=("mesh", "edges", "combinatorics"),
            )
        return None

    def compress_patterns(self, seed: DiscoverySeed) -> list[ExtractedPattern]:
        """Stage 1: Mine recurring structural/algebraic/combinatorial regularities."""
        patterns: list[ExtractedPattern] = []
        seen_pred: set[str] = set()

        def _add(pat: ExtractedPattern) -> None:
            sig = _canonical_ast_signature(pat.predicate_expr)
            if sig and sig not in seen_pred:
                seen_pred.add(sig)
                patterns.append(pat)

        # Cite relevant prior verified discoveries via SDMEM001 v2 shard + token overlap
        query_str = " ".join([seed.domain, seed.title, seed.description, *seed.seed_concepts])
        prior_hits = self.archive.query(query_str, top_k=3, domain=seed.domain)
        cited = tuple(r.discovery_id for r in prior_hits if r.seed_id != seed.seed_id)

        # Also query mounted external SDMEM001 shards for concept grounding
        sdmem_concepts: list[str] = []
        if len(self.memory_pool) > 0:
            mres = self.memory_pool.query_text(query_str, top_k=3, probe_k=8)
            for h in mres.hits:
                if h.similarity >= 0.25:
                    sdmem_concepts.append(h.concept_id)

        obs = seed.observations
        fvars = seed.free_vars
        ref_lhs = seed.target_expr.strip() if seed.target_expr.strip() else "target"

        # A) Constructive witness mining (Golomb/Sidon set, modular inverse table, etc.)
        if seed.bound_direction == "constructive_witness" or seed.constructive_spec:
            spec = seed.constructive_spec
            ctype = str(spec.get("type", ""))
            if ctype == "sidon_set":
                sz = int(spec.get("size", 5))
                cap = int(spec.get("max_elem", 12))
                wit = _search_sidon_set(sz, cap, time_budget_sec=0.6)
                if wit is not None:
                    # Also try tightening max_elem further!
                    best = wit
                    while best[-1] > sz - 1:
                        tighter = _search_sidon_set(sz, best[-1] - 1, time_budget_sec=0.25)
                        if tighter is None:
                            break
                        best = tighter
                    py_code = (
                        f"WITNESS = {best!r}\n"
                        "def verify_witness(s):\n"
                        f"    if len(s) != {sz}:\n"
                        "        return False\n"
                        f"    if any((not isinstance(x, int)) or x < 0 or x > {cap} for x in s):\n"
                        "        return False\n"
                        "    if sorted(set(s)) != list(s):\n"
                        "        return False\n"
                        "    sums = [s[i] + s[j] for i in range(len(s)) for j in range(i, len(s))]\n"
                        "    return len(sums) == len(set(sums))\n"
                    )
                    pred = (
                        f"len({best!r}) == {sz} and max({best!r}) <= {cap} and "
                        f"all({best!r}[i] < {best!r}[i + 1] for i in range({sz - 1}))"
                    )
                    _add(
                        ExtractedPattern(
                            pattern_id=_blake_hex(f"sidon:{best}", person=b"sd-dpat", digest_size=8),
                            seed_id=seed.seed_id,
                            kind="constructive_witness",
                            formula_expr=repr(best),
                            predicate_expr=pred,
                            free_vars=(),
                            support_count=sz * (sz + 1) // 2,
                            mdl_ratio=round(max(1.2, (cap + 1) / max(1, best[-1])), 3),
                            source="constructive_bt",
                            cited_discoveries=cited,
                            witness_obj={"sidon_set": best, "length": best[-1], "size": sz, "cap": cap},
                            python_check_code=py_code,
                            sub_ops=("sidon_construct", "pairwise_sum_distinct", "length_minimize"),
                            summary=f"Optimal Sidon set / Golomb ruler G({sz})={best} (length {best[-1]} <= {cap})",
                        )
                    )
            elif ctype == "modinv_table":
                mod = int(spec.get("modulus", 15))
                table = _search_modular_inverse_table(mod)
                if table is not None:
                    pairs = sorted(table.items())
                    py_code = (
                        "import math\n"
                        f"MOD = {mod}\n"
                        f"INV_TABLE = {table!r}\n"
                        "def verify_witness(tbl):\n"
                        "    units = [a for a in range(1, MOD) if math.gcd(a, MOD) == 1]\n"
                        "    if sorted(tbl.keys()) != units:\n"
                        "        return False\n"
                        "    return all(1 <= tbl[a] < MOD and (a * tbl[a]) % MOD == 1 for a in units)\n"
                    )
                    pred = f"all((a * b) % {mod} == 1 and gcd(a, {mod}) == 1 for a, b in {pairs!r})"
                    _add(
                        ExtractedPattern(
                            pattern_id=_blake_hex(f"modinv:{mod}", person=b"sd-dpat", digest_size=8),
                            seed_id=seed.seed_id,
                            kind="constructive_witness",
                            formula_expr=repr(table),
                            predicate_expr=pred,
                            free_vars=(),
                            support_count=len(table),
                            mdl_ratio=round(max(1.2, mod / 2.0), 3),
                            source="constructive_bt",
                            cited_discoveries=cited,
                            witness_obj={"modulus": mod, "phi": len(table), "table": table},
                            python_check_code=py_code,
                            sub_ops=("gcd_unit_filter", "modinv_construct", "ring_identity_check"),
                            summary=f"Complete multiplicative inverse table mod {mod} (phi={len(table)})",
                        )
                    )

        # B) Univariate integer observations
        if len(fvars) == 1 and obs:
            v = fvars[0]
            xs: list[int] = []
            ys: list[int] = []
            for row in obs:
                if v in row and "target" in row:
                    xv, yv = row[v], row["target"]
                    if isinstance(xv, int) and not isinstance(xv, bool) and isinstance(yv, int) and not isinstance(yv, bool):
                        xs.append(xv)
                        ys.append(yv)

            if len(xs) >= 3:
                # 1. Exact Newton rational polynomial fit (with overdetermined holdout check)
                poly = _fit_exact_univariate_poly(xs, ys, max_degree=4)
                if poly is not None:
                    fexpr = _format_univariate_poly(v, poly)
                    raw_len = max(1, len(obs) * 2)
                    mdl = round(raw_len / max(1, _ast_node_count(fexpr) * 0.25), 3)
                    if seed.bound_direction == "tighter_upper" and seed.baseline_bound_expr:
                        _add(
                            ExtractedPattern(
                                pattern_id=_blake_hex(f"up:{fexpr}", person=b"sd-dpat", digest_size=8),
                                seed_id=seed.seed_id,
                                kind="tighter_upper_bound",
                                formula_expr=fexpr,
                                predicate_expr=f"({ref_lhs}) <= ({fexpr})",
                                free_vars=fvars,
                                support_count=len(xs),
                                mdl_ratio=mdl,
                                source="newton_poly",
                                cited_discoveries=cited,
                                sub_ops=_extract_ast_ops(fexpr),
                                summary=f"Exact tight upper bound {fexpr} (vs baseline {seed.baseline_bound_expr})",
                            )
                        )
                    elif seed.bound_direction == "tighter_lower" and seed.baseline_bound_expr:
                        _add(
                            ExtractedPattern(
                                pattern_id=_blake_hex(f"lo:{fexpr}", person=b"sd-dpat", digest_size=8),
                                seed_id=seed.seed_id,
                                kind="tighter_lower_bound",
                                formula_expr=fexpr,
                                predicate_expr=f"({ref_lhs}) >= ({fexpr})",
                                free_vars=fvars,
                                support_count=len(xs),
                                mdl_ratio=mdl,
                                source="newton_poly",
                                cited_discoveries=cited,
                                sub_ops=_extract_ast_ops(fexpr),
                                summary=f"Exact tight lower bound {fexpr} (vs baseline {seed.baseline_bound_expr})",
                            )
                        )
                    if seed.bound_direction in ("exact_identity", "tighter_upper", "tighter_lower"):
                        _add(
                            ExtractedPattern(
                                pattern_id=_blake_hex(f"id:{fexpr}", person=b"sd-dpat", digest_size=8),
                                seed_id=seed.seed_id,
                                kind="identity",
                                formula_expr=fexpr,
                                predicate_expr=f"({ref_lhs}) == ({fexpr})",
                                free_vars=fvars,
                                support_count=len(xs),
                                mdl_ratio=mdl,
                                source="newton_poly",
                                cited_discoveries=cited,
                                sub_ops=_extract_ast_ops(fexpr),
                                summary=f"Exact polynomial identity {ref_lhs} == {fexpr}",
                            )
                        )

                # 2. Divisibility / GCD invariant
                non_zero_ys = [abs(y) for y in ys if y != 0]
                if len(set(ys)) >= 2 and non_zero_ys:
                    g = math.gcd(*non_zero_ys)
                    if g >= 2:
                        pred = f"({ref_lhs}) % {g} == 0"
                        _add(
                            ExtractedPattern(
                                pattern_id=_blake_hex(f"div:{g}:{ref_lhs}", person=b"sd-dpat", digest_size=8),
                                seed_id=seed.seed_id,
                                kind="divisibility",
                                formula_expr=str(g),
                                predicate_expr=pred,
                                free_vars=fvars,
                                support_count=len(xs),
                                mdl_ratio=round(max(1.5, len(xs) / 2.0), 3),
                                source="modular_gcd",
                                cited_discoveries=cited,
                                sub_ops=("bin:mod", "cmp:eq", f"mod:{g}"),
                                summary=f"Universal divisibility law ({ref_lhs}) % {g} == 0",
                            )
                        )

                # 3. Exponential / Mersenne / bit-length closed forms
                exp_candidates = (
                    (f"2 ** {v}", lambda n: 1 << n if 0 <= n <= 40 else None),
                    (f"(2 ** {v}) - 1", lambda n: (1 << n) - 1 if 0 <= n <= 40 else None),
                    (f"(2 ** {v}) + 1", lambda n: (1 << n) + 1 if 0 <= n <= 40 else None),
                    (f"bit_count({v})", lambda n: n.bit_count() if n >= 0 else None),
                )
                for fexpr, fn in exp_candidates:
                    if all(fn(x) == y for x, y in zip(xs, ys, strict=True)):
                        _add(
                            ExtractedPattern(
                                pattern_id=_blake_hex(f"exp:{fexpr}", person=b"sd-dpat", digest_size=8),
                                seed_id=seed.seed_id,
                                kind="identity",
                                formula_expr=fexpr,
                                predicate_expr=f"({ref_lhs}) == ({fexpr})",
                                free_vars=fvars,
                                support_count=len(xs),
                                mdl_ratio=round(max(1.8, len(xs) / 1.5), 3),
                                source="exp_bitlen",
                                cited_discoveries=cited,
                                sub_ops=_extract_ast_ops(fexpr),
                                summary=f"Exact closed form {ref_lhs} == {fexpr}",
                            )
                        )

                # 4. Tight non-exact upper / lower envelope mining against baseline bound
                if seed.baseline_bound_expr and seed.bound_direction in ("tighter_upper", "tighter_lower"):
                    is_upper = seed.bound_direction == "tighter_upper"
                    env_templates = (
                        f"({v} * ({v} - 1)) // 2",
                        f"({v} * ({v} + 1)) // 2",
                        f"({v} * {v}) // 2",
                        f"({v} * {v}) // 4",
                        f"({v} * ({v} - 1))",
                        f"2 * {v} - 1",
                        f"2 * {v}",
                        f"3 * {v} - 6",
                        f"{v} - 1",
                        f"{v}",
                        f"({v} + 1) // 2",
                        f"{v} // 2",
                    )
                    # Also fit linear envelope y <= a*x + b for integer slopes a in [0..6]
                    lin_templates: list[str] = []
                    for slope in range(0, 7):
                        residuals = [y - slope * x for x, y in zip(xs, ys, strict=True)]
                        offset = max(residuals) if is_upper else min(residuals)
                        if offset == 0:
                            lin_templates.append(f"{slope} * {v}" if slope != 1 else v)
                        elif offset > 0:
                            lin_templates.append(f"{slope} * {v} + {offset}" if slope != 0 else str(offset))
                        else:
                            lin_templates.append(f"{slope} * {v} - {-offset}" if slope != 0 else str(offset))

                    for fexpr in (*env_templates, *lin_templates):
                        try:
                            fvals = [eval_safe_expr(fexpr, {v: x}, limits=self.limits) for x in xs]
                            bvals = [eval_safe_expr(seed.baseline_bound_expr, {v: x}, limits=self.limits) for x in xs]
                        except Exception:
                            continue
                        if is_upper:
                            valid_env = all(y <= fv <= bv for y, fv, bv in zip(ys, fvals, bvals, strict=True))
                            strictly_better = any(fv < bv for fv, bv in zip(fvals, bvals, strict=True))
                            cmp_op = "<="
                            kind = "tighter_upper_bound"
                        else:
                            valid_env = all(y >= fv >= bv for y, fv, bv in zip(ys, fvals, bvals, strict=True))
                            strictly_better = any(fv > bv for fv, bv in zip(fvals, bvals, strict=True))
                            cmp_op = ">="
                            kind = "tighter_lower_bound"
                        if valid_env and strictly_better:
                            gap = sum(abs(bv - fv) for fv, bv in zip(fvals, bvals, strict=True))
                            tightness = sum(abs(fv - y) for fv, y in zip(fvals, ys, strict=True))
                            mdl = round(1.5 + min(5.0, gap / max(1, len(xs))) / (1.0 + tightness / max(1, len(xs))), 3)
                            _add(
                                ExtractedPattern(
                                    pattern_id=_blake_hex(f"env:{kind}:{fexpr}", person=b"sd-dpat", digest_size=8),
                                    seed_id=seed.seed_id,
                                    kind=kind,
                                    formula_expr=fexpr,
                                    predicate_expr=f"({ref_lhs}) {cmp_op} ({fexpr})",
                                    free_vars=fvars,
                                    support_count=len(xs),
                                    mdl_ratio=mdl,
                                    source="bound_envelope",
                                    cited_discoveries=cited,
                                    sub_ops=_extract_ast_ops(fexpr),
                                    summary=f"Tighter bound ({ref_lhs}) {cmp_op} {fexpr} improving {seed.baseline_bound_expr}",
                                )
                            )

                # 5. Reuse prior verified DreamCoder / archive formulas (lemma chaining!)
                for prior in prior_hits:
                    if prior.free_vars == (v,) and prior.formula_expr and prior.seed_id != seed.seed_id:
                        for label in (
                            prior.formula_expr,
                            f"2 * ({prior.formula_expr})",
                            f"({prior.formula_expr}) + 1",
                            f"({prior.formula_expr}) - 1",
                        ):
                            try:
                                vals = [eval_safe_expr(label, {v: x}, limits=self.limits) for x in xs]
                            except Exception:
                                continue
                            if vals == ys:
                                _add(
                                    ExtractedPattern(
                                        pattern_id=_blake_hex(f"lem:{label}:{prior.discovery_id}", person=b"sd-dpat", digest_size=8),
                                        seed_id=seed.seed_id,
                                        kind="identity",
                                        formula_expr=label,
                                        predicate_expr=f"({ref_lhs}) == ({label})",
                                        free_vars=fvars,
                                        support_count=len(xs),
                                        mdl_ratio=round(max(2.5, len(xs) * 0.8), 3),
                                        source="archive_lemma",
                                        cited_discoveries=tuple(dict.fromkeys((prior.discovery_id, *cited))),
                                        sub_ops=(f"lemma:{prior.discovery_id[:8]}", *_extract_ast_ops(label)),
                                        summary=f"Derived via prior lemma {prior.discovery_id}: {label}",
                                    )
                                )

        # C) Bivariate polynomial / symmetry observations
        if len(fvars) == 2 and obs:
            vx, vy = fvars
            bxs, bys, bzs = [], [], []
            for row in obs:
                if vx in row and vy in row and "target" in row:
                    xv, yv, zv = row[vx], row[vy], row["target"]
                    if all(isinstance(q, int) and not isinstance(q, bool) for q in (xv, yv, zv)):
                        bxs.append(xv)
                        bys.append(yv)
                        bzs.append(zv)
            if len(bxs) >= 5:
                bf = _fit_exact_bivariate_poly(bxs, bys, bzs, vx, vy)
                if bf is not None:
                    _add(
                        ExtractedPattern(
                            pattern_id=_blake_hex(f"bi:{bf}", person=b"sd-dpat", digest_size=8),
                            seed_id=seed.seed_id,
                            kind="identity",
                            formula_expr=bf,
                            predicate_expr=f"({ref_lhs}) == ({bf})",
                            free_vars=fvars,
                            support_count=len(bxs),
                            mdl_ratio=round(max(2.0, len(bxs) / 2.0), 3),
                            source="bivariate_poly",
                            cited_discoveries=cited,
                            sub_ops=_extract_ast_ops(bf),
                            summary=f"Exact bivariate identity {ref_lhs} == {bf}",
                        )
                    )

        # D) Protocol / algebraic invariant scanning over structured observations
        if seed.domain == "protocol_invariant" or seed.bound_direction == "invariant":
            proto_templates: list[tuple[str, str, str]] = []
            if set(fvars) == {"a", "b"}:
                proto_templates.extend(
                    [
                        ("crc16_det", "crc16(f'{a}:{b}') == crc16(f'{a}:{b}')", "crc16(f'{a}:{b}')"),
                        ("xor_inv", "((a ^ b) ^ b) == a", "(a ^ b) ^ b"),
                        ("gcd_comm", "gcd(a, b) == gcd(b, a)", "gcd(a, b)"),
                        ("merkle_det", "merkle_pair(f'{a}', f'{b}') == merkle_pair(f'{a}', f'{b}')", "merkle_pair(f'{a}', f'{b}')"),
                    ]
                )
            if set(fvars) >= {"t1", "c1", "n1", "t2", "c2", "n2"}:
                proto_templates.append(
                    (
                        "hlc_antisym",
                        "not (hlc_lt(t1, c1, n1, t2, c2, n2) and hlc_lt(t2, c2, n2, t1, c1, n1))",
                        "hlc_lt",
                    )
                )
            if set(fvars) == {"msg", "bit"}:
                proto_templates.append(
                    (
                        "crc16_single_bit_detect",
                        "crc16(f'{msg:08x}') != crc16(f'{msg ^ (1 << bit):08x}')",
                        "crc16",
                    )
                )
            if set(fvars) == {"n"} and seed.target_expr.strip():
                proto_templates.extend(
                    [
                        ("nonneg", f"({ref_lhs}) >= 0", ref_lhs),
                        ("positive", f"({ref_lhs}) > 0", ref_lhs),
                    ]
                )
            sample_rows = list(obs) + list(seed.extra_cases)
            for tag, pred, fexpr in proto_templates:
                if not sample_rows:
                    continue
                ok_all = True
                for row in sample_rows:
                    try:
                        if not bool(eval_safe_expr(pred, row, limits=self.limits)):
                            ok_all = False
                            break
                    except Exception:
                        ok_all = False
                        break
                if ok_all:
                    _add(
                        ExtractedPattern(
                            pattern_id=_blake_hex(f"proto:{tag}:{pred}", person=b"sd-dpat", digest_size=8),
                            seed_id=seed.seed_id,
                            kind="protocol_invariant",
                            formula_expr=fexpr,
                            predicate_expr=pred,
                            free_vars=fvars,
                            support_count=len(sample_rows),
                            mdl_ratio=round(1.6 + 0.1 * len(sample_rows), 3),
                            source="protocol_scan",
                            cited_discoveries=cited,
                            sub_ops=(f"proto:{tag}", *_extract_ast_ops(pred)),
                            summary=f"Protocol invariant ({tag}): {pred}",
                        )
                    )

        # Keep most compressed, highest-support patterns first
        patterns.sort(key=lambda p: (-p.mdl_ratio, -p.support_count, _ast_node_count(p.predicate_expr), p.pattern_id))
        _ = sdmem_concepts
        return patterns

    # ------------------------------------------------------------------
    # Stage 2: Conjecture Proposer (HRM + Episode-VSA + MuPC fast weights)
    # ------------------------------------------------------------------

    def build_custom_conjecture(
        self,
        seed: DiscoverySeed,
        *,
        expression: str,
        formula_expr: str = "",
        kind: str = "identity",
        baseline_bound_expr: str = "",
        python_check_code: str = "",
        witness_obj: Any = None,
        lean_source: str = "",
        strict_improvement_required: bool = False,
        cited_discoveries: tuple[str, ...] = (),
    ) -> CandidateConjecture:
        """Construct a structured executable ``CandidateConjecture`` from explicit spec."""
        clean_expr = (expression or "").strip()
        clean_formula = (formula_expr or clean_expr).strip()
        ast_sig = _canonical_ast_signature(clean_expr if clean_expr else python_check_code)
        sub_ops = _extract_ast_ops(clean_expr) if clean_expr else ("custom_python",)
        vec = self._candidate_vec(clean_expr or python_check_code, kind, seed.domain)
        hrm_res = self.hrm.solve(
            vec,
            complexity_ops=max(1, min(20, _ast_node_count(clean_expr or "0"))),
            primitive_shortcuts=min(6, len(cited_discoveries)),
        )
        logits = self.mupc_net.predict_logits(vec, use_fast=True)
        # Class 1 = promising/valid, Class 0 = refuted dead end
        ttt_pref = float(logits[1] - logits[0]) if len(logits) >= 2 else 0.0
        parsimony = 1.0 / (1.0 + 0.04 * _ast_node_count(clean_formula or clean_expr))
        score = parsimony + 0.25 * float(hrm_res.converged) + 0.20 * math.tanh(ttt_pref) + 0.15 * len(cited_discoveries)

        vsa_bytes = bind_episode(
            {
                "domain": seed.domain,
                "seed": seed.seed_id,
                "kind": kind,
                "ast": ast_sig,
                "node": self.node_id,
            }
        )
        cid = _blake_hex(f"{seed.seed_id}:{kind}:{ast_sig}:{clean_expr}", person=b"sd-dcid", digest_size=10)
        smt = build_smt2_query(clean_expr, seed.free_vars, seed.domain_ranges) if (seed.z3_enabled and clean_expr and seed.free_vars) else ""
        base = baseline_bound_expr or seed.baseline_bound_expr
        cand = CandidateConjecture(
            conjecture_id=cid,
            seed_id=seed.seed_id,
            kind=kind,
            expression=clean_expr,
            formula_expr=clean_formula,
            free_vars=seed.free_vars,
            ast_signature=ast_sig,
            sub_ops=sub_ops,
            vsa_binding_hex=vsa_bytes.hex(),
            hrm_steps=int(hrm_res.steps_taken),
            hrm_score=round(score, 5),
            proposer_node=self.node_id,
            cited_discoveries=cited_discoveries,
            baseline_bound_expr=base,
            witness_obj=witness_obj,
            python_check_code=python_check_code,
            lean_source=lean_source or seed.lean_source,
            smt_query=smt,
            strict_improvement_required=strict_improvement_required or kind in ("tighter_upper_bound", "tighter_lower_bound"),
        )
        sig_env = _sign_if_possible(self.identity, cand.signing_body())
        if sig_env is not None:
            cand = CandidateConjecture(**{**cand.__dict__, "signature_envelope": sig_env})
        return cand

    def propose_conjectures(
        self,
        seed: DiscoverySeed,
        patterns: Sequence[ExtractedPattern],
        *,
        max_candidates: int = 12,
        custom_candidates: Sequence[CandidateConjecture] = (),
        skip_known: bool = True,
    ) -> tuple[list[CandidateConjecture], int]:
        """Stage 2: Synthesize, deduplicate, filter negative constraints, and rank conjectures."""
        out: list[CandidateConjecture] = []
        seen_sig: set[str] = set()
        skipped_negative = 0

        for cand in custom_candidates:
            if skip_known and self.archive.has_negative(cand.ast_signature):
                skipped_negative += 1
                continue
            if skip_known and self.archive.has_verified_signature(cand.ast_signature):
                continue
            if cand.ast_signature in seen_sig:
                continue
            seen_sig.add(cand.ast_signature)
            # Re-sign with this proposer's identity if unsigned
            if cand.signature_envelope is None and self.identity is not None:
                signed = CandidateConjecture(
                    **{
                        **cand.__dict__,
                        "proposer_node": self.node_id,
                        "signature_envelope": _sign_if_possible(
                            self.identity,
                            {**cand.signing_body(), "proposer_node": self.node_id},
                        ),
                    }
                )
                out.append(signed)
            else:
                out.append(cand)

        for pat in patterns:
            sig = _canonical_ast_signature(pat.predicate_expr)
            if skip_known and self.archive.has_negative(sig):
                skipped_negative += 1
                continue
            if skip_known and self.archive.has_verified_signature(sig):
                continue
            if sig in seen_sig:
                continue
            seen_sig.add(sig)
            cand = self.build_custom_conjecture(
                seed,
                expression=pat.predicate_expr,
                formula_expr=pat.formula_expr,
                kind=pat.kind,
                baseline_bound_expr=seed.baseline_bound_expr,
                python_check_code=pat.python_check_code,
                witness_obj=pat.witness_obj,
                strict_improvement_required=pat.kind in ("tighter_upper_bound", "tighter_lower_bound"),
                cited_discoveries=pat.cited_discoveries,
            )
            # Blend pattern MDL compression gain into HRM ranking score
            boosted = round(cand.hrm_score + 0.18 * min(4.0, pat.mdl_ratio), 5)
            cand = CandidateConjecture(**{**cand.__dict__, "hrm_score": boosted})
            # Bonus ordering: prefer bound kind requested by seed
            out.append(cand)

        def _sort_key(c: CandidateConjecture) -> tuple[int, float, int, str]:
            pref = 0
            if seed.bound_direction == "tighter_upper" and c.kind == "tighter_upper_bound":
                pref = -1
            elif seed.bound_direction == "tighter_lower" and c.kind == "tighter_lower_bound":
                pref = -1
            elif seed.bound_direction == "divisibility" and c.kind == "divisibility":
                pref = -1
            elif seed.bound_direction == "exact_identity" and c.kind == "identity":
                pref = -1
            elif seed.bound_direction == "invariant" and c.kind in ("protocol_invariant", "invariant"):
                pref = -1
            elif seed.bound_direction == "constructive_witness" and c.kind == "constructive_witness":
                pref = -1
            return (pref, -c.hrm_score, _ast_node_count(c.expression), c.conjecture_id)

        out.sort(key=_sort_key)
        return out[: max(1, int(max_candidates))], skipped_negative

    # ------------------------------------------------------------------
    # Stage 3: Adversarial Falsifier (Falsify-First + Agentic-TTT)
    # ------------------------------------------------------------------

    def _build_adversarial_cases(
        self,
        seed: DiscoverySeed,
        free_vars: tuple[str, ...],
        *,
        max_random_cases: int = 96,
        rng_seed: int = 0,
    ) -> list[tuple[str, dict[str, Any]]]:
        """Generate stress-test cases: seed observations, boundaries, classic traps & random."""
        cases: list[tuple[str, dict[str, Any]]] = []
        seen_keys: set[str] = set()

        def _push(strategy: str, env: dict[str, Any]) -> None:
            k = _canonical_json(env)
            if k not in seen_keys:
                seen_keys.add(k)
                cases.append((strategy, env))

        for row in seed.observations:
            _push("observation", dict(row))
        for row in seed.extra_cases:
            _push("extra_boundary", dict(row))

        if not free_vars:
            return cases

        # Build per-variable adversarial pools
        pools: dict[str, list[int]] = {}
        for v in free_vars:
            lo, hi = seed.domain_ranges.get(v, (-48, 80))
            if lo > hi:
                lo, hi = hi, lo
            mid = (lo + hi) // 2
            raw_vals = [lo, lo + 1, lo + 2, mid - 1, mid, mid + 1, hi - 2, hi - 1, hi]
            for trap in _CLASSIC_TRAP_INTS:
                if lo <= trap <= hi:
                    raw_vals.append(trap)
                if lo <= -trap <= hi:
                    raw_vals.append(-trap)
            # Also include dense prefix near lo for catching small-n counterexamples (e.g. n=2,3,4,40,41)
            for k in range(lo, min(hi + 1, lo + 48)):
                raw_vals.append(k)
            uniq = sorted({x for x in raw_vals if lo <= x <= hi})
            pools[v] = uniq or [lo]

        if len(free_vars) == 1:
            v = free_vars[0]
            for x in pools[v]:
                _push("boundary_and_traps", {v: x})
        else:
            # Corner & trap combinations (capped)
            small_pools = [pools[v][:6] for v in free_vars]
            for i, tup in enumerate(itertools.product(*small_pools)):
                if i >= 120:
                    break
                _push("boundary_grid", dict(zip(free_vars, tup, strict=True)))

        # Seeded adversarial random sampling across full domain_ranges
        rng = random.Random(rng_seed ^ int(_blake_hex(seed.seed_id, person=b"sd-drng", digest_size=4), 16))
        for _ in range(max_random_cases):
            env = {}
            for v in free_vars:
                lo, hi = seed.domain_ranges.get(v, (-64, 128))
                if lo > hi:
                    lo, hi = hi, lo
                env[v] = rng.randint(lo, hi)
            _push("adversarial_random", env)

        return cases

    def apply_negative_constraint_ttt(self, verdict: FalsificationVerdict, *, domain: str = "algebra") -> bool:
        """Update 1.58-bit ``Agentic-TTT`` fast weights to push away from a refuted conjecture."""
        if not verdict.refuted:
            return False
        x = self._candidate_vec(verdict.expression, "refuted", domain)
        target_neg = np.array([1.0, 0.0], dtype=np.float32)  # class 0 = refuted dead end
        rep = self.ttt.adapt_episode([(x, target_neg)], force=True)
        if rep.committed:
            self._ttt_negative_updates += 1
            return True
        # Ensure direct trust-region local Hebbian update still leaves negative imprint
        self.mupc_net.infer_and_update_local(
            x,
            target_neg,
            lr=0.14,
            trust_region_clip=0.30,
            max_fast_norm=3.0,
        )
        self._ttt_negative_updates += 1
        return True

    def falsify_conjecture(
        self,
        conjecture: CandidateConjecture,
        seed: DiscoverySeed,
        *,
        max_random_cases: int = 96,
        rng_seed: int = 251205,
        record_negative: bool = True,
    ) -> FalsificationVerdict:
        """Stage 3: Aggressively attempt to refute ``conjecture`` before any verification."""
        t0 = time.perf_counter()

        def _refute(reason: str, strategy: str, cases: int, cex: dict[str, Any] | None) -> FalsificationVerdict:
            neg_hash = _blake_hex(
                f"{conjecture.ast_signature}:{reason}:{_canonical_json(cex)}",
                person=b"sd-dneg",
                digest_size=12,
            )
            fv = FalsificationVerdict(
                conjecture_id=conjecture.conjecture_id,
                ast_signature=conjecture.ast_signature,
                expression=conjecture.expression,
                refuted=True,
                cases_tested=cases,
                counterexample=cex,
                reason=reason,
                strategy_used=strategy,
                falsifier_node=self.node_id,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                negative_constraint_hash=neg_hash,
                ttt_updated=False,
            )
            ttt_ok = self.apply_negative_constraint_ttt(fv, domain=seed.domain)
            if record_negative:
                self.archive.record_negative(fv)
            fv = FalsificationVerdict(**{**fv.__dict__, "ttt_updated": ttt_ok})
            sig_env = _sign_if_possible(self.identity, fv.signing_body())
            if sig_env is not None:
                fv = FalsificationVerdict(**{**fv.__dict__, "signature_envelope": sig_env})
            return fv

        # 0. Reject empty / prose / unsafe AST immediately
        if not conjecture.expression and not conjecture.python_check_code:
            return _refute("empty_conjecture", "ast_rejected", 0, None)

        if conjecture.expression:
            ok_ast, why = check_ast_safety(conjecture.expression, limits=self.limits)
            if not ok_ast:
                return _refute(f"unsafe_ast:{why}", "ast_rejected", 0, {"expression": conjecture.expression})
            try:
                parsed = ast.parse(conjecture.expression, mode="eval")
            except SyntaxError as exc:
                return _refute(f"syntax_error:{exc.msg}", "ast_rejected", 0, {"expression": conjecture.expression})
            # Must be an actual executable predicate/comparison/call, not a bare string literal (prose)!
            if isinstance(parsed.body, ast.Constant) and not isinstance(parsed.body.value, bool):
                return _refute("non_executable_constant", "ast_rejected", 0, {"value": repr(parsed.body.value)})
            if isinstance(parsed.body, ast.Constant) and parsed.body.value is False:
                return _refute("trivially_false", "ast_rejected", 1, {})

        if conjecture.python_check_code:
            ok_py, why_py = check_ast_safety(conjecture.python_check_code, limits=self.limits)
            if not ok_py:
                return _refute(f"unsafe_python:{why_py}", "ast_rejected", 0, None)

        # Reject Lean 4 cheats early during falsification too
        if conjecture.lean_source:
            clean_l, why_l = check_lean_source_clean(conjecture.lean_source)
            if not clean_l:
                return _refute(f"lean_cheat_rejected:{why_l}", "lean_cheat_guard", 1, {"reason": why_l})

        # 1. Constructive / custom Python falsification via sandboxed execution
        if conjecture.kind in ("constructive_witness", "custom_python") and conjecture.python_check_code:
            assertions = ["assert verify_witness(WITNESS), 'witness failed predicate'"]
            res = run_sandboxed_python_assertions(conjecture.python_check_code, assertions, limits=self.limits)
            if not res.passed:
                return _refute(
                    f"witness_refuted:{res.residuals[0].message if res.residuals else 'assertion_failed'}",
                    "sandbox_witness_check",
                    1,
                    {"stderr": res.stderr[:240], "witness": conjecture.witness_obj},
                )
            if not conjecture.expression:
                fv = FalsificationVerdict(
                    conjecture_id=conjecture.conjecture_id,
                    ast_signature=conjecture.ast_signature,
                    expression=conjecture.expression or "verify_witness(WITNESS)",
                    refuted=False,
                    cases_tested=1,
                    counterexample=None,
                    reason="survived_falsification",
                    strategy_used="sandbox_witness_check",
                    falsifier_node=self.node_id,
                    elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                )
                sig_env = _sign_if_possible(self.identity, fv.signing_body())
                return FalsificationVerdict(**{**fv.__dict__, "signature_envelope": sig_env}) if sig_env else fv

        # 2. Adversarial case sweep over free variables
        cases = self._build_adversarial_cases(
            seed,
            conjecture.free_vars,
            max_random_cases=max_random_cases,
            rng_seed=rng_seed,
        )
        if not cases and not conjecture.free_vars:
            cases = [("ground_eval", {})]

        base_expr = conjecture.baseline_bound_expr.strip()
        need_target = "target" in {
            n.id for n in ast.walk(ast.parse(conjecture.expression, mode="eval")) if isinstance(n, ast.Name)
        }
        tested = 0
        strict_improved = False
        is_upper = conjecture.kind == "tighter_upper_bound"
        is_lower = conjecture.kind == "tighter_lower_bound"

        for strategy, raw_env in cases:
            env = dict(raw_env)
            if need_target and "target" not in env:
                if seed.target_expr.strip():
                    try:
                        env["target"] = eval_safe_expr(seed.target_expr, env, limits=self.limits)
                    except Exception:
                        continue
                else:
                    continue
            tested += 1
            try:
                outcome = eval_safe_expr(conjecture.expression, env, limits=self.limits)
            except Exception as exc:
                return _refute(
                    f"runtime_error:{type(exc).__name__}:{exc}",
                    strategy,
                    tested,
                    {"inputs": env, "error": str(exc)},
                )
            if not bool(outcome):
                cex = {"inputs": env, "evaluated": repr(outcome)}
                if conjecture.formula_expr and conjecture.formula_expr != conjecture.expression:
                    try:
                        cex["formula_value"] = eval_safe_expr(conjecture.formula_expr, env, limits=self.limits)
                    except Exception:
                        pass
                return _refute("counterexample_found", strategy, tested, cex)

            # Enforce strict improvement vs baseline bound when claiming a tighter bound
            if (is_upper or is_lower) and base_expr:
                try:
                    fval = eval_safe_expr(conjecture.formula_expr, env, limits=self.limits)
                    bval = eval_safe_expr(base_expr, env, limits=self.limits)
                except Exception as exc:
                    return _refute(
                        f"bound_eval_error:{type(exc).__name__}",
                        "baseline_non_improvement",
                        tested,
                        {"inputs": env, "error": str(exc)},
                    )
                if is_upper:
                    if fval > bval:
                        return _refute(
                            "bound_worse_than_baseline",
                            "baseline_non_improvement",
                            tested,
                            {"inputs": env, "formula": fval, "baseline": bval},
                        )
                    if fval < bval:
                        strict_improved = True
                elif is_lower:
                    if fval < bval:
                        return _refute(
                            "bound_worse_than_baseline",
                            "baseline_non_improvement",
                            tested,
                            {"inputs": env, "formula": fval, "baseline": bval},
                        )
                    if fval > bval:
                        strict_improved = True

        if tested == 0:
            return _refute("zero_testable_cases", "no_cases", 0, None)

        if conjecture.strict_improvement_required and base_expr and not strict_improved:
            return _refute(
                "bound_not_strictly_tighter",
                "baseline_non_improvement",
                tested,
                {"baseline": base_expr, "formula": conjecture.formula_expr},
            )

        fv = FalsificationVerdict(
            conjecture_id=conjecture.conjecture_id,
            ast_signature=conjecture.ast_signature,
            expression=conjecture.expression,
            refuted=False,
            cases_tested=tested,
            counterexample=None,
            reason="survived_falsification",
            strategy_used="full_adversarial_suite",
            falsifier_node=self.node_id,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )
        sig_env = _sign_if_possible(self.identity, fv.signing_body())
        return FalsificationVerdict(**{**fv.__dict__, "signature_envelope": sig_env}) if sig_env else fv

    # ------------------------------------------------------------------
    # Stage 4: Deterministic Formal Verifier ("No Execution, No Publish")
    # ------------------------------------------------------------------

    def _build_exhaustive_domain(
        self,
        seed: DiscoverySeed,
        free_vars: tuple[str, ...],
    ) -> tuple[list[dict[str, Any]], bool]:
        """Build exact finite verification domain (capped at ``seed.exhaustive_limit``)."""
        cap = max(16, int(seed.exhaustive_limit))
        if not free_vars:
            return [{}], True
        ranges = []
        total = 1
        for v in free_vars:
            lo, hi = seed.domain_ranges.get(v, (0, 60))
            if lo > hi:
                lo, hi = hi, lo
            span = hi - lo + 1
            ranges.append((v, lo, hi, span))
            total *= span
        if total <= cap:
            grid = [
                dict(zip(free_vars, tup, strict=True))
                for tup in itertools.product(*[range(lo, hi + 1) for _, lo, hi, _ in ranges])
            ]
            return grid, True
        # Deterministic strided + full seed observations + extra_cases
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in (*seed.observations, *seed.extra_cases):
            k = _canonical_json(row)
            if k not in seen:
                seen.add(k)
                out.append(dict(row))
        per_dim = max(2, int(round(cap ** (1.0 / len(free_vars)))))
        axes: list[list[int]] = []
        for _, lo, hi, span in ranges:
            if span <= per_dim:
                axes.append(list(range(lo, hi + 1)))
            else:
                step = max(1, (span - 1) // (per_dim - 1))
                vals = list(range(lo, hi + 1, step))
                if vals[-1] != hi:
                    vals.append(hi)
                axes.append(vals)
        for tup in itertools.product(*axes):
            if len(out) >= cap:
                break
            row = dict(zip(free_vars, tup, strict=True))
            k = _canonical_json(row)
            if k not in seen:
                seen.add(k)
                out.append(row)
        return out, False

    def _sandbox_verify_cases(
        self,
        expr: str,
        cases: Sequence[Mapping[str, Any]],
        *,
        formula_expr: str = "",
        baseline_expr: str = "",
        bound_kind: str = "",
    ) -> tuple[bool, dict[str, Any], str]:
        """Actually execute the conjecture across ``cases`` inside the offline subprocess sandbox."""
        # Build minimal deterministic helper prelude mirroring SAFE_FORMAL_FUNCS used in expressions
        helper_prelude = (
            "import hashlib, math\n"
            "def bit_count(x):\n"
            "    return int(x).bit_count()\n"
            "def crc16(s):\n"
            "    data = s.encode('utf-8') if isinstance(s, str) else bytes(s)\n"
            "    crc = 0xFFFF\n"
            "    for b in data:\n"
            "        crc ^= b << 8\n"
            "        for _ in range(8):\n"
            "            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF\n"
            "    return crc\n"
            "def hlc_lt(t1, c1, n1, t2, c2, n2):\n"
            "    return (t1, c1, n1) < (t2, c2, n2)\n"
            "def merkle_pair(a, b):\n"
            "    return hashlib.blake2b((str(a) + '|' + str(b)).encode('utf-8'), digest_size=16).hexdigest()\n"
            "def is_prime(n):\n"
            "    if n < 2:\n"
            "        return False\n"
            "    if n % 2 == 0:\n"
            "        return n == 2\n"
            "    d = 3\n"
            "    while d * d <= n:\n"
            "        if n % d == 0:\n"
            "            return False\n"
            "        d += 2\n"
            "    return True\n"
            "def modinv(a, m):\n"
            "    return pow(a, -1, m)\n"
            "def blake2b_hex(s, size=16):\n"
            "    return hashlib.blake2b(str(s).encode('utf-8'), digest_size=size).hexdigest()\n"
            "gcd = math.gcd\n"
            "isqrt = math.isqrt\n"
        )
        var_names = sorted({k for c in cases for k in c.keys() if isinstance(k, str) and k.isidentifier()})
        # Encode typed scalar cases cleanly without importing `json` (strict SAFE_IMPORT_MODULES)
        encoded_rows: list[str] = []
        for row in cases:
            cols: list[str] = []
            for vn in var_names:
                val = row.get(vn)
                if isinstance(val, bool):
                    cols.append("b:1" if val else "b:0")
                elif isinstance(val, int):
                    cols.append(f"i:{val}")
                elif isinstance(val, float):
                    cols.append(f"f:{val!r}")
                elif val is None:
                    cols.append("n:")
                else:
                    cols.append("s:" + str(val).encode("utf-8").hex())
            encoded_rows.append("\t".join(cols))
        blob = "\n".join(encoded_rows)
        decoder = (
            "def _dec(tok):\n"
            "    tag, _, body = tok.partition(':')\n"
            "    if tag == 'i':\n"
            "        return int(body)\n"
            "    if tag == 'b':\n"
            "        return body == '1'\n"
            "    if tag == 'f':\n"
            "        return float(body)\n"
            "    if tag == 'n':\n"
            "        return None\n"
            "    return bytes.fromhex(body).decode('utf-8')\n"
        )
        unpack = (
            "\n".join(f"    {vn} = _dec(_parts[{idx}])" for idx, vn in enumerate(var_names))
            if var_names
            else "    pass"
        )
        bound_check = ""
        if bound_kind in ("tighter_upper_bound", "tighter_lower_bound") and baseline_expr and formula_expr:
            if bound_kind == "tighter_upper_bound":
                bound_check = (
                    f"    _fv = ({formula_expr})\n"
                    f"    _bv = ({baseline_expr})\n"
                    "    assert _fv <= _bv, ('worse_upper', _idx, _fv, _bv)\n"
                    "    if _fv < _bv:\n"
                    "        _improved += 1\n"
                )
            else:
                bound_check = (
                    f"    _fv = ({formula_expr})\n"
                    f"    _bv = ({baseline_expr})\n"
                    "    assert _fv >= _bv, ('worse_lower', _idx, _fv, _bv)\n"
                    "    if _fv > _bv:\n"
                    "        _improved += 1\n"
                )
        code = (
            helper_prelude
            + decoder
            + f"_BLOB = {blob!r}\n"
            + f"_N_ROWS = {len(cases)}\n"
            + "_ROWS = _BLOB.split('\\n') if _BLOB else ([''] * _N_ROWS)\n"
            + "_improved = 0\n"
            + "_checked = 0\n"
            + "for _idx, _line in enumerate(_ROWS):\n"
            + "    _parts = _line.split('\\t') if _line else []\n"
            + f"{unpack}\n"
            + f"    assert bool({expr}), ('failed_case', _idx)\n"
            + bound_check
            + "    _checked += 1\n"
        )
        assertions = [f"assert _checked == {len(cases)}"]
        if bound_check:
            assertions.append("assert _improved >= 1, 'not_strictly_tighter'")
        # Generous AST cap for our verified harness template while keeping expression AST strict
        harness_limits = SandboxLimits(
            timeout_s=self.limits.timeout_s,
            cpu_seconds=self.limits.cpu_seconds,
            memory_mb=self.limits.memory_mb,
            max_ast_nodes=max(1024, self.limits.max_ast_nodes),
        )
        res = run_sandboxed_python_assertions(code, assertions, limits=harness_limits)
        if not res.passed:
            msg = res.residuals[0].message if res.residuals else (res.stderr.strip()[:200] or "sandbox_failed")
            return False, {"stderr": res.stderr[:240], "timed_out": res.timed_out}, msg
        return True, {"sandbox_cases_executed": len(cases), "sandbox_elapsed_ms": round(res.elapsed_ms, 3)}, "ok"

    def verify_conjecture(
        self,
        conjecture: CandidateConjecture,
        seed: DiscoverySeed,
        *,
        falsification: FalsificationVerdict | None = None,
        use_external_provers: bool = True,
        lean_bin: str | None = None,
        z3_bin: str | None = None,
    ) -> FormalVerificationVerdict:
        """Stage 4: Deterministically execute & verify ``conjecture`` ("No Execution, No Publish")."""
        t0 = time.perf_counter()

        def _reject(reason: str, method: str, ext: dict[str, dict[str, Any]] | None = None) -> FormalVerificationVerdict:
            fv = FormalVerificationVerdict(
                conjecture_id=conjecture.conjecture_id,
                verified=False,
                backend="builtin_sandbox_exact",
                proof_method=method,
                cases_verified=0,
                witness={},
                proof_hash="",
                external_backends_checked=ext or {},
                verifier_node=self.node_id,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                failure_reason=reason,
            )
            sig_env = _sign_if_possible(self.identity, fv.signing_body())
            return FormalVerificationVerdict(**{**fv.__dict__, "signature_envelope": sig_env}) if sig_env else fv

        # Fail-closed: never verify a falsified conjecture!
        if falsification is not None and falsification.refuted:
            return _reject(f"already_falsified:{falsification.reason}", "rejected_falsified")

        # AST safety gate
        if conjecture.expression:
            ok_ast, why = check_ast_safety(conjecture.expression, limits=self.limits)
            if not ok_ast:
                return _reject(f"unsafe_ast:{why}", "rejected_unsafe_ast")
        if conjecture.python_check_code:
            ok_py, why_py = check_ast_safety(conjecture.python_check_code, limits=self.limits)
            if not ok_py:
                return _reject(f"unsafe_python:{why_py}", "rejected_unsafe_ast")

        ext_checked: dict[str, dict[str, Any]] = {}
        backends: list[str] = ["builtin_sandbox_exact"]

        # Reject Lean 4 sorry/axiom cheats fail-closed even if lean binary is absent!
        if conjecture.lean_source:
            lean_res = verify_lean4_source(
                conjecture.lean_source,
                timeout_sec=min(8.0, self.limits.timeout_s * 3.0),
                lean_bin=lean_bin,
            )
            ext_checked["lean4"] = lean_res
            if lean_res.get("cheat_rejected"):
                return _reject(f"lean_cheat_rejected:{lean_res['reason']}", "rejected_lean_cheat", ext_checked)
            if lean_res.get("verified"):
                backends.append("lean4")
        elif use_external_provers:
            provers = detect_external_provers()
            ext_checked["lean4"] = {"available": provers["lean4"]["available"], "verified": False, "reason": "no_lean_source"}

        witness: dict[str, Any] = {}
        cases_verified = 0
        proof_method = "exhaustive_domain_exact"

        # Case A: Constructive witness / custom sandboxed Python verification
        if conjecture.kind in ("constructive_witness", "custom_python") and conjecture.python_check_code:
            res = run_sandboxed_python_assertions(
                conjecture.python_check_code,
                ["assert verify_witness(WITNESS), 'constructive witness failed'"],
                limits=self.limits,
            )
            if not res.passed:
                msg = res.residuals[0].message if res.residuals else "witness_sandbox_failed"
                return _reject(msg, "rejected_witness_failed", ext_checked)
            cases_verified = 1
            proof_method = "constructive_witness_sandbox"
            witness = {
                "witness_obj": conjecture.witness_obj,
                "sandbox_elapsed_ms": round(res.elapsed_ms, 3),
                "code_sha256": hashlib.sha256(conjecture.python_check_code.encode("utf-8")).hexdigest()[:24],
            }
            if conjecture.expression:
                ok_expr = bool(eval_safe_expr(conjecture.expression, {}, limits=self.limits))
                if not ok_expr:
                    return _reject("witness_expression_false", "rejected_witness_failed", ext_checked)
                cases_verified += 1
        else:
            if not conjecture.expression:
                return _reject("empty_expression", "rejected_empty", ext_checked)

            # Attempt universal algebraic certificates (exact Q polynomial expansion / modular residue ring)
            poly_cert = _try_prove_universal_poly_identity(conjecture.expression, conjecture.free_vars)
            mod_cert = _try_prove_universal_modular_law(conjecture.expression, conjecture.free_vars)

            # Build finite verification domain & ACTUALLY EXECUTE in isolated offline subprocess sandbox!
            raw_cases, is_exhaustive = self._build_exhaustive_domain(seed, conjecture.free_vars)
            need_target = "target" in {
                n.id for n in ast.walk(ast.parse(conjecture.expression, mode="eval")) if isinstance(n, ast.Name)
            }
            exec_cases: list[dict[str, Any]] = []
            for row in raw_cases:
                item = dict(row)
                if need_target and "target" not in item:
                    if seed.target_expr.strip():
                        try:
                            item["target"] = eval_safe_expr(seed.target_expr, item, limits=self.limits)
                        except Exception:
                            continue
                    else:
                        continue
                exec_cases.append(item)

            if not exec_cases:
                return _reject("no_executable_verification_cases", "rejected_no_cases", ext_checked)

            ok_sb, sb_meta, sb_msg = self._sandbox_verify_cases(
                conjecture.expression,
                exec_cases,
                formula_expr=conjecture.formula_expr,
                baseline_expr=conjecture.baseline_bound_expr,
                bound_kind=conjecture.kind if conjecture.strict_improvement_required else "",
            )
            if not ok_sb:
                return _reject(f"sandbox_verification_failed:{sb_msg}", "rejected_sandbox_failed", ext_checked)

            cases_verified = len(exec_cases)
            witness.update(sb_meta)
            witness["domain_ranges"] = {k: list(v) for k, v in sorted(seed.domain_ranges.items())}
            witness["exhaustive"] = is_exhaustive

            if poly_cert is not None:
                proof_method = "symbolic_polynomial_identity"
                witness["algebraic_certificate"] = poly_cert
            elif mod_cert is not None:
                proof_method = "universal_modular_residue_proof"
                witness["algebraic_certificate"] = mod_cert
            elif seed.domain == "protocol_invariant" or conjecture.kind == "protocol_invariant":
                proof_method = "protocol_state_exhaustive" if is_exhaustive else "protocol_state_bounded"
            elif is_exhaustive:
                proof_method = "exhaustive_domain_exact"
            else:
                proof_method = "bounded_domain_sandbox"

            # Record concrete strict-improvement witness point when tightening a bound
            if conjecture.strict_improvement_required and conjecture.baseline_bound_expr:
                best_gap = None
                for row in exec_cases:
                    fv = eval_safe_expr(conjecture.formula_expr, row, limits=self.limits)
                    bv = eval_safe_expr(conjecture.baseline_bound_expr, row, limits=self.limits)
                    gap = (bv - fv) if conjecture.kind == "tighter_upper_bound" else (fv - bv)
                    if gap > 0 and (best_gap is None or gap > best_gap[0]):
                        best_gap = (gap, row, bv, fv)
                if best_gap is None:
                    return _reject("no_strict_improvement_witness", "rejected_non_tighter", ext_checked)
                witness["improvement_witness"] = {
                    "inputs": best_gap[1],
                    "baseline_value": best_gap[2],
                    "new_bound_value": best_gap[3],
                    "margin": best_gap[0],
                }

        # Optional Z3 SMT-LIB2 cross-check (never fails if Z3 absent)
        if use_external_provers and seed.z3_enabled and conjecture.smt_query:
            z3_res = verify_z3_smt2(
                conjecture.smt_query,
                timeout_sec=min(4.0, self.limits.timeout_s * 2.0),
                z3_bin=z3_bin,
            )
            ext_checked["z3"] = z3_res
            if z3_res.get("verified"):
                backends.append("z3")
                witness["z3_certificate"] = "unsat"
            elif z3_res.get("available") and z3_res.get("status") == "sat":
                return _reject("z3_counterexample_sat", "rejected_z3_sat", ext_checked)

        backend_str = "+".join(backends)
        proof_hash = _sha256_canonical(
            {
                "conjecture_id": conjecture.conjecture_id,
                "ast_signature": conjecture.ast_signature,
                "expression": conjecture.expression,
                "formula_expr": conjecture.formula_expr,
                "backend": backend_str,
                "proof_method": proof_method,
                "cases_verified": cases_verified,
                "witness": witness,
            }
        )
        verdict = FormalVerificationVerdict(
            conjecture_id=conjecture.conjecture_id,
            verified=True,
            backend=backend_str,
            proof_method=proof_method,
            cases_verified=cases_verified,
            witness=witness,
            proof_hash=proof_hash,
            external_backends_checked=ext_checked,
            verifier_node=self.node_id,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )
        sig_env = _sign_if_possible(self.identity, verdict.signing_body())
        return FormalVerificationVerdict(**{**verdict.__dict__, "signature_envelope": sig_env}) if sig_env else verdict

    # ------------------------------------------------------------------
    # Publication, DreamCoder Primitive Promotion & 30B Anchor Digest
    # ------------------------------------------------------------------

    def _promote_to_dreamcoder(
        self,
        conjecture: CandidateConjecture,
        seed: DiscoverySeed,
        proof_hash: str,
        mdl_gain: float,
    ) -> str:
        from secdogie_citadel.mind.abstraction_library import PrimitiveSpec

        ast_pat = conjecture.ast_signature
        try:
            ok_sig, node_types, _ = extract_ast_signature(conjecture.formula_expr or conjecture.expression)
            if ok_sig and node_types:
                ast_pat = f"{conjecture.ast_signature}:{'/'.join(node_types)}"
        except Exception:
            ast_pat = conjecture.ast_signature
        sub_ops = conjecture.sub_ops if conjecture.sub_ops else ("verified_discovery",)
        canon_body = json.dumps({"sub_ops": list(sub_ops), "ast_pattern": ast_pat}, sort_keys=True)
        content_hash = _blake_hex(canon_body, person=b"sd-primh", digest_size=12)
        prim_id = f"disc_{content_hash[:10]}"
        spec = PrimitiveSpec(
            prim_id=prim_id,
            name=f"{seed.domain}:{conjecture.kind}:{seed.seed_id[:20]}",
            sub_ops=sub_ops,
            ast_pattern=ast_pat,
            arity=max(1, len(conjecture.free_vars)),
            support=max(3, len(seed.observations)),
            compression_gain=round(max(1.0, mdl_gain), 4),
            origin_node=self.node_id,
            hlc_epoch=f"{self.archive._hlc_seq}:1",
            content_hash=content_hash,
        )
        self.abstractions.register_primitive(spec)
        # Also record verified trace so DreamCoder sleep rounds can compound on it
        self.abstractions.record_verified_trace(
            f"discovery:{seed.seed_id}:{proof_hash[:8]}",
            sub_ops,
            code=conjecture.formula_expr or conjecture.expression,
            verified=True,
        )
        return prim_id

    def _mint_discovery_anchor_30b(
        self,
        conjecture: CandidateConjecture,
        proof_hash: str,
        seq: int,
    ) -> tuple[str, bytes]:
        summary = f"discovery:{conjecture.seed_id}:{conjecture.formula_expr}:{proof_hash[:16]}"
        tmp = self.quantizer.encode_text(summary, modality=MODALITY_PRINCIPLE, consolidation=6, snapshot_ver=1)
        epoch_6b = int(seq & 0xFFFFFFFFFFFF).to_bytes(6, "big")
        anc = HippocampalAnchor(
            header_flags=pack_header_flags(modality=MODALITY_PRINCIPLE, confidence=15, consolidation=6),
            rvq_codes=tmp.rvq_codes,
            causal_epoch=epoch_6b,
            snapshot_ver=1,
            activation_seed=tmp.activation_seed,
        )
        raw = anc.to_bytes()
        assert len(raw) == 30
        _ = crc16_ccitt(raw[:28])
        aid = _blake_hex(raw.hex(), person=b"sd-daid", digest_size=8)
        return aid, raw

    def publish_verified(
        self,
        conjecture: CandidateConjecture,
        falsification: FalsificationVerdict,
        verification: FormalVerificationVerdict,
        seed: DiscoverySeed,
        *,
        promote_primitive: bool = True,
    ) -> VerifiedDiscoveryRecord:
        """Persist a verified breakthrough (STRICT fail-closed: No Execution, No Publish)."""
        if falsification.refuted:
            raise ValueError(f"Cannot publish refuted conjecture {conjecture.conjecture_id}: {falsification.reason}")
        if falsification.conjecture_id != conjecture.conjecture_id:
            raise ValueError("FalsificationVerdict conjecture_id mismatch")
        if not verification.verified or not verification.proof_hash:
            raise ValueError(
                f"Cannot publish unverified conjecture {conjecture.conjecture_id}: {verification.failure_reason}"
            )
        if verification.conjecture_id != conjecture.conjecture_id:
            raise ValueError("FormalVerificationVerdict conjecture_id mismatch")

        seq = self.archive.next_seq()
        aid, raw_anc = self._mint_discovery_anchor_30b(conjecture, verification.proof_hash, seq)
        mdl_gain = round(max(1.0, len(seed.observations) * 0.5 + len(conjecture.sub_ops) * 0.4), 3)
        prim_id = ""
        if promote_primitive:
            prim_id = self._promote_to_dreamcoder(conjecture, seed, verification.proof_hash, mdl_gain)

        is_universal = verification.proof_method in (
            "symbolic_polynomial_identity",
            "universal_modular_residue_proof",
        ) or ("lean4" in verification.backend or "z3" in verification.backend)
        surprise = 0.86 if is_universal else (0.82 if conjecture.strict_improvement_required else 0.78)
        if conjecture.cited_discoveries:
            surprise = min(0.97, surprise + 0.04)

        disc_id = f"disc-{_blake_hex(f'{conjecture.ast_signature}:{verification.proof_hash}', person=b'sd-did1', digest_size=8)}"
        sigs: dict[str, Any] = {}
        if conjecture.signature_envelope is not None:
            sigs["proposer"] = conjecture.signature_envelope
        if falsification.signature_envelope is not None:
            sigs["falsifier"] = falsification.signature_envelope
        if verification.signature_envelope is not None:
            sigs["verifier"] = verification.signature_envelope

        rec = VerifiedDiscoveryRecord(
            discovery_id=disc_id,
            seed_id=seed.seed_id,
            domain=seed.domain,
            title=seed.title,
            kind=conjecture.kind,
            expression=conjecture.expression or "verify_witness(WITNESS)",
            formula_expr=conjecture.formula_expr,
            free_vars=conjecture.free_vars,
            ast_signature=conjecture.ast_signature,
            sub_ops=conjecture.sub_ops,
            cited_discoveries=conjecture.cited_discoveries,
            baseline_bound_expr=conjecture.baseline_bound_expr,
            proof_hash=verification.proof_hash,
            backend=verification.backend,
            proof_method=verification.proof_method,
            cases_verified=verification.cases_verified,
            falsification_cases_survived=falsification.cases_tested,
            witness=verification.witness,
            anchor_30b_hex=raw_anc.hex(),
            anchor_id=aid,
            vsa_binding_hex=conjecture.vsa_binding_hex,
            promoted_primitive_id=prim_id,
            surprise_score=round(surprise, 4),
            mdl_gain=mdl_gain,
            proposer_node=conjecture.proposer_node,
            falsifier_node=falsification.falsifier_node,
            verifier_node=verification.verifier_node,
            created_at=time.time(),
            hlc_seq=seq,
            prev_hash=self.archive.chain_head,
            content_hash="",
            verdict_signatures=sigs,
        )
        rec = VerifiedDiscoveryRecord(**{**rec.__dict__, "content_hash": _sha256_canonical(rec.core_body())})
        self.archive.append(rec)

        # Positive stabilization in MuPC fast weights + HippoRAG PPR citation graph
        x_pos = self._candidate_vec(rec.expression, rec.kind, rec.domain)
        self.mupc_net.infer_and_update_local(
            x_pos,
            np.array([0.0, 1.0], dtype=np.float32),
            lr=0.08,
            trust_region_clip=0.20,
            max_fast_norm=3.0,
        )
        self.ppr_graph.add_edge(seed.domain, rec.discovery_id, weight=1.0)
        for cited_id in rec.cited_discoveries:
            self.ppr_graph.add_edge(cited_id, rec.discovery_id, weight=1.2)
        if prim_id:
            self.ppr_graph.add_edge(rec.discovery_id, prim_id, weight=1.0)
        return self.archive._by_id.get(rec.discovery_id, rec)

    # ------------------------------------------------------------------
    # Bounded 4-stage tick (for DMN / SYNTHETIC_SLEEP idle execution)
    # ------------------------------------------------------------------

    def run_discovery_tick(
        self,
        *,
        seed: DiscoverySeed | None = None,
        time_budget_sec: float = 1.5,
        max_candidates: int = 10,
        max_publish_per_tick: int = 2,
        custom_candidates: Sequence[CandidateConjecture] = (),
        mine_when_empty: bool = False,
        use_external_provers: bool = True,
    ) -> DiscoveryTickReport:
        """Run one CPU/time-bounded autonomous discovery tick across all 4 stages."""
        t0 = time.perf_counter()
        deadline = t0 + max(0.05, float(time_budget_sec))
        self._cycle_counter += 1

        active_seed = seed
        if active_seed is None and self._seed_queue:
            active_seed = self._seed_queue.pop(0)
        if active_seed is None and mine_when_empty:
            active_seed = self._mine_ambient_seed()
        if active_seed is None:
            return DiscoveryTickReport(
                seed_id="",
                patterns_mined=0,
                candidates_proposed=0,
                skipped_negative=0,
                falsified_count=0,
                verified_count=0,
                published=(),
                refutations=(),
                verifications=(),
                promoted_primitives=(),
                ttt_negative_updates=0,
                budget_exhausted=False,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        ttt_before = self._ttt_negative_updates
        patterns = self.compress_patterns(active_seed) if not custom_candidates or active_seed.observations or active_seed.constructive_spec else []
        candidates, skipped_neg = self.propose_conjectures(
            active_seed,
            patterns,
            max_candidates=max_candidates,
            custom_candidates=custom_candidates,
        )

        published: list[VerifiedDiscoveryRecord] = []
        refutations: list[FalsificationVerdict] = []
        verifications: list[FormalVerificationVerdict] = []
        promoted: list[str] = []
        budget_exhausted = False

        for cand in candidates:
            if time.perf_counter() >= deadline:
                budget_exhausted = True
                break
            fv = self.falsify_conjecture(cand, active_seed)
            if fv.refuted:
                refutations.append(fv)
                continue
            if time.perf_counter() >= deadline:
                budget_exhausted = True
                break
            vv = self.verify_conjecture(
                cand,
                active_seed,
                falsification=fv,
                use_external_provers=use_external_provers,
            )
            verifications.append(vv)
            if vv.verified:
                rec = self.publish_verified(cand, fv, vv, active_seed, promote_primitive=True)
                published.append(rec)
                if rec.promoted_primitive_id:
                    promoted.append(rec.promoted_primitive_id)
                if len(published) >= max_publish_per_tick:
                    break
            else:
                # Failed verification also becomes a negative constraint
                neg_fv = FalsificationVerdict(
                    conjecture_id=cand.conjecture_id,
                    ast_signature=cand.ast_signature,
                    expression=cand.expression,
                    refuted=True,
                    cases_tested=max(1, fv.cases_tested),
                    counterexample={"verifier_failure": vv.failure_reason},
                    reason=f"verifier_rejected:{vv.failure_reason}",
                    strategy_used="formal_verifier_feedback",
                    falsifier_node=self.node_id,
                    elapsed_ms=vv.elapsed_ms,
                    negative_constraint_hash=_blake_hex(
                        f"{cand.ast_signature}:{vv.failure_reason}", person=b"sd-dneg", digest_size=12
                    ),
                )
                self.apply_negative_constraint_ttt(neg_fv, domain=active_seed.domain)
                self.archive.record_negative(neg_fv)
                refutations.append(neg_fv)

        return DiscoveryTickReport(
            seed_id=active_seed.seed_id,
            patterns_mined=len(patterns),
            candidates_proposed=len(candidates),
            skipped_negative=skipped_neg,
            falsified_count=len(refutations),
            verified_count=sum(1 for v in verifications if v.verified),
            published=tuple(published),
            refutations=tuple(refutations),
            verifications=tuple(verifications),
            promoted_primitives=tuple(promoted),
            ttt_negative_updates=self._ttt_negative_updates - ttt_before,
            budget_exhausted=budget_exhausted,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )

    def create_research_station(
        self,
        *,
        station_dir: str | Path | None = None,
        agenda: Any | None = None,
        role: str = "solo",
        num_plates: int = 8,
        plate_codec: str = "auto",
        limits: SandboxLimits | None = None,
        scheduler: Any | None = None,
        on_proactive_brief: Any | None = None,
        seed: int = 261206,
    ) -> Any:
        """Upgrade this engine into a persistent multi-generation ``ResearchStation`` (v2)."""
        from .research_station import ResearchStation

        root = Path(station_dir) if station_dir is not None else (
            self.archive.archive_dir / "research_station" if self.archive.archive_dir is not None else None
        )
        return ResearchStation(
            self,
            station_dir=root,
            agenda=agenda,
            node_id=self.node_id,
            role=role,
            num_plates=num_plates,
            plate_codec=plate_codec,
            limits=limits,
            scheduler=scheduler,
            on_proactive_brief=on_proactive_brief,
            seed=seed,
        )

    def run_research_campaign(
        self,
        *,
        track: str = "all",
        problem_ids: Sequence[str] = (),
        max_generations: int = 3,
        budget_minutes: float | None = None,
        time_budget_sec: float | None = None,
        station_dir: str | Path | None = None,
        agenda: Any | None = None,
        role: str = "solo",
        scheduler: Any | None = None,
        emit_proactive: bool = True,
        locale: str = "zh",
    ) -> Any:
        """Run a bounded multi-generation ``ResearchStation`` v2 campaign on this engine."""
        station = self.create_research_station(
            station_dir=station_dir,
            agenda=agenda,
            role=role,
            scheduler=scheduler,
        )
        try:
            return station.run_campaign(
                track=track,
                problem_ids=problem_ids,
                max_generations=max_generations,
                budget_minutes=budget_minutes,
                time_budget_sec=time_budget_sec,
                emit_proactive=emit_proactive,
                locale=locale,
            )
        finally:
            station.close()


def run_specialized_mesh_cycle(
    seed: DiscoverySeed,
    *,
    proposer: AutonomousDiscoveryEngine,
    falsifier: AutonomousDiscoveryEngine,
    verifier: AutonomousDiscoveryEngine,
    time_budget_sec: float = 3.0,
    max_candidates: int = 12,
    max_publish: int = 2,
    custom_candidates: Sequence[CandidateConjecture] = (),
    require_did_signatures: bool = True,
    use_external_provers: bool = True,
) -> MeshDiscoveryReport:
    """Execute a 3-node specialized discovery pipeline over owned mesh nodes.

    - **Node A (``proposer``)** compresses patterns and proposes signed executable conjectures.
    - **Node B (``falsifier``)** verifies Node A's signature, runs adversarial falsification,
      signs verdicts, and feeds refutations back to Node A's negative constraints & Agentic-TTT.
    - **Node C (``verifier``)** verifies Node A & B signatures, refuses anything refuted,
      executes formal/constructive verification in its sandbox, signs verdicts, and merges
      **ONLY machine-verified discoveries** + promoted ``DreamCoder`` abstractions across all 3 nodes.
    """
    t0 = time.perf_counter()
    deadline = t0 + max(0.1, float(time_budget_sec))

    has_all_ids = all(
        eng.identity is not None for eng in (proposer, falsifier, verifier)
    ) and verify_payload is not None
    enforce_sigs = bool(require_did_signatures and has_all_ids)
    allowed_dids = (
        {proposer.identity.did, falsifier.identity.did, verifier.identity.did}
        if has_all_ids
        else None
    )

    # Role A: Pattern Compression + Conjecture Proposal
    patterns = proposer.compress_patterns(seed) if (seed.observations or seed.constructive_spec) else []
    candidates, _ = proposer.propose_conjectures(
        seed,
        patterns,
        max_candidates=max_candidates,
        custom_candidates=custom_candidates,
    )

    refutations: list[FalsificationVerdict] = []
    published: list[VerifiedDiscoveryRecord] = []
    sig_rejections = 0

    # Role B: Falsify-First across all signed proposals and feed every refutation back to Node A
    survivors: list[tuple[CandidateConjecture, FalsificationVerdict]] = []
    for cand in candidates:
        if time.perf_counter() >= deadline:
            break
        if enforce_sigs:
            ok_p, _ = _verify_envelope(cand.signature_envelope, cand.signing_body(), allowed_dids=allowed_dids)
            if not ok_p:
                sig_rejections += 1
                continue
        fv = falsifier.falsify_conjecture(cand, seed)
        if fv.refuted:
            refutations.append(fv)
            # Propagate negative constraint + Agentic-TTT update back to Node A (Proposer)
            proposer.archive.record_negative(fv)
            proposer.apply_negative_constraint_ttt(fv, domain=seed.domain)
            continue
        survivors.append((cand, fv))

    # Role C: Verify BOTH proposer and falsifier DID signatures, then formally verify survivors
    for cand, fv in survivors:
        if time.perf_counter() >= deadline:
            break
        if enforce_sigs:
            ok_p, _ = _verify_envelope(cand.signature_envelope, cand.signing_body(), allowed_dids=allowed_dids)
            ok_f, _ = _verify_envelope(fv.signature_envelope, fv.signing_body(), allowed_dids=allowed_dids)
            if not ok_p or not ok_f:
                sig_rejections += 1
                continue

        vv = verifier.verify_conjecture(
            cand,
            seed,
            falsification=fv,
            use_external_provers=use_external_provers,
        )
        if vv.verified:
            rec = verifier.publish_verified(cand, fv, vv, seed, promote_primitive=True)
            published.append(rec)
            if len(published) >= max_publish:
                break
        else:
            neg = FalsificationVerdict(
                conjecture_id=cand.conjecture_id,
                ast_signature=cand.ast_signature,
                expression=cand.expression,
                refuted=True,
                cases_tested=max(1, fv.cases_tested),
                counterexample={"verifier_failure": vv.failure_reason},
                reason=f"verifier_rejected:{vv.failure_reason}",
                strategy_used="node_c_verifier_feedback",
                falsifier_node=verifier.node_id,
                elapsed_ms=vv.elapsed_ms,
                negative_constraint_hash=_blake_hex(
                    f"{cand.ast_signature}:{vv.failure_reason}", person=b"sd-dneg", digest_size=12
                ),
            )
            refutations.append(neg)
            for eng in (proposer, falsifier, verifier):
                eng.archive.record_negative(neg)
            proposer.apply_negative_constraint_ttt(neg, domain=seed.domain)

    # Merge ONLY machine-verified discoveries + DreamCoder Merkle bundles + PPR edges back to peers
    merged_nodes: list[str] = [verifier.node_id]
    if published:
        disc_bundle = verifier.archive.export_verified_bundle()
        abs_bundle = verifier.abstractions.export_merkle_bundle()
        ppr_edges = verifier.ppr_graph.export_edges()
        for peer in (proposer, falsifier):
            if peer is verifier:
                continue
            peer.archive.merge_verified_bundle(
                disc_bundle,
                require_did_signatures=enforce_sigs,
                allowed_dids=allowed_dids,
            )
            peer.abstractions.merge_merkle_bundle(abs_bundle)
            peer.ppr_graph.merge_edges(ppr_edges)
            merged_nodes.append(peer.node_id)

    return MeshDiscoveryReport(
        seed_id=seed.seed_id,
        proposer_node=proposer.node_id,
        falsifier_node=falsifier.node_id,
        verifier_node=verifier.node_id,
        proposed_count=len(candidates),
        falsified_count=len(refutations),
        verified_count=len(published),
        signature_rejections=sig_rejections,
        published=tuple(published),
        refutations=tuple(refutations),
        merged_to_nodes=tuple(dict.fromkeys(merged_nodes)),
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
    )


def format_discovery_proactive_message(
    record: VerifiedDiscoveryRecord,
    *,
    locale: str = "zh",
) -> tuple[str, str]:
    """Format a concise, zero-cliché proactive message & provenance tag for a verified discovery."""
    ph = record.proof_hash[:12]
    prim = f"，已沉淀原语 {record.promoted_primitive_id}" if record.promoted_primitive_id else ""
    if locale == "en":
        prim_en = f"; promoted {record.promoted_primitive_id}" if record.promoted_primitive_id else ""
        text = (
            f"Verified discovery [{record.domain}] {record.title}: "
            f"{record.expression} ({record.proof_method}, proof {ph}{prim_en})."
        )
        prov = f"Autonomous Discovery · {record.backend} · proof {ph}"
        return text, prov
    if locale == "ja":
        prim_ja = f"・プリミティブ {record.promoted_primitive_id} 登録" if record.promoted_primitive_id else ""
        text = (
            f"検証済み発見 [{record.domain}] {record.title}："
            f"{record.expression}（{record.proof_method}・proof {ph}{prim_ja}）。"
        )
        prov = f"自律発見 · {record.backend} · proof {ph}"
        return text, prov
    text = (
        f"验证突破 [{record.domain}] {record.title}：{record.expression}"
        f"（{record.proof_method}，proof {ph}{prim}）。"
    )
    prov = f"自主发现 · {record.backend} · proof {ph}"
    return text, prov


__all__ = [
    "AutonomousDiscoveryEngine",
    "CandidateConjecture",
    "DiscoveryArchive",
    "DiscoverySeed",
    "DiscoveryTickReport",
    "ExtractedPattern",
    "FalsificationVerdict",
    "FormalVerificationVerdict",
    "MeshDiscoveryReport",
    "VerifiedDiscoveryRecord",
    "build_smt2_query",
    "check_lean_source_clean",
    "detect_external_provers",
    "format_discovery_proactive_message",
    "run_specialized_mesh_cycle",
    "verify_lean4_source",
    "verify_z3_smt2",
]
