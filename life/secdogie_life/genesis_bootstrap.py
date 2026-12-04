"""Non-Blocking First-Boot Genesis Bootstrapper & Multi-Node Shard Relay (``genesis_bootstrap.py``).

Connects ``LifeDaemon`` to SecDogie's large-scale single-pass ``GenesisIngestor``:
- **Zero-Blocking First-Boot Launch**: Detects when the device lacks complete ``SDMEM001``
  shards and launches a low-priority background thread while chat & reasoning remain live.
- **Power & Quota Controls**: Battery-aware throttling (slow on battery, full speed on AC),
  instant ``pause()`` / ``resume()``, and live ``set_disk_budget_gb()``.
- **Multi-Node Cooperative Acceleration**: Deterministic domain partitioning across owned
  nodes so devices never duplicate work, plus SHA-256-verified chunked shard relay (in-process
  stream or real LAN HTTP loopback server) for zero-reparse syncing.
- **Explicit Local Directory Authorization**: Pure-local, zero-upload digestion of user-granted
  codebases/docs followed immediately by DreamCoder ``run_abstraction_sleep()``.
- **Proactive Milestone Utterances**: Pushes real shard count, slot count, disk MB/GB, RSS MB,
  and first cross-module insight into ``ProactiveUtteranceScheduler``.
"""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import socketserver
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from secdogie_citadel.cortex import (
    AnchorEncodingMode,
    MmapMemoryShard,
    MultiShardMemoryPool,
    RVQ16KQuantizer,
    ShardManifestEntry,
    sha256_file_streaming,
)

from .pulse import GenesisPulseStatus

try:
    from secdogie_training.genesis_ingestor import (  # type: ignore[import-not-found]
        BYTES_PER_GB,
        BYTES_PER_MB,
        GENESIS_DOMAIN_PLANS,
        GenesisConfig,
        GenesisIngestor,
        GenesisRunReport,
        GenesisTier,
        LocalDirectoryIngestResult,
        ShardCommitEvent,
        get_process_rss_mb,
        pull_mirror_shard,
        select_adaptive_tier,
    )

    _HAS_TRAINING = True
except ImportError:  # stripped runtime without secdogie-training installed
    BYTES_PER_GB = 1024 * 1024 * 1024
    BYTES_PER_MB = 1024 * 1024
    GENESIS_DOMAIN_PLANS = ()
    GenesisConfig = Any  # type: ignore[misc, assignment]
    GenesisIngestor = None  # type: ignore[misc, assignment]
    GenesisRunReport = Any  # type: ignore[misc, assignment]
    GenesisTier = None  # type: ignore[misc, assignment]
    LocalDirectoryIngestResult = Any  # type: ignore[misc, assignment]
    ShardCommitEvent = Any  # type: ignore[misc, assignment]
    pull_mirror_shard = None  # type: ignore[assignment]
    select_adaptive_tier = None  # type: ignore[assignment]
    _HAS_TRAINING = False

    def get_process_rss_mb() -> float:
        return 0.0


DEFAULT_DOMAINS: tuple[str, ...] = ("stem", "math", "code", "a11y")

_DOMAIN_LABELS_ZH: dict[str, str] = {
    "stem": "第一性原理 STEM",
    "math": "形式化数学",
    "code": "可验证代码 AST",
    "a11y": "零像素 OS 无障碍树",
    "local_dir": "本机授权目录",
    "mirror": "预编译镜像",
    "relay": "节点协作接力",
}


def partition_domains_for_nodes(
    node_ids: Sequence[str],
    domains: Sequence[str] = DEFAULT_DOMAINS,
) -> dict[str, tuple[str, ...]]:
    """Deterministically partition corpus domains across owned devices to eliminate duplicate work."""
    unique_nodes = sorted({str(n).strip() for n in node_ids if str(n).strip()})
    if not unique_nodes:
        return {}
    doms = [str(d).strip() for d in domains if str(d).strip()]
    buckets: dict[str, list[str]] = {n: [] for n in unique_nodes}
    for idx, dom in enumerate(doms):
        owner = unique_nodes[idx % len(unique_nodes)]
        buckets[owner].append(dom)
    return {n: tuple(v) for n, v in buckets.items()}


@dataclass(frozen=True)
class GenesisBootstrapConfig:
    """Runtime bootstrap configuration attached to ``LifeDaemon``."""

    node_id: str = "node-local"
    tier: str = "standard"  # "standard" (2–4 GB) | "frontier-full" (10–32 GB)
    basis_path: Path = Path("born/canonical_basis_16k.bin")
    manifest_path: Path = Path("born/weight_manifest.json")
    shards_dir: Path = Path("born")
    checkpoint_path: Path = Path("born/genesis_checkpoint.json")
    disk_budget_gb: float | None = None
    disk_budget_bytes: int | None = None
    shard_size_mb: int | None = None
    shard_size_bytes: int | None = None
    min_free_headroom_bytes: int | None = None
    assigned_domains: tuple[str, ...] = DEFAULT_DOMAINS
    num_subkeys: int = 256
    key_dim: int = 64
    value_dim: int = 1024
    on_battery: bool = False
    battery_sleep_s: float = 0.015
    ac_sleep_s: float = 0.0
    low_priority_io: bool = True
    max_records_per_shard: int | None = None
    mirror_shards: dict[str, list[dict[str, str]]] = field(default_factory=dict)


@dataclass(frozen=True)
class GenesisStatus:
    """Observable First-Boot Genesis state exposed to ``LifeDaemon``, ``Node``, Studio, and ``secdogie.com``."""

    state: str  # "idle" | "running" | "paused" | "completed" | "disk_guard_paused" | "budget_reached" | "unavailable"
    tier: str
    mounted_shards: int
    total_bytes: int
    total_mb: float
    total_gb: float
    disk_budget_gb: float
    total_slots: int
    active_domain: str
    encoding_mode: str
    cortical_trained: bool
    paused: bool
    on_battery: bool
    ram_rss_mb: float
    records_written: int
    pixel_fields_stripped: int
    throughput_rec_per_s: float
    throughput_mb_per_s: float
    assigned_domains: tuple[str, ...]
    completed_domains: tuple[str, ...]
    authorized_dirs: tuple[str, ...]
    needs_first_boot: bool
    resumed_from_checkpoint: bool
    last_error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "tier": self.tier,
            "mounted_shards": self.mounted_shards,
            "total_bytes": self.total_bytes,
            "total_mb": self.total_mb,
            "total_gb": self.total_gb,
            "disk_budget_gb": self.disk_budget_gb,
            "total_slots": self.total_slots,
            "active_domain": self.active_domain,
            "encoding_mode": self.encoding_mode,
            "cortical_trained": self.cortical_trained,
            "paused": self.paused,
            "on_battery": self.on_battery,
            "ram_rss_mb": self.ram_rss_mb,
            "records_written": self.records_written,
            "pixel_fields_stripped": self.pixel_fields_stripped,
            "throughput_rec_per_s": self.throughput_rec_per_s,
            "throughput_mb_per_s": self.throughput_mb_per_s,
            "assigned_domains": list(self.assigned_domains),
            "completed_domains": list(self.completed_domains),
            "authorized_dirs": list(self.authorized_dirs),
            "needs_first_boot": self.needs_first_boot,
            "resumed_from_checkpoint": self.resumed_from_checkpoint,
            "last_error": self.last_error,
        }

    def to_pulse_status(self) -> GenesisPulseStatus:
        return GenesisPulseStatus(
            shards_mounted=self.mounted_shards,
            total_mb=int(round(self.total_mb)),
            active_domain=self.active_domain,
            cortical_trained=self.cortical_trained,
            paused=self.paused,
            tier=self.tier,
        )


def _format_size(num_bytes: int) -> str:
    if num_bytes >= BYTES_PER_GB:
        return f"{num_bytes / BYTES_PER_GB:.2f} GB"
    return f"{num_bytes / BYTES_PER_MB:.1f} MB"


class GenesisBootstrapper:
    """Background, zero-blocking First-Boot Genesis manager for ``LifeDaemon``."""

    def __init__(
        self,
        config: GenesisBootstrapConfig,
        *,
        quantizer: RVQ16KQuantizer,
        pool: MultiShardMemoryPool | None = None,
        scheduler: Any = None,
        abstractions: Any = None,
        on_proactive_event: Callable[[Any], None] | None = None,
        stream_factory: Any = None,
        disk_free_fn: Callable[[Path], int] | None = None,
    ) -> None:
        self.cfg = config
        self.quantizer = quantizer
        self.pool = pool if pool is not None else MultiShardMemoryPool()
        self.scheduler = scheduler
        self.abstractions = abstractions
        self._on_proactive_event = on_proactive_event
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._state = "idle"
        self._last_error = ""
        self._last_report: Any = None
        self._started_at: float = 0.0
        self._bytes_at_start: int = 0
        self._records_at_start: int = 0
        self._announced_domains: set[str] = set()
        self._ingestor: Any = None

        if _HAS_TRAINING and GenesisIngestor is not None and self.cfg.basis_path.exists():
            tier_val = (
                GenesisTier.FRONTIER_FULL
                if str(self.cfg.tier).strip().lower() in ("frontier", "frontier-full", "frontier_full", "full")
                else GenesisTier.STANDARD
            )
            budget_b = self.cfg.disk_budget_bytes
            if budget_b is None and self.cfg.disk_budget_gb is not None:
                budget_b = int(max(0.001, float(self.cfg.disk_budget_gb)) * BYTES_PER_GB)
            shard_b = self.cfg.shard_size_bytes
            if shard_b is None and self.cfg.shard_size_mb is not None:
                shard_b = max(1, int(self.cfg.shard_size_mb)) * BYTES_PER_MB
            ing_cfg = GenesisConfig(
                basis_path=self.cfg.basis_path,
                manifest_path=self.cfg.manifest_path,
                shards_dir=self.cfg.shards_dir,
                checkpoint_path=self.cfg.checkpoint_path,
                node_id=self.cfg.node_id,
                tier=tier_val,
                disk_budget_bytes=budget_b,
                shard_size_bytes=shard_b,
                min_free_headroom_bytes=self.cfg.min_free_headroom_bytes,
                assigned_domains=tuple(self.cfg.assigned_domains),
                num_subkeys=self.cfg.num_subkeys,
                key_dim=self.cfg.key_dim,
                value_dim=self.cfg.value_dim,
                on_battery=self.cfg.on_battery,
                battery_sleep_s=self.cfg.battery_sleep_s,
                ac_sleep_s=self.cfg.ac_sleep_s,
                low_priority_io=self.cfg.low_priority_io,
                max_records_per_shard=self.cfg.max_records_per_shard,
                mirror_shards=dict(self.cfg.mirror_shards),
            )
            self._ingestor = GenesisIngestor(
                ing_cfg,
                quantizer=self.quantizer,
                pool=self.pool,
                stream_factory=stream_factory,
                on_shard_committed=self._handle_shard_committed,
                disk_free_fn=disk_free_fn,
            )
            if self._ingestor.checkpoint.completed and len(self.pool) > 0:
                self._state = "completed"
            elif self._ingestor.is_paused:
                self._state = "paused"
        else:
            self._state = "unavailable"

    @property
    def available(self) -> bool:
        return self._ingestor is not None

    def needs_first_boot(self) -> bool:
        """Return True when local device does not yet hold complete ``SDMEM001`` shards."""
        if self._ingestor is None:
            return len(self.pool) == 0
        cp = self._ingestor.checkpoint
        if len(self.pool) == 0:
            return True
        assigned = set(cp.assigned_domains or self.cfg.assigned_domains)
        done = set(cp.completed_domains)
        return not cp.completed and bool(assigned - done)

    def _emit_proactive(
        self,
        text: str,
        *,
        provenance: str,
        metadata: dict[str, Any],
    ) -> Any:
        if self.scheduler is None or not hasattr(self.scheduler, "consider"):
            return None
        _dec, ev = self.scheduler.consider(
            candidate_text=text,
            verified_milestone=True,
            provenance=provenance,
            metadata=metadata,
        )
        if ev is not None and self._on_proactive_event is not None:
            self._on_proactive_event(ev)
        return ev

    def _handle_shard_committed(self, ev: Any) -> None:
        """Emit proactive milestone utterance whenever a core domain mounts its new shard."""
        dom_label = _DOMAIN_LABELS_ZH.get(ev.domain, ev.domain)
        insight = f"；首批关联：{ev.insight_sample}" if ev.insight_sample else ""
        origin_tag = "协作/镜像接力" if ev.from_mirror_or_peer else "单遍流式写入"
        text = (
            f"诞生注入里程碑（{dom_label} · {origin_tag}）：已热挂载分片 {ev.shard_id}，"
            f"累计 {ev.total_mounted_shards} 片 / {ev.total_mounted_slots:,} 记忆槽 / "
            f"{_format_size(ev.total_mounted_bytes)}（RAM {ev.ram_rss_mb:.1f} MB，"
            f"模式 {ev.encoding_mode}）{insight}。"
        )
        self._emit_proactive(
            text,
            provenance=f"Genesis {dom_label} · {ev.total_mounted_shards} 分片",
            metadata={
                "shard_id": ev.shard_id,
                "domain": ev.domain,
                "sha256": ev.sha256,
                "disk_bytes": ev.disk_bytes,
                "occupied_slots": ev.occupied_slots,
                "total_mounted_shards": ev.total_mounted_shards,
                "total_mounted_bytes": ev.total_mounted_bytes,
                "total_mounted_slots": ev.total_mounted_slots,
                "ram_rss_mb": ev.ram_rss_mb,
                "encoding_mode": ev.encoding_mode,
                "from_mirror_or_peer": ev.from_mirror_or_peer,
            },
        )
        with self._lock:
            self._announced_domains.add(ev.domain)

    def start_background(self, *, max_shards_this_run: int | None = None) -> bool:
        """Start non-blocking background Genesis ingestion thread (returns immediately)."""
        with self._lock:
            if self._ingestor is None:
                return False
            if self._thread is not None and self._thread.is_alive():
                return False
            self._ingestor.clear_stop()
            self._state = "paused" if self._ingestor.is_paused else "running"
            self._last_error = ""
            self._started_at = time.perf_counter()
            self._bytes_at_start = self.pool.total_disk_bytes
            self._records_at_start = self._ingestor.checkpoint.total_records_written

            def _worker() -> None:
                try:
                    rep = self._ingestor.run(max_shards_this_run=max_shards_this_run)
                    with self._lock:
                        self._last_report = rep
                        self._state = rep.status
                except Exception as exc:  # noqa: BLE001
                    with self._lock:
                        self._last_error = str(exc)
                        self._state = "error"

            t = threading.Thread(
                target=_worker,
                daemon=True,
                name=f"secdogie-genesis-{self.cfg.node_id}",
            )
            self._thread = t
            t.start()
            return True

    def wait(self, timeout: float = 30.0) -> bool:
        """Wait for background thread completion (used by tests & ``--wait-genesis``)."""
        with self._lock:
            t = self._thread
        if t is None:
            return True
        t.join(timeout=timeout)
        return not t.is_alive()

    def pause(self) -> bool:
        if self._ingestor is None:
            return False
        self._ingestor.pause()
        with self._lock:
            self._state = "paused"
        return True

    def resume(self) -> bool:
        if self._ingestor is None:
            return False
        self._ingestor.resume()
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._state = "running"
            elif self.needs_first_boot():
                return self.start_background()
            else:
                self._state = "completed"
        return True

    def stop(self, *, timeout: float = 5.0) -> None:
        if self._ingestor is not None:
            self._ingestor.request_stop()
        self.wait(timeout=timeout)

    def set_power_source(self, *, on_battery: bool) -> None:
        if self._ingestor is not None:
            self._ingestor.set_on_battery(on_battery)

    def set_disk_budget_gb(self, gb: float) -> bool:
        if self._ingestor is None:
            return False
        self._ingestor.set_disk_budget_bytes(int(max(0.001, float(gb)) * BYTES_PER_GB))
        return True

    def set_disk_budget_bytes(self, num_bytes: int) -> bool:
        if self._ingestor is None:
            return False
        self._ingestor.set_disk_budget_bytes(num_bytes)
        return True

    def authorize_and_ingest_directory(
        self,
        directory: str | Path,
        *,
        max_files: int = 2000,
        run_dreamcoder_sleep: bool = True,
    ) -> tuple[Any, Any]:
        """Pure-local opt-in directory digest + immediate DreamCoder primitive extraction."""
        if self._ingestor is None:
            raise RuntimeError("GenesisIngestor is unavailable (install secdogie-training and canonical_basis_16k.bin)")
        res = self._ingestor.ingest_authorized_directory(directory, max_files=max_files)
        sleep_rep = None
        if run_dreamcoder_sleep and self.abstractions is not None and res.extracted_traces:
            for tname, ops, code in res.extracted_traces:
                self.abstractions.record_verified_trace(tname, ops, code=code, verified=True)
            sleep_rep = self.abstractions.run_abstraction_sleep()
            if sleep_rep.new_primitives:
                names = ", ".join(p.prim_id for p in sleep_rep.new_primitives[:3])
                self._emit_proactive(
                    (
                        f"本机目录 {Path(res.root_dir).name} 首批 DreamCoder 原语提炼完成："
                        f"+{len(sleep_rep.new_primitives)} 原语（{names}），"
                        f"MDL 压缩比 {sleep_rep.compression_ratio:.2f}x（纯本地零上传）。"
                    ),
                    provenance=f"本地目录抽象 · {Path(res.root_dir).name}",
                    metadata={
                        "root_dir": res.root_dir,
                        "new_primitives": [p.prim_id for p in sleep_rep.new_primitives],
                        "compression_ratio": sleep_rep.compression_ratio,
                    },
                )
        return res, sleep_rep

    # -- Multi-Node Cooperative Shard Relay (LAN / WebRTC chunked transfer + SHA-256) --

    def export_shard_inventory(self) -> list[dict[str, Any]]:
        """Return metadata inventory of locally mounted, SHA-256-verified ``SDMEM001`` shards."""
        if self._ingestor is None:
            return []
        with self._lock:
            out: list[dict[str, Any]] = []
            for item in self._ingestor.checkpoint.completed_shards:
                sp = Path(str(item.get("path", "")))
                if sp.exists():
                    out.append(
                        {
                            "shard_id": str(item["shard_id"]),
                            "domain": str(item.get("domain", "stem")),
                            "filename": sp.name,
                            "sha256": str(item["sha256"]),
                            "disk_bytes": int(item.get("disk_bytes", sp.stat().st_size)),
                            "occupied_slots": int(item.get("occupied_slots", 0)),
                            "origin_node": str(item.get("origin_node", self.cfg.node_id)),
                        }
                    )
            return out

    def missing_shards_from_inventory(self, peer_inventory: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        """Compute which peer shards this node does not yet hold (by content SHA-256)."""
        mine = {str(x["sha256"]) for x in self.export_shard_inventory()}
        return [dict(item) for item in peer_inventory if str(item.get("sha256", "")) not in mine]

    def receive_shard_stream(
        self,
        *,
        shard_id: str,
        domain: str,
        expected_sha256: str,
        chunks: Iterable[bytes],
        origin_node: str = "peer",
    ) -> Any:
        """Stream-receive a peer ``SDMEM001`` shard over LAN/WebRTC, verify SHA-256, and hot-mount."""
        if self._ingestor is None:
            raise RuntimeError("GenesisIngestor is unavailable")
        exp = expected_sha256.lower().strip()
        dest = self.cfg.shards_dir / f"{shard_id}.sdmem"
        if dest.exists() and sha256_file_streaming(dest) == exp:
            return None
        part = dest.with_name(f".{dest.name}.relay.{os.getpid()}.{threading.get_ident()}.part")
        hasher = hashlib.sha256()
        t0 = time.perf_counter()
        try:
            with part.open("wb", buffering=1024 * 1024) as fh:
                for chunk in chunks:
                    if not chunk:
                        continue
                    fh.write(chunk)
                    hasher.update(chunk)
                fh.flush()
                os.fsync(fh.fileno())
            got = hasher.hexdigest()
            if got != exp:
                part.unlink(missing_ok=True)
                raise ValueError(f"Relayed shard {shard_id} SHA-256 mismatch (deleted): expected {exp}, got {got}")
            os.replace(part, dest)
        except Exception:
            part.unlink(missing_ok=True)
            raise

        with MmapMemoryShard(dest) as sh:
            entry = ShardManifestEntry(
                path=str(dest),
                sha256=exp,
                disk_bytes=sh.disk_bytes,
                occupied_slots=sh.occupied_slots,
                virtual_slots=sh.virtual_slots,
                key_dim=sh.key_dim,
                value_dim=sh.value_dim,
                epochs_used=1,
            )
        return self._ingestor.register_and_mount_shard(
            shard_id=shard_id,
            domain=domain,
            shard_path=dest,
            entry=entry,
            sources=(f"peer_relay://{origin_node}/{shard_id}",),
            origin_node=origin_node,
            shard_elapsed_s=time.perf_counter() - t0,
            insight_sample=f"from {origin_node}",
            from_mirror_or_peer=True,
        )

    def pull_missing_shards_from_peer_url(self, base_url: str, peer_node_id: str = "peer") -> list[Any]:
        """Pull all missing SHA-256-verified ``SDMEM001`` shards from a peer LAN relay server."""
        import urllib.request

        if self._ingestor is None or pull_mirror_shard is None:
            return []
        url_root = base_url.rstrip("/")
        with urllib.request.urlopen(f"{url_root}/shards/inventory", timeout=15.0) as resp:  # noqa: S310
            inv = json.loads(resp.read().decode("utf-8")).get("shards") or []
        missing = self.missing_shards_from_inventory(inv)
        mounted: list[Any] = []
        for item in missing:
            sid = str(item["shard_id"])
            dom = str(item.get("domain", "relay"))
            sha = str(item["sha256"])
            dest = self.cfg.shards_dir / f"{sid}.sdmem"
            t0 = time.perf_counter()
            entry = pull_mirror_shard(
                f"{url_root}/shards/{sid}.sdmem",
                dest,
                expected_sha256=sha,
                timeout_s=30.0,
            )
            ev = self._ingestor.register_and_mount_shard(
                shard_id=sid,
                domain=dom,
                shard_path=dest,
                entry=entry,
                sources=(f"lan_relay://{peer_node_id}/{sid}",),
                origin_node=str(item.get("origin_node", peer_node_id)),
                shard_elapsed_s=time.perf_counter() - t0,
                insight_sample=f"LAN ← {peer_node_id}",
                from_mirror_or_peer=True,
            )
            mounted.append(ev)
        return mounted

    def sync_shards_with_peer(self, peer: GenesisBootstrapper, *, chunk_bytes: int = 1024 * 1024) -> tuple[int, int]:
        """Bidirectional chunked SHA-256 shard relay between two cooperative owned nodes."""
        if self._ingestor is None or peer._ingestor is None:
            return 0, 0

        def _iter_file(path: Path) -> Iterable[bytes]:
            with path.open("rb") as fh:
                while True:
                    buf = fh.read(chunk_bytes)
                    if not buf:
                        break
                    yield buf

        def _transfer(src: GenesisBootstrapper, dst: GenesisBootstrapper) -> int:
            missing = dst.missing_shards_from_inventory(src.export_shard_inventory())
            count = 0
            for item in missing:
                sp = src.cfg.shards_dir / str(item["filename"])
                if not sp.exists():
                    continue
                ev = dst.receive_shard_stream(
                    shard_id=str(item["shard_id"]),
                    domain=str(item["domain"]),
                    expected_sha256=str(item["sha256"]),
                    chunks=_iter_file(sp),
                    origin_node=str(item.get("origin_node", src.cfg.node_id)),
                )
                if ev is not None:
                    count += 1
            return count

        to_self = _transfer(peer, self)
        to_peer = _transfer(self, peer)
        return to_self, to_peer

    def start_lan_relay_server(self, host: str = "127.0.0.1", port: int = 0) -> tuple[socketserver.TCPServer, str]:
        """Start a lightweight read-only LAN HTTP shard relay serving verified ``.sdmem`` files."""
        bootstrapper = self

        class _RelayHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:
                if self.path == "/shards/inventory":
                    body = json.dumps(
                        {"node_id": bootstrapper.cfg.node_id, "shards": bootstrapper.export_shard_inventory()}
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path.startswith("/shards/") and self.path.endswith(".sdmem"):
                    fname = Path(self.path[len("/shards/") :]).name
                    inv = {x["filename"]: x for x in bootstrapper.export_shard_inventory()}
                    if fname not in inv:
                        self.send_error(404)
                        return
                    fpath = bootstrapper.cfg.shards_dir / fname
                    size = fpath.stat().st_size
                    range_hdr = self.headers.get("Range", "")
                    start = 0
                    status_code = 200
                    if range_hdr.startswith("bytes=") and range_hdr.endswith("-"):
                        try:
                            start = max(0, min(size, int(range_hdr[6:-1])))
                            status_code = 206
                        except ValueError:
                            start = 0
                    self.send_response(status_code)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Accept-Ranges", "bytes")
                    if status_code == 206:
                        self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
                    self.send_header("Content-Length", str(size - start))
                    self.end_headers()
                    with fpath.open("rb") as fh:
                        fh.seek(start)
                        while True:
                            chunk = fh.read(512 * 1024)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                    return
                self.send_error(404)

        class _ThreadedHTTP(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        srv = _ThreadedHTTP((host, port), _RelayHandler)
        bound_host, bound_port = srv.server_address
        t = threading.Thread(target=srv.serve_forever, daemon=True, name=f"secdogie-relay-{bound_port}")
        t.start()
        return srv, f"http://{bound_host}:{bound_port}"

    def status(self) -> GenesisStatus:
        """Return live thread-safe ``GenesisStatus`` snapshot (zero lock contention)."""
        total_b = self.pool.total_disk_bytes
        total_slots = self.pool.total_occupied_slots
        enc = self.quantizer.encoding_mode.value
        trained = self.quantizer.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED
        rss = get_process_rss_mb()

        with self._lock:
            state = self._state
            err = self._last_error
            rep = self._last_report
            started = self._started_at
            b0 = self._bytes_at_start
            r0 = self._records_at_start

        if self._ingestor is None:
            return GenesisStatus(
                state=state,
                tier=self.cfg.tier,
                mounted_shards=len(self.pool),
                total_bytes=total_b,
                total_mb=round(total_b / BYTES_PER_MB, 2),
                total_gb=round(total_b / BYTES_PER_GB, 4),
                disk_budget_gb=round(float(self.cfg.disk_budget_gb or 3.0), 3),
                total_slots=total_slots,
                active_domain="idle",
                encoding_mode=enc,
                cortical_trained=trained,
                paused=False,
                on_battery=self.cfg.on_battery,
                ram_rss_mb=rss,
                records_written=0,
                pixel_fields_stripped=0,
                throughput_rec_per_s=0.0,
                throughput_mb_per_s=0.0,
                assigned_domains=tuple(self.cfg.assigned_domains),
                completed_domains=(),
                authorized_dirs=(),
                needs_first_boot=len(self.pool) == 0,
                resumed_from_checkpoint=False,
                last_error=err,
            )

        cp = self._ingestor.checkpoint
        if rep is not None and state != "running":
            rec_s = float(rep.throughput_rec_per_s)
            mb_s = float(rep.throughput_mb_per_s)
        elif started > 0.0:
            dt = max(1e-3, time.perf_counter() - started)
            rec_s = round(max(0, cp.total_records_written - r0) / dt, 1)
            mb_s = round((max(0, total_b - b0) / BYTES_PER_MB) / dt, 3)
        else:
            rec_s = 0.0
            mb_s = 0.0

        return GenesisStatus(
            state="paused" if self._ingestor.is_paused else state,
            tier=cp.tier,
            mounted_shards=len(self.pool),
            total_bytes=total_b,
            total_mb=round(total_b / BYTES_PER_MB, 2),
            total_gb=round(total_b / BYTES_PER_GB, 4),
            disk_budget_gb=round(self._ingestor.disk_budget_bytes / BYTES_PER_GB, 4),
            total_slots=total_slots,
            active_domain=cp.active_domain,
            encoding_mode=enc,
            cortical_trained=trained,
            paused=self._ingestor.is_paused,
            on_battery=self._ingestor.on_battery,
            ram_rss_mb=rss,
            records_written=int(cp.total_records_written),
            pixel_fields_stripped=int(cp.pixel_fields_stripped),
            throughput_rec_per_s=rec_s,
            throughput_mb_per_s=mb_s,
            assigned_domains=tuple(cp.assigned_domains),
            completed_domains=tuple(cp.completed_domains),
            authorized_dirs=tuple(cp.authorized_dirs),
            needs_first_boot=self.needs_first_boot(),
            resumed_from_checkpoint=bool(self._ingestor.resumed_from_checkpoint),
            last_error=err,
        )

    def close(self) -> None:
        self.stop(timeout=5.0)
        self.pool.close_all()


__all__ = [
    "DEFAULT_DOMAINS",
    "GenesisBootstrapConfig",
    "GenesisBootstrapper",
    "GenesisStatus",
    "partition_domains_for_nodes",
]
