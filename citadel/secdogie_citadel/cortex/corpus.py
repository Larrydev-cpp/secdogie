"""High-Density Pure-Principle Corpus Admission Gate (``cortex/corpus.py``).

Implements the SecDogie principle-first training corpus gate:

- **Admitted (4 high-density categories ONLY)**:
  1. ``first_principles``: systems invariants, causal laws, security & architecture first principles.
  2. ``formal_math``: formal mathematical axioms, algebraic identities, logic & information theory.
  3. ``code_quadruple``: verified ``(spec, ast_subgraph, code, test_assertions)`` quadruples that
     parse cleanly via stdlib ``ast`` and include concrete executable assertions.
  4. ``dense_aphorism``: high-information-density classical poetry, aphorisms, and distilled maxims.
- **Rejected**:
  Low-information-density conversational filler / chitchat / small talk. Conversational phrasing is
  strictly decoupled into ``dialogue/secdogie_dialogue/microplanner.py`` so the core reasoning
  weights stay 100% pure high-density signal.

Zero regular expressions, zero third-party pretrained weights (passes ``test_no_text.py``).
"""
from __future__ import annotations

import ast
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

CAT_FIRST_PRINCIPLES = "first_principles"
CAT_FORMAL_MATH = "formal_math"
CAT_CODE_QUADRUPLE = "code_quadruple"
CAT_DENSE_APHORISM = "dense_aphorism"

ALLOWED_CATEGORIES = frozenset({
    CAT_FIRST_PRINCIPLES,
    CAT_FORMAL_MATH,
    CAT_CODE_QUADRUPLE,
    CAT_DENSE_APHORISM,
})

_MATH_OPERATORS = (
    "=", "==", "!=", "<=", ">=", "=>", "->", "<->",
    "∀", "∃", "∈", "∉", "⊆", "⊕", "∑", "∏", "→", "↔", "⊢", "≡", "≈", "≤", "≥", "∧", "∨", "¬",
)

_PRINCIPLE_STRUCTURAL_MARKERS = (
    ":", "：", "->", "→", "=>", "if ", "then ", "must ", "never ", "invariant",
    "定理", "原理", "定律", "法则", "边界", "不变性", "因果", "约束", "如果", "必须", "严禁", "恒等",
)


def _content_tokens(text: str) -> list[str]:
    """Extract normalized alphanumeric & CJK tokens without regular expressions."""
    tokens: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            tokens.append("".join(buf).lower())
            buf.clear()

    for ch in text:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            _flush()
            tokens.append(ch)
        elif ch.isalnum() or ch == "_":
            buf.append(ch)
        else:
            _flush()
    _flush()
    return tokens


def information_density(text: str) -> float:
    """Estimate structural information density in ``[0.0, 1.0]`` via type-token ratio and length."""
    toks = _content_tokens(text)
    if not toks:
        return 0.0
    uniq = len(set(toks))
    ttr = uniq / len(toks)
    # Penalize ultra-short 1–3 token utterances (e.g. "hi", "你好", "haha ok")
    length_factor = min(1.0, len(toks) / 8.0)
    # Bonus for multi-character technical/conceptual tokens or CJK ideographs
    avg_info = sum(1.0 if (ord(t[0]) > 127 or len(t) >= 4) else 0.55 for t in toks) / len(toks)
    return round(min(1.0, ttr * length_factor * avg_info * 1.15), 4)


def extract_ast_signature(code: str) -> tuple[bool, tuple[str, ...], str]:
    """Parse Python source with ``ast.parse`` and return ``(ok, ast_node_types, error)``."""
    src = (code or "").strip()
    if not src:
        return False, (), "empty_code"
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return False, (), f"syntax_error:{exc.msg}"
    kinds: list[str] = []
    seen: set[str] = set()
    for node in ast.walk(tree):
        name = type(node).__name__
        if name not in seen and name != "Load" and name != "Store":
            seen.add(name)
            kinds.append(name)
    return True, tuple(kinds[:48]), ""


def _has_executable_assertions(assertions: str) -> tuple[bool, str]:
    src = (assertions or "").strip()
    if not src:
        return False, "missing_test_assertions"
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return False, f"assertion_syntax_error:{exc.msg}"
    has_assert = any(isinstance(n, ast.Assert) for n in ast.walk(tree))
    has_test_fn = any(
        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
        for n in ast.walk(tree)
    )
    if not (has_assert or has_test_fn):
        return False, "no_assert_or_test_function"
    return True, ""


def _looks_like_dialogue_chitchat(text: str) -> bool:
    """Detect multi-turn chat transcripts or low-density small-talk utterances structurally."""
    raw = (text or "").strip()
    if not raw:
        return True
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    # Multi-turn "User: ... / Assistant: ..." transcript format belongs in dialogue, not core weights
    turn_prefixes = ("user:", "assistant:", "human:", "ai:", "用户:", "助手:", "用户：", "助手：")
    turn_hits = sum(1 for ln in lines if ln.lower().startswith(turn_prefixes))
    if turn_hits >= 2:
        return True
    toks = _content_tokens(raw)
    if len(toks) < 4:
        return True
    # High repetition filler (e.g., "ok ok ok haha yeah yeah")
    if len(set(toks)) / len(toks) < 0.42:
        return True
    return False


@dataclass(frozen=True)
class CorpusEntry:
    """One training record presented to the high-density corpus admission gate."""

    category: str
    title: str
    content: str
    spec: str = ""
    assertions: str = ""
    language: str = "en"
    entry_id: str = ""
    ast_nodes: tuple[str, ...] = ()
    density_score: float = 0.0
    verified: bool = False
    tags: tuple[str, ...] = ()

    def stable_id(self) -> str:
        if self.entry_id:
            return self.entry_id
        payload = f"{self.category}|{self.title}|{self.content}|{self.spec}|{self.assertions}"
        return hashlib.blake2b(payload.encode("utf-8"), digest_size=8).hexdigest()

    def to_dict(self) -> dict:
        return {
            "entry_id": self.stable_id(),
            "category": self.category,
            "title": self.title,
            "content": self.content,
            "spec": self.spec,
            "assertions": self.assertions,
            "language": self.language,
            "ast_nodes": list(self.ast_nodes),
            "density_score": self.density_score,
            "verified": self.verified,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict) -> CorpusEntry:
        return cls(
            entry_id=str(data.get("entry_id", "")),
            category=str(data.get("category", "")),
            title=str(data.get("title", "")),
            content=str(data.get("content", "")),
            spec=str(data.get("spec", "")),
            assertions=str(data.get("assertions", "")),
            language=str(data.get("language", "en")),
            ast_nodes=tuple(str(x) for x in data.get("ast_nodes", ())),
            density_score=float(data.get("density_score", 0.0)),
            verified=bool(data.get("verified", False)),
            tags=tuple(str(x) for x in data.get("tags", ())),
        )


@dataclass(frozen=True)
class AdmissionVerdict:
    accepted: bool
    reason: str
    entry: CorpusEntry | None = None


@dataclass
class CorpusGate:
    """Strict 4-category admission gate that keeps core weights pure high-density signal."""

    min_density: float = 0.45
    entries: list[CorpusEntry] = field(default_factory=list)
    rejected_count: int = 0
    _seen_ids: set[str] = field(default_factory=set, repr=False)

    def evaluate(self, entry: CorpusEntry) -> AdmissionVerdict:
        cat = (entry.category or "").strip()
        if cat not in ALLOWED_CATEGORIES:
            return AdmissionVerdict(False, f"disallowed_category:{cat or 'empty'}")

        text = (entry.content or "").strip()
        if not text:
            return AdmissionVerdict(False, "empty_content")

        if cat == CAT_CODE_QUADRUPLE:
            if len((entry.spec or "").strip()) < 6:
                return AdmissionVerdict(False, "missing_code_spec")
            ok_code, ast_nodes, err = extract_ast_signature(text)
            if not ok_code:
                return AdmissionVerdict(False, err)
            if not any(k in ast_nodes for k in ("FunctionDef", "AsyncFunctionDef", "ClassDef")):
                return AdmissionVerdict(False, "code_must_define_callable_or_class")
            ok_assert, a_err = _has_executable_assertions(entry.assertions)
            if not ok_assert:
                return AdmissionVerdict(False, a_err)
            density = max(0.60, information_density(f"{entry.spec} {text} {entry.assertions}"))
            norm = CorpusEntry(
                entry_id=entry.stable_id(),
                category=cat,
                title=entry.title.strip() or "code_quadruple",
                content=text,
                spec=entry.spec.strip(),
                assertions=entry.assertions.strip(),
                language=entry.language or "python",
                ast_nodes=ast_nodes,
                density_score=round(density, 4),
                verified=True,
                tags=entry.tags,
            )
            return AdmissionVerdict(True, "admitted_code_quadruple", norm)

        if _looks_like_dialogue_chitchat(text):
            return AdmissionVerdict(False, "rejected_low_density_or_dialogue_chitchat")

        density = information_density(text)
        if cat == CAT_FORMAL_MATH:
            op_hits = sum(1 for op in _MATH_OPERATORS if op in text)
            if op_hits == 0:
                return AdmissionVerdict(False, "missing_formal_math_operator")
            # Concise symbolic equations legitimately reuse variable symbols (x, W_q, 1);
            # reward multi-operator formal expressions while still rejecting trivial filler.
            eff_density = round(min(1.0, density + 0.08 * min(3, op_hits)), 4)
            if eff_density < self.min_density:
                return AdmissionVerdict(False, f"density_too_low:{eff_density}")
            density = eff_density
        elif cat == CAT_FIRST_PRINCIPLES:
            low = text.lower()
            if not any(m in low for m in _PRINCIPLE_STRUCTURAL_MARKERS):
                return AdmissionVerdict(False, "missing_causal_or_invariant_structure")
            if density < self.min_density:
                return AdmissionVerdict(False, f"density_too_low:{density}")
        elif cat == CAT_DENSE_APHORISM:
            toks = _content_tokens(text)
            if len(toks) > 80:
                return AdmissionVerdict(False, "aphorism_too_verbose")
            if density < max(0.50, self.min_density):
                return AdmissionVerdict(False, f"density_too_low:{density}")

        norm = CorpusEntry(
            entry_id=entry.stable_id(),
            category=cat,
            title=entry.title.strip() or cat,
            content=text,
            spec=entry.spec.strip(),
            assertions=entry.assertions.strip(),
            language=entry.language or "en",
            ast_nodes=entry.ast_nodes,
            density_score=density,
            verified=True,
            tags=entry.tags,
        )
        return AdmissionVerdict(True, f"admitted_{cat}", norm)

    def admit(self, entry: CorpusEntry) -> AdmissionVerdict:
        verdict = self.evaluate(entry)
        if not verdict.accepted or verdict.entry is None:
            self.rejected_count += 1
            return verdict
        eid = verdict.entry.stable_id()
        if eid in self._seen_ids:
            return AdmissionVerdict(False, "duplicate_entry")
        self._seen_ids.add(eid)
        self.entries.append(verdict.entry)
        return verdict

    def admit_many(self, items: Iterable[CorpusEntry]) -> tuple[int, int]:
        admitted = 0
        rejected = 0
        for item in items:
            v = self.admit(item)
            if v.accepted:
                admitted += 1
            else:
                rejected += 1
        return admitted, rejected

    def by_category(self, category: str) -> list[CorpusEntry]:
        return [e for e in self.entries if e.category == category]

    def save_jsonl(self, path: str | Path) -> int:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(e.to_dict(), ensure_ascii=False) for e in self.entries]
        p.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return len(lines)

    @classmethod
    def load_jsonl(cls, path: str | Path, *, min_density: float = 0.45) -> CorpusGate:
        gate = cls(min_density=min_density)
        p = Path(path)
        if not p.exists():
            return gate
        for raw_line in p.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            gate.admit(CorpusEntry.from_dict(json.loads(line)))
        return gate


SEED_HIGH_DENSITY_CORPUS: tuple[CorpusEntry, ...] = (
    CorpusEntry(
        category=CAT_FIRST_PRINCIPLES,
        title="Least Privilege & Fail-Closed Capability Invariant",
        content="Invariant: every mutating system transition must carry an explicit capability grant; missing authority implies deterministic refusal.",
        language="en",
        tags=("security", "capability", "invariant"),
    ),
    CorpusEntry(
        category=CAT_FIRST_PRINCIPLES,
        title="因果守恒与不可逆门控原则",
        content="不变性约束：任何不可逆写入或外部传输操作必须先经过前置状态模拟与人工 Ed25519 签名门控，缺失确认即自动阻断。",
        language="zh",
        tags=("因果", "安全", "Gate2"),
    ),
    CorpusEntry(
        category=CAT_FORMAL_MATH,
        title="BitNet b1.58 Ternary Absmean Quantization",
        content="gamma = (1/(n*m)) * sum(|W_ij|); W_q = clip(round(W / (gamma + eps)), -1, +1) ∈ {-1, 0, +1}; y = sum_{W_q=+1} x - sum_{W_q=-1} x",
        language="en",
        tags=("bitnet", "ternary", "quantization"),
    ),
    CorpusEntry(
        category=CAT_FORMAL_MATH,
        title="ACT-R Power-Law Working Memory Activation",
        content="A_i = B_i + sum_j(W_j * S_ji), where B_i = ln(sum_k t_k^(-d)) with decay d = 0.5 and focus capacity C ∈ [4, 7]",
        language="en",
        tags=("act-r", "memory", "power-law"),
    ),
    CorpusEntry(
        category=CAT_FORMAL_MATH,
        title="Binary VSA Hamming Orthogonality",
        content="For independent binary hypervectors u, v ∈ {0,1}^D (D >= 1024): E[hamming(u, v) / D] = 0.5 and binding u ⊕ v is self-inverse (u ⊕ v ⊕ v = u).",
        language="en",
        tags=("vsa", "hypervector", "hamming"),
    ),
    CorpusEntry(
        category=CAT_CODE_QUADRUPLE,
        title="Pure-Python Binary Search Lower Bound",
        spec="Return the smallest index i in sorted list xs where xs[i] >= target, or len(xs) if all elements are smaller.",
        content=(
            "def lower_bound(xs: list[int], target: int) -> int:\n"
            "    lo, hi = 0, len(xs)\n"
            "    while lo < hi:\n"
            "        mid = (lo + hi) // 2\n"
            "        if xs[mid] < target:\n"
            "            lo = mid + 1\n"
            "        else:\n"
            "            hi = mid\n"
            "    return lo\n"
        ),
        assertions=(
            "assert lower_bound([1, 3, 5, 7], 5) == 2\n"
            "assert lower_bound([1, 3, 5, 7], 4) == 2\n"
            "assert lower_bound([], 10) == 0\n"
        ),
        language="python",
        tags=("algorithm", "binary-search", "invariant"),
    ),
    CorpusEntry(
        category=CAT_CODE_QUADRUPLE,
        title="Deterministic Topological Sort (Kahn)",
        spec="Return a deterministic lexicographical topological order of a DAG or raise ValueError on cycle.",
        content=(
            "def topo_sort(edges: list[tuple[str, str]], nodes: list[str]) -> list[str]:\n"
            "    indeg = {n: 0 for n in nodes}\n"
            "    adj: dict[str, list[str]] = {n: [] for n in nodes}\n"
            "    for u, v in edges:\n"
            "        adj[u].append(v)\n"
            "        indeg[v] += 1\n"
            "    ready = sorted(n for n, d in indeg.items() if d == 0)\n"
            "    order: list[str] = []\n"
            "    while ready:\n"
            "        u = ready.pop(0)\n"
            "        order.append(u)\n"
            "        for v in adj[u]:\n"
            "            indeg[v] -= 1\n"
            "            if indeg[v] == 0:\n"
            "                ready.append(v)\n"
            "                ready.sort()\n"
            "    if len(order) != len(nodes):\n"
            "        raise ValueError('cycle detected')\n"
            "    return order\n"
        ),
        assertions=(
            "assert topo_sort([('a', 'b'), ('b', 'c')], ['c', 'a', 'b']) == ['a', 'b', 'c']\n"
        ),
        language="python",
        tags=("graph", "dag", "deterministic"),
    ),
    CorpusEntry(
        category=CAT_DENSE_APHORISM,
        title="苏轼·定风波（精炼句）",
        content="竹杖芒鞋轻胜马，谁怕？一蓑烟雨任平生。",
        language="zh",
        tags=("poetry", "resilience"),
    ),
    CorpusEntry(
        category=CAT_DENSE_APHORISM,
        title="Occam & Kolmogorov Compression Principle",
        content="Simplicity is maximal predictive power per bit of description length.",
        language="en",
        tags=("information-theory", "aphorism"),
    ),
)


def default_corpus_gate() -> CorpusGate:
    """Create a ``CorpusGate`` pre-populated with verified high-density seed entries."""
    gate = CorpusGate()
    gate.admit_many(SEED_HIGH_DENSITY_CORPUS)
    return gate


__all__ = [
    "ALLOWED_CATEGORIES",
    "AdmissionVerdict",
    "CAT_CODE_QUADRUPLE",
    "CAT_DENSE_APHORISM",
    "CAT_FIRST_PRINCIPLES",
    "CAT_FORMAL_MATH",
    "CorpusEntry",
    "CorpusGate",
    "SEED_HIGH_DENSITY_CORPUS",
    "default_corpus_gate",
    "extract_ast_signature",
    "information_density",
]
