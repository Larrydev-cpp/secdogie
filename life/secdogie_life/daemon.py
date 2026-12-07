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
import signal
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from secdogie_citadel.cortex import (
    MODALITY_EPISODE,
    MODALITY_SLEEP_CONSOLIDATED,
    RESEARCH_ROLES,
    VALID_TRACK_FILTERS,
    AutonomousDiscoveryEngine,
    BeliefEntry,
    BlanketObservation,
    BoundaryShiftReport,
    CandidateConjecture,
    ConsciousnessForkManager,
    ConsciousnessRole,
    DiscoverySeed,
    DiscoveryTickReport,
    DynamicSocraticArcGate,
    FrontierReasoningResult,
    FrontierTask,
    HippocampalAnchor,
    HippocampalAnchorStore,
    HippoPPRGraph,
    InquiryIntent,
    MarkovBlanketProbe,
    MeshDiscoveryReport,
    MeshResearchReport,
    MultiShardMemoryPool,
    RecurrentPeerCortex,
    ResearchAgenda,
    ResearchCampaignReport,
    ResearchCandidate,
    ResearchStation,
    RVQ16KQuantizer,
    SelfModel,
    UnifiedFrontierReasoner,
    crc16_ccitt,
    format_discovery_proactive_message,
    format_research_brief,
    pack_header_flags,
    run_mesh_research_campaign,
    run_specialized_mesh_cycle,
)
from secdogie_citadel.mind import AbstractionLibrary, SleepAbstractionReport
from secdogie_identity import Identity

from .ambient_stream import AmbientStreamAbsorber
from .edge_bridge import EdgeSignalingClient
from .genesis_bootstrap import (
    GenesisBootstrapConfig,
    GenesisBootstrapper,
    GenesisStatus,
)
from .hlc import HybridLogicalClock, MergeReport, MerkleAnchorDAG
from .local_api import DEFAULT_LOCAL_API_HOST, DEFAULT_LOCAL_API_PORT, LocalLifeBridge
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
    discovery_report: DiscoveryTickReport | None = None
    research_report: ResearchCampaignReport | None = None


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
    enable_local_api: bool = True  # Default-start loopback HTTP+WS bridge at 127.0.0.1:47158
    local_api_host: str = DEFAULT_LOCAL_API_HOST
    local_api_port: int = DEFAULT_LOCAL_API_PORT
    local_api_strict_port: bool = False
    local_api_allowed_origins: tuple[str, ...] = ()
    hub_url: str = ""
    enable_autonomous_discovery: bool = True
    discovery_budget_sec: float = 0.75
    discovery_max_candidates: int = 10
    discovery_mine_when_no_seed: bool = False
    enable_research_station: bool = False
    research_track: str = "all"
    research_budget_minutes: float = 1.0
    research_tick_budget_sec: float = 4.0
    research_generations_per_tick: int = 2
    research_role: str = "solo"
    research_plates: int = 8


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
        self._lock = threading.RLock()
        self._custom_identity = identity is not None
        if identity is not None:
            self.identity = identity
        elif self.identity_key_path.exists():
            try:
                self.identity = Identity.load(self.identity_key_path)
            except (ValueError, OSError):
                self.identity = Identity.generate()
        else:
            self.identity = Identity.generate()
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
        self.ppr_graph = HippoPPRGraph()

        self.mode: CognitiveMode = CognitiveMode.DMN
        self.cycle_count: int = 0
        self.idle_ticks: int = 0
        self.sleep_cycles: int = 0
        self.pending_goals: list[PendingGoal] = []
        self._cortical_state = None
        self._dialogue_history: list[dict[str, object]] = []
        self._proactive_seq: int = 0
        self._proactive_records: list[dict[str, object]] = []
        self._anchor_texts: dict[str, str] = {}
        self.genesis: GenesisBootstrapper | None = None
        self.local_api: LocalLifeBridge | None = None
        self._load_last_record()
        self.blanket_probe = MarkovBlanketProbe(probe_dir=self.cfg.state_dir)
        self.self_model = SelfModel(
            node_id=self.cfg.node_id,
            storage_path=self.cfg.state_dir / "self_model.json",
            quantizer=self.quantizer,
            now_fn=now_sec_fn,
        )
        self.socratic_gate = DynamicSocraticArcGate()
        self.reasoner = UnifiedFrontierReasoner(
            memory_pool=self.memory_pool,
            ppr_graph=self.ppr_graph,
            abstractions=self.abstractions,
            node_id=self.cfg.node_id,
            self_model=self.self_model,
            socratic_gate=self.socratic_gate,
        )
        self.fork_manager = ConsciousnessForkManager(
            node_id=self.cfg.node_id,
            self_model=self.self_model,
            primary_mupc=self.reasoner.mupc,
        )
        self.reasoner.fork_manager = self.fork_manager
        self.ambient_stream = AmbientStreamAbsorber(quantizer=self.quantizer)
        self.discovery_engine = AutonomousDiscoveryEngine(
            node_id=self.cfg.node_id,
            archive_dir=self.discovery_dir,
            memory_pool=self.memory_pool,
            abstractions=self.abstractions,
            quantizer=self.quantizer,
            ppr_graph=self.ppr_graph,
            identity=self.identity,
        )
        self.research_station = ResearchStation(
            self.discovery_engine,
            station_dir=self.research_dir,
            node_id=self.cfg.node_id,
            role=self.cfg.research_role if self.cfg.research_role in RESEARCH_ROLES else "solo",
            num_plates=max(2, int(self.cfg.research_plates)),
        )
        self._research_spent_sec: float = 0.0
        # Initial endogenous boundary probe (in-memory only until explicit persist)
        self.self_model.observe_blanket(
            self.blanket_probe.probe(
                memory_pool=self.memory_pool,
                has_network_relay=bool(self.cfg.hub_url),
            ),
            persist=False,
        )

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

        if self.cfg.enable_local_api:
            extra = list(self.cfg.local_api_allowed_origins)
            if self.cfg.hub_url:
                extra.append(self.cfg.hub_url)
            self.local_api = LocalLifeBridge(
                self,
                host=self.cfg.local_api_host,
                port=self.cfg.local_api_port,
                strict_port=self.cfg.local_api_strict_port,
                allowed_origins=tuple(extra),
            )
            self.local_api.start()

    @property
    def local_api_url(self) -> str:
        return self.local_api.base_url if self.local_api is not None else ""

    @property
    def identity_key_path(self) -> Path:
        return self.cfg.state_dir / "identity.key"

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
    def dialogue_log_path(self) -> Path:
        return self.cfg.state_dir / "dialogue_log.jsonl"

    @property
    def abstractions_path(self) -> Path:
        return self.cfg.state_dir / "abstractions.json"

    @property
    def discovery_dir(self) -> Path:
        return self.cfg.state_dir / "discovery"

    @property
    def research_dir(self) -> Path:
        return self.cfg.state_dir / "research"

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
        if self.proactive_log_path.exists():
            try:
                for line in self.proactive_log_path.read_text(encoding="utf-8").splitlines()[-64:]:
                    if not line.strip():
                        continue
                    item = json.loads(line)
                    self._proactive_seq += 1
                    item.setdefault("seq", self._proactive_seq)
                    self._proactive_records.append(item)
            except (ValueError, OSError):
                pass
        if self.dialogue_log_path.exists():
            try:
                for line in self.dialogue_log_path.read_text(encoding="utf-8").splitlines()[-100:]:
                    if not line.strip():
                        continue
                    rec = json.loads(line)
                    self._dialogue_history.append(rec)
                    aid = str(rec.get("anchor_id") or "")
                    txt = str(rec.get("text") or "")
                    if aid and txt and rec.get("role") == "user":
                        self._anchor_texts[aid] = txt
                        self.anchor_store.register_cortical_concept(txt)
            except (ValueError, OSError):
                pass

    def _append_proactive_log(self, ev: ProactiveEvent) -> None:
        self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
        payload = ev.to_dict()
        self._proactive_seq += 1
        payload["seq"] = self._proactive_seq
        self._proactive_records.append(payload)
        if len(self._proactive_records) > 128:
            self._proactive_records = self._proactive_records[-128:]
        with self.proactive_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
        if self.local_api is not None and payload.get("trigger") != "human_call":
            self.local_api.broadcast({"type": "proactive", "events": [payload]})

    def _append_dialogue_log(self, entry: dict[str, object]) -> None:
        self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
        self._dialogue_history.append(entry)
        if len(self._dialogue_history) > 200:
            self._dialogue_history = self._dialogue_history[-200:]
        with self.dialogue_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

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
        if self.local_api is not None:
            self.local_api.close()
            self.local_api = None
        if hasattr(self, "research_station") and self.research_station is not None:
            self.research_station.close()
        if self.genesis is not None:
            self.genesis.close()
        else:
            self.memory_pool.close_all()

    def save_last_record(self) -> None:
        """Atomically persist Last Record checkpoint, 30B anchor slab, and DreamCoder abstractions."""
        with self._lock:
            self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
            if not self._custom_identity and not self.identity_key_path.exists():
                try:
                    self.identity.save(self.identity_key_path)
                except OSError:
                    pass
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
                "discovery_count": len(self.discovery_engine.archive),
                "discovery_negatives": self.discovery_engine.archive.negative_count,
                "discovery_chain_head": self.discovery_engine.archive.chain_head,
                "research_notebook_entries": len(self.research_station.notebook),
                "research_notebook_head": self.research_station.notebook.chain_head,
                "research_plate_count": (
                    self.research_station.notebook.plate_store.active_plate_count
                    if self.research_station.notebook.plate_store is not None
                    else 0
                ),
                "encoding_mode": self.quantizer.encoding_mode.value,
                "genesis_status": g_stat,
                "offline_mode": self.cfg.offline_mode,
                "local_api_url": self.local_api_url,
                "hub_url": self.cfg.hub_url,
                "pending_proactive_events": len(self.scheduler.event_queue),
                "saved_at": time.time(),
            }
            self.last_record_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

    def export_anchor_slab(self) -> bytes:
        with self._lock:
            return self.dag.export_slab()

    def cycle_cognitive_mode(self) -> CognitiveMode:
        order = (CognitiveMode.DMN, CognitiveMode.TASK_POSITIVE, CognitiveMode.SYNTHETIC_SLEEP)
        with self._lock:
            idx = order.index(self.mode) if self.mode in order else 0
            self.mode = order[(idx + 1) % len(order)]
            self.save_last_record()
            return self.mode

    def mint_manual_anchor(self, label: str = "manual-anchor") -> dict[str, object]:
        with self._lock:
            aid, anc = self._record_anchor(label, modality=MODALITY_EPISODE, consolidation=2)
            raw = anc.to_bytes()
            self.save_last_record()
            return {
                "ok": True,
                "anchor_id": aid,
                "anchor_hex": raw.hex(),
                "anchor_b64": base64.b64encode(raw).decode("ascii"),
                "crc16": crc16_ccitt(raw[:28]),
                "anchor_count": len(self.dag),
                "merkle_root": self.dag.root_hash_hex(),
            }

    def dialogue_snapshot(self, *, since: int = 0) -> dict[str, object]:
        with self._lock:
            proactive = [
                ev
                for ev in self._proactive_records
                if int(ev.get("seq", 0)) > since and ev.get("trigger") != "human_call"
            ]
            latest_raw = b""
            ordered = self.dag.ordered_anchors()
            if ordered:
                latest_raw = ordered[-1].to_bytes()
            return {
                "ok": True,
                "node_id": self.cfg.node_id,
                "did": self.identity.did,
                "mode": self.mode.value,
                "cycle_count": self.cycle_count,
                "sleep_cycles": self.sleep_cycles,
                "anchor_count": len(self.dag),
                "merkle_root": self.dag.root_hash_hex(),
                "world_model_ver": self.cortex.world_model_ver,
                "encoding_mode": self.quantizer.encoding_mode.value,
                "focus_state": self.scheduler.focus_state.value,
                "latest_anchor_hex": latest_raw.hex() if latest_raw else "",
                "seq": self._proactive_seq,
                "history": list(self._dialogue_history[-80:]),
                "proactive_events": proactive,
                "genesis_status": self.genesis_status().to_dict(),
            }

    def respond_dialogue(self, text: str, *, locale: str = "zh") -> dict[str, object]:
        """Handle a real local dialogue turn using mounted SDMEM001 shards, 30B anchors & recurrent cortex."""
        cleaned = (text or "").strip()
        if not cleaned:
            raise ValueError("dialogue text must be non-empty")
        loc = locale if locale in ("zh", "en", "ja") else "zh"

        with self._lock:
            t0 = time.perf_counter()
            prior_hits = self.anchor_store.query(cleaned, top_k=3) if len(self.anchor_store) else []
            mem_res = (
                self.memory_pool.query_text(cleaned, top_k=3, probe_k=8)
                if len(self.memory_pool) > 0
                else None
            )
            shard_hits: list[dict[str, object]] = []
            if mem_res is not None:
                for h in mem_res.hits:
                    if h.similarity >= 0.25:
                        shard_hits.append(
                            {
                                "concept_id": h.concept_id,
                                "slot_id": h.slot_id,
                                "similarity": round(float(h.similarity), 4),
                                "summary": str((h.metadata or {}).get("summary") or (h.metadata or {}).get("text") or h.concept_id)[:180],
                            }
                        )

            anchor_hits: list[dict[str, object]] = []
            for ah in prior_hits:
                if ah.similarity >= 0.35:
                    snippet = self._anchor_texts.get(ah.anchor_id, "")
                    if not snippet and ah.reconstructed_concepts:
                        snippet = ah.reconstructed_concepts[0]
                    if snippet and snippet.lower() != cleaned.lower():
                        anchor_hits.append(
                            {
                                "anchor_id": ah.anchor_id,
                                "similarity": round(float(ah.similarity), 4),
                                "text": snippet[:180],
                            }
                        )

            # Default local reasoning path: UnifiedFrontierReasoner (SDMEM001 -> HippoRAG PPR
            # -> DreamCoder -> HRM dual-clock -> Episode-VSA 128B -> Agentic-TTT + symbolic verifier)
            self.reasoner.memory_pool = self.memory_pool
            self.reasoner.abstractions = self.abstractions
            reason_res = self.reasoner.reason_query(
                cleaned,
                task_id=f"dlg-{self.cycle_count + 1}",
                locale=loc,
            )

            self.anchor_store.register_cortical_concept(cleaned)
            rep = self.tick(human_input=cleaned, persist=True)
            aid = rep.new_anchor_id
            if aid:
                self._anchor_texts[aid] = cleaned
            ordered = self.dag.ordered_anchors()
            latest_raw = ordered[-1].to_bytes() if ordered else b""
            g_stat = self.genesis_status()
            deep_ppr = [p for p in reason_res.ppr_hits if int(p.get("min_hops", 0)) >= 2]
            ppr_note = ""
            if deep_ppr:
                chain = " -> ".join(deep_ppr[0]["path"])
                ppr_note = (
                    f" HippoRAG PPR: {chain}."
                    if loc == "en"
                    else (f" HippoRAG 多跳関連：{chain}。" if loc == "ja" else f" HippoRAG 多跳关联：{chain}。")
                )

            if reason_res.verified and reason_res.answer:
                if loc == "en":
                    reply = (
                        f"{reason_res.answer}{ppr_note} "
                        f"HRM settled in {reason_res.hrm_steps} steps; persisted 30B anchor {aid[:8]}."
                    )
                elif loc == "ja":
                    reply = (
                        f"{reason_res.answer}{ppr_note}"
                        f"HRM {reason_res.hrm_steps} ステップで収束し、30B アンカー {aid[:8]} を保存しました。"
                    )
                else:
                    reply = (
                        f"{reason_res.answer}{ppr_note}"
                        f"经 HRM {reason_res.hrm_steps} 步双时钟收敛并写入 30B 锚点 {aid[:8]}。"
                    )
            elif shard_hits:
                top_s = shard_hits[0]
                if loc == "en":
                    reply = (
                        f"Recalled from mounted SDMEM001 shard: {top_s['summary']} "
                        f"(concept={top_s['concept_id']}, sim={top_s['similarity']:.2f}).{ppr_note} "
                        f"Bound new 30B anchor {aid[:8]} in {reason_res.hrm_steps} HRM steps."
                    )
                elif loc == "ja":
                    reply = (
                        f"マウント済み SDMEM001 シャードから関連記憶を取得しました：{top_s['summary']}"
                        f"（sim={top_s['similarity']:.2f}）。{ppr_note}新規 30B アンカー {aid[:8]} を HRM {reason_res.hrm_steps} ステップで記録しました。"
                    )
                else:
                    reply = (
                        f"从本机 SDMEM001 记忆分片检索到相关条目：{top_s['summary']}"
                        f"（相似度 {top_s['similarity']:.2f}）；{ppr_note}同时完成 HRM {reason_res.hrm_steps} 步双时钟收敛并写入 30B 锚点 {aid[:8]}。"
                    )
            elif anchor_hits:
                top_a = anchor_hits[0]
                if loc == "en":
                    reply = (
                        f"Linked with prior 30B anchor {top_a['anchor_id'][:8]} (sim={top_a['similarity']:.2f}): "
                        f"“{top_a['text']}”.{ppr_note} Wrote anchor {aid[:8]} after {reason_res.hrm_steps} HRM steps."
                    )
                elif loc == "ja":
                    reply = (
                        f"過去の 30B アンカー {top_a['anchor_id'][:8]}（sim={top_a['similarity']:.2f}）と接続しました：「{top_a['text']}」。"
                        f"{ppr_note}HRM {reason_res.hrm_steps} ステップで新規アンカー {aid[:8]} を保存しました。"
                    )
                else:
                    reply = (
                        f"与历史 30B 锚点 {top_a['anchor_id'][:8]}（相似度 {top_a['similarity']:.2f}）建立关联：「{top_a['text']}」。"
                        f"{ppr_note}经 HRM {reason_res.hrm_steps} 步双时钟收敛，已落盘新锚点 {aid[:8]}（共 {len(self.dag)} 条）。"
                    )
            else:
                if loc == "en":
                    reply = (
                        f"Reasoned locally on {self.cfg.node_id}: HRM {reason_res.hrm_steps}-step convergence + 128B VSA binding,{ppr_note} "
                        f"persisted 30B anchor {aid[:8]} (total {len(self.dag)} · {g_stat.mounted_shards} shard(s))."
                    )
                elif loc == "ja":
                    reply = (
                        f"{self.cfg.node_id} で HRM {reason_res.hrm_steps} ステップ収束と 128B VSA 束縛を完了し、{ppr_note}"
                        f"30B アンカー {aid[:8]} を永続化しました（累計 {len(self.dag)} 件）。"
                    )
                else:
                    reply = (
                        f"已由本机 {self.cfg.node_id} 完成 HRM {reason_res.hrm_steps} 步双时钟推理与 128B VSA 绑定，{ppr_note}"
                        f"并写入 30B 锚点 {aid[:8]}（累计 {len(self.dag)} 条 · {len(self.dag) * 30} B，已挂载 {g_stat.mounted_shards} 个分片）。"
                    )

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            now_ms = int(time.time() * 1000)
            traces = [
                {
                    "title": f"LIVE_LOCAL · {self.cfg.node_id}",
                    "detail": (
                        f"16K-RVQ anchor={aid} · steps={rep.recurrent_steps} "
                        f"· converged={rep.recurrent_converged} · {elapsed_ms} ms"
                    ),
                },
                {
                    "title": "30B Merkle-DAG Slab",
                    "detail": f"anchors={len(self.dag)} ({self.dag.total_bytes} B) · root={self.dag.root_hash_hex()[:16]}",
                },
                *list(reason_res.traces),
            ]
            if shard_hits:
                traces.append(
                    {
                        "title": "SDMEM001 mmap Recall",
                        "detail": "; ".join(f"{s['concept_id']}({s['similarity']:.2f})" for s in shard_hits),
                    }
                )
            if anchor_hits:
                traces.append(
                    {
                        "title": "30B Anchor Recall",
                        "detail": "; ".join(f"{a['anchor_id'][:8]}({a['similarity']:.2f})" for a in anchor_hits),
                    }
                )

            user_entry: dict[str, object] = {
                "id": f"u-{now_ms}-{self.cycle_count}",
                "role": "user",
                "text": cleaned,
                "anchor_id": aid,
                "ts_ms": now_ms,
            }
            ali_entry: dict[str, object] = {
                "id": f"a-{now_ms}-{self.cycle_count}",
                "role": "ali",
                "kind": "dmn",
                "provenance": f"本机守护 · {self.cfg.node_id}",
                "text": reply,
                "anchor_id": aid,
                "ts_ms": now_ms,
                "traces": traces,
            }
            self._append_dialogue_log(user_entry)
            self._append_dialogue_log(ali_entry)

            return {
                "ok": True,
                "node_id": self.cfg.node_id,
                "did": self.identity.did,
                "mode": rep.mode.value,
                "cycle": rep.cycle,
                "reply": reply,
                "anchor_id": aid,
                "anchor_hex": latest_raw.hex() if latest_raw else "",
                "anchor_b64": base64.b64encode(latest_raw).decode("ascii") if latest_raw else "",
                "anchor_count": len(self.dag),
                "merkle_root": self.dag.root_hash_hex(),
                "recurrent_steps": rep.recurrent_steps,
                "recurrent_converged": rep.recurrent_converged,
                "elapsed_ms": elapsed_ms,
                "shard_hits": shard_hits,
                "anchor_hits": anchor_hits,
                "reasoning": reason_res.to_dict(),
                "traces": traces,
                "user_entry": user_entry,
                "ali_entry": ali_entry,
            }

    def solve_frontier_task(
        self,
        task: FrontierTask,
        *,
        peers: Sequence[LifeDaemon] = (),
        enable_verifier_loop: bool = True,
        enable_dreamcoder: bool = True,
        enable_ttt: bool = True,
    ) -> FrontierReasoningResult:
        """Run ``UnifiedFrontierReasoner`` across this daemon and optional owned mesh peers.

        Disjoint hypothesis branches execute across ``[self, *peers]`` with Ed25519 DID
        branch verdict signatures; ONLY verified solutions and ``DreamCoder`` Merkle
        abstraction bundles are merged back across the participating nodes.
        """
        with self._lock:
            participants = [self, *[p for p in peers if p is not self]]
            node_ids = tuple(dict.fromkeys(p.cfg.node_id for p in participants))
            peer_ids = {p.cfg.node_id: p.identity for p in participants}
            peer_abs = {p.cfg.node_id: p.abstractions for p in participants}
            self.reasoner.memory_pool = self.memory_pool
            self.reasoner.abstractions = self.abstractions
            mesh_task = FrontierTask(
                task_id=task.task_id,
                domain=task.domain,
                prompt=task.prompt,
                examples=task.examples,
                held_out_examples=task.held_out_examples,
                allowed_ops=task.allowed_ops,
                max_depth=task.max_depth,
                repo_dir=task.repo_dir,
                test_paths=task.test_paths,
                hidden_test_paths=task.hidden_test_paths,
                candidate_files=task.candidate_files,
                invariants=task.invariants,
                free_vars=task.free_vars,
                domain_values=task.domain_values,
                domain_cases=task.domain_cases,
                held_out_cases=task.held_out_cases,
                seed_concepts=task.seed_concepts,
                budget=task.budget,
                node_ids=node_ids,
                locale=task.locale,
            )
            res = self.reasoner.solve(
                mesh_task,
                enable_verifier_loop=enable_verifier_loop,
                enable_dreamcoder=enable_dreamcoder,
                enable_ttt=enable_ttt,
                record_trace=True,
                peer_identities=peer_ids,
                peer_abstractions=peer_abs,
            )
            if res.solved:
                # Commutatively propagate verified DreamCoder abstractions & PPR links to peers
                bundle = self.abstractions.export_merkle_bundle()
                edges = self.ppr_graph.export_edges()
                for peer in participants[1:]:
                    peer.abstractions.merge_merkle_bundle(bundle)
                    peer.ppr_graph.merge_edges(edges)
                self.tick(human_input=f"verified:{task.task_id}:{res.answer[:96]}", persist=True)
            return res

    def enqueue_discovery_seed(self, seed: DiscoverySeed) -> None:
        """Queue a research seed problem for idle ``DMN`` / ``SYNTHETIC_SLEEP`` discovery."""
        with self._lock:
            self.discovery_engine.enqueue_seed(seed)

    def discovery_snapshot(self) -> dict[str, object]:
        """Return read-only summary of verified autonomous discoveries & negative constraints."""
        with self._lock:
            arch = self.discovery_engine.archive
            return {
                "node_id": self.cfg.node_id,
                "verified_count": len(arch),
                "negative_count": arch.negative_count,
                "pending_seeds": len(self.discovery_engine.pending_seeds),
                "chain_head": arch.chain_head,
                "chain_valid": arch.verify_chain(),
                "ttt_negative_updates": self.discovery_engine.ttt_negative_updates,
                "discoveries": [r.to_dict() for r in arch.all_records()],
            }

    def _ingest_discovery_anchors(self, records: Sequence[object]) -> list[str]:
        """Register real 30-byte CRC-16 discovery anchors inside the daemon's Merkle DAG."""
        ids: list[str] = []
        for rec in records:
            raw_hex = getattr(rec, "anchor_30b_hex", "")
            if not raw_hex:
                continue
            anc = HippocampalAnchor.from_bytes(bytes.fromhex(raw_hex))
            aid, _ = self.dag.add_anchor(anc)
            self.anchor_store.append_anchor(anc)
            self._anchor_texts[aid] = f"discovery:{getattr(rec, 'title', '')}:{getattr(rec, 'expression', '')}"
            ids.append(aid)
        return ids

    def run_discovery_tick(
        self,
        *,
        seed: DiscoverySeed | None = None,
        time_budget_sec: float | None = None,
        max_candidates: int | None = None,
        custom_candidates: Sequence[CandidateConjecture] = (),
        emit_proactive: bool = True,
        locale: str = "zh",
        persist: bool = True,
    ) -> tuple[DiscoveryTickReport, list[ProactiveEvent]]:
        """Run a bounded autonomous discovery cycle and emit proactive events ONLY on verified proof."""
        with self._lock:
            self.discovery_engine.memory_pool = self.memory_pool
            self.discovery_engine.abstractions = self.abstractions
            budget = self.cfg.discovery_budget_sec if time_budget_sec is None else float(time_budget_sec)
            cap = self.cfg.discovery_max_candidates if max_candidates is None else int(max_candidates)
            rep = self.discovery_engine.run_discovery_tick(
                seed=seed,
                time_budget_sec=budget,
                max_candidates=cap,
                custom_candidates=custom_candidates,
                mine_when_empty=self.cfg.discovery_mine_when_no_seed,
            )
            emitted: list[ProactiveEvent] = []
            if rep.published:
                dag_ids = self._ingest_discovery_anchors(rep.published)
                if emit_proactive:
                    for idx, rec in enumerate(rep.published):
                        msg, prov = format_discovery_proactive_message(rec, locale=locale)
                        a_id = dag_ids[idx] if idx < len(dag_ids) else rec.anchor_id
                        _, ev = self.scheduler.consider(
                            candidate_text=msg,
                            verified_discovery=True,
                            surprise_score=rec.surprise_score,
                            from_sleep=(self.mode is CognitiveMode.SYNTHETIC_SLEEP),
                            provenance=prov,
                            anchor_ids=(a_id,),
                            metadata={
                                "cycle": self.cycle_count,
                                "mode": self.mode.value,
                                "discovery_id": rec.discovery_id,
                                "seed_id": rec.seed_id,
                                "domain": rec.domain,
                                "expression": rec.expression,
                                "formula_expr": rec.formula_expr,
                                "proof_hash": rec.proof_hash,
                                "proof_method": rec.proof_method,
                                "backend": rec.backend,
                                "cases_verified": rec.cases_verified,
                                "promoted_primitive_id": rec.promoted_primitive_id,
                                "anchor_30b_hex": rec.anchor_30b_hex,
                                "witness": rec.witness,
                            },
                        )
                        if ev is not None:
                            emitted.append(ev)
                            if persist:
                                self._append_proactive_log(ev)
                if persist:
                    self.save_last_record()
            return rep, emitted

    def run_specialized_discovery_mesh(
        self,
        seed: DiscoverySeed,
        *,
        falsifier_peer: LifeDaemon,
        verifier_peer: LifeDaemon,
        time_budget_sec: float = 3.0,
        max_candidates: int = 12,
        custom_candidates: Sequence[CandidateConjecture] = (),
        emit_proactive: bool = True,
        locale: str = "zh",
        persist: bool = True,
    ) -> tuple[MeshDiscoveryReport, list[ProactiveEvent]]:
        """Run 3-node specialized discovery: self=Proposer, ``falsifier_peer``=Falsifier, ``verifier_peer``=Verifier."""
        with self._lock:
            for node in (self, falsifier_peer, verifier_peer):
                node.discovery_engine.memory_pool = node.memory_pool
                node.discovery_engine.abstractions = node.abstractions
            mesh_rep = run_specialized_mesh_cycle(
                seed,
                proposer=self.discovery_engine,
                falsifier=falsifier_peer.discovery_engine,
                verifier=verifier_peer.discovery_engine,
                time_budget_sec=time_budget_sec,
                max_candidates=max_candidates,
                custom_candidates=custom_candidates,
                require_did_signatures=True,
            )
            emitted: list[ProactiveEvent] = []
            if mesh_rep.published:
                for node in (self, falsifier_peer, verifier_peer):
                    node._ingest_discovery_anchors(mesh_rep.published)
                    if persist:
                        node.save_last_record()
                if emit_proactive:
                    for rec in mesh_rep.published:
                        msg, prov = format_discovery_proactive_message(rec, locale=locale)
                        _, ev = self.scheduler.consider(
                            candidate_text=msg,
                            verified_discovery=True,
                            surprise_score=rec.surprise_score,
                            provenance=prov,
                            anchor_ids=(rec.anchor_id,),
                            metadata={
                                "discovery_id": rec.discovery_id,
                                "proof_hash": rec.proof_hash,
                                "expression": rec.expression,
                                "proposer_node": rec.proposer_node,
                                "falsifier_node": rec.falsifier_node,
                                "verifier_node": rec.verifier_node,
                                "promoted_primitive_id": rec.promoted_primitive_id,
                                "mesh_roles": True,
                            },
                        )
                        if ev is not None:
                            emitted.append(ev)
                            if persist:
                                self._append_proactive_log(ev)
            return mesh_rep, emitted

    def research_snapshot(self) -> dict[str, object]:
        """Return read-only status of the attached ``ResearchStation v2`` notebook, plates & archive."""
        with self._lock:
            snap = dict(self.research_station.snapshot())
            snap["research_enabled"] = self.cfg.enable_research_station
            snap["research_track"] = self.cfg.research_track
            snap["research_budget_minutes"] = self.cfg.research_budget_minutes
            snap["research_spent_sec"] = round(self._research_spent_sec, 3)
            return snap

    def _emit_research_proactive_briefs(
        self,
        records: Sequence[object],
        *,
        locale: str = "zh",
        persist: bool = True,
    ) -> list[ProactiveEvent]:
        emitted: list[ProactiveEvent] = []
        for rec in records:
            witness = getattr(rec, "witness", {}) or {}
            gen = int(witness.get("generation", 0))
            delta = float(witness.get("score_delta", 0.0))
            w_script = str(witness.get("witness_script", ""))
            msg, prov = format_research_brief(
                rec,  # type: ignore[arg-type]
                generation=gen,
                score_delta=delta,
                witness_script=w_script,
                locale=locale,
            )
            _, ev = self.scheduler.consider(
                candidate_text=msg,
                verified_discovery=True,
                surprise_score=max(0.84, float(getattr(rec, "surprise_score", 0.85))),
                from_sleep=(self.mode is CognitiveMode.SYNTHETIC_SLEEP),
                provenance=prov,
                anchor_ids=(str(getattr(rec, "anchor_id", "")),),
                metadata={
                    "cycle": self.cycle_count,
                    "mode": self.mode.value,
                    "discovery_id": getattr(rec, "discovery_id", ""),
                    "problem_id": getattr(rec, "seed_id", ""),
                    "track": getattr(rec, "domain", ""),
                    "generation": gen,
                    "score_delta": round(delta, 6),
                    "proof_hash": getattr(rec, "proof_hash", ""),
                    "proof_method": getattr(rec, "proof_method", ""),
                    "backend": getattr(rec, "backend", ""),
                    "witness_script": w_script,
                    "anchor_30b_hex": getattr(rec, "anchor_30b_hex", ""),
                },
            )
            if ev is not None:
                emitted.append(ev)
                if persist:
                    self._append_proactive_log(ev)
        return emitted

    def run_research_cycle(
        self,
        *,
        track: str | None = None,
        budget_minutes: float | None = None,
        time_budget_sec: float | None = None,
        max_generations: int = 3,
        problem_ids: Sequence[str] = (),
        agenda: ResearchAgenda | None = None,
        custom_candidates_by_problem: dict[str, Sequence[ResearchCandidate]] | None = None,
        emit_proactive: bool = True,
        locale: str = "zh",
        persist: bool = True,
    ) -> tuple[ResearchCampaignReport, list[ProactiveEvent]]:
        """Run a bounded multi-generation ``ResearchStation v2`` cycle and ingest verified 30B anchors."""
        with self._lock:
            self.discovery_engine.memory_pool = self.memory_pool
            self.discovery_engine.abstractions = self.abstractions
            self.research_station.notebook.memory_pool = self.memory_pool
            if agenda is not None:
                self.research_station.agenda = agenda
            eff_track = track if track is not None else self.cfg.research_track
            rep = self.research_station.run_campaign(
                track=eff_track,
                problem_ids=problem_ids,
                max_generations=max_generations,
                budget_minutes=budget_minutes if time_budget_sec is None else None,
                time_budget_sec=time_budget_sec,
                custom_candidates_by_problem=custom_candidates_by_problem,
                emit_proactive=False,  # Daemon schedules with full cycle/mode/anchor context below
                locale=locale,
            )
            self._research_spent_sec += rep.elapsed_ms / 1000.0
            emitted: list[ProactiveEvent] = []
            if rep.published:
                self._ingest_discovery_anchors(rep.published)
                if emit_proactive:
                    emitted = self._emit_research_proactive_briefs(rep.published, locale=locale, persist=persist)
                if persist:
                    self.save_last_record()
            return rep, emitted

    def run_specialized_research_mesh(
        self,
        *,
        falsifier_peer: LifeDaemon,
        verifier_peer: LifeDaemon,
        track: str = "all",
        problem_ids: Sequence[str] = (),
        max_generations: int = 3,
        time_budget_sec: float = 20.0,
        custom_candidates_by_problem: dict[str, Sequence[ResearchCandidate]] | None = None,
        allowed_dids: set[str] | None = None,
        emit_proactive: bool = True,
        locale: str = "zh",
        persist: bool = True,
    ) -> tuple[MeshResearchReport, list[ProactiveEvent]]:
        """Run 3-node Ed25519-signed research: self=Proposer, ``falsifier_peer``=Falsifier, ``verifier_peer``=Verifier."""
        with self._lock:
            for node in (self, falsifier_peer, verifier_peer):
                node.discovery_engine.memory_pool = node.memory_pool
                node.discovery_engine.abstractions = node.abstractions
                node.research_station.notebook.memory_pool = node.memory_pool
            trust = (
                set(allowed_dids)
                if allowed_dids is not None
                else {self.identity.did, falsifier_peer.identity.did, verifier_peer.identity.did}
            )
            mesh_rep = run_mesh_research_campaign(
                proposer=self.research_station,
                falsifier=falsifier_peer.research_station,
                verifier=verifier_peer.research_station,
                track=track,
                problem_ids=problem_ids,
                max_generations=max_generations,
                time_budget_sec=time_budget_sec,
                custom_candidates_by_problem=custom_candidates_by_problem,
                require_did_signatures=True,
                allowed_dids=trust,
                emit_proactive=False,
                locale=locale,
            )
            emitted: list[ProactiveEvent] = []
            if mesh_rep.published:
                for node in (self, falsifier_peer, verifier_peer):
                    node._ingest_discovery_anchors(mesh_rep.published)
                    if persist:
                        node.save_last_record()
                if emit_proactive:
                    emitted = self._emit_research_proactive_briefs(mesh_rep.published, locale=locale, persist=persist)
            return mesh_rep, emitted

    def export_research_checkpoint(self) -> dict[str, object]:
        """Export signed Pareto frontier checkpoint + raw 30B ``HippocampalAnchor`` slab."""
        with self._lock:
            return dict(self.research_station.export_frontier_checkpoint())

    def merge_research_checkpoint(
        self,
        checkpoint: dict[str, object],
        *,
        allowed_dids: set[str] | None = None,
        require_did_signatures: bool = True,
        persist: bool = True,
    ) -> dict[str, int]:
        """Verify explicit ``Allowlist`` signature and merge verified Pareto checkpoint + 30B anchors."""
        with self._lock:
            res = self.research_station.merge_frontier_checkpoint(
                checkpoint,
                allowed_dids=allowed_dids,
                require_did_signatures=require_did_signatures,
            )
            if res.get("rejected", 0) == 0:
                slab_hex = str(checkpoint.get("anchor_slab_hex", ""))
                if slab_hex:
                    raw = bytes.fromhex(slab_hex)
                    for off in range(0, len(raw), 30):
                        anc = HippocampalAnchor.from_bytes(raw[off : off + 30])
                        self.dag.add_anchor(anc)
                        self.anchor_store.append_anchor(anc)
                if persist and (res.get("added_discoveries", 0) > 0 or res.get("added_pareto", 0) > 0):
                    self.save_last_record()
            return res

    def sync_research_with_peer(
        self,
        peer: LifeDaemon,
        *,
        allowed_dids: set[str] | None = None,
    ) -> tuple[dict[str, int], dict[str, int]]:
        """Bidirectionally exchange signed Pareto frontier checkpoints (30B anchors + explicit ``Allowlist``)."""
        trust = set(allowed_dids) if allowed_dids is not None else {self.identity.did, peer.identity.did}
        ckpt_self = self.export_research_checkpoint()
        ckpt_peer = peer.export_research_checkpoint()
        res_peer = peer.merge_research_checkpoint(ckpt_self, allowed_dids=trust, require_did_signatures=True)
        res_self = self.merge_research_checkpoint(ckpt_peer, allowed_dids=trust, require_did_signatures=True)
        return res_self, res_peer

    def probe_markov_blanket(
        self,
        *,
        observation: BlanketObservation | None = None,
        peer_node_count: int = 1,
        amnesia_reset: bool = False,
        persist: bool = True,
    ) -> tuple[BoundaryShiftReport, list[str]]:
        """Run a real Markov blanket boundary probe and update the persistent endogenous ``SelfModel``."""
        with self._lock:
            obs = observation or self.blanket_probe.probe(
                memory_pool=self.memory_pool,
                peer_node_count=peer_node_count,
                has_network_relay=bool(self.cfg.hub_url),
            )
            shift, updated = self.self_model.observe_blanket(
                obs,
                amnesia_reset=amnesia_reset,
                persist=persist,
            )
            if shift.shifted:
                anc = HippocampalAnchor.from_bytes(self.self_model.self_anchor_30b)
                self.dag.add_anchor(anc)
                self.anchor_store.append_anchor(anc)
            return shift, updated

    def ground_self_belief(
        self,
        dimension: str,
        value: str,
        *,
        confidence: float = 0.95,
        evidence_note: str = "",
        persist: bool = True,
    ) -> BeliefEntry:
        """Persist user-supplied grounding for an unanchored self dimension (e.g. ``identity.who``)."""
        with self._lock:
            entry = self.self_model.ground_from_user(
                dimension,
                value,
                confidence=confidence,
                evidence_note=evidence_note,
                persist=persist,
            )
            anc = HippocampalAnchor.from_bytes(self.self_model.self_anchor_30b)
            self.dag.add_anchor(anc)
            self.anchor_store.append_anchor(anc)
            if persist:
                self.save_last_record()
            return entry

    def check_endogenous_inquiry(self, *, mark_asked: bool = False) -> tuple[InquiryIntent | None, dict[str, object]]:
        """Evaluate the Single Dynamic Arc Socratic Gate for an ungrounded self dimension."""
        with self._lock:
            intent = self.self_model.pending_inquiry(mark_asked=mark_asked, persist=mark_asked)
            if intent is None:
                dec = self.socratic_gate.evaluate(
                    epistemic_entropy=self.self_model.epistemic_entropy(),
                    surprise=self.self_model.current_surprise(),
                    verification_confidence=1.0 - self.self_model.epistemic_entropy(),
                    internal_resolvability=0.9,
                )
                return None, dec.to_dict()
            dec = self.socratic_gate.evaluate(
                epistemic_entropy=intent.entropy,
                surprise=intent.surprise,
                verification_confidence=intent.confidence,
                internal_resolvability=0.1,
                target_dimension=intent.dimension,
            )
            return intent, dec.to_dict()

    def ingest_ambient_event(self, raw_event: dict[str, object]) -> dict[str, object]:
        """Validate & absorb a non-pixel cross-site / OS A11y focus event into ``<= 256 B`` pulse."""
        with self._lock:
            res = self.ambient_stream.absorb(
                raw_event,
                hlc_6b=self.clock.tick(),
                memory_pool=self.memory_pool,
                research_agenda=self.research_station.agenda,
            )
            return dict(res)

    def spawn_consciousness_fork(
        self,
        role: ConsciousnessRole | str,
        *,
        task_boundary: dict[str, object] | None = None,
    ):
        """Spawn a lightweight ``< 4 KB`` concurrent consciousness fork with isolated fast weights."""
        with self._lock:
            return self.fork_manager.fork(role, task_boundary=task_boundary)

    def merge_consciousness_fork(
        self,
        envelope,
        *,
        allowed_dids: set[str] | None,
        require_signature: bool = True,
    ):
        """Fail-closed merge of a signed ``ForkDeltaEnvelope`` using explicit ``Allowlist``."""
        with self._lock:
            rep = self.fork_manager.merge(
                envelope,
                allowed_dids=allowed_dids,
                require_signature=require_signature,
            )
            if rep.accepted and rep.added_anchors > 0:
                for hx in self.fork_manager.merged_anchor_hexes()[-rep.added_anchors :]:
                    anc = HippocampalAnchor.from_bytes(bytes.fromhex(hx))
                    self.dag.add_anchor(anc)
                    self.anchor_store.append_anchor(anc)
            return rep

    def consciousness_snapshot(self) -> dict[str, object]:
        """Return structured snapshot of ``SelfModel``, dynamic arc gate, forks & ambient pulses."""
        with self._lock:
            intent, arc_dec = self.check_endogenous_inquiry(mark_asked=False)
            return {
                "node_id": self.cfg.node_id,
                "did": self.identity.did,
                "mode": self.mode.value,
                "self_model": self.self_model.snapshot(),
                "pending_inquiry": intent.to_dict() if intent is not None else None,
                "arc_decision": arc_dec,
                "forks": self.fork_manager.snapshot(),
                "ambient_pulse_count": len(self.ambient_stream),
                "ambient_rejected_count": self.ambient_stream.rejected_count,
                "recent_ambient": [p.to_dict() for p in self.ambient_stream.recent_pulses(limit=8)],
            }

    def set_user_focus(self, state: UserFocusState) -> list[ProactiveEvent]:
        with self._lock:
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
        with self._lock:
            return self._tick_unlocked(
                human_input=human_input,
                force_sleep=force_sleep,
                surprise_score=surprise_score,
                surprise_insight=surprise_insight,
                persist=persist,
            )

    def _tick_unlocked(
        self,
        *,
        human_input: str = "",
        force_sleep: bool = False,
        surprise_score: float = 0.0,
        surprise_insight: str = "",
        persist: bool = True,
    ) -> MicroCycleReport:
        t0 = time.perf_counter()
        self.cycle_count += 1
        new_anchor_id = ""
        candidate_speech = ""
        human_called = bool(human_input.strip())
        risk_score = 0.0
        verified_milestone = False
        verified_discovery = False
        goal_fork_pending = False
        from_sleep = False
        provenance = ""
        eff_surprise = float(surprise_score)
        sleep_rep: SleepAbstractionReport | None = None
        disc_rep: DiscoveryTickReport | None = None
        res_rep: ResearchCampaignReport | None = None
        primary_disc = None

        def _maybe_run_idle_research() -> ResearchCampaignReport | None:
            if not self.cfg.enable_research_station:
                return None
            total_budget = max(0.05, float(self.cfg.research_budget_minutes) * 60.0)
            remaining = total_budget - self._research_spent_sec
            if remaining <= 0.05:
                return None
            slice_sec = min(remaining, max(0.1, float(self.cfg.research_tick_budget_sec)))
            self.discovery_engine.memory_pool = self.memory_pool
            self.discovery_engine.abstractions = self.abstractions
            self.research_station.notebook.memory_pool = self.memory_pool
            rep = self.research_station.run_campaign(
                track=self.cfg.research_track if self.cfg.research_track in VALID_TRACK_FILTERS else "all",
                max_generations=max(1, int(self.cfg.research_generations_per_tick)),
                time_budget_sec=slice_sec,
                emit_proactive=False,
            )
            self._research_spent_sec += rep.elapsed_ms / 1000.0
            return rep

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
            if self.cfg.enable_autonomous_discovery and (
                self.discovery_engine.pending_seeds or self.cfg.discovery_mine_when_no_seed
            ):
                self.discovery_engine.memory_pool = self.memory_pool
                self.discovery_engine.abstractions = self.abstractions
                disc_rep = self.discovery_engine.run_discovery_tick(
                    time_budget_sec=self.cfg.discovery_budget_sec,
                    max_candidates=self.cfg.discovery_max_candidates,
                    mine_when_empty=self.cfg.discovery_mine_when_no_seed,
                )
                if disc_rep.published:
                    dag_ids = self._ingest_discovery_anchors(disc_rep.published)
                    primary_disc = disc_rep.published[0]
                    if dag_ids:
                        new_anchor_id = dag_ids[0]
            res_rep = _maybe_run_idle_research()
            if res_rep is not None and res_rep.published:
                r_ids = self._ingest_discovery_anchors(res_rep.published)
                if primary_disc is None:
                    primary_disc = res_rep.published[0]
                    if r_ids:
                        new_anchor_id = r_ids[0]
            if eff_surprise >= self.gate.surprise_threshold and surprise_insight.strip():
                candidate_speech = surprise_insight.strip()
                provenance = f"夜间合成睡眠 · 关联 {len(self.dag)} 条 30B 锚点"
            elif primary_disc is not None:
                if res_rep is not None and res_rep.published and primary_disc is res_rep.published[0]:
                    w = primary_disc.witness or {}
                    candidate_speech, provenance = format_research_brief(
                        primary_disc,
                        generation=int(w.get("generation", 0)),
                        score_delta=float(w.get("score_delta", 0.0)),
                        witness_script=str(w.get("witness_script", "")),
                        locale="zh",
                    )
                else:
                    candidate_speech, provenance = format_discovery_proactive_message(primary_disc, locale="zh")
                verified_discovery = True
                eff_surprise = max(eff_surprise, primary_disc.surprise_score)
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
            # DEFAULT MODE NETWORK (DMN): silent introspection; bounded autonomous discovery when seeded
            self.mode = CognitiveMode.DMN
            self.idle_ticks += 1
            sensory = self.quantizer.project_text_16k(f"dmn-introspect:{self.cfg.node_id}:{self.cycle_count}")
            rec = self.cortex.think_recurrent(sensory, initial_state=self._cortical_state, max_steps=4)
            self._cortical_state = rec.state
            if self.cfg.enable_autonomous_discovery and (
                self.discovery_engine.pending_seeds or self.cfg.discovery_mine_when_no_seed
            ):
                self.discovery_engine.memory_pool = self.memory_pool
                self.discovery_engine.abstractions = self.abstractions
                disc_rep = self.discovery_engine.run_discovery_tick(
                    time_budget_sec=self.cfg.discovery_budget_sec,
                    max_candidates=self.cfg.discovery_max_candidates,
                    mine_when_empty=self.cfg.discovery_mine_when_no_seed,
                )
                if disc_rep.published:
                    dag_ids = self._ingest_discovery_anchors(disc_rep.published)
                    primary_disc = disc_rep.published[0]
                    if dag_ids:
                        new_anchor_id = dag_ids[0]
            res_rep = _maybe_run_idle_research()
            if res_rep is not None and res_rep.published:
                r_ids = self._ingest_discovery_anchors(res_rep.published)
                if primary_disc is None:
                    primary_disc = res_rep.published[0]
                    if r_ids:
                        new_anchor_id = r_ids[0]
            if eff_surprise >= self.gate.surprise_threshold and surprise_insight.strip():
                candidate_speech = surprise_insight.strip()
                provenance = f"DMN 自省 · 惊奇度 {eff_surprise:.2f}"
            elif primary_disc is not None:
                if res_rep is not None and res_rep.published and primary_disc is res_rep.published[0]:
                    w = primary_disc.witness or {}
                    candidate_speech, provenance = format_research_brief(
                        primary_disc,
                        generation=int(w.get("generation", 0)),
                        score_delta=float(w.get("score_delta", 0.0)),
                        witness_script=str(w.get("witness_script", "")),
                        locale="zh",
                    )
                else:
                    candidate_speech, provenance = format_discovery_proactive_message(primary_disc, locale="zh")
                verified_discovery = True
                eff_surprise = max(eff_surprise, primary_disc.surprise_score)

        meta: dict[str, object] = {"cycle": self.cycle_count, "mode": self.mode.value}
        if sleep_rep is not None and sleep_rep.new_primitives:
            meta["new_primitives"] = [p.prim_id for p in sleep_rep.new_primitives]
            meta["mdl_before"] = sleep_rep.mdl_before
            meta["mdl_after"] = sleep_rep.mdl_after
            meta["compression_ratio"] = sleep_rep.compression_ratio
        if primary_disc is not None:
            meta["discovery_id"] = primary_disc.discovery_id
            meta["seed_id"] = primary_disc.seed_id
            meta["domain"] = primary_disc.domain
            meta["expression"] = primary_disc.expression
            meta["formula_expr"] = primary_disc.formula_expr
            meta["proof_hash"] = primary_disc.proof_hash
            meta["proof_method"] = primary_disc.proof_method
            meta["backend"] = primary_disc.backend
            meta["cases_verified"] = primary_disc.cases_verified
            meta["promoted_primitive_id"] = primary_disc.promoted_primitive_id
            meta["anchor_30b_hex"] = primary_disc.anchor_30b_hex
            meta["witness"] = primary_disc.witness
        if res_rep is not None:
            meta["research_generations"] = res_rep.generations_completed
            meta["research_promoted"] = res_rep.total_promoted

        decision, event = self.scheduler.consider(
            candidate_text=candidate_speech,
            human_called=human_called,
            risk_score=risk_score,
            verified_milestone=verified_milestone,
            verified_discovery=verified_discovery,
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
            discovery_report=disc_rep,
            research_report=res_rep,
        )

    def merge_remote_slab(
        self,
        peer_node_id: str,
        raw_slab: bytes | list[bytes],
        *,
        emit_proactive_report: bool = True,
    ) -> tuple[MergeReport, ProactiveEvent | None]:
        """Merge raw 30B anchors from a reconnecting peer and emit an offline relay briefing."""
        with self._lock:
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
    parser.add_argument("--ticks", type=int, default=None, help="Number of micro-cycles to execute (defaults to 1, or continuous with --serve/--hub)")
    parser.add_argument("--serve", action="store_true", help="Stay running continuously, serving loopback 127.0.0.1:47158 and background ticks")
    parser.add_argument("--tick-interval", type=float, default=15.0, help="Seconds between micro-cycles in --serve / --hub daemon mode")
    parser.add_argument("--local-port", type=int, default=DEFAULT_LOCAL_API_PORT, help="Loopback HTTP+WS bridge port (default 47158, 0=ephemeral)")
    parser.add_argument("--no-local-api", action="store_true", help="Disable local loopback HTTP+WS bridge")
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
    parser.add_argument("--hub", default="", help="Production Worker signaling hub URL (e.g. https://ai.am000.dpdns.org); stays running until stopped")
    parser.add_argument("--edge-url", default="", help="Optional site/worker.js URL for one-shot signaling & 30B sync")
    parser.add_argument("--session-cookie", default="", help="Optional shared sd_session cookie for multi-node hub")
    parser.add_argument("--peer-node", default="", help="Target peer node_id for WebRTC signaling / 30B delta relay")
    parser.add_argument(
        "--edge-action",
        choices=("none", "offer", "answer", "push-delta", "pull-merge"),
        default="none",
        help="Real signaling / delta sync action against --edge-url / --hub",
    )
    parser.add_argument(
        "--research",
        action="store_true",
        help="Run ResearchStation v2 multi-generation closed-loop discovery (idle DMN/SYNTHETIC_SLEEP when --serve)",
    )
    parser.add_argument(
        "--track",
        choices=VALID_TRACK_FILTERS,
        default="all",
        help="ResearchStation v2 track: crypto, combinatorics, code_opt, or all (default: all)",
    )
    parser.add_argument(
        "--budget-minutes",
        type=float,
        default=1.0,
        help="Wall-clock time budget in minutes for --research campaigns (default: 1.0)",
    )
    parser.add_argument(
        "--research-generations",
        type=int,
        default=4,
        help="Max evolutionary generations per problem in single-shot --research mode (default: 4)",
    )
    parser.add_argument(
        "--research-role",
        choices=RESEARCH_ROLES,
        default="solo",
        help="Multi-node ResearchStation v2 role: solo, proposer, falsifier, or verifier (default: solo)",
    )
    parser.add_argument(
        "--problem-id",
        action="append",
        default=[],
        help="Optional specific problem_id(s) to run under --research (repeatable)",
    )
    parser.add_argument(
        "--export-checkpoint",
        default="",
        help="Optional output JSON path for signed Pareto frontier checkpoint (30B anchors + DID sig)",
    )
    args = parser.parse_args(argv)

    remote_url = (args.hub or args.edge_url or "").strip().rstrip("/")
    stay_serving = bool(args.serve or (args.hub and args.ticks is None and args.edge_action == "none"))
    tick_count = max(1, int(args.ticks if args.ticks is not None else 1))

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

    budget_min = max(0.01, float(args.budget_minutes))
    daemon = LifeDaemon(
        LifeConfig(
            node_id=args.node_id,
            state_dir=Path(args.state_dir),
            tick_interval_sec=max(1.0, float(args.tick_interval)),
            offline_mode=args.offline,
            auto_genesis=auto_genesis,
            genesis_config=gcfg,
            enable_local_api=not args.no_local_api,
            local_api_port=int(args.local_port),
            hub_url=remote_url,
            enable_research_station=bool(args.research and stay_serving),
            research_track=str(args.track),
            research_budget_minutes=budget_min,
            research_role=str(args.research_role),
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
        for _ in range(tick_count):
            last_rep = daemon.tick(force_sleep=args.sleep)
        assert last_rep is not None

        research_summary: dict[str, object] | None = None
        if args.research and not stay_serving:
            r_rep, _r_evs = daemon.run_research_cycle(
                track=str(args.track),
                budget_minutes=budget_min,
                max_generations=max(1, int(args.research_generations)),
                problem_ids=tuple(args.problem_id),
                emit_proactive=True,
                persist=True,
            )
            research_summary = r_rep.to_dict()
        elif last_rep.research_report is not None:
            research_summary = last_rep.research_report.to_dict()

        if args.export_checkpoint:
            ckpt = daemon.export_research_checkpoint()
            cp = Path(args.export_checkpoint)
            cp.parent.mkdir(parents=True, exist_ok=True)
            cp.write_text(json.dumps(ckpt, indent=2, ensure_ascii=False), encoding="utf-8")

        edge_summary: dict[str, object] = {}
        client: EdgeSignalingClient | None = None
        if remote_url and not args.offline:
            client = EdgeSignalingClient(remote_url, node_id=daemon.cfg.node_id, did=daemon.identity.did)
            if args.session_cookie:
                client.session_cookie = args.session_cookie
            elif args.hub:
                try:
                    client.authenticate_did(daemon.identity, label=daemon.cfg.node_id)
                except Exception:  # noqa: BLE001
                    try:
                        client.authenticate_sandbox(daemon.cfg.node_id)
                    except Exception as exc:  # noqa: BLE001
                        edge_summary["hub_error"] = str(exc)
                        client = None
            else:
                client.authenticate_sandbox(daemon.cfg.node_id)

            if client is not None:
                try:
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
                except Exception as exc:  # noqa: BLE001
                    if not stay_serving:
                        raise
                    edge_summary["hub_error"] = str(exc)

                if daemon.local_api is not None and args.hub and "hub_error" not in edge_summary:
                    def _publish_pair(code: str) -> bool:
                        assert client is not None
                        client.register_pair_code(daemon.identity, code, label=daemon.cfg.node_id)
                        return True

                    daemon.local_api.on_pair_code_issued = _publish_pair
                    pair_info = daemon.local_api.issue_pair_code()
                    edge_summary["pair_code"] = pair_info["code"]
                    edge_summary["pair_hub_registered"] = pair_info["hub_registered"]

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

        pair_code = ""
        if daemon.local_api is not None and stay_serving:
            pair_code = str(daemon.local_api.issue_pair_code()["code"])

        summary_obj = {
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
            "local_api_url": daemon.local_api_url,
            "serving": stay_serving,
            "spoke": last_rep.utterance.should_speak,
            "proactive_events": [e.to_dict() for e in daemon.scheduler.event_queue],
            "edge": edge_summary,
        }
        if pair_code:
            summary_obj["pair_code"] = pair_code
        if research_summary is not None:
            summary_obj["research"] = research_summary
        print(json.dumps(summary_obj, ensure_ascii=False), flush=True)

        if stay_serving:
            stop_ev = threading.Event()

            def _handle_sig(_signum: int, _frame: object) -> None:
                stop_ev.set()

            if threading.current_thread() is threading.main_thread():
                signal.signal(signal.SIGINT, _handle_sig)
                signal.signal(signal.SIGTERM, _handle_sig)
            while not stop_ev.wait(timeout=daemon.cfg.tick_interval_sec):
                rep = daemon.tick()
                if client is not None and not args.offline:
                    try:
                        client.heartbeat(label=daemon.cfg.node_id, link_tier="webrtc_p2p", latency_ms=4.2)
                        client.publish_pulse(
                            cognitive_mode=rep.mode.value,
                            world_model_ver=daemon.cortex.world_model_ver,
                            additive_pct=float(daemon.cfg.peak_utilization_pct),
                            anchor_head_hex=daemon.dag.root_hash_hex(),
                            hlc_ms=int(time.time() * 1000),
                            genesis_status=daemon.genesis.status().to_dict() if daemon.genesis is not None else None,
                        )
                        frames = client.poll_signals()
                        for frame in frames:
                            if frame.get("signal_type") == "anchor_delta_30b":
                                raw = base64.b64decode(str(frame.get("payload_e2ee", "")))
                                daemon.merge_remote_slab(str(frame.get("from_node", "peer")), raw)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[secdogie-life] hub sync retry scheduled: {exc}", file=sys.stderr, flush=True)
    finally:
        daemon.close()
    return 0


__all__ = ["LifeConfig", "LifeDaemon", "MicroCycleReport", "PendingGoal", "main"]
