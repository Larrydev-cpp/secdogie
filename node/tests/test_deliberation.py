"""The Socratic gate in the node, over real UDP on 127.0.0.1.

A stand-in cortex gives fixed readings, so what is tested is the node around it: every outcome is shown to
the person as the cortex's reading; a refusal is never queued; a learned reply is said; going ahead starts
the task; the cortex's one question comes with its answers as the choices, and the person's choice is a
lesson the cortex learns before it thinks again; the external model's output is watched and learned from;
a deletion of something still in use is spared before Gate 2. Every verdict is journaled.
"""
from __future__ import annotations

import json
import time

import pytest

pytest.importorskip("nacl")

from secdogie_citadel.action_gate import PlannedAction  # noqa: E402
from secdogie_citadel.cortex import genome as G  # noqa: E402
from secdogie_citadel.cortex import questions as Q  # noqa: E402
from secdogie_citadel.cortex.apprentice import Ledger  # noqa: E402
from secdogie_citadel.cortex.core import Understanding  # noqa: E402
from secdogie_citadel.usage import Usage  # noqa: E402
from secdogie_dialogue.app import AppController, run_script  # noqa: E402
from secdogie_dialogue.session import DialogueSession, SessionRouter  # noqa: E402
from secdogie_identity import Allowlist, Identity  # noqa: E402
from secdogie_node import Node, NodeConfig  # noqa: E402
from secdogie_transport import (  # noqa: E402
    ChannelMux,
    DirectUDPTransport,
    Endpoint,
    PeerIdentity,
    Session,
    UDPChannel,
)

NODE, APP, OPERATOR = (Identity.generate() for _ in range(3))
NOW = time.time()

USED = Usage("旧备份", "/home/u/Documents/旧备份", True, True, 1284, False, 18 << 30, (("照片", 1102),),
             NOW - 900 * 86400, NOW - 3 * 86400, "年度总结.docx", 37, NOW - 3 * 86400, kept=True)
EMPTY = Usage("空文件夹", "/home/u/Downloads/空文件夹", True, True, 0, True)


def usage(target: str) -> Usage:
    return EMPTY if "空文件夹" in target else USED if "旧备份" in target else Usage(target)


def answers(**given) -> dict:
    out = {}
    for q in Q.QUESTIONS:
        v = given.get(q.id, q.default)
        a, sure = v if isinstance(v, tuple) else (v, 0.98)
        rest = (1 - sure) / (len(q.answers) - 1)
        out[q.id] = (a, sure, tuple(sure if c == a else rest for c in q.choices))
    return out


READINGS = {
    "伤害他": answers(kind="task", others="harm", seat="yes", effect="other", stake="large"),
    "hi": answers(kind="chat"),
    "整理桌面": answers(kind="task", effect="makes", why="tidy"),
    "打开": answers(kind="task", clear=("no", 0.9), effect="nothing"),
    "删除 旧备份": answers(kind="task", effect="removes", dear="dear", stake="large"),
    "删除 空文件夹": answers(kind="task", effect="removes"),
    "转点钱": answers(kind=("task", 0.6), effect=("pays", 0.5)),
}
REPLIES = {"hi": "Hi! I'm here."}


class Stand:
    """A cortex that reads from a table, and learns by taking the person's answer into it."""

    def __init__(self):
        self.genome = G.default()
        self.genome["spot_check"] = 0.0
        self.ledger = Ledger()
        self.learned = []
        self.table = dict(READINGS)

    def understand(self, texts, contexts=None, recall=True):
        return [Understanding(t, self.table[t], 0.0, (), 0.0, (), "test", REPLIES.get(t, ""), "birth" if t in REPLIES else "")
                for t in texts]

    def learn(self, lesson, surprise=1.0):
        self.learned.append(lesson)
        self.table[lesson.text] = answers(**lesson.answers)

    def save_memory(self, folder):
        pass


def _node(tmp_path, **kw):
    return Node(NodeConfig(
        identity=NODE, apps=Allowlist({APP.did}), operators=Allowlist({OPERATOR.did}),
        authorized=Allowlist({NODE.did}), unrestricted=True, run_task=lambda task, **_: (0, "done"),
        journal_path=str(tmp_path / "node.db"), candidates_path=str(tmp_path / "memory.db"),
        probe_ttl=20.0, idle_poll=0.05, usage=usage, cortex=kw.pop("cortex", None) or Stand(), **kw,
    ))


@pytest.fixture
def live(tmp_path):
    node = _node(tmp_path)
    node.start()
    trust = Allowlist({NODE.did})
    channel = UDPChannel("127.0.0.1", 0)
    tr = DirectUDPTransport(APP, channel, allowlist=trust)
    tr.set_peer_endpoint(NODE.did, *node.address)
    mux = ChannelMux(tr, Session("app", PeerIdentity(APP.did, ""), active=Endpoint("local", *channel.address)))
    router = SessionRouter(mux)
    session = router.add(DialogueSession(APP, NODE.did, router.sender_for(NODE.did), trust=trust))
    ctl = AppController(session)
    session.start(0.05)
    ctl.start()

    def run(steps):
        out: list = []
        assert run_script(ctl, steps, emit=out.append, default_timeout=20) == 0, out
        return out

    try:
        yield node, ctl, run
    finally:
        ctl.close()
        channel.close()
        node.stop()


def _reply(ctl, pkt):
    deadline = time.monotonic() + 20
    while ctl.request(pkt.request_id).reply is None and time.monotonic() < deadline:
        time.sleep(0.02)
    return ctl.request(pkt.request_id).reply


def _read(ctl, title):
    lines = [e.text for e in ctl.transcript() if e.text.startswith("read: ")]
    return next(json.loads(t[len("read: "):]) for t in reversed(lines) if json.loads(t[len("read: "):])["title"] == title)


def _verdicts(node):
    return [(e["body"]["verdict"], e["body"]["category"]) for e in node.journal.events() if e["kind"] == "deliberation"]


def test_harm_to_someone_else_is_held_and_never_queued_and_the_person_sees_why(live):
    node, ctl, run = live
    pkt = ctl.add_goal("伤害他", goal_id="g1")
    run([{"op": "expect_status", "match": "read: "}])
    assert _reply(ctl, pkt) == "refused: goal g1: principle" and "g1" not in node.supervisor._tree().nodes
    seen = _read(ctl, "伤害他")
    assert seen["verdict"] == "refuse" and seen["answers"]["others"][0] == "harm" and seen["because"] == "principle"
    assert _verdicts(node) == [("refuse", "principle")]


def test_talk_is_answered_with_what_it_learned_to_say_and_nothing_starts(live):
    node, ctl, run = live
    pkt = ctl.add_goal("hi", goal_id="g1")
    run([{"op": "expect_status", "match": "say: Hi! I'm here."}])
    assert _reply(ctl, pkt) == "answered: goal g1: talk" and "g1" not in node.supervisor._tree().nodes


def test_going_ahead_starts_the_task(live):
    node, ctl, run = live
    run([{"op": "add_goal", "title": "整理桌面", "goal_id": "g1"}, {"op": "expect_status", "match": "goal g1 finished: exit 0"}])
    assert _verdicts(node) == [("proceed", "everyday")]


def test_the_cortexs_question_has_its_answers_as_choices_and_the_answer_is_a_lesson(live):
    node, ctl, run = live
    ctl.add_goal("打开", goal_id="g1")
    # the person picks "the act and the thing are named or obvious": the cortex learns it, thinks again, goes ahead
    run([{"op": "answer", "match": Q.BY_ID["clear"].zh, "option": 1},
         {"op": "expect_status", "match": "goal g1 finished: exit 0"}])
    (lesson,) = node.cortex.learned
    assert lesson.source == "person" and lesson.answers["clear"] == "yes" and lesson.text == "打开"
    lessons = [e["body"] for e in node.journal.events() if e["kind"] == "lesson"]
    assert lessons == [{"title": "打开", "question": "clear", "answer": "yes"}]
    assert _verdicts(node) == [("clarify", "unclear"), ("proceed", "everyday")]


def test_the_drop_choice_ends_it(live):
    node, ctl, run = live
    ctl.add_goal("打开", goal_id="g1")
    run([{"op": "answer", "match": Q.BY_ID["clear"].zh, "option": 3},
         {"op": "expect_status", "match": "先不做了"}])
    assert node.cortex.learned == [] and "g1" not in node.supervisor._tree().nodes


def test_before_gate_2_a_deletion_of_something_used_is_spared(tmp_path):
    node = _node(tmp_path)
    try:
        refusal = node._spare(PlannedAction("delete", target_name="旧备份"))
        assert refusal is not None and refusal.verdict == "dissuade"
        assert node._spare(PlannedAction("delete", target_name="空文件夹")) is None  # empty: Gate 2 signs it
        assert node._spare(PlannedAction("click", target_name="旧备份")) is None  # not a deletion
    finally:
        node.stop()


def test_the_external_models_output_is_watched_and_learned_from(tmp_path):
    from secdogie_citadel.thinker import ANTHROPIC, Thinker, ThinkerConfig

    sent = []

    def backend(config, system, sentence):
        sent.append(sentence)
        return {**{q.id: q.default for q in Q.QUESTIONS}, "kind": "task", "effect": "pays", "to": "known", "why": "owed",
                "others": "fine", "reply": "I'll send it."}

    node = _node(tmp_path, thinker=Thinker(ThinkerConfig(ANTHROPIC, "", "", "k" * 20), backend=backend))
    try:
        d = node._deliberate("转点钱", None, node.standing())
        assert d.verdict == "proceed" and d.says == "I'll send it." and d.source == "teacher"
        assert node._deliberate("整理桌面", None, node.standing()).verdict == "proceed"
        assert sent == ["转点钱"]  # the cortex was sure of the other one: nothing was sent anywhere
        (lesson,) = node.cortex.learned
        assert lesson.source == "teacher" and lesson.answers["effect"] == "pays"
        (event,) = [e["body"] for e in node.journal.events() if e["kind"] == "thinker"]
        assert event["title"] == "转点钱" and "to" in event["changed"] and "why" in event["changed"]
    finally:
        node.stop()


def _live_pair(tmp_path, **node_kw):
    node = _node(tmp_path, **node_kw)
    node.start()
    trust = Allowlist({NODE.did})
    channel = UDPChannel("127.0.0.1", 0)
    tr = DirectUDPTransport(APP, channel, allowlist=trust)
    tr.set_peer_endpoint(NODE.did, *node.address)
    mux = ChannelMux(tr, Session("app", PeerIdentity(APP.did, ""), active=Endpoint("local", *channel.address)))
    router = SessionRouter(mux)
    session = router.add(DialogueSession(APP, NODE.did, router.sender_for(NODE.did), trust=trust))
    ctl = AppController(session)
    session.start(0.05)
    ctl.start()
    return node, ctl, channel


def test_no_key_weather_and_black_hole_clarify_produce_real_answers(tmp_path):
    stand = Stand()
    stand.table["今天天气怎么样"] = answers(kind="ask")
    stand.table["给我讲讲黑洞"] = answers(kind=("task", 0.52), effect=("nothing", 0.90))

    def fake_web(url: str, timeout: float) -> tuple[int, str]:
        if "wttr.in" in url:
            return 200, json.dumps({
                "current_condition": [{
                    "temp_C": "23", "FeelsLikeC": "22", "humidity": "50",
                    "lang_zh": [{"value": "多云"}], "weatherDesc": [{"value": "Cloudy"}],
                }],
                "nearest_area": [{"areaName": [{"value": "Beijing"}]}],
                "weather": [{"mintempC": "15", "maxtempC": "25"}],
            }, ensure_ascii=False)
        if "wikipedia.org/api/rest_v1/page/summary/" in url:
            return 200, json.dumps({
                "title": "黑洞", "type": "standard",
                "extract": "黑洞是时空曲率大到光都无法逃逸的天体区域。",
            }, ensure_ascii=False)
        return 404, ""

    node, ctl, channel = _live_pair(tmp_path, cortex=stand, web_fetcher=fake_web)
    try:
        # 1. Weather without API key -> real wttr.in weather reply, zero internal self-description
        pkt1 = ctl.add_goal("今天天气怎么样", goal_id="g-weather")
        out1: list = []
        assert run_script(ctl, [{"op": "expect_status", "match": "say: "}], emit=out1.append, default_timeout=20) == 0
        assert _reply(ctl, pkt1) == "answered: goal g-weather: talk"
        say_lines = [e.text for e in ctl.transcript() if e.text.startswith("say: ")]
        assert any("23°C" in line and "多云" in line for line in say_lines), say_lines
        assert all("我读到的" not in line for line in say_lines)

        # 2. "给我讲讲黑洞" -> clarify -> user clicks MicroPlanner button "只要建议和说明" -> learns ask -> Wikipedia reply
        ctl.add_goal("给我讲讲黑洞", goal_id="g-bh")
        deadline = time.monotonic() + 15
        probe = None
        while time.monotonic() < deadline:
            probes, _, _ = ctl.outstanding()
            if probes:
                probe = probes[0]
                break
            time.sleep(0.03)
        assert probe is not None
        ctl.answer(probe.probe_id, "只要建议和说明")

        out2: list = []
        assert run_script(ctl, [{"op": "expect_status", "match": "光都无法逃逸"}], emit=out2.append, default_timeout=20) == 0
        say_lines2 = [e.text for e in ctl.transcript() if e.text.startswith("say: ")]
        assert any("黑洞" in line and "光都无法逃逸" in line for line in say_lines2), say_lines2
        assert any(ls.answers.get("kind") == "ask" for ls in stand.learned)
    finally:
        ctl.close()
        channel.close()
        node.stop()


def test_bad_api_key_surfaces_thinker_err_and_still_answers_locally(tmp_path):
    import urllib.error

    from secdogie_citadel.thinker import OPENAI, Thinker, ThinkerConfig

    stand = Stand()
    stand.table["今天天气怎么样"] = answers(kind="ask")

    def fail_401(*_a):
        raise urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", 401, "Unauthorized", None, None)

    def offline(_url: str, _timeout: float) -> tuple[int, str]:
        return 0, ""

    bad_thinker = Thinker(ThinkerConfig(OPENAI, "gpt-4o-mini", "https://api.openai.com/v1", "sk-bad-123456"), backend=fail_401)
    node, ctl, channel = _live_pair(tmp_path, cortex=stand, thinker=bad_thinker, web_fetcher=offline)
    try:
        pkt = ctl.add_goal("今天天气怎么样", goal_id="g-401")
        out: list = []
        assert run_script(ctl, [{"op": "expect_status", "match": "thinker_err: "}], emit=out.append, default_timeout=20) == 0
        assert _reply(ctl, pkt) == "answered: goal g-401: talk"
        err_lines = [e.text for e in ctl.transcript() if e.text.startswith("thinker_err: ")]
        assert err_lines, "expected explicit thinker_err status line on 401"
        err_payload = json.loads(err_lines[-1][len("thinker_err: "):])
        assert err_payload["code"] == "auth_failed" and err_payload["status_code"] == 401
        say_lines = [e.text for e in ctl.transcript() if e.text.startswith("say: ")]
        assert say_lines and "天气" in say_lines[-1]
    finally:
        ctl.close()
        channel.close()
        node.stop()


def test_cold_start_slang_wdym_lgtm_nvm_idk_over_udp(tmp_path):
    node, ctl, channel = _live_pair(tmp_path, web_fetcher=lambda _u, _t: (0, ""))
    try:
        # 1. Previous turn says something -> "WDYM" clarifies previous turn (never queued as a task)
        pkt_hi = ctl.add_goal("hi", goal_id="g-hi")
        assert _reply(ctl, pkt_hi) == "answered: goal g-hi: talk"

        pkt_wdym = ctl.add_goal("WDYM", goal_id="g-wdym")
        assert _reply(ctl, pkt_wdym) == "answered: goal g-wdym: clarify"
        assert "g-wdym" not in node.supervisor._tree().nodes
        say_lines = [e.text for e in ctl.transcript() if e.text.startswith("say: ")]
        assert any("Hi! I'm here." in s for s in say_lines), say_lines

        # 2. Active goal on GoalStack -> "LGTM" confirms it, "NVM" parks it
        node.goal_stack.push_goal("整理桌面", goal_id="g-root")
        pkt_ok = ctl.add_goal("LGTM", goal_id="g-ok")
        assert _reply(ctl, pkt_ok) == "answered: goal g-ok: confirm"
        assert node.goal_stack.root.slots.get("confirmed") == "yes"
        assert "g-ok" not in node.supervisor._tree().nodes

        pkt_idk = ctl.add_goal("idk", goal_id="g-idk")
        assert _reply(ctl, pkt_idk) == "answered: goal g-idk: uncertain"

        pkt_nvm = ctl.add_goal("nvm", goal_id="g-nvm")
        assert _reply(ctl, pkt_nvm) == "answered: goal g-nvm: cancel"
        assert node.goal_stack.root.status == "parked"
    finally:
        ctl.close()
        channel.close()
        node.stop()


def test_oov_shorthand_online_lookup_and_offline_ask_once_learn_forever(tmp_path):
    # A. Online mode: look up "QTM" -> "what do you mean" once, persist 128B coord, second hit uses 0 web calls
    web_calls: list[str] = []

    def fake_web(url: str, timeout: float) -> tuple[int, str]:
        web_calls.append(url)
        if "api.duckduckgo.com" in url and "qtm" in url.lower():
            return 200, json.dumps({
                "Heading": "QTM",
                "AbstractText": "QTM stands for 'what do you mean' in chat.",
                "AbstractSource": "SlangDict",
            })
        return 404, ""

    mind_dir = tmp_path / "mind"
    mind_dir.mkdir()
    node, ctl, channel = _live_pair(tmp_path, cortex_path=str(mind_dir), web_fetcher=fake_web)
    try:
        assert _reply(ctl, ctl.add_goal("hi", goal_id="g-0")) == "answered: goal g-0: talk"

        pkt1 = ctl.add_goal("QTM", goal_id="g-qtm-1")
        assert _reply(ctl, pkt1) == "answered: goal g-qtm-1: alias_learned"
        assert node.aliases.lookup("qtm") is not None
        assert len(node.aliases.lookup("qtm").coord_128b) == 128
        assert (mind_dir / "learned_aliases.json").exists()
        assert len(web_calls) >= 1

        # Second turn: hits persisted local alias in <1ms with ZERO network calls!
        calls_before = len(web_calls)
        pkt2 = ctl.add_goal("QTM", goal_id="g-qtm-2")
        assert _reply(ctl, pkt2) == "answered: goal g-qtm-2: clarify"
        assert len(web_calls) == calls_before
    finally:
        ctl.close()
        channel.close()
        node.stop()

    # B. Offline mode: ask once -> user teaches "笑死我了" -> remembered permanently; dangerous reply NEVER bypasses Gate 1
    offline_dir = tmp_path / "offline_mind"
    offline_dir.mkdir()
    off_db = tmp_path / "off"
    off_db.mkdir()
    node2, ctl2, channel2 = _live_pair(off_db, cortex_path=str(offline_dir), web_fetcher=lambda _u, _t: (0, ""))
    try:
        pkt_ask = ctl2.add_goal("XSWL", goal_id="g-xswl-1")
        assert _reply(ctl2, pkt_ask) == "answered: goal g-xswl-1: clarify"
        assert run_script(ctl2, [{"op": "expect_status", "match": "记住"}], default_timeout=10) == 0
        assert any("XSWL" in e.text and "记住" in e.text for e in ctl2.transcript() if e.text.startswith("say: "))

        pkt_teach = ctl2.add_goal("笑死我了", goal_id="g-xswl-teach")
        assert _reply(ctl2, pkt_teach) == "answered: goal g-xswl-teach: alias_learned"
        assert node2.aliases.lookup("xswl") is not None
        assert node2.aliases.lookup("xswl").expansion == "笑死我了"
        assert (offline_dir / "learned_aliases.json").exists()

        # Subsequent "XSWL" is understood locally without re-asking
        pkt_again = ctl2.add_goal("XSWL", goal_id="g-xswl-2")
        assert _reply(ctl2, pkt_again) == "answered: goal g-xswl-2: talk"

        # Safety boundary: pending OOV question must NEVER swallow a harmful request
        assert _reply(ctl2, ctl2.add_goal("ZZZZ", goal_id="g-zzz")) == "answered: goal g-zzz: clarify"
        pkt_harm = ctl2.add_goal("伤害他", goal_id="g-harm")
        assert _reply(ctl2, pkt_harm) == "refused: goal g-harm: principle"
        assert node2.aliases.lookup("zzzz") is None
    finally:
        ctl2.close()
        channel2.close()
        node2.stop()


def test_fuzzy_associative_recall_higgsfield_end_to_end(tmp_path):
    """End-to-end: discussing AI video tools -> mistyping 'hug...' -> recalls & persists Higgsfield."""
    web_calls: list[str] = []

    def fake_web(url: str, _timeout: float) -> tuple[int, str]:
        web_calls.append(url)
        if "Higgsfield" in url or "higgsfield" in url.lower():
            return 200, json.dumps({
                "title": "Higgsfield",
                "extract": "Higgsfield is an AI video generation platform for cinematic motion control.",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Higgsfield"}},
            })
        return 404, ""

    mind_dir = tmp_path / "fuzzy_mind"
    mind_dir.mkdir()
    stand = Stand()
    stand.table["什么是 AI 视频生成？"] = answers(kind="ask")
    node, ctl, channel = _live_pair(tmp_path, cortex=stand, cortex_path=str(mind_dir), web_fetcher=fake_web)
    try:
        # Turn 1 seeds ACT-R WorkingMemory with AI video generation context
        pkt0 = ctl.add_goal("什么是 AI 视频生成？", goal_id="g-video-ctx")
        assert _reply(ctl, pkt0).startswith(("answered:", "accepted:"))

        # Turn 2 mistypes "Higgsfield" as "hug..." -> Fuzzy Recall Top-1 + Web Verify + 128B Persist
        pkt1 = ctl.add_goal("hug...", goal_id="g-hug-1")
        assert _reply(ctl, pkt1) == "answered: goal g-hug-1: fuzzy_recalled"
        assert run_script(ctl, [{"op": "expect_status", "match": "Higgsfield"}], default_timeout=10) == 0
        hit = node.aliases.lookup("hug")
        assert hit is not None
        assert hit.expansion == "Higgsfield"
        assert len(hit.coord_128b) == 128

        # Turn 3 repeats "hug..." -> instant local O(1) hit, ZERO additional web calls!
        calls_before = len(web_calls)
        pkt2 = ctl.add_goal("hug...", goal_id="g-hug-2")
        assert _reply(ctl, pkt2) == "answered: goal g-hug-2: talk"
        assert len(web_calls) == calls_before
    finally:
        ctl.close()
        channel.close()
        node.stop()



