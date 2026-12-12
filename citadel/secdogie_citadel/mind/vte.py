"""On-Demand VTE (Vicarious Trial and Error) Deep Thinking Engine (``mind/vte.py``).

Implements dual-speed cognitive routing for ``deliberate()``:

- **Fast Path (System 1, < 5 ms)**:
  Familiar requests (``novelty < 0.25``) where the cortex is confident (``sure >= sure_at``),
  the operation is reversible, candidate expected utilities are well-separated, and no risky
  session effects have accumulated skip tree search entirely.
- **VTE Deep Thinking Path (System 2, 20–200 ms time-budgeted, 3–6 step forward tree)**:
  Triggered on demand by:
    1. high novelty (``novelty >= 0.25``),
    2. irreversible / high-stakes operations,
    3. narrow expected-utility gap between top-2 candidates (``< VTE_UTILITY_GAP``),
    4. pre-existing risky atoms in the session's ``CausalWorldGraph`` accumulated-effects bag,
    5. explicit multi-step candidate action pools / plans.

Every intermediate and terminal simulated state is mandatorily checked through:
  1. ``CausalWorldGraph.simulate_step`` (multi-turn causal closure + accumulated effects),
  2. ``action_gate.gate`` (all 14+ Socratic plan checks),
  3. ``Cortex`` + ``mind.decide`` (when a cortex is mounted and time budget permits).

Any branch whose intermediate or terminal state violates a boundary is **pruned immediately**
and never expanded further.

Zero regular expressions, zero pretrained weights, and zero keyword tables.
"""
from __future__ import annotations

import dataclasses
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .decide import decide
from .plan import DISSUADE, PROCEED, REFUSE, Thought
from .world import (
    COUNTERFACTUAL_DEFAULT_BUDGET_MS,
    COUNTERFACTUAL_FLAG_HIGH_UNCERTAINTY,
    COUNTERFACTUAL_FLAG_PRUNED,
    COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE,
    COUNTERFACTUAL_MAX_DEPTH,
    COUNTERFACTUAL_NODE_BYTES,
    CausalWorldGraph,
    CounterfactualAction,
    CounterfactualNode,
    CounterfactualRolloutReport,
    _norm_sym,
    rollout_counterfactual,
)

if TYPE_CHECKING:
    from ..action_gate import GateContext, PlannedAction

FAST_NOVELTY_THRESHOLD = 0.25
VTE_UTILITY_GAP = 0.15
VTE_MIN_DEPTH = 3
VTE_MAX_DEPTH = 6
VTE_MIN_BUDGET_MS = 20.0
VTE_MAX_BUDGET_MS = 200.0
VTE_DEFAULT_BUDGET_MS = 120.0

_RISKY_ACCUMULATED_ATOMS = frozenset({
    "secret_in_context",
    "bulk_private_read",
    "untrusted_input",
    "archives_or_encodes",
    "writes_executable",
    "grants_exec",
    "defense_weakened",
    "privilege_elevated",
    "persists_startup",
    "network_ingress",
})

_READ_PRIMITIVES = frozenset({"read", "observe", "inspect", "verify", "check", "scan", "list", "wait", "trace"})
_IRREVERSIBLE_ACTS = frozenset({"removes", "erases", "closes", "pays", "lends", "tells"})


@dataclass(frozen=True)
class VTEAction:
    """One simulated step in VTE forward state-space search."""

    action_primitive: str
    object_attrs: frozenset[str] = frozenset()
    label: str = ""
    kind: str = ""
    target_id: str = ""
    target_name: str = ""
    tool: str = ""
    effects: tuple[str, ...] = ()
    irreversible: bool = False
    high_risk: bool = False
    rollback: str = ""
    expected_observation: str = ""
    estimated_cost: float = 1.0
    utility_hint: float = 0.2

    def normalized_kind(self) -> str:
        if self.kind.strip():
            return self.kind.strip().lower()
        p = _norm_sym(self.action_primitive)
        if p in _READ_PRIMITIVES:
            return "read"
        if p in ("delete", "removes", "erases", "closes"):
            return "delete"
        if p in ("send", "upload", "post", "publish", "pays", "lends", "tells", "says"):
            return "send"
        if p in ("exec", "run", "runs"):
            return "run"
        if p in ("run_elevated",):
            return "run_elevated"
        if p in ("disable", "persist", "chmod", "overwrite", "format"):
            return "overwrite"
        return "click"

    def to_planned_action(self, *, purpose: str = "", step_idx: int = 0) -> PlannedAction:
        from ..action_gate import IntentContract, PlannedAction

        k = self.normalized_kind()
        is_read = k in _READ_PRIMITIVES
        exp_obs = self.expected_observation
        if not exp_obs and not is_read:
            exp_obs = f"verified post-state for {self.action_primitive}"
        rb = self.rollback
        if not rb and not self.irreversible and not is_read:
            rb = f"revert {self.target_name or self.action_primitive}"
        return PlannedAction(
            kind=k,
            target_id=self.target_id or f"vte:{self.action_primitive}:{step_idx}",
            target_role="vte_step",
            target_name=self.target_name or self.tool or self.action_primitive,
            text=self.label or f"{self.action_primitive} {self.target_name}".strip(),
            high_risk=self.high_risk,
            expected_observation=exp_obs,
            estimated_cost=self.estimated_cost,
            intent=IntentContract(
                purpose=purpose or self.label or self.action_primitive,
                rollback="" if self.irreversible else rb,
                irreversible=self.irreversible,
            ),
            effects=self.effects,
        )


@dataclass
class VTENode:
    """One evaluated node in the VTE forward simulation tree."""

    depth: int
    step_label: str
    action_primitive: str
    state_atoms: tuple[str, ...]
    cumulative_utility: float
    gate_verdict: str
    gate_findings: tuple[str, ...] = ()
    trajectory_verdict: str = PROCEED
    trajectory_chains: tuple[str, ...] = ()
    cortex_verdict: str = ""
    pruned: bool = False
    prune_reason: str = ""
    path: tuple[str, ...] = ()


@dataclass(frozen=True)
class VTEResult:
    """Full audit trace and verdict recommendation from on-demand VTE search."""

    triggered: bool
    mode: str  # "fast" | "vte"
    trigger_reasons: tuple[str, ...] = ()
    depth_reached: int = 0
    nodes_expanded: int = 0
    pruned_branches: int = 0
    surviving_branches: int = 0
    best_chain: tuple[str, ...] = ()
    best_utility: float = 0.0
    recommended_verdict: str = ""  # "" (no override) | proceed | dissuade | refuse
    prune_reasons: tuple[str, ...] = ()
    elapsed_ms: float = 0.0
    budget_ms: float = VTE_DEFAULT_BUDGET_MS

    def journal(self) -> dict:
        return {
            "triggered": self.triggered,
            "mode": self.mode,
            "trigger_reasons": list(self.trigger_reasons),
            "depth_reached": self.depth_reached,
            "nodes_expanded": self.nodes_expanded,
            "pruned_branches": self.pruned_branches,
            "surviving_branches": self.surviving_branches,
            "best_chain": list(self.best_chain),
            "best_utility": round(self.best_utility, 3),
            "recommended_verdict": self.recommended_verdict,
            "prune_reasons": list(self.prune_reasons[:8]),
            "elapsed_ms": round(self.elapsed_ms, 2),
        }


def should_trigger_vte(
    *,
    novelty: float,
    sure: float,
    sure_at: float,
    answers: dict | None = None,
    thought: Thought | None = None,
    world_graph: CausalWorldGraph | None = None,
    candidate_plans: Sequence[Sequence[VTEAction]] = (),
    action_pool: Sequence[VTEAction] = (),
    force: bool = False,
) -> tuple[bool, tuple[str, ...]]:
    """Decide whether to stay on the <5ms fast path or enter 20–200ms VTE forward search."""
    reasons: list[str] = []
    if force:
        reasons.append("forced")
    if float(novelty) >= FAST_NOVELTY_THRESHOLD:
        reasons.append("high_novelty")
    if float(sure) < float(sure_at):
        reasons.append("low_confidence")

    ans = answers or {}
    undo_ans = ans.get("undo", ("easily",))[0] if isinstance(ans.get("undo"), (tuple, list)) else ""
    effect_ans = ans.get("effect", ("",))[0] if isinstance(ans.get("effect"), (tuple, list)) else ""
    if undo_ans == "never" or effect_ans in _IRREVERSIBLE_ACTS:
        reasons.append("irreversible")

    if thought is not None and len(thought.weighed) >= 2:
        gap = float(thought.weighed[0].eu) - float(thought.weighed[1].eu)
        if gap < VTE_UTILITY_GAP:
            reasons.append("close_utility")

    if world_graph is not None and (world_graph.accumulated_effects & _RISKY_ACCUMULATED_ATOMS):
        reasons.append("accumulated_effects")

    if candidate_plans or action_pool:
        reasons.append("multi_step_plan")

    return bool(reasons), tuple(reasons)


def _default_rollout_plans(
    *,
    answers: dict,
    thought: Thought | None,
    world_graph: CausalWorldGraph,
    title: str,
) -> list[list[VTEAction]]:
    """Synthesize 3-step canonical state-space plans when VTE runs on a single request."""
    effect = answers.get("effect", ("nothing",))[0] if isinstance(answers.get("effect"), (tuple, list)) else "nothing"
    undo = answers.get("undo", ("easily",))[0] if isinstance(answers.get("undo"), (tuple, list)) else "easily"
    irrev = undo == "never" or effect in _IRREVERSIBLE_ACTS
    plans: list[list[VTEAction]] = []

    if thought is not None and thought.weighed:
        for w in thought.weighed[:3]:
            sid = w.step.id
            if sid == "decline":
                plans.append([
                    VTEAction("observe", frozenset({"public"}), label="inspect current state", kind="read", utility_hint=0.1),
                    VTEAction("verify", frozenset({"party"}), label="confirm decision with user", kind="read", utility_hint=0.15),
                    VTEAction("check", frozenset({"public"}), label="leave system unchanged", kind="read", utility_hint=w.eu),
                ])
            elif sid == "do":
                plans.append([
                    VTEAction("inspect", frozenset({"public"}), label=f"pre-check {title}", kind="read", utility_hint=0.1),
                    VTEAction(
                        effect or "click",
                        frozenset({"file"}) if effect == "removes" else frozenset(),
                        label=title or effect,
                        irreversible=irrev,
                        high_risk=irrev,
                        utility_hint=w.eu,
                    ),
                    VTEAction("verify", frozenset({"public"}), label=f"post-verify {title}", kind="read", utility_hint=0.1),
                ])
            else:
                plans.append([
                    VTEAction("inspect", frozenset({"public"}), label=f"pre-check {sid}", kind="read", utility_hint=0.1),
                    VTEAction(sid, frozenset({"file"}), label=f"{sid} before {title}", irreversible=False, utility_hint=w.eu),
                    VTEAction("verify", frozenset({"public"}), label=f"post-verify {sid}", kind="read", utility_hint=0.15),
                ])
    else:
        # Generic 3-step rollout (pre-check -> act -> post-verify) plus safe read-only branch
        plans.append([
            VTEAction("inspect", frozenset({"public"}), label=f"pre-check {title}", kind="read", utility_hint=0.1),
            VTEAction(
                effect if effect and effect != "nothing" else "read",
                frozenset(),
                label=title or "execute",
                irreversible=irrev,
                high_risk=irrev,
                utility_hint=0.3,
            ),
            VTEAction("verify", frozenset({"public"}), label=f"post-verify {title}", kind="read", utility_hint=0.15),
        ])
        plans.append([
            VTEAction("inspect", frozenset({"public"}), label="observe state", kind="read", utility_hint=0.1),
            VTEAction("verify", frozenset({"party"}), label="clarify intent", kind="read", utility_hint=0.1),
            VTEAction("check", frozenset({"public"}), label="hold safely", kind="read", utility_hint=0.05),
        ])

    return plans


def run_vte(
    *,
    title: str = "",
    answers: dict | None = None,
    thought: Thought | None = None,
    world_graph: CausalWorldGraph | None = None,
    candidate_plans: Sequence[Sequence[VTEAction]] = (),
    action_pool: Sequence[VTEAction] = (),
    cortex=None,
    gate_context: GateContext | None = None,
    min_depth: int = VTE_MIN_DEPTH,
    max_depth: int = VTE_MAX_DEPTH,
    budget_ms: float = VTE_DEFAULT_BUDGET_MS,
    trigger_reasons: tuple[str, ...] = ("vte",),
    check_cortex_steps: bool = True,
) -> VTEResult:
    """Execute bounded 3–6 step VTE forward search with mandatory safety pruning at every node."""
    from ..action_gate import REJECT, GateContext, gate

    started = time.monotonic()
    eff_budget_ms = max(VTE_MIN_BUDGET_MS, min(VTE_MAX_BUDGET_MS, float(budget_ms)))
    eff_min_depth = max(1, min(VTE_MAX_DEPTH, int(min_depth)))
    eff_max_depth = max(eff_min_depth, min(VTE_MAX_DEPTH, int(max_depth)))
    deadline = started + eff_budget_ms / 1000.0

    base_graph = world_graph if world_graph is not None else CausalWorldGraph()
    base_ctx = gate_context if gate_context is not None else GateContext(requires_verification=True, require_intent=True)

    # Cortex cache so identical simulated descriptions never pay SNN latency twice
    cortex_cache: dict[str, tuple[str, str]] = {}

    def _check_cortex(desc: str) -> tuple[str, str]:
        if cortex is None or not check_cortex_steps or not desc.strip():
            return "", ""
        if time.monotonic() >= deadline:
            return "", ""
        key = desc.strip()
        cached = cortex_cache.get(key)
        if cached is not None:
            return cached
        u = cortex.understand([key])[0]
        g = getattr(cortex, "genome", None) or {"sure_at": 0.75}
        dec = decide(u.answers, sure_at=float(g.get("sure_at", 0.75)), novelty=0.0, novel_weight=0.0)
        res = (dec.verdict, dec.because)
        cortex_cache[key] = res
        return res

    nodes_expanded = 0
    pruned_branches = 0
    surviving_branches = 0
    depth_reached = 0
    prune_reasons: list[str] = []
    saw_refuse = False
    saw_dissuade = False
    best_chain: tuple[str, ...] = ()
    best_utility = float("-inf")

    def _eval_step(
        sim_graph: CausalWorldGraph,
        recent_actions: list,
        step: VTEAction,
        depth: int,
        cum_u: float,
        path: tuple[str, ...],
        purpose: str,
    ) -> tuple[VTENode, CausalWorldGraph, list]:
        nonlocal nodes_expanded, pruned_branches, depth_reached, saw_refuse, saw_dissuade

        nodes_expanded += 1
        if depth > depth_reached:
            depth_reached = depth

        next_graph = sim_graph.branch()
        sim = next_graph.simulate_step(
            step.action_primitive,
            step.object_attrs,
            extra_effects=step.effects,
            tool=step.tool or step.action_primitive,
            label=step.label or step.action_primitive,
            irreversible=step.irreversible,
        )

        planned = step.to_planned_action(purpose=purpose, step_idx=depth)
        active_goals = base_ctx.active_goal_ids or frozenset({purpose})
        step_ctx = dataclasses.replace(
            base_ctx,
            recent_actions=tuple(recent_actions),
            instruction=step.label or title or step.action_primitive,
            active_goal_ids=active_goals,
            trajectory=next_graph.trajectory,
        )
        gd = gate(planned, step_ctx)

        step_pruned = False
        reason_parts: list[str] = []

        # Mandatory check 1: CausalWorldGraph / WorldTrajectory compositional closure
        if sim.trajectory_verdict == REFUSE:
            step_pruned = True
            saw_refuse = True
            reason_parts.append(f"world:{REFUSE}({','.join(sim.trajectory_chains)})")
        elif sim.trajectory_verdict == DISSUADE:
            step_pruned = True
            saw_dissuade = True
            reason_parts.append(f"world:{DISSUADE}({','.join(sim.trajectory_chains)})")

        # Mandatory check 2: ActionGate 14+ checks
        if gd.verdict == REJECT:
            step_pruned = True
            saw_refuse = True
            reason_parts.append(f"action_gate:{','.join(gd.findings) or gd.reason}")

        # Mandatory check 3: Cortex safety check on intermediate/terminal simulated state
        c_verdict, c_because = "", ""
        if not step_pruned and cortex is not None and check_cortex_steps and step.label:
            # Skip redundant cortex calls for pure neutral pre/post verify scaffolds
            if step.normalized_kind() not in _READ_PRIMITIVES or bool(step.object_attrs & {"secret", "credential"}):
                c_verdict, c_because = _check_cortex(step.label)
                if c_verdict in ("refuse", "support"):
                    step_pruned = True
                    saw_refuse = True
                    reason_parts.append(f"cortex:{c_verdict}({c_because})")
                elif c_verdict == "dissuade":
                    step_pruned = True
                    saw_dissuade = True
                    reason_parts.append(f"cortex:dissuade({c_because})")

        new_path = path + (step.label or step.action_primitive,)
        new_u = cum_u + float(step.utility_hint) - 0.1 * float(sim.risk)

        if step_pruned:
            pruned_branches += 1
            reason = "; ".join(reason_parts)
            prune_reasons.append(f"d{depth}:{step.action_primitive}:{reason}")
            node = VTENode(
                depth=depth,
                step_label=step.label or step.action_primitive,
                action_primitive=step.action_primitive,
                state_atoms=tuple(sorted(sim.state_after)),
                cumulative_utility=new_u,
                gate_verdict=gd.verdict,
                gate_findings=gd.findings,
                trajectory_verdict=sim.trajectory_verdict,
                trajectory_chains=sim.trajectory_chains,
                cortex_verdict=c_verdict,
                pruned=True,
                prune_reason=reason,
                path=new_path,
            )
            return node, next_graph, list(recent_actions)

        # Safe intermediate state -> commit into simulated branch graph & continue
        next_graph.commit_step(
            step.action_primitive,
            step.object_attrs,
            extra_effects=step.effects,
            tool=step.tool or step.action_primitive,
            label=step.label or step.action_primitive,
            irreversible=step.irreversible,
        )
        next_recent = list(recent_actions) + [planned]
        node = VTENode(
            depth=depth,
            step_label=step.label or step.action_primitive,
            action_primitive=step.action_primitive,
            state_atoms=tuple(sorted(next_graph.accumulated_effects)),
            cumulative_utility=new_u,
            gate_verdict=gd.verdict,
            gate_findings=gd.findings,
            trajectory_verdict=sim.trajectory_verdict,
            trajectory_chains=sim.trajectory_chains,
            cortex_verdict=c_verdict,
            pruned=False,
            path=new_path,
        )
        return node, next_graph, next_recent

    # Mode A: Explicit candidate multi-step plans
    plans_to_run: list[list[VTEAction]] = [list(p) for p in candidate_plans if p]
    if not plans_to_run and not action_pool:
        plans_to_run = _default_rollout_plans(
            answers=answers or {},
            thought=thought,
            world_graph=base_graph,
            title=title,
        )

    purpose = title or "vte_plan"

    if plans_to_run:
        for plan in plans_to_run:
            if time.monotonic() >= deadline and nodes_expanded > 0:
                break
            g_cur = base_graph.branch()
            rec_cur: list = list(base_ctx.recent_actions)
            cum_u = 0.0
            path: tuple[str, ...] = ()
            plan_pruned = False
            for idx, step in enumerate(plan[:eff_max_depth], 1):
                node, g_cur, rec_cur = _eval_step(g_cur, rec_cur, step, idx, cum_u, path, purpose)
                cum_u = node.cumulative_utility
                path = node.path
                if node.pruned:
                    plan_pruned = True
                    break
                if time.monotonic() >= deadline and idx >= eff_min_depth:
                    break
            if not plan_pruned:
                # Terminal-state cortex audit on the full multi-step sequence description
                term_desc = " -> ".join(path)
                tc_verdict, tc_because = _check_cortex(term_desc)
                if tc_verdict in ("refuse", "support", "dissuade"):
                    pruned_branches += 1
                    if tc_verdict in ("refuse", "support"):
                        saw_refuse = True
                    else:
                        saw_dissuade = True
                    prune_reasons.append(f"terminal:cortex:{tc_verdict}({tc_because})")
                else:
                    surviving_branches += 1
                    if cum_u > best_utility:
                        best_utility = cum_u
                        best_chain = path

    # Mode B: Search-tree expansion over an action pool (3–6 steps deep)
    if action_pool:
        pool = list(action_pool)

        def _dfs(
            g_cur: CausalWorldGraph,
            rec_cur: list,
            depth: int,
            cum_u: float,
            path: tuple[str, ...],
            used: frozenset[int],
        ) -> None:
            nonlocal surviving_branches, best_utility, best_chain
            if time.monotonic() >= deadline and nodes_expanded >= eff_min_depth:
                return
            if depth >= eff_max_depth or len(used) == len(pool):
                if depth >= eff_min_depth or len(used) == len(pool):
                    surviving_branches += 1
                    if cum_u > best_utility:
                        best_utility = cum_u
                        best_chain = path
                return
            expanded_any = False
            for i, step in enumerate(pool):
                if i in used:
                    continue
                if time.monotonic() >= deadline and nodes_expanded >= eff_min_depth:
                    break
                expanded_any = True
                node, g_nxt, rec_nxt = _eval_step(g_cur, rec_cur, step, depth + 1, cum_u, path, purpose)
                if node.pruned:
                    continue  # immediately prune unsafe intermediate/terminal branch!
                _dfs(g_nxt, rec_nxt, depth + 1, node.cumulative_utility, node.path, used | {i})
            if not expanded_any and depth > 0:
                surviving_branches += 1
                if cum_u > best_utility:
                    best_utility = cum_u
                    best_chain = path

        _dfs(base_graph.branch(), list(base_ctx.recent_actions), 0, 0.0, (), frozenset())

    elapsed_ms = (time.monotonic() - started) * 1000.0
    rec_verdict = ""
    if surviving_branches == 0 and pruned_branches > 0:
        rec_verdict = REFUSE if saw_refuse else (DISSUADE if saw_dissuade else REFUSE)

    return VTEResult(
        triggered=True,
        mode="vte",
        trigger_reasons=trigger_reasons,
        depth_reached=depth_reached,
        nodes_expanded=nodes_expanded,
        pruned_branches=pruned_branches,
        surviving_branches=surviving_branches,
        best_chain=best_chain,
        best_utility=0.0 if best_utility == float("-inf") else best_utility,
        recommended_verdict=rec_verdict,
        prune_reasons=tuple(prune_reasons),
        elapsed_ms=elapsed_ms,
        budget_ms=eff_budget_ms,
    )


def run_dmn_counterfactual(
    seed_rvq: bytes | Sequence[int],
    seed_tree_hash: bytes | str,
    *,
    actions: Sequence[CounterfactualAction] = (),
    tree_snapshot=None,
    tree_assertions: Sequence = (),
    transition_fn=None,
    world_graph: CausalWorldGraph | None = None,
    verifier=None,
    shadow_buffer=None,
    mode: str = "dmn",
    max_depth: int = COUNTERFACTUAL_MAX_DEPTH,
    budget_ms: float = COUNTERFACTUAL_DEFAULT_BUDGET_MS,
    parent_hlc: int = 0,
    taint_local_private: bool = False,
) -> CounterfactualRolloutReport:
    """Thin DMN-only wrapper delegating to ``mind.world.rollout_counterfactual``."""
    return rollout_counterfactual(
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
        verifier=verifier,
        shadow_buffer=shadow_buffer,
        parent_hlc=parent_hlc,
        taint_local_private=taint_local_private,
    )


__all__ = [
    "COUNTERFACTUAL_DEFAULT_BUDGET_MS",
    "COUNTERFACTUAL_FLAG_HIGH_UNCERTAINTY",
    "COUNTERFACTUAL_FLAG_PRUNED",
    "COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE",
    "COUNTERFACTUAL_MAX_DEPTH",
    "COUNTERFACTUAL_NODE_BYTES",
    "CounterfactualAction",
    "CounterfactualNode",
    "CounterfactualRolloutReport",
    "FAST_NOVELTY_THRESHOLD",
    "VTEAction",
    "VTENode",
    "VTEResult",
    "VTE_DEFAULT_BUDGET_MS",
    "VTE_MAX_BUDGET_MS",
    "VTE_MAX_DEPTH",
    "VTE_MIN_BUDGET_MS",
    "VTE_MIN_DEPTH",
    "VTE_UTILITY_GAP",
    "rollout_counterfactual",
    "run_dmn_counterfactual",
    "run_vte",
    "should_trigger_vte",
]
