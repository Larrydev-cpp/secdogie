"""DreamCoder-Style Wake-Sleep Abstraction Library (``abstraction_library.py``).

Implements compounding symbolic-latent library learning inspired by *DreamCoder*
(Ellis et al., arXiv:2006.08381) paired with SecDogie's dual-clock ``HRMRecurrentCore``:

- **Wake Phase**: Solve tasks using the current primitive library + ``HRMRecurrentCore``.
  Verified solution traces (operator sequences and/or Python AST code) are appended to
  the episodic trace buffer; unverified traces are rejected fail-closed.
- **Abstraction Sleep Phase** (invoked during ``LifeDaemon`` ``SYNTHETIC_SLEEP``):
  1. Iteratively mines frequent contiguous sub-sequences across verified traces and
     canonical alpha-renamed Python AST subtrees (``$0, $1, ...`` via stdlib ``ast``).
  2. Ranks candidates by exact Minimum Description Length (MDL) compression gain:
     ``gain = support * (length - 1) - length = (support - 1) * (length - 1) - 1``.
  3. Promotes top positive-gain motifs into deterministic, content-addressed compound
     primitives (``abs_<hash>``) and rewrites stored traces in-place (enabling multi-level
     hierarchical primitive compounding across successive sleep cycles).
- **Cross-Device Merkle-DAG Sync**: ``export_merkle_bundle()`` / ``merge_merkle_bundle()``
  provide commutative, associative, idempotent primitive fusion across owned devices.

Strictly zero regular expressions, zero word blacklists, zero external weights (Red Lines R1–R2).
"""
from __future__ import annotations

import ast
import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from secdogie_citadel.cortex.hrm_recurrent import HRMReasoningResult, HRMRecurrentCore


def _canonical_hash(payload: str, *, person: bytes = b"sd-abs1", digest_size: int = 8) -> str:
    return hashlib.blake2b(payload.encode("utf-8"), digest_size=digest_size, person=person).hexdigest()


def _ops_to_vector(task_name: str, ops: tuple[str, ...], dim: int) -> np.ndarray:
    """Deterministic bipolar hashing of a task + compressed operator sequence into ``dim`` floats."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = [f"task:{task_name}", *[f"op:{op}" for op in ops]]
    for pos, tok in enumerate(tokens):
        h = hashlib.blake2b(f"{pos}:{tok}".encode(), digest_size=32, person=b"sd-opvec").digest()
        for i in range(dim):
            byte = h[i % len(h)]
            bit = (byte >> (i % 8)) & 1
            vec[i] += 1.0 if bit else -1.0
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 1e-8 else vec


def _alpha_rename_ast_node(node: ast.AST) -> str:
    """Serialize a Python AST subtree with deterministic alpha-renaming (``$0, $1, ...``).

    Zero regular expressions — operates purely on stdlib ``ast.AST`` nodes.
    """
    env: dict[str, str] = {}

    def _bind(name: str) -> str:
        if name not in env:
            env[name] = f"${len(env)}"
        return env[name]

    def _emit(cur: ast.AST) -> str:
        if isinstance(cur, ast.Name):
            return f"Name({_bind(cur.id)})"
        if isinstance(cur, ast.arg):
            return f"arg({_bind(cur.arg)})"
        if isinstance(cur, ast.Constant):
            tname = type(cur.value).__name__
            if isinstance(cur.value, (int, float, bool)) and cur.value in (0, 1, True, False):
                return f"Const({cur.value!r})"
            return f"Const<{tname}>"
        if isinstance(cur, ast.FunctionDef):
            args = ",".join(_emit(a) for a in cur.args.args)
            body = ";".join(_emit(s) for s in cur.body)
            return f"Fn({args})[{body}]"
        if isinstance(cur, ast.Attribute):
            return f"Attr({_emit(cur.value)}.{cur.attr})"
        if isinstance(cur, ast.Call):
            fn = _emit(cur.func)
            args = ",".join(_emit(a) for a in cur.args)
            return f"Call({fn}({args}))"
        parts: list[str] = []
        for fname, fval in ast.iter_fields(cur):
            if fname in ("ctx", "type_comment", "returns"):
                continue
            if isinstance(fval, ast.AST):
                parts.append(f"{fname}={_emit(fval)}")
            elif isinstance(fval, list):
                items = [
                    _emit(it) if isinstance(it, ast.AST) else repr(it)
                    for it in fval
                ]
                parts.append(f"{fname}=[{','.join(items)}]")
            elif fname == "name" and isinstance(fval, str):
                parts.append(f"name={_bind(fval)}")
        return f"{type(cur).__name__}({','.join(parts)})"

    return _emit(node)


def canonical_ast_subtrees(code: str, *, min_nodes: int = 4, max_nodes: int = 24) -> list[str]:
    """Extract canonical alpha-renamed Python AST subtree signatures from source ``code``."""
    src = code.strip()
    if not src:
        return []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []

    interesting_types = (
        ast.Call,
        ast.BinOp,
        ast.BoolOp,
        ast.Compare,
        ast.ListComp,
        ast.DictComp,
        ast.GeneratorExp,
        ast.If,
        ast.For,
        ast.Return,
        ast.Assign,
    )
    sigs: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, interesting_types):
            continue
        size = sum(1 for _ in ast.walk(node))
        if min_nodes <= size <= max_nodes:
            sigs.append(_alpha_rename_ast_node(node))
    return sigs


def _count_non_overlapping(seq: tuple[str, ...], pat: tuple[str, ...]) -> int:
    """Count non-overlapping left-to-right occurrences of ``pat`` in ``seq``."""
    m = len(pat)
    n = len(seq)
    if m == 0 or m > n:
        return 0
    count = 0
    i = 0
    while i <= n - m:
        if seq[i : i + m] == pat:
            count += 1
            i += m
        else:
            i += 1
    return count


def _replace_non_overlapping(
    seq: tuple[str, ...],
    pat: tuple[str, ...],
    replacement: str,
) -> tuple[tuple[str, ...], int]:
    """Replace non-overlapping occurrences of ``pat`` in ``seq`` with ``replacement``."""
    m = len(pat)
    n = len(seq)
    if m == 0 or m > n:
        return seq, 0
    out: list[str] = []
    replaced = 0
    i = 0
    while i < n:
        if i <= n - m and seq[i : i + m] == pat:
            out.append(replacement)
            replaced += 1
            i += m
        else:
            out.append(seq[i])
            i += 1
    return tuple(out), replaced


@dataclass(frozen=True)
class PrimitiveSpec:
    """Content-addressed reusable compound primitive synthesized during Abstraction Sleep."""

    prim_id: str
    name: str
    sub_ops: tuple[str, ...]
    ast_pattern: str
    arity: int
    support: int
    compression_gain: float
    origin_node: str
    hlc_epoch: str
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "prim_id": self.prim_id,
            "name": self.name,
            "sub_ops": list(self.sub_ops),
            "ast_pattern": self.ast_pattern,
            "arity": self.arity,
            "support": self.support,
            "compression_gain": self.compression_gain,
            "origin_node": self.origin_node,
            "hlc_epoch": self.hlc_epoch,
            "content_hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PrimitiveSpec:
        sub_ops = tuple(str(x) for x in data.get("sub_ops", ()))
        ast_pat = str(data.get("ast_pattern", ""))
        canonical_body = json.dumps({"sub_ops": list(sub_ops), "ast_pattern": ast_pat}, sort_keys=True)
        expected_hash = _canonical_hash(canonical_body, person=b"sd-primh", digest_size=12)
        got_hash = str(data.get("content_hash", ""))
        if got_hash and got_hash != expected_hash:
            raise ValueError(f"PrimitiveSpec content_hash mismatch: expected {expected_hash}, got {got_hash}")
        prim_id = str(data.get("prim_id") or f"abs_{expected_hash[:10]}")
        return cls(
            prim_id=prim_id,
            name=str(data.get("name") or prim_id),
            sub_ops=sub_ops,
            ast_pattern=ast_pat,
            arity=int(data.get("arity", 1)),
            support=int(data.get("support", 1)),
            compression_gain=float(data.get("compression_gain", 0.0)),
            origin_node=str(data.get("origin_node", "unknown")),
            hlc_epoch=str(data.get("hlc_epoch", "0:0")),
            content_hash=expected_hash,
        )


@dataclass(frozen=True)
class VerifiedTrace:
    """A verified Wake-phase solution trace eligible for Abstraction Sleep mining."""

    trace_id: str
    task_name: str
    ops: tuple[str, ...]
    code: str
    verified: bool
    compressed_ops: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "task_name": self.task_name,
            "ops": list(self.ops),
            "code": self.code,
            "verified": self.verified,
            "compressed_ops": list(self.compressed_ops),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VerifiedTrace:
        ops = tuple(str(x) for x in data.get("ops", ()))
        comp = tuple(str(x) for x in data.get("compressed_ops", ops))
        return cls(
            trace_id=str(data["trace_id"]),
            task_name=str(data["task_name"]),
            ops=ops,
            code=str(data.get("code", "")),
            verified=bool(data.get("verified", True)),
            compressed_ops=comp,
        )


@dataclass(frozen=True)
class SleepAbstractionReport:
    """Quantitative summary emitted after one DreamCoder Abstraction Sleep cycle."""

    new_primitives: tuple[PrimitiveSpec, ...]
    traces_scanned: int
    mdl_before: int
    mdl_after: int
    compression_ratio: float
    ast_patterns_mined: int
    merkle_root: str


class AbstractionLibrary:
    """Persistent Wake-Sleep primitive library with exact MDL compression and Merkle-DAG sync."""

    FORMAT_VERSION = 1

    def __init__(self, *, node_id: str = "node-local") -> None:
        self.node_id = str(node_id)
        self._primitives: dict[str, PrimitiveSpec] = {}
        self._traces: dict[str, VerifiedTrace] = {}
        self._logical_clock: int = 0
        self._sleep_rounds: int = 0

    def __len__(self) -> int:
        return len(self._primitives)

    @property
    def primitives(self) -> tuple[PrimitiveSpec, ...]:
        return tuple(self._primitives[k] for k in sorted(self._primitives.keys()))

    @property
    def traces(self) -> tuple[VerifiedTrace, ...]:
        return tuple(self._traces[k] for k in sorted(self._traces.keys()))

    @property
    def sleep_rounds(self) -> int:
        return self._sleep_rounds

    def _next_hlc(self) -> str:
        self._logical_clock += 1
        return f"{int(time.time())}:{self._logical_clock}:{self.node_id}"

    def _make_primitive(
        self,
        *,
        sub_ops: tuple[str, ...],
        ast_pattern: str = "",
        support: int,
        compression_gain: float,
        name: str = "",
        origin_node: str | None = None,
        hlc_epoch: str | None = None,
    ) -> PrimitiveSpec:
        canonical_body = json.dumps({"sub_ops": list(sub_ops), "ast_pattern": ast_pattern}, sort_keys=True)
        content_hash = _canonical_hash(canonical_body, person=b"sd-primh", digest_size=12)
        prim_id = f"abs_{content_hash[:10]}"
        arity = max(1, ast_pattern.count("$") if ast_pattern else 1)
        return PrimitiveSpec(
            prim_id=prim_id,
            name=name or prim_id,
            sub_ops=sub_ops,
            ast_pattern=ast_pattern,
            arity=arity,
            support=int(support),
            compression_gain=round(float(compression_gain), 4),
            origin_node=origin_node or self.node_id,
            hlc_epoch=hlc_epoch or self._next_hlc(),
            content_hash=content_hash,
        )

    def register_primitive(self, spec: PrimitiveSpec) -> bool:
        """Register a ``PrimitiveSpec`` idempotently (returns True if newly added)."""
        existing = self._primitives.get(spec.prim_id)
        if existing is not None:
            # Keep deterministic tie-break with higher observed support
            if spec.support > existing.support or spec.compression_gain > existing.compression_gain:
                self._primitives[spec.prim_id] = PrimitiveSpec(
                    prim_id=existing.prim_id,
                    name=existing.name,
                    sub_ops=existing.sub_ops,
                    ast_pattern=existing.ast_pattern or spec.ast_pattern,
                    arity=existing.arity,
                    support=max(existing.support, spec.support),
                    compression_gain=max(existing.compression_gain, spec.compression_gain),
                    origin_node=min(existing.origin_node, spec.origin_node),
                    hlc_epoch=min(existing.hlc_epoch, spec.hlc_epoch),
                    content_hash=existing.content_hash,
                )
            return False
        self._primitives[spec.prim_id] = spec
        return True

    def record_verified_trace(
        self,
        task_name: str,
        ops: tuple[str, ...] | list[str],
        *,
        code: str = "",
        verified: bool = True,
    ) -> VerifiedTrace | None:
        """Record a verified Wake-phase trace. Unverified traces are rejected fail-closed."""
        if not verified:
            return None
        op_tuple = tuple(str(o).strip() for o in ops if str(o).strip())
        clean_code = code.strip()
        if not op_tuple and not clean_code:
            return None
        trace_id = _canonical_hash(
            json.dumps({"task": task_name, "ops": list(op_tuple), "code": clean_code}, sort_keys=True),
            person=b"sd-trcid",
            digest_size=10,
        )
        compressed, _ = self.compress_ops(op_tuple)
        trace = VerifiedTrace(
            trace_id=trace_id,
            task_name=str(task_name),
            ops=op_tuple,
            code=clean_code,
            verified=True,
            compressed_ops=compressed,
        )
        self._traces[trace_id] = trace
        return trace

    def _ordered_op_primitives(self) -> list[PrimitiveSpec]:
        """Order primitives deterministically so multi-level compression applies bottom-up then longest-first."""
        op_prims = [p for p in self._primitives.values() if len(p.sub_ops) >= 2]
        # Primitives whose sub_ops contain only base ops (depth 1) run before higher-order wrappers (depth 2+)
        memo: dict[str, int] = {}

        def _depth(pid: str, seen: set[str]) -> int:
            if pid in memo:
                return memo[pid]
            spec = self._primitives.get(pid)
            if spec is None or pid in seen:
                return 0
            nxt_seen = seen | {pid}
            d = 1 + max((_depth(tok, nxt_seen) for tok in spec.sub_ops if tok in self._primitives), default=0)
            memo[pid] = d
            return d

        op_prims.sort(
            key=lambda p: (
                _depth(p.prim_id, set()),
                -len(p.sub_ops),
                -p.compression_gain,
                p.prim_id,
            )
        )
        return op_prims

    def compress_ops(self, ops: tuple[str, ...] | list[str]) -> tuple[tuple[str, ...], int]:
        """Rewrite ``ops`` with registered primitives, returning ``(compressed_ops, shortcuts_used)``."""
        cur = tuple(str(o) for o in ops)
        if not cur or not self._primitives:
            return cur, 0
        total_shortcuts = 0
        ordered = self._ordered_op_primitives()
        # Allow multi-pass reduction so compound primitives composed of inner primitives also fire
        for _ in range(4):
            changed = False
            for spec in ordered:
                cur, replaced = _replace_non_overlapping(cur, spec.sub_ops, spec.prim_id)
                if replaced > 0:
                    total_shortcuts += replaced
                    changed = True
            if not changed:
                break
        return cur, total_shortcuts

    def expand_ops(self, ops: tuple[str, ...] | list[str], *, max_depth: int = 8) -> tuple[str, ...]:
        """Losslessly expand compound ``abs_*`` primitives back into base operator sequences."""
        cur = tuple(str(o) for o in ops)
        for _ in range(max_depth):
            out: list[str] = []
            changed = False
            for tok in cur:
                spec = self._primitives.get(tok)
                if spec is not None and spec.sub_ops:
                    out.extend(spec.sub_ops)
                    changed = True
                else:
                    out.append(tok)
            cur = tuple(out)
            if not changed:
                break
        return cur

    def solve_with_hrm(
        self,
        task_name: str,
        ops: tuple[str, ...] | list[str],
        hrm: HRMRecurrentCore,
        *,
        problem_vec: np.ndarray | None = None,
        max_steps: int | None = None,
    ) -> tuple[tuple[str, ...], int, HRMReasoningResult]:
        """Wake-phase execution: compress ``ops`` with library, then unroll ``HRMRecurrentCore``."""
        compressed, shortcuts = self.compress_ops(ops)
        vec = (
            problem_vec
            if problem_vec is not None
            else _ops_to_vector(task_name, compressed, hrm.dim)
        )
        subgoals = tuple(
            _ops_to_vector(f"{task_name}:{idx}", (tok,), hrm.dim)
            for idx, tok in enumerate(compressed)
        )
        res = hrm.solve(
            vec,
            subgoal_vecs=subgoals,
            complexity_ops=max(1, len(compressed)),
            primitive_shortcuts=shortcuts,
            max_steps=max_steps,
        )
        return compressed, shortcuts, res

    def _library_mdl_cost(self) -> int:
        return sum(len(p.sub_ops) for p in self._primitives.values() if p.sub_ops)

    def run_abstraction_sleep(
        self,
        *,
        min_support: int = 2,
        min_len: int = 2,
        max_len: int = 6,
        max_new: int = 8,
    ) -> SleepAbstractionReport:
        """Run DreamCoder Abstraction Sleep over all recorded verified traces.

        Iteratively extracts the highest positive-MDL-gain contiguous sub-sequence across
        traces, annotates it with frequent alpha-renamed Python AST subtrees when trace code
        is present, registers the new primitive, and rewrites all stored traces in-place.
        """
        self._sleep_rounds += 1
        trace_list = [self._traces[k] for k in sorted(self._traces.keys()) if self._traces[k].verified]
        if not trace_list:
            return SleepAbstractionReport(
                new_primitives=(),
                traces_scanned=0,
                mdl_before=self._library_mdl_cost(),
                mdl_after=self._library_mdl_cost(),
                compression_ratio=1.0,
                ast_patterns_mined=0,
                merkle_root=self.merkle_root_hex(),
            )

        # Ensure every trace starts compressed under existing primitives
        working: dict[str, tuple[str, ...]] = {}
        for tr in trace_list:
            comp, _ = self.compress_ops(tr.ops)
            working[tr.trace_id] = comp

        mdl_before = sum(len(seq) for seq in working.values())

        # Mine alpha-renamed Python AST subtrees across traces that include code
        ast_counts: Counter[str] = Counter()
        trace_ast_sets: dict[str, set[str]] = {}
        for tr in trace_list:
            if tr.code:
                subs = set(canonical_ast_subtrees(tr.code))
                trace_ast_sets[tr.trace_id] = subs
                for sig in subs:
                    ast_counts[sig] += 1
        frequent_ast = [
            (sig, cnt)
            for sig, cnt in ast_counts.items()
            if cnt >= max(2, int(min_support))
        ]
        frequent_ast.sort(key=lambda item: (-item[1], -len(item[0]), item[0]))

        new_prims: list[PrimitiveSpec] = []
        existing_sub_ops = {p.sub_ops for p in self._primitives.values() if p.sub_ops}
        existing_ast_pats = {p.ast_pattern for p in self._primitives.values() if p.ast_pattern}

        lo = max(2, int(min_len))
        hi = max(lo, int(max_len))
        sup_floor = max(2, int(min_support))

        for _ in range(max(0, int(max_new))):
            candidates: set[tuple[str, ...]] = set()
            for seq in working.values():
                n = len(seq)
                for length in range(lo, min(hi, n) + 1):
                    for i in range(0, n - length + 1):
                        pat = seq[i : i + length]
                        if pat not in existing_sub_ops:
                            candidates.add(pat)
            if not candidates:
                break

            best_pat: tuple[str, ...] | None = None
            best_gain = 0
            best_support = 0
            best_trace_ids: list[str] = []

            for pat in sorted(candidates):
                total_occ = 0
                hit_traces: list[str] = []
                for tid, seq in working.items():
                    c = _count_non_overlapping(seq, pat)
                    if c > 0:
                        total_occ += c
                        hit_traces.append(tid)
                if total_occ < sup_floor:
                    continue
                # Exact MDL gain: trace_savings - def_cost = total_occ*(L-1) - L = (total_occ-1)*(L-1) - 1
                gain = (total_occ - 1) * (len(pat) - 1) - 1
                if gain <= 0:
                    continue
                if (
                    best_pat is None
                    or gain > best_gain
                    or (gain == best_gain and len(pat) > len(best_pat))
                    or (gain == best_gain and len(pat) == len(best_pat) and total_occ > best_support)
                ):
                    best_pat = pat
                    best_gain = gain
                    best_support = total_occ
                    best_trace_ids = hit_traces

            if best_pat is None:
                break

            # Attach the highest-support alpha-renamed AST pattern co-occurring on those traces, if any
            co_ast = ""
            if frequent_ast and best_trace_ids:
                best_co_cnt = 0
                for sig, _cnt in frequent_ast:
                    co_cnt = sum(1 for tid in best_trace_ids if sig in trace_ast_sets.get(tid, set()))
                    if co_cnt >= sup_floor and co_cnt > best_co_cnt:
                        best_co_cnt = co_cnt
                        co_ast = sig

            spec = self._make_primitive(
                sub_ops=best_pat,
                ast_pattern=co_ast,
                support=best_support,
                compression_gain=float(best_gain),
            )
            if self.register_primitive(spec):
                new_prims.append(spec)
                existing_sub_ops.add(best_pat)
                if co_ast:
                    existing_ast_pats.add(co_ast)

            # Rewrite all working traces immediately so subsequent iterations can compound
            for tid in list(working.keys()):
                rewritten, _ = _replace_non_overlapping(working[tid], best_pat, spec.prim_id)
                working[tid] = rewritten

        # Also promote pure alpha-renamed AST patterns if caller supplied code-only traces
        remaining_budget = max(0, int(max_new) - len(new_prims))
        for sig, cnt in frequent_ast:
            if remaining_budget <= 0:
                break
            if sig in existing_ast_pats:
                continue
            token_est = max(2, sig.count("("))
            gain = (cnt - 1) * (token_est - 1) - 1
            if gain <= 0:
                continue
            # Only create standalone AST primitive when traces had no ops covering it
            if any(not tr.ops and sig in trace_ast_sets.get(tr.trace_id, set()) for tr in trace_list):
                spec = self._make_primitive(
                    sub_ops=(),
                    ast_pattern=sig,
                    support=cnt,
                    compression_gain=float(gain),
                )
                if self.register_primitive(spec):
                    new_prims.append(spec)
                    existing_ast_pats.add(sig)
                    remaining_budget -= 1

        # Update stored VerifiedTrace.compressed_ops
        for tr in trace_list:
            self._traces[tr.trace_id] = VerifiedTrace(
                trace_id=tr.trace_id,
                task_name=tr.task_name,
                ops=tr.ops,
                code=tr.code,
                verified=True,
                compressed_ops=working[tr.trace_id],
            )

        mdl_after = sum(len(seq) for seq in working.values())
        ratio = (mdl_before / max(1, mdl_after)) if mdl_before > 0 else 1.0
        return SleepAbstractionReport(
            new_primitives=tuple(new_prims),
            traces_scanned=len(trace_list),
            mdl_before=mdl_before,
            mdl_after=mdl_after,
            compression_ratio=round(ratio, 4),
            ast_patterns_mined=len(frequent_ast),
            merkle_root=self.merkle_root_hex(),
        )

    def merkle_root_hex(self) -> str:
        """Order-independent Merkle-style digest over all registered primitives."""
        h = hashlib.blake2b(digest_size=16, person=b"sd-absmk")
        for pid in sorted(self._primitives.keys()):
            spec = self._primitives[pid]
            h.update(f"{spec.prim_id}:{spec.content_hash}|".encode())
        return h.hexdigest()

    def export_merkle_bundle(self) -> dict[str, Any]:
        """Export a verifiable, order-independent primitive bundle for cross-device sync."""
        prims = [self._primitives[k].to_dict() for k in sorted(self._primitives.keys())]
        return {
            "format_version": self.FORMAT_VERSION,
            "node_id": self.node_id,
            "merkle_root": self.merkle_root_hex(),
            "primitives": prims,
        }

    def merge_merkle_bundle(self, bundle: dict[str, Any]) -> int:
        """Commutatively & idempotently merge primitives from a peer node bundle.

        Verifies every primitive's ``content_hash`` (fail-closed on tampering) and
        re-compresses locally stored traces whenever new primitives arrive.
        """
        raw_prims = bundle.get("primitives") or []
        added = 0
        for item in raw_prims:
            spec = item if isinstance(item, PrimitiveSpec) else PrimitiveSpec.from_dict(item)
            if self.register_primitive(spec):
                added += 1
        if added > 0:
            for tid, tr in list(self._traces.items()):
                comp, _ = self.compress_ops(tr.ops)
                self._traces[tid] = VerifiedTrace(
                    trace_id=tr.trace_id,
                    task_name=tr.task_name,
                    ops=tr.ops,
                    code=tr.code,
                    verified=tr.verified,
                    compressed_ops=comp,
                )
        return added

    def save(self, path: str | Path) -> str:
        """Persist library + verified traces to JSON with SHA-256 integrity envelope."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format_version": self.FORMAT_VERSION,
            "node_id": self.node_id,
            "logical_clock": self._logical_clock,
            "sleep_rounds": self._sleep_rounds,
            "merkle_root": self.merkle_root_hex(),
            "primitives": [self._primitives[k].to_dict() for k in sorted(self._primitives.keys())],
            "traces": [self._traces[k].to_dict() for k in sorted(self._traces.keys())],
        }
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        digest = hashlib.sha256(canonical).hexdigest()
        envelope = {"sha256": digest, "payload": payload}
        p.write_text(json.dumps(envelope, indent=2, ensure_ascii=False), encoding="utf-8")
        return digest

    @classmethod
    def load(cls, path: str | Path, *, expected_sha256: str = "") -> AbstractionLibrary:
        """Load and SHA-256 verify a persisted ``AbstractionLibrary`` (fail-closed)."""
        envelope = json.loads(Path(path).read_text(encoding="utf-8"))
        payload = envelope["payload"]
        got_digest = str(envelope["sha256"])
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        actual_digest = hashlib.sha256(canonical).hexdigest()
        if got_digest != actual_digest:
            raise ValueError(f"AbstractionLibrary SHA-256 mismatch: expected {actual_digest}, got {got_digest}")
        if expected_sha256 and actual_digest != expected_sha256:
            raise ValueError(f"AbstractionLibrary external SHA-256 mismatch: expected {expected_sha256}, got {actual_digest}")

        lib = cls(node_id=str(payload.get("node_id", "node-local")))
        lib._logical_clock = int(payload.get("logical_clock", 0))
        lib._sleep_rounds = int(payload.get("sleep_rounds", 0))
        for item in payload.get("primitives", []):
            lib.register_primitive(PrimitiveSpec.from_dict(item))
        for item in payload.get("traces", []):
            tr = VerifiedTrace.from_dict(item)
            if tr.verified:
                lib._traces[tr.trace_id] = tr
        expected_root = str(payload.get("merkle_root", ""))
        if expected_root and lib.merkle_root_hex() != expected_root:
            raise ValueError("AbstractionLibrary merkle_root mismatch after load")
        return lib


@dataclass(frozen=True)
class CompiledSkillMacro:
    """Reusable deterministic skill macro compiled from verified traces or git-fix transitions."""

    macro_id: str
    err_signature: str
    ops: tuple[str, ...]
    ast_pattern: str
    support: int
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "macro_id": self.macro_id,
            "err_signature": self.err_signature,
            "ops": list(self.ops),
            "ast_pattern": self.ast_pattern,
            "support": self.support,
            "content_hash": self.content_hash,
        }


def compile_skill_macros(
    library: AbstractionLibrary,
    *,
    transitions: tuple[Any, ...] | list[Any] = (),
    min_support: int = 1,
) -> tuple[CompiledSkillMacro, ...]:
    """Compile verified traces and StepJEPA transitions into reusable ``CompiledSkillMacro`` entries."""
    compiled: dict[str, CompiledSkillMacro] = {}

    # 1. Promote verified StepJEPA fix trajectories (strictly verified_pass == True)
    for tr in transitions:
        if not bool(getattr(tr, "verified_pass", False)):
            continue
        err_sig = str(getattr(tr, "err_code", "unknown") or "unknown")
        diff_src = str(getattr(tr, "action_ast_diff", "") or "")
        ops = tuple(str(o) for o in getattr(tr, "ops", ()) if str(o).strip())
        if not ops:
            ops = (f"fix:{err_sig}", "verify_pass")
        body = json.dumps({"err": err_sig, "ops": list(ops), "ast": diff_src}, sort_keys=True)
        ch = _canonical_hash(body, person=b"sd-mac1", digest_size=12)
        mid = f"macro_{ch[:10]}"
        prev = compiled.get(mid)
        support = (prev.support + 1) if prev is not None else 1
        compiled[mid] = CompiledSkillMacro(
            macro_id=mid,
            err_signature=err_sig,
            ops=ops,
            ast_pattern=diff_src,
            support=support,
            content_hash=ch,
        )
        library.record_verified_trace(
            task_name=f"trace:{err_sig}:{ch[:8]}",
            ops=ops,
            code=diff_src if diff_src.startswith("def ") else "",
            verified=True,
        )

    # 2. Run DreamCoder Abstraction Sleep on verified traces in library
    if library.traces:
        library.run_abstraction_sleep(min_support=max(2, int(min_support)))
        for prim in library.primitives:
            body = json.dumps({"prim": prim.prim_id, "ops": list(prim.sub_ops), "ast": prim.ast_pattern}, sort_keys=True)
            ch = _canonical_hash(body, person=b"sd-mac1", digest_size=12)
            mid = f"macro_{ch[:10]}"
            if mid not in compiled and prim.support >= int(min_support):
                compiled[mid] = CompiledSkillMacro(
                    macro_id=mid,
                    err_signature=prim.name,
                    ops=prim.sub_ops,
                    ast_pattern=prim.ast_pattern,
                    support=prim.support,
                    content_hash=ch,
                )

    out = [m for m in compiled.values() if m.support >= int(min_support)]
    out.sort(key=lambda m: (-m.support, m.macro_id))
    return tuple(out)


__all__ = [
    "AbstractionLibrary",
    "CompiledSkillMacro",
    "PrimitiveSpec",
    "SleepAbstractionReport",
    "VerifiedTrace",
    "canonical_ast_subtrees",
    "compile_skill_macros",
]
