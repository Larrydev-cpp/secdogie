"""SecDogie ALI (Artificial Life Intelligence) 24/7 Continuous Consciousness Layer (``secdogie-life``)."""
from __future__ import annotations

from .daemon import LifeConfig, LifeDaemon, MicroCycleReport, PendingGoal, main
from .hlc import HybridLogicalClock, MergeReport, MerkleAnchorDAG
from .pulse import (
    STATE_PULSE_MAGIC,
    STATE_PULSE_MAX_BYTES,
    STATE_PULSE_VERSION,
    AdditiveTopologySummary,
    CognitiveMode,
    DeviceNodeProfile,
    StatePulse,
    compute_additive_topology,
)
from .utterance_gate import (
    FORBIDDEN_CHATTY_PHRASES,
    SpeakTrigger,
    UtteranceDecision,
    UtteranceGate,
)

__all__ = [
    "FORBIDDEN_CHATTY_PHRASES",
    "STATE_PULSE_MAGIC",
    "STATE_PULSE_MAX_BYTES",
    "STATE_PULSE_VERSION",
    "AdditiveTopologySummary",
    "CognitiveMode",
    "DeviceNodeProfile",
    "HybridLogicalClock",
    "LifeConfig",
    "LifeDaemon",
    "MergeReport",
    "MerkleAnchorDAG",
    "MicroCycleReport",
    "PendingGoal",
    "SpeakTrigger",
    "StatePulse",
    "UtteranceDecision",
    "UtteranceGate",
    "compute_additive_topology",
    "main",
]
