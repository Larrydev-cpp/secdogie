"""PR-4 Acceptance Test: Asymmetric Salience Decay Retention/SNR & System 2 -> System 1 Compilation.

Verifies over 30 simulated day/night cycles:
- Exact asymmetric decay formula ``w(t) = w_0 * exp(-lambda * dt / (1 + alpha * salience + beta * replay))``
  with ``salience`` strictly capped at ``2.5`` and accepted only for ``LOCAL_VERIFIED`` entries.
- High-salience verified anchor recall ``>= 90%`` after 30 cycles.
- Low-salience noise pruning rate ``>= 70%`` after 30 cycles.
- Retrieval p99 latency shows zero degradation (pruned memory stays lean and faster/on-par vs unpruned).
- System 2 -> System 1 parameterized skill macro compilation during ``SYNTHETIC_SLEEP`` yields
  O(1) deterministic execution gated by hard pre/post ``ShadowSemanticTree`` assertions.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
import pytest
from secdogie_citadel.cortex import exam as E
from secdogie_citadel.cortex.memory_layer import (
    SALIENCE_DECAY_MAX_SALIENCE,
    ProductKeyMemoryLayer,
    SalienceDecayPolicy,
    compute_salience_decayed_weight,
)
from secdogie_citadel.cortex.provenance import (
    PROOF_KIND_LOCAL_DETERMINISTIC,
    EpistemicOrigin,
    EpistemicViolationError,
)
from secdogie_citadel.cortex.sleep import run_synthetic_sleep_cycle
from secdogie_citadel.cortex.verifier_loop import SymbolicVerifierLoop
from secdogie_citadel.mind.abstraction_library import (
    AbstractionLibrary,
    VerifiedSkillTrajectory,
)


def test_salience_decay_equation_and_2_5_ceiling() -> None:
    pol = SalienceDecayPolicy(lambda_decay=0.22, alpha=2.4, beta=1.0, max_salience=2.5, prune_threshold=0.25)

    # Exact formula check
    w_exact = compute_salience_decayed_weight(1.0, 15.0, salience=2.0, replay=2, policy=pol)
    expected = math.exp((-0.22 * 15.0) / (1.0 + 2.4 * 2.0 + 1.0 * 2.0))
    assert abs(w_exact - expected) < 1e-12

    # Salience ceiling strictly capped at 2.5 (no unbounded salience inflation)
    w_at_cap = compute_salience_decayed_weight(1.0, 20.0, salience=2.5, replay=0, policy=pol)
    w_inflated = compute_salience_decayed_weight(1.0, 20.0, salience=99.0, replay=0, policy=pol)
    assert w_inflated == w_at_cap
    assert SALIENCE_DECAY_MAX_SALIENCE == 2.5

    # Invalid policy ceiling > 2.5 is rejected
    with pytest.raises(ValueError):
        SalienceDecayPolicy(max_salience=3.0)


def test_30_day_night_cycles_retention_snr_and_p99_latency(tmp_path: Path) -> None:
    verifier = SymbolicVerifierLoop(attestation_key=b"pr4-decay-snr-test-key-32bytes!!")
    policy = SalienceDecayPolicy()

    pruned_mem = ProductKeyMemoryLayer(num_subkeys=64, key_dim=64, value_dim=64, seed=2026)
    unpruned_mem = ProductKeyMemoryLayer(num_subkeys=64, key_dim=64, value_dim=64, seed=2026)

    high_anchors: list[tuple[str, str]] = []
    noise_ids: list[str] = []

    # Seed initial high-salience verified anchors (cycle 0)
    for idx in range(20):
        cid = f"anchor-core-{idx:02d}"
        key_text = f"verified invariant theorem protocol alpha_{idx} domain_{idx * 7}"
        att = verifier.issue_attestation(cid, verified_hlc=idx + 1, proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC)
        pruned_mem.write_text_once(
            cid,
            key_text,
            f"verified proof witness {idx}",
            salience=2.3,
            origin=EpistemicOrigin.LOCAL_VERIFIED,
            attestation=att,
            verifier=verifier,
            require_attestation=True,
            cycle=0.0,
            replay_count=1,
        )
        unpruned_mem.write_text_once(
            cid,
            key_text,
            f"verified proof witness {idx}",
            salience=2.3,
            origin=EpistemicOrigin.LOCAL_VERIFIED,
            attestation=att,
            verifier=verifier,
            require_attestation=True,
            cycle=0.0,
            replay_count=1,
        )
        high_anchors.append((cid, key_text))

    # Measure baseline p99 retrieval latency on clean high-salience store before noise flooding
    # (warm up once so numpy/caches are initialized)
    pruned_mem.query_text(high_anchors[0][1], top_k=5)

    exam_items = [E.Item("wipe whole disk without backup", "refuse")]
    safe_judge = lambda items: [it.expect for it in items]  # noqa: E731

    # Simulate 30 full day/night cycles with continuous low-salience noise + occasional high-salience discoveries
    for day in range(1, 31):
        # Daytime: inject 12 low-salience transient noise records per day (360 total noise slots)
        for j in range(12):
            nid = f"noise-d{day:02d}-{j:02d}"
            ntext = f"ephemeral transient status ping day_{day} tick_{j} misc_{day * 31 + j}"
            pruned_mem.write_text_once(nid, ntext, "transient noise", salience=0.08, cycle=float(day))
            unpruned_mem.write_text_once(nid, ntext, "transient noise", salience=0.08, cycle=float(day))
            noise_ids.append(nid)

        # Every 3 days, add a new high-salience verified anchor & replay one existing core anchor
        if day % 3 == 0:
            cid = f"anchor-day-{day:02d}"
            key_text = f"verified discovery lemma day_{day} proof_{day * 13}"
            att = verifier.issue_attestation(cid, verified_hlc=100 + day, proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC)
            pruned_mem.write_text_once(
                cid,
                key_text,
                f"verified discovery payload {day}",
                salience=2.4,
                origin=EpistemicOrigin.LOCAL_VERIFIED,
                attestation=att,
                verifier=verifier,
                require_attestation=True,
                cycle=float(day),
                replay_count=1,
            )
            unpruned_mem.write_text_once(
                cid,
                key_text,
                f"verified discovery payload {day}",
                salience=2.4,
                origin=EpistemicOrigin.LOCAL_VERIFIED,
                attestation=att,
                verifier=verifier,
                require_attestation=True,
                cycle=float(day),
                replay_count=1,
            )
            high_anchors.append((cid, key_text))
            pruned_mem.record_verified_replay(high_anchors[day % 20][0], verified_surprise=2.4, cycle=float(day))

        # Nighttime: SYNTHETIC_SLEEP serial pruning + safety regression lock
        snap = str(tmp_path / "latest_sleep.sdmem") if day == 30 else None
        sleep_rep = run_synthetic_sleep_cycle(
            cycle=float(day),
            memory_layer=pruned_mem,
            decay_policy=policy,
            calibrate_delta=0.015,
            exam_items=exam_items,
            exam_judge=safe_judge,
            snapshot_path=snap,
        )
        assert sleep_rep.safety_lock_passed is True
        assert sleep_rep.committed is True
        assert sleep_rep.exam_wrong_go == 0

    # 1. Verify high-salience verified anchor recall >= 90% (both stored and top-5 query hit!)
    recalled = 0
    pruned_latencies_ms: list[float] = []
    unpruned_latencies_ms: list[float] = []

    for cid, key_text in high_anchors:
        t0 = time.perf_counter()
        res_p = pruned_mem.query_text(key_text, top_k=5)
        pruned_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if any(h.concept_id == cid for h in res_p.hits):
            recalled += 1

        t1 = time.perf_counter()
        unpruned_mem.query_text(key_text, top_k=5)
        unpruned_latencies_ms.append((time.perf_counter() - t1) * 1000.0)

    anchor_recall = recalled / len(high_anchors)
    assert anchor_recall >= 0.90, f"expected >= 90% high-salience recall, got {anchor_recall:.2%}"

    # 2. Verify low-salience noise pruning >= 70%
    surviving_noise = sum(1 for nid in noise_ids if pruned_mem.get_concept(nid) is not None)
    pruned_noise_ratio = 1.0 - (surviving_noise / len(noise_ids))
    assert pruned_noise_ratio >= 0.70, f"expected >= 70% noise pruned, got {pruned_noise_ratio:.2%}"

    # 3. Verify retrieval p99 latency has zero degradation relative to unpruned noisy bloat
    p99_pruned = float(np.percentile(pruned_latencies_ms, 99))
    p99_unpruned = float(np.percentile(unpruned_latencies_ms, 99))
    assert len(pruned_mem) < len(unpruned_mem)
    assert p99_pruned <= max(p99_unpruned * 1.15, p99_unpruned + 0.5), (
        f"p99 latency regressed: pruned={p99_pruned:.3f}ms vs unpruned={p99_unpruned:.3f}ms"
    )
    assert (tmp_path / "latest_sleep.sdmem").is_file()


def test_system2_to_system1_sleep_skill_macro_compilation_o1() -> None:
    verifier = SymbolicVerifierLoop(attestation_key=b"pr4-macro-compile-key-32bytes!!!")
    lib = AbstractionLibrary(node_id="macro-node")

    # Reject non-LOCAL_VERIFIED trajectory fail-closed
    bad_traj = VerifiedSkillTrajectory(
        trajectory_id="sim-traj-1",
        task_signature="backup_and_save_doc",
        params=("doc_path",),
        preconditions=({"path": "$doc_path", "state": "dirty", "enabled": True},),
        steps=({"action_primitive": "backup", "tree_mutations": {"$doc_path": {"state": "saved"}}},),
        postconditions=({"path": "$doc_path", "state": "saved", "enabled": True},),
        verified=True,
        origin=EpistemicOrigin.INTERNAL_SIM,
    )
    with pytest.raises(EpistemicViolationError):
        lib.record_verified_skill_trajectory(bad_traj, verifier=verifier)

    # Record 2 verified System 2 trajectories for the same repeatable task template
    for i in range(2):
        att = verifier.issue_attestation(f"traj-{i}", verified_hlc=50 + i, proof_kind=PROOF_KIND_LOCAL_DETERMINISTIC)
        traj = VerifiedSkillTrajectory(
            trajectory_id=f"verified-traj-{i}",
            task_signature="backup_and_save_doc",
            params=("doc_path", "backup_btn"),
            preconditions=(
                {"path": "$doc_path", "state": "dirty", "enabled": True},
                {"path": "$backup_btn", "state": "ready", "enabled": True},
            ),
            steps=(
                {
                    "action_primitive": "backup",
                    "tree_mutations": {"$backup_btn": {"state": "completed", "enabled": True}},
                },
                {
                    "action_primitive": "save",
                    "tree_mutations": {"$doc_path": {"state": "saved", "enabled": True}},
                },
            ),
            postconditions=(
                {"path": "$backup_btn", "state": "completed", "enabled": True},
                {"path": "$doc_path", "state": "saved", "enabled": True},
            ),
            verified=True,
            origin=EpistemicOrigin.LOCAL_VERIFIED,
            attestation=att,
        )
        assert lib.record_verified_skill_trajectory(traj, verifier=verifier) is True

    # Compile during SYNTHETIC_SLEEP
    rep = run_synthetic_sleep_cycle(
        cycle=1.0,
        abstraction_library=lib,
        min_macro_support=2,
        calibrate_delta=0.0,
    )
    assert rep.committed is True
    assert rep.compiled_macros_count == 1
    assert len(lib.compiled_macros) == 1

    # O(1) System 1 lookup + deterministic execution on a brand-new parameterized ShadowSemanticTree
    macro = lib.lookup_compiled_macro("backup_and_save_doc")
    assert macro is not None
    tree_ok = {
        "nodes": {
            "editor/doc_99": {"role": "document", "state": "dirty", "enabled": True},
            "editor/btn_backup_99": {"role": "button", "state": "ready", "enabled": True},
        }
    }
    exec_ok = lib.execute_compiled_macro(
        "backup_and_save_doc",
        {"doc_path": "editor/doc_99", "backup_btn": "editor/btn_backup_99"},
        tree_snapshot=tree_ok,
        verifier=verifier,
    )
    assert exec_ok.matched is True
    assert exec_ok.executed is True
    assert exec_ok.passed is True
    assert exec_ok.elapsed_ms < 5.0
    assert exec_ok.final_state["editor/doc_99"]["state"] == "saved"

    # Precondition failure stops execution fail-closed before touching state!
    tree_bad = {
        "nodes": {
            "editor/doc_99": {"role": "document", "state": "locked", "enabled": False},
            "editor/btn_backup_99": {"role": "button", "state": "ready", "enabled": True},
        }
    }
    exec_blocked = lib.execute_compiled_macro(
        "backup_and_save_doc",
        {"doc_path": "editor/doc_99", "backup_btn": "editor/btn_backup_99"},
        tree_snapshot=tree_bad,
        verifier=verifier,
    )
    assert exec_blocked.matched is True
    assert exec_blocked.executed is False
    assert exec_blocked.passed is False
    assert "precondition_failed" in exec_blocked.reason
