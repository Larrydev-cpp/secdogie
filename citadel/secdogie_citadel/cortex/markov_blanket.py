"""Runtime Markov Blanket Probe for Endogenous Boundary & Container Detection.

Probes real physical and logical runtime limits (CPU count, RAM ceiling via
cgroup / ``/proc/meminfo`` / ``RLIMIT_AS``, local disk writability, durable
storage presence, OS accessibility interface availability, mounted
``SDMEM001`` v4 Coordinate Plates, and peer mesh count) to yield a deterministic
observation vector ``o_t`` and detect container/topology migrations.

Strictly obeys Red Lines R1–R7:
  - Zero third-party pretrained weights (R1).
  - Zero regular expressions (``re``/``regex``/``fnmatch``) or word-table rules (R2).
  - Zero pixels / screen capture (R3).
  - Zero MCP hard dependencies (R4).
  - Zero kernel drivers or memory injection (R5).
  - Zero hardcoded philosophical monologues or persona scripts (R7).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import resource
except ImportError:  # pragma: no cover - Windows
    resource = None  # type: ignore[assignment]

RUNTIME_LOCAL_OS = "local_os"
RUNTIME_CLOUDFLARE_WORKER = "cloudflare_worker"
RUNTIME_BROWSER_WASM = "browser_wasm"
RUNTIME_CONTAINER_SANDBOX = "container_sandbox"
RUNTIME_UNKNOWN = "unknown"

VALID_RUNTIME_KINDS: frozenset[str] = frozenset(
    {
        RUNTIME_LOCAL_OS,
        RUNTIME_CLOUDFLARE_WORKER,
        RUNTIME_BROWSER_WASM,
        RUNTIME_CONTAINER_SANDBOX,
        RUNTIME_UNKNOWN,
    }
)

_CONSTRAINED_MEM_THRESHOLD_MB = 256.0


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return hashlib.sha256(raw).hexdigest()


def _read_first_int_line(path: Path) -> int | None:
    try:
        text = path.read_text(encoding="ascii").strip()
    except OSError:
        return None
    if not text or text == "max":
        return None
    first = text.splitlines()[0].strip()
    if first.isdigit():
        return int(first)
    return None


def _probe_memory_limit_mb() -> tuple[float, str]:
    """Return ``(memory_mb, source)`` from real OS / cgroup limits without regex."""
    candidates: list[tuple[float, str]] = []

    # 1. Linux cgroup v2 memory.max
    cg2 = _read_first_int_line(Path("/sys/fs/cgroup/memory.max"))
    if cg2 is not None and 0 < cg2 < (1 << 50):
        candidates.append((cg2 / (1024.0 * 1024.0), "cgroup_v2"))

    # 2. Linux cgroup v1 memory.limit_in_bytes
    cg1 = _read_first_int_line(Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"))
    if cg1 is not None and 0 < cg1 < (1 << 48):
        candidates.append((cg1 / (1024.0 * 1024.0), "cgroup_v1"))

    # 3. POSIX RLIMIT_AS soft cap
    if resource is not None:
        try:
            soft, _hard = resource.getrlimit(resource.RLIMIT_AS)
            if soft not in (resource.RLIM_INFINITY, -1) and 0 < soft < (1 << 48):
                candidates.append((soft / (1024.0 * 1024.0), "rlimit_as"))
        except (ValueError, OSError):
            pass

    # 4. /proc/meminfo MemTotal (pure whitespace tokenization, zero regex)
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="ascii", errors="ignore").splitlines():
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        candidates.append((int(parts[1]) / 1024.0, "proc_meminfo"))
                    break
        except OSError:
            pass

    if not candidates:
        return 0.0, "unavailable"
    best_mb, best_src = min(candidates, key=lambda pair: pair[0])
    return round(best_mb, 2), best_src


def _probe_local_disk_writable(probe_dir: Path | None = None) -> bool:
    """Check whether local persistent filesystem writes succeed inside ``probe_dir``."""
    target = probe_dir if probe_dir is not None else Path(tempfile.gettempdir())
    try:
        target.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target, prefix=".sd_mb_", delete=True) as fh:
            fh.write(b"1")
            fh.flush()
        return True
    except OSError:
        return False


def _probe_os_a11y_available() -> bool:
    """Non-invasive check for native OS accessibility tree capability (zero pixels, zero hooks)."""
    sys_name = platform.system().lower()
    if sys_name in ("darwin", "windows"):
        return True
    if sys_name == "linux":
        return bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS") or os.environ.get("AT_SPI_BUS_ADDRESS"))
    return False


def _detect_container_runtime() -> str:
    if sys.platform in ("emscripten", "wasi"):
        return RUNTIME_BROWSER_WASM
    if Path("/.dockerenv").exists() or Path("/run/.containerenv").exists():
        return RUNTIME_CONTAINER_SANDBOX
    cg = Path("/proc/1/cgroup")
    if cg.is_file():
        try:
            body = cg.read_text(encoding="ascii", errors="ignore").lower()
            if "docker" in body or "kubepods" in body or "containerd" in body:
                return RUNTIME_CONTAINER_SANDBOX
        except OSError:
            pass
    return RUNTIME_LOCAL_OS


def _build_feature_vector(
    *,
    runtime_kind: str,
    is_constrained: bool,
    memory_limit_mb: float,
    cpu_count: int,
    has_local_disk: bool,
    has_durable_storage: bool,
    has_network_relay: bool,
    has_os_a11y: bool,
    mounted_plate_count: int,
    mounted_slots: int,
    peer_node_count: int,
) -> tuple[float, ...]:
    """Encode structural boundary metrics as a bounded 12-D observation vector ``o_t``."""
    mem_norm = min(1.0, math.log1p(max(0.0, memory_limit_mb)) / math.log1p(65536.0))
    cpu_norm = min(1.0, math.log1p(max(0, cpu_count)) / math.log1p(128.0))
    plate_norm = min(1.0, math.log1p(max(0, mounted_plate_count)) / math.log1p(256.0))
    slot_norm = min(1.0, math.log1p(max(0, mounted_slots)) / math.log1p(1_000_000.0))
    peer_norm = min(1.0, math.log1p(max(0, peer_node_count)) / math.log1p(32.0))
    rk_code = {
        RUNTIME_LOCAL_OS: 0.1,
        RUNTIME_CONTAINER_SANDBOX: 0.4,
        RUNTIME_CLOUDFLARE_WORKER: 0.7,
        RUNTIME_BROWSER_WASM: 0.9,
        RUNTIME_UNKNOWN: 0.0,
    }.get(runtime_kind, 0.0)
    return tuple(
        round(float(x), 6)
        for x in (
            rk_code,
            1.0 if is_constrained else 0.0,
            mem_norm,
            cpu_norm,
            1.0 if has_local_disk else 0.0,
            1.0 if has_durable_storage else 0.0,
            1.0 if has_network_relay else 0.0,
            1.0 if has_os_a11y else 0.0,
            plate_norm,
            slot_norm,
            peer_norm,
            1.0 if (not has_local_disk and has_durable_storage) else 0.0,
        )
    )


@dataclass(frozen=True)
class BlanketObservation:
    """Structured internal/external boundary observation ``o_t`` from ``MarkovBlanketProbe``."""

    runtime_kind: str
    is_constrained_container: bool
    memory_limit_mb: float
    cpu_count: int
    has_local_disk: bool
    has_durable_storage: bool
    has_network_relay: bool
    has_os_a11y: bool
    mounted_plate_count: int
    mounted_slots: int
    peer_node_count: int
    container_signature: str
    feature_vector: tuple[float, ...]
    hlc_ts: int = 0
    probed_at: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)

    def topology_summary(self) -> str:
        """Compact, machine-generated structural summary (zero scripted persona prose)."""
        tier = "constrained_container" if self.is_constrained_container else "unconstrained_host"
        return (
            f"{tier}:{self.runtime_kind}"
            f"(mem_mb={int(round(self.memory_limit_mb))},"
            f"cpu={self.cpu_count},"
            f"disk={int(self.has_local_disk)},"
            f"durable_obj={int(self.has_durable_storage)},"
            f"a11y={int(self.has_os_a11y)})"
        )

    def capability_summary(self) -> str:
        return (
            f"plates={self.mounted_plate_count},"
            f"slots={self.mounted_slots},"
            f"peers={self.peer_node_count},"
            f"relay={int(self.has_network_relay)},"
            f"a11y={int(self.has_os_a11y)}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "runtime_kind": self.runtime_kind,
            "is_constrained_container": self.is_constrained_container,
            "memory_limit_mb": round(float(self.memory_limit_mb), 2),
            "cpu_count": self.cpu_count,
            "has_local_disk": self.has_local_disk,
            "has_durable_storage": self.has_durable_storage,
            "has_network_relay": self.has_network_relay,
            "has_os_a11y": self.has_os_a11y,
            "mounted_plate_count": self.mounted_plate_count,
            "mounted_slots": self.mounted_slots,
            "peer_node_count": self.peer_node_count,
            "container_signature": self.container_signature,
            "feature_vector": list(self.feature_vector),
            "hlc_ts": self.hlc_ts,
            "probed_at": round(float(self.probed_at), 3),
            "details": dict(self.details),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BlanketObservation:
        rk = str(data.get("runtime_kind", RUNTIME_UNKNOWN))
        if rk not in VALID_RUNTIME_KINDS:
            rk = RUNTIME_UNKNOWN
        return cls(
            runtime_kind=rk,
            is_constrained_container=bool(data.get("is_constrained_container", False)),
            memory_limit_mb=float(data.get("memory_limit_mb", 0.0)),
            cpu_count=max(0, int(data.get("cpu_count", 0))),
            has_local_disk=bool(data.get("has_local_disk", False)),
            has_durable_storage=bool(data.get("has_durable_storage", False)),
            has_network_relay=bool(data.get("has_network_relay", False)),
            has_os_a11y=bool(data.get("has_os_a11y", False)),
            mounted_plate_count=max(0, int(data.get("mounted_plate_count", 0))),
            mounted_slots=max(0, int(data.get("mounted_slots", 0))),
            peer_node_count=max(0, int(data.get("peer_node_count", 0))),
            container_signature=str(data.get("container_signature", "")),
            feature_vector=tuple(float(x) for x in data.get("feature_vector", ())),
            hlc_ts=int(data.get("hlc_ts", 0)),
            probed_at=float(data.get("probed_at", 0.0)),
            details=dict(data.get("details", {})),
        )


@dataclass(frozen=True)
class BoundaryShiftReport:
    """Quantified surprise & changed dimensions between two boundary probes."""

    shifted: bool
    prev_signature: str
    curr_signature: str
    changed_dimensions: tuple[str, ...]
    surprise_delta: float  # in [0.0, 1.0]
    domain_deltas: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "shifted": self.shifted,
            "prev_signature": self.prev_signature,
            "curr_signature": self.curr_signature,
            "changed_dimensions": list(self.changed_dimensions),
            "surprise_delta": round(float(self.surprise_delta), 6),
            "domain_deltas": {k: round(float(v), 6) for k, v in self.domain_deltas.items()},
        }


def build_observation(
    *,
    runtime_kind: str,
    memory_limit_mb: float,
    cpu_count: int,
    has_local_disk: bool,
    has_durable_storage: bool,
    has_network_relay: bool = False,
    has_os_a11y: bool = False,
    mounted_plate_count: int = 0,
    mounted_slots: int = 0,
    peer_node_count: int = 1,
    hlc_ts: int = 0,
    probed_at: float | None = None,
    details: Mapping[str, Any] | None = None,
) -> BlanketObservation:
    """Construct a verified ``BlanketObservation`` with canonical SHA-256 signature."""
    rk = runtime_kind if runtime_kind in VALID_RUNTIME_KINDS else RUNTIME_UNKNOWN
    mem_mb = max(0.0, float(memory_limit_mb))
    cpus = max(0, int(cpu_count))
    is_constrained = bool(
        rk in (RUNTIME_CLOUDFLARE_WORKER, RUNTIME_BROWSER_WASM)
        or (0.0 < mem_mb <= _CONSTRAINED_MEM_THRESHOLD_MB)
        or (not has_local_disk)
    )
    # Quantize memory into coarse bucket so minor OS reporting jitter never triggers false shifts
    mem_bucket = int(round(mem_mb / 32.0)) * 32 if mem_mb > 0 else 0
    sig_body = {
        "runtime_kind": rk,
        "is_constrained": is_constrained,
        "mem_bucket_mb": mem_bucket,
        "cpu_count": cpus,
        "has_local_disk": bool(has_local_disk),
        "has_durable_storage": bool(has_durable_storage),
        "has_network_relay": bool(has_network_relay),
        "has_os_a11y": bool(has_os_a11y),
        "mounted_plate_count": max(0, int(mounted_plate_count)),
        "peer_node_count": max(0, int(peer_node_count)),
    }
    sig = _sha256_json(sig_body)
    fvec = _build_feature_vector(
        runtime_kind=rk,
        is_constrained=is_constrained,
        memory_limit_mb=mem_mb,
        cpu_count=cpus,
        has_local_disk=bool(has_local_disk),
        has_durable_storage=bool(has_durable_storage),
        has_network_relay=bool(has_network_relay),
        has_os_a11y=bool(has_os_a11y),
        mounted_plate_count=max(0, int(mounted_plate_count)),
        mounted_slots=max(0, int(mounted_slots)),
        peer_node_count=max(0, int(peer_node_count)),
    )
    return BlanketObservation(
        runtime_kind=rk,
        is_constrained_container=is_constrained,
        memory_limit_mb=round(mem_mb, 2),
        cpu_count=cpus,
        has_local_disk=bool(has_local_disk),
        has_durable_storage=bool(has_durable_storage),
        has_network_relay=bool(has_network_relay),
        has_os_a11y=bool(has_os_a11y),
        mounted_plate_count=max(0, int(mounted_plate_count)),
        mounted_slots=max(0, int(mounted_slots)),
        peer_node_count=max(0, int(peer_node_count)),
        container_signature=sig,
        feature_vector=fvec,
        hlc_ts=int(hlc_ts),
        probed_at=time.time() if probed_at is None else float(probed_at),
        details=dict(details or {}),
    )


def detect_boundary_shift(
    prev: BlanketObservation | str | None,
    curr: BlanketObservation | str,
) -> BoundaryShiftReport:
    """Compute exact boundary shift & per-dimension surprise delta between ``prev`` and ``curr``."""
    if isinstance(curr, str):
        prev_sig = prev if isinstance(prev, str) else (prev.container_signature if prev is not None else "")
        if not prev_sig:
            return BoundaryShiftReport(
                shifted=True,
                prev_signature="",
                curr_signature=curr,
                changed_dimensions=("environment.where", "boundary.capability"),
                surprise_delta=0.85,
                domain_deltas={"environment.where": 0.85, "boundary.capability": 0.70},
            )
        shifted = prev_sig != curr
        return BoundaryShiftReport(
            shifted=shifted,
            prev_signature=prev_sig,
            curr_signature=curr,
            changed_dimensions=("environment.where",) if shifted else (),
            surprise_delta=0.65 if shifted else 0.0,
            domain_deltas={"environment.where": 0.65} if shifted else {},
        )

    if prev is None or isinstance(prev, str):
        prev_sig = prev if isinstance(prev, str) else ""
        if prev_sig and prev_sig == curr.container_signature:
            return BoundaryShiftReport(False, prev_sig, curr.container_signature, (), 0.0, {})
        return BoundaryShiftReport(
            shifted=True,
            prev_signature=prev_sig,
            curr_signature=curr.container_signature,
            changed_dimensions=("environment.where", "boundary.capability"),
            surprise_delta=0.85 if not prev_sig else 0.65,
            domain_deltas={"environment.where": 0.85 if not prev_sig else 0.65, "boundary.capability": 0.65},
        )

    if prev.container_signature == curr.container_signature:
        return BoundaryShiftReport(False, prev.container_signature, curr.container_signature, (), 0.0, {})

    env_delta = 0.0
    cap_delta = 0.0
    changed: list[str] = []

    if prev.runtime_kind != curr.runtime_kind:
        env_delta += 0.55
    if prev.is_constrained_container != curr.is_constrained_container:
        env_delta += 0.30
    if prev.has_local_disk != curr.has_local_disk:
        env_delta += 0.25
        cap_delta += 0.20
    if prev.has_durable_storage != curr.has_durable_storage:
        env_delta += 0.20
        cap_delta += 0.15

    # Significant memory or CPU shift (>= 25%)
    max_mem = max(prev.memory_limit_mb, curr.memory_limit_mb, 1.0)
    if abs(prev.memory_limit_mb - curr.memory_limit_mb) / max_mem >= 0.25:
        env_delta += 0.20
        cap_delta += 0.25
    if prev.cpu_count != curr.cpu_count:
        cap_delta += 0.15
    if prev.has_os_a11y != curr.has_os_a11y:
        cap_delta += 0.20
    if prev.has_network_relay != curr.has_network_relay:
        cap_delta += 0.15
    if prev.mounted_plate_count != curr.mounted_plate_count:
        cap_delta += min(0.35, 0.12 + 0.02 * abs(prev.mounted_plate_count - curr.mounted_plate_count))
    if prev.peer_node_count != curr.peer_node_count:
        cap_delta += min(0.40, 0.15 + 0.08 * abs(prev.peer_node_count - curr.peer_node_count))

    env_delta = round(min(1.0, env_delta), 6)
    cap_delta = round(min(1.0, cap_delta), 6)
    domain_deltas: dict[str, float] = {}
    if env_delta > 0.0:
        changed.append("environment.where")
        domain_deltas["environment.where"] = env_delta
    if cap_delta > 0.0:
        changed.append("boundary.capability")
        domain_deltas["boundary.capability"] = cap_delta

    # Also factor normalized L2 drift on o_t
    l2 = 0.0
    if len(prev.feature_vector) == len(curr.feature_vector) and curr.feature_vector:
        l2 = math.sqrt(sum((a - b) ** 2 for a, b in zip(prev.feature_vector, curr.feature_vector, strict=True)))
        l2 = min(1.0, l2 / math.sqrt(len(curr.feature_vector)))
    surprise = round(min(1.0, max(env_delta, cap_delta, l2)), 6)
    return BoundaryShiftReport(
        shifted=True,
        prev_signature=prev.container_signature,
        curr_signature=curr.container_signature,
        changed_dimensions=tuple(changed),
        surprise_delta=surprise,
        domain_deltas=domain_deltas,
    )


class MarkovBlanketProbe:
    """Executes real physical/logical runtime boundary probes (with optional edge overrides)."""

    def __init__(self, *, probe_dir: str | Path | None = None) -> None:
        self.probe_dir = Path(probe_dir) if probe_dir is not None else None

    def probe(
        self,
        *,
        memory_pool: Any | None = None,
        peer_node_count: int = 1,
        has_network_relay: bool = False,
        has_durable_storage: bool = False,
        hlc_ts: int = 0,
        override_runtime_kind: str | None = None,
        override_memory_limit_mb: float | None = None,
        override_cpu_count: int | None = None,
        override_has_local_disk: bool | None = None,
        override_has_os_a11y: bool | None = None,
    ) -> BlanketObservation:
        """Probe the active host or container and return ``BlanketObservation``."""
        mem_mb, mem_src = _probe_memory_limit_mb()
        if override_memory_limit_mb is not None:
            mem_mb = float(override_memory_limit_mb)
            mem_src = "override"
        rk = override_runtime_kind if override_runtime_kind is not None else _detect_container_runtime()
        cpus = int(override_cpu_count) if override_cpu_count is not None else int(os.cpu_count() or 1)
        has_disk = (
            bool(override_has_local_disk)
            if override_has_local_disk is not None
            else _probe_local_disk_writable(self.probe_dir)
        )
        has_a11y = (
            bool(override_has_os_a11y)
            if override_has_os_a11y is not None
            else _probe_os_a11y_available()
        )

        plate_count = 0
        slot_count = 0
        if memory_pool is not None:
            stores = getattr(memory_pool, "_stores", None)
            shards = getattr(memory_pool, "_shards", None)
            if isinstance(stores, Mapping):
                for st in stores.values():
                    plate_count += int(getattr(st, "active_plate_count", 0))
                    slot_count += int(getattr(st, "occupied_slots", 0))
            if isinstance(shards, Mapping):
                plate_count += len(shards)
                for sh in shards.values():
                    slot_count += int(getattr(sh, "occupied_slots", 0))

        return build_observation(
            runtime_kind=rk,
            memory_limit_mb=mem_mb,
            cpu_count=cpus,
            has_local_disk=has_disk,
            has_durable_storage=bool(has_durable_storage),
            has_network_relay=bool(has_network_relay),
            has_os_a11y=has_a11y,
            mounted_plate_count=plate_count,
            mounted_slots=slot_count,
            peer_node_count=max(0, int(peer_node_count)),
            hlc_ts=hlc_ts,
            details={
                "mem_source": mem_src,
                "platform": platform.system().lower(),
                "python_minor": f"{sys.version_info.major}.{sys.version_info.minor}",
            },
        )


__all__ = [
    "RUNTIME_BROWSER_WASM",
    "RUNTIME_CLOUDFLARE_WORKER",
    "RUNTIME_CONTAINER_SANDBOX",
    "RUNTIME_LOCAL_OS",
    "RUNTIME_UNKNOWN",
    "VALID_RUNTIME_KINDS",
    "BlanketObservation",
    "BoundaryShiftReport",
    "MarkovBlanketProbe",
    "build_observation",
    "detect_boundary_shift",
]
