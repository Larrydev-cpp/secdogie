"""Proactive Utterance Scheduler & Anti-Cliché Gate between ``life/`` and ``dialogue/``.

SecDogie ALI is **not** a passive prompt-response chatbot waiting for a user to type first,
nor a noisy assistant spamming filler. It maintains continuous background computation and
proactively opens dialogue across **five structured scenarios** governed by:

1. **Information Gain / Surprise** (DMN introspection or overnight Synthetic Sleep discovers
   a non-obvious causal link across 30B HippocampalAnchors or code modules);
2. **Offline Relay Report** (e.g. Node 4 reconnects after evolving from ``Last Record`` and
   finishes zero-conflict 30B Merkle-DAG merge);
3. **Risk & Anomaly Alert** (risk/deadlock crosses ``sure_at`` threshold — bypasses focus lock);
4. **Long-Horizon GoalStack Fork Confirmation** (background plan reaches a decision fork);
5. **Direct Human Reply / Topic Initiation** (instant response, zero LLM clichés, bypasses cooldown).

Scheduling strictly respects **User Focus Avoidance** (defers non-urgent insights during
``DEEP_FOCUS`` until focus relaxes) and a **Cooldown Window** (preventing chatter spam),
while emitting structured ``ProactiveEvent`` payloads into both a local event queue and
WebRTC sync outbox.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class SpeakTrigger(str, Enum):
    NONE = "none"
    HUMAN_CALL = "human_call"
    RISK_THRESHOLD = "risk_threshold"
    VERIFIED_MILESTONE = "verified_milestone"
    # v2.1 Proactive Dialogue Stream triggers
    DMN_ASSOCIATION = "dmn_association"
    SLEEP_INSIGHT = "sleep_insight"
    OFFLINE_RELAY_REPORT = "offline_relay_report"
    GOAL_FORK_CONFIRM = "goal_fork_confirm"
    VERIFIED_DISCOVERY = "verified_discovery"


class UserFocusState(str, Enum):
    AVAILABLE = "available"
    BUSY = "busy"
    DEEP_FOCUS = "deep_focus"


# Forbidden verbose LLM cliché prefixes/boilerplate (never emitted by ALI)
FORBIDDEN_CHATTY_PHRASES: tuple[str, ...] = (
    "记下了，已经放在你当前设备的工作记忆里",
    "记下了，已经放在工作记忆里",
    "作为一个人工智能",
    "作为一个ai",
    "很高兴为您服务",
    "好的，没问题！",
    "as an ai",
    "as a large language model",
    "sure! i'd be happy to",
    "certainly! here is",
    "noted and held in your local working memory",
)

_CLICHE_STRIP_PREFIXES: tuple[str, ...] = (
    "好的，没问题，",
    "好的，没问题。",
    "很高兴为你解答：",
    "当然可以，",
    "sure! ",
    "certainly! ",
    "of course! ",
    "great question! ",
)


@dataclass(frozen=True)
class UtteranceDecision:
    """Result of passing a candidate internal event through ``UtteranceGate``."""

    should_speak: bool
    trigger: SpeakTrigger
    utterance: str
    reason: str
    suppressed_chatter: bool = False
    deferred: bool = False
    surprise_score: float = 0.0
    provenance: str = ""


@dataclass(frozen=True)
class ProactiveEvent:
    """Structured proactive message queued for local UI and WebRTC multi-device sync."""

    event_id: str
    trigger: SpeakTrigger
    utterance: str
    provenance: str
    surprise_score: float
    risk_score: float
    node_id: str
    created_at: float
    anchor_ids: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "trigger": self.trigger.value,
            "utterance": self.utterance,
            "provenance": self.provenance,
            "surprise_score": round(self.surprise_score, 4),
            "risk_score": round(self.risk_score, 4),
            "node_id": self.node_id,
            "created_at": round(self.created_at, 3),
            "anchor_ids": list(self.anchor_ids),
            "metadata": dict(self.metadata),
        }


class UtteranceGate:
    """Enforces low-entropy, zero-cliché expression & proactive threshold gating."""

    def __init__(
        self,
        *,
        sure_at: float = 0.75,
        surprise_threshold: float = 0.65,
        max_chars: int = 320,
    ) -> None:
        self.sure_at = float(sure_at)
        self.surprise_threshold = float(surprise_threshold)
        self.max_chars = int(max_chars)

    def _distill(self, text: str) -> tuple[str, bool]:
        """Strip chatty LLM fluff and reject banned boilerplate templates."""
        clean = (text or "").strip()
        if not clean:
            return "", False
        low = clean.lower()
        for banned in FORBIDDEN_CHATTY_PHRASES:
            if banned in low:
                return "", True
        trimmed = False
        changed = True
        while changed and clean:
            changed = False
            low = clean.lower()
            for pref in _CLICHE_STRIP_PREFIXES:
                if low.startswith(pref):
                    clean = clean[len(pref) :].strip()
                    trimmed = True
                    changed = True
                    break
        if len(clean) > self.max_chars:
            clean = clean[: self.max_chars - 1].rstrip() + "…"
        return clean, trimmed

    def evaluate(
        self,
        *,
        candidate_text: str = "",
        human_called: bool = False,
        risk_score: float = 0.0,
        verified_milestone: bool = False,
        verified_discovery: bool = False,
        surprise_score: float = 0.0,
        offline_merged_count: int = 0,
        goal_fork_pending: bool = False,
        from_sleep: bool = False,
        provenance: str = "",
        intent_uncertain: bool = False,
    ) -> UtteranceDecision:
        """Decide whether ALI stays silent or emits a distilled proactive/reactive utterance."""
        trigger = SpeakTrigger.NONE
        if risk_score >= self.sure_at:
            trigger = SpeakTrigger.RISK_THRESHOLD
        elif human_called:
            trigger = SpeakTrigger.HUMAN_CALL
        elif offline_merged_count > 0:
            trigger = SpeakTrigger.OFFLINE_RELAY_REPORT
        elif goal_fork_pending:
            trigger = SpeakTrigger.GOAL_FORK_CONFIRM
        elif verified_discovery:
            trigger = SpeakTrigger.VERIFIED_DISCOVERY
        elif surprise_score >= self.surprise_threshold:
            trigger = SpeakTrigger.SLEEP_INSIGHT if from_sleep else SpeakTrigger.DMN_ASSOCIATION
        elif verified_milestone:
            trigger = SpeakTrigger.VERIFIED_MILESTONE

        if trigger is SpeakTrigger.NONE:
            return UtteranceDecision(
                should_speak=False,
                trigger=SpeakTrigger.NONE,
                utterance="",
                reason="silent_by_default",
                surprise_score=float(surprise_score),
                provenance=provenance,
            )

        if intent_uncertain and not candidate_text.strip():
            return UtteranceDecision(
                should_speak=False,
                trigger=trigger,
                utterance="",
                reason="uncertain_intent_stay_silent",
                surprise_score=float(surprise_score),
                provenance=provenance,
            )

        distilled, stripped = self._distill(candidate_text)
        if not distilled:
            return UtteranceDecision(
                should_speak=False,
                trigger=trigger,
                utterance="",
                reason="suppressed_chatty_boilerplate" if stripped else "empty_utterance",
                suppressed_chatter=stripped,
                surprise_score=float(surprise_score),
                provenance=provenance,
            )

        return UtteranceDecision(
            should_speak=True,
            trigger=trigger,
            utterance=distilled,
            reason=f"triggered_by_{trigger.value}",
            suppressed_chatter=stripped,
            surprise_score=float(surprise_score),
            provenance=provenance or trigger.value,
        )


class ProactiveUtteranceScheduler:
    """Schedules proactive ALI utterances with focus-state avoidance, cooldown & event queues.

    Urgent triggers (``RISK_THRESHOLD`` and ``HUMAN_CALL``) bypass cooldown and ``DEEP_FOCUS``.
    Non-urgent proactive triggers (``DMN_ASSOCIATION``, ``SLEEP_INSIGHT``,
    ``OFFLINE_RELAY_REPORT``, ``GOAL_FORK_CONFIRM``, ``VERIFIED_MILESTONE``) respect
    ``cooldown_s`` and are held in ``deferred_queue`` while the user is in ``DEEP_FOCUS``.
    """

    def __init__(
        self,
        *,
        node_id: str = "node-local",
        gate: UtteranceGate | None = None,
        cooldown_s: float = 120.0,
        focus_state: UserFocusState = UserFocusState.AVAILABLE,
        now_fn=None,
    ) -> None:
        self.node_id = node_id
        self.gate = gate or UtteranceGate()
        self.cooldown_s = max(0.0, float(cooldown_s))
        self.focus_state = focus_state
        self._now_fn = now_fn or time.time
        self._last_proactive_ts: float = -1e12
        self.event_queue: list[ProactiveEvent] = []
        self.webrtc_outbox: list[dict[str, Any]] = []
        self.deferred_queue: list[ProactiveEvent] = []

    def set_focus_state(self, state: UserFocusState) -> list[ProactiveEvent]:
        """Update user focus state; flushing deferred insights when focus returns to AVAILABLE."""
        self.focus_state = state
        flushed: list[ProactiveEvent] = []
        if state is UserFocusState.AVAILABLE and self.deferred_queue:
            now = float(self._now_fn())
            while self.deferred_queue:
                ev = self.deferred_queue.pop(0)
                self.event_queue.append(ev)
                self.webrtc_outbox.append(ev.to_dict())
                flushed.append(ev)
            self._last_proactive_ts = now
        return flushed

    def consider(
        self,
        *,
        candidate_text: str = "",
        human_called: bool = False,
        risk_score: float = 0.0,
        verified_milestone: bool = False,
        verified_discovery: bool = False,
        surprise_score: float = 0.0,
        offline_merged_count: int = 0,
        goal_fork_pending: bool = False,
        from_sleep: bool = False,
        provenance: str = "",
        anchor_ids: tuple[str, ...] = (),
        metadata: dict[str, Any] | None = None,
    ) -> tuple[UtteranceDecision, ProactiveEvent | None]:
        """Evaluate a candidate event and emit, defer, or suppress it."""
        dec = self.gate.evaluate(
            candidate_text=candidate_text,
            human_called=human_called,
            risk_score=risk_score,
            verified_milestone=verified_milestone,
            verified_discovery=verified_discovery,
            surprise_score=surprise_score,
            offline_merged_count=offline_merged_count,
            goal_fork_pending=goal_fork_pending,
            from_sleep=from_sleep,
            provenance=provenance,
        )
        if not dec.should_speak:
            return dec, None

        now = float(self._now_fn())
        is_urgent = dec.trigger in (SpeakTrigger.RISK_THRESHOLD, SpeakTrigger.HUMAN_CALL)
        ev = ProactiveEvent(
            event_id=f"ev-{uuid.uuid4().hex[:10]}",
            trigger=dec.trigger,
            utterance=dec.utterance,
            provenance=dec.provenance,
            surprise_score=float(surprise_score),
            risk_score=float(risk_score),
            node_id=self.node_id,
            created_at=now,
            anchor_ids=tuple(anchor_ids),
            metadata=dict(metadata or {}),
        )

        if not is_urgent:
            if self.focus_state is UserFocusState.DEEP_FOCUS:
                self.deferred_queue.append(ev)
                return (
                    UtteranceDecision(
                        should_speak=False,
                        trigger=dec.trigger,
                        utterance=dec.utterance,
                        reason="deferred_deep_focus",
                        suppressed_chatter=dec.suppressed_chatter,
                        deferred=True,
                        surprise_score=dec.surprise_score,
                        provenance=dec.provenance,
                    ),
                    None,
                )
            if (now - self._last_proactive_ts) < self.cooldown_s:
                self.deferred_queue.append(ev)
                return (
                    UtteranceDecision(
                        should_speak=False,
                        trigger=dec.trigger,
                        utterance=dec.utterance,
                        reason="deferred_cooldown",
                        suppressed_chatter=dec.suppressed_chatter,
                        deferred=True,
                        surprise_score=dec.surprise_score,
                        provenance=dec.provenance,
                    ),
                    None,
                )
            self._last_proactive_ts = now

        self.event_queue.append(ev)
        self.webrtc_outbox.append(ev.to_dict())
        return dec, ev

    def drain_events(self) -> list[ProactiveEvent]:
        items = list(self.event_queue)
        self.event_queue.clear()
        return items

    def drain_webrtc_outbox(self) -> list[dict[str, Any]]:
        items = list(self.webrtc_outbox)
        self.webrtc_outbox.clear()
        return items


__all__ = [
    "FORBIDDEN_CHATTY_PHRASES",
    "ProactiveEvent",
    "ProactiveUtteranceScheduler",
    "SpeakTrigger",
    "UserFocusState",
    "UtteranceDecision",
    "UtteranceGate",
]
