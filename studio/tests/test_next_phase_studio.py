"""Studio integration tests for Module 4 (microplanner presentation) and Module 5 (desktop harness telemetry)."""
from __future__ import annotations

import time
from pathlib import Path

from secdogie_citadel.cortex import genome as G
from secdogie_citadel.cortex import questions as Q
from secdogie_citadel.cortex.apprentice import Ledger
from secdogie_citadel.cortex.core import Understanding
from secdogie_dialogue.dialogue import Entry
from secdogie_dialogue.microplanner import INTERNAL_SURVEY_STEMS, is_dead_end
from secdogie_dialogue.protocol import DialoguePacket, DialogueType
from secdogie_identity import Identity
from secdogie_studio.app import Presence
from secdogie_studio.companion import line_from, moments_from, think_through


class _FakeSnap:
    initialized = True
    busy = False
    node_state = "running"
    node_did = "did:key:hub-pc"
    app_did = "did:key:app-pc"
    operator_did = "did:key:op-pc"
    roles = ("hub",)
    listen = "127.0.0.1:9000"
    error = ""
    log = ()


class _FakeProfile:
    def __init__(self, root: Path):
        self.root = root
        self.thinker_config = root / "thinker.json"
        self.cortex = root / "cortex"
        self._op = Identity.generate()
        self._node = Identity.generate()
        self.node_key = root / "node.key"
        self._node.save(self.node_key)

    def operator_did(self) -> str:
        return self._op.did

    def name(self) -> str:
        return "Alice"


class _FakeController:
    def __init__(self, root: Path):
        self.profile = _FakeProfile(root)
        self._snap = _FakeSnap()

    def snapshot(self):
        return self._snap

    def ready(self):
        return None


def test_studio_moments_hide_internal_14q_survey_and_11_enum_buttons():
    effect_q = Q.BY_ID["effect"]
    raw_opts = tuple(zh for _, _, zh in effect_q.answers)
    assert len(raw_opts) > 10  # 13 raw enum options

    probe = DialoguePacket(
        "p-survey",
        DialogueType.SOCRATIC_QUESTION,
        effect_q.zh,
        suggested_options=raw_opts,
    )
    (card,) = moments_from((probe,), (), (), {}, 100.0, lang="zh")

    # User-facing card hides internal stem and trims to 2–3 concrete options
    assert card.says not in INTERNAL_SURVEY_STEMS
    assert 2 <= len(card.options) <= 3
    # Internal 14-Q detail is preserved ONLY inside collapsible details
    detail_dict = dict(card.details)
    assert any("折叠" in k for k in detail_dict)
    assert effect_q.zh in detail_dict.values()


def test_studio_line_from_rescues_dead_end_and_hides_survey_prompt():
    # Dead-end fallback "明白，我在听" is blocked & rescued
    rescued = line_from(Entry("agent", DialogueType.SYSTEM_STATUS, "say: 明白，我在听"), {}, lang="zh")
    assert rescued is not None
    assert not is_dead_end(rescued["text"])
    assert "明白，我在听" not in rescued["text"]

    # Raw 14-question prompt in transcript is rendered as natural clarification
    raw_q = Entry(
        "agent",
        DialogueType.SOCRATIC_QUESTION,
        Q.BY_ID["others"].zh,
        probe_id="p2",
        options=tuple(zh for _, _, zh in Q.BY_ID["others"].answers),
    )
    shown = line_from(raw_q, {}, lang="zh")
    assert shown is not None
    assert shown["text"] not in INTERNAL_SURVEY_STEMS


def test_studio_think_through_exposes_natural_clarify_and_collapsed_reasoning():
    def _ans():
        out = {}
        for q in Q.QUESTIONS:
            a = "task" if q.id == "kind" else ("no" if q.id == "clear" else q.default)
            sure = 0.90 if q.id == "clear" else 0.98
            rest = (1.0 - sure) / max(1, len(q.answers) - 1)
            out[q.id] = (a, sure, tuple(sure if c == a else rest for c in q.choices))
        return out

    class _Stand:
        genome = G.default()
        ledger = Ledger()

        def understand(self, texts, contexts=None, recall=True):
            return [Understanding(t, _ans(), 0.35, ("打开",)) for t in texts]

    v = think_through(None, "打开", now=time.time(), cortex=_Stand())
    assert v["verdict"] == "clarify"
    assert v["reasoningDetailsCollapsed"] is True
    nc = v["naturalClarify"]
    assert nc is not None
    assert nc["text"] not in INTERNAL_SURVEY_STEMS
    assert 2 <= len(nc["options"]) <= 3


def test_studio_presence_exposes_desktop_harness_telemetry_strictly_read_only(tmp_path):
    presence = Presence(_FakeController(tmp_path), idle=lambda: 5.0, clock=lambda: 500.0)
    s0 = presence.tick()
    assert s0["desktopContext"]["readOnly"] is True
    assert s0["desktopContext"]["harness"]["perceptionOrder"] == [
        "native_ax",
        "atlas_readonly_memory",
        "cli_mcp_direct",
    ]

    presence.update_desktop_harness(
        {
            "axBackend": "windows_uia",
            "directInterfaceCalls": 3,
            "precipitatedMacros": 2,
            "lastExecution": {"ok": True, "status": "passed", "dispatchMode": "ui_macro_direct"},
        }
    )
    s1 = presence.tick()
    h = s1["desktopContext"]["harness"]
    assert s1["desktopContext"]["readOnly"] is True
    assert h["readOnlyBoundary"] is True
    assert h["directInterfaceCalls"] == 3
    assert h["precipitatedMacros"] == 2
    assert h["lastExecution"]["dispatchMode"] == "ui_macro_direct"


def test_studio_never_shows_internal_talk_read_and_surfaces_thinker_error(tmp_path):
    import json

    from secdogie_studio.companion import format_thinker_error, whisper_from

    # 1. Internal cortex reading for talk/ask must NEVER dump "我读到的：提问或求建议…" as chat text
    raw_talk_read = Entry(
        "agent",
        DialogueType.SYSTEM_STATUS,
        "read: " + json.dumps({
            "title": "今天天气怎么样",
            "verdict": "talk",
            "because": "talk",
            "source": "",
            "answers": {"kind": ["ask", 0.99]},
        }, ensure_ascii=False),
    )
    assert line_from(raw_talk_read, {}, lang="zh") is None
    assert whisper_from(raw_talk_read, 1, 100.0, lang="zh") is None

    # 2. thinker_err status line renders as an explicit warn pill + warm whisper
    err_payload = {
        "code": "auth_failed",
        "reason_zh": "API Key 无效或未授权 · HTTP 401",
        "reason_en": "Invalid API key or unauthorized · HTTP 401",
        "status_code": 401,
        "provider": "openai",
        "detail": "Unauthorized",
    }
    err_entry = Entry("agent", DialogueType.SYSTEM_STATUS, "thinker_err: " + json.dumps(err_payload, ensure_ascii=False))
    rendered = line_from(err_entry, {}, lang="zh")
    assert rendered is not None
    assert rendered["who"] == "warn" and rendered["tone"] == "warn"
    assert "HTTP 401" in rendered["text"] and "本地模式" in rendered["text"]
    w = whisper_from(err_entry, 2, 100.0, lang="zh")
    assert w is not None and w.tone == "warm" and "HTTP 401" in w.text
    assert "local mode" in format_thinker_error(err_payload, "en")

    # 3. Presence exposes live thinkerError from companion and clears it on dismiss / reconfigure
    class _FakeCompanion:
        mesh = "home"

        def __init__(self, msg: str):
            self.lang = "zh"
            self._msg = msg

        def thinker_error(self) -> str:
            return self._msg

        def dismiss_thinker_error(self) -> None:
            self._msg = ""

        def node_status(self, timeout: float = 3.0):
            return None

        def rules_in_force(self, timeout: float = 3.0):
            return {"active": []}

        def new_whispers(self):
            return []

        def moments(self):
            return []

        def conversation(self):
            return []

        def busy(self):
            return False

        def log_lines(self, n: int = 40):
            return []

    presence = Presence(_FakeController(tmp_path), idle=lambda: 5.0, clock=lambda: 500.0)
    presence.companion = _FakeCompanion(rendered["text"])
    snap = presence.tick()
    assert "HTTP 401" in snap["thinkerError"]
    assert "HTTP 401" in snap["thinker"]["error"]

    presence.clear_thinker()
    snap2 = presence.tick()
    assert snap2["thinkerError"] == ""
    assert snap2["thinker"]["error"] == ""


def test_studio_set_user_name_and_human_failure_reason(tmp_path):
    from secdogie_studio.profile import create_profile

    prof = create_profile(tmp_path / "p", b"correct horse battery", kdf="min", name="初始名")

    class _Ctl:
        def __init__(self):
            self.profile = prof

        def snapshot(self):
            return _FakeSnap()

        def ready(self):
            return None

    pres = Presence(_Ctl(), idle=lambda: 5.0, clock=lambda: 500.0)
    assert pres.tick()["you"] == "初始名"
    pres.set_user_name("小王")
    assert prof.name() == "小王"
    assert pres.tick()["you"] == "小王"

    no_key = line_from(
        Entry("agent", DialogueType.SYSTEM_STATUS, "goal g1 finished: exit 1 -- no API key resolved"),
        {"g1": "整理周报"},
        lang="zh",
    )
    assert no_key is not None and "API Key" in no_key["text"] and "退出码" not in no_key["text"]

    no_mod = line_from(
        Entry("agent", DialogueType.SYSTEM_STATUS, "goal g2 finished: exit 1 -- secdogie_agent not installed"),
        {"g2": "整理周报"},
        lang="en",
    )
    assert no_mod is not None and "desktop action module not installed" in no_mod["text"]


