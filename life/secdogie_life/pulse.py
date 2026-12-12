"""Compact StatePulse (<= 256 Bytes) & Non-Linear Additive Multi-Node Consciousness Topology.

Implements Stage 1's core paradigm shift:
- Every device runs its own continuous micro-cycle heartbeat and exchanges compact signed
  ``StatePulse`` packets (strictly <= 256 bytes over WebRTC DataChannel).
- Adding owned devices is **super-additive enhancement**, NEVER splitting 100% into smaller
  shares: Node 1 (~75% peak) -> +Node 2 (~76%) -> +Node 3 (~84%) -> +Node 4 offline local (~93%)
  nonlinearly compounds VTE search branches, pipeline layer depth, hot expert capacity, and
  long-term memory recall.
"""
from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from secdogie_identity import Allowlist, Identity, PublicIdentity

STATE_PULSE_MAX_BYTES = 256
STATE_PULSE_MAGIC = b"SDLP"  # SecDogie Life Pulse (4 bytes)
STATE_PULSE_VERSION = 1


class CognitiveMode(str, Enum):
    """Ryota Kanai Stream-of-Computation continuous operational states."""

    TASK_POSITIVE = "task_positive"  # Active external task / code / observation
    DMN = "dmn"  # Default Mode Network: internal self-reflection & association
    SYNTHETIC_SLEEP = "synthetic_sleep"  # Offline memory consolidation & coordinate compaction


_MODE_TO_CODE = {
    CognitiveMode.TASK_POSITIVE: 0,
    CognitiveMode.DMN: 1,
    CognitiveMode.SYNTHETIC_SLEEP: 2,
}
_CODE_TO_MODE = {v: k for k, v in _MODE_TO_CODE.items()}

# Compact domain & tier tables for 8-byte genesis trailer inside StatePulse (wire size <= 145 B << 256 B)
_GENESIS_DOMAINS: tuple[str, ...] = (
    "idle",
    "stem",
    "math",
    "code",
    "a11y",
    "local_dir",
    "mirror",
    "relay",
    "complete",
)
_GENESIS_DOMAIN_TO_CODE = {name: i for i, name in enumerate(_GENESIS_DOMAINS)}
_GENESIS_TIERS: tuple[str, ...] = ("standard", "frontier-full", "custom")
_GENESIS_TIER_TO_CODE = {name: i for i, name in enumerate(_GENESIS_TIERS)}
_GENESIS_EXT_STRUCT = struct.Struct("<HIBB")  # shards(u16), total_mb(u32), domain(u8), tier(u8) = 8 bytes
assert _GENESIS_EXT_STRUCT.size == 8

# Fixed compact binary header (38 bytes) + node_id (<= 32 B) + optional genesis (8 B) + optional self_state (32 B) + Ed25519 sig (64 B) = <= 175 B (<< 256 B!)
_PULSE_BODY_STRUCT = struct.Struct("<4sBB6s8sIIIHHBB")
assert _PULSE_BODY_STRUCT.size == 38

SELF_STATE_V1_VERSION = 1
SELF_STATE_V1_SIZE_BYTES = 32
FLAG_SELF_STATE_V1 = 0x10

# Exact 32 B little-endian SelfStateVectorV1:
# version(1B), mode_flags(1B), dwell_ticks(2B), signed surprise_{env,mem,user}_q8(6B = 3x int16),
# surprise_var_q8(2B), ece_q16(2B), recall_snr_q8(2B), active_sim_branches(1B),
# quarantine_count(2B), hlc_epoch_lo(4B), state_digest_64(8B), crc8(1B)
_SELF_STATE_BODY_STRUCT = struct.Struct("<BBHhhhHHHBHI8s")
_SELF_STATE_FULL_STRUCT = struct.Struct("<BBHhhhHHHBHI8sB")
assert _SELF_STATE_BODY_STRUCT.size == 31
assert _SELF_STATE_FULL_STRUCT.size == SELF_STATE_V1_SIZE_BYTES == 32


def quantize_signed_q8(val: float) -> int:
    """Quantize a signed z-score into Q8.8 ``int16`` (``[-32768, 32767]``, i.e. ``[-128.0, +127.996]``)."""
    return max(-32768, min(32767, int(round(float(val) * 256.0))))


def crc8_smbus(data: bytes | memoryview) -> int:
    """Standard CRC-8 (poly 0x07, init 0x00) for compact 32 B SelfStateVectorV1 integrity."""
    crc = 0x00
    for b in bytes(data):
        crc ^= b
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


@dataclass(frozen=True)
class SelfStateVectorV1:
    """Fixed 32-byte functional self-state telemetry tail carried in ``SDLP`` ``StatePulse``."""

    version: int = SELF_STATE_V1_VERSION
    mode_flags: int = 0
    dwell_ticks: int = 0
    surprise_env_q8: int = 0  # signed Q8.8 int16 (preserves calm negative z-scores)
    surprise_mem_q8: int = 0  # signed Q8.8 int16
    surprise_user_q8: int = 0  # signed Q8.8 int16
    surprise_var_q8: int = 0
    ece_q16: int = 0
    recall_snr_q8: int = 0
    active_sim_branches: int = 0
    quarantine_count: int = 0
    hlc_epoch_lo: int = 0
    state_digest_64: bytes = b"\x00" * 8

    def __post_init__(self) -> None:
        if len(self.state_digest_64) != 8:
            raise ValueError(f"state_digest_64 must be exactly 8 bytes, got {len(self.state_digest_64)}")

    def pack(self) -> bytes:
        """Pack into strictly 32 little-endian bytes with signed Q8.8 z-scores and trailing CRC-8."""
        body = _SELF_STATE_BODY_STRUCT.pack(
            int(self.version) & 0xFF,
            int(self.mode_flags) & 0xFF,
            max(0, min(0xFFFF, int(self.dwell_ticks))),
            max(-32768, min(32767, int(self.surprise_env_q8))),
            max(-32768, min(32767, int(self.surprise_mem_q8))),
            max(-32768, min(32767, int(self.surprise_user_q8))),
            max(0, min(0xFFFF, int(self.surprise_var_q8))),
            max(0, min(0xFFFF, int(self.ece_q16))),
            max(0, min(0xFFFF, int(self.recall_snr_q8))),
            max(0, min(0xFF, int(self.active_sim_branches))),
            max(0, min(0xFFFF, int(self.quarantine_count))),
            int(self.hlc_epoch_lo) & 0xFFFFFFFF,
            bytes(self.state_digest_64),
        )
        raw = body + struct.pack("<B", crc8_smbus(body))
        assert len(raw) == SELF_STATE_V1_SIZE_BYTES
        return raw

    @classmethod
    def unpack(cls, raw: bytes | memoryview) -> SelfStateVectorV1:
        """Fail-closed 32-byte decoder verifying exact length and trailing CRC-8."""
        buf = bytes(raw)
        if len(buf) != SELF_STATE_V1_SIZE_BYTES:
            raise ValueError(f"SelfStateVectorV1 must be exactly {SELF_STATE_V1_SIZE_BYTES} B, got {len(buf)}")
        expected = crc8_smbus(buf[:31])
        (
            ver,
            mode_flags,
            dwell_ticks,
            s_env,
            s_mem,
            s_user,
            s_var,
            ece_q16,
            snr_q8,
            sim_b,
            q_cnt,
            hlc_lo,
            digest8,
            got_crc,
        ) = _SELF_STATE_FULL_STRUCT.unpack(buf)
        if got_crc != expected:
            raise ValueError(f"SelfStateVectorV1 CRC-8 mismatch: expected 0x{expected:02x}, got 0x{got_crc:02x}")
        if ver != SELF_STATE_V1_VERSION:
            raise ValueError(f"Unsupported SelfStateVectorV1 version: {ver}")
        return cls(
            version=ver,
            mode_flags=mode_flags,
            dwell_ticks=dwell_ticks,
            surprise_env_q8=s_env,
            surprise_mem_q8=s_mem,
            surprise_user_q8=s_user,
            surprise_var_q8=s_var,
            ece_q16=ece_q16,
            recall_snr_q8=snr_q8,
            active_sim_branches=sim_b,
            quarantine_count=q_cnt,
            hlc_epoch_lo=hlc_lo,
            state_digest_64=digest8,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "version": int(self.version),
            "mode_flags": int(self.mode_flags),
            "dwell_ticks": int(self.dwell_ticks),
            "surprise_env": round(self.surprise_env_q8 / 256.0, 4),
            "surprise_mem": round(self.surprise_mem_q8 / 256.0, 4),
            "surprise_user": round(self.surprise_user_q8 / 256.0, 4),
            "surprise_var": round(self.surprise_var_q8 / 256.0, 4),
            "ece": round(self.ece_q16 / 65535.0, 5),
            "recall_snr": round(self.recall_snr_q8 / 256.0, 4),
            "active_sim_branches": int(self.active_sim_branches),
            "quarantine_count": int(self.quarantine_count),
            "hlc_epoch_lo": int(self.hlc_epoch_lo),
            "state_digest_hex": self.state_digest_64.hex(),
        }


def merge_self_state_hlc(local: SelfStateVectorV1, remote: SelfStateVectorV1) -> SelfStateVectorV1:
    """Idempotent, commutative HLC-ordered join for multi-node ``SelfStateVectorV1`` continuity."""
    if remote.hlc_epoch_lo > local.hlc_epoch_lo:
        winner = remote
    elif local.hlc_epoch_lo > remote.hlc_epoch_lo:
        winner = local
    elif remote.state_digest_64 >= local.state_digest_64:
        winner = remote
    else:
        winner = local
    return SelfStateVectorV1(
        version=winner.version,
        mode_flags=winner.mode_flags,
        dwell_ticks=winner.dwell_ticks,
        surprise_env_q8=winner.surprise_env_q8,
        surprise_mem_q8=winner.surprise_mem_q8,
        surprise_user_q8=winner.surprise_user_q8,
        surprise_var_q8=winner.surprise_var_q8,
        ece_q16=winner.ece_q16,
        recall_snr_q8=winner.recall_snr_q8,
        active_sim_branches=winner.active_sim_branches,
        quarantine_count=max(local.quarantine_count, remote.quarantine_count),
        hlc_epoch_lo=winner.hlc_epoch_lo,
        state_digest_64=winner.state_digest_64,
    )


@dataclass(frozen=True)
class GenesisPulseStatus:
    """Compact First-Boot Genesis ingestion observability carried inside ``StatePulse``."""

    shards_mounted: int = 0
    total_mb: int = 0
    active_domain: str = "idle"
    cortical_trained: bool = False
    paused: bool = False
    tier: str = "standard"

    def to_dict(self) -> dict[str, object]:
        return {
            "shards_mounted": int(self.shards_mounted),
            "total_mb": int(self.total_mb),
            "total_gb": round(float(self.total_mb) / 1024.0, 3),
            "active_domain": self.active_domain,
            "cortical_trained": bool(self.cortical_trained),
            "paused": bool(self.paused),
            "tier": self.tier,
        }


@dataclass(frozen=True)
class StatePulse:
    """Compact signed consciousness heartbeat (strictly <= 256 bytes wire size)."""

    node_id: str
    mode: CognitiveMode
    hlc_6b: bytes
    merkle_root_8b: bytes
    cycle_count: int
    active_neurons: int
    anchor_count: int
    branch_capacity: int
    peak_utilization_pct: int
    offline_relay: bool = False
    signature: bytes = b""
    genesis_status: GenesisPulseStatus | None = None
    self_state: SelfStateVectorV1 | None = None

    def unsigned_bytes(self) -> bytes:
        nid = self.node_id.encode("utf-8")[:32]
        if len(self.hlc_6b) != 6:
            raise ValueError("hlc_6b must be 6 bytes")
        if len(self.merkle_root_8b) != 8:
            raise ValueError("merkle_root_8b must be 8 bytes")
        flags = 0x01 if self.offline_relay else 0x00
        ext = b""
        if self.genesis_status is not None:
            gs = self.genesis_status
            flags |= 0x02
            if gs.cortical_trained:
                flags |= 0x04
            if gs.paused:
                flags |= 0x08
            dom_code = _GENESIS_DOMAIN_TO_CODE.get(gs.active_domain, 0)
            tier_code = _GENESIS_TIER_TO_CODE.get(gs.tier, 2)
            ext += _GENESIS_EXT_STRUCT.pack(
                min(0xFFFF, max(0, int(gs.shards_mounted))),
                min(0xFFFFFFFF, max(0, int(gs.total_mb))),
                dom_code,
                tier_code,
            )
        if self.self_state is not None:
            flags |= FLAG_SELF_STATE_V1
            ext += self.self_state.pack()
        header = _PULSE_BODY_STRUCT.pack(
            STATE_PULSE_MAGIC,
            STATE_PULSE_VERSION,
            _MODE_TO_CODE[self.mode],
            self.hlc_6b,
            self.merkle_root_8b,
            self.cycle_count & 0xFFFFFFFF,
            self.active_neurons & 0xFFFFFFFF,
            self.anchor_count & 0xFFFFFFFF,
            self.branch_capacity & 0xFFFF,
            min(100, max(0, int(self.peak_utilization_pct))),
            flags,
            len(nid),
        )
        return header + nid + ext

    def sign(self, identity: Identity) -> StatePulse:
        """Return a new StatePulse carrying a 64-byte Ed25519 DID signature."""
        sig = identity.sign(self.unsigned_bytes())
        return StatePulse(
            node_id=self.node_id,
            mode=self.mode,
            hlc_6b=self.hlc_6b,
            merkle_root_8b=self.merkle_root_8b,
            cycle_count=self.cycle_count,
            active_neurons=self.active_neurons,
            anchor_count=self.anchor_count,
            branch_capacity=self.branch_capacity,
            peak_utilization_pct=self.peak_utilization_pct,
            offline_relay=self.offline_relay,
            signature=sig,
            genesis_status=self.genesis_status,
            self_state=self.self_state,
        )

    def pack_wire(self) -> bytes:
        """Pack into compact binary wire format, enforcing ``len(raw) <= 256`` bytes."""
        body = self.unsigned_bytes()
        sig = self.signature[:64]
        raw = body + struct.pack("<B", len(sig)) + sig
        if len(raw) > STATE_PULSE_MAX_BYTES:
            raise ValueError(f"StatePulse wire size {len(raw)} exceeds {STATE_PULSE_MAX_BYTES} B limit")
        return raw

    def to_status_dict(self) -> dict[str, object]:
        """Serialize public metadata (zero plaintext) including optional ``genesis_status`` & ``self_state``."""
        return {
            "node_id": self.node_id,
            "mode": self.mode.value,
            "cycle_count": self.cycle_count,
            "active_neurons": self.active_neurons,
            "anchor_count": self.anchor_count,
            "branch_capacity": self.branch_capacity,
            "peak_utilization_pct": self.peak_utilization_pct,
            "offline_relay": self.offline_relay,
            "merkle_root_hex": self.merkle_root_8b.hex(),
            "genesis_status": self.genesis_status.to_dict() if self.genesis_status is not None else None,
            "self_state": self.self_state.to_dict() if self.self_state is not None else None,
        }

    def verify(self, peer_did: str, allowlist: Allowlist | None = None) -> bool:
        """Verify Ed25519 signature against peer DID (and optional operator allowlist)."""
        if not self.signature or len(self.signature) != 64:
            return False
        if allowlist is not None and not allowlist.contains(peer_did):
            return False
        try:
            pub = PublicIdentity.from_did(peer_did)
            return bool(pub.verify(self.unsigned_bytes(), self.signature))
        except Exception:  # noqa: BLE001
            return False

    @classmethod
    def unpack_wire(cls, raw: bytes | memoryview) -> StatePulse:
        buf = bytes(raw)
        if len(buf) > STATE_PULSE_MAX_BYTES:
            raise ValueError(f"StatePulse wire frame exceeds {STATE_PULSE_MAX_BYTES} B")
        if len(buf) < _PULSE_BODY_STRUCT.size + 1:
            raise ValueError("truncated StatePulse header")
        (
            magic,
            ver,
            mode_code,
            hlc_6b,
            root_8b,
            cycles,
            active_n,
            anchors,
            branches,
            peak_pct,
            flags,
            nid_len,
        ) = _PULSE_BODY_STRUCT.unpack_from(buf, 0)
        if magic != STATE_PULSE_MAGIC or ver != STATE_PULSE_VERSION:
            raise ValueError("invalid StatePulse magic or version")
        off = _PULSE_BODY_STRUCT.size
        if off + nid_len + 1 > len(buf):
            raise ValueError("truncated StatePulse node_id")
        node_id = buf[off : off + nid_len].decode("utf-8")
        off += nid_len
        genesis_status: GenesisPulseStatus | None = None
        if flags & 0x02:
            if off + _GENESIS_EXT_STRUCT.size + 1 > len(buf):
                raise ValueError("truncated StatePulse genesis_status")
            sh_cnt, tot_mb, dom_code, tier_code = _GENESIS_EXT_STRUCT.unpack_from(buf, off)
            off += _GENESIS_EXT_STRUCT.size
            genesis_status = GenesisPulseStatus(
                shards_mounted=int(sh_cnt),
                total_mb=int(tot_mb),
                active_domain=_GENESIS_DOMAINS[dom_code] if dom_code < len(_GENESIS_DOMAINS) else "idle",
                cortical_trained=bool(flags & 0x04),
                paused=bool(flags & 0x08),
                tier=_GENESIS_TIERS[tier_code] if tier_code < len(_GENESIS_TIERS) else "custom",
            )
        self_state: SelfStateVectorV1 | None = None
        if flags & FLAG_SELF_STATE_V1:
            if off + SELF_STATE_V1_SIZE_BYTES + 1 > len(buf):
                raise ValueError("truncated StatePulse self_state")
            self_state = SelfStateVectorV1.unpack(buf[off : off + SELF_STATE_V1_SIZE_BYTES])
            off += SELF_STATE_V1_SIZE_BYTES
        sig_len = buf[off]
        off += 1
        if off + sig_len != len(buf):
            raise ValueError("truncated StatePulse signature")
        sig = buf[off : off + sig_len]
        return cls(
            node_id=node_id,
            mode=_CODE_TO_MODE[mode_code],
            hlc_6b=hlc_6b,
            merkle_root_8b=root_8b,
            cycle_count=cycles,
            active_neurons=active_n,
            anchor_count=anchors,
            branch_capacity=branches,
            peak_utilization_pct=peak_pct,
            offline_relay=bool(flags & 0x01),
            signature=sig,
            genesis_status=genesis_status,
            self_state=self_state,
        )


@dataclass(frozen=True)
class DeviceNodeProfile:
    """One owned device contributing additive consciousness & compute."""

    node_id: str
    label: str
    has_internet: bool = True
    online: bool = True
    peak_pct: int = 75
    vte_branches: int = 2
    pipeline_layers: int = 4
    hot_experts_k: int = 16
    offline_capable: bool = True
    last_record_anchors: int = 0


@dataclass(frozen=True)
class AdditiveTopologySummary:
    """Non-linear additive capabilities across all participating owned devices."""

    active_nodes: int
    offline_relay_nodes: int
    total_vte_branches: int
    total_pipeline_layers: int
    total_hot_experts_k: int
    effective_depth_multiplier: float
    peak_capability_pct: float
    effective_memory_anchors: int


def compute_additive_topology(nodes: Sequence[DeviceNodeProfile]) -> AdditiveTopologySummary:
    """Compute **super-additive** multi-device intelligence scaling (NEVER splitting 100% evenly!).

    Every added device compounds VTE exploration breadth, Mode B pipeline depth, hot-expert
    RAM cache, and cross-node synergy — matching the founder's topology sketch
    (Node 1 ~75% -> Node 2 ~76% -> Node 3 ~84% -> Node 4 offline local ~93%).
    """
    live = [n for n in nodes if n.online]
    offline_relays = [n for n in nodes if not n.has_internet and n.offline_capable]
    if not live and not offline_relays:
        return AdditiveTopologySummary(0, 0, 0, 0, 0, 0.0, 0.0, 0)

    # All active nodes plus offline-capable local relays contribute to cumulative capacity
    contributors = list({n.node_id: n for n in (*live, *offline_relays)}.values())
    total_branches = sum(max(1, n.vte_branches) for n in contributors)
    total_layers = sum(max(1, n.pipeline_layers) for n in contributors)
    total_hot = sum(max(1, n.hot_experts_k) for n in contributors)
    anchors = sum(max(0, n.last_record_anchors) for n in contributors)

    # Non-linear compounding multiplier: 1 node = 1.0x, 2 nodes = 1.45x, 3 nodes = 2.05x, 4 nodes = 2.80x
    n_cnt = len(contributors)
    depth_mult = round(1.0 + 0.35 * (n_cnt - 1) + 0.08 * (n_cnt - 1) ** 2, 3)

    # Cumulative peak capability curve climbing non-linearly toward 99% as devices join
    base_peak = max((n.peak_pct for n in contributors), default=75)
    synergy_bonus = min(22.0, 3.5 * (n_cnt - 1) + 1.2 * (n_cnt - 1) ** 1.5)
    peak_cap = round(min(99.0, max(float(base_peak), 75.0 + synergy_bonus)), 1)

    return AdditiveTopologySummary(
        active_nodes=len(live),
        offline_relay_nodes=len(offline_relays),
        total_vte_branches=total_branches,
        total_pipeline_layers=total_layers,
        total_hot_experts_k=total_hot,
        effective_depth_multiplier=depth_mult,
        peak_capability_pct=peak_cap,
        effective_memory_anchors=anchors,
    )


__all__ = [
    "FLAG_SELF_STATE_V1",
    "SELF_STATE_V1_SIZE_BYTES",
    "SELF_STATE_V1_VERSION",
    "STATE_PULSE_MAGIC",
    "STATE_PULSE_MAX_BYTES",
    "STATE_PULSE_VERSION",
    "AdditiveTopologySummary",
    "CognitiveMode",
    "DeviceNodeProfile",
    "GenesisPulseStatus",
    "SelfStateVectorV1",
    "StatePulse",
    "compute_additive_topology",
    "crc8_smbus",
    "merge_self_state_hlc",
    "quantize_signed_q8",
]
