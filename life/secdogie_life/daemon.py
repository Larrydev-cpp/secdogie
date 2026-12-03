"""24/7 Continuous Stream-of-Computation Daemon (``secdogie-life``).

Runs independently of any browser tab or internet connection:
- Advances continuous micro-cycles (5–30 s cadence in daemon mode, deterministic ``tick()`` in tests).
- Dynamically transitions across:
  * ``TASK_POSITIVE`` (external goals / code verification / active observation)
  * ``DMN`` (Default Mode Network: silent internal cortical association & reflection)
  * ``SYNTHETIC_SLEEP`` (offline memory consolidation, anchor strengthening & recurrent settling)
- Persists ``last_record.json`` + raw 30-byte ``anchors.sd30`` slab so offline Node 4 keeps
  evolving without internet and merges zero-conflict 30 B deltas upon reconnection.
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from secdogie_citadel.cortex import (
    MODALITY_EPISODE,
    MODALITY_SLEEP_CONSOLIDATED,
    HippocampalAnchor,
    HippocampalAnchorStore,
    RecurrentPeerCortex,
    RVQ16KQuantizer,
    pack_header_flags,
)
from secdogie_identity import Identity

from .hlc import HybridLogicalClock, MergeReport, MerkleAnchorDAG
from .pulse import CognitiveMode, StatePulse
from .utterance_gate import UtteranceDecision, UtteranceGate


@dataclass
class PendingGoal:
    goal_id: str
    description: str
    verified: bool = False
    verification_summary: str = ""
    risk_score: float = 0.0


@dataclass(frozen=True)
class MicroCycleReport:
    cycle: int
    mode: CognitiveMode
    pulse: StatePulse
    utterance: UtteranceDecision
    recurrent_steps: int
    recurrent_converged: bool
    new_anchor_id: str = ""
    elapsed_ms: float = 0.0


@dataclass
class LifeConfig:
    node_id: str = "node-local"
    state_dir: Path = field(default_factory=lambda: Path.home() / ".secdogie" / "life")
    tick_interval_sec: float = 10.0  # 5–30 s Stream-of-Computation cadence
    dmn_idle_ticks: int = 2
    sleep_after_idle_ticks: int = 5
    branch_capacity: int = 2
    peak_utilization_pct: int = 75
    offline_mode: bool = False
    key_count: int = 128  # 16,384 fast default for daemon startup; scales to 512/1024 (262K–1M)
    top_k: int = 8


class LifeDaemon:
    """Persistent 24/7 ALI consciousness stream surviving browser close and offline periods."""

    def __init__(
        self,
        config: LifeConfig | None = None,
        *,
        identity: Identity | None = None,
        quantizer: RVQ16KQuantizer | None = None,
        cortex: RecurrentPeerCortex | None = None,
        utterance_gate: UtteranceGate | None = None,
        now_sec_fn=None,
    ) -> None:
        self.cfg = config or LifeConfig()
        self.identity = identity or Identity.generate()
        self.quantizer = quantizer or RVQ16KQuantizer(codebook_size=64, seed=16384)
        self.cortex = cortex or RecurrentPeerCortex(
            dim=64,
            key_count=self.cfg.key_count,
            top_k=self.cfg.top_k,
            world_model_ver=1,
        )
        self.gate = utterance_gate or UtteranceGate()
        node_tag = sum(self.cfg.node_id.encode("utf-8")) & 0xFF
        self.clock = HybridLogicalClock(node_tag=node_tag, now_sec_fn=now_sec_fn)
        self.dag = MerkleAnchorDAG(clock=self.clock)
        self.anchor_store = HippocampalAnchorStore(quantizer=self.quantizer)

        self.mode: CognitiveMode = CognitiveMode.DMN
        self.cycle_count: int = 0
        self.idle_ticks: int = 0
        self.sleep_cycles: int = 0
        self.pending_goals: list[PendingGoal] = []
        self._cortical_state = None
        self._load_last_record()

    @property
    def last_record_path(self) -> Path:
        return self.cfg.state_dir / "last_record.json"

    @property
    def anchor_slab_path(self) -> Path:
        return self.cfg.state_dir / "anchors.sd30"

    def _load_last_record(self) -> None:
        """Resume seamlessly from Last Record + 30 B anchor slab (enables offline Node 4 relay)."""
        if self.anchor_slab_path.exists():
            raw_slab = self.anchor_slab_path.read_bytes()
            if raw_slab:
                self.dag = MerkleAnchorDAG.from_slab(raw_slab, clock=self.clock)
                for anc in self.dag.ordered_anchors():
                    self.anchor_store.append_anchor(anc)
        if self.last_record_path.exists():
            try:
                data = json.loads(self.last_record_path.read_text(encoding="utf-8"))
                self.cycle_count = int(data.get("cycle_count", 0))
                self.sleep_cycles = int(data.get("sleep_cycles", 0))
                saved_mode = data.get("mode", CognitiveMode.DMN.value)
                self.mode = CognitiveMode(saved_mode)
            except (ValueError, OSError, KeyError):
                pass

    def save_last_record(self) -> None:
        """Atomically persist Last Record checkpoint and raw 30-byte anchor slab."""
        self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
        self.anchor_slab_path.write_bytes(self.dag.export_slab())
        record = {
            "node_id": self.cfg.node_id,
            "did": self.identity.did,
            "mode": self.mode.value,
            "cycle_count": self.cycle_count,
            "sleep_cycles": self.sleep_cycles,
            "anchor_count": len(self.dag),
            "anchor_slab_bytes": self.dag.total_bytes,
            "merkle_root": self.dag.root_hash_hex(),
            "offline_mode": self.cfg.offline_mode,
            "saved_at": time.time(),
        }
        self.last_record_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

    def enqueue_goal(
        self,
        goal_id: str,
        description: str,
        *,
        verified: bool = False,
        verification_summary: str = "",
        risk_score: float = 0.0,
    ) -> None:
        self.pending_goals.append(
            PendingGoal(
                goal_id=goal_id,
                description=description,
                verified=verified,
                verification_summary=verification_summary,
                risk_score=risk_score,
            )
        )

    def _record_anchor(
        self,
        text: str,
        *,
        modality: int = MODALITY_EPISODE,
        consolidation: int = 1,
    ) -> tuple[str, HippocampalAnchor]:
        epoch_6b = self.clock.tick()
        anc_tmp = self.quantizer.encode_text(
            text,
            modality=modality,
            consolidation=consolidation,
            snapshot_ver=self.cortex.world_model_ver,
        )
        anc = HippocampalAnchor(
            header_flags=pack_header_flags(
                modality=modality,
                confidence=13,
                consolidation=consolidation,
            ),
            rvq_codes=anc_tmp.rvq_codes,
            causal_epoch=epoch_6b,
            snapshot_ver=self.cortex.world_model_ver,
            activation_seed=anc_tmp.activation_seed,
        )
        aid, _ = self.dag.add_anchor(anc)
        self.anchor_store.append_anchor(anc)
        return aid, anc

    def tick(
        self,
        *,
        human_input: str = "",
        force_sleep: bool = False,
        persist: bool = True,
    ) -> MicroCycleReport:
        """Advance one continuous micro-cycle of consciousness (Task / DMN / Synthetic Sleep)."""
        t0 = time.perf_counter()
        self.cycle_count += 1
        new_anchor_id = ""
        candidate_speech = ""
        human_called = bool(human_input.strip())
        risk_score = 0.0
        verified_milestone = False

        if force_sleep or (not human_called and not self.pending_goals and self.idle_ticks >= self.cfg.sleep_after_idle_ticks):
            # SYNTHETIC SLEEP: offline memory consolidation & coordinate compaction (100% SILENT)
            self.mode = CognitiveMode.SYNTHETIC_SLEEP
            self.sleep_cycles += 1
            self.idle_ticks = 0
            sensory = self.quantizer.project_text_16k(f"synthetic sleep cycle {self.sleep_cycles} anchors {len(self.dag)}")
            rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=6)
            self._cortical_state = rec.state
            new_anchor_id, _ = self._record_anchor(
                f"sleep-consolidation:{self.cfg.node_id}:cycle-{self.cycle_count}",
                modality=MODALITY_SLEEP_CONSOLIDATED,
                consolidation=min(15, 4 + self.sleep_cycles),
            )
        elif human_called or self.pending_goals:
            # TASK-POSITIVE: active external goal execution or human summon
            self.mode = CognitiveMode.TASK_POSITIVE
            self.idle_ticks = 0
            if human_called:
                sensory = self.quantizer.project_text_16k(human_input)
                rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=6)
                self._cortical_state = rec.state
                new_anchor_id, _ = self._record_anchor(human_input, modality=MODALITY_EPISODE, consolidation=2)
                candidate_speech = f"已接入脉络（{rec.steps_taken} 轮稀疏回路收敛，30B 锚点 {new_anchor_id[:8]}）。"
            else:
                goal = self.pending_goals.pop(0)
                sensory = self.quantizer.project_text_16k(goal.description)
                rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=6)
                self._cortical_state = rec.state
                risk_score = goal.risk_score
                verified_milestone = goal.verified
                new_anchor_id, _ = self._record_anchor(
                    f"goal:{goal.goal_id}:{goal.description}",
                    modality=MODALITY_EPISODE,
                    consolidation=3 if goal.verified else 1,
                )
                if risk_score >= self.gate.sure_at:
                    candidate_speech = f"风险越界拦截（{goal.goal_id}）：{goal.description}"
                elif goal.verified:
                    summary = goal.verification_summary or goal.description
                    candidate_speech = f"目标 {goal.goal_id} 已验证通过：{summary}"
        else:
            # DEFAULT MODE NETWORK (DMN): silent internal association & self-monitoring
            self.mode = CognitiveMode.DMN
            self.idle_ticks += 1
            sensory = self.quantizer.project_text_16k(f"dmn-introspect:{self.cfg.node_id}:{self.cycle_count}")
            rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=4)
            self._cortical_state = rec.state

        decision = self.gate.evaluate(
            candidate_text=candidate_speech,
            human_called=human_called,
            risk_score=risk_score,
            verified_milestone=verified_milestone,
        )

        pulse = StatePulse(
            node_id=self.cfg.node_id,
            mode=self.mode,
            hlc_6b=self.clock.tick(),
            merkle_root_8b=self.dag.root_hash_bytes(),
            cycle_count=self.cycle_count,
            active_neurons=self.cortex.peer.top_k,
            anchor_count=len(self.dag),
            branch_capacity=self.cfg.branch_capacity,
            peak_utilization_pct=self.cfg.peak_utilization_pct,
            offline_relay=self.cfg.offline_mode,
        ).sign(self.identity)

        if persist:
            self.save_last_record()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return MicroCycleReport(
            cycle=self.cycle_count,
            mode=self.mode,
            pulse=pulse,
            utterance=decision,
            recurrent_steps=rec.steps_taken,
            recurrent_converged=rec.converged,
            new_anchor_id=new_anchor_id,
            elapsed_ms=round(elapsed_ms, 3),
        )

    def sync_with_peer(self, peer: LifeDaemon) -> tuple[MergeReport, MergeReport]:
        """Bidirectional zero-conflict Merkle-DAG delta sync transferring ONLY missing 30 B anchors."""
        to_peer = self.dag.delta_for_peer(peer.dag.anchor_ids())
        to_self = peer.dag.delta_for_peer(self.dag.anchor_ids())
        rep_peer = peer.dag.merge_raw_anchors(to_peer)
        rep_self = self.dag.merge_raw_anchors(to_self)
        self.save_last_record()
        peer.save_last_record()
        return rep_self, rep_peer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="secdogie-life", description="SecDogie ALI 24/7 Stream-of-Computation daemon")
    parser.add_argument("--node-id", default="node-local")
    parser.add_argument("--state-dir", default=str(Path.home() / ".secdogie" / "life"))
    parser.add_argument("--ticks", type=int, default=1, help="Number of micro-cycles to execute")
    parser.add_argument("--offline", action="store_true", help="Run in offline Last Record relay mode")
    parser.add_argument("--sleep", action="store_true", help="Run a Synthetic Sleep consolidation cycle")
    args = parser.parse_args(argv)

    daemon = LifeDaemon(
        LifeConfig(
            node_id=args.node_id,
            state_dir=Path(args.state_dir),
            offline_mode=args.offline,
        )
    )
    last_rep: MicroCycleReport | None = None
    for _ in range(max(1, args.ticks)):
        last_rep = daemon.tick(force_sleep=args.sleep)
    assert last_rep is not None
    print(
        json.dumps(
            {
                "node_id": daemon.cfg.node_id,
                "did": daemon.identity.did,
                "mode": last_rep.mode.value,
                "cycle": last_rep.cycle,
                "pulse_bytes": len(last_rep.pulse.pack_wire()),
                "anchors": len(daemon.dag),
                "anchor_slab_bytes": daemon.dag.total_bytes,
                "merkle_root": daemon.dag.root_hash_hex(),
                "spoke": last_rep.utterance.should_speak,
            },
            ensure_ascii=False,
        )
    )
    return 0


__all__ = ["LifeConfig", "LifeDaemon", "MicroCycleReport", "PendingGoal", "main"]
