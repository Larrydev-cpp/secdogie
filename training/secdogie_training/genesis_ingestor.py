"""First-Boot Full-Scale Streaming Genesis Ingestion Engine (``genesis_ingestor.py``).

Automatically populates real multi-GB to tens-of-GB ``SDMEM001`` v2 Product-Key ternary
memory shards in a **strict single pass (``epochs == 1``)** with zero raw corpus dumps on
disk, bounded RAM, atomic ``born/weight_manifest.json`` registration, immediate
``MmapMemoryShard`` hot-mounting into ``AnchorEncodingMode.CORTICAL_TRAINED``, and exact
crash-safe checkpoint resume.

Capacity tiers (adaptive to local free SSD capacity — never silently toy-sized):
- ``standard`` (**default First-Boot background tier**): targets **2–4 GB** compressed
  ``SDMEM001`` shards (default 3.0 GB, 256 MB chunks; ~20–40 GB raw corpus equivalent).
- ``frontier-full`` (**plugged-in / idle expansion tier**): targets **10–32 GB** compressed
  ``SDMEM001`` shards (default 16.0 GB, 512 MB chunks; ~100–320 GB raw corpus equivalent).

Strictly obeys all 6 SecDogie Red Lines:
- R1: Zero third-party pretrained weights (pure high-density text/math/AST/A11y streams).
- R2: Zero decision-path regexes in ``citadel/``.
- R3: Absolute zero pixels — ``AgentNet`` / ``AndroidControl`` / ``OpenGCUA`` / ``WorkArena++``
  records ALWAYS pass through ``strip_pixel_fields()`` fail-closed.
- R4: Zero MCP hard dependency.
- R5: Zero kernel drivers; never touches ``citadel/secdogie_citadel/cortex/born/``.
- R6: Zero cloud plaintext; authorized local directory ingestion stays 100% on-device.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from secdogie_citadel.cortex.hippocampal_anchor import (
    AnchorEncodingMode,
    RVQ16KQuantizer,
    load_canonical_basis,
)
from secdogie_citadel.cortex.memory_layer import (
    SDMEM_VERSION_V2,
    MultiShardMemoryPool,
    ShardManifestEntry,
    StreamingShardWriter,
    sha256_file_streaming,
)

from .etl_corpus import strip_pixel_fields

BYTES_PER_MB = 1024 * 1024
BYTES_PER_GB = 1024 * 1024 * 1024
DEFAULT_SHARD_SIZE_MIN_MB = 128
DEFAULT_SHARD_SIZE_MAX_MB = 512


class GenesisTier(str, Enum):
    """Adaptive capacity tiers for First-Boot full-scale ``SDMEM001`` ingestion."""

    STANDARD = "standard"  # Default First-Boot: 2–4 GB compressed SDMEM001
    FRONTIER_FULL = "frontier-full"  # Plugged-in / idle: 10–32 GB compressed SDMEM001


@dataclass(frozen=True)
class GenesisTierSpec:
    """Declarative disk budget, chunk size, and safety headroom for one Genesis tier."""

    tier: GenesisTier
    min_gb: float
    default_gb: float
    max_gb: float
    default_shard_mb: int
    min_free_headroom_gb: float
    description: str


GENESIS_TIER_SPECS: dict[GenesisTier, GenesisTierSpec] = {
    GenesisTier.STANDARD: GenesisTierSpec(
        tier=GenesisTier.STANDARD,
        min_gb=2.0,
        default_gb=3.0,
        max_gb=4.0,
        default_shard_mb=256,
        min_free_headroom_gb=2.0,
        description="Default First-Boot background tier (2–4 GB compressed SDMEM001 ≈ 20–40 GB raw corpus)",
    ),
    GenesisTier.FRONTIER_FULL: GenesisTierSpec(
        tier=GenesisTier.FRONTIER_FULL,
        min_gb=10.0,
        default_gb=16.0,
        max_gb=32.0,
        default_shard_mb=512,
        min_free_headroom_gb=4.0,
        description="Full-scale plugged-in expansion tier (10–32 GB compressed SDMEM001 ≈ 100–320 GB raw corpus)",
    ),
}


@dataclass(frozen=True)
class DomainCorpusPlan:
    """Streaming high-density Hugging Face corpus mix for one canonical knowledge domain."""

    domain: str
    label: str
    weight_share: float
    hf_repos: tuple[str, ...]
    zero_pixel_a11y: bool = False
    default_mirrors: tuple[str, ...] = ()


GENESIS_DOMAIN_PLANS: tuple[DomainCorpusPlan, ...] = (
    DomainCorpusPlan(
        domain="stem",
        label="First-Principles STEM",
        weight_share=0.28,
        hf_repos=("HuggingFaceFW/fineweb-edu", "TextbookReasoning", "OpenStax"),
    ),
    DomainCorpusPlan(
        domain="math",
        label="Formal Math & Proofs",
        weight_share=0.30,
        hf_repos=(
            "LLM360/MegaMath",
            "HuggingFaceTB/finemath",
            "EleutherAI/proof-pile-2",
            "project-numina/NuminaMath-LEAN",
        ),
    ),
    DomainCorpusPlan(
        domain="code",
        label="Verifiable Code & AST",
        weight_share=0.30,
        hf_repos=("bigcode/the-stack-v2", "nvidia/OpenCodeReasoning-2"),
    ),
    DomainCorpusPlan(
        domain="a11y",
        label="Zero-Pixel OS Accessibility Trajectories",
        weight_share=0.12,
        hf_repos=("xlangai/AgentNet", "AndroidControl", "OpenGCUA", "WorkArena++"),
        zero_pixel_a11y=True,
    ),
)

GENESIS_DOMAIN_MAP: dict[str, DomainCorpusPlan] = {p.domain: p for p in GENESIS_DOMAIN_PLANS}

# Extensions accepted during explicit local authorized directory one-pass digest
AUTHORIZED_CODE_EXTS: frozenset[str] = frozenset(
    {".py", ".pyi", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".rs", ".go", ".js", ".mjs", ".ts", ".tsx", ".swift"}
)
AUTHORIZED_DOC_EXTS: frozenset[str] = frozenset({".md", ".rst", ".txt", ".toml", ".yaml", ".yml", ".json"})
SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache", ".ruff_cache", "dist", "build", "target"}
)
SKIP_SECRET_SUFFIXES: tuple[str, ...] = (".env", ".pem", ".key", ".p12", ".pfx", ".jks", ".secret", ".token")


@dataclass(frozen=True)
class AdaptiveTierDecision:
    tier: GenesisTier
    spec: GenesisTierSpec
    disk_free_gb: float
    disk_total_gb: float
    selected_budget_bytes: int
    shard_size_bytes: int
    min_free_headroom_bytes: int
    headroom_ok: bool


def select_adaptive_tier(
    target_dir: str | Path,
    *,
    requested_tier: str | GenesisTier = "auto",
    disk_budget_gb: float | None = None,
    shard_size_mb: int | None = None,
    free_bytes_override: int | None = None,
    total_bytes_override: int | None = None,
) -> AdaptiveTierDecision:
    """Adaptively choose a real multi-GB Genesis tier & disk budget from available SSD space.

    Defaults to ``Standard Genesis`` (2–4 GB compressed ``SDMEM001``) on first boot unless
    ``frontier-full`` (10–32 GB) is explicitly requested. Enforces strict free-space headroom
    so ingestion pauses fail-closed before ever filling the user's disk.
    """
    p = Path(target_dir)
    probe = p if p.exists() else p.parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    usage = shutil.disk_usage(probe)
    free_b = int(usage.free if free_bytes_override is None else free_bytes_override)
    total_b = int(usage.total if total_bytes_override is None else total_bytes_override)
    free_gb = free_b / BYTES_PER_GB
    total_gb = total_b / BYTES_PER_GB

    req = requested_tier.value if isinstance(requested_tier, GenesisTier) else str(requested_tier).strip().lower()
    if req in ("frontier", "frontier-full", "frontier_full", "full"):
        tier = GenesisTier.FRONTIER_FULL
    elif req in ("standard", "default", "std"):
        tier = GenesisTier.STANDARD
    else:
        # "auto": default First-Boot is Standard Genesis (2–4 GB); expands to 4 GB when SSD has >= 40 GB free
        tier = GenesisTier.STANDARD

    spec = GENESIS_TIER_SPECS[tier]
    headroom_b = int(spec.min_free_headroom_gb * BYTES_PER_GB)
    usable_b = max(0, free_b - headroom_b)

    if disk_budget_gb is not None:
        desired_gb = max(0.001, float(disk_budget_gb))
    elif tier is GenesisTier.STANDARD:
        if free_gb >= 40.0:
            desired_gb = 4.0
        elif free_gb >= 12.0:
            desired_gb = 3.0
        else:
            desired_gb = 2.0
    else:
        if free_gb >= 120.0:
            desired_gb = 32.0
        elif free_gb >= 48.0:
            desired_gb = 16.0
        else:
            desired_gb = 10.0

    desired_b = int(desired_gb * BYTES_PER_GB)
    selected_b = min(desired_b, usable_b) if usable_b > 0 else 0
    if shard_size_mb is not None:
        clamped_mb = max(1, min(2048, int(shard_size_mb)))
    else:
        clamped_mb = spec.default_shard_mb
    shard_b = clamped_mb * BYTES_PER_MB

    return AdaptiveTierDecision(
        tier=tier,
        spec=spec,
        disk_free_gb=round(free_gb, 3),
        disk_total_gb=round(total_gb, 3),
        selected_budget_bytes=selected_b,
        shard_size_bytes=shard_b,
        min_free_headroom_bytes=headroom_b,
        headroom_ok=usable_b > 0,
    )


def get_process_rss_mb() -> float:
    """Read current process resident memory (RSS) in MB without external dependencies."""
    status_file = Path("/proc/self/status")
    if status_file.exists():
        try:
            for line in status_file.read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return round(int(parts[1]) / 1024.0, 2)
        except OSError:
            pass
    try:
        import resource  # unix only

        ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux reports KB, macOS reports bytes
        if ru > 10_000_000:
            return round(ru / BYTES_PER_MB, 2)
        return round(ru / 1024.0, 2)
    except Exception:  # noqa: BLE001
        return 0.0


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    data = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode()
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _relative_manifest_path(shard_path: Path, manifest_path: Path) -> str:
    root = manifest_path.parent.parent
    try:
        return shard_path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        try:
            return shard_path.resolve().relative_to(manifest_path.parent.resolve()).as_posix()
        except ValueError:
            return str(shard_path.resolve())


def register_shard_in_manifest(
    manifest_path: str | Path,
    *,
    shard_id: str,
    shard_path: str | Path,
    domain: str,
    entry: ShardManifestEntry,
    sources: Sequence[str] = (),
    origin_node: str = "local",
    zero_pixel_verified: bool = True,
) -> dict[str, Any]:
    """Atomically upsert a verified ``SDMEM001`` shard entry into ``born/weight_manifest.json``."""
    mpath = Path(manifest_path)
    spath = Path(shard_path)
    if mpath.exists():
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    else:
        manifest = {
            "schema_version": 1,
            "architecture": "non_repetitive_learning_trinity",
            "red_lines": {
                "zero_third_party_weights": True,
                "zero_decision_regex": True,
                "zero_pixels": True,
                "zero_cloud_plaintext": True,
            },
            "canonical_basis": {},
            "external_shards": [],
        }

    shards_list = list(manifest.get("external_shards") or [])
    record = {
        "shard_id": str(shard_id),
        "domain": str(domain),
        "path": _relative_manifest_path(spath, mpath),
        "format": "SDMEM001",
        "version": SDMEM_VERSION_V2,
        "committed_to_git": False,
        "ingestion_mode": "one_pass_epoch_1_zero_pixel" if zero_pixel_verified else "one_pass_epoch_1",
        "sources": list(sources),
        "disk_bytes": int(entry.disk_bytes),
        "occupied_slots": int(entry.occupied_slots),
        "virtual_slots": int(entry.virtual_slots),
        "key_dim": int(entry.key_dim),
        "value_dim": int(entry.value_dim),
        "epochs_used": 1,
        "sha256": str(entry.sha256),
        "origin_node": str(origin_node),
        "status": "mounted",
        "updated_at": round(time.time(), 3),
    }

    replaced = False
    for i, item in enumerate(shards_list):
        if str(item.get("shard_id")) == shard_id:
            shards_list[i] = record
            replaced = True
            break
    if not replaced:
        shards_list.append(record)
    manifest["external_shards"] = shards_list
    _atomic_write_json(mpath, manifest)
    return record


def resolve_manifest_shard_path(manifest_path: Path, rel_or_abs: str) -> Path:
    p = Path(rel_or_abs)
    if p.is_absolute():
        return p
    cand_root = manifest_path.parent.parent / p
    if cand_root.exists():
        return cand_root
    cand_dir = manifest_path.parent / p.name
    if cand_dir.exists():
        return cand_dir
    return cand_root


def pull_mirror_shard(
    url: str,
    dest_path: str | Path,
    *,
    expected_sha256: str,
    timeout_s: float = 30.0,
    chunk_bytes: int = 2 * 1024 * 1024,
    allow_resume: bool = True,
    should_stop: Callable[[], bool] | None = None,
) -> ShardManifestEntry:
    """Download a pre-compiled ``SDMEM001`` mirror shard with Range resume & fail-closed SHA-256.

    Supports ``https://``, ``http://`` (e.g., LAN peer relay), and ``file://`` URIs.
    Rejects and removes corrupted files immediately on SHA-256 mismatch.
    """
    exp = expected_sha256.lower().strip()
    if len(exp) < 16:
        raise ValueError("expected_sha256 is required for mirror shard verification (fail-closed)")
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and sha256_file_streaming(dest) == exp:
        from secdogie_citadel.cortex.memory_layer import MmapMemoryShard

        with MmapMemoryShard(dest) as sh:
            return ShardManifestEntry(
                path=str(dest),
                sha256=exp,
                disk_bytes=sh.disk_bytes,
                occupied_slots=sh.occupied_slots,
                virtual_slots=sh.virtual_slots,
                key_dim=sh.key_dim,
                value_dim=sh.value_dim,
                epochs_used=1,
            )

    part = dest.with_name(f".{dest.name}.download.part")
    parsed = urllib.parse.urlparse(url)
    step = max(65536, int(chunk_bytes))

    if parsed.scheme == "file":
        src = Path(urllib.request.url2pathname(parsed.path))
        with src.open("rb") as rf, part.open("wb") as wf:
            while True:
                if should_stop is not None and should_stop():
                    raise InterruptedError("mirror pull cancelled")
                buf = rf.read(step)
                if not buf:
                    break
                wf.write(buf)
            wf.flush()
            os.fsync(wf.fileno())
    elif parsed.scheme in ("http", "https"):
        existing_len = part.stat().st_size if (allow_resume and part.exists()) else 0
        headers: dict[str, str] = {"User-Agent": "SecDogie-Genesis/1.0"}
        mode = "wb"
        if existing_len > 0:
            headers["Range"] = f"bytes={existing_len}-"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            status = getattr(resp, "status", 200)
            if existing_len > 0 and status == 206:
                mode = "ab"
            else:
                mode = "wb"
            with part.open(mode) as wf:
                while True:
                    if should_stop is not None and should_stop():
                        raise InterruptedError("mirror pull interrupted (partial preserved for resume)")
                    buf = resp.read(step)
                    if not buf:
                        break
                    wf.write(buf)
                wf.flush()
                os.fsync(wf.fileno())
    else:
        raise ValueError(f"Unsupported mirror URI scheme: {parsed.scheme!r}")

    actual_sha = sha256_file_streaming(part)
    if actual_sha != exp:
        part.unlink(missing_ok=True)
        raise ValueError(f"Mirror shard SHA-256 mismatch (deleted fail-closed): expected {exp}, got {actual_sha}")

    os.replace(part, dest)
    from secdogie_citadel.cortex.memory_layer import MmapMemoryShard

    with MmapMemoryShard(dest) as sh:
        return ShardManifestEntry(
            path=str(dest),
            sha256=actual_sha,
            disk_bytes=sh.disk_bytes,
            occupied_slots=sh.occupied_slots,
            virtual_slots=sh.virtual_slots,
            key_dim=sh.key_dim,
            value_dim=sh.value_dim,
            epochs_used=1,
        )


@dataclass(frozen=True)
class StreamRecord:
    """Single normalized record yielded by a single-pass streaming source."""

    concept_id: str
    domain: str
    source: str
    key_text: str
    value_text: str
    raw_bytes_len: int
    pixel_fields_stripped: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


def normalize_streaming_row(
    domain: str,
    source: str,
    raw: dict[str, Any],
    *,
    seq: int,
) -> StreamRecord | None:
    """Strip any forbidden pixel fields fail-closed and normalize one raw streaming dict."""
    clean, stripped = strip_pixel_fields(raw)
    if domain == "a11y":
        before = str(clean.get("a11y_before") or clean.get("accessibility_tree") or clean.get("tree") or "").strip()
        action = str(clean.get("action") or clean.get("step") or "").strip()
        after = str(clean.get("a11y_after") or clean.get("next_accessibility_tree") or "settled").strip()
        goal = str(clean.get("goal") or clean.get("instruction") or f"a11y_{seq}").strip()
        if not (before and action):
            return None
        key_text = f"{domain} {goal} {action}"[:280]
        val_text = f"before={before} -> action={action} -> after={after}"[:1024]
        raw_len = len(key_text.encode()) + len(val_text.encode())
        cid = str(clean.get("id") or f"a11y:{seq}:{goal[:36]}")
        return StreamRecord(
            concept_id=cid,
            domain=domain,
            source=source,
            key_text=key_text,
            value_text=val_text,
            raw_bytes_len=raw_len,
            pixel_fields_stripped=stripped,
            metadata={"d": domain, "src": source[:28], "zp": 1},
        )

    title = str(clean.get("title") or clean.get("symbol") or clean.get("problem") or clean.get("id") or f"{domain}_{seq}").strip()
    body = str(
        clean.get("text")
        or clean.get("content")
        or clean.get("solution")
        or clean.get("proof")
        or clean.get("code")
        or clean.get("conclusion")
        or ""
    ).strip()
    if len(body) < 12:
        return None
    key_text = f"{domain} {title} {body[:200]}"
    val_text = body[:1024]
    raw_len = len(title.encode()) + len(body.encode())
    cid = str(clean.get("concept_id") or clean.get("id") or f"{domain}:{seq}:{title[:36]}")
    return StreamRecord(
        concept_id=cid,
        domain=domain,
        source=source,
        key_text=key_text,
        value_text=val_text,
        raw_bytes_len=raw_len,
        pixel_fields_stripped=stripped,
        metadata={"d": domain, "src": source[:28]},
    )


def iter_hf_streaming_records(
    domain: str,
    *,
    start_cursor: int = 0,
    timeout_s: float = 15.0,
    batch_size: int = 100,
) -> Iterator[tuple[int, int, StreamRecord]]:
    """True zero-raw-dump streaming iterator over Hugging Face high-density open corpora.

    1. Uses ``datasets.load_dataset(..., streaming=True)`` when ``datasets`` is installed.
    2. Otherwise streams JSON rows directly via the Hugging Face Datasets Server HTTP API
       (``https://datasets-server.huggingface.co/rows``) — never caches hundreds of GB of
       uncompressed source files on disk!
    Yields ``(next_cursor, approx_byte_offset, StreamRecord)``.
    """
    plan = GENESIS_DOMAIN_MAP.get(domain)
    if plan is None:
        return
    cursor = max(0, int(start_cursor))
    byte_offset = 0

    try:
        from datasets import load_dataset  # type: ignore[import-not-found]
    except ImportError:
        load_dataset = None

    for repo in plan.hf_repos:
        if "/" not in repo:
            continue
        if load_dataset is not None:
            try:
                ds = load_dataset(repo, split="train", streaming=True)
                if cursor > 0:
                    ds = ds.skip(cursor)
                for row in ds:
                    if not isinstance(row, dict):
                        cursor += 1
                        continue
                    rec = normalize_streaming_row(domain, repo, row, seq=cursor)
                    cursor += 1
                    if rec is not None:
                        byte_offset += rec.raw_bytes_len
                        yield cursor, byte_offset, rec
                continue
            except Exception:  # noqa: BLE001
                pass

        # Pure stdlib HTTP streaming via Hugging Face datasets-server (no raw dump on disk)
        offset = cursor
        page_sz = max(10, min(100, int(batch_size)))
        while True:
            qs = urllib.parse.urlencode(
                {"dataset": repo, "config": "default", "split": "train", "offset": offset, "length": page_sz}
            )
            url = f"https://datasets-server.huggingface.co/rows?{qs}"
            req = urllib.request.Request(url, headers={"User-Agent": "SecDogie-Genesis/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
                    payload = json.loads(resp.read().decode("utf-8"))
            except (urllib.error.URLError, TimeoutError, ValueError, OSError):
                break
            rows = payload.get("rows") or []
            if not rows:
                break
            for item in rows:
                row = item.get("row") if isinstance(item, dict) else None
                offset += 1
                if not isinstance(row, dict):
                    continue
                rec = normalize_streaming_row(domain, repo, row, seq=offset - 1)
                if rec is not None:
                    byte_offset += rec.raw_bytes_len
                    yield offset, byte_offset, rec
            cursor = offset


@dataclass
class GenesisCheckpoint:
    """Crash-safe atomic checkpoint tracking exact cursor, byte offset, and completed shards."""

    version: int = 1
    tier: str = GenesisTier.STANDARD.value
    node_id: str = "node-local"
    domain_index: int = 0
    active_domain: str = "stem"
    record_cursor: int = 0
    source_byte_offset: int = 0
    shard_seq: int = 0
    total_shard_bytes: int = 0
    total_records_written: int = 0
    total_slots_mounted: int = 0
    pixel_fields_stripped: int = 0
    encoding_mode: str = AnchorEncodingMode.BOOTSTRAP_PROJECTION.value
    paused: bool = False
    completed: bool = False
    assigned_domains: list[str] = field(default_factory=lambda: [p.domain for p in GENESIS_DOMAIN_PLANS])
    completed_domains: list[str] = field(default_factory=list)
    completed_shards: list[dict[str, Any]] = field(default_factory=list)
    authorized_dirs: list[str] = field(default_factory=list)
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "tier": self.tier,
            "node_id": self.node_id,
            "domain_index": self.domain_index,
            "active_domain": self.active_domain,
            "record_cursor": self.record_cursor,
            "source_byte_offset": self.source_byte_offset,
            "shard_seq": self.shard_seq,
            "total_shard_bytes": self.total_shard_bytes,
            "total_records_written": self.total_records_written,
            "total_slots_mounted": self.total_slots_mounted,
            "pixel_fields_stripped": self.pixel_fields_stripped,
            "encoding_mode": self.encoding_mode,
            "paused": self.paused,
            "completed": self.completed,
            "assigned_domains": list(self.assigned_domains),
            "completed_domains": list(self.completed_domains),
            "completed_shards": list(self.completed_shards),
            "authorized_dirs": list(self.authorized_dirs),
            "updated_at": round(self.updated_at or time.time(), 3),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GenesisCheckpoint:
        return cls(
            version=int(data.get("version", 1)),
            tier=str(data.get("tier", GenesisTier.STANDARD.value)),
            node_id=str(data.get("node_id", "node-local")),
            domain_index=int(data.get("domain_index", 0)),
            active_domain=str(data.get("active_domain", "stem")),
            record_cursor=int(data.get("record_cursor", 0)),
            source_byte_offset=int(data.get("source_byte_offset", 0)),
            shard_seq=int(data.get("shard_seq", 0)),
            total_shard_bytes=int(data.get("total_shard_bytes", 0)),
            total_records_written=int(data.get("total_records_written", 0)),
            total_slots_mounted=int(data.get("total_slots_mounted", 0)),
            pixel_fields_stripped=int(data.get("pixel_fields_stripped", 0)),
            encoding_mode=str(data.get("encoding_mode", AnchorEncodingMode.BOOTSTRAP_PROJECTION.value)),
            paused=bool(data.get("paused", False)),
            completed=bool(data.get("completed", False)),
            assigned_domains=[str(x) for x in data.get("assigned_domains", [p.domain for p in GENESIS_DOMAIN_PLANS])],
            completed_domains=[str(x) for x in data.get("completed_domains", [])],
            completed_shards=[dict(x) for x in data.get("completed_shards", [])],
            authorized_dirs=[str(x) for x in data.get("authorized_dirs", [])],
            updated_at=float(data.get("updated_at", 0.0)),
        )


@dataclass(frozen=True)
class ShardCommitEvent:
    """Emitted immediately after each ``SDMEM001`` v2 shard is atomically registered & hot-mounted."""

    shard_id: str
    domain: str
    shard_path: str
    sha256: str
    disk_bytes: int
    occupied_slots: int
    total_mounted_shards: int
    total_mounted_bytes: int
    total_mounted_slots: int
    encoding_mode: str
    ram_rss_mb: float
    shard_elapsed_s: float
    insight_sample: str = ""
    from_mirror_or_peer: bool = False


@dataclass(frozen=True)
class LocalDirectoryIngestResult:
    """Summary returned after one-pass local-only authorized directory digestion."""

    root_dir: str
    files_scanned: int
    files_skipped_secret: int
    records_written: int
    shard_event: ShardCommitEvent | None
    extracted_traces: tuple[tuple[str, tuple[str, ...], str], ...]
    elapsed_s: float


@dataclass(frozen=True)
class GenesisRunReport:
    """Final/partial quantitative summary returned by ``GenesisIngestor.run()``."""

    status: str  # "completed" | "interrupted" | "paused" | "disk_guard_paused" | "budget_reached"
    tier: str
    epochs_used: int
    encoding_mode: str
    shards_mounted: int
    shards_written_this_run: int
    total_disk_bytes: int
    total_slots_mounted: int
    records_written_this_run: int
    total_records_written: int
    pixel_fields_stripped: int
    elapsed_s: float
    throughput_rec_per_s: float
    throughput_mb_per_s: float
    peak_rss_mb: float
    resumed_from_checkpoint: bool
    checkpoint_path: str
    manifest_path: str


StreamFactory = Callable[[str, int], Iterable[tuple[int, int, StreamRecord]]]


@dataclass
class GenesisConfig:
    """Configuration for ``GenesisIngestor`` (scales seamlessly from MB CI tests to 32 GB SSDs)."""

    basis_path: Path = Path("born/canonical_basis_16k.bin")
    manifest_path: Path = Path("born/weight_manifest.json")
    shards_dir: Path = Path("born")
    checkpoint_path: Path = Path("born/genesis_checkpoint.json")
    node_id: str = "node-local"
    tier: GenesisTier = GenesisTier.STANDARD
    disk_budget_bytes: int | None = None  # None -> adaptive from select_adaptive_tier
    shard_size_bytes: int | None = None  # None -> 256 MB (standard) / 512 MB (frontier-full)
    min_free_headroom_bytes: int | None = None
    assigned_domains: tuple[str, ...] = ("stem", "math", "code", "a11y")
    num_subkeys: int = 256
    key_dim: int = 64
    value_dim: int = 1024  # 1024 ternary weights packed into 205 B (5-in-1 Base-3)
    on_battery: bool = False
    battery_sleep_s: float = 0.015
    ac_sleep_s: float = 0.0
    low_priority_io: bool = True
    max_records_per_shard: int | None = None
    mirror_shards: dict[str, list[dict[str, str]]] = field(default_factory=dict)


def _extract_python_ast_ops(source: str) -> tuple[str, ...]:
    """Extract compact deterministic AST operator token sequence for DreamCoder mining."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ()
    ops: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            ops.append("ast_fn")
        elif isinstance(node, ast.ClassDef):
            ops.append("ast_cls")
        elif isinstance(node, ast.Try):
            ops.append("ast_try")
        elif isinstance(node, ast.With):
            ops.append("ast_with")
        elif isinstance(node, ast.If):
            ops.append("ast_if")
        elif isinstance(node, ast.For):
            ops.append("ast_for")
        elif isinstance(node, ast.Assert):
            ops.append("ast_assert")
        elif isinstance(node, ast.Raise):
            ops.append("ast_raise")
        elif isinstance(node, ast.Return):
            ops.append("ast_return")
        if len(ops) >= 16:
            break
    return tuple(ops)


class GenesisIngestor:
    """Single-pass (``epochs == 1``) large-scale ``SDMEM001`` v2 shard streaming & hot-mount engine."""

    def __init__(
        self,
        config: GenesisConfig,
        *,
        quantizer: RVQ16KQuantizer | None = None,
        pool: MultiShardMemoryPool | None = None,
        stream_factory: StreamFactory | None = None,
        on_shard_committed: Callable[[ShardCommitEvent], None] | None = None,
        disk_free_fn: Callable[[Path], int] | None = None,
    ) -> None:
        self.cfg = config
        self._lock = threading.RLock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = running, cleared = paused
        self._stop_event = threading.Event()
        self._on_battery = bool(config.on_battery)
        self._stream_factory = stream_factory or (
            lambda dom, cur: iter_hf_streaming_records(dom, start_cursor=cur)
        )
        self._on_shard_committed = on_shard_committed
        self._disk_free_fn = disk_free_fn

        self.cfg.shards_dir.mkdir(parents=True, exist_ok=True)
        self.basis = load_canonical_basis(self.cfg.basis_path)
        self.quantizer = quantizer or RVQ16KQuantizer.from_canonical_basis(
            self.cfg.basis_path,
            expected_sha256=self.basis.file_sha256,
            mark_trained=False,
        )
        if not self.quantizer.basis_sha256:
            if (
                self.quantizer.dim == self.basis.dim
                and self.quantizer.proj_dim == self.basis.proj_dim
                and self.quantizer.levels == self.basis.levels
                and self.quantizer.codebook_size == self.basis.codebook_size
            ):
                self.quantizer.apply_canonical_basis(self.basis, mark_trained=False)
        self.pool = pool if pool is not None else MultiShardMemoryPool()

        decision = select_adaptive_tier(self.cfg.shards_dir, requested_tier=self.cfg.tier)
        self._disk_budget_bytes = int(
            config.disk_budget_bytes if config.disk_budget_bytes is not None else decision.selected_budget_bytes
        )
        self._shard_size_bytes = int(
            config.shard_size_bytes if config.shard_size_bytes is not None else decision.shard_size_bytes
        )
        self._min_free_headroom_bytes = int(
            config.min_free_headroom_bytes
            if config.min_free_headroom_bytes is not None
            else decision.min_free_headroom_bytes
        )

        self.resumed_from_checkpoint = False
        self.checkpoint = self._load_or_init_checkpoint()
        self._cleanup_orphaned_parts()
        self.mount_existing_shards()

    @property
    def disk_budget_bytes(self) -> int:
        with self._lock:
            return self._disk_budget_bytes

    def set_disk_budget_bytes(self, new_budget_bytes: int) -> None:
        with self._lock:
            self._disk_budget_bytes = max(0, int(new_budget_bytes))

    @property
    def on_battery(self) -> bool:
        with self._lock:
            return self._on_battery

    def set_on_battery(self, on_battery: bool) -> None:
        with self._lock:
            self._on_battery = bool(on_battery)

    @property
    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    def pause(self) -> None:
        self._pause_event.clear()
        with self._lock:
            self.checkpoint.paused = True
            self._save_checkpoint()

    def resume(self) -> None:
        with self._lock:
            self.checkpoint.paused = False
            self._save_checkpoint()
        self._pause_event.set()

    def request_stop(self) -> None:
        self._stop_event.set()
        self._pause_event.set()

    def clear_stop(self) -> None:
        self._stop_event.clear()

    def _free_disk_bytes(self) -> int:
        if self._disk_free_fn is not None:
            return int(self._disk_free_fn(self.cfg.shards_dir))
        return int(shutil.disk_usage(self.cfg.shards_dir).free)

    def _has_disk_headroom(self, incoming_bytes: int = 0) -> bool:
        free_b = self._free_disk_bytes()
        return (free_b - max(0, incoming_bytes)) >= self._min_free_headroom_bytes

    def _cleanup_orphaned_parts(self) -> int:
        """Remove any stale uncommitted ``*.part`` temp shards left by prior power loss/crash."""
        removed = 0
        if not self.cfg.shards_dir.exists():
            return 0
        for p in self.cfg.shards_dir.glob("*.part"):
            if p.name.endswith(".download.part"):
                continue  # keep partial HTTP mirror downloads for Range resume
            p.unlink(missing_ok=True)
            removed += 1
        return removed

    def _load_or_init_checkpoint(self) -> GenesisCheckpoint:
        if self.cfg.checkpoint_path.exists():
            try:
                raw = json.loads(self.cfg.checkpoint_path.read_text(encoding="utf-8"))
                cp = GenesisCheckpoint.from_dict(raw)
                self.resumed_from_checkpoint = True
                if cp.paused:
                    self._pause_event.clear()
                return cp
            except (ValueError, OSError, KeyError):
                pass
        domains = list(self.cfg.assigned_domains) or [p.domain for p in GENESIS_DOMAIN_PLANS]
        return GenesisCheckpoint(
            tier=self.cfg.tier.value,
            node_id=self.cfg.node_id,
            domain_index=0,
            active_domain=domains[0],
            assigned_domains=domains,
        )

    def _save_checkpoint(self) -> None:
        with self._lock:
            self.checkpoint.updated_at = time.time()
            _atomic_write_json(self.cfg.checkpoint_path, self.checkpoint.to_dict())

    def _refresh_cortical_trained_mode(self) -> None:
        """Transition/refresh ``RVQ16KQuantizer`` -> ``CORTICAL_TRAINED`` once >= 1 verified shard is mounted."""
        if len(self.pool) == 0:
            return
        combined = self.pool.combined_sha256(basis_sha256=self.basis.file_sha256)
        if self.quantizer.codebook_size == self.basis.codebook_size:
            self.quantizer.load_trained_codebooks(self.basis.codebooks, checkpoint_sha256=combined)
        else:
            self.quantizer.load_trained_codebooks(self.quantizer._codebooks, checkpoint_sha256=combined)
        with self._lock:
            self.checkpoint.encoding_mode = self.quantizer.encoding_mode.value

    def mount_existing_shards(self) -> int:
        """Verify SHA-256 and hot-mount any already completed shards from manifest & checkpoint."""
        mounted_now = 0
        seen_ids: set[str] = set()

        # 1. Checkpoint completed shards
        for item in list(self.checkpoint.completed_shards):
            sid = str(item.get("shard_id", ""))
            sha = str(item.get("sha256", ""))
            sp = Path(str(item.get("path", "")))
            if not sp.exists() and sp.name:
                sp = self.cfg.shards_dir / sp.name
            if sid and sha and sp.exists():
                try:
                    self.pool.mount_shard(sid, sp, expected_sha256=sha, domain=str(item.get("domain", "")))
                    seen_ids.add(sid)
                    mounted_now += 1
                except ValueError:
                    pass

        # 2. Manifest mounted shards (e.g. transferred from peer or pre-seeded)
        if self.cfg.manifest_path.exists():
            try:
                manifest = json.loads(self.cfg.manifest_path.read_text(encoding="utf-8"))
                for item in manifest.get("external_shards") or []:
                    sid = str(item.get("shard_id", ""))
                    sha = str(item.get("sha256", "")).strip()
                    fmt = str(item.get("format", ""))
                    if not sid or not sha or sid in seen_ids or fmt != "SDMEM001":
                        continue
                    sp = resolve_manifest_shard_path(self.cfg.manifest_path, str(item.get("path", "")))
                    if sp.exists():
                        try:
                            self.pool.mount_shard(sid, sp, expected_sha256=sha, domain=str(item.get("domain", "")))
                            seen_ids.add(sid)
                            mounted_now += 1
                        except ValueError:
                            pass
            except (ValueError, OSError):
                pass

        with self._lock:
            self.checkpoint.total_shard_bytes = self.pool.total_disk_bytes
            self.checkpoint.total_slots_mounted = self.pool.total_occupied_slots
        if len(self.pool) > 0:
            self._refresh_cortical_trained_mode()
        return mounted_now

    def register_and_mount_shard(
        self,
        *,
        shard_id: str,
        domain: str,
        shard_path: Path,
        entry: ShardManifestEntry,
        sources: Sequence[str] = (),
        origin_node: str | None = None,
        shard_elapsed_s: float = 0.0,
        insight_sample: str = "",
        from_mirror_or_peer: bool = False,
    ) -> ShardCommitEvent:
        """Atomically register shard in ``weight_manifest.json``, hot-mount via ``mmap``, update checkpoint."""
        node_tag = origin_node or self.cfg.node_id
        self.pool.mount_shard(shard_id, shard_path, expected_sha256=entry.sha256, domain=domain)
        register_shard_in_manifest(
            self.cfg.manifest_path,
            shard_id=shard_id,
            shard_path=shard_path,
            domain=domain,
            entry=entry,
            sources=sources,
            origin_node=node_tag,
            zero_pixel_verified=True,
        )
        self._refresh_cortical_trained_mode()
        with self._lock:
            rec_info = {
                "shard_id": shard_id,
                "domain": domain,
                "path": str(shard_path),
                "filename": shard_path.name,
                "sha256": entry.sha256,
                "disk_bytes": int(entry.disk_bytes),
                "occupied_slots": int(entry.occupied_slots),
                "virtual_slots": int(entry.virtual_slots),
                "origin_node": node_tag,
                "epochs_used": 1,
            }
            existing = [s for s in self.checkpoint.completed_shards if s.get("shard_id") != shard_id]
            existing.append(rec_info)
            self.checkpoint.completed_shards = existing
            self.checkpoint.total_shard_bytes = self.pool.total_disk_bytes
            self.checkpoint.total_slots_mounted = self.pool.total_occupied_slots
            self._save_checkpoint()

        ev = ShardCommitEvent(
            shard_id=shard_id,
            domain=domain,
            shard_path=str(shard_path),
            sha256=entry.sha256,
            disk_bytes=int(entry.disk_bytes),
            occupied_slots=int(entry.occupied_slots),
            total_mounted_shards=len(self.pool),
            total_mounted_bytes=self.pool.total_disk_bytes,
            total_mounted_slots=self.pool.total_occupied_slots,
            encoding_mode=self.quantizer.encoding_mode.value,
            ram_rss_mb=get_process_rss_mb(),
            shard_elapsed_s=round(float(shard_elapsed_s), 4),
            insight_sample=insight_sample,
            from_mirror_or_peer=from_mirror_or_peer,
        )
        if self._on_shard_committed is not None:
            self._on_shard_committed(ev)
        return ev

    def _apply_low_priority_io(self) -> None:
        if not self.cfg.low_priority_io:
            return
        if hasattr(os, "nice"):
            try:
                cur = os.nice(0)
                if cur < 5:
                    os.nice(5 - cur)
            except OSError:
                pass

    def _domain_budget_bytes(self, domain: str, assigned: Sequence[str]) -> int:
        weights = {d: (GENESIS_DOMAIN_MAP[d].weight_share if d in GENESIS_DOMAIN_MAP else 0.25) for d in assigned}
        w_sum = sum(weights.values()) or 1.0
        with self._lock:
            total_b = self._disk_budget_bytes
        return max(self._shard_size_bytes, int(total_b * (weights[domain] / w_sum)))

    def _bytes_already_for_domain(self, domain: str) -> int:
        with self._lock:
            return sum(
                int(s.get("disk_bytes", 0))
                for s in self.checkpoint.completed_shards
                if str(s.get("domain")) == domain
            )

    def run(
        self,
        *,
        max_shards_this_run: int | None = None,
        return_on_pause: bool = False,
    ) -> GenesisRunReport:
        """Execute single-pass sharded streaming ingestion from the exact saved checkpoint."""
        self._apply_low_priority_io()
        t_start = time.perf_counter()
        peak_rss = get_process_rss_mb()
        shards_written_now = 0
        records_written_now = 0
        bytes_written_now = 0
        status = "completed"

        assigned = list(self.checkpoint.assigned_domains or self.cfg.assigned_domains)
        if not assigned:
            assigned = [p.domain for p in GENESIS_DOMAIN_PLANS]

        while self.checkpoint.domain_index < len(assigned):
            if self._stop_event.is_set():
                status = "interrupted"
                break
            if not self._pause_event.is_set():
                if return_on_pause:
                    status = "paused"
                    break
                self._pause_event.wait(timeout=0.1)
                continue
            if not self._has_disk_headroom(self._shard_size_bytes // 2):
                status = "disk_guard_paused"
                self._save_checkpoint()
                break
            if self.pool.total_disk_bytes >= self.disk_budget_bytes:
                status = "budget_reached"
                self.checkpoint.completed = True
                self.checkpoint.active_domain = "complete"
                self._save_checkpoint()
                break
            if max_shards_this_run is not None and shards_written_now >= max_shards_this_run:
                status = "interrupted"
                self._save_checkpoint()
                break

            domain = assigned[self.checkpoint.domain_index]
            with self._lock:
                self.checkpoint.active_domain = domain
            plan = GENESIS_DOMAIN_MAP.get(domain)
            sources = plan.hf_repos if plan is not None else (f"local/{domain}",)

            # Fast path 1: Pull pre-compiled SHA-256-verified SDMEM001 mirror shards if configured
            mirror_specs = list(self.cfg.mirror_shards.get(domain) or [])
            if mirror_specs:
                existing_shas = {str(s.get("sha256", "")) for s in self.checkpoint.completed_shards}
                for m_spec in mirror_specs:
                    if self._stop_event.is_set():
                        status = "interrupted"
                        break
                    if max_shards_this_run is not None and shards_written_now >= max_shards_this_run:
                        status = "interrupted"
                        break
                    m_sha = str(m_spec["sha256"]).lower().strip()
                    if m_sha in existing_shas:
                        continue
                    if not self._has_disk_headroom():
                        status = "disk_guard_paused"
                        break
                    sid = str(m_spec.get("shard_id") or f"genesis_{domain}_{self.checkpoint.shard_seq:04d}")
                    dest = self.cfg.shards_dir / f"{sid}.sdmem"
                    t_sh = time.perf_counter()
                    try:
                        entry = pull_mirror_shard(
                            str(m_spec["url"]),
                            dest,
                            expected_sha256=m_sha,
                            should_stop=self._stop_event.is_set,
                        )
                    except InterruptedError:
                        status = "interrupted"
                        break
                    self.checkpoint.shard_seq += 1
                    self.checkpoint.total_records_written += entry.occupied_slots
                    records_written_now += entry.occupied_slots
                    bytes_written_now += entry.disk_bytes
                    shards_written_now += 1
                    self.register_and_mount_shard(
                        shard_id=sid,
                        domain=domain,
                        shard_path=dest,
                        entry=entry,
                        sources=(str(m_spec["url"]),),
                        shard_elapsed_s=time.perf_counter() - t_sh,
                        insight_sample=f"mirror:{sid}",
                        from_mirror_or_peer=True,
                    )
                    peak_rss = max(peak_rss, get_process_rss_mb())
                if status != "completed":
                    break
                if domain not in self.checkpoint.completed_domains:
                    self.checkpoint.completed_domains.append(domain)
                self.checkpoint.domain_index += 1
                self.checkpoint.record_cursor = 0
                self.checkpoint.source_byte_offset = 0
                self._save_checkpoint()
                continue

            # Path 2: Single-pass streaming ingestion into fixed-size SDMEM001 v2 shards
            dom_budget = self._domain_budget_bytes(domain, assigned)
            dom_done = self._bytes_already_for_domain(domain)
            if dom_done >= dom_budget:
                if domain not in self.checkpoint.completed_domains:
                    self.checkpoint.completed_domains.append(domain)
                self.checkpoint.domain_index += 1
                self.checkpoint.record_cursor = 0
                self.checkpoint.source_byte_offset = 0
                self._save_checkpoint()
                continue

            stream_iter = iter(self._stream_factory(domain, self.checkpoint.record_cursor))
            exhausted = False
            while dom_done < dom_budget and self.pool.total_disk_bytes < self.disk_budget_bytes:
                if self._stop_event.is_set():
                    status = "interrupted"
                    break
                if max_shards_this_run is not None and shards_written_now >= max_shards_this_run:
                    status = "interrupted"
                    break
                if not self._pause_event.is_set():
                    if return_on_pause:
                        status = "paused"
                        break
                    self._pause_event.wait(timeout=0.1)
                    continue
                if not self._has_disk_headroom(self._shard_size_bytes // 2):
                    status = "disk_guard_paused"
                    break

                remaining_total = max(0, self.disk_budget_bytes - self.pool.total_disk_bytes)
                target_shard_bytes = min(self._shard_size_bytes, max(32 * 1024, remaining_total))
                seq_num = self.checkpoint.shard_seq
                shard_id = f"genesis_{domain}_{seq_num:04d}"
                shard_path = self.cfg.shards_dir / f"{shard_id}.sdmem"
                writer = StreamingShardWriter(
                    shard_path,
                    num_subkeys=self.cfg.num_subkeys,
                    key_dim=self.cfg.key_dim,
                    value_dim=self.cfg.value_dim,
                    epochs_used=1,
                )
                t_sh = time.perf_counter()
                pending_cursor = self.checkpoint.record_cursor
                pending_byte_off = self.checkpoint.source_byte_offset
                pending_stripped = 0
                first_concept = ""
                last_concept = ""
                aborted = False

                try:
                    while writer.estimated_disk_bytes < target_shard_bytes:
                        if self.cfg.max_records_per_shard is not None and writer.row_count >= self.cfg.max_records_per_shard:
                            break
                        if self._stop_event.is_set():
                            aborted = True
                            status = "interrupted"
                            break
                        if not self._pause_event.is_set():
                            if return_on_pause:
                                aborted = True
                                status = "paused"
                                break
                            self._pause_event.wait(timeout=0.1)
                            continue
                        try:
                            next_cur, byte_off, rec = next(stream_iter)
                        except StopIteration:
                            exhausted = True
                            break
                        writer.write_text_record(
                            rec.concept_id,
                            rec.key_text,
                            rec.value_text,
                            metadata=rec.metadata,
                        )
                        if not first_concept:
                            first_concept = rec.concept_id
                        last_concept = rec.concept_id
                        pending_cursor = int(next_cur)
                        pending_byte_off = int(byte_off)
                        pending_stripped += int(rec.pixel_fields_stripped)
                        if writer.row_count % 256 == 0:
                            sleep_s = self.cfg.battery_sleep_s if self.on_battery else self.cfg.ac_sleep_s
                            if sleep_s > 0.0:
                                time.sleep(sleep_s)
                    if aborted or writer.row_count == 0:
                        writer.abort()
                        if aborted:
                            break
                        if exhausted:
                            break
                        continue
                    entry = writer.finalize()
                except Exception:
                    writer.abort()
                    raise

                # Atomic commit: advance checkpoint cursor ONLY AFTER shard is safely fsync'd & mounted
                self.checkpoint.record_cursor = pending_cursor
                self.checkpoint.source_byte_offset = pending_byte_off
                self.checkpoint.shard_seq = seq_num + 1
                self.checkpoint.total_records_written += entry.occupied_slots
                self.checkpoint.pixel_fields_stripped += pending_stripped
                records_written_now += entry.occupied_slots
                bytes_written_now += entry.disk_bytes
                shards_written_now += 1
                dom_done += entry.disk_bytes

                insight = f"{first_concept} ↔ {last_concept}" if first_concept and last_concept != first_concept else first_concept
                self.register_and_mount_shard(
                    shard_id=shard_id,
                    domain=domain,
                    shard_path=shard_path,
                    entry=entry,
                    sources=sources,
                    shard_elapsed_s=time.perf_counter() - t_sh,
                    insight_sample=insight,
                )
                peak_rss = max(peak_rss, get_process_rss_mb())
                if exhausted:
                    break

            if status != "completed":
                self._save_checkpoint()
                break

            if exhausted or dom_done >= dom_budget:
                if domain not in self.checkpoint.completed_domains:
                    self.checkpoint.completed_domains.append(domain)
                self.checkpoint.domain_index += 1
                self.checkpoint.record_cursor = 0
                self.checkpoint.source_byte_offset = 0
                self._save_checkpoint()

        if status == "completed" and self.checkpoint.domain_index >= len(assigned):
            self.checkpoint.completed = True
            self.checkpoint.active_domain = "complete"
            self._save_checkpoint()

        elapsed_s = max(1e-6, time.perf_counter() - t_start)
        return GenesisRunReport(
            status=status,
            tier=self.cfg.tier.value,
            epochs_used=1,
            encoding_mode=self.quantizer.encoding_mode.value,
            shards_mounted=len(self.pool),
            shards_written_this_run=shards_written_now,
            total_disk_bytes=self.pool.total_disk_bytes,
            total_slots_mounted=self.pool.total_occupied_slots,
            records_written_this_run=records_written_now,
            total_records_written=self.checkpoint.total_records_written,
            pixel_fields_stripped=self.checkpoint.pixel_fields_stripped,
            elapsed_s=round(elapsed_s, 4),
            throughput_rec_per_s=round(records_written_now / elapsed_s, 1),
            throughput_mb_per_s=round((bytes_written_now / BYTES_PER_MB) / elapsed_s, 3),
            peak_rss_mb=round(peak_rss, 2),
            resumed_from_checkpoint=self.resumed_from_checkpoint,
            checkpoint_path=str(self.cfg.checkpoint_path),
            manifest_path=str(self.cfg.manifest_path),
        )

    def ingest_authorized_directory(
        self,
        directory: str | Path,
        *,
        max_files: int = 2000,
        max_file_bytes: int = 256 * 1024,
    ) -> LocalDirectoryIngestResult:
        """Pure-local, zero-upload single-pass digest of an explicitly authorized user folder.

        Skips VCS metadata, caches, and secret files (``.env``, ``.pem``, ``.key``). Writes
        directly into an ``SDMEM001`` v2 shard in the same 16K canonical coordinate frame,
        hot-mounts it immediately, and returns verified AST traces for DreamCoder sleep.
        """
        t0 = time.perf_counter()
        root = Path(directory).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise ValueError(f"Authorized directory does not exist: {root}")
        if not self._has_disk_headroom():
            raise OSError("Insufficient free SSD headroom for local directory ingestion")

        slug = hashlib.blake2b(str(root).encode(), digest_size=4).hexdigest()
        shard_id = f"genesis_local_{slug}_{self.checkpoint.shard_seq:04d}"
        shard_path = self.cfg.shards_dir / f"{shard_id}.sdmem"
        writer = StreamingShardWriter(
            shard_path,
            num_subkeys=self.cfg.num_subkeys,
            key_dim=self.cfg.key_dim,
            value_dim=self.cfg.value_dim,
            epochs_used=1,
        )
        files_scanned = 0
        files_skipped_secret = 0
        traces: list[tuple[str, tuple[str, ...], str]] = []
        first_sym = ""
        last_sym = ""

        try:
            for cur_root, dir_names, file_names in os.walk(root):
                dir_names[:] = sorted(d for d in dir_names if d not in SKIP_DIR_NAMES)
                for fname in sorted(file_names):
                    if files_scanned >= max_files:
                        break
                    lower = fname.lower()
                    if any(lower.endswith(suf) for suf in SKIP_SECRET_SUFFIXES) or lower == ".env":
                        files_skipped_secret += 1
                        continue
                    fp = Path(cur_root) / fname
                    ext = fp.suffix.lower()
                    if ext not in AUTHORIZED_CODE_EXTS and ext not in AUTHORIZED_DOC_EXTS:
                        continue
                    try:
                        if fp.stat().st_size > max_file_bytes or fp.stat().st_size == 0:
                            continue
                        text = fp.read_text(encoding="utf-8", errors="ignore").strip()
                    except OSError:
                        continue
                    if len(text) < 16:
                        continue
                    rel = fp.relative_to(root).as_posix()
                    files_scanned += 1
                    cid = f"local:{root.name}:{rel}"
                    if not first_sym:
                        first_sym = rel
                    last_sym = rel
                    writer.write_text_record(
                        cid,
                        key_text=f"local_dir {root.name} {rel} {text[:220]}",
                        value_text=text[:1024],
                        metadata={"d": "local_dir", "rel": rel[:80], "local_only": 1},
                    )
                    if ext == ".py":
                        ops = _extract_python_ast_ops(text)
                        if len(ops) >= 3:
                            traces.append((f"local_ast:{rel}", ops, text[:1200]))
                if files_scanned >= max_files:
                    break

            if writer.row_count == 0:
                writer.abort()
                return LocalDirectoryIngestResult(
                    root_dir=str(root),
                    files_scanned=files_scanned,
                    files_skipped_secret=files_skipped_secret,
                    records_written=0,
                    shard_event=None,
                    extracted_traces=(),
                    elapsed_s=round(time.perf_counter() - t0, 4),
                )
            entry = writer.finalize()
        except Exception:
            writer.abort()
            raise

        with self._lock:
            self.checkpoint.shard_seq += 1
            self.checkpoint.total_records_written += entry.occupied_slots
            if str(root) not in self.checkpoint.authorized_dirs:
                self.checkpoint.authorized_dirs.append(str(root))
        insight = f"{first_sym} ↔ {last_sym}" if last_sym and last_sym != first_sym else first_sym
        ev = self.register_and_mount_shard(
            shard_id=shard_id,
            domain="local_dir",
            shard_path=shard_path,
            entry=entry,
            sources=(f"local_authorized://{root.name}",),
            shard_elapsed_s=time.perf_counter() - t0,
            insight_sample=insight,
        )
        return LocalDirectoryIngestResult(
            root_dir=str(root),
            files_scanned=files_scanned,
            files_skipped_secret=files_skipped_secret,
            records_written=entry.occupied_slots,
            shard_event=ev,
            extracted_traces=tuple(traces),
            elapsed_s=round(time.perf_counter() - t0, 4),
        )


__all__ = [
    "AUTHORIZED_CODE_EXTS",
    "AUTHORIZED_DOC_EXTS",
    "BYTES_PER_GB",
    "BYTES_PER_MB",
    "GENESIS_DOMAIN_MAP",
    "GENESIS_DOMAIN_PLANS",
    "GENESIS_TIER_SPECS",
    "AdaptiveTierDecision",
    "DomainCorpusPlan",
    "GenesisCheckpoint",
    "GenesisConfig",
    "GenesisIngestor",
    "GenesisRunReport",
    "GenesisTier",
    "GenesisTierSpec",
    "LocalDirectoryIngestResult",
    "ShardCommitEvent",
    "StreamRecord",
    "get_process_rss_mb",
    "iter_hf_streaming_records",
    "normalize_streaming_row",
    "pull_mirror_shard",
    "register_shard_in_manifest",
    "resolve_manifest_shard_path",
    "select_adaptive_tier",
]
