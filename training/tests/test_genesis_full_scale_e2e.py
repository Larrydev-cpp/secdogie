"""Full-Scale First-Boot Genesis Streaming Ingestion & Stress E2E Suite.

Validates every production guarantee using real multi-shard ``SDMEM001`` v2 files
(including a >= 16 MB multi-shard ``mmap`` RAM-peak & throughput benchmark):
1. Adaptive capacity tier selection (``standard`` 2–4 GB default vs ``frontier-full`` 10–32 GB)
   and fail-closed anti-disk-explosion headroom guard.
2. First-Boot ``LifeDaemon(auto_genesis=True)`` zero-blocking background launch + live concurrent
   dialogue + fail-closed zero-pixel ``AgentNet`` screenshot stripping + ``CORTICAL_TRAINED``
   hot-mount + ``ProactiveUtteranceScheduler`` milestone utterances + ``StatePulse`` <= 160 B.
3. Forced mid-run interruption + orphaned ``.part`` crash cleanup + exact lossless checkpoint resume
   with zero duplicate shards.
4. Multi-shard ``mmap`` peak memory verification (>= 16 MB mapped on disk, < 2 MB Python heap delta!)
   and real measured write/query throughput (records/s & MB/s).
5. Pre-compiled mirror SHA-256 fail-closed tamper rejection + two-node cooperative domain partitioning
   & real local LAN HTTP + chunked shard relay.
6. Explicit local authorized directory zero-upload digest (skipping ``.env`` / ``.key`` secrets),
   immediate DreamCoder ``AbstractionLibrary`` sleep, and ``secdogie-life --genesis frontier-full
   --disk-budget-gb 16`` CLI verification.

Run with ``pytest training/tests/test_genesis_full_scale_e2e.py -v -s`` to print real metrics.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import tracemalloc
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from secdogie_citadel.cortex import (
    AnchorEncodingMode,
    MultiShardMemoryPool,
    sha256_file_streaming,
)
from secdogie_identity import Allowlist, Identity
from secdogie_life import (
    STATE_PULSE_MAX_BYTES,
    GenesisBootstrapConfig,
    LifeConfig,
    LifeDaemon,
    StatePulse,
    partition_domains_for_nodes,
)
from secdogie_training import (
    GenesisConfig,
    GenesisIngestor,
    GenesisTier,
    StreamRecord,
    get_process_rss_mb,
    normalize_streaming_row,
    pull_mirror_shard,
    select_adaptive_tier,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
BASIS_PATH = REPO_ROOT / "born" / "canonical_basis_16k.bin"
MANIFEST_SRC = REPO_ROOT / "born" / "weight_manifest.json"
GB = 1024 * 1024 * 1024
MB = 1024 * 1024


def _copy_base_manifest(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(MANIFEST_SRC.read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def _synthetic_stream_factory(
    *,
    max_per_domain: int = 800,
    include_forbidden_pixels: bool = True,
    delay_every_n: int = 0,
    delay_s: float = 0.0,
):
    """Deterministic zero-network streaming factory yielding realistic high-density domain rows."""

    def _iter_domain(domain: str, start_cursor: int) -> Iterator[tuple[int, int, StreamRecord]]:
        byte_off = start_cursor * 220
        for idx in range(start_cursor, max_per_domain):
            if delay_every_n and idx > start_cursor and idx % delay_every_n == 0:
                time.sleep(delay_s)
            if domain == "a11y":
                raw: dict[str, Any] = {
                    "id": f"a11y_traj_{idx:05d}",
                    "goal": f"toggle_panel_{idx % 37}_step_{idx}",
                    "a11y_before": f"Window(IDE_{idx % 9}) > ToolBar > Button(Run_{idx}, enabled=true)",
                    "action": f"InvokePattern.Invoke(Button(Run_{idx}))",
                    "a11y_after": f"Window(IDE_{idx % 9}) > StatusBar(Passed_{idx})",
                }
                if include_forbidden_pixels:
                    raw["screenshot"] = "data:image/png;base64,FORBIDDEN_GENESIS_PIXEL_BLOB"
                    raw["pixels"] = [255, 128, 0]
                src = "xlangai/AgentNet"
            elif domain == "math":
                raw = {
                    "id": f"math_thm_{idx:05d}",
                    "title": f"Theorem_Noether_Group_{idx}",
                    "proof": (
                        f"Given differentiable invariant action L_{idx} and subgroup H_{idx % 17} <= G, "
                        f"coset partition implies conservation law J_{idx} with modulus p={idx * 2 + 3}."
                    ),
                }
                src = "LLM360/MegaMath"
            elif domain == "code":
                raw = {
                    "id": f"code_ast_{idx:05d}",
                    "symbol": f"module_{idx % 23}.verify_shard_{idx}",
                    "code": (
                        f"def verify_shard_{idx}(buf: bytes, digest: str) -> bool:\n"
                        f"    return sha256(buf) == digest and len(buf) >= {idx + 64}\n"
                    ),
                }
                src = "nvidia/OpenCodeReasoning-2"
            else:
                tag_a = f"ax{(idx * 2654435761) & 0xFFFF:04x}"
                tag_b = f"op{(idx * 40503 + 17) & 0xFFFF:04x}"
                tag_c = f"eq{(idx * 12289 + 97) & 0xFFFF:04x}"
                raw = {
                    "id": f"stem_law_{idx:05d}",
                    "title": f"Law_{tag_a}_{tag_b}_{idx}",
                    "text": (
                        f"Entropy relation {tag_a} {tag_b} {tag_c} case_{idx}: "
                        f"k={idx % 64 + 1} bits dissipate k_B*T*ln2 heat across S_{idx}."
                    ),
                }
                src = "HuggingFaceFW/fineweb-edu"

            rec = normalize_streaming_row(domain, src, raw, seq=idx)
            assert rec is not None
            byte_off += rec.raw_bytes_len
            yield idx + 1, byte_off, rec

    return _iter_domain


def test_adaptive_tier_selection_and_anti_disk_explosion_guard(tmp_path: Path) -> None:
    """Standard defaults to 2–4 GB, Frontier Full scales to 10–32 GB, low free disk pauses fail-closed."""
    # Standard Genesis (auto / first-boot default — NEVER toy MB mode!)
    d_std_small = select_adaptive_tier(tmp_path, requested_tier="auto", free_bytes_override=8 * GB, total_bytes_override=128 * GB)
    d_std_mid = select_adaptive_tier(tmp_path, requested_tier="auto", free_bytes_override=24 * GB, total_bytes_override=256 * GB)
    d_std_big = select_adaptive_tier(tmp_path, requested_tier="standard", free_bytes_override=80 * GB, total_bytes_override=512 * GB)
    assert d_std_small.tier is GenesisTier.STANDARD
    assert d_std_small.selected_budget_bytes == 2 * GB
    assert d_std_mid.selected_budget_bytes == 3 * GB
    assert d_std_big.selected_budget_bytes == 4 * GB
    assert d_std_mid.shard_size_bytes == 256 * MB

    # Frontier Full (10–32 GB expansion tier)
    d_ff_10 = select_adaptive_tier(tmp_path, requested_tier="frontier-full", free_bytes_override=24 * GB, total_bytes_override=512 * GB)
    d_ff_16 = select_adaptive_tier(tmp_path, requested_tier="frontier-full", free_bytes_override=64 * GB, total_bytes_override=512 * GB)
    d_ff_32 = select_adaptive_tier(tmp_path, requested_tier="frontier-full", free_bytes_override=200 * GB, total_bytes_override=1024 * GB)
    assert d_ff_10.tier is GenesisTier.FRONTIER_FULL
    assert d_ff_10.selected_budget_bytes == 10 * GB
    assert d_ff_16.selected_budget_bytes == 16 * GB
    assert d_ff_32.selected_budget_bytes == 32 * GB
    assert d_ff_16.shard_size_bytes == 512 * MB

    # Anti-disk-explosion guard: free SSD below headroom pauses fail-closed without writing shards
    d_low = select_adaptive_tier(tmp_path, requested_tier="standard", free_bytes_override=1 * GB, total_bytes_override=64 * GB)
    assert d_low.headroom_ok is False
    assert d_low.selected_budget_bytes == 0

    shards_dir = tmp_path / "low_disk_born"
    manifest = _copy_base_manifest(shards_dir / "weight_manifest.json")
    ing = GenesisIngestor(
        GenesisConfig(
            basis_path=BASIS_PATH,
            manifest_path=manifest,
            shards_dir=shards_dir,
            checkpoint_path=shards_dir / "genesis_checkpoint.json",
            disk_budget_bytes=4 * MB,
            shard_size_bytes=512 * 1024,
            min_free_headroom_bytes=2 * GB,
        ),
        stream_factory=_synthetic_stream_factory(max_per_domain=100),
        disk_free_fn=lambda _p: 1 * GB,  # strictly below 2 GB safety reserve
    )
    try:
        rep = ing.run()
        assert rep.status == "disk_guard_paused"
        assert rep.shards_written_this_run == 0
        assert list(shards_dir.glob("*.sdmem")) == []
    finally:
        ing.pool.close_all()


def test_first_boot_auto_genesis_non_blocking_dialogue_and_zero_pixel(tmp_path: Path) -> None:
    """First-Boot auto-launch is non-blocking, allows live dialogue, strips pixels, and emits milestones."""
    shards_dir = tmp_path / "born"
    state_dir = tmp_path / "life"
    manifest = _copy_base_manifest(shards_dir / "weight_manifest.json")

    gcfg = GenesisBootstrapConfig(
        node_id="node-first-boot",
        tier="standard",
        basis_path=BASIS_PATH,
        manifest_path=manifest,
        shards_dir=shards_dir,
        checkpoint_path=shards_dir / "genesis_checkpoint.json",
        disk_budget_bytes=2 * MB,
        shard_size_bytes=220 * 1024,
        min_free_headroom_bytes=16 * MB,
        num_subkeys=128,
        key_dim=64,
        value_dim=512,
        low_priority_io=False,
    )

    ident = Identity.generate()
    t_boot = time.perf_counter()
    daemon = LifeDaemon(
        LifeConfig(
            node_id="node-first-boot",
            state_dir=state_dir,
            key_count=64,
            top_k=4,
            auto_genesis=True,
            genesis_config=gcfg,
        ),
        identity=ident,
        genesis_stream_factory=_synthetic_stream_factory(
            max_per_domain=600,
            include_forbidden_pixels=True,
            delay_every_n=25,
            delay_s=0.002,
        ),
    )
    boot_ms = (time.perf_counter() - t_boot) * 1000.0
    try:
        # Zero-blocking startup (returns right away while background thread ingests)
        assert boot_ms < 1500.0
        # Live dialogue works immediately even while Genesis is running in background!
        chat_rep = daemon.tick(human_input="你好，正在初始化吗？")
        assert chat_rep.utterance.should_speak is True
        assert chat_rep.pulse.genesis_status is not None
        wire = chat_rep.pulse.pack_wire()
        assert len(wire) <= STATE_PULSE_MAX_BYTES
        assert len(wire) <= 160
        unpacked = StatePulse.unpack_wire(wire)
        assert unpacked == chat_rep.pulse
        assert unpacked.verify(ident.did, Allowlist({ident.did})) is True

        # Exercise pause / resume / power source / live budget bump safely
        assert daemon.pause_genesis() is True
        assert daemon.genesis_status().paused is True
        daemon.set_genesis_power_source(on_battery=True)
        daemon.set_genesis_power_source(on_battery=False)
        assert daemon.set_genesis_disk_budget_gb(0.004) is True  # bump budget to ~4 MB
        assert daemon.resume_genesis() is True

        assert daemon.genesis is not None
        assert daemon.genesis.wait(timeout=30.0) is True

        st = daemon.genesis_status()
        assert st.mounted_shards >= 4
        assert st.cortical_trained is True
        assert st.encoding_mode == AnchorEncodingMode.CORTICAL_TRAINED.value
        assert daemon.quantizer.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED
        assert st.pixel_fields_stripped > 0
        assert set(st.completed_domains) == {"stem", "math", "code", "a11y"}

        # Verify manifest atomically registered all mounted shards with valid streaming SHA-256
        mdata = json.loads(manifest.read_text(encoding="utf-8"))
        mounted_entries = [x for x in mdata["external_shards"] if x.get("status") == "mounted"]
        assert len(mounted_entries) == st.mounted_shards
        for item in mounted_entries:
            sp = shards_dir / Path(item["path"]).name
            assert sp.exists()
            assert sha256_file_streaming(sp) == item["sha256"]
            assert item["epochs_used"] == 1

        # Red Line R3: ZERO forbidden screenshot/pixel blob in ANY shard or JSON artifact!
        for artifact in shards_dir.iterdir():
            if artifact.is_file():
                assert b"FORBIDDEN_GENESIS_PIXEL_BLOB" not in artifact.read_bytes()

        # Verify live hot-mounted query hits real ingested record
        q_hit = daemon.query_memory_pool(
            "math Theorem_Noether_Group_0 Given differentiable invariant action L_0 and subgroup H_0 <= G, "
            "coset partition implies conservation law J_0 with modulus p=3.",
            top_k=5,
            probe_k=8,
        )
        assert q_hit.hits
        assert any(h.concept_id == "math_thm_00000" for h in q_hit.hits)

        # Verify ProactiveUtteranceScheduler received genuine milestone announcements
        evs = [e.to_dict() for e in daemon.scheduler.event_queue]
        milestones = [e for e in evs if e["trigger"] == "verified_milestone" and "诞生注入里程碑" in e["utterance"]]
        assert len(milestones) >= 4
        assert any("RAM" in e["utterance"] and "记忆槽" in e["utterance"] for e in milestones)

        # Final pulse reflects live CORTICAL_TRAINED & mounted shards within <= 160 B
        final_tick = daemon.tick()
        assert final_tick.pulse.genesis_status is not None
        assert final_tick.pulse.genesis_status.shards_mounted == st.mounted_shards
        assert final_tick.pulse.genesis_status.cortical_trained is True
        assert len(final_tick.pulse.pack_wire()) <= 160

        print(
            f"\n[GENESIS 1 | First-Boot Live] boot={boot_ms:.1f}ms | shards={st.mounted_shards} | "
            f"slots={st.total_slots:,} | disk={st.total_mb:.2f} MB | pixels_stripped={st.pixel_fields_stripped} | "
            f"milestones={len(milestones)} | pulse_wire={len(final_tick.pulse.pack_wire())}B | mode={st.encoding_mode}"
        )
    finally:
        daemon.close()


def test_forced_interrupt_orphan_cleanup_and_exact_lossless_resume(tmp_path: Path) -> None:
    """Forced interruption + orphan .part crash file -> restart cleans up and resumes losslessly."""
    shards_dir = tmp_path / "resume_born"
    manifest = _copy_base_manifest(shards_dir / "weight_manifest.json")
    cp_path = shards_dir / "genesis_checkpoint.json"
    stream_fn = _synthetic_stream_factory(max_per_domain=1500, include_forbidden_pixels=True)

    cfg = GenesisConfig(
        basis_path=BASIS_PATH,
        manifest_path=manifest,
        shards_dir=shards_dir,
        checkpoint_path=cp_path,
        node_id="node-resume",
        tier=GenesisTier.STANDARD,
        disk_budget_bytes=2 * MB,
        shard_size_bytes=120 * 1024,  # 2 shards (~240 KB) interrupts strictly mid-domain inside stem!
        min_free_headroom_bytes=16 * MB,
        num_subkeys=128,
        key_dim=64,
        value_dim=512,
        low_priority_io=False,
    )

    # Run 1: forcefully interrupt right after 2 shards (mid-domain inside stem!)
    ing1 = GenesisIngestor(cfg, stream_factory=stream_fn)
    try:
        rep1 = ing1.run(max_shards_this_run=2)
        assert rep1.status == "interrupted"
        assert rep1.shards_written_this_run == 2
        assert rep1.shards_mounted == 2
        assert rep1.encoding_mode == AnchorEncodingMode.CORTICAL_TRAINED.value
        assert rep1.resumed_from_checkpoint is False
        first_two_ids = list(ing1.pool.mounted_ids)
        saved_cursor_1 = ing1.checkpoint.record_cursor
        saved_domain_1 = ing1.checkpoint.active_domain
        saved_bytes_1 = ing1.checkpoint.source_byte_offset
        assert saved_cursor_1 > 0 and saved_bytes_1 > 0
    finally:
        ing1.pool.close_all()

    # Simulate dirty crash artifact left mid-shard during power loss
    orphan_part = shards_dir / ".genesis_stem_9999.sdmem.rows.crash.part"
    orphan_part.write_bytes(b"PARTIAL_UNCOMMITTED_CRASH_DATA")
    assert orphan_part.exists()

    # Run 2: brand-new GenesisIngestor restores from checkpoint, cleans orphan, finishes seamlessly
    ing2 = GenesisIngestor(cfg, stream_factory=stream_fn)
    try:
        assert ing2.resumed_from_checkpoint is True
        assert not orphan_part.exists(), "Orphaned mid-shard .part file must be cleaned on boot!"
        assert len(ing2.pool) == 2
        assert list(ing2.pool.mounted_ids) == first_two_ids
        assert ing2.quantizer.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED

        rep2 = ing2.run()
        assert rep2.status in ("completed", "budget_reached")
        assert rep2.resumed_from_checkpoint is True
        assert rep2.shards_mounted > 2
        assert rep2.shards_mounted == 2 + rep2.shards_written_this_run
        # No duplicate shard IDs or duplicate SHA-256 commits
        shard_ids = [s["shard_id"] for s in ing2.checkpoint.completed_shards]
        assert len(shard_ids) == len(set(shard_ids))
        assert set(first_two_ids).issubset(set(shard_ids))

        print(
            f"\n[GENESIS 2 | Crash Resume] interrupted_at=({saved_domain_1}, cursor={saved_cursor_1}, "
            f"byte_off={saved_bytes_1}) | orphan_cleaned=True | pre_shards=2 -> final_shards={rep2.shards_mounted} | "
            f"total_slots={rep2.total_slots_mounted:,} | disk={rep2.total_disk_bytes/MB:.2f} MB | duplicates=0"
        )
    finally:
        ing2.pool.close_all()


def test_multi_shard_mmap_peak_memory_and_throughput_stress(tmp_path: Path) -> None:
    """Stress test: write >= 16 MB across 8+ real SDMEM001 v2 shards; mmap mount keeps Python heap < 2 MB."""
    shards_dir = tmp_path / "stress_born"
    manifest = _copy_base_manifest(shards_dir / "weight_manifest.json")

    # value_dim=4096 packs 4096 1.58-bit ternary weights into 820 B (5-in-1 Base-3) -> ~920 B/row!
    cfg = GenesisConfig(
        basis_path=BASIS_PATH,
        manifest_path=manifest,
        shards_dir=shards_dir,
        checkpoint_path=shards_dir / "genesis_checkpoint.json",
        node_id="node-stress",
        tier=GenesisTier.FRONTIER_FULL,
        disk_budget_bytes=18 * MB,
        shard_size_bytes=2 * MB + 128 * 1024,  # ~2.125 MB per shard -> 8–9 real shards
        min_free_headroom_bytes=32 * MB,
        num_subkeys=128,
        key_dim=64,
        value_dim=4096,
        low_priority_io=False,
    )
    ing = GenesisIngestor(cfg, stream_factory=_synthetic_stream_factory(max_per_domain=8000, include_forbidden_pixels=False))
    try:
        rep = ing.run()
        assert rep.shards_mounted >= 8
        assert rep.total_disk_bytes >= 16 * MB
        committed_info = list(ing.checkpoint.completed_shards)
    finally:
        ing.pool.close_all()

    # Measure Python heap overhead when mounting ALL >= 16 MB of SDMEM001 v2 shards simultaneously
    rss_before = get_process_rss_mb()
    tracemalloc.start()
    snap_base, _ = tracemalloc.get_traced_memory()
    pool = MultiShardMemoryPool()
    try:
        t_mount = time.perf_counter()
        for info in committed_info:
            pool.mount_shard(
                str(info["shard_id"]),
                Path(str(info["path"])),
                expected_sha256=str(info["sha256"]),
                domain=str(info["domain"]),
            )
        mount_ms = (time.perf_counter() - t_mount) * 1000.0
        heap_mounted, heap_peak = tracemalloc.get_traced_memory()
        heap_delta_mb = (heap_mounted - snap_base) / MB
        tracemalloc.stop()

        # Run 12 real cross-shard queries touching ONLY candidate mmap pages (uninstrumented speed)
        queries = []
        for i in range(0, 12):
            tag_a = f"ax{(i * 2654435761) & 0xFFFF:04x}"
            tag_b = f"op{(i * 40503 + 17) & 0xFFFF:04x}"
            tag_c = f"eq{(i * 12289 + 97) & 0xFFFF:04x}"
            qtxt = (
                f"stem Law_{tag_a}_{tag_b}_{i} Entropy relation {tag_a} {tag_b} {tag_c} case_{i}: "
                f"k={i % 64 + 1} bits dissipate k_B*T*ln2 heat across S_{i}."
            )
            queries.append((f"stem_law_{i:05d}", qtxt))
        t_q = time.perf_counter()
        hits_ok = 0
        for cid, qtxt in queries:
            res = pool.query_text(qtxt, top_k=5, probe_k=8)
            if any(h.concept_id == cid for h in res.hits):
                hits_ok += 1
        q_avg_ms = ((time.perf_counter() - t_q) * 1000.0) / len(queries)
        rss_after = get_process_rss_mb()
    finally:
        pool.close_all()
        if tracemalloc.is_tracing():
            tracemalloc.stop()

    total_disk_mb = rep.total_disk_bytes / MB
    assert hits_ok >= 11, f"Expected >=11/12 multi-shard mmap hits, got {hits_ok}/12"
    # Key memory-bound assertion: mounting >=16 MB of SDMEM001 v2 shards consumes < 2.0 MB Python heap!
    assert heap_delta_mb < 2.0, f"Expected mmap mounted Python heap delta < 2.0 MB for {total_disk_mb:.1f} MB shards, got {heap_delta_mb:.2f} MB"

    print(
        f"\n[GENESIS 3 | Multi-Shard mmap Stress] shards={rep.shards_mounted} | disk={total_disk_mb:.2f} MB | "
        f"slots={rep.total_slots_mounted:,} | write={rep.throughput_rec_per_s:.0f} rec/s ({rep.throughput_mb_per_s:.2f} MB/s) | "
        f"sha256_mount={mount_ms:.1f}ms | python_heap_delta={heap_delta_mb:.3f} MB (vs {total_disk_mb:.2f} MB disk = "
        f"{heap_delta_mb / total_disk_mb * 100:.2f}%) | heap_peak={(heap_peak - snap_base)/MB:.2f} MB | "
        f"rss={rss_before:.1f}->{rss_after:.1f} MB | query_avg={q_avg_ms:.2f}ms | recall={hits_ok}/12"
    )


def test_mirror_pull_sha256_fail_closed_and_two_node_lan_shard_relay(tmp_path: Path) -> None:
    """Two nodes partition domains without overlap, then exchange SHA-256-verified shards via LAN HTTP & stream."""
    part = partition_domains_for_nodes(["node-alpha", "node-beta"])
    assert set(part["node-alpha"]).isdisjoint(set(part["node-beta"]))
    assert set(part["node-alpha"]) | set(part["node-beta"]) == {"stem", "math", "code", "a11y"}

    dir_a, dir_b = tmp_path / "alpha_born", tmp_path / "beta_born"
    man_a = _copy_base_manifest(dir_a / "weight_manifest.json")
    man_b = _copy_base_manifest(dir_b / "weight_manifest.json")
    stream_fn = _synthetic_stream_factory(max_per_domain=300, include_forbidden_pixels=True)

    daemon_a = LifeDaemon(
        LifeConfig(
            node_id="node-alpha",
            state_dir=tmp_path / "alpha_life",
            key_count=64,
            top_k=4,
            genesis_config=GenesisBootstrapConfig(
                node_id="node-alpha",
                basis_path=BASIS_PATH,
                manifest_path=man_a,
                shards_dir=dir_a,
                checkpoint_path=dir_a / "genesis_checkpoint.json",
                disk_budget_bytes=1 * MB,
                shard_size_bytes=220 * 1024,
                min_free_headroom_bytes=16 * MB,
                assigned_domains=part["node-alpha"],
                num_subkeys=128,
                key_dim=64,
                value_dim=512,
                low_priority_io=False,
            ),
        ),
        genesis_stream_factory=stream_fn,
    )
    daemon_b = LifeDaemon(
        LifeConfig(
            node_id="node-beta",
            state_dir=tmp_path / "beta_life",
            key_count=64,
            top_k=4,
            genesis_config=GenesisBootstrapConfig(
                node_id="node-beta",
                basis_path=BASIS_PATH,
                manifest_path=man_b,
                shards_dir=dir_b,
                checkpoint_path=dir_b / "genesis_checkpoint.json",
                disk_budget_bytes=1 * MB,
                shard_size_bytes=220 * 1024,
                min_free_headroom_bytes=16 * MB,
                assigned_domains=part["node-beta"],
                num_subkeys=128,
                key_dim=64,
                value_dim=512,
                low_priority_io=False,
            ),
        ),
        genesis_stream_factory=stream_fn,
    )
    srv = None
    try:
        assert daemon_a.genesis is not None and daemon_b.genesis is not None
        daemon_a.genesis.start_background()
        daemon_b.genesis.start_background()
        assert daemon_a.genesis.wait(timeout=30.0)
        assert daemon_b.genesis.wait(timeout=30.0)

        inv_a = daemon_a.genesis.export_shard_inventory()
        inv_b = daemon_b.genesis.export_shard_inventory()
        assert inv_a and inv_b
        shas_a = {x["sha256"] for x in inv_a}
        shas_b = {x["sha256"] for x in inv_b}
        assert shas_a.isdisjoint(shas_b), "Cooperative nodes must digest disjoint domains!"

        # 1. Beta pulls Alpha's shards via REAL loopback HTTP LAN relay (with SHA-256 verification)
        srv, relay_url = daemon_a.genesis.start_lan_relay_server()
        pulled = daemon_b.genesis.pull_missing_shards_from_peer_url(relay_url, peer_node_id="node-alpha")
        assert len(pulled) == len(inv_a)

        # 2. Alpha pulls Beta's shards via chunked bidirectional peer sync (zero duplicate re-send to Beta!)
        to_a, to_b = daemon_a.sync_shards_with_peer(daemon_b)
        assert to_a == len(inv_b)
        assert to_b == 0

        final_shas_a = {x["sha256"] for x in daemon_a.genesis.export_shard_inventory()}
        final_shas_b = {x["sha256"] for x in daemon_b.genesis.export_shard_inventory()}
        assert final_shas_a == final_shas_b == (shas_a | shas_b)

        # 3. Fail-closed mirror pull on 1-bit tampered file
        sample_shard = dir_a / inv_a[0]["filename"]
        bad_src = tmp_path / "tampered_mirror.sdmem"
        raw = bytearray(sample_shard.read_bytes())
        raw[len(raw) // 2] ^= 0x01
        bad_src.write_bytes(bytes(raw))
        bad_dst = tmp_path / "should_not_exist.sdmem"
        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            pull_mirror_shard(bad_src.as_uri(), bad_dst, expected_sha256=inv_a[0]["sha256"])
        assert not bad_dst.exists()

        print(
            f"\n[GENESIS 4 | Multi-Node Relay] alpha_doms={part['node-alpha']} ({len(inv_a)} sh) + "
            f"beta_doms={part['node-beta']} ({len(inv_b)} sh) -> synced_union={len(final_shas_a)} sh | "
            f"tamper_rejected=PASS"
        )
    finally:
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        daemon_a.close()
        daemon_b.close()


def test_authorized_local_directory_digest_dreamcoder_and_cli_smoke(tmp_path: Path) -> None:
    """Explicit local directory ingest skips secrets, runs DreamCoder sleep, and CLI flags parse cleanly."""
    proj = tmp_path / "user_project"
    proj.mkdir()
    # Repeated AST structures across 4 real Python files so DreamCoder distills compound primitives
    for i in range(4):
        (proj / f"handler_{i}.py").write_text(
            f"def process_{i}(items):\n"
            f"    try:\n"
            f"        for x in items:\n"
            f"            if x > 0:\n"
            f"                assert x < 1000\n"
            f"        return [v * 2 for v in items if v > 0]\n"
            f"    except ValueError:\n"
            f"        raise\n",
            encoding="utf-8",
        )
    (proj / "README.md").write_text("# Private Local Project\nAll data stays strictly on-device.\n", encoding="utf-8")
    # Secret files that MUST be skipped fail-closed!
    (proj / "secrets.env").write_text("OPENAI_API_KEY=sk-MUST-NEVER-BE-INGESTED\n", encoding="utf-8")
    (proj / "private.key").write_text("PRIVATE-KEY-MUST-NEVER-BE-INGESTED\n", encoding="utf-8")

    shards_dir = tmp_path / "local_born"
    manifest = _copy_base_manifest(shards_dir / "weight_manifest.json")
    daemon = LifeDaemon(
        LifeConfig(
            node_id="node-local-dir",
            state_dir=tmp_path / "local_life",
            key_count=64,
            top_k=4,
            genesis_config=GenesisBootstrapConfig(
                node_id="node-local-dir",
                basis_path=BASIS_PATH,
                manifest_path=manifest,
                shards_dir=shards_dir,
                checkpoint_path=shards_dir / "genesis_checkpoint.json",
                min_free_headroom_bytes=16 * MB,
                num_subkeys=128,
                key_dim=64,
                value_dim=512,
                low_priority_io=False,
            ),
        )
    )
    try:
        res, sleep_rep = daemon.authorize_and_ingest_directory(proj)
        assert res.files_scanned == 5  # 4 .py + README.md
        assert res.files_skipped_secret == 2  # secrets.env + private.key
        assert res.records_written == 5
        assert res.shard_event is not None
        assert daemon.quantizer.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED
        assert sleep_rep is not None
        assert len(sleep_rep.new_primitives) >= 1
        assert sleep_rep.compression_ratio > 1.2

        # Confirm zero secret bytes leaked into any shard or manifest
        for f in shards_dir.iterdir():
            if f.is_file():
                blob = f.read_bytes()
                assert b"sk-MUST-NEVER-BE-INGESTED" not in blob
                assert b"PRIVATE-KEY-MUST-NEVER-BE-INGESTED" not in blob
    finally:
        daemon.close()

    # Verify CLI invocation matching the exact documented real-machine launch command
    cli_shards = tmp_path / "cli_born"
    cli_man = _copy_base_manifest(cli_shards / "weight_manifest.json")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "secdogie_life",
            "--node-id",
            "desktop-main",
            "--state-dir",
            str(tmp_path / "cli_life"),
            "--genesis",
            "frontier-full",
            "--disk-budget-gb",
            "16",
            "--basis",
            str(BASIS_PATH),
            "--shards-dir",
            str(cli_shards),
            "--manifest",
            str(cli_man),
            "--genesis-dry-init",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    out = json.loads(proc.stdout.strip())
    assert out["genesis_status"]["tier"] == "frontier-full"
    assert out["genesis_status"]["disk_budget_gb"] == 16.0
    assert out["pulse_bytes"] <= 160
