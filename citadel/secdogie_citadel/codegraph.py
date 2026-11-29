"""Long-Project Deterministic AST Code Graph with 128-Byte Sememe-VSA Coordinates.

Builds a full-repository structural graph asynchronously in a background daemon thread using
Python's built-in ``ast`` module so node/studio port startup is never blocked:

- **Relations**: ``defines``, ``calls``, ``imports``, ``inherits`` (deterministic traversal).
- **128-Byte Sememe-VSA Coordinates**: every function, async function, method, and class node
  carries a packed 128-byte (1,024-bit) ``Sememe-VSA`` coordinate combining semantic concepts
  with identifier sub-tokens, enabling millisecond vectorized ``XOR + POPCNT`` lookup even for
  natural-language queries.
- **``query_ego_graph(symbol_or_query, hops=2, max_nodes=12)``**: locates a bounded local
  call/inheritance/definition subgraph in milliseconds for long-project coding tasks.
- **ACT-R Working Memory Bridge (``neighbor_weights``)**: feeds structural 1-hop / 2-hop code
  neighbors directly into ``WorkingMemory`` spreading activation ``sum(W_j * S_ji)``.

Zero regular expressions, zero pretrained weights, pure stdlib ``ast`` + ``Sememe-VSA``.
"""
from __future__ import annotations

import ast
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]

from .cortex.sememe_vsa import (
    _POPCNT_NP,
    DIM,
    PACKED_BYTES,
    _bipolar_vec,
    encode_float,
    hamming_similarity_bytes,
    quantize_pack,
)

RELATION_DEFINES = "defines"
RELATION_CALLS = "calls"
RELATION_IMPORTS = "imports"
RELATION_INHERITS = "inherits"

_RELATION_PRIORITY = {
    RELATION_CALLS: 0,
    RELATION_INHERITS: 1,
    RELATION_DEFINES: 2,
    RELATION_IMPORTS: 3,
}

_SKIP_DIRS = frozenset({
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "build",
    "dist",
    ".eggs",
    "target",
})

_SYMBOL_KINDS = frozenset({"class", "function", "async_function", "method"})


def split_identifier_tokens(text: str) -> list[str]:
    """Split CamelCase, snake_case, and dotted paths into lowercase tokens without regex."""
    tokens: list[str] = []
    cur: list[str] = []

    def _flush() -> None:
        if cur:
            tok = "".join(cur).lower()
            if len(tok) >= 2 or any(ord(c) > 127 for c in tok):
                tokens.append(tok)
            cur.clear()

    n = len(text)
    for i, ch in enumerate(text):
        if ch.isalnum() or ord(ch) > 127:
            if (
                cur
                and ch.isupper()
                and (
                    cur[-1].islower()
                    or (cur[-1].isupper() and i + 1 < n and text[i + 1].islower())
                )
            ):
                _flush()
            cur.append(ch)
        else:
            _flush()
    _flush()
    return tokens


def encode_code_vsa(name: str, *, kind: str = "", docstring_head: str = "", args: tuple[str, ...] = ()) -> bytes:
    """Compute a deterministic 128-byte Sememe-VSA coordinate for a code symbol or query."""
    id_tokens = split_identifier_tokens(name)
    for a in args[:6]:
        if a not in ("self", "cls"):
            id_tokens.extend(split_identifier_tokens(a))
    natural = " ".join(part for part in (" ".join(id_tokens), docstring_head.strip()) if part).strip() or name

    sem_vec = encode_float(natural)
    unique_toks = list(dict.fromkeys(id_tokens + split_identifier_tokens(docstring_head)))[:24]

    if np is not None:
        acc = np.asarray(sem_vec, dtype=np.float32).copy()
        if kind:
            acc += 0.25 * _bipolar_vec(f"CODE_KIND:{kind}")
        if unique_toks:
            tok_w = 0.65 / (len(unique_toks) ** 0.5)
            for tok in unique_toks:
                acc += tok_w * _bipolar_vec(f"CODE_TOK:{tok}")
        return quantize_pack(acc)

    acc_py = list(sem_vec)
    if kind:
        kv = _bipolar_vec(f"CODE_KIND:{kind}")
        for idx in range(DIM):
            acc_py[idx] += 0.25 * kv[idx]
    if unique_toks:
        tok_w = 0.65 / (len(unique_toks) ** 0.5)
        for tok in unique_toks:
            tv = _bipolar_vec(f"CODE_TOK:{tok}")
            for idx in range(DIM):
                acc_py[idx] += tok_w * tv[idx]
    return quantize_pack(acc_py)


def _unparse_name(node: ast.AST | None) -> str:
    if node is None:
        return ""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _unparse_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Subscript):
        return _unparse_name(node.value)
    if isinstance(node, ast.Call):
        return _unparse_name(node.func)
    return ""


def _doc_head(node: ast.AST) -> str:
    if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return ""
    doc = ast.get_docstring(node, clean=True) or ""
    if not doc:
        return ""
    first = doc.splitlines()[0].strip()
    return first[:120]


def _arg_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[str, ...]:
    a = node.args
    names = [x.arg for x in a.posonlyargs] + [x.arg for x in a.args] + [x.arg for x in a.kwonlyargs]
    if a.vararg:
        names.append("*" + a.vararg.arg)
    if a.kwarg:
        names.append("**" + a.kwarg.arg)
    return tuple(names)


@dataclass(frozen=True)
class CodeNode:
    """One deterministic AST symbol node with an optional 128-byte Sememe-VSA coordinate."""

    node_id: str
    name: str
    qualname: str
    kind: str  # module | class | function | async_function | method | external
    file_path: str = ""
    lineno: int = 0
    end_lineno: int = 0
    signature: str = ""
    docstring_head: str = ""
    vsa_coord: bytes = b""

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "name": self.name,
            "qualname": self.qualname,
            "kind": self.kind,
            "file_path": self.file_path,
            "lineno": self.lineno,
            "end_lineno": self.end_lineno,
            "signature": self.signature,
            "docstring_head": self.docstring_head,
            "vsa_bytes": len(self.vsa_coord),
        }


@dataclass(frozen=True)
class CodeEdge:
    """One directed structural edge: ``defines``, ``calls``, ``imports``, or ``inherits``."""

    src: str
    dst: str
    relation: str
    weight: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "src": self.src,
            "dst": self.dst,
            "relation": self.relation,
            "weight": self.weight,
        }


@dataclass(frozen=True)
class EgoGraph:
    """Bounded local subgraph returned by ``CodeGraph.query_ego_graph``."""

    query: str
    seeds: tuple[str, ...]
    nodes: tuple[CodeNode, ...]
    edges: tuple[CodeEdge, ...]
    elapsed_ms: float

    @property
    def node_ids(self) -> tuple[str, ...]:
        return tuple(n.node_id for n in self.nodes)

    @property
    def symbol_names(self) -> tuple[str, ...]:
        return tuple(n.name for n in self.nodes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "seeds": list(self.seeds),
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "elapsed_ms": round(self.elapsed_ms, 3),
        }


@dataclass
class _RawFileInfo:
    rel_path: str
    mod_name: str
    mod_id: str
    nodes: list[CodeNode] = field(default_factory=list)
    local_defs: dict[str, str] = field(default_factory=dict)  # qualname/name -> node_id
    imports: list[tuple[str, str]] = field(default_factory=list)  # (alias, full_target)
    raw_defines: list[tuple[str, str]] = field(default_factory=list)
    raw_inherits: list[tuple[str, str]] = field(default_factory=list)
    raw_calls: list[tuple[str, str, str]] = field(default_factory=list)  # (caller_id, class_qual, callee_expr)


@dataclass
class _GraphSnapshot:
    root: str = ""
    nodes: dict[str, CodeNode] = field(default_factory=dict)
    edges: tuple[CodeEdge, ...] = ()
    out_adj: dict[str, list[CodeEdge]] = field(default_factory=dict)
    in_adj: dict[str, list[CodeEdge]] = field(default_factory=dict)
    by_name: dict[str, list[str]] = field(default_factory=dict)
    by_qual: dict[str, list[str]] = field(default_factory=dict)
    by_token: dict[str, list[str]] = field(default_factory=dict)
    vsa_ids: tuple[str, ...] = ()
    vsa_matrix: object = None
    files_indexed: int = 0
    build_ms: float = 0.0


def _module_name_for(rel_posix: str) -> str:
    if rel_posix.endswith("/__init__.py"):
        base = rel_posix[: -len("/__init__.py")]
    elif rel_posix.endswith(".py"):
        base = rel_posix[:-3]
    else:
        base = rel_posix
    return base.replace("/", ".").strip(".")


def _parse_python_file(path: Path, rel_posix: str) -> _RawFileInfo | None:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=rel_posix)
    except (OSError, SyntaxError, ValueError):
        return None

    mod_name = _module_name_for(rel_posix)
    mod_id = f"{rel_posix}::<module>"
    info = _RawFileInfo(rel_path=rel_posix, mod_name=mod_name, mod_id=mod_id)

    mod_node = CodeNode(
        node_id=mod_id,
        name=mod_name.rsplit(".", 1)[-1] if mod_name else rel_posix,
        qualname=mod_name or rel_posix,
        kind="module",
        file_path=rel_posix,
        lineno=1,
        end_lineno=getattr(tree, "end_lineno", 1) or 1,
        docstring_head=_doc_head(tree),
        vsa_coord=b"",
    )
    info.nodes.append(mod_node)

    # Record imports at module level (and inside functions via walk)
    def _record_import(node: ast.Import | ast.ImportFrom) -> None:
        if isinstance(node, ast.Import):
            for alias in node.names:
                as_name = alias.asname or alias.name.split(".")[0]
                info.imports.append((as_name, alias.name))
        elif isinstance(node, ast.ImportFrom):
            prefix = ""
            if node.level > 0:
                parts = mod_name.split(".") if mod_name else []
                # For package __init__.py level=1 stays in same package; for module level=1 strips filename
                drop = node.level - 1 if rel_posix.endswith("/__init__.py") else node.level
                base_parts = parts[: max(0, len(parts) - drop)]
                prefix = ".".join(base_parts)
            mod_part = node.module or ""
            full_mod = f"{prefix}.{mod_part}".strip(".") if prefix else mod_part
            for alias in node.names:
                if alias.name == "*":
                    if full_mod:
                        info.imports.append(("*", full_mod))
                    continue
                as_name = alias.asname or alias.name
                target = f"{full_mod}.{alias.name}".strip(".") if full_mod else alias.name
                info.imports.append((as_name, target))

    def _collect_calls(body: list[ast.stmt], caller_id: str, class_qual: str) -> None:
        stack: list[ast.AST] = list(body)
        while stack:
            cur = stack.pop()
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                # Nested scopes collect their own calls
                continue
            if isinstance(cur, (ast.Import, ast.ImportFrom)):
                _record_import(cur)
                continue
            if isinstance(cur, ast.Call):
                callee = _unparse_name(cur.func)
                if callee:
                    info.raw_calls.append((caller_id, class_qual, callee))
            stack.extend(ast.iter_child_nodes(cur))

    def _visit_block(stmts: list[ast.stmt], parent_id: str, prefix: str, class_qual: str) -> None:
        for st in stmts:
            if isinstance(st, (ast.Import, ast.ImportFrom)):
                _record_import(st)
            elif isinstance(st, ast.ClassDef):
                qual = f"{prefix}.{st.name}" if prefix else st.name
                cid = f"{rel_posix}::{qual}"
                doc = _doc_head(st)
                coord = encode_code_vsa(st.name, kind="class", docstring_head=doc)
                node = CodeNode(
                    node_id=cid,
                    name=st.name,
                    qualname=qual,
                    kind="class",
                    file_path=rel_posix,
                    lineno=st.lineno,
                    end_lineno=getattr(st, "end_lineno", st.lineno) or st.lineno,
                    docstring_head=doc,
                    vsa_coord=coord,
                )
                info.nodes.append(node)
                info.local_defs[qual] = cid
                info.local_defs.setdefault(st.name, cid)
                info.raw_defines.append((parent_id, cid))
                for base in st.bases:
                    bname = _unparse_name(base)
                    if bname:
                        info.raw_inherits.append((cid, bname))
                _visit_block(st.body, cid, qual, qual)
            elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{prefix}.{st.name}" if prefix else st.name
                fid = f"{rel_posix}::{qual}"
                kind = "method" if class_qual and prefix == class_qual else (
                    "async_function" if isinstance(st, ast.AsyncFunctionDef) else "function"
                )
                args = _arg_names(st)
                doc = _doc_head(st)
                coord = encode_code_vsa(st.name, kind=kind, docstring_head=doc, args=args)
                node = CodeNode(
                    node_id=fid,
                    name=st.name,
                    qualname=qual,
                    kind=kind,
                    file_path=rel_posix,
                    lineno=st.lineno,
                    end_lineno=getattr(st, "end_lineno", st.lineno) or st.lineno,
                    signature=f"({', '.join(args)})",
                    docstring_head=doc,
                    vsa_coord=coord,
                )
                info.nodes.append(node)
                info.local_defs[qual] = fid
                if not class_qual:
                    info.local_defs.setdefault(st.name, fid)
                info.raw_defines.append((parent_id, fid))
                _collect_calls(st.body, fid, class_qual)
                _visit_block(st.body, fid, qual, class_qual)

    _collect_calls(tree.body, mod_id, "")
    _visit_block(tree.body, mod_id, "", "")
    return info


def _iter_py_files(root: Path) -> list[tuple[Path, str]]:
    found: list[tuple[Path, str]] = []

    def _walk(cur: Path) -> None:
        try:
            entries = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            name = entry.name
            if entry.is_dir():
                if name in _SKIP_DIRS or name.endswith(".egg-info"):
                    continue
                _walk(entry)
            elif entry.is_file() and name.endswith(".py"):
                rel = entry.relative_to(root).as_posix()
                found.append((entry, rel))

    _walk(root)
    return found


def _build_snapshot(root: Path) -> _GraphSnapshot:
    t0 = time.monotonic()
    py_files = _iter_py_files(root)
    parsed: list[_RawFileInfo] = []
    for fpath, rel in py_files:
        info = _parse_python_file(fpath, rel)
        if info is not None:
            parsed.append(info)

    nodes: dict[str, CodeNode] = {}
    mod_index: dict[str, str] = {}  # module dotted name -> mod_id
    by_name: dict[str, list[str]] = {}
    by_qual: dict[str, list[str]] = {}
    by_token: dict[str, list[str]] = {}
    symbol_by_mod_and_name: dict[tuple[str, str], str] = {}

    for info in parsed:
        mod_index[info.mod_name] = info.mod_id
        # Also register package-relative suffix keys (e.g. secdogie_citadel.mind.world)
        parts = info.mod_name.split(".")
        for k in range(1, len(parts)):
            suffix = ".".join(parts[k:])
            mod_index.setdefault(suffix, info.mod_id)
        for n in info.nodes:
            nodes[n.node_id] = n
            by_name.setdefault(n.name.lower(), []).append(n.node_id)
            by_qual.setdefault(n.qualname.lower(), []).append(n.node_id)
            if n.kind in _SYMBOL_KINDS:
                symbol_by_mod_and_name[(info.mod_name, n.qualname)] = n.node_id
                symbol_by_mod_and_name.setdefault((info.mod_name, n.name), n.node_id)
                for k in range(1, len(parts)):
                    suffix = ".".join(parts[k:])
                    symbol_by_mod_and_name.setdefault((suffix, n.qualname), n.node_id)
                    symbol_by_mod_and_name.setdefault((suffix, n.name), n.node_id)
                for tok in set(split_identifier_tokens(n.name) + split_identifier_tokens(n.qualname)):
                    by_token.setdefault(tok, []).append(n.node_id)

    edge_set: set[tuple[str, str, str]] = set()
    edges: list[CodeEdge] = []

    def _add_edge(src: str, dst: str, rel: str) -> None:
        if not src or not dst or src == dst:
            return
        key = (src, dst, rel)
        if key in edge_set:
            return
        edge_set.add(key)
        edges.append(CodeEdge(src=src, dst=dst, relation=rel, weight=1.0))

    def _resolve_import_target(target: str) -> str | None:
        if target in mod_index:
            return mod_index[target]
        if "." in target:
            mod_part, sym_part = target.rsplit(".", 1)
            hit = symbol_by_mod_and_name.get((mod_part, sym_part))
            if hit is not None:
                return hit
            if mod_part in mod_index:
                return mod_index[mod_part]
        return None

    for info in parsed:
        alias_map: dict[str, str] = {}
        for alias, target in info.imports:
            resolved = _resolve_import_target(target)
            if resolved is not None:
                _add_edge(info.mod_id, resolved, RELATION_IMPORTS)
                if alias != "*":
                    alias_map[alias] = resolved
            else:
                # Keep deterministic external reference node for imports
                ext_id = f"ext::{target}"
                if ext_id not in nodes:
                    nodes[ext_id] = CodeNode(
                        node_id=ext_id,
                        name=target.rsplit(".", 1)[-1],
                        qualname=target,
                        kind="external",
                    )
                _add_edge(info.mod_id, ext_id, RELATION_IMPORTS)
                if alias != "*":
                    alias_map[alias] = ext_id

        for src, dst in info.raw_defines:
            _add_edge(src, dst, RELATION_DEFINES)

        def _resolve_symbol(
            expr: str,
            class_qual: str = "",
            *,
            _info: _RawFileInfo = info,
            _alias_map: dict[str, str] = alias_map,
        ) -> str | None:
            if not expr:
                return None
            # 1. self.method / cls.method inside current class
            if class_qual and (expr.startswith("self.") or expr.startswith("cls.")):
                attr = expr.split(".", 1)[1]
                hit = _info.local_defs.get(f"{class_qual}.{attr}")
                if hit is not None:
                    return hit
            # 2. Local file definitions (exact qualname or short name)
            if expr in _info.local_defs:
                return _info.local_defs[expr]
            # 3. Direct imported alias or alias.member
            head = expr.split(".", 1)[0]
            if head in _alias_map:
                target_id = _alias_map[head]
                if "." not in expr:
                    return target_id
                rest = expr.split(".", 1)[1]
                tnode = nodes.get(target_id)
                if tnode is not None and tnode.kind == "module":
                    hit = symbol_by_mod_and_name.get((tnode.qualname, rest))
                    if hit is not None:
                        return hit
                return target_id
            # 4. Exact unique symbol match across repository
            short = expr.rsplit(".", 1)[-1].lower()
            cands = [nid for nid in by_name.get(short, ()) if nodes[nid].kind in _SYMBOL_KINDS]
            if len(cands) == 1:
                return cands[0]
            q_cands = [nid for nid in by_qual.get(expr.lower(), ()) if nodes[nid].kind in _SYMBOL_KINDS]
            if q_cands:
                return q_cands[0]
            return None

        for cid, base_expr in info.raw_inherits:
            dst = _resolve_symbol(base_expr)
            if dst is None:
                ext_id = f"ext::{base_expr}"
                if ext_id not in nodes:
                    nodes[ext_id] = CodeNode(
                        node_id=ext_id,
                        name=base_expr.rsplit(".", 1)[-1],
                        qualname=base_expr,
                        kind="external",
                    )
                dst = ext_id
            _add_edge(cid, dst, RELATION_INHERITS)

        for caller_id, class_qual, callee_expr in info.raw_calls:
            dst = _resolve_symbol(callee_expr, class_qual=class_qual)
            if dst is not None:
                _add_edge(caller_id, dst, RELATION_CALLS)

    # Sort edges & adjacency lists deterministically
    edges.sort(key=lambda e: (_RELATION_PRIORITY.get(e.relation, 9), e.src, e.dst))
    out_adj: dict[str, list[CodeEdge]] = {}
    in_adj: dict[str, list[CodeEdge]] = {}
    for e in edges:
        out_adj.setdefault(e.src, []).append(e)
        in_adj.setdefault(e.dst, []).append(e)

    # Build packed 128-byte VSA matrix for all function/class/method nodes
    vsa_ids: list[str] = []
    vsa_rows: list[bytes] = []
    for nid in sorted(nodes):
        n = nodes[nid]
        if n.kind in _SYMBOL_KINDS and len(n.vsa_coord) == PACKED_BYTES:
            vsa_ids.append(nid)
            vsa_rows.append(n.vsa_coord)

    vsa_mat = None
    if np is not None and vsa_rows:
        vsa_mat = np.frombuffer(b"".join(vsa_rows), dtype=np.uint8).reshape(len(vsa_rows), PACKED_BYTES).copy()

    return _GraphSnapshot(
        root=str(root),
        nodes=nodes,
        edges=tuple(edges),
        out_adj=out_adj,
        in_adj=in_adj,
        by_name=by_name,
        by_qual=by_qual,
        by_token=by_token,
        vsa_ids=tuple(vsa_ids),
        vsa_matrix=vsa_mat,
        files_indexed=len(parsed),
        build_ms=(time.monotonic() - t0) * 1000.0,
    )


class CodeGraph:
    """Deterministic AST Code Graph with non-blocking background indexing & ms ego-graph queries."""

    def __init__(self, root: str | Path | None = None, *, async_build: bool = False) -> None:
        self._lock = threading.RLock()
        self._ready_event = threading.Event()
        self._snap = _GraphSnapshot()
        self._building = False
        self._thread: threading.Thread | None = None
        self._error: str = ""
        if root is not None:
            if async_build:
                self.start_background_build(root)
            else:
                self.build(root)

    @property
    def ready(self) -> bool:
        return self._ready_event.is_set()

    @property
    def building(self) -> bool:
        with self._lock:
            return self._building

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._error

    def build(self, root: str | Path) -> dict[str, Any]:
        """Synchronously build the deterministic AST code graph for ``root``."""
        root_p = Path(root).resolve()
        snap = _build_snapshot(root_p)
        with self._lock:
            self._snap = snap
            self._building = False
            self._error = ""
            self._ready_event.set()
        return self.stats()

    def start_background_build(self, root: str | Path) -> threading.Thread:
        """Start background daemon indexing immediately without blocking port startup."""
        root_p = Path(root).resolve()
        with self._lock:
            self._building = True
            self._error = ""
            self._ready_event.clear()

        def _worker() -> None:
            try:
                snap = _build_snapshot(root_p)
                with self._lock:
                    self._snap = snap
                    self._building = False
                    self._error = ""
                    self._ready_event.set()
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._building = False
                    self._error = str(exc)
                    self._ready_event.set()

        t = threading.Thread(target=_worker, daemon=True, name="secdogie-codegraph-ast")
        self._thread = t
        t.start()
        return t

    def wait_ready(self, timeout: float | None = 30.0) -> bool:
        return self._ready_event.wait(timeout=timeout)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            s = self._snap
            rel_counts: dict[str, int] = {}
            for e in s.edges:
                rel_counts[e.relation] = rel_counts.get(e.relation, 0) + 1
            return {
                "root": s.root,
                "ready": self.ready,
                "building": self._building,
                "files_indexed": s.files_indexed,
                "nodes": len(s.nodes),
                "symbols_with_vsa": len(s.vsa_ids),
                "edges": len(s.edges),
                "relations": rel_counts,
                "build_ms": round(s.build_ms, 2),
            }

    def get_node(self, node_id: str) -> CodeNode | None:
        with self._lock:
            return self._snap.nodes.get(node_id)

    def _find_seeds(self, snap: _GraphSnapshot, query: str, max_seeds: int = 3) -> list[str]:
        q = query.strip()
        if not q:
            return []
        # 1. Exact node_id match
        if q in snap.nodes:
            return [q]
        ql = q.lower()
        # 2. Exact qualname match
        if ql in snap.by_qual:
            hits = sorted(snap.by_qual[ql], key=lambda nid: (snap.nodes[nid].kind not in _SYMBOL_KINDS, nid))
            return hits[:max_seeds]
        # 3. Exact symbol name match
        if ql in snap.by_name:
            hits = sorted(snap.by_name[ql], key=lambda nid: (snap.nodes[nid].kind not in _SYMBOL_KINDS, nid))
            return hits[:max_seeds]

        # 4. Token overlap + 128-byte Sememe-VSA Hamming similarity search
        q_tokens = set(split_identifier_tokens(q))
        scores: dict[str, float] = {}
        for tok in q_tokens:
            for nid in snap.by_token.get(tok, ()):
                scores[nid] = scores.get(nid, 0.0) + 0.55

        q_coord = encode_code_vsa(q)
        if snap.vsa_ids:
            if np is not None and _POPCNT_NP is not None and snap.vsa_matrix is not None:
                q_arr = np.frombuffer(q_coord, dtype=np.uint8)
                dists = _POPCNT_NP[np.bitwise_xor(snap.vsa_matrix, q_arr)].sum(axis=1)
                sims = np.maximum(0.0, 1.0 - 2.0 * dists.astype(np.float32) / float(DIM))
                top_idx = np.argsort(-sims)[: max(8, max_seeds * 3)]
                for idx in top_idx:
                    sim = float(sims[int(idx)])
                    if sim > 0.05:
                        nid = snap.vsa_ids[int(idx)]
                        scores[nid] = scores.get(nid, 0.0) + sim
            else:
                for nid in snap.vsa_ids:
                    sim = float(hamming_similarity_bytes(snap.nodes[nid].vsa_coord, q_coord))
                    if sim > 0.05:
                        scores[nid] = scores.get(nid, 0.0) + sim

        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return [nid for nid, _ in ranked[:max_seeds]]

    def query_ego_graph(
        self,
        symbol_or_query: str,
        *,
        hops: int = 2,
        max_nodes: int = 12,
    ) -> EgoGraph:
        """Locate a bounded local call/inheritance/definition subgraph in milliseconds."""
        t0 = time.monotonic()
        with self._lock:
            snap = self._snap

        max_n = max(1, int(max_nodes))
        max_h = max(0, int(hops))
        seeds = self._find_seeds(snap, symbol_or_query, max_seeds=min(3, max_n))
        if not seeds:
            return EgoGraph(
                query=symbol_or_query,
                seeds=(),
                nodes=(),
                edges=(),
                elapsed_ms=(time.monotonic() - t0) * 1000.0,
            )

        visited: dict[str, int] = {}
        queue: deque[tuple[str, int]] = deque()
        for s in seeds:
            if s not in visited and len(visited) < max_n:
                visited[s] = 0
                queue.append((s, 0))

        while queue and len(visited) < max_n:
            cur, depth = queue.popleft()
            if depth >= max_h:
                continue
            neighbors: list[tuple[int, str]] = []
            for e in snap.out_adj.get(cur, ()):
                neighbors.append((_RELATION_PRIORITY.get(e.relation, 9), e.dst))
            for e in snap.in_adj.get(cur, ()):
                neighbors.append((_RELATION_PRIORITY.get(e.relation, 9) + 1, e.src))
            neighbors.sort(key=lambda item: (item[0], snap.nodes[item[1]].kind == "external", item[1]))
            for _, nxt in neighbors:
                if nxt not in visited:
                    visited[nxt] = depth + 1
                    queue.append((nxt, depth + 1))
                    if len(visited) >= max_n:
                        break

        selected_ids = set(visited.keys())
        sub_nodes = tuple(
            snap.nodes[nid]
            for nid in sorted(visited, key=lambda nid: (visited[nid], nid))
            if nid in snap.nodes
        )
        sub_edges = tuple(
            e
            for e in snap.edges
            if e.src in selected_ids and e.dst in selected_ids
        )
        return EgoGraph(
            query=symbol_or_query,
            seeds=tuple(seeds),
            nodes=sub_nodes,
            edges=sub_edges,
            elapsed_ms=(time.monotonic() - t0) * 1000.0,
        )

    def neighbor_weights(self, symbol_or_query: str, *, hops: int = 2, max_nodes: int = 12) -> dict[str, float]:
        """Return ``{symbol_name_lower: association_weight}`` for ACT-R ``WorkingMemory`` spreading."""
        ego = self.query_ego_graph(symbol_or_query, hops=hops, max_nodes=max_nodes)
        if not ego.nodes:
            return {}
        seed_set = set(ego.seeds)
        # Compute shortest hop distance from seeds inside the ego subgraph
        adj: dict[str, set[str]] = {}
        for e in ego.edges:
            adj.setdefault(e.src, set()).add(e.dst)
            adj.setdefault(e.dst, set()).add(e.src)
        dist: dict[str, int] = {s: 0 for s in ego.seeds}
        q: deque[str] = deque(ego.seeds)
        while q:
            u = q.popleft()
            for v in adj.get(u, ()):
                if v not in dist:
                    dist[v] = dist[u] + 1
                    q.append(v)
        weights: dict[str, float] = {}
        for n in ego.nodes:
            d = dist.get(n.node_id, 2)
            w = 1.0 if n.node_id in seed_set else (0.75 if d == 1 else 0.40)
            for key in (n.name.lower(), n.qualname.lower(), n.node_id.lower()):
                if key:
                    weights[key] = max(weights.get(key, 0.0), w)
        return weights


__all__ = [
    "CodeEdge",
    "CodeGraph",
    "CodeNode",
    "EgoGraph",
    "RELATION_CALLS",
    "RELATION_DEFINES",
    "RELATION_IMPORTS",
    "RELATION_INHERITS",
    "encode_code_vsa",
    "split_identifier_tokens",
]
