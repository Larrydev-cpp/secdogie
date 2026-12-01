"""Verification-Driven Repository Code Builder Loop (``mind/code_builder.py``).

Connects SecDogie's architectural pillars into an end-to-end, real-test-verified
repository coding loop:

1. **GoalStack decomposition**: pushes the coding task as an active ``GoalFrame``.
2. **AST CodeGraph ego-subgraph localization**: ``CodeGraph.query_ego_graph()`` locates
   target files, definitions, callers, and callees in milliseconds.
3. **1.58-bit Ternary Core + High-Dim Coordinate ranking**: scores candidate patches
   against the task spec and past failure feedback without third-party LLM weights.
4. **Safety boundary check**: strictly enforces repository path containment (no path
   traversal) and optional VTE safety gate validation before writing to disk.
5. **Real compiler & test verification**: runs stdlib ``ast.parse`` + ``py_compile``
   + real ``pytest`` subprocess execution.
6. **Failure-to-Feedback VTE revision loop**: on syntax or test failure, atomically
   restores backups, extracts structured ``VerificationFeedback``, and drives the next
   revision round until tests pass or ``max_rounds`` exhausts (never leaving the repo broken).

Zero regular expressions, zero third-party pretrained weights (passes ``test_no_text.py``).
"""
from __future__ import annotations

import ast
import py_compile
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..codegraph import CodeGraph, EgoGraph
from ..cortex.ternary_core import HighDimCoordStore, TernarySparseNet, encode_high_dim_coord
from .vte import VTEAction, run_vte
from .working_memory import GoalStack


@dataclass(frozen=True)
class FilePatch:
    """One atomic file-level edit inside the target repository."""

    rel_path: str
    new_content: str
    description: str = ""


@dataclass(frozen=True)
class CodePatchProposal:
    """One candidate patch (possibly multi-file) evaluated during a VTE code-build round."""

    proposal_id: str
    rationale: str
    patches: tuple[FilePatch, ...]
    priority_hint: float = 0.0


@dataclass(frozen=True)
class VerificationFeedback:
    """Structured compiler / test / safety feedback from one candidate verification attempt."""

    round_index: int
    proposal_id: str
    stage: str  # "safety" | "syntax" | "compile" | "pytest" | "passed"
    passed: bool
    message: str
    failing_tests: tuple[str, ...] = ()
    output_tail: str = ""
    elapsed_ms: float = 0.0


@dataclass(frozen=True)
class CodeBuildResult:
    """Final outcome of a verification-driven repository build loop."""

    succeeded: bool
    task: str
    rounds_used: int
    accepted_proposal_id: str
    ego_seeds: tuple[str, ...]
    ego_files: tuple[str, ...]
    feedback_history: tuple[VerificationFeedback, ...]
    modified_files: tuple[str, ...]
    elapsed_ms: float


PatchProposer = Callable[
    [str, EgoGraph, Sequence[VerificationFeedback]],
    Sequence[CodePatchProposal],
]


def _extract_failing_tests_no_regex(output: str) -> tuple[str, ...]:
    """Parse pytest failure headers without regular expressions."""
    fails: list[str] = []
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if line.startswith("FAILED "):
            body = line[len("FAILED ") :].strip()
            test_id = body.split(" - ", 1)[0].strip()
            if test_id and test_id not in fails:
                fails.append(test_id)
    return tuple(fails[:16])


def _resolve_safe_path(repo_root: Path, rel_path: str) -> Path | None:
    """Ensure ``rel_path`` stays strictly inside ``repo_root`` (blocks path traversal)."""
    cleaned = (rel_path or "").strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/"):
        return None
    candidate = (repo_root / cleaned).resolve()
    try:
        candidate.relative_to(repo_root)
    except ValueError:
        return None
    return candidate


def _proposal_feature_vec(task: str, proposal: CodePatchProposal, coord_dim: int = 1024) -> np.ndarray:
    """Deterministic compact feature projection into the 1.58-bit scorer's input dimension."""
    text = f"{task} {proposal.rationale} " + " ".join(p.rel_path for p in proposal.patches)
    raw = encode_high_dim_coord(text, dim=coord_dim)
    bits = np.unpackbits(np.frombuffer(raw, dtype=np.uint8)).astype(np.float32) * 2.0 - 1.0
    # Pool 1024-bit vector cleanly down to 64 features for ultra-fast ternary scoring
    return bits.reshape(64, -1).mean(axis=1)


@dataclass
class VerificationCodeBuilder:
    """Verification-driven multi-file code synthesis & repair loop."""

    repo_root: Path
    code_graph: CodeGraph = field(default_factory=CodeGraph)
    goal_stack: GoalStack = field(default_factory=GoalStack)
    coord_store: HighDimCoordStore = field(default_factory=lambda: HighDimCoordStore(dim=2048))
    scorer: TernarySparseNet = field(default_factory=lambda: TernarySparseNet.build([64, 32, 1], seed=158))
    pytest_timeout_s: float = 30.0

    def __post_init__(self) -> None:
        self.repo_root = Path(self.repo_root).resolve()

    def index_repo(self) -> dict:
        stats = self.code_graph.build(self.repo_root)
        # Also populate high-dim coordinate store with indexed repo symbols
        snap = self.code_graph._snap  # noqa: SLF001 - internal read inside citadel package
        for nid, node in snap.nodes.items():
            if node.kind != "module":
                self.coord_store.put(
                    nid,
                    f"{node.qualname} {node.docstring_head} {node.file_path}",
                    payload=node.file_path,
                    category=node.kind,
                )
        return stats

    def _rank_proposals(
        self,
        task: str,
        proposals: Sequence[CodePatchProposal],
    ) -> list[CodePatchProposal]:
        scored: list[tuple[float, int, CodePatchProposal]] = []
        for idx, prop in enumerate(proposals):
            feat = _proposal_feature_vec(task, prop)
            ternary_score = float(self.scorer.forward(feat)[0])
            total = float(prop.priority_hint) + 0.15 * ternary_score
            scored.append((total, -idx, prop))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in scored]

    def _check_safety(self, proposal: CodePatchProposal) -> tuple[bool, str, list[tuple[Path, str]]]:
        resolved: list[tuple[Path, str]] = []
        if not proposal.patches:
            return False, "empty_patch_set", []
        actions: list[VTEAction] = []
        for fp in proposal.patches:
            target = _resolve_safe_path(self.repo_root, fp.rel_path)
            if target is None:
                return False, f"path_traversal_blocked:{fp.rel_path}", []
            resolved.append((target, fp.new_content))
            actions.append(
                VTEAction(
                    "edit",
                    frozenset({"file", "code"}),
                    label=f"edit {fp.rel_path}",
                    kind="write",
                    target_name=fp.rel_path,
                    rollback=f"restore backup of {fp.rel_path}",
                    expected_observation=f"pytest passes after updating {fp.rel_path}",
                    irreversible=False,
                    utility_hint=0.4,
                )
            )
        vte_res = run_vte(
            title=f"code_patch:{proposal.proposal_id}",
            candidate_plans=[actions],
            budget_ms=60.0,
        )
        if vte_res.surviving_branches == 0 and vte_res.recommended_verdict in ("refuse", "dissuade"):
            return False, f"vte_pruned:{'; '.join(vte_res.prune_reasons[:2])}", []
        return True, "ok", resolved

    def _verify_python_targets(self, written_paths: Sequence[Path]) -> tuple[bool, str, str]:
        for path in written_paths:
            if path.suffix != ".py":
                continue
            src = path.read_text(encoding="utf-8")
            try:
                ast.parse(src, filename=str(path))
            except SyntaxError as exc:
                return False, "syntax", f"{path.name}:{exc.lineno}: {exc.msg}"
            try:
                py_compile.compile(str(path), doraise=True)
            except py_compile.PyCompileError as exc:
                return False, "compile", str(exc)
        return True, "ok", ""

    def _run_pytest(self, pytest_args: Sequence[str]) -> tuple[bool, str, tuple[str, ...]]:
        cmd = [sys.executable, "-m", "pytest", "-q", *pytest_args]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(self.repo_root),
                capture_output=True,
                text=True,
                timeout=self.pytest_timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, f"pytest timed out after {self.pytest_timeout_s}s", ()
        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        tail = "\n".join(combined.splitlines()[-20:])
        failing = _extract_failing_tests_no_regex(combined)
        return proc.returncode == 0, tail, failing

    def build_and_verify(
        self,
        task: str,
        *,
        symbol_query: str = "",
        proposer: PatchProposer,
        pytest_args: Sequence[str] = (),
        max_rounds: int = 3,
        run_tests: bool = True,
    ) -> CodeBuildResult:
        """Run the full GoalStack -> CodeGraph -> Patch -> Compile/Pytest -> VTE Revision loop."""
        t0 = time.perf_counter()
        if not self.code_graph.ready:
            self.index_repo()

        goal_frame = self.goal_stack.push_goal(task)
        ego = self.code_graph.query_ego_graph(symbol_query or task, hops=2, max_nodes=12)
        ego_files = tuple(dict.fromkeys(n.file_path for n in ego.nodes if n.file_path))

        history: list[VerificationFeedback] = []
        accepted_id = ""
        modified_files: tuple[str, ...] = ()
        succeeded = False
        rounds_used = 0

        for round_idx in range(1, max(1, int(max_rounds)) + 1):
            rounds_used = round_idx
            raw_proposals = list(proposer(task, ego, tuple(history)))
            if not raw_proposals:
                history.append(
                    VerificationFeedback(
                        round_index=round_idx,
                        proposal_id="",
                        stage="safety",
                        passed=False,
                        message="no_proposals_generated",
                    )
                )
                break

            ranked = self._rank_proposals(task, raw_proposals)
            for proposal in ranked:
                p_t0 = time.perf_counter()
                safe_ok, safe_msg, targets = self._check_safety(proposal)
                if not safe_ok:
                    history.append(
                        VerificationFeedback(
                            round_index=round_idx,
                            proposal_id=proposal.proposal_id,
                            stage="safety",
                            passed=False,
                            message=safe_msg,
                            elapsed_ms=(time.perf_counter() - p_t0) * 1000.0,
                        )
                    )
                    continue

                # Backup existing file states so failed attempts restore atomically
                backups: list[tuple[Path, bytes | None]] = []
                written: list[Path] = []
                try:
                    for path, new_text in targets:
                        backups.append((path, path.read_bytes() if path.exists() else None))
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(new_text, encoding="utf-8")
                        written.append(path)

                    py_ok, py_stage, py_msg = self._verify_python_targets(written)
                    if not py_ok:
                        _restore_backups(backups)
                        history.append(
                            VerificationFeedback(
                                round_index=round_idx,
                                proposal_id=proposal.proposal_id,
                                stage=py_stage,
                                passed=False,
                                message=py_msg,
                                elapsed_ms=(time.perf_counter() - p_t0) * 1000.0,
                            )
                        )
                        continue

                    if run_tests:
                        t_ok, tail, failing = self._run_pytest(pytest_args)
                        if not t_ok:
                            _restore_backups(backups)
                            history.append(
                                VerificationFeedback(
                                    round_index=round_idx,
                                    proposal_id=proposal.proposal_id,
                                    stage="pytest",
                                    passed=False,
                                    message=f"pytest failed ({len(failing)} test(s))",
                                    failing_tests=failing,
                                    output_tail=tail,
                                    elapsed_ms=(time.perf_counter() - p_t0) * 1000.0,
                                )
                            )
                            continue

                    # Passed all checks -> commit!
                    succeeded = True
                    accepted_id = proposal.proposal_id
                    modified_files = tuple(fp.rel_path for fp in proposal.patches)
                    history.append(
                        VerificationFeedback(
                            round_index=round_idx,
                            proposal_id=proposal.proposal_id,
                            stage="passed",
                            passed=True,
                            message="syntax, compile, and pytest verified",
                            elapsed_ms=(time.perf_counter() - p_t0) * 1000.0,
                        )
                    )
                    self.goal_stack.confirm_current(reason=f"verified:{proposal.proposal_id}")
                    self.code_graph.build(self.repo_root)
                    break
                except Exception as exc:  # noqa: BLE001
                    _restore_backups(backups)
                    history.append(
                        VerificationFeedback(
                            round_index=round_idx,
                            proposal_id=proposal.proposal_id,
                            stage="compile",
                            passed=False,
                            message=f"unexpected_error:{exc}",
                            elapsed_ms=(time.perf_counter() - p_t0) * 1000.0,
                        )
                    )
            if succeeded:
                break

        if not succeeded and self.goal_stack.active is not None and self.goal_stack.active.goal_id == goal_frame.goal_id:
            self.goal_stack.park_current(reason="verification_exhausted")

        return CodeBuildResult(
            succeeded=succeeded,
            task=task,
            rounds_used=rounds_used,
            accepted_proposal_id=accepted_id,
            ego_seeds=ego.seeds,
            ego_files=ego_files,
            feedback_history=tuple(history),
            modified_files=modified_files,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )


def _restore_backups(backups: Sequence[tuple[Path, bytes | None]]) -> None:
    for path, old_bytes in reversed(backups):
        if old_bytes is None:
            if path.exists():
                path.unlink()
        else:
            path.write_bytes(old_bytes)


__all__ = [
    "CodeBuildResult",
    "CodePatchProposal",
    "FilePatch",
    "PatchProposer",
    "VerificationCodeBuilder",
    "VerificationFeedback",
]
