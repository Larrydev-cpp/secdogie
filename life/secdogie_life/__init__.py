"""SecDogie ALI (Artificial Life Intelligence) 24/7 Continuous Consciousness Layer (``secdogie-life``)."""
from __future__ import annotations

from .ambient_stream import (
    AMBIENT_PULSE_MAGIC,
    AMBIENT_PULSE_MAX_BYTES,
    AMBIENT_PULSE_VERSION,
    DOMAIN_CATEGORIES,
    FORBIDDEN_AMBIENT_KEYS,
    AmbientStimulusPulse,
    AmbientStreamAbsorber,
    classify_domain_category,
    find_forbidden_ambient_key,
)
from .daemon import LifeConfig, LifeDaemon, MicroCycleReport, PendingGoal, main
from .edge_bridge import EdgeBridgeError, EdgeSignalingClient
from .genesis_bootstrap import (
    DEFAULT_DOMAINS,
    GenesisBootstrapConfig,
    GenesisBootstrapper,
    GenesisStatus,
    partition_domains_for_nodes,
)
from .hlc import HybridLogicalClock, MergeReport, MerkleAnchorDAG
from .local_api import (
    DEFAULT_ALLOWED_ORIGINS,
    DEFAULT_LOCAL_API_HOST,
    DEFAULT_LOCAL_API_PORT,
    LocalLifeBridge,
    is_allowed_origin,
)
from .pulse import (
    STATE_PULSE_MAGIC,
    STATE_PULSE_MAX_BYTES,
    STATE_PULSE_VERSION,
    AdditiveTopologySummary,
    CognitiveMode,
    DeviceNodeProfile,
    GenesisPulseStatus,
    StatePulse,
    compute_additive_topology,
)
from .utterance_gate import (
    FORBIDDEN_CHATTY_PHRASES,
    ProactiveEvent,
    ProactiveUtteranceScheduler,
    SpeakTrigger,
    UserFocusState,
    UtteranceDecision,
    UtteranceGate,
)

__all__ = [
    "AMBIENT_PULSE_MAGIC",
    "AMBIENT_PULSE_MAX_BYTES",
    "AMBIENT_PULSE_VERSION",
    "DEFAULT_ALLOWED_ORIGINS",
    "DEFAULT_DOMAINS",
    "DEFAULT_LOCAL_API_HOST",
    "DEFAULT_LOCAL_API_PORT",
    "DOMAIN_CATEGORIES",
    "FORBIDDEN_AMBIENT_KEYS",
    "FORBIDDEN_CHATTY_PHRASES",
    "STATE_PULSE_MAGIC",
    "STATE_PULSE_MAX_BYTES",
    "STATE_PULSE_VERSION",
    "AdditiveTopologySummary",
    "AmbientStimulusPulse",
    "AmbientStreamAbsorber",
    "CognitiveMode",
    "DeviceNodeProfile",
    "EdgeBridgeError",
    "EdgeSignalingClient",
    "GenesisBootstrapConfig",
    "GenesisBootstrapper",
    "GenesisPulseStatus",
    "GenesisStatus",
    "HybridLogicalClock",
    "LifeConfig",
    "LifeDaemon",
    "LocalLifeBridge",
    "MergeReport",
    "MerkleAnchorDAG",
    "MicroCycleReport",
    "PendingGoal",
    "ProactiveEvent",
    "ProactiveUtteranceScheduler",
    "SpeakTrigger",
    "StatePulse",
    "UserFocusState",
    "UtteranceDecision",
    "UtteranceGate",
    "classify_domain_category",
    "compute_additive_topology",
    "find_forbidden_ambient_key",
    "is_allowed_origin",
    "main",
    "partition_domains_for_nodes",
]
