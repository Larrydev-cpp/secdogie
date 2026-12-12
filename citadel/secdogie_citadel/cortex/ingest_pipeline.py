"""Four-Track Headless CLI Data Ingestion & Shard Hygiene Pipeline (PR-5B).

Implements deterministic, zero-regex, zero-pixel ingestion across four isolated tracks:
- ``IngestTrack.VERIFIABLE`` (0): Verifiable reasoning / multi-hop graph / conditional logic /
  code-assertion tasks gated through ``verifier_loop.py`` with HKDF ``VerifierAttestation``
  and difficulty-mix balancing (e.g. ``30:40:30``).
- ``IngestTrack.TRACE`` (1): Local Git history bug-fix mining extracting verified
  ``(state_t_hash, action_ast_diff, err_code, state_t1_hash, verified_pass)`` transitions
  into ``StepJEPAQueue`` and compiling ``CompiledSkillMacro`` candidates.
- ``IngestTrack.TEXTBOOK`` (2): High-density textbook/RFC/API corpora with content-hash
  deduplication, AST/structural truncation rejection, ``strip_pixel_fields()`` sanitization,
  and one-way projection onto the frozen 16K canonical basis into read-only public ``SDMEM001``.
- ``IngestTrack.PRIVATE`` (3): Personal notes & private project context with mandatory
  ``taint_local_private=1``, ``ProofKind.LOCAL_VERIFIED`` HKDF attestation, private ``SDMEM001``
  shard, and CRC-16 verified 30-byte ``HippocampalAnchor`` slab (100% ``DENY_EGRESS``).

Red Lines R1–R6 strictly enforced: zero third-party weights, zero regex, zero pixels,
frozen ``born/`` untouched, zero cloud plaintext.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Any

import numpy as np

from ..mind.abstraction_library import AbstractionLibrary, compile_skill_macros
from ..mind.world import StepJEPAQueue, StepTransition
from .hippocampal_anchor import (
    ANCHOR_SIZE_BYTES,
    MODALITY_CONCEPT,
    MODALITY_EPISODE,
    HippocampalAnchor,
    HippocampalAnchorStore,
    RVQ16KQuantizer,
)
from .memory_layer import (
    MmapMemoryShard,
    StreamingShardWriter,
    sha256_file_streaming,
)
from .provenance import (
    TAINT_LOCAL_PRIVATE,
    TAINT_NONE,
    ProofKind,
    VerifierAttestation,
    canonical_claim_hash,
    has_private_taint,
    load_or_create_persistent_identity,
)
from .ternary_core import _tokenize_coord
from .verifier_loop import verify_ast_hard, verify_command_hard

FROZEN_CANONICAL_BASIS_SHA256 = "c0df66830fe5791b62c423ca5373241c2f3e40d3bf2e234d1e11361a2ec4d9e9"

FORBIDDEN_PIXEL_FIELDS: frozenset[str] = frozenset(
    {
        "pixels",
        "pixel_data",
        "raw_pixels",
        "rgba",
        "rgb",
        "bitmap",
        "image",
        "images",
        "image_bytes",
        "image_b64",
        "base64_image",
        "screenshot",
        "screen_capture",
        "frame",
        "video_frame",
        "framebuffer",
        "canvas",
        "thumbnail",
        "png",
        "jpeg",
        "jpg",
        "webp",
        "bmp",
    }
)

_KNOWN_PY_ERRORS: tuple[str, ...] = (
    "AssertionError",
    "ZeroDivisionError",
    "TypeError",
    "ValueError",
    "KeyError",
    "IndexError",
    "AttributeError",
    "NameError",
    "SyntaxError",
    "ImportError",
    "ModuleNotFoundError",
    "RecursionError",
    "RuntimeError",
    "FileNotFoundError",
    "PermissionError",
    "OverflowError",
)


class IngestTrack(IntEnum):
    """Four isolated ingestion tracks for Headless CLI data pipelines."""

    VERIFIABLE = 0
    TRACE = 1
    TEXTBOOK = 2
    PRIVATE = 3


@dataclass(frozen=True)
class IngestManifest:
    """Deterministic, SHA-256 integrity-stamped manifest produced by every ingest track."""

    track: int
    track_name: str
    input_count: int
    accepted_count: int
    rejected_truncated: int
    rejected_duplicate: int
    rejected_verifier_failed: int
    difficulty_histogram: dict[str, int]
    avg_16k_snr: float
    shard_sha256: str
    hlc_ts: int
    taint_local_private: int = 0
    pixel_fields_stripped: int = 0
    output_paths: dict[str, str] | None = None

    def body_dict(self) -> dict[str, Any]:
        return {
            "track": int(self.track),
            "track_name": str(self.track_name),
            "input_count": int(self.input_count),
            "accepted_count": int(self.accepted_count),
            "rejected_truncated": int(self.rejected_truncated),
            "rejected_duplicate": int(self.rejected_duplicate),
            "rejected_verifier_failed": int(self.rejected_verifier_failed),
            "difficulty_histogram": {
                "easy": int(self.difficulty_histogram.get("easy", 0)),
                "med": int(self.difficulty_histogram.get("med", 0)),
                "hard": int(self.difficulty_histogram.get("hard", 0)),
            },
            "avg_16k_snr": round(float(self.avg_16k_snr), 6),
            "shard_sha256": str(self.shard_sha256),
            "hlc_ts": int(self.hlc_ts),
            "taint_local_private": int(self.taint_local_private),
            "pixel_fields_stripped": int(self.pixel_fields_stripped),
            "output_paths": dict(sorted((self.output_paths or {}).items())),
        }

    def manifest_sha256(self) -> str:
        raw = json.dumps(self.body_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        d = self.body_dict()
        d["manifest_sha256"] = self.manifest_sha256()
        return d

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), sort_keys=True, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return p


@dataclass(frozen=True)
class AuditReport:
    """Quantifiable integrity, SNR, duplicate, truncation, taint, and CRC-16 anchor audit report."""

    shard_path: str
    passed: bool
    shard_sha256: str
    record_count: int
    avg_16k_snr: float
    duplicate_count: int
    duplicate_rate: float
    truncated_count: int
    truncation_rate: float
    private_tainted_records: int
    taint_consistent: bool
    anchor_count: int
    anchor_crc16_valid: bool
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "shard_path": self.shard_path,
            "passed": bool(self.passed),
            "shard_sha256": self.shard_sha256,
            "record_count": int(self.record_count),
            "avg_16k_snr": round(float(self.avg_16k_snr), 6),
            "duplicate_count": int(self.duplicate_count),
            "duplicate_rate": round(float(self.duplicate_rate), 6),
            "truncated_count": int(self.truncated_count),
            "truncation_rate": round(float(self.truncation_rate), 6),
            "private_tainted_records": int(self.private_tainted_records),
            "taint_consistent": bool(self.taint_consistent),
            "anchor_count": int(self.anchor_count),
            "anchor_crc16_valid": bool(self.anchor_crc16_valid),
            "errors": list(self.errors),
        }


def strip_pixel_fields(obj: Any) -> tuple[Any, int]:
    """Recursively remove forbidden pixel/image/screenshot fields (Red Line R3, zero regex)."""
    removed = 0
    if isinstance(obj, Mapping):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k).strip().lower()
            if ks in FORBIDDEN_PIXEL_FIELDS:
                removed += 1
                continue
            sub_v, sub_n = strip_pixel_fields(v)
            removed += sub_n
            cleaned[str(k)] = sub_v
        return cleaned, removed
    if isinstance(obj, list):
        out_list = []
        for item in obj:
            sub_v, sub_n = strip_pixel_fields(item)
            removed += sub_n
            out_list.append(sub_v)
        return out_list, removed
    return obj, 0


def resolve_canonical_basis_path(explicit: str | Path | None = None) -> Path:
    """Locate frozen ``born/canonical_basis_16k.bin`` read-only without mutating ``born/``."""
    if explicit is not None:
        p = Path(explicit)
        if p.is_file():
            return p
        raise FileNotFoundError(f"Canonical basis not found: {p}")
    here = Path(__file__).resolve()
    candidates = (
        here.parents[3] / "born" / "canonical_basis_16k.bin",
        here.parent / "born" / "canonical_basis_16k.bin",
        Path("born/canonical_basis_16k.bin"),
    )
    for c in candidates:
        if c.is_file():
            return c
    raise FileNotFoundError("Could not locate frozen born/canonical_basis_16k.bin")


def _load_frozen_quantizer(basis_path: str | Path | None = None) -> tuple[RVQ16KQuantizer, Path]:
    bp = resolve_canonical_basis_path(basis_path)
    expected = FROZEN_CANONICAL_BASIS_SHA256 if bp.name == "canonical_basis_16k.bin" else ""
    q = RVQ16KQuantizer.from_canonical_basis(bp, expected_sha256=expected)
    return q, bp


def _resolve_identity(identity_or_seed: Any | None, out_dir: Path) -> Any:
    if identity_or_seed is not None:
        return identity_or_seed
    return load_or_create_persistent_identity(out_dir / ".secdogie_node_identity.json")


def _compute_vec_16k_snr(quantizer: RVQ16KQuantizer, vec: np.ndarray) -> float:
    n = float(np.linalg.norm(vec))
    if n < 1e-8:
        return 0.0
    unit = vec / n
    codes = quantizer.encode_vector(unit)
    rec = quantizer.decode_codes(codes)
    return max(0.0, min(1.0, float(np.dot(unit, rec))))


def _normalize_difficulty(raw: Any) -> str:
    s = str(raw or "med").strip().lower()
    if s in ("easy", "e", "1", "low"):
        return "easy"
    if s in ("hard", "h", "3", "high"):
        return "hard"
    return "med"


def parse_difficulty_mix(spec: str) -> tuple[int, int, int]:
    """Parse ``easy:med:hard`` ratio string (e.g. ``'30:40:30'``) without regex."""
    parts = [p.strip() for p in str(spec).split(":")]
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"difficulty_mix must be 'easy:med:hard' non-negative integers, got {spec!r}")
    vals = (int(parts[0]), int(parts[1]), int(parts[2]))
    if sum(vals) <= 0:
        raise ValueError(f"difficulty_mix sum must be > 0, got {spec!r}")
    return vals


def _balance_difficulty_buckets(
    buckets: dict[str, list[dict[str, Any]]],
    mix: tuple[int, int, int],
) -> list[dict[str, Any]]:
    """Select items matching the requested ``(easy, med, hard)`` proportion deterministically."""
    keys = ("easy", "med", "hard")
    g = math.gcd(math.gcd(mix[0], mix[1]), mix[2]) or 1
    reduced = (mix[0] // g, mix[1] // g, mix[2] // g)

    # Check if every non-zero requested bucket has at least one item
    active = [(k, r) for k, r in zip(keys, reduced, strict=True) if r > 0]
    if all(len(buckets[k]) > 0 for k, _ in active):
        # First try exact integer multiple of reduced ratio (e.g. 3:4:3 -> 3,4,3 or 6,8,6)
        mult = min(len(buckets[k]) // r for k, r in active)
        if mult >= 1:
            selected: list[dict[str, Any]] = []
            for k, r in zip(keys, reduced, strict=True):
                selected.extend(buckets[k][: mult * r])
            return selected
        # Small dataset fallback: scale proportionally to largest feasible total
        total_w = float(sum(mix))
        cap = min(len(buckets[k]) / (w / total_w) for k, w in zip(keys, mix, strict=True) if w > 0)
        selected = []
        for k, w in zip(keys, mix, strict=True):
            if w <= 0:
                continue
            take = max(1, min(len(buckets[k]), int(round(cap * (w / total_w)))))
            selected.extend(buckets[k][:take])
        return selected

    # If some requested bucket had 0 verified survivors, return all verified items in bucket order
    out: list[dict[str, Any]] = []
    for k in keys:
        out.extend(buckets[k])
    return out


# ---------------------------------------------------------------------------
# Deterministic Task Verifiers for Track 0 (VERIFIABLE)
# ---------------------------------------------------------------------------


def _verify_graph_task(item: Mapping[str, Any]) -> tuple[bool, str]:
    """Deterministic exact multi-hop BFS verifier for graph reasoning tasks."""
    edges = item.get("edges")
    start = item.get("start")
    target = item.get("target")
    if not isinstance(edges, Sequence) or start is None or target is None:
        return False, "invalid_graph_schema"

    adj: dict[str, list[str]] = {}
    for edge in edges:
        if not isinstance(edge, Sequence) or len(edge) < 2:
            return False, "invalid_edge"
        u, v = str(edge[0]), str(edge[1])
        adj.setdefault(u, []).append(v)
        if item.get("undirected", False):
            adj.setdefault(v, []).append(u)

    start_s, target_s = str(start), str(target)
    q: deque[tuple[str, int]] = deque([(start_s, 0)])
    dist: dict[str, int] = {start_s: 0}
    while q:
        node, d = q.popleft()
        if node == target_s:
            break
        for nxt in adj.get(node, ()):
            if nxt not in dist:
                dist[nxt] = d + 1
                q.append((nxt, d + 1))

    if "claimed_path" in item:
        path = item["claimed_path"]
        if not isinstance(path, Sequence) or not path:
            return False, "empty_claimed_path"
        p_strs = [str(x) for x in path]
        if p_strs[0] != start_s or p_strs[-1] != target_s:
            return False, "path_endpoints_mismatch"
        for a, b in zip(p_strs, p_strs[1:], strict=False):
            if b not in adj.get(a, ()):
                return False, f"missing_edge:{a}->{b}"
        if item.get("require_shortest", True):
            if target_s not in dist or (len(p_strs) - 1) != dist[target_s]:
                return False, "path_not_shortest"
        return True, "ok"

    if "claimed_distance" in item:
        want = item["claimed_distance"]
        actual = dist.get(target_s, -1)
        return (int(want) == int(actual), "ok" if int(want) == int(actual) else f"dist_mismatch:{want}!={actual}")

    if "claimed_reachable" in item:
        actual_reach = target_s in dist
        return (bool(item["claimed_reachable"]) == actual_reach, "ok" if bool(item["claimed_reachable"]) == actual_reach else "reach_mismatch")

    return False, "missing_graph_claim"


def _verify_logic_task(item: Mapping[str, Any]) -> tuple[bool, str]:
    """Deterministic Horn-clause forward-chaining verifier for conditional logic tasks."""
    facts_raw = item.get("facts")
    rules_raw = item.get("rules")
    query = item.get("query")
    if not isinstance(facts_raw, Sequence) or not isinstance(rules_raw, Sequence) or query is None or "claimed_answer" not in item:
        return False, "invalid_logic_schema"

    known: set[str] = {str(f).strip() for f in facts_raw if str(f).strip()}
    parsed_rules: list[tuple[tuple[str, ...], str]] = []
    for r in rules_raw:
        if not isinstance(r, Mapping):
            return False, "invalid_rule"
        prem = r.get("if")
        conc = r.get("then")
        if not isinstance(prem, Sequence) or conc is None:
            return False, "invalid_rule_fields"
        parsed_rules.append((tuple(str(p).strip() for p in prem if str(p).strip()), str(conc).strip()))

    changed = True
    iters = 0
    while changed and iters < 256:
        changed = False
        iters += 1
        for prem, conc in parsed_rules:
            if conc and conc not in known and all(p in known for p in prem):
                known.add(conc)
                changed = True

    actual = str(query).strip() in known
    claimed = bool(item["claimed_answer"])
    return (actual == claimed, "ok" if actual == claimed else f"logic_mismatch:{claimed}!={actual}")


def _read_jsonl_records(input_path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if input_path.is_dir():
        files = sorted(p for p in input_path.rglob("*") if p.is_file() and p.suffix.lower() in (".jsonl", ".txt", ".md", ".py"))
    else:
        files = [input_path]

    for fp in files:
        if fp.suffix.lower() == ".jsonl":
            for idx, line in enumerate(fp.read_text(encoding="utf-8").splitlines()):
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        records.append(obj)
                    else:
                        records.append({"id": f"{fp.stem}_{idx}", "text": str(obj)})
                except json.JSONDecodeError:
                    records.append({"id": f"{fp.stem}_{idx}", "text": s, "_raw_invalid_json": True})
        else:
            content = fp.read_text(encoding="utf-8")
            records.append(
                {
                    "id": fp.stem,
                    "source": fp.name,
                    "kind": "code" if fp.suffix.lower() == ".py" else "doc",
                    "text": content,
                }
            )
    return records


# ---------------------------------------------------------------------------
# Track 0: VERIFIABLE
# ---------------------------------------------------------------------------


def ingest_verifiable(
    input_path: str | Path,
    out_dir: str | Path,
    *,
    difficulty_mix: str = "30:40:30",
    identity_or_seed: Any | None = None,
    hlc_ts: int | None = None,
) -> IngestManifest:
    """Track 0: Deterministic verifier-gated reasoning/logic/code ingestion with difficulty mix."""
    inp = Path(input_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ident = _resolve_identity(identity_or_seed, out)
    mix = parse_difficulty_mix(difficulty_mix)
    raw_items = _read_jsonl_records(inp)

    buckets: dict[str, list[dict[str, Any]]] = {"easy": [], "med": [], "hard": []}
    rejected_failed = 0
    pixel_stripped_total = 0

    for idx, raw in enumerate(raw_items):
        item, stripped = strip_pixel_fields(raw)
        pixel_stripped_total += stripped
        if not isinstance(item, dict) or item.get("_raw_invalid_json"):
            rejected_failed += 1
            continue

        kind = str(item.get("kind", "")).strip().lower()
        diff = _normalize_difficulty(item.get("difficulty"))
        att: VerifierAttestation | None = None
        verified_ok = False
        action_summary = ""

        if kind == "code" or ("code" in item and "assertions" in item):
            code = str(item.get("code", ""))
            assertions = item.get("assertions") or ()
            if isinstance(assertions, list) and assertions:
                res, att = verify_ast_hard(
                    code,
                    [str(a) for a in assertions],
                    identity_or_seed=ident,
                    require_assertions=True,
                )
                verified_ok = bool(res.passed and att is not None)
                action_summary = f"ast_verified:{len(assertions)}"
        elif kind == "graph" or "edges" in item:
            ok, _reason = _verify_graph_task(item)
            if ok:
                ch = canonical_claim_hash({"kind": "graph", "item": item})
                att = VerifierAttestation.issue(
                    claim_hash=ch,
                    proof_kind=ProofKind.LOCAL_DETERMINISTIC,
                    identity_or_seed=ident,
                    taint_flags=TAINT_NONE,
                    taint_local_private=0,
                    verifier_id="verify_graph_bfs",
                )
                verified_ok = True
                action_summary = "graph_bfs_verified"
        elif kind == "logic" or "rules" in item:
            ok, _reason = _verify_logic_task(item)
            if ok:
                ch = canonical_claim_hash({"kind": "logic", "item": item})
                att = VerifierAttestation.issue(
                    claim_hash=ch,
                    proof_kind=ProofKind.LOCAL_DETERMINISTIC,
                    identity_or_seed=ident,
                    taint_flags=TAINT_NONE,
                    taint_local_private=0,
                    verifier_id="verify_logic_horn",
                )
                verified_ok = True
                action_summary = "logic_horn_verified"
        elif kind == "command" or "cmd" in item:
            cmd = item.get("cmd")
            if isinstance(cmd, list) and cmd:
                res, att = verify_command_hard([str(c) for c in cmd], identity_or_seed=ident)
                verified_ok = bool(res.passed and att is not None)
                action_summary = "command_verified"

        if not verified_ok or att is None:
            rejected_failed += 1
            continue

        rec = dict(item)
        rec["id"] = str(item.get("id") or f"ver_{idx}")
        rec["difficulty"] = diff
        rec["verified_pass"] = True
        rec["action_summary"] = action_summary
        rec["attestation"] = att.to_dict()
        buckets[diff].append(rec)

    selected = _balance_difficulty_buckets(buckets, mix)
    hist = {"easy": 0, "med": 0, "hard": 0}
    step_queue = StepJEPAQueue()

    samples_path = out / "verified_samples.jsonl"
    with samples_path.open("w", encoding="utf-8") as fh:
        for rec in selected:
            diff = rec["difficulty"]
            hist[diff] += 1
            fh.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
            s_t = canonical_claim_hash({"id": rec["id"], "difficulty": diff, "phase": "before"})
            s_t1 = canonical_claim_hash({"id": rec["id"], "att": rec["attestation"]["claim_hash"], "phase": "after"})
            step_queue.enqueue(
                StepTransition(
                    state_t_hash=s_t,
                    action_ast_diff=str(rec.get("action_summary", "verified")),
                    err_code="NONE",
                    state_t1_hash=s_t1,
                    verified_pass=True,
                    source_id=str(rec["id"]),
                    ops=(f"diff:{diff}", str(rec.get("action_summary", "verified"))),
                )
            )

    steps_path = out / "step_jepa_transitions.jsonl"
    step_queue.save_jsonl(steps_path)
    out_sha = sha256_file_streaming(samples_path)

    manifest = IngestManifest(
        track=int(IngestTrack.VERIFIABLE),
        track_name=IngestTrack.VERIFIABLE.name,
        input_count=len(raw_items),
        accepted_count=len(selected),
        rejected_truncated=0,
        rejected_duplicate=0,
        rejected_verifier_failed=rejected_failed,
        difficulty_histogram=hist,
        avg_16k_snr=1.0 if selected else 0.0,
        shard_sha256=out_sha,
        hlc_ts=int(time.time() * 1000) if hlc_ts is None else int(hlc_ts),
        taint_local_private=0,
        pixel_fields_stripped=pixel_stripped_total,
        output_paths={
            "verified_samples": str(samples_path),
            "step_jepa_transitions": str(steps_path),
        },
    )
    manifest.save(out / "ingest_manifest.json")
    return manifest


# ---------------------------------------------------------------------------
# Track 1: TRACE (Local Git Bug-Fix Mining)
# ---------------------------------------------------------------------------


def _extract_error_code(output: str, returncode: int) -> str:
    """Deterministically extract a Python error code from test output without regex."""
    for name in _KNOWN_PY_ERRORS:
        if name in output:
            return name
    return f"EXIT_{int(returncode)}"


def _git_run(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *list(args)],
        text=True,
        capture_output=True,
        check=False,
    )


def _materialize_commit(repo: Path, commit_sha: str, dest: Path) -> dict[str, bytes]:
    """Checkout all tracked files of ``commit_sha`` into ``dest`` without mutating ``repo``."""
    ls = _git_run(repo, ["ls-tree", "-r", "--name-only", commit_sha])
    files: dict[str, bytes] = {}
    if ls.returncode != 0:
        return files
    for rel in ls.stdout.splitlines():
        rel_s = rel.strip()
        if not rel_s or ".." in Path(rel_s).parts or Path(rel_s).is_absolute():
            continue
        blob = subprocess.run(
            ["git", "-C", str(repo), "show", f"{commit_sha}:{rel_s}"],
            capture_output=True,
            check=False,
        )
        if blob.returncode != 0:
            continue
        target = dest / rel_s
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob.stdout)
        files[rel_s] = blob.stdout
    return files


def _ast_structural_diff(before_src: str, after_src: str) -> str:
    """Compute a deterministic AST-level summary of changed definitions (zero regex)."""
    try:
        t_before = ast.parse(before_src)
        t_after = ast.parse(after_src)
    except SyntaxError:
        return f"raw_diff:len({len(before_src)}->{len(after_src)})"

    def _by_name(tree: ast.Module) -> dict[str, str]:
        out: dict[str, str] = {}
        for idx, node in enumerate(tree.body):
            name = getattr(node, "name", f"stmt_{idx}")
            out[str(name)] = ast.dump(node, include_attributes=False)
        return out

    b_map = _by_name(t_before)
    a_map = _by_name(t_after)
    changed: list[str] = []
    for k in sorted(set(b_map.keys()) | set(a_map.keys())):
        if b_map.get(k) != a_map.get(k):
            changed.append(f"{k}:{a_map.get(k, '<deleted>')[:180]}")
    return "; ".join(changed) if changed else "ast_no_top_level_change"


def ingest_trace_git(
    repo_path: str | Path,
    out_dir: str | Path,
    *,
    from_git_fixes: bool = True,
    test_cmd: Sequence[str] | None = None,
    identity_or_seed: Any | None = None,
    hlc_ts: int | None = None,
) -> IngestManifest:
    """Track 1: Scan local Git history for deterministic failing->passing bug-fix commit pairs."""
    if not from_git_fixes:
        raise ValueError("trace track currently requires from_git_fixes=True")
    repo = Path(repo_path).resolve()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ident = _resolve_identity(identity_or_seed, out)

    log_proc = _git_run(repo, ["log", "--reverse", "--format=%H"])
    if log_proc.returncode != 0:
        raise ValueError(f"git log failed on {repo}: {log_proc.stderr.strip()}")
    commits = [line.strip() for line in log_proc.stdout.splitlines() if line.strip()]

    cmd = (
        [str(c) for c in test_cmd]
        if test_cmd
        else [sys.executable, "-m", "pytest", "-q", "--tb=short", "--no-header", "-p", "no:cacheprovider", "-o", "addopts="]
    )

    queue = StepJEPAQueue()
    library = AbstractionLibrary(node_id="trace-miner")
    pairs_scanned = 0
    rejected_failed = 0

    for parent_sha, child_sha in zip(commits, commits[1:], strict=False):
        pairs_scanned += 1
        diff_proc = _git_run(repo, ["diff", "--name-only", parent_sha, child_sha])
        changed_py = [
            f.strip()
            for f in diff_proc.stdout.splitlines()
            if f.strip().endswith(".py")
        ]
        if not changed_py:
            continue

        with tempfile.TemporaryDirectory(prefix="sd_git_trace_") as tmp:
            p_dir = Path(tmp) / "parent"
            c_dir = Path(tmp) / "child"
            p_files = _materialize_commit(repo, parent_sha, p_dir)
            c_files = _materialize_commit(repo, child_sha, c_dir)

            res_parent, _ = verify_command_hard(cmd, cwd=p_dir, timeout_s=10.0)
            res_child, att_child = verify_command_hard(cmd, cwd=c_dir, timeout_s=10.0, identity_or_seed=ident)

            if (not res_parent.passed) and res_child.passed and att_child is not None:
                p_hash_in = {f: p_files.get(f, b"").decode("utf-8", errors="replace") for f in sorted(changed_py)}
                c_hash_in = {f: c_files.get(f, b"").decode("utf-8", errors="replace") for f in sorted(changed_py)}
                state_t_hash = canonical_claim_hash(p_hash_in)
                state_t1_hash = canonical_claim_hash(c_hash_in)
                ast_diffs = [
                    f"{f}::{_ast_structural_diff(p_hash_in[f], c_hash_in[f])}"
                    for f in sorted(changed_py)
                ]
                action_ast_diff = " | ".join(ast_diffs)
                err_code = _extract_error_code(
                    f"{res_parent.stdout}\n{res_parent.stderr}",
                    returncode=res_parent.residuals[0].witness.get("returncode", 1) if res_parent.residuals else 1,
                )
                tr = StepTransition(
                    state_t_hash=state_t_hash,
                    action_ast_diff=action_ast_diff,
                    err_code=err_code,
                    state_t1_hash=state_t1_hash,
                    verified_pass=True,
                    source_id=f"{parent_sha[:8]}..{child_sha[:8]}",
                    ops=(f"err:{err_code}", "patch_ast", "verify_pass"),
                )
                queue.enqueue(tr)
            elif not res_child.passed:
                rejected_failed += 1

    compiled_macros = compile_skill_macros(library, transitions=list(queue.transitions()), min_support=1)

    steps_path = out / "step_jepa_transitions.jsonl"
    queue.save_jsonl(steps_path)
    lib_path = out / "abstraction_library.json"
    library.save(lib_path)
    macros_path = out / "compiled_macros.json"
    macros_path.write_text(
        json.dumps([m.to_dict() for m in compiled_macros], sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    manifest = IngestManifest(
        track=int(IngestTrack.TRACE),
        track_name=IngestTrack.TRACE.name,
        input_count=pairs_scanned,
        accepted_count=len(queue),
        rejected_truncated=0,
        rejected_duplicate=0,
        rejected_verifier_failed=rejected_failed,
        difficulty_histogram={"easy": 0, "med": len(queue), "hard": 0},
        avg_16k_snr=1.0 if len(queue) > 0 else 0.0,
        shard_sha256=sha256_file_streaming(steps_path),
        hlc_ts=int(time.time() * 1000) if hlc_ts is None else int(hlc_ts),
        taint_local_private=0,
        output_paths={
            "step_jepa_transitions": str(steps_path),
            "abstraction_library": str(lib_path),
            "compiled_macros": str(macros_path),
        },
    )
    manifest.save(out / "ingest_manifest.json")
    return manifest


# ---------------------------------------------------------------------------
# Structural Completeness / Truncation Check (Zero Regex — Red Line R2)
# ---------------------------------------------------------------------------


def is_truncated_or_incomplete(text: str, *, kind: str = "doc") -> tuple[bool, str]:
    """Deterministic structural completeness check (AST + bracket/fence balance, zero regex)."""
    s = (text or "").strip()
    if len(s) < 24:
        return True, "too_short"

    lower = s.lower()
    for marker in ("...", "…", "[truncated]", "<truncated>", "<!-- truncated"):
        if lower.endswith(marker):
            return True, f"trailing_truncation_marker:{marker}"

    # Unclosed fenced markdown code blocks
    if s.count("```") % 2 != 0:
        return True, "unclosed_code_fence"

    # Python AST structural check for code documents
    looks_python = kind == "code" or s.startswith(("def ", "class ", "import ", "from "))
    if looks_python:
        try:
            ast.parse(s)
        except SyntaxError:
            return True, "python_ast_incomplete"
        return False, "ok"

    # JSON fragment structural check
    if s.startswith("{") or s.startswith("["):
        try:
            json.loads(s)
        except json.JSONDecodeError:
            return True, "json_incomplete"
        return False, "ok"

    # Balanced bracket/brace/paren check outside quotes
    pairs = {"(": ")", "[": "]", "{": "}"}
    closing = set(pairs.values())
    stack: list[str] = []
    in_quote: str | None = None
    escaped = False
    for ch in s:
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_quote is not None:
            escaped = True
            continue
        if in_quote is not None:
            if ch == in_quote:
                in_quote = None
            continue
        if ch == '"':
            in_quote = ch
            continue
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in closing:
            if not stack or stack[-1] != ch:
                return True, "unbalanced_brackets"
            stack.pop()
    if in_quote is not None:
        return True, "unclosed_double_quote"
    if stack:
        return True, "unclosed_brackets"

    return False, "ok"


def _canonical_content_hash(text: str) -> str:
    toks = _tokenize_coord(text)
    canonical = " ".join(toks) if toks else text.strip().lower()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Track 2: TEXTBOOK (Read-Only Public SDMEM001 over Frozen 16K Basis)
# ---------------------------------------------------------------------------


def ingest_textbook(
    input_path: str | Path,
    out_dir: str | Path,
    *,
    dedup: bool = True,
    drop_truncated: bool = True,
    basis_path: str | Path | None = None,
    hlc_ts: int | None = None,
) -> IngestManifest:
    """Track 2: Dedup + truncation hygiene + pixel strip + frozen 16K projection -> public SDMEM001."""
    inp = Path(input_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    quantizer, _bp = _load_frozen_quantizer(basis_path)
    raw_items = _read_jsonl_records(inp)

    seen_hashes: set[str] = set()
    rejected_truncated = 0
    rejected_duplicate = 0
    pixel_stripped_total = 0
    snrs: list[float] = []

    shard_path = out / "textbook_public.sdmem"
    writer = StreamingShardWriter(
        shard_path,
        num_subkeys=64,
        key_dim=quantizer.proj_dim,
        value_dim=quantizer.proj_dim,
    )

    accepted = 0
    try:
        for idx, raw in enumerate(raw_items):
            item, stripped = strip_pixel_fields(raw)
            pixel_stripped_total += stripped
            if not isinstance(item, dict) or item.get("_raw_invalid_json"):
                rejected_truncated += 1
                continue
            text = str(item.get("text") or item.get("content") or "").strip()
            kind = str(item.get("kind") or "doc").strip().lower()

            if drop_truncated:
                trunc, _why = is_truncated_or_incomplete(text, kind=kind)
                if trunc:
                    rejected_truncated += 1
                    continue

            c_hash = _canonical_content_hash(text)
            if dedup and c_hash in seen_hashes:
                rejected_duplicate += 1
                continue
            seen_hashes.add(c_hash)

            vec = quantizer.project_text_16k(text)
            snr = _compute_vec_16k_snr(quantizer, vec)
            snrs.append(snr)

            concept_id = str(item.get("id") or f"tb_{idx}_{c_hash[:8]}")
            writer.write_record(
                concept_id=concept_id,
                key_vec=vec,
                value_vec=vec,
                salience=1.0,
                flags=TAINT_NONE,
                metadata={
                    "track": "textbook",
                    "taint_local_private": 0,
                    "taint_flags": TAINT_NONE,
                    "content_sha256": c_hash,
                    "snr_16k": round(snr, 6),
                    "basis_sha256": quantizer.basis_sha256,
                    "char_len": len(text),
                },
            )
            accepted += 1
        entry = writer.finalize()
    except Exception:
        writer.abort()
        raise

    avg_snr = float(sum(snrs) / len(snrs)) if snrs else 0.0
    manifest = IngestManifest(
        track=int(IngestTrack.TEXTBOOK),
        track_name=IngestTrack.TEXTBOOK.name,
        input_count=len(raw_items),
        accepted_count=accepted,
        rejected_truncated=rejected_truncated,
        rejected_duplicate=rejected_duplicate,
        rejected_verifier_failed=0,
        difficulty_histogram={"easy": 0, "med": accepted, "hard": 0},
        avg_16k_snr=avg_snr,
        shard_sha256=entry.sha256,
        hlc_ts=int(time.time() * 1000) if hlc_ts is None else int(hlc_ts),
        taint_local_private=0,
        pixel_fields_stripped=pixel_stripped_total,
        output_paths={"shard": str(shard_path)},
    )
    manifest.save(out / "ingest_manifest.json")
    return manifest


# ---------------------------------------------------------------------------
# Track 3: PRIVATE (Mandatory taint_local_private=1 + 30B Anchor Slab)
# ---------------------------------------------------------------------------


def ingest_private(
    input_path: str | Path,
    out_dir: str | Path,
    *,
    taint_local_private: bool = True,
    identity_or_seed: Any | None = None,
    basis_path: str | Path | None = None,
    hlc_ts: int | None = None,
) -> IngestManifest:
    """Track 3: Private local-only ingest with forced ``taint_local_private=1`` and 30B anchors."""
    if not taint_local_private:
        raise ValueError("Refusing private track ingest without --taint-local-private (Red Line R5)")

    inp = Path(input_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ident = _resolve_identity(identity_or_seed, out)
    quantizer, _bp = _load_frozen_quantizer(basis_path)
    raw_items = _read_jsonl_records(inp)

    shard_path = out / "private_local.sdmem"
    anchors_path = out / "private_anchors_30b.bin"
    anchor_store = HippocampalAnchorStore(quantizer=quantizer)

    writer = StreamingShardWriter(
        shard_path,
        num_subkeys=64,
        key_dim=quantizer.proj_dim,
        value_dim=quantizer.proj_dim,
    )

    accepted = 0
    rejected_truncated = 0
    pixel_stripped_total = 0
    snrs: list[float] = []
    now_ms = int(time.time() * 1000) if hlc_ts is None else int(hlc_ts)

    try:
        for idx, raw in enumerate(raw_items):
            item, stripped = strip_pixel_fields(raw)
            pixel_stripped_total += stripped
            if not isinstance(item, dict) or item.get("_raw_invalid_json"):
                rejected_truncated += 1
                continue
            text = str(item.get("text") or item.get("content") or "").strip()
            if not text:
                rejected_truncated += 1
                continue

            c_hash = _canonical_content_hash(text)
            vec = quantizer.project_text_16k(text)
            snr = _compute_vec_16k_snr(quantizer, vec)
            snrs.append(snr)

            att = VerifierAttestation.issue(
                claim_hash=c_hash,
                proof_kind=ProofKind.LOCAL_VERIFIED,
                identity_or_seed=ident,
                taint_flags=TAINT_LOCAL_PRIVATE,
                taint_local_private=1,
                hlc_ts=now_ms + idx,
                verifier_id="ingest_private_local",
            )
            _slot, anchor = anchor_store.remember_text(
                text,
                modality=MODALITY_CONCEPT if item.get("kind") == "concept" else MODALITY_EPISODE,
                confidence=14,
                consolidation=1,
                hlc_tick=(now_ms // 1000) & 0xFFFFFFFF,
                logical_counter=idx & 0xFF,
            )

            concept_id = str(item.get("id") or f"priv_{idx}_{c_hash[:8]}")
            writer.write_record(
                concept_id=concept_id,
                key_vec=vec,
                value_vec=vec,
                salience=1.0,
                flags=TAINT_LOCAL_PRIVATE,
                metadata={
                    "track": "private",
                    "taint_local_private": 1,
                    "taint_flags": TAINT_LOCAL_PRIVATE,
                    "content_sha256": c_hash,
                    "anchor_digest": anchor.digest_hex(),
                    "attestation": att.to_dict(),
                    "snr_16k": round(snr, 6),
                    "basis_sha256": quantizer.basis_sha256,
                },
            )
            accepted += 1
        entry = writer.finalize()
    except Exception:
        writer.abort()
        raise

    anchor_store.save_slab(anchors_path)

    avg_snr = float(sum(snrs) / len(snrs)) if snrs else 0.0
    manifest = IngestManifest(
        track=int(IngestTrack.PRIVATE),
        track_name=IngestTrack.PRIVATE.name,
        input_count=len(raw_items),
        accepted_count=accepted,
        rejected_truncated=rejected_truncated,
        rejected_duplicate=0,
        rejected_verifier_failed=0,
        difficulty_histogram={"easy": 0, "med": accepted, "hard": 0},
        avg_16k_snr=avg_snr,
        shard_sha256=entry.sha256,
        hlc_ts=now_ms,
        taint_local_private=1,
        pixel_fields_stripped=pixel_stripped_total,
        output_paths={
            "shard": str(shard_path),
            "anchors_30b": str(anchors_path),
        },
    )
    manifest.save(out / "ingest_manifest.json")
    return manifest


# ---------------------------------------------------------------------------
# Shard Auditor (`secdogie audit --shard ...`)
# ---------------------------------------------------------------------------


def audit_shard(
    shard_path: str | Path,
    *,
    anchor_slab_path: str | Path | None = None,
    basis_path: str | Path | None = None,
    expect_private_taint: bool | None = None,
    min_snr: float = 0.5,
) -> AuditReport:
    """Audit an ``SDMEM001`` shard for SHA-256, 16K SNR, dedup/truncation, taint & 30B CRC-16."""
    sp = Path(shard_path)
    if not sp.is_file():
        return AuditReport(
            shard_path=str(sp),
            passed=False,
            shard_sha256="",
            record_count=0,
            avg_16k_snr=0.0,
            duplicate_count=0,
            duplicate_rate=0.0,
            truncated_count=0,
            truncation_rate=0.0,
            private_tainted_records=0,
            taint_consistent=False,
            anchor_count=0,
            anchor_crc16_valid=False,
            errors=(f"shard not found: {sp}",),
        )

    sha = sha256_file_streaming(sp)
    quantizer, _bp = _load_frozen_quantizer(basis_path)
    errors: list[str] = []

    seen_hashes: set[str] = set()
    dup_count = 0
    trunc_count = 0
    private_count = 0
    taint_consistent = True
    snrs: list[float] = []

    shard = MmapMemoryShard(sp)
    try:
        n_recs = shard.record_count
        for i in range(n_recs):
            k_vec, _v_vec, flags, info = shard.read_row_vectors(i)
            meta = dict(info.get("metadata") or {})
            snrs.append(_compute_vec_16k_snr(quantizer, k_vec))

            c_hash = str(meta.get("content_sha256") or info.get("concept_id") or "")
            if c_hash:
                if c_hash in seen_hashes:
                    dup_count += 1
                else:
                    seen_hashes.add(c_hash)

            if "char_len" in meta and int(meta["char_len"]) < 24:
                trunc_count += 1

            flag_priv = bool(flags & TAINT_LOCAL_PRIVATE)
            meta_priv = has_private_taint(meta)
            if flag_priv != meta_priv:
                taint_consistent = False
                errors.append(f"row[{i}] taint mismatch: flags_priv={flag_priv} vs meta_priv={meta_priv}")
            if flag_priv or meta_priv:
                private_count += 1
    finally:
        shard.close()

    avg_snr = float(sum(snrs) / len(snrs)) if snrs else 0.0
    dup_rate = (dup_count / float(n_recs)) if n_recs > 0 else 0.0
    trunc_rate = (trunc_count / float(n_recs)) if n_recs > 0 else 0.0

    if n_recs > 0 and avg_snr < float(min_snr):
        errors.append(f"avg_16k_snr {avg_snr:.4f} below threshold {min_snr:.4f}")

    if expect_private_taint is True and (n_recs == 0 or private_count != n_recs):
        errors.append(f"expected all {n_recs} records private-tainted, got {private_count}")
    elif expect_private_taint is False and private_count > 0:
        errors.append(f"unexpected private taint in public shard: {private_count} records")

    # Verify 30B HippocampalAnchor CRC-16 slab if provided or present alongside private shard
    eff_anchor_path = Path(anchor_slab_path) if anchor_slab_path is not None else (sp.parent / "private_anchors_30b.bin")
    anchor_count = 0
    anchor_crc16_valid = True
    if eff_anchor_path.is_file():
        raw_slab = eff_anchor_path.read_bytes()
        if len(raw_slab) % ANCHOR_SIZE_BYTES != 0:
            anchor_crc16_valid = False
            errors.append(f"anchor slab size {len(raw_slab)} not a multiple of {ANCHOR_SIZE_BYTES}")
        else:
            anchor_count = len(raw_slab) // ANCHOR_SIZE_BYTES
            for idx in range(anchor_count):
                off = idx * ANCHOR_SIZE_BYTES
                try:
                    HippocampalAnchor.from_bytes(raw_slab[off : off + ANCHOR_SIZE_BYTES])
                except ValueError as exc:
                    anchor_crc16_valid = False
                    errors.append(f"anchor[{idx}] CRC-16 invalid: {exc}")
                    break
    elif anchor_slab_path is not None:
        anchor_crc16_valid = False
        errors.append(f"anchor slab not found: {eff_anchor_path}")

    passed = (len(errors) == 0) and taint_consistent and anchor_crc16_valid
    return AuditReport(
        shard_path=str(sp),
        passed=passed,
        shard_sha256=sha,
        record_count=n_recs,
        avg_16k_snr=avg_snr,
        duplicate_count=dup_count,
        duplicate_rate=dup_rate,
        truncated_count=trunc_count,
        truncation_rate=trunc_rate,
        private_tainted_records=private_count,
        taint_consistent=taint_consistent,
        anchor_count=anchor_count,
        anchor_crc16_valid=anchor_crc16_valid,
        errors=tuple(errors),
    )


__all__ = [
    "FORBIDDEN_PIXEL_FIELDS",
    "FROZEN_CANONICAL_BASIS_SHA256",
    "AuditReport",
    "IngestManifest",
    "IngestTrack",
    "audit_shard",
    "ingest_private",
    "ingest_textbook",
    "ingest_trace_git",
    "ingest_verifiable",
    "is_truncated_or_incomplete",
    "parse_difficulty_mix",
    "resolve_canonical_basis_path",
    "strip_pixel_fields",
]
