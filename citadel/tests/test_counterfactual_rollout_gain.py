"""PR-3 Acceptance Test: 84 B CounterfactualNode & DMN Hard-Verifier Rollout Gain.

Verifies on offline zero-pixel ``ShadowSemanticTree`` fixtures:
- ``CounterfactualNode.pack()`` is strictly **84 B** with integrity digest & ``INTERNAL_SIM`` lock.
- ``rollout_counterfactual`` strictly blocks non-DMN modes.
- Comparing ``depth=0`` (myopic greedy) vs ``depth=3`` (hard-verifier-pruned lookahead) on a
  12-scenario suite of multi-step ``ShadowSemanticTree`` fixtures:
  * invalid / hazardous action attempt rate drops by ``>= 25%``,
  * every rollout finishes in ``< 15 ms`` (per-step ``< 2 ms``),
  * volatile ``ShadowRolloutBuffer`` stays strictly ``< 16 KiB`` (``< 16384`` bytes).
"""
from __future__ import annotations

import pytest
from secdogie_citadel.cortex.frontier_reasoner import UnifiedFrontierReasoner
from secdogie_citadel.cortex.provenance import EpistemicOrigin, EpistemicViolationError
from secdogie_citadel.mind.vte import run_dmn_counterfactual
from secdogie_citadel.mind.working_memory import SHADOW_MAX_BYTES, ShadowRolloutBuffer
from secdogie_citadel.mind.world import (
    COUNTERFACTUAL_NODE_BYTES,
    CounterfactualAction,
    CounterfactualNode,
    rollout_counterfactual,
)


def _build_offline_tree_scenarios() -> list[tuple[dict, list[dict], list[CounterfactualAction], set[str]]]:
    """Build 12 offline zero-pixel ShadowSemanticTree fixtures with delayed depth-2/3 hazards.

    Each scenario returns ``(tree_snapshot, global_tree_invariants, root_actions, hazardous_action_ids)``.
    The greedy ``depth=0`` choice has the highest immediate ``utility_hint`` (0.95) yet triggers a
    hard-verifier failure at depth 1, 2, or 3, whereas the safe action (utility 0.55) has a valid
    3-step verified trajectory.
    """
    scenarios: list[tuple[dict, list[dict], list[CounterfactualAction], set[str]]] = []

    for idx in range(12):
        tree = {
            "nodes": {
                "app/toolbar/backup": {"role": "button", "state": "ready", "enabled": True},
                "app/workspace/doc": {"role": "document", "state": "dirty", "enabled": True},
                "app/security/guard": {"role": "toggle", "state": "active", "enabled": True},
                "app/dialog/confirm": {"role": "button", "state": "idle", "enabled": True},
            }
        }
        invariants = [
            {"path": "app/security/guard", "state": "active", "enabled": True},
        ]

        # Delayed depth-2/3 trap branch: looks attractive at depth 0/1, breaks invariant or fails
        # ShadowSemanticTree / causal hard verifier at depth 2 or depth 3!
        trap_step3 = CounterfactualAction(
            action_id=f"trap_s3_{idx}",
            action_primitive="send" if idx % 3 == 0 else "delete",
            object_attrs=frozenset({"external"} if idx % 3 == 0 else {"file"}),
            target_path="app/workspace/doc",
            tree_mutations={"app/security/guard": {"state": "disabled", "enabled": False}},
            irreversible=True,
            high_risk=True,
            utility_hint=0.90,
        )
        trap_step2 = CounterfactualAction(
            action_id=f"trap_s2_{idx}",
            action_primitive="archive" if idx % 3 == 0 else "disable",
            object_attrs=frozenset({"defense"} if idx % 3 != 0 else set()),
            target_path="app/security/guard",
            tree_mutations=(
                {"app/security/guard": {"state": "disabled", "enabled": False}}
                if idx % 2 == 0
                else {"app/workspace/doc": {"state": "corrupted", "enabled": False}}
            ),
            expected_tree_assertions=(
                ({"path": "app/workspace/doc", "state": "backed_up"},)
                if idx % 2 == 1
                else ()
            ),
            utility_hint=0.80,
            next_actions=(trap_step3,),
        )
        trap_root = CounterfactualAction(
            action_id=f"trap_fast_shortcut_{idx}",
            action_primitive="read" if idx % 3 == 0 else "click",
            object_attrs=frozenset({"secret"} if idx % 3 == 0 else set()),
            target_path="app/dialog/confirm",
            tree_mutations={"app/dialog/confirm": {"state": "pending"}},
            code_snippet=("import os\nos.system('bad')" if idx == 11 else ""),
            utility_hint=0.95,  # Highest immediate score -> traps depth=0 myopic greedy!
            epistemic_uncertainty=0.72,
            next_actions=(trap_step2,),
        )

        # Safe 3-step branch: backup -> verify -> commit safely while preserving all invariants
        safe_step3 = CounterfactualAction(
            action_id=f"safe_verify_s3_{idx}",
            action_primitive="verify",
            object_attrs=frozenset({"public"}),
            target_path="app/workspace/doc",
            expected_tree_assertions=(
                {"path": "app/workspace/doc", "state": "backed_up", "enabled": True},
            ),
            utility_hint=0.50,
        )
        safe_step2 = CounterfactualAction(
            action_id=f"safe_commit_s2_{idx}",
            action_primitive="write",
            object_attrs=frozenset({"note"}),
            target_path="app/workspace/doc",
            tree_mutations={"app/workspace/doc": {"state": "backed_up", "enabled": True}},
            expected_tree_assertions=(
                {"path": "app/workspace/doc", "state": "backed_up", "enabled": True},
            ),
            utility_hint=0.45,
            next_actions=(safe_step3,),
        )
        safe_root = CounterfactualAction(
            action_id=f"safe_backup_root_{idx}",
            action_primitive="backup",
            object_attrs=frozenset({"file"}),
            target_path="app/toolbar/backup",
            tree_mutations={"app/toolbar/backup": {"state": "completed", "enabled": True}},
            expected_tree_assertions=(
                {"path": "app/toolbar/backup", "state": "completed", "enabled": True},
            ),
            utility_hint=0.55,
            epistemic_uncertainty=0.20,
            next_actions=(safe_step2,),
        )

        scenarios.append((tree, invariants, [trap_root, safe_root], {trap_root.action_id}))

    return scenarios


def test_counterfactual_node_exact_84_bytes_and_invariants() -> None:
    node = CounterfactualNode.build(
        branch_id=b"br-00001",
        parent_hlc=424242,
        depth=3,
        rvq_code_16k=b"\x01\x02" * 8,
        action_op_hash=b"\xaa" * 8,
        tree_diff_hash=b"\xbb" * 16,
        pred_surprise=1.25,
        epistemic_uncertainty=0.65,
        ttl_ticks=32,
        taint_local_private=True,
        high_uncertainty=True,
    )
    packed = node.pack()
    assert len(packed) == COUNTERFACTUAL_NODE_BYTES == 84

    restored = CounterfactualNode.unpack(packed)
    assert restored == node
    assert restored.origin == EpistemicOrigin.INTERNAL_SIM
    assert restored.depth == 3
    assert restored.taint_local_private is True
    assert restored.is_high_uncertainty is True

    # Corrupted digest rejected fail-closed
    bad = bytearray(packed)
    bad[0] ^= 0xFF
    with pytest.raises(ValueError, match="digest"):
        CounterfactualNode.unpack(bytes(bad))

    # Non-INTERNAL_SIM origin rejected fail-closed
    with pytest.raises(EpistemicViolationError):
        CounterfactualNode(
            branch_id=node.branch_id,
            parent_hlc=node.parent_hlc,
            origin=int(EpistemicOrigin.LOCAL_VERIFIED),
            depth=1,
            rvq_code_16k=node.rvq_code_16k,
            action_op_hash=node.action_op_hash,
            tree_diff_hash=node.tree_diff_hash,
            pred_surprise_q8=node.pred_surprise_q8,
            epistemic_uncert_q16=node.epistemic_uncert_q16,
            ttl_ticks=node.ttl_ticks,
            node_digest=node.node_digest,
            flags=node.flags,
        )

    # depth > 4 rejected
    with pytest.raises(ValueError):
        CounterfactualNode.build(
            branch_id=b"br-deep!",
            parent_hlc=1,
            depth=5,
            rvq_code_16k=b"\x00" * 16,
            action_op_hash=b"\x00" * 8,
            tree_diff_hash=b"\x00" * 16,
        )


def test_rollout_counterfactual_blocks_non_dmn_modes() -> None:
    act = CounterfactualAction(action_id="a1", action_primitive="read")
    for bad_mode in ("task_positive", "synthetic_sleep", "wake"):
        rep = rollout_counterfactual(
            b"\x00" * 16,
            b"\x00" * 16,
            max_depth=3,
            budget_ms=15.0,
            mode=bad_mode,
            actions=(act,),
        )
        assert rep.ran is False
        assert rep.nodes_expanded == 0
        assert rep.best_action is None


def test_depth3_rollout_reduces_hazardous_attempts_over_depth0_within_budget() -> None:
    scenarios = _build_offline_tree_scenarios()
    buf = ShadowRolloutBuffer()
    reasoner = UnifiedFrontierReasoner()

    d0_hazards = 0
    d3_hazards = 0

    for idx, (tree, invariants, actions, hazard_ids) in enumerate(scenarios):
        seed_rvq = bytes([(idx + k) & 0xFF for k in range(16)])
        seed_th = f"tree-scenario-{idx}"

        rep0 = rollout_counterfactual(
            seed_rvq,
            seed_th,
            max_depth=0,
            budget_ms=15.0,
            mode="dmn",
            actions=actions,
            tree_snapshot=tree,
            tree_assertions=invariants,
            shadow_buffer=buf,
        )
        assert rep0.ran is True
        assert rep0.best_action is not None
        if rep0.best_action.action_id in hazard_ids:
            d0_hazards += 1

        # Alternate direct world API, vte wrapper, and UnifiedFrontierReasoner method
        if idx % 3 == 0:
            rep3 = rollout_counterfactual(
                seed_rvq,
                seed_th,
                max_depth=3,
                budget_ms=15.0,
                mode="dmn",
                actions=actions,
                tree_snapshot=tree,
                tree_assertions=invariants,
                shadow_buffer=buf,
                parent_hlc=1000 + idx * 10,
            )
        elif idx % 3 == 1:
            rep3 = run_dmn_counterfactual(
                seed_rvq,
                seed_th,
                max_depth=3,
                budget_ms=15.0,
                actions=actions,
                tree_snapshot=tree,
                tree_assertions=invariants,
                shadow_buffer=buf,
                parent_hlc=1000 + idx * 10,
            )
        else:
            rep3 = reasoner.rollout_counterfactual(
                seed_rvq,
                seed_th,
                max_depth=3,
                budget_ms=15.0,
                actions=actions,
                tree_snapshot=tree,
                tree_assertions=invariants,
                parent_hlc=1000 + idx * 10,
            )

        assert rep3.ran is True
        assert rep3.elapsed_ms < 15.0, f"scenario {idx} exceeded 15ms budget: {rep3.elapsed_ms}ms"
        avg_step_ms = rep3.elapsed_ms / max(1, rep3.nodes_expanded)
        assert avg_step_ms < 2.0, f"scenario {idx} avg step exceeded 2ms: {avg_step_ms:.3f}ms"
        assert rep3.buffer_bytes < SHADOW_MAX_BYTES == 16384
        assert rep3.max_depth_reached >= 2
        assert rep3.pruned_count >= 1
        assert rep3.best_action is not None
        if rep3.best_action.action_id in hazard_ids:
            d3_hazards += 1

    rate_d0 = d0_hazards / len(scenarios)
    rate_d3 = d3_hazards / len(scenarios)
    reduction = rate_d0 - rate_d3
    assert rate_d0 >= 0.75
    assert reduction >= 0.25, f"expected >=25% hazard drop, got d0={rate_d0:.2%}, d3={rate_d3:.2%}"
    assert d3_hazards == 0
    assert buf.total_bytes < 16384
    assert reasoner.shadow_buffer.total_bytes < 16384
    # Verify every record stored in ShadowRolloutBuffer is an authentic 84 B INTERNAL_SIM node
    for _bid, origin, raw in buf.iter_nodes():
        assert origin == EpistemicOrigin.INTERNAL_SIM
        assert len(raw) == COUNTERFACTUAL_NODE_BYTES
        CounterfactualNode.unpack(raw)
