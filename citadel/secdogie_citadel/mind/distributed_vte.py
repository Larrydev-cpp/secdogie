"""Multi-Node Parallel VTE Distributed Thinking (Mode A: Parallel Branch Exploration).

Dispatches ``N`` independent VTE (Vicarious Trial and Error) reasoning / code-patch
branches concurrently across the user's online owned devices (PC / Mac / idle host /
tablet) over DID-authenticated, ``seq_id``-idempotent channels:

- **Low-bandwidth, high-concurrency (Mode A)**: each node evaluates its assigned
  branch locally through ``CausalWorldGraph``, ``action_gate``, and an optional
  local test/verifier predicate.
- **First-pass convergence & cancellation**: the first branch passing all safety
  constraints and verifiers immediately converges on the Hub and triggers a shared
  cancellation signal to abort remaining redundant branches.
- **Single-node drop fault tolerance**: if any worker peer disconnects, times out,
  or returns a bad signature mid-flight, its branch is automatically reassigned to
  a healthy peer (or local Hub fallback) without aborting convergence.
- **Hub-only evolution authority**: worker peers sign their own branch evaluations
  with their Ed25519 DID; ONLY the Hub signs the converged evolution decision.

Zero regular expressions, zero third-party weights (passes ``test_no_text.py``).
"""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Any

from secdogie_identity import Allowlist, Identity, sign_payload, verify_payload

from .vte import VTEAction, VTEResult, run_vte
from .world import CausalWorldGraph

LINK_LAN = "lan"
LINK_WEBRTC_P2P = "webrtc_p2p"
LINK_E2EE_RELAY = "e2ee_relay"

_LINK_PRIORITY = {
    LINK_LAN: 0,
    LINK_WEBRTC_P2P: 1,
    LINK_E2EE_RELAY: 2,
}


@dataclass(frozen=True)
class VTEBranchTask:
    """One self-contained VTE reasoning or code-verification branch dispatched to an owned peer."""

    branch_id: str
    label: str
    actions: tuple[VTEAction, ...]
    initial_atoms: frozenset[str] = frozenset()
    goal_atoms: frozenset[str] = frozenset()
    seq_id: int = 0
    budget_ms: float = 120.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BranchEvaluation:
    """DID-signed evaluation outcome returned by one worker peer for one VTE branch."""

    branch_id: str
    node_id: str
    peer_did: str
    seq_id: int
    session_nonce: str
    passed: bool
    safety_ok: bool
    verifier_ok: bool
    score: float
    pruned_reason: str
    verifier_detail: str
    elapsed_ms: float
    vte_result: VTEResult | None = None
    signature: str = ""
    cancelled: bool = False

    def signing_body(self) -> dict[str, Any]:
        return {
            "branch_id": self.branch_id,
            "node_id": self.node_id,
            "peer_did": self.peer_did,
            "seq_id": self.seq_id,
            "session_nonce": self.session_nonce,
            "passed": self.passed,
            "safety_ok": self.safety_ok,
            "verifier_ok": self.verifier_ok,
            "score": round(self.score, 6),
            "pruned_reason": self.pruned_reason,
            "verifier_detail": self.verifier_detail,
        }


@dataclass
class OwnedNodePeer:
    """One online user-owned device participating in parallel VTE distributed thinking."""

    node_id: str
    identity: Identity
    link_tier: str = LINK_LAN  # lan | webrtc_p2p | e2ee_relay
    compute_weight: float = 1.0
    latency_ms: float = 2.0
    online: bool = True
    # Optional custom remote/local verifier: (task, cancel_event) -> (ok, score_bonus, detail)
    verifier: Callable[[VTEBranchTask, threading.Event], tuple[bool, float, str]] | None = None
    # Optional simulated fault hook for tests/chaos verification
    fail_once: bool = False
    _failed_already: bool = field(default=False, repr=False)

    @property
    def did(self) -> str:
        return self.identity.did

    def evaluate_branch(
        self,
        task: VTEBranchTask,
        *,
        session_nonce: str,
        cancel_event: threading.Event,
        gate_context=None,
    ) -> BranchEvaluation:
        t0 = time.perf_counter()
        if not self.online:
            raise ConnectionError(f"peer {self.node_id} is offline")
        if self.fail_once and not self._failed_already:
            self._failed_already = True
            self.online = False
            raise ConnectionError(f"peer {self.node_id} dropped connection mid-branch")
        if cancel_event.is_set():
            return BranchEvaluation(
                branch_id=task.branch_id,
                node_id=self.node_id,
                peer_did=self.did,
                seq_id=task.seq_id,
                session_nonce=session_nonce,
                passed=False,
                safety_ok=False,
                verifier_ok=False,
                score=0.0,
                pruned_reason="cancelled",
                verifier_detail="cancelled before evaluation",
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                cancelled=True,
            )

        # 1. Safety & causal forward simulation via VTE engine
        graph = CausalWorldGraph()
        if task.initial_atoms:
            graph.commit_step("observe", extra_effects=task.initial_atoms, label="seed_state")
        vte_res = run_vte(
            title=task.label,
            candidate_plans=[list(task.actions)] if task.actions else (),
            world_graph=graph,
            gate_context=gate_context,
            budget_ms=task.budget_ms,
        )
        safety_ok = (vte_res.surviving_branches > 0) and (vte_res.recommended_verdict not in ("refuse", "dissuade"))
        pruned_reason = "" if safety_ok else (
            "; ".join(vte_res.prune_reasons[:3]) or vte_res.recommended_verdict or "pruned"
        )
        base_score = float(vte_res.best_utility) if safety_ok else 0.0

        # 2. Optional task-specific verifier (e.g. local compile + pytest execution)
        verifier_ok = True
        verifier_detail = "safety_gate_passed" if safety_ok else pruned_reason
        bonus = 0.0
        if safety_ok and self.verifier is not None:
            if cancel_event.is_set():
                return BranchEvaluation(
                    branch_id=task.branch_id,
                    node_id=self.node_id,
                    peer_did=self.did,
                    seq_id=task.seq_id,
                    session_nonce=session_nonce,
                    passed=False,
                    safety_ok=True,
                    verifier_ok=False,
                    score=base_score,
                    pruned_reason="cancelled",
                    verifier_detail="cancelled before verifier",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    vte_result=vte_res,
                    cancelled=True,
                )
            verifier_ok, bonus, verifier_detail = self.verifier(task, cancel_event)

        passed = bool(safety_ok and verifier_ok and not cancel_event.is_set())
        ev = BranchEvaluation(
            branch_id=task.branch_id,
            node_id=self.node_id,
            peer_did=self.did,
            seq_id=task.seq_id,
            session_nonce=session_nonce,
            passed=passed,
            safety_ok=safety_ok,
            verifier_ok=verifier_ok,
            score=base_score + bonus,
            pruned_reason=pruned_reason,
            verifier_detail=verifier_detail,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            vte_result=vte_res,
            cancelled=cancel_event.is_set() and not passed,
        )
        env = sign_payload(self.identity, ev.signing_body())
        return BranchEvaluation(
            **{**ev.__dict__, "signature": str(env["sig"])},
        )


@dataclass(frozen=True)
class ConvergedVTEDecision:
    """Hub-signed convergence result of a parallel multi-node VTE thinking round."""

    session_nonce: str
    converged: bool
    winning_branch: BranchEvaluation | None
    evaluations: tuple[BranchEvaluation, ...]
    cancelled_branches: tuple[str, ...]
    reassigned_branches: tuple[str, ...]
    elapsed_ms: float
    hub_did: str
    hub_signature: str
    nodes_used: tuple[str, ...]

    def verify_hub_signature(self, trusted_hubs: Allowlist) -> bool:
        if not trusted_hubs.contains(self.hub_did):
            return False
        body = _hub_convergence_body(
            self.session_nonce,
            self.converged,
            self.winning_branch.branch_id if self.winning_branch is not None else "",
            self.hub_did,
            len(self.evaluations),
        )
        ok, signer = verify_payload({**body, "signer": self.hub_did, "sig": self.hub_signature}, trusted_hubs)
        return ok and signer == self.hub_did


def _hub_convergence_body(
    session_nonce: str,
    converged: bool,
    winning_branch_id: str,
    hub_did: str,
    eval_count: int,
) -> dict[str, Any]:
    return {
        "session_nonce": session_nonce,
        "converged": converged,
        "winning_branch_id": winning_branch_id,
        "hub_did": hub_did,
        "eval_count": eval_count,
    }


def _route_sort_key(peer: OwnedNodePeer) -> tuple[int, float, float, str]:
    return (
        _LINK_PRIORITY.get(peer.link_tier, 9),
        peer.latency_ms,
        -peer.compute_weight,
        peer.node_id,
    )


class DistributedVTECoordinator:
    """Hub coordinator that fans out VTE branches across owned peers with first-pass convergence."""

    def __init__(
        self,
        hub_identity: Identity,
        peers: Sequence[OwnedNodePeer] = (),
        *,
        allowlist: Allowlist | None = None,
        local_fallback_verifier: Callable[[VTEBranchTask, threading.Event], tuple[bool, float, str]] | None = None,
    ) -> None:
        self.hub_identity = hub_identity
        self._peers: list[OwnedNodePeer] = list(peers)
        self._local_hub_peer = OwnedNodePeer(
            node_id="hub-local",
            identity=hub_identity,
            link_tier=LINK_LAN,
            compute_weight=1.0,
            latency_ms=0.2,
            online=True,
            verifier=local_fallback_verifier,
        )
        if allowlist is not None:
            self.allowlist = allowlist
        else:
            dids = {hub_identity.did, *(p.did for p in self._peers)}
            self.allowlist = Allowlist(dids)
        self._seq_counter = 0
        self._lock = threading.RLock()
        self._seen_seq: set[tuple[str, int]] = set()

    def register_peer(self, peer: OwnedNodePeer) -> None:
        with self._lock:
            self._peers = [p for p in self._peers if p.node_id != peer.node_id]
            self._peers.append(peer)
            self.allowlist.add(peer.did)

    def online_peers(self) -> list[OwnedNodePeer]:
        with self._lock:
            active = [p for p in self._peers if p.online]
        active.sort(key=_route_sort_key)
        return active

    def _next_seq(self) -> int:
        with self._lock:
            self._seq_counter += 1
            return self._seq_counter

    def _verify_peer_eval(self, ev: BranchEvaluation, session_nonce: str) -> bool:
        if ev.session_nonce != session_nonce:
            return False
        if not self.allowlist.contains(ev.peer_did):
            return False
        if not ev.signature:
            return False
        ok, signer = verify_payload(
            {**ev.signing_body(), "signer": ev.peer_did, "sig": ev.signature},
            self.allowlist,
        )
        return ok and signer == ev.peer_did

    def think_parallel(
        self,
        branches: Sequence[VTEBranchTask],
        *,
        first_pass_converges: bool = True,
        gate_context=None,
        timeout_s: float = 15.0,
    ) -> ConvergedVTEDecision:
        """Fan out ``branches`` across online owned peers; converge on first verified pass."""
        t0 = time.perf_counter()
        session_nonce = hashlib.sha256(secrets.token_bytes(16)).hexdigest()[:24]
        if not branches:
            hub_env = sign_payload(
                self.hub_identity,
                _hub_convergence_body(session_nonce, False, "", self.hub_identity.did, 0),
            )
            return ConvergedVTEDecision(
                session_nonce=session_nonce,
                converged=False,
                winning_branch=None,
                evaluations=(),
                cancelled_branches=(),
                reassigned_branches=(),
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                hub_did=self.hub_identity.did,
                hub_signature=str(hub_env["sig"]),
                nodes_used=(),
            )

        # Assign monotonically increasing seq_ids for idempotent replay protection
        stamped: list[VTEBranchTask] = []
        for b in branches:
            seq = b.seq_id if b.seq_id > 0 else self._next_seq()
            stamped.append(
                VTEBranchTask(
                    branch_id=b.branch_id,
                    label=b.label,
                    actions=b.actions,
                    initial_atoms=b.initial_atoms,
                    goal_atoms=b.goal_atoms,
                    seq_id=seq,
                    budget_ms=b.budget_ms,
                    metadata=dict(b.metadata),
                )
            )

        peers = self.online_peers() or [self._local_hub_peer]
        cancel_event = threading.Event()
        evaluations: list[BranchEvaluation] = []
        reassigned: list[str] = []
        cancelled: list[str] = []
        nodes_used: list[str] = []
        winner: BranchEvaluation | None = None

        max_workers = max(1, min(len(stamped), max(len(peers), 2)))

        def _submit(pool: ThreadPoolExecutor, peer: OwnedNodePeer, task: VTEBranchTask) -> Future[BranchEvaluation]:
            return pool.submit(
                peer.evaluate_branch,
                task,
                session_nonce=session_nonce,
                cancel_event=cancel_event,
                gate_context=gate_context,
            )

        pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="vte-peer")
        try:
            inflight: dict[Future[BranchEvaluation], tuple[VTEBranchTask, OwnedNodePeer, int]] = {}
            for idx, task in enumerate(stamped):
                peer = peers[idx % len(peers)]
                fut = _submit(pool, peer, task)
                inflight[fut] = (task, peer, 0)

            deadline = time.monotonic() + max(0.5, float(timeout_s))
            while inflight:
                rem = max(0.05, deadline - time.monotonic())
                done, _ = wait(list(inflight.keys()), timeout=rem, return_when=FIRST_COMPLETED)
                if not done:
                    cancel_event.set()
                    for _, (pending_task, _, _) in inflight.items():
                        cancelled.append(pending_task.branch_id)
                    break

                for fut in done:
                    task, peer, attempts = inflight.pop(fut)
                    try:
                        ev = fut.result()
                    except Exception:  # noqa: BLE001 - peer dropped; fail over cleanly to healthy peer/hub
                        if cancel_event.is_set():
                            cancelled.append(task.branch_id)
                            continue
                        if attempts < 2:
                            reassigned.append(task.branch_id)
                            healthy = [p for p in self.online_peers() if p.node_id != peer.node_id]
                            fallback = healthy[0] if healthy else self._local_hub_peer
                            new_fut = _submit(pool, fallback, task)
                            inflight[new_fut] = (task, fallback, attempts + 1)
                        continue

                    if ev.cancelled:
                        cancelled.append(ev.branch_id)
                        continue

                    # Fail-closed Ed25519 DID + nonce + idempotent seq_id verification
                    if not self._verify_peer_eval(ev, session_nonce):
                        if attempts < 2 and not cancel_event.is_set():
                            reassigned.append(task.branch_id)
                            new_fut = _submit(pool, self._local_hub_peer, task)
                            inflight[new_fut] = (task, self._local_hub_peer, attempts + 1)
                        continue

                    seq_key = (session_nonce, ev.seq_id)
                    if seq_key in self._seen_seq:
                        continue
                    self._seen_seq.add(seq_key)

                    evaluations.append(ev)
                    if ev.node_id not in nodes_used:
                        nodes_used.append(ev.node_id)

                    if ev.passed and (winner is None or ev.score > winner.score):
                        winner = ev
                        if first_pass_converges:
                            cancel_event.set()
                            for rem_fut, (rem_task, _, _) in list(inflight.items()):
                                rem_fut.cancel()
                                cancelled.append(rem_task.branch_id)
                            inflight.clear()
                            break
        finally:
            pool.shutdown(wait=not cancel_event.is_set(), cancel_futures=True)

        converged = winner is not None
        hub_body = _hub_convergence_body(
            session_nonce,
            converged,
            winner.branch_id if winner is not None else "",
            self.hub_identity.did,
            len(evaluations),
        )
        hub_env = sign_payload(self.hub_identity, hub_body)
        return ConvergedVTEDecision(
            session_nonce=session_nonce,
            converged=converged,
            winning_branch=winner,
            evaluations=tuple(evaluations),
            cancelled_branches=tuple(dict.fromkeys(cancelled)),
            reassigned_branches=tuple(dict.fromkeys(reassigned)),
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            hub_did=self.hub_identity.did,
            hub_signature=str(hub_env["sig"]),
            nodes_used=tuple(nodes_used),
        )


def serialize_decision_summary(decision: ConvergedVTEDecision) -> str:
    """Compact JSON telemetry summary for Studio / secdogie.com topology cards."""
    return json.dumps(
        {
            "converged": decision.converged,
            "winner": decision.winning_branch.branch_id if decision.winning_branch else "",
            "winner_node": decision.winning_branch.node_id if decision.winning_branch else "",
            "evaluated": len(decision.evaluations),
            "cancelled": list(decision.cancelled_branches),
            "reassigned": list(decision.reassigned_branches),
            "nodes_used": list(decision.nodes_used),
            "elapsed_ms": round(decision.elapsed_ms, 2),
        },
        ensure_ascii=False,
    )


__all__ = [
    "BranchEvaluation",
    "ConvergedVTEDecision",
    "DistributedVTECoordinator",
    "LINK_E2EE_RELAY",
    "LINK_LAN",
    "LINK_WEBRTC_P2P",
    "OwnedNodePeer",
    "VTEBranchTask",
    "serialize_decision_summary",
]
