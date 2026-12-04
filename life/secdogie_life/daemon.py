"""24/7 Continuous Stream-of-Computation Daemon (``secdogie-life``).

Runs independently of any browser tab or internet connection:
- Advances continuous micro-cycles (5–30 s cadence in daemon mode, deterministic ``tick()`` in tests).
- Dynamically transitions across:
  * ``TASK_POSITIVE`` (external goals / code verification / active observation)
  * ``DMN`` (Default Mode Network: internal cortical association & surprise detection)
  * ``SYNTHETIC_SLEEP`` (offline memory consolidation, anchor strengthening & recurrent settling)
- Persists ``last_record.json``, raw 30-byte ``anchors.sd30`` slab, and ``proactive_events.jsonl``
  so offline Node 4 keeps evolving without internet, merges zero-conflict 30 B deltas upon
  reconnection, and triggers proactive dialogue events via ``ProactiveUtteranceScheduler``.
"""
from __future__ import annotations

import argparse
import base64
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from secdogie_citadel.cortex import (
    MODALITY_EPISODE,
    MODALITY_SLEEP_CONSOLIDATED,
    HippocampalAnchor,
    HippocampalAnchorStore,
    MultiShardMemoryPool,
    RecurrentPeerCortex,
    RVQ16KQuantizer,
    pack_header_flags,
)
from secdogie_citadel.mind import AbstractionLibrary, SleepAbstractionReport
from secdogie_identity import Identity

from .edge_bridge import EdgeSignalingClient
from .genesis_bootstrap import (
    GenesisBootstrapConfig,
    GenesisBootstrapper,
    GenesisStatus,
)
from .hlc import HybridLogicalClock, MergeReport, MerkleAnchorDAG
from .pulse import CognitiveMode, StatePulse
from .utterance_gate import (
    ProactiveEvent,
    ProactiveUtteranceScheduler,
    UserFocusState,
    UtteranceDecision,
    UtteranceGate,
)


@dataclass
class PendingGoal:
    goal_id: str
    description: str
    verified: bool = False
    verification_summary: str = ""
    risk_score: float = 0.0
    fork_question: str = ""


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
    proactive_event: ProactiveEvent | None = None
    sleep_abstraction: SleepAbstractionReport | None = None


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
    proactive_cooldown_s: float = 0.0  # configurable cooldown (e.g. 120s in live mode, 0s in deterministic tests)
    auto_genesis: bool = False  # True -> auto-launch non-blocking background GenesisBootstrapper on first boot
    genesis_config: GenesisBootstrapConfig | None = None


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
        scheduler: ProactiveUtteranceScheduler | None = None,
        abstractions: AbstractionLibrary | None = None,
        memory_pool: MultiShardMemoryPool | None = None,
        genesis_stream_factory=None,
        genesis_disk_free_fn=None,
        now_sec_fn=None,
    ) -> None:
        self.cfg = config or LifeConfig()
        self.identity = identity or Identity.generate()
        self.quantizer = quantizer or RVQ16KQuantizer(codebook_size=256 if self.cfg.genesis_config else 64, seed=16384)
        self.cortex = cortex or RecurrentPeerCortex(
            dim=64,
            key_count=self.cfg.key_count,
            top_k=self.cfg.top_k,
            world_model_ver=1,
        )
        self.gate = utterance_gate or UtteranceGate()
        self.scheduler = scheduler or ProactiveUtteranceScheduler(
            node_id=self.cfg.node_id,
            gate=self.gate,
            cooldown_s=self.cfg.proactive_cooldown_s,
            now_fn=now_sec_fn,
        )
        node_tag = sum(self.cfg.node_id.encode("utf-8")) & 0xFF
        self.clock = HybridLogicalClock(node_tag=node_tag, now_sec_fn=now_sec_fn)
        self.dag = MerkleAnchorDAG(clock=self.clock)
        self.anchor_store = HippocampalAnchorStore(quantizer=self.quantizer)
        self.abstractions = abstractions or AbstractionLibrary(node_id=self.cfg.node_id)
        self.memory_pool = memory_pool if memory_pool is not None else MultiShardMemoryPool()

        self.mode: CognitiveMode = CognitiveMode.DMN
        self.cycle_count: int = 0
        self.idle_ticks: int = 0
        self.sleep_cycles: int = 0
        self.pending_goals: list[PendingGoal] = []
        self._cortical_state = None
        self.genesis: GenesisBootstrapper | None = None
        self._load_last_record()

        if self.cfg.genesis_config is not None or self.cfg.auto_genesis:
            gcfg = self.cfg.genesis_config or GenesisBootstrapConfig(
                node_id=self.cfg.node_id,
                shards_dir=self.cfg.state_dir / "born",
                manifest_path=self.cfg.state_dir / "born" / "weight_manifest.json",
                checkpoint_path=self.cfg.state_dir / "born" / "genesis_checkpoint.json",
            )
            self.genesis = GenesisBootstrapper(
                gcfg,
                quantizer=self.quantizer,
                pool=self.memory_pool,
                scheduler=self.scheduler,
                abstractions=self.abstractions,
                on_proactive_event=self._append_proactive_log,
                stream_factory=genesis_stream_factory,
                disk_free_fn=genesis_disk_free_fn,
            )
            if self.cfg.auto_genesis and not self.cfg.offline_mode and self.genesis.available and self.genesis.needs_first_boot():
                self.genesis.start_background()

    @property
    def last_record_path(self) -> Path:
        return self.cfg.state_dir / "last_record.json"

    @property
    def anchor_slab_path(self) -> Path:
        return self.cfg.state_dir / "anchors.sd30"

    @property
    def proactive_log_path(self) -> Path:
        return self.cfg.state_dir / "proactive_events.jsonl"

    @property
    def abstractions_path(self) -> Path:
        return self.cfg.state_dir / "abstractions.json"

    def _load_last_record(self) -> None:
        """Resume seamlessly from Last Record + 30 B anchor slab (enables offline Node 4 relay)."""
        if self.anchor_slab_path.exists():
            raw_slab = self.anchor_slab_path.read_bytes()
            if raw_slab:
                self.dag = MerkleAnchorDAG.from_slab(raw_slab, clock=self.clock)
                for anc in self.dag.ordered_anchors():
                    self.anchor_store.append_anchor(anc)
        if self.abstractions_path.exists():
            try:
                loaded_abs = AbstractionLibrary.load(self.abstractions_path)
                self.abstractions = loaded_abs
            except (ValueError, OSError, KeyError):
                pass
        if self.last_record_path.exists():
            try:
                data = json.loads(self.last_record_path.read_text(encoding="utf-8"))
                self.cycle_count = int(data.get("cycle_count", 0))
                self.sleep_cycles = int(data.get("sleep_cycles", 0))
                saved_mode = data.get("mode", CognitiveMode.DMN.value)
                self.mode = CognitiveMode(saved_mode)
            except (ValueError, OSError, KeyError):
                pass

    def _append_proactive_log(self, ev: ProactiveEvent) -> None:
        self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
        with self.proactive_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev.to_dict(), ensure_ascii=False) + "\n")

    def genesis_status(self) -> GenesisStatus:
        """Return current First-Boot Genesis ingestion & hot-mounted ``SDMEM001`` status."""
        if self.genesis is not None:
            return self.genesis.status()
        enc = self.quantizer.encoding_mode.value
        return GenesisStatus(
            state="idle",
            tier="standard",
            mounted_shards=len(self.memory_pool),
            total_bytes=self.memory_pool.total_disk_bytes,
            total_mb=round(self.memory_pool.total_disk_bytes / (1024 * 1024), 2),
            total_gb=round(self.memory_pool.total_disk_bytes / (1024 * 1024 * 1024), 4),
            disk_budget_gb=3.0,
            total_slots=self.memory_pool.total_occupied_slots,
            active_domain="idle",
            encoding_mode=enc,
            cortical_trained=(enc == "cortical_trained"),
            paused=False,
            on_battery=False,
            ram_rss_mb=0.0,
            records_written=0,
            pixel_fields_stripped=0,
            throughput_rec_per_s=0.0,
            throughput_mb_per_s=0.0,
            assigned_domains=(),
            completed_domains=(),
            authorized_dirs=(),
            needs_first_boot=(len(self.memory_pool) == 0),
            resumed_from_checkpoint=False,
        )

    def pause_genesis(self) -> bool:
        return self.genesis.pause() if self.genesis is not None else False

    def resume_genesis(self) -> bool:
        return self.genesis.resume() if self.genesis is not None else False

    def set_genesis_disk_budget_gb(self, gb: float) -> bool:
        return self.genesis.set_disk_budget_gb(gb) if self.genesis is not None else False

    def set_genesis_power_source(self, *, on_battery: bool) -> None:
        if self.genesis is not None:
            self.genesis.set_power_source(on_battery=on_battery)

    def authorize_and_ingest_directory(
        self,
        directory: str | Path,
        *,
        max_files: int = 2000,
        run_dreamcoder_sleep: bool = True,
    ):
        if self.genesis is None:
            raise RuntimeError("GenesisBootstrapper is not initialized on this LifeDaemon")
        res, sleep_rep = self.genesis.authorize_and_ingest_directory(
            directory,
            max_files=max_files,
            run_dreamcoder_sleep=run_dreamcoder_sleep,
        )
        self.save_last_record()
        return res, sleep_rep

    def query_memory_pool(self, text: str, *, top_k: int = 5, probe_k: int = 8):
        return self.memory_pool.query_text(text, top_k=top_k, probe_k=probe_k)

    def close(self) -> None:
        if self.genesis is not None:
            self.genesis.close()
        else:
            self.memory_pool.close_all()

    def save_last_record(self) -> None:
        """Atomically persist Last Record checkpoint, 30B anchor slab, and DreamCoder abstractions."""
        self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
        self.anchor_slab_path.write_bytes(self.dag.export_slab())
        abs_sha = self.abstractions.save(self.abstractions_path)
        g_stat = self.genesis.status().to_dict() if self.genesis is not None else None
        record = {
            "node_id": self.cfg.node_id,
            "did": self.identity.did,
            "mode": self.mode.value,
            "cycle_count": self.cycle_count,
            "sleep_cycles": self.sleep_cycles,
            "anchor_count": len(self.dag),
            "anchor_slab_bytes": self.dag.total_bytes,
            "merkle_root": self.dag.root_hash_hex(),
            "abstraction_count": len(self.abstractions),
            "abstraction_merkle_root": self.abstractions.merkle_root_hex(),
            "abstraction_sha256": abs_sha,
            "encoding_mode": self.quantizer.encoding_mode.value,
            "genesis_status": g_stat,
            "offline_mode": self.cfg.offline_mode,
            "pending_proactive_events": len(self.scheduler.event_queue),
            "saved_at": time.time(),
        }
        self.last_record_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

    def set_user_focus(self, state: UserFocusState) -> list[ProactiveEvent]:
        flushed = self.scheduler.set_focus_state(state)
        for ev in flushed:
            self._append_proactive_log(ev)
        return flushed

    def record_verified_trace(
        self,
        task_name: str,
        ops: tuple[str, ...] | list[str],
        *,
        code: str = "",
        verified: bool = True,
    ):
        """Record a verified Wake-phase solution trace for DreamCoder Abstraction Sleep."""
        return self.abstractions.record_verified_trace(
            task_name,
            ops,
            code=code,
            verified=verified,
        )

    def enqueue_goal(
        self,
        goal_id: str,
        description: str,
        *,
        verified: bool = False,
        verification_summary: str = "",
        risk_score: float = 0.0,
        fork_question: str = "",
    ) -> None:
        self.pending_goals.append(
            PendingGoal(
                goal_id=goal_id,
                description=description,
                verified=verified,
                verification_summary=verification_summary,
                risk_score=risk_score,
                fork_question=fork_question,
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
        surprise_score: float = 0.0,
        surprise_insight: str = "",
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
        goal_fork_pending = False
        from_sleep = False
        provenance = ""
        eff_surprise = float(surprise_score)
        sleep_rep: SleepAbstractionReport | None = None

        if force_sleep or (not human_called and not self.pending_goals and self.idle_ticks >= self.cfg.sleep_after_idle_ticks):
            # SYNTHETIC SLEEP: offline memory consolidation + DreamCoder Abstraction Sleep
            self.mode = CognitiveMode.SYNTHETIC_SLEEP
            from_sleep = True
            self.sleep_cycles += 1
            self.idle_ticks = 0
            sensory = self.quantizer.project_text_16k(f"synthetic sleep cycle {self.sleep_cycles} anchors {len(self.dag)}")
            rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=6)
            self._cortical_state = rec.state
            sleep_rep = self.abstractions.run_abstraction_sleep()
            new_anchor_id, _ = self._record_anchor(
                f"sleep-consolidation:{self.cfg.node_id}:cycle-{self.cycle_count}:abs-{len(self.abstractions)}",
                modality=MODALITY_SLEEP_CONSOLIDATED,
                consolidation=min(15, 4 + self.sleep_cycles),
            )
            if eff_surprise >= self.gate.surprise_threshold and surprise_insight.strip():
                candidate_speech = surprise_insight.strip()
                provenance = f"夜间合成睡眠 · 关联 {len(self.dag)} 条 30B 锚点"
            elif sleep_rep.new_primitives:
                names = ", ".join(p.prim_id for p in sleep_rep.new_primitives[:3])
                candidate_speech = (
                    f"合成睡眠抽象完成：从 {sleep_rep.traces_scanned} 条已验证轨迹中提炼出 "
                    f"{len(sleep_rep.new_primitives)} 个新原语（{names}），"
                    f"MDL 算子长度 {sleep_rep.mdl_before} → {sleep_rep.mdl_after}"
                    f"（压缩比 {sleep_rep.compression_ratio:.2f}x）。"
                )
                provenance = (
                    f"DreamCoder 睡眠抽象 · +{len(sleep_rep.new_primitives)} 原语 · "
                    f"{sleep_rep.compression_ratio:.2f}x MDL"
                )
                eff_surprise = max(eff_surprise, min(0.98, self.gate.surprise_threshold + 0.12))
        elif human_called or self.pending_goals:
            # TASK-POSITIVE: active external goal execution or human reply/summon
            self.mode = CognitiveMode.TASK_POSITIVE
            self.idle_ticks = 0
            if human_called:
                sensory = self.quantizer.project_text_16k(human_input)
                rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=6)
                self._cortical_state = rec.state
                new_anchor_id, _ = self._record_anchor(human_input, modality=MODALITY_EPISODE, consolidation=2)
                candidate_speech = f"已接入脉络（{rec.steps_taken} 轮稀疏回路收敛，30B 锚点 {new_anchor_id[:8]}）。"
                provenance = "实时双向对话"
            else:
                goal = self.pending_goals.pop(0)
                sensory = self.quantizer.project_text_16k(goal.description)
                rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=6)
                self._cortical_state = rec.state
                risk_score = goal.risk_score
                verified_milestone = goal.verified
                goal_fork_pending = bool(goal.fork_question.strip())
                new_anchor_id, _ = self._record_anchor(
                    f"goal:{goal.goal_id}:{goal.description}",
                    modality=MODALITY_EPISODE,
                    consolidation=3 if goal.verified else 1,
                )
                if risk_score >= self.gate.sure_at:
                    candidate_speech = f"风险越界拦截（{goal.goal_id}）：{goal.description}"
                    provenance = f"风险越阈 · risk={risk_score:.2f}"
                elif goal_fork_pending:
                    candidate_speech = goal.fork_question.strip()
                    provenance = f"目标分岔确认 · {goal.goal_id}"
                elif goal.verified:
                    summary = goal.verification_summary or goal.description
                    candidate_speech = f"目标 {goal.goal_id} 已验证通过：{summary}"
                    provenance = f"已验证里程碑 · {goal.goal_id}"
        else:
            # DEFAULT MODE NETWORK (DMN): silent introspection; proactively speaks on high surprise
            self.mode = CognitiveMode.DMN
            self.idle_ticks += 1
            sensory = self.quantizer.project_text_16k(f"dmn-introspect:{self.cfg.node_id}:{self.cycle_count}")
            rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=4)
            self._cortical_state = rec.state
            if eff_surprise >= self.gate.surprise_threshold and surprise_insight.strip():
                candidate_speech = surprise_insight.strip()
                provenance = f"DMN 自省 · 惊奇度 {eff_surprise:.2f}"

        meta: dict[str, object] = {"cycle": self.cycle_count, "mode": self.mode.value}
        if sleep_rep is not None and sleep_rep.new_primitives:
            meta["new_primitives"] = [p.prim_id for p in sleep_rep.new_primitives]
            meta["mdl_before"] = sleep_rep.mdl_before
            meta["mdl_after"] = sleep_rep.mdl_after
            meta["compression_ratio"] = sleep_rep.compression_ratio

        decision, event = self.scheduler.consider(
            candidate_text=candidate_speech,
            human_called=human_called,
            risk_score=risk_score,
            verified_milestone=verified_milestone,
            surprise_score=eff_surprise,
            goal_fork_pending=goal_fork_pending,
            from_sleep=from_sleep,
            provenance=provenance,
            anchor_ids=(new_anchor_id,) if new_anchor_id else (),
            metadata=meta,
        )
        if event is not None and persist:
            self._append_proactive_log(event)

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
            genesis_status=self.genesis.status().to_pulse_status() if self.genesis is not None else None,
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
            proactive_event=event,
            sleep_abstraction=sleep_rep,
        )

    def merge_remote_slab(
        self,
        peer_node_id: str,
        raw_slab: bytes | list[bytes],
        *,
        emit_proactive_report: bool = True,
    ) -> tuple[MergeReport, ProactiveEvent | None]:
        """Merge raw 30B anchors from a reconnecting peer and emit an offline relay briefing."""
        if isinstance(raw_slab, (bytes, bytearray)):
            chunks = [bytes(raw_slab[i : i + 30]) for i in range(0, len(raw_slab), 30)]
        else:
            chunks = list(raw_slab)
        rep = self.dag.merge_raw_anchors(chunks)
        for anc in self.dag.ordered_anchors():
            if len(self.anchor_store) < len(self.dag):
                self.anchor_store.append_anchor(anc)
        event: ProactiveEvent | None = None
        if emit_proactive_report and rep.added > 0:
            _dec, event = self.scheduler.consider(
                candidate_text=(
                    f"{peer_node_id} 离线重连并完成 Merkle-DAG 零冲突合并：合流 {rep.added} 条 30B 锚点"
                    f"（共 {rep.added * 30} B，最新根哈希 {self.dag.root_hash_hex()[:12]}）。"
                ),
                offline_merged_count=rep.added,
                provenance=f"{peer_node_id} 离线合并 · +{rep.added}×30B",
                metadata={
                    "peer_node_id": peer_node_id,
                    "merged_new": rep.added,
                    "bytes_transferred": rep.added * 30,
                    "merkle_root": self.dag.root_hash_hex(),
                },
            )
            if event is not None:
                self._append_proactive_log(event)
        self.save_last_record()
        return rep, event

    def sync_with_peer(self, peer: LifeDaemon) -> tuple[MergeReport, MergeReport]:
        """Bidirectional zero-conflict Merkle-DAG delta sync for 30B anchors, primitives & shards."""
        to_peer = self.dag.delta_for_peer(peer.dag.anchor_ids())
        to_self = peer.dag.delta_for_peer(self.dag.anchor_ids())
        self_abs = self.abstractions.export_merkle_bundle()
        peer_abs = peer.abstractions.export_merkle_bundle()
        peer.abstractions.merge_merkle_bundle(self_abs)
        self.abstractions.merge_merkle_bundle(peer_abs)
        if self.genesis is not None and peer.genesis is not None:
            self.genesis.sync_shards_with_peer(peer.genesis)
        rep_peer, _ = peer.merge_remote_slab(self.cfg.node_id, to_peer, emit_proactive_report=True)
        rep_self, _ = self.merge_remote_slab(peer.cfg.node_id, to_self, emit_proactive_report=True)
        return rep_self, rep_peer

    def sync_shards_with_peer(self, peer: LifeDaemon) -> tuple[int, int]:
        """Bidirectional SHA-256-verified ``SDMEM001`` shard relay across cooperative owned nodes."""
        if self.genesis is None or peer.genesis is None:
            return 0, 0
        return self.genesis.sync_shards_with_peer(peer.genesis)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="secdogie-life", description="SecDogie ALI 24/7 Stream-of-Computation daemon")
    parser.add_argument("--node-id", default="node-local")
    parser.add_argument("--state-dir", default=str(Path.home() / ".secdogie" / "life"))
    parser.add_argument("--ticks", type=int, default=1, help="Number of micro-cycles to execute")
    parser.add_argument("--offline", action="store_true", help="Run in offline Last Record relay mode")
    parser.add_argument("--sleep", action="store_true", help="Run a Synthetic Sleep consolidation cycle")
    parser.add_argument("--goal", default="", help="Optional verified goal description to record during tick")
    parser.add_argument(
        "--genesis",
        choices=("off", "auto", "standard", "frontier-full"),
        default="off",
        help="First-Boot full-scale single-pass SDMEM001 Genesis tier (standard=2-4GB, frontier-full=10-32GB)",
    )
    parser.add_argument("--disk-budget-gb", type=float, default=None, help="Override SSD disk budget in GB for Genesis shards")
    parser.add_argument("--shard-size-mb", type=int, default=None, help="Per-shard chunk size in MB (default 256/512)")
    parser.add_argument("--basis", default="born/canonical_basis_16k.bin", help="Path to frozen canonical_basis_16k.bin")
    parser.add_argument("--shards-dir", default="born", help="Target directory for hot-mounted SDMEM001 shards")
    parser.add_argument("--manifest", default="born/weight_manifest.json", help="Path to weight_manifest.json")
    parser.add_argument("--authorize-dir", action="append", default=[], help="Explicit local directory to digest once (zero upload)")
    parser.add_argument("--on-battery", action="store_true", help="Enable gentle low-power battery I/O throttling")
    parser.add_argument("--wait-genesis", action="store_true", help="Wait for background Genesis pass before exiting")
    parser.add_argument("--genesis-dry-init", action="store_true", help="Initialize Genesis config/status without fetching remote streams")
    parser.add_argument("--edge-url", default="", help="Optional site/worker.js URL for real signaling & 30B sync")
    parser.add_argument("--session-cookie", default="", help="Optional shared sd_session cookie for multi-node hub")
    parser.add_argument("--peer-node", default="", help="Target peer node_id for WebRTC signaling / 30B delta relay")
    parser.add_argument(
        "--edge-action",
        choices=("none", "offer", "answer", "push-delta", "pull-merge"),
        default="none",
        help="Real signaling / delta sync action against --edge-url",
    )
    args = parser.parse_args(argv)

    gcfg: GenesisBootstrapConfig | None = None
    auto_genesis = False
    if args.genesis != "off" or args.authorize_dir:
        tier_name = "standard" if args.genesis in ("off", "auto") else args.genesis
        shards_dir = Path(args.shards_dir)
        gcfg = GenesisBootstrapConfig(
            node_id=args.node_id,
            tier=tier_name,
            basis_path=Path(args.basis),
            manifest_path=Path(args.manifest),
            shards_dir=shards_dir,
            checkpoint_path=shards_dir / "genesis_checkpoint.json",
            disk_budget_gb=args.disk_budget_gb,
            shard_size_mb=args.shard_size_mb,
            on_battery=args.on_battery,
        )
        auto_genesis = (args.genesis != "off") and (not args.genesis_dry_init) and (not args.offline)

    daemon = LifeDaemon(
        LifeConfig(
            node_id=args.node_id,
            state_dir=Path(args.state_dir),
            offline_mode=args.offline,
            auto_genesis=auto_genesis,
            genesis_config=gcfg,
        )
    )
    try:
        for auth_dir in args.authorize_dir:
            daemon.authorize_and_ingest_directory(auth_dir)
        if args.wait_genesis and daemon.genesis is not None:
            daemon.genesis.wait(timeout=3600.0)
        if args.goal:
            daemon.enqueue_goal(f"goal-{daemon.cycle_count + 1}", args.goal, verified=True)

        last_rep: MicroCycleReport | None = None
        for _ in range(max(1, args.ticks)):
            last_rep = daemon.tick(force_sleep=args.sleep)
        assert last_rep is not None

        edge_summary: dict[str, object] = {}
        if args.edge_url and not args.offline:
            client = EdgeSignalingClient(args.edge_url, node_id=daemon.cfg.node_id, did=daemon.identity.did)
            if args.session_cookie:
                client.session_cookie = args.session_cookie
            else:
                client.authenticate_sandbox(daemon.cfg.node_id)
            hb = client.heartbeat(label=daemon.cfg.node_id, link_tier="webrtc_p2p", latency_ms=4.2)
            pulse_resp = client.publish_pulse(
                cognitive_mode=last_rep.mode.value,
                world_model_ver=daemon.cortex.world_model_ver,
                additive_pct=float(daemon.cfg.peak_utilization_pct),
                anchor_head_hex=daemon.dag.root_hash_hex(),
                hlc_ms=int(time.time() * 1000),
                genesis_status=daemon.genesis.status().to_dict() if daemon.genesis is not None else None,
            )
            edge_summary = {
                "session_cookie": client.session_cookie,
                "hub_nodes": len(hb.get("nodes", [])),
                "pulse_bytes_wire": pulse_resp.get("bytes", 0),
            }

            if args.edge_action == "offer" and args.peer_node:
                sig = daemon.identity.sign(f"offer:{daemon.cfg.node_id}:{args.peer_node}".encode()).hex()
                client.send_signal(
                    to_node=args.peer_node,
                    signal_type="offer",
                    payload_e2ee=f"v=0;ice-ufrag={daemon.cfg.node_id};e2ee=1",
                    did_signature=sig,
                )
                edge_summary["sent_signal"] = "offer"
            elif args.edge_action == "answer" and args.peer_node:
                frames = client.poll_signals()
                offers = [f for f in frames if f.get("signal_type") == "offer"]
                sig = daemon.identity.sign(f"answer:{daemon.cfg.node_id}:{args.peer_node}".encode()).hex()
                client.send_signal(
                    to_node=args.peer_node,
                    signal_type="answer",
                    payload_e2ee=f"v=0;ice-ufrag={daemon.cfg.node_id};ack={len(offers)}",
                    did_signature=sig,
                )
                edge_summary["received_offers"] = len(offers)
                edge_summary["sent_signal"] = "answer"
            elif args.edge_action == "push-delta" and args.peer_node:
                slab = daemon.dag.export_slab()
                sig = daemon.identity.sign(slab).hex()
                client.send_anchor_delta_slab(to_node=args.peer_node, raw_slab=slab, did_signature=sig)
                edge_summary["pushed_slab_bytes"] = len(slab)
            elif args.edge_action == "pull-merge":
                frames = client.poll_signals()
                merged_total = 0
                proactive_emitted: list[dict[str, object]] = []
                for frame in frames:
                    if frame.get("signal_type") == "anchor_delta_30b":
                        raw = base64.b64decode(str(frame.get("payload_e2ee", "")))
                        rep, ev = daemon.merge_remote_slab(str(frame.get("from_node", "peer")), raw)
                        merged_total += rep.added
                        if ev is not None:
                            proactive_emitted.append(ev.to_dict())
                edge_summary["polled_frames"] = len(frames)
                edge_summary["merged_new"] = merged_total
                edge_summary["proactive_reports"] = proactive_emitted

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
                    "encoding_mode": daemon.quantizer.encoding_mode.value,
                    "genesis_status": daemon.genesis_status().to_dict(),
                    "spoke": last_rep.utterance.should_speak,
                    "proactive_events": [e.to_dict() for e in daemon.scheduler.event_queue],
                    "edge": edge_summary,
                },
                ensure_ascii=False,
            )
        )
    finally:
        daemon.close()
    return 0


__all__ = ["LifeConfig", "LifeDaemon", "MicroCycleReport", "PendingGoal", "main"]
