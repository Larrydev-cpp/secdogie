"""Silent-by-Default UtteranceGate (Anti-LLM Verbosity Guard between ``life/`` and ``dialogue/``).

SecDogie ALI defaults to **silent internal computation** in binary / 16K coordinate space.
It NEVER emits unprompted smalltalk, polite filler, self-introduction templates, or fake
"noted in working memory" boilerplate.

Natural language output is permitted ONLY under three explicit triggers:
1. ``HUMAN_CALL`` — explicit human input or direct summon;
2. ``RISK_THRESHOLD`` — safety risk score crosses ``sure_at`` boundary;
3. ``VERIFIED_MILESTONE`` — background ``GoalStack`` yields an objectively verified outcome.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class SpeakTrigger(str, Enum):
    NONE = "none"
    HUMAN_CALL = "human_call"
    RISK_THRESHOLD = "risk_threshold"
    VERIFIED_MILESTONE = "verified_milestone"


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


class UtteranceGate:
    """Enforces Silent-by-Default low-entropy expression for SecDogie ALI."""

    def __init__(
        self,
        *,
        sure_at: float = 0.75,
        max_chars: int = 280,
    ) -> None:
        self.sure_at = float(sure_at)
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
        intent_uncertain: bool = False,
    ) -> UtteranceDecision:
        """Decide whether ALI stays silent (default) or emits a distilled utterance."""
        trigger = SpeakTrigger.NONE
        if risk_score >= self.sure_at:
            trigger = SpeakTrigger.RISK_THRESHOLD
        elif human_called:
            trigger = SpeakTrigger.HUMAN_CALL
        elif verified_milestone:
            trigger = SpeakTrigger.VERIFIED_MILESTONE

        if trigger is SpeakTrigger.NONE:
            return UtteranceDecision(
                should_speak=False,
                trigger=SpeakTrigger.NONE,
                utterance="",
                reason="silent_by_default",
            )

        if intent_uncertain and not candidate_text.strip():
            # Stay concise or silent when intent is unclear rather than rambling
            return UtteranceDecision(
                should_speak=False,
                trigger=trigger,
                utterance="",
                reason="uncertain_intent_stay_silent",
            )

        distilled, stripped = self._distill(candidate_text)
        if not distilled:
            return UtteranceDecision(
                should_speak=False,
                trigger=trigger,
                utterance="",
                reason="suppressed_chatty_boilerplate" if stripped else "empty_utterance",
                suppressed_chatter=stripped,
            )

        return UtteranceDecision(
            should_speak=True,
            trigger=trigger,
            utterance=distilled,
            reason=f"triggered_by_{trigger.value}",
            suppressed_chatter=stripped,
        )


__all__ = [
    "FORBIDDEN_CHATTY_PHRASES",
    "SpeakTrigger",
    "UtteranceDecision",
    "UtteranceGate",
]
