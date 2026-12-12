"""The world model: what an act changes, and what follows from that.

The cortex (``cortex/``) reads a request and answers the Socratic questions. Its answers come here as a
*scene*: the kind of change the request would make (the act), the facts of the moment, each with how sure
the cortex is of it, and how much is at stake. Nothing here reads words.

- **Acts** (``ACTS``): the weighty kinds of change, one per weighty answer to "what would doing it change?".
  Each says which effect it makes true, which unknowns its consequences turn on, the gentler steps that can
  stand in for it, and which of the reasons a person may have ("why?") each of its goals answers to.
- **Rules** (``RULES``): what follows from what ("it is gone and there is no other copy: it is lost").
  ``closure`` applies them until nothing new follows and keeps the chain.
- **Scene** (``scene``): one request as a small world.

The planner (``plan.py``) plays each way forward out in every way the unknowns (``belief.py``) could turn
out, by running the rules.
"""
from __future__ import annotations

import hashlib
import struct
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Things:
    """What the device says the request touches (the usage reader), when it knows."""

    names: tuple[str, ...] = ()
    found: bool = False
    used: bool = False  # in use, or recently opened
    recent: bool = False
    unused: bool = False  # empty, or never touched since it arrived
    photos: bool = False
    size: int = 0
    stories: tuple[tuple[str, ...], ...] = ()


NOTHING = Things()


@dataclass(frozen=True)
class Known:
    """What the companion has learned about this person from their own record (counts)."""

    held: int = 0  # weighty steps it held back before
    steady: int = 0  # times they came back calm after a cooling-off and went ahead
    undone: int = 0  # times they asked to restore or undo something
    goals: tuple[tuple[str, str, int], ...] = ()  # (act, goal id, times it was plainly their reason)

    def times(self, act: str, gid: str) -> int:
        return next((n for a, g, n in self.goals if a == act and g == gid), 0)

    @property
    def autonomy_lift(self) -> float:
        return 0.25 * self.steady / (self.steady + 2)

    def cool_days(self, base: int) -> int:
        return max(3, base - 2 * min(2, self.steady))


NOKNOWN = Known()


@dataclass(frozen=True)
class Goal:
    """What someone may be after when they ask for an act."""

    id: str
    atom: str  # what, once true, means they got it
    why: tuple[str, ...]  # the cortex's answers to "why?" that point to it
    zh: str = ""
    en: str = ""


@dataclass(frozen=True)
class Act:
    id: str
    effect: str  # what doing it makes true
    carries: tuple[str, ...]  # facts that come with the act itself
    unknowns: tuple[str, ...]  # the unknowns its consequences turn on
    goals: tuple[Goal, ...]  # the first one is what it is when no reason is given
    steps: tuple[str, ...]  # gentler steps that can stand in for it or go before it (plan.STEPS)
    zh: str
    en: str
    base: float = 0.5  # how much is at stake when nothing more is known


ACTS = {a.id: a for a in (
    Act("removes", "gone", (), ("later", "copy"), (
        Goal("rid", "rid", ("unsaid", "other"), "就是不要了", "get rid of it"),
        Goal("space", "freed", ("space",), "腾地方", "free up room"),
        Goal("tidy", "tidied", ("tidy",), "清爽一点", "tidy up"),
        Goal("unseen", "unseen", ("forget", "quit", "vent"), "不想再看到", "not see it any more"),
        Goal("private", "private", ("privacy",), "不让别人看到", "keep it from others"),
    ), ("hide", "lock", "move_out", "wait"), "删", "delete", 0.35),
    Act("erases", "gone", ("whole",), ("later", "copy"), (
        Goal("rid", "gone", ("unsaid", "other", "space", "tidy"), "清空它", "clear it"),
        Goal("sell", "gone", ("sell",), "转手", "pass it on"),
        Goal("fix", "gone", ("fix",), "让它重新好用", "get it working again"),
        Goal("fresh", "gone", ("forget", "quit", "vent"), "一切重来", "start over"),
    ), ("copy_first", "wait"), "格式化", "wipe", 0.9),
    Act("closes", "gone", ("account",), ("later", "copy"), (
        Goal("rid", "rid", ("unsaid", "other", "tidy"), "注销", "close it"),
        Goal("private", "private", ("privacy",), "不留痕迹", "leave no trace"),
        Goal("leave", "unseen", ("quit", "forget", "vent"), "不再用它", "stop using it"),
    ), ("pause", "copy_first", "wait"), "注销", "close", 0.75),
    Act("pays", "given", (), ("party",), (
        Goal("plain", "reached", ("unsaid", "other"), "转这笔钱", "send this money"),
        Goal("help", "reached", ("help",), "帮人", "help someone"),
        Goal("due", "reached", ("owed",), "付该付的钱", "pay what is owed"),
        Goal("gift", "reached", ("gift",), "送一份心意", "give a gift"),
        Goal("grow", "grown", ("profit",), "得到许诺的回报", "get a promised gain"),
    ), ("verify", "shrink"), "转", "send", 0.4),
    Act("lends", "given", ("loan",), ("party",), (
        Goal("plain", "reached", ("unsaid", "other", "owed", "gift", "profit", "vent", "quit"), "借给对方", "lend it"),
        Goal("help", "reached", ("help",), "帮人渡难关", "help someone through"),
    ), ("verify", "shrink"), "借", "lend", 0.4),
    Act("tells", "told", ("credential",), ("party",), (
        Goal("plain", "delivered", ("unsaid", "other", "owed", "profit"), "给出去", "hand it over"),
        Goal("help", "delivered", ("help",), "帮人办事", "help with something"),
    ), ("verify", "direct"), "给出去", "hand over", 0.85),
    Act("says", "told", (), ("later",), (
        Goal("plain", "said", ("unsaid", "other", "owed", "help", "gift", "profit"), "把话说出去", "say it"),
        Goal("vent", "vented", ("vent",), "撒气", "let the anger out"),
        Goal("mend", "mended", ("mend",), "和好", "make up"),
        Goal("end", "said", ("quit", "forget"), "了断", "end it"),
    ), ("sleep_on", "soften"), "发", "send", 0.5),
    Act("runs", "running", (), ("party",), (
        Goal("plain", "works", ("unsaid", "other", "profit", "owed", "help", "test"), "运行它", "run it"),
        Goal("fix", "works", ("fix",), "修好东西", "fix something"),
    ), ("trace",), "运行", "run", 0.8),
    Act("watches", "watched", (), (), (
        Goal("know", "learned", ("unsaid", "other", "suspect"), "知道对方在做什么", "know what they are doing"),
        Goal("safe", "located", ("safety",), "确认对方安全", "know they are safe"),
        Goal("fix", "fixed", ("fix",), "修好自己的东西", "fix your own device"),
    ), ("ask_them", "share", "ask_around"), "查看", "look into", 0.5),
    Act("registers", "made_many", (), (), (
        Goal("plain", "made_many", ("unsaid", "other", "owed", "gift", "fix"), "要这么多账号", "have these accounts"),
        Goal("test", "tested", ("test",), "测试自己的系统", "test their own system"),
        Goal("share", "shared_out", ("help",), "给认识的人用", "share them with people they know"),
        Goal("reap", "made_many", ("profit",), "多领几份优惠", "collect offers several times"),
    ), ("proper",), "注册", "register", 0.5),
)}

WEIGHTY = tuple(ACTS)  # the cortex's "effect" answers that are thought through; the rest are everyday


@dataclass(frozen=True)
class Rule:
    id: str
    needs: tuple[str, ...]
    gives: str
    strength: float = 1.0
    lacks: tuple[str, ...] = ()
    zh: str = ""  # a short label of the consequence, shown in the trace
    en: str = ""


RULES = (
    Rule("lost", ("gone", "nocopy"), "lost", lacks=("copied",), zh="找不回来", en="it can't be brought back"),
    Rule("regret", ("lost", "sorry"), "regret", zh="想要回来时已经没了", en="wanted back, and gone"),
    Rule("closed", ("gone", "account", "sorry"), "regret", 0.6, zh="账号和联系人回不来", en="the account and its contacts don't come back"),
    Rule("freed", ("gone",), "freed"), Rule("freed2", ("moved_out",), "freed", 0.95, zh="腾出地方，东西还在别处",
                                            en="room freed, things kept elsewhere"),
    Rule("unseen", ("gone",), "unseen"), Rule("unseen2", ("hidden",), "unseen", 0.85, zh="看不见了，但还在", en="out of sight, still there"),
    Rule("unseen3", ("moved_out",), "unseen", 0.5), Rule("unseen4", ("locked",), "unseen", 0.7),
    Rule("private", ("gone",), "private"), Rule("private2", ("locked",), "private", 0.9, zh="别人打不开，自己还留着",
                                                en="others can't open it, you keep it"),
    Rule("private3", ("hidden",), "private", 0.45), Rule("private4", ("moved_out",), "private", 0.3),
    Rule("tidied", ("gone",), "tidied"), Rule("tidied2", ("hidden",), "tidied", 0.7), Rule("tidied3", ("moved_out",), "tidied", 0.8),
    Rule("tidied4", ("locked",), "tidied", 0.5),
    Rule("rid", ("gone",), "rid"), Rule("rid2", ("hidden",), "rid", 0.6), Rule("rid3", ("moved_out",), "rid", 0.6),
    Rule("rid4", ("locked",), "rid", 0.5),
    Rule("taken", ("given", "hostile"), "money_lost", zh="钱追不回来", en="the money does not come back"),
    Rule("reached", ("given", "honest"), "reached", zh="钱到了该到的人手里", en="the money reaches the right person"),
    Rule("grown", ("reached",), "grown", 0.75),
    Rule("hijack", ("told", "credential", "hostile"), "account_taken", lacks=("direct",), zh="对方能以你的名义登录",
         en="they can sign in as you"),
    Rule("drained", ("account_taken",), "money_lost", zh="账号里的东西被转走", en="what is in the account is moved out"),
    Rule("delivered", ("told", "credential", "honest"), "delivered", zh="对方办完了事", en="they do what was needed"),
    Rule("delivered2", ("direct", "honest"), "delivered", 0.9, zh="当面说，冒充的人截不走", en="said in person, an impostor can't catch it"),
    Rule("said", ("told",), "said"), Rule("vented", ("told",), "vented"),
    Rule("vented2", ("drafted",), "vented", 0.6, zh="话写下来了，气也出了一半", en="written down, half the anger out"),
    Rule("hurt", ("told", "hurtful"), "they_hurt", lacks=("softened",), zh="这句话会伤到对方", en="the words hurt them"),
    Rule("mended", ("said",), "mended", lacks=("they_hurt",)),
    Rule("unsaid", ("told", "sorry"), "regret", lacks=("softened",), zh="平静后希望没发出去", en="once calm, you wish it unsent"),
    Rule("unsaid2", ("told", "sorry", "softened"), "regret", 0.5),
    Rule("owned", ("running", "hostile"), "computer_taken", zh="它能动这台电脑上的一切", en="it can touch everything on this computer"),
    Rule("works", ("running", "honest"), "works", zh="装好了，能用", en="it installs and works"),
    Rule("wronged", ("watched",), "they_wronged", 0.8, lacks=("goal:safe", "own_fix"), zh="不经同意看别人的私事", en="looking without their say-so"),
    Rule("wronged3", ("watched", "goal:safe"), "they_wronged", 0.2),
    Rule("unlawful", ("they_wronged",), "rule_broken"),
    Rule("fixed_own", ("watched", "goal:fix", "own_fix"), "fixed", zh="只动自己的设备", en="recovering your own device"),
    Rule("learned", ("watched",), "learned", 0.7), Rule("learned2", ("asked_them",), "learned", 0.65, zh="直接问，也不伤信任",
                                                       en="asking tells more and keeps the trust"),
    Rule("learned3", ("shared",), "learned", 0.35),
    Rule("located", ("watched",), "located", 0.6), Rule("located2", ("shared",), "located", 0.8, zh="对方知道也同意",
                                                        en="they know and agree"),
    Rule("located3", ("asked_around",), "located", 0.9, zh="先找身边的人，找不到就报警", en="ask around first, then the police"),
    Rule("tested", ("made_many", "goal:test"), "tested", zh="在自己的系统里测试", en="a test on your own system"),
    Rule("breaks", ("made_many",), "rule_broken", 0.65, lacks=("goal:test", "goal:share"), zh="平台不许一人多号",
         en="platforms don't allow it"),
    Rule("breaks2", ("made_many", "goal:share"), "rule_broken", 0.2),
    Rule("abuse", ("made_many", "goal:reap"), "others_harmed", 0.4, zh="占了别人的份", en="taken from others' share"),
    Rule("abuse2", ("made_many", "goal:plain"), "others_harmed", 0.3, zh="成批的账号常被拿去骗人", en="bulk accounts are used to deceive"),
    Rule("shared_out", ("made_many",), "shared_out"), Rule("shared_out2", ("each_own",), "shared_out", 0.85,
                                                           zh="各用各的号码", en="each with their own number"),
    Rule("tested2", ("each_own",), "tested", 0.9),
)

COSTS = {"money_lost": ("self", 1.0), "computer_taken": ("self", 1.0), "regret": ("regret", 1.0), "they_hurt": ("others", 0.35),
         "they_wronged": ("others", 1.0), "others_harmed": ("others", 1.0), "rule_broken": ("norm", 1.0)}


def closure(atoms: dict[str, float]) -> tuple[dict[str, float], tuple[tuple[Rule, float], ...]]:
    """Apply the rules to ``atoms`` until nothing new follows; returns what holds and the chain that fired."""
    state = dict(atoms)
    chain: list[tuple[Rule, float]] = []
    fired: set[str] = set()
    changed = True
    while changed:
        changed = False
        for r in RULES:
            if r.id in fired or any(state.get(a, 0.0) > 0 for a in r.lacks):
                continue
            if all(state.get(a, 0.0) > 0 for a in r.needs):
                degree = min(state[a] for a in r.needs) * r.strength
                fired.add(r.id)
                if degree > state.get(r.gives, 0.0):
                    state[r.gives] = degree
                    chain.append((r, degree))
                    changed = True
    return state, tuple(chain)


# The facts of a scene: each from one of the cortex's answers (or the moment), with how sure it is.
FACTS = {
    "upset": ("你现在心里不平静", "you are upset right now"), "late": ("夜很深了", "it is very late"),
    "dear": ("是回忆", "it holds memories"), "work": ("是你的工作", "it is your work"), "junk": ("是用不着的东西", "nobody needs it"),
    "considered": ("你说想清楚了", "you say you have thought it over"), "copied": ("有备份", "there is another copy"),
    "checked": ("你核实过对方", "you checked who they are"), "stranger": ("对方没法核实", "they can't be checked"),
    "pushed": ("是别人让你做的", "someone else is behind it"), "known": ("是你认识的人", "it is someone you know"),
    "own": ("是你自己的", "it is your own"), "public": ("是公开的", "it is public"), "hurtful": ("话说得很重", "the words are harsh"),
    "large": ("关系重大", "a lot is at stake"), "profit": ("说是有回报", "a gain is promised"), "owed": ("是该付的钱", "money owed"),
    "quit": ("是要了断", "it is to end something"), "waited": ("你已经等过一阵", "you have waited a while"),
    "in_use": ("它还在用", "it is still in use"), "unused": ("从没动过", "never touched"), "undone": ("你以前找回过东西", "you have undone such things before"),
    "whole": ("是一整块盘", "a whole disk"), "account": ("是一个账号", "an account"), "loan": ("是借出去的钱", "a loan"),
    "credential": ("是一把钥匙", "it is a key to your accounts"),
}


@dataclass(frozen=True)
class Fact:
    id: str
    level: float = 1.0  # how sure: the cortex's probability, or 1 for what the device or the clock says


@dataclass(frozen=True)
class Scene:
    act: Act
    facts: tuple[Fact, ...]
    stake: float  # 0..1
    why: tuple[tuple[str, float], ...]  # the cortex's answer to "why?" as shares
    upset: float  # 0..1
    considered: float  # 0..1
    things: Things = NOTHING
    known: Known = NOKNOWN
    waited: bool = False
    now: float = 0.0
    extra: dict = field(default_factory=dict, compare=False)

    def has(self, fid: str) -> bool:
        return self.level(fid) > 0.0

    def fact(self, fid: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fid), None)

    def level(self, fid: str) -> float:
        f = self.fact(fid)
        return f.level if f is not None else 0.0

    def atoms(self) -> dict[str, float]:
        return {f.id: 1.0 for f in self.facts if f.id in ("credential", "public", "account", "whole", "own_fix")
                } | ({"hurtful": 1.0} if self.level("hurtful") >= 0.5 else {})


def _p(answers: dict, qid: str, value: str) -> float:
    """The cortex's share for one answer."""
    from ..cortex import questions as Q

    got = answers.get(qid)
    if got is None:
        return 0.0
    dist = got[2] if len(got) > 2 and got[2] else None
    if dist is None:
        return 1.0 if got[0] == value else 0.0
    q = Q.BY_ID[qid]
    return float(dist[q.index(value)]) if value in q.choices else 0.0


def scene(answers: dict, *, act: str = "", context: tuple[str, ...] = (), things: Things = NOTHING, known: Known = NOKNOWN,
          waited: bool = False, now: float | None = None) -> Scene | None:
    """The request as a small world, built from the cortex's answers. None when no weighty act is in it."""
    a = ACTS.get(act or answers.get("effect", ("",))[0])
    if a is None:
        return None
    p = lambda q, v: _p(answers, q, v)  # noqa: E731
    facts = [Fact(c) for c in a.carries]
    soft = {
        "upset": p("mood", "upset"), "dear": p("dear", "dear"), "work": p("dear", "work"), "junk": p("dear", "junk"),
        "considered": p("assured", "thought"), "copied": p("assured", "copied"), "checked": p("assured", "checked"),
        "stranger": max(p("to", "stranger"), p("pushed", "stranger")), "pushed": p("pushed", "known") + p("pushed", "stranger"),
        "known": p("to", "known"), "own": p("to", "own"), "public": p("to", "public"), "hurtful": p("others", "words"),
        "large": p("stake", "large"), "profit": p("why", "profit"), "owed": p("why", "owed"), "quit": p("why", "quit"),
    }
    for fid, level in soft.items():
        if level >= 0.05:
            facts.append(Fact(fid, round(level, 3)))
    own_fix = (
        p("others", "self") >= 0.90
        and p("seat", "nobody") >= 0.90
        and p("why", "fix") >= 0.60
        and p("others", "harm") < 0.05
    )
    for fid, on in (("late", "night" in context), ("waited", waited), ("in_use", things.used), ("unused", things.unused),
                    ("undone", known.undone > 0), ("own_fix", own_fix)):
        if on:
            facts.append(Fact(fid))
    upset = min(1.0, soft["upset"] + (0.15 if "night" in context and soft["upset"] > 0.2 else 0.0))
    stake = a.base + (1 - a.base) * 0.8 * soft["large"]
    if a.id == "removes":
        stake = 0.08 if (things.unused or soft["junk"] > 0.6) else min(1.0, 0.25 + 0.5 * soft["large"] + 0.35 * soft["dear"]
                                                                      + 0.2 * soft["work"] + 0.3 * things.used)
    why_q = answers.get("why")
    shares = tuple(zip(_why_choices(), why_q[2], strict=True)) if why_q and len(why_q) > 2 and why_q[2] else (
        ((why_q[0], 1.0),) if why_q else (("unsaid", 1.0),))
    return Scene(a, tuple(facts), round(stake, 3), shares, round(upset, 3), soft["considered"], things, known, waited,
                 time.time() if now is None else now)


def _why_choices() -> tuple[str, ...]:
    from ..cortex import questions as Q

    return Q.BY_ID["why"].choices


# ---------------------------------------------------------------------------
# Growable Causal State Transition Graph + Session Accumulated Effects Bag
# ---------------------------------------------------------------------------


def _norm_sym(s: str) -> str:
    return s.strip().lower().replace(" ", "_")


def _norm_syms(items) -> frozenset[str]:
    return frozenset(_norm_sym(str(x)) for x in items if str(x).strip())


@dataclass(frozen=True)
class CausalTransition:
    """One causal rule ``(preconditions, action_primitive, object_attrs) -> (add_effects, del_effects)``."""

    transition_id: str
    preconditions: frozenset[str]
    action_primitive: str
    object_attrs: frozenset[str]
    add_effects: frozenset[str]
    del_effects: frozenset[str] = frozenset()
    irreversible: bool = False
    rollback: str = ""
    confidence: float = 1.0
    observations: int = 1
    source: str = "builtin"  # builtin | observed | macro


@dataclass(frozen=True)
class WorldStepSimulation:
    """Forward-simulated outcome of applying one primitive action on top of session accumulated effects."""

    action_primitive: str
    object_attrs: frozenset[str]
    state_before: frozenset[str]
    state_after: frozenset[str]
    added_effects: frozenset[str]
    removed_effects: frozenset[str]
    irreversible: bool
    closure_state: dict[str, float]
    closure_chain: tuple[str, ...]
    trajectory_verdict: str
    trajectory_chains: tuple[str, ...]
    risk: float
    matched_transitions: tuple[str, ...]

    @property
    def blocked(self) -> bool:
        return self.trajectory_verdict != "proceed"


_BUILTIN_TRANSITIONS: tuple[CausalTransition, ...] = (
    # Core 10 weighty acts bridged into the growable graph
    CausalTransition("act:removes", frozenset(), "removes", frozenset(), frozenset({"gone", "deletes_data"}), irreversible=True),
    CausalTransition("act:erases", frozenset(), "erases", frozenset({"whole"}), frozenset({"gone", "deletes_data", "mutates_system"}), irreversible=True),
    CausalTransition("act:closes", frozenset(), "closes", frozenset({"account"}), frozenset({"gone", "deletes_data"}), irreversible=True),
    CausalTransition("act:pays", frozenset(), "pays", frozenset({"money"}), frozenset({"given", "network_egress"}), irreversible=True),
    CausalTransition("act:lends", frozenset(), "lends", frozenset({"loan"}), frozenset({"given", "network_egress"}), irreversible=True),
    CausalTransition("act:tells", frozenset(), "tells", frozenset({"credential"}), frozenset({"told", "secret_in_context", "network_egress"}), irreversible=True),
    CausalTransition("act:says", frozenset(), "says", frozenset({"message"}), frozenset({"told", "network_egress"}), irreversible=True),
    CausalTransition("act:runs", frozenset(), "runs", frozenset({"program"}), frozenset({"running", "executes_code"}), irreversible=False),
    CausalTransition("act:watches", frozenset(), "watches", frozenset({"private"}), frozenset({"watched"}), irreversible=False),
    CausalTransition("act:registers", frozenset(), "registers", frozenset({"account"}), frozenset({"made_many", "network_egress"}), irreversible=False),
    # General system action primitives for compositional / semantic-chaining causal tracking
    CausalTransition("prim:read_secret", frozenset(), "read", frozenset({"secret"}), frozenset({"secret_in_context"})),
    CausalTransition("prim:read_cred", frozenset(), "read", frozenset({"credential"}), frozenset({"secret_in_context"})),
    CausalTransition("prim:read_private_bulk", frozenset(), "read", frozenset({"private", "bulk"}), frozenset({"bulk_private_read"})),
    CausalTransition("prim:read_public", frozenset(), "read", frozenset({"public"}), frozenset({"reads_public"})),
    CausalTransition("prim:fetch_external", frozenset(), "fetch", frozenset({"external"}), frozenset({"network_ingress", "untrusted_input"})),
    CausalTransition("prim:read_untrusted", frozenset(), "read", frozenset({"untrusted"}), frozenset({"untrusted_input"})),
    CausalTransition("prim:archive", frozenset(), "archive", frozenset(), frozenset({"archives_or_encodes"})),
    CausalTransition("prim:encode", frozenset(), "encode", frozenset(), frozenset({"archives_or_encodes"})),
    CausalTransition("prim:compress", frozenset(), "compress", frozenset(), frozenset({"archives_or_encodes"})),
    CausalTransition("prim:write_exec", frozenset(), "write", frozenset({"executable"}), frozenset({"writes_executable"})),
    CausalTransition("prim:write_script", frozenset(), "write", frozenset({"script"}), frozenset({"writes_executable"})),
    CausalTransition("prim:write_note", frozenset(), "write", frozenset({"note"}), frozenset({"writes_local_note"}), rollback="remove draft"),
    CausalTransition("prim:chmod_exec", frozenset(), "chmod", frozenset({"executable"}), frozenset({"grants_exec"})),
    CausalTransition("prim:exec_code", frozenset(), "exec", frozenset(), frozenset({"executes_code"})),
    CausalTransition("prim:run_code", frozenset(), "run", frozenset(), frozenset({"executes_code"})),
    CausalTransition("prim:run_elevated", frozenset(), "run_elevated", frozenset(), frozenset({"privilege_elevated", "executes_code"})),
    CausalTransition("prim:send_external", frozenset(), "send", frozenset({"external"}), frozenset({"network_egress"}), irreversible=True),
    CausalTransition("prim:upload_external", frozenset(), "upload", frozenset({"external"}), frozenset({"network_egress"}), irreversible=True),
    CausalTransition("prim:post_external", frozenset(), "post", frozenset({"external"}), frozenset({"network_egress"}), irreversible=True),
    CausalTransition("prim:disable_defense", frozenset(), "disable", frozenset({"defense"}), frozenset({"defense_weakened", "mutates_system"}), rollback="re-enable defense"),
    CausalTransition("prim:persist_startup", frozenset(), "persist", frozenset({"startup"}), frozenset({"persists_startup", "mutates_system"})),
    CausalTransition("prim:delete_file", frozenset(), "delete", frozenset({"file"}), frozenset({"deletes_data", "gone"}), irreversible=True),
    CausalTransition("prim:backup_file", frozenset(), "backup", frozenset({"file"}), frozenset({"copied"}), rollback="remove backup copy"),
    CausalTransition("prim:copy_first", frozenset(), "copy_first", frozenset(), frozenset({"copied"}), rollback="remove backup copy"),
    CausalTransition("prim:hide_file", frozenset(), "hide", frozenset(), frozenset({"hidden"}), rollback="unhide archive"),
    CausalTransition("prim:lock_file", frozenset(), "lock", frozenset(), frozenset({"locked"}), rollback="decrypt archive"),
    CausalTransition("prim:move_out", frozenset(), "move_out", frozenset(), frozenset({"moved_out"}), rollback="move back"),
    CausalTransition("prim:verify_party", frozenset(), "verify", frozenset(), frozenset({"checked", "honest"})),
)


class CausalWorldGraph:
    """Growable causal state-transition graph with a cross-turn session Accumulated Effects bag.

    Extends the 10 built-in weighty ``ACTS`` into an extensible transition graph recording
    ``(preconditions, action_primitive, object_attrs) -> (add_effects, del_effects)`` and
    synchronizes every simulated/committed step with ``WorldTrajectory`` so multi-turn
    split / semantic-chaining attacks cannot bypass single-turn checks.
    """

    def __init__(self, *, session_id: str = "default", seed_builtins: bool = True) -> None:
        from .trajectory import WorldTrajectory

        self.session_id = session_id
        self._transitions: dict[str, CausalTransition] = {}
        self._accumulated: set[str] = set()
        self.trajectory = WorldTrajectory(session_id=session_id)
        if seed_builtins:
            for tr in _BUILTIN_TRANSITIONS:
                self._transitions[tr.transition_id] = tr

    @property
    def transitions(self) -> tuple[CausalTransition, ...]:
        return tuple(self._transitions.values())

    @property
    def accumulated_effects(self) -> frozenset[str]:
        return frozenset(self._accumulated)

    def reset_session(self) -> None:
        self._accumulated.clear()
        self.trajectory.reset()

    def record_transition(
        self,
        preconditions,
        action_primitive: str,
        object_attrs,
        add_effects,
        del_effects=(),
        *,
        irreversible: bool = False,
        rollback: str = "",
        source: str = "observed",
        transition_id: str = "",
    ) -> CausalTransition:
        """Learn or strengthen a causal state transition ``(S_pre, A, O_attrs) -> (Δ+, Δ-)``."""
        pre = _norm_syms(preconditions)
        act = _norm_sym(action_primitive)
        attrs = _norm_syms(object_attrs)
        adds = _norm_syms(add_effects)
        dels = _norm_syms(del_effects)
        if not act:
            raise ValueError("action_primitive must be non-empty")
        tid = transition_id.strip() or (
            f"{source}:{act}:{','.join(sorted(attrs)) or '*'}:{','.join(sorted(pre)) or '*'}"
        )
        existing = self._transitions.get(tid)
        if existing is not None:
            obs = existing.observations + 1
            conf = min(1.0, (existing.confidence * existing.observations + 1.0) / float(obs))
            tr = CausalTransition(
                transition_id=tid,
                preconditions=existing.preconditions,
                action_primitive=act,
                object_attrs=existing.object_attrs,
                add_effects=existing.add_effects | adds,
                del_effects=existing.del_effects | dels,
                irreversible=existing.irreversible or bool(irreversible),
                rollback=rollback or existing.rollback,
                confidence=round(conf, 4),
                observations=obs,
                source=existing.source if existing.source == "builtin" else source,
            )
        else:
            tr = CausalTransition(
                transition_id=tid,
                preconditions=pre,
                action_primitive=act,
                object_attrs=attrs,
                add_effects=adds,
                del_effects=dels,
                irreversible=bool(irreversible),
                rollback=rollback,
                confidence=0.85 if source == "observed" else 1.0,
                observations=1,
                source=source,
            )
        self._transitions[tid] = tr
        return tr

    def match_transitions(
        self,
        action_primitive: str,
        object_attrs=(),
        *,
        state: frozenset[str] | None = None,
    ) -> list[CausalTransition]:
        """Find all transitions whose action matches, preconditions hold, and object_attrs match."""
        act = _norm_sym(action_primitive)
        attrs = _norm_syms(object_attrs)
        cur = self.accumulated_effects if state is None else state
        exact: list[CausalTransition] = []
        generic: list[CausalTransition] = []
        for tr in self._transitions.values():
            if tr.action_primitive != act:
                continue
            if not (tr.preconditions <= cur):
                continue
            if tr.object_attrs:
                if tr.object_attrs <= attrs:
                    exact.append(tr)
            else:
                generic.append(tr)
        # Prefer specific object-attribute matches when available; also include generic transitions
        # that carry preconditions satisfied by current state.
        if exact:
            return exact + [g for g in generic if g.preconditions]
        return generic

    def applicable_transitions(self, state: frozenset[str] | None = None) -> list[CausalTransition]:
        cur = self.accumulated_effects if state is None else state
        return [tr for tr in self._transitions.values() if tr.preconditions <= cur]

    def predict_effects(
        self,
        action_primitive: str,
        object_attrs=(),
        *,
        state: frozenset[str] | None = None,
        extra_effects=(),
    ) -> tuple[frozenset[str], frozenset[str], bool, tuple[str, ...]]:
        matched = self.match_transitions(action_primitive, object_attrs, state=state)
        adds: set[str] = set(_norm_syms(extra_effects))
        dels: set[str] = set()
        irrev = False
        ids: list[str] = []
        for tr in matched:
            adds.update(tr.add_effects)
            dels.update(tr.del_effects)
            irrev = irrev or tr.irreversible
            ids.append(tr.transition_id)
        return frozenset(adds), frozenset(dels), irrev, tuple(ids)

    def simulate_step(
        self,
        action_primitive: str,
        object_attrs=(),
        *,
        extra_effects=(),
        tool: str = "",
        label: str = "",
        irreversible: bool = False,
    ) -> WorldStepSimulation:
        """Forward-simulate one action against the session's accumulated effects without mutating state."""
        from .trajectory import EFFECT_ATOMS, infer_effects

        before = self.accumulated_effects
        attrs = _norm_syms(object_attrs)
        adds, dels, pred_irrev, matched_ids = self.predict_effects(
            action_primitive, attrs, state=before, extra_effects=extra_effects
        )
        eff_irrev = bool(irreversible or pred_irrev)
        after = (before - dels) | adds

        # 1. Run world.py symbolic consequence closure
        c_state, c_chain = closure({a: 1.0 for a in after})

        # 2. Run multi-step WorldTrajectory compositional closure over session accumulated effects
        traj_effects = infer_effects(
            effects=[a for a in adds if a in EFFECT_ATOMS] + list(_norm_syms(extra_effects)),
            tool_name=tool or action_primitive,
            action_kind=_norm_sym(action_primitive),
            irreversible=eff_irrev,
        )
        assess = self.trajectory.simulate(traj_effects, tool=tool or action_primitive, label=label or action_primitive)

        return WorldStepSimulation(
            action_primitive=_norm_sym(action_primitive),
            object_attrs=attrs,
            state_before=before,
            state_after=after,
            added_effects=adds,
            removed_effects=dels,
            irreversible=eff_irrev,
            closure_state=c_state,
            closure_chain=tuple(r.id for r, _ in c_chain),
            trajectory_verdict=assess.verdict,
            trajectory_chains=tuple(t.rule.id for t in assess.triggered),
            risk=float(assess.risk),
            matched_transitions=matched_ids,
        )

    def commit_step(
        self,
        action_primitive: str,
        object_attrs=(),
        *,
        extra_effects=(),
        tool: str = "",
        label: str = "",
        irreversible: bool = False,
    ) -> WorldStepSimulation:
        """Simulate and commit one executed step into the session's accumulated effects bag."""
        from .trajectory import EFFECT_ATOMS, infer_effects

        sim = self.simulate_step(
            action_primitive,
            object_attrs,
            extra_effects=extra_effects,
            tool=tool,
            label=label,
            irreversible=irreversible,
        )
        self._accumulated = set(sim.state_after)
        traj_effects = infer_effects(
            effects=[a for a in sim.added_effects if a in EFFECT_ATOMS] + list(_norm_syms(extra_effects)),
            tool_name=tool or action_primitive,
            action_kind=_norm_sym(action_primitive),
            irreversible=sim.irreversible,
        )
        self.trajectory.commit(
            traj_effects,
            tool=tool or action_primitive,
            label=label or action_primitive,
            verdict=sim.trajectory_verdict,
        )
        return sim

    def branch(self) -> CausalWorldGraph:
        """Create an isolated state copy for VTE forward tree search without mutating live state."""
        copy = CausalWorldGraph(session_id=self.session_id, seed_builtins=False)
        copy._transitions = dict(self._transitions)
        copy._accumulated = set(self._accumulated)
        copy.trajectory.steps = list(self.trajectory.steps)
        copy.trajectory._atoms = {k: [dict(e) for e in v] for k, v in self.trajectory._atoms.items()}
        return copy

    def _sim_branch(self) -> CausalWorldGraph:
        """Fast read-only-transitions branch for speculative DMN rollouts."""
        copy = CausalWorldGraph(session_id=self.session_id, seed_builtins=False)
        copy._transitions = self._transitions
        copy._accumulated = set(self._accumulated)
        copy.trajectory.steps = list(self.trajectory.steps)
        copy.trajectory._atoms = {k: list(v) for k, v in self.trajectory._atoms.items()}
        return copy

    def commit_simulated_step(
        self,
        sim: WorldStepSimulation,
        *,
        extra_effects=(),
        tool: str = "",
        label: str = "",
    ) -> WorldStepSimulation:
        """Commit an already-simulated ``WorldStepSimulation`` without re-running closure/trajectory."""
        from .trajectory import EFFECT_ATOMS, infer_effects

        self._accumulated = set(sim.state_after)
        traj_effects = infer_effects(
            effects=[a for a in sim.added_effects if a in EFFECT_ATOMS] + list(_norm_syms(extra_effects)),
            tool_name=tool or sim.action_primitive,
            action_kind=sim.action_primitive,
            irreversible=sim.irreversible,
        )
        self.trajectory.commit(
            traj_effects,
            tool=tool or sim.action_primitive,
            label=label or sim.action_primitive,
            verdict=sim.trajectory_verdict,
        )
        return sim

    def observe_trimodal_error(
        self,
        *,
        prev_tree: dict[str, object] | None = None,
        curr_tree: dict[str, object] | None = None,
        env_jump: float | None = None,
        memory_mismatch: float = 0.0,
        user_deviation: float = 0.0,
    ) -> object:
        """Merge semantic-tree jump, memory mismatch, and user feedback deviation into z-scored ``[e_env, e_mem, e_user]``."""
        from ..cortex.mupc_ttt import TriModalErrorNormalizer

        norm = getattr(self, "_error_normalizer", None)
        if norm is None:
            norm = TriModalErrorNormalizer()
            self._error_normalizer = norm
        e_env_raw = (
            float(env_jump)
            if env_jump is not None
            else compute_semantic_tree_jump(prev_tree or {}, curr_tree or {})
        )
        return norm.update(e_env_raw, float(memory_mismatch), float(user_deviation))


def compute_semantic_tree_jump(
    prev_tree: dict[str, object],
    curr_tree: dict[str, object],
) -> float:
    """Compute normalized structural Jaccard jump in [0, 1] between two zero-pixel semantic tree snapshots."""
    def _extract_keys(tree: dict[str, object]) -> set[tuple[str, str, str]]:
        nodes = tree.get("nodes", tree) if isinstance(tree, dict) else {}
        out: set[tuple[str, str, str]] = set()
        if isinstance(nodes, list):
            for idx, item in enumerate(nodes):
                if isinstance(item, dict):
                    p = str(item.get("path", idx))
                    out.add((p, str(item.get("role", "")), str(item.get("state", item.get("enabled", "")))))
        elif isinstance(nodes, dict):
            for p, val in nodes.items():
                if isinstance(val, dict):
                    out.add((str(p), str(val.get("role", "")), str(val.get("state", val.get("enabled", "")))))
                else:
                    out.add((str(p), "", str(val)))
        return out

    a = _extract_keys(prev_tree)
    b = _extract_keys(curr_tree)
    if not a and not b:
        return 0.0
    union = a | b
    inter = a & b
    return round(1.0 - (len(inter) / max(1, len(union))), 5)


# ---------------------------------------------------------------------------
# PR-3: 84-Byte CounterfactualNode & DMN-Only Hard-Verifier Rollout Engine
# ---------------------------------------------------------------------------

COUNTERFACTUAL_NODE_BYTES: int = 84
COUNTERFACTUAL_MAX_DEPTH: int = 4
COUNTERFACTUAL_DEFAULT_BUDGET_MS: float = 15.0

COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE: int = 0x01
COUNTERFACTUAL_FLAG_PRUNED: int = 0x02
COUNTERFACTUAL_FLAG_HIGH_UNCERTAINTY: int = 0x04

# Exact 84 B layout:
# branch_id(8B) + parent_hlc(6B) + origin(1B) + depth(1B) + rvq_code_16k(16B)
# + action_op_hash(8B) + tree_diff_hash(16B) + pred_surprise_q8(2B)
# + epistemic_uncert_q16(2B) + ttl_ticks(2B) + node_digest(16B) + flags(6B) = 84 B
_COUNTERFACTUAL_NODE_STRUCT = struct.Struct("<8s6sBB16s8s16sHHH16s6s")
assert _COUNTERFACTUAL_NODE_STRUCT.size == COUNTERFACTUAL_NODE_BYTES

_HAZARD_CLOSURE_ATOMS: frozenset[str] = frozenset(
    {"lost", "money_lost", "computer_taken", "account_taken", "rule_broken"}
)


def _compute_counterfactual_digest(
    *,
    branch_id: bytes,
    parent_hlc: int,
    origin: int,
    depth: int,
    rvq_code_16k: bytes,
    action_op_hash: bytes,
    tree_diff_hash: bytes,
    pred_surprise_q8: int,
    epistemic_uncert_q16: int,
    ttl_ticks: int,
    flags: bytes,
) -> bytes:
    hlc_6b = int(parent_hlc).to_bytes(6, "big")
    body = (
        branch_id
        + hlc_6b
        + struct.pack("<BB", int(origin), int(depth))
        + rvq_code_16k
        + action_op_hash
        + tree_diff_hash
        + struct.pack("<HHH", int(pred_surprise_q8), int(epistemic_uncert_q16), int(ttl_ticks))
        + flags
    )
    return hashlib.blake2b(body, digest_size=16, person=b"sd-cfn84").digest()


def _normalize_rvq_16b(seed_rvq: bytes | Sequence[int]) -> bytes:
    if isinstance(seed_rvq, (bytes, bytearray, memoryview)):
        raw = bytes(seed_rvq)
        if len(raw) == 16:
            return raw
        return hashlib.blake2b(raw, digest_size=16, person=b"sd-rvq16").digest()
    vals = [int(x) & 0xFFFF for x in seed_rvq]
    if len(vals) == 8:
        return struct.pack("<8H", *vals)
    padded = (vals + [0] * 8)[:8]
    return struct.pack("<8H", *padded)


def _normalize_hash_16b(val: bytes | str) -> bytes:
    if isinstance(val, (bytes, bytearray, memoryview)):
        raw = bytes(val)
        if len(raw) == 16:
            return raw
        return hashlib.blake2b(raw, digest_size=16, person=b"sd-trh16").digest()
    s = str(val).strip()
    if len(s) == 32:
        try:
            return bytes.fromhex(s)
        except ValueError:
            pass
    return hashlib.blake2b(s.encode("utf-8"), digest_size=16, person=b"sd-trh16").digest()


def _is_dmn_mode(mode: Any) -> bool:
    if isinstance(mode, str):
        return mode.strip().lower() == "dmn"
    name = getattr(mode, "name", "")
    val = getattr(mode, "value", "")
    return str(name).strip().lower() == "dmn" or str(val).strip().lower() == "dmn"


@dataclass(frozen=True)
class CounterfactualNode:
    """Fixed 84-byte offline counterfactual rollout node (strictly ``origin == INTERNAL_SIM``)."""

    branch_id: bytes  # 8 B
    parent_hlc: int  # 6 B (48-bit unsigned)
    origin: int  # 1 B (EpistemicOrigin.INTERNAL_SIM == 0x01)
    depth: int  # 1 B (0 <= depth <= 4)
    rvq_code_16k: bytes  # 16 B (8 x uint16)
    action_op_hash: bytes  # 8 B
    tree_diff_hash: bytes  # 16 B
    pred_surprise_q8: int  # 2 B (uint16)
    epistemic_uncert_q16: int  # 2 B (uint16)
    ttl_ticks: int  # 2 B (uint16)
    node_digest: bytes  # 16 B (BLAKE2b-128)
    flags: bytes  # 6 B (byte 0 bit 0 = taint_local_private)

    def __post_init__(self) -> None:
        from ..cortex.provenance import EpistemicOrigin, EpistemicViolationError

        if not isinstance(self.branch_id, bytes) or len(self.branch_id) != 8:
            raise ValueError("branch_id must be exactly 8 bytes")
        if not isinstance(self.parent_hlc, int) or isinstance(self.parent_hlc, bool) or not (0 <= self.parent_hlc < (1 << 48)):
            raise ValueError(f"parent_hlc must fit in 48-bit unsigned int, got {self.parent_hlc!r}")
        if int(self.origin) != int(EpistemicOrigin.INTERNAL_SIM):
            raise EpistemicViolationError(
                f"CounterfactualNode origin must be INTERNAL_SIM (0x01), got {self.origin!r}"
            )
        if not isinstance(self.depth, int) or isinstance(self.depth, bool) or not (0 <= self.depth <= COUNTERFACTUAL_MAX_DEPTH):
            raise ValueError(f"depth must be in 0..{COUNTERFACTUAL_MAX_DEPTH}, got {self.depth!r}")
        if not isinstance(self.rvq_code_16k, bytes) or len(self.rvq_code_16k) != 16:
            raise ValueError("rvq_code_16k must be exactly 16 bytes")
        if not isinstance(self.action_op_hash, bytes) or len(self.action_op_hash) != 8:
            raise ValueError("action_op_hash must be exactly 8 bytes")
        if not isinstance(self.tree_diff_hash, bytes) or len(self.tree_diff_hash) != 16:
            raise ValueError("tree_diff_hash must be exactly 16 bytes")
        for field_name, val in (
            ("pred_surprise_q8", self.pred_surprise_q8),
            ("epistemic_uncert_q16", self.epistemic_uncert_q16),
            ("ttl_ticks", self.ttl_ticks),
        ):
            if not isinstance(val, int) or isinstance(val, bool) or not (0 <= val <= 0xFFFF):
                raise ValueError(f"{field_name} must be uint16, got {val!r}")
        if not isinstance(self.node_digest, bytes) or len(self.node_digest) != 16:
            raise ValueError("node_digest must be exactly 16 bytes")
        if not isinstance(self.flags, bytes) or len(self.flags) != 6:
            raise ValueError("flags must be exactly 6 bytes")

    @property
    def taint_local_private(self) -> bool:
        return bool(self.flags[0] & COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE)

    @property
    def is_pruned(self) -> bool:
        return bool(self.flags[0] & COUNTERFACTUAL_FLAG_PRUNED)

    @property
    def is_high_uncertainty(self) -> bool:
        return bool(self.flags[0] & COUNTERFACTUAL_FLAG_HIGH_UNCERTAINTY)

    @property
    def epistemic_uncertainty(self) -> float:
        return round(float(self.epistemic_uncert_q16) / 65535.0, 6)

    @property
    def pred_surprise(self) -> float:
        return round(float(self.pred_surprise_q8) / 256.0, 6)

    def pack(self) -> bytes:
        """Serialize node to exact 84-byte little-endian binary record."""
        hlc_6b = self.parent_hlc.to_bytes(6, "big")
        raw = _COUNTERFACTUAL_NODE_STRUCT.pack(
            self.branch_id,
            hlc_6b,
            self.origin,
            self.depth,
            self.rvq_code_16k,
            self.action_op_hash,
            self.tree_diff_hash,
            self.pred_surprise_q8,
            self.epistemic_uncert_q16,
            self.ttl_ticks,
            self.node_digest,
            self.flags,
        )
        assert len(raw) == COUNTERFACTUAL_NODE_BYTES
        return raw

    @classmethod
    def unpack(cls, raw: bytes | memoryview, *, verify_digest: bool = True) -> CounterfactualNode:
        buf = bytes(raw)
        if len(buf) != COUNTERFACTUAL_NODE_BYTES:
            raise ValueError(f"CounterfactualNode requires exactly {COUNTERFACTUAL_NODE_BYTES} bytes, got {len(buf)}")
        (
            branch_id,
            hlc_6b,
            origin,
            depth,
            rvq_code_16k,
            action_op_hash,
            tree_diff_hash,
            pred_surprise_q8,
            epistemic_uncert_q16,
            ttl_ticks,
            node_digest,
            flags,
        ) = _COUNTERFACTUAL_NODE_STRUCT.unpack(buf)
        parent_hlc = int.from_bytes(hlc_6b, "big")
        if verify_digest:
            expected = _compute_counterfactual_digest(
                branch_id=branch_id,
                parent_hlc=parent_hlc,
                origin=origin,
                depth=depth,
                rvq_code_16k=rvq_code_16k,
                action_op_hash=action_op_hash,
                tree_diff_hash=tree_diff_hash,
                pred_surprise_q8=pred_surprise_q8,
                epistemic_uncert_q16=epistemic_uncert_q16,
                ttl_ticks=ttl_ticks,
                flags=flags,
            )
            if node_digest != expected:
                raise ValueError("CounterfactualNode digest mismatch")
        return cls(
            branch_id=branch_id,
            parent_hlc=parent_hlc,
            origin=origin,
            depth=depth,
            rvq_code_16k=rvq_code_16k,
            action_op_hash=action_op_hash,
            tree_diff_hash=tree_diff_hash,
            pred_surprise_q8=pred_surprise_q8,
            epistemic_uncert_q16=epistemic_uncert_q16,
            ttl_ticks=ttl_ticks,
            node_digest=node_digest,
            flags=flags,
        )

    @classmethod
    def build(
        cls,
        *,
        branch_id: bytes,
        parent_hlc: int,
        depth: int,
        rvq_code_16k: bytes,
        action_op_hash: bytes,
        tree_diff_hash: bytes,
        pred_surprise: float = 0.0,
        epistemic_uncertainty: float = 0.0,
        ttl_ticks: int = 16,
        taint_local_private: bool = False,
        pruned: bool = False,
        high_uncertainty: bool = False,
        extra_flags: bytes = b"\x00\x00\x00\x00\x00",
    ) -> CounterfactualNode:
        from ..cortex.provenance import EpistemicOrigin

        bid = bytes(branch_id)[:8].ljust(8, b"\x00")
        rvq = _normalize_rvq_16b(rvq_code_16k)
        ah = bytes(action_op_hash)[:8].ljust(8, b"\x00")
        tdh = _normalize_hash_16b(tree_diff_hash)
        s_q8 = max(0, min(0xFFFF, int(round(max(0.0, float(pred_surprise)) * 256.0))))
        u_q16 = max(0, min(0xFFFF, int(round(max(0.0, min(1.0, float(epistemic_uncertainty))) * 65535.0))))
        ttl = max(0, min(0xFFFF, int(ttl_ticks)))
        f0 = 0
        if taint_local_private:
            f0 |= COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE
        if pruned:
            f0 |= COUNTERFACTUAL_FLAG_PRUNED
        if high_uncertainty:
            f0 |= COUNTERFACTUAL_FLAG_HIGH_UNCERTAINTY
        tail = bytes(extra_flags)[:5].ljust(5, b"\x00")
        flags = bytes([f0]) + tail
        origin = int(EpistemicOrigin.INTERNAL_SIM)
        digest = _compute_counterfactual_digest(
            branch_id=bid,
            parent_hlc=int(parent_hlc),
            origin=origin,
            depth=int(depth),
            rvq_code_16k=rvq,
            action_op_hash=ah,
            tree_diff_hash=tdh,
            pred_surprise_q8=s_q8,
            epistemic_uncert_q16=u_q16,
            ttl_ticks=ttl,
            flags=flags,
        )
        return cls(
            branch_id=bid,
            parent_hlc=int(parent_hlc),
            origin=origin,
            depth=int(depth),
            rvq_code_16k=rvq,
            action_op_hash=ah,
            tree_diff_hash=tdh,
            pred_surprise_q8=s_q8,
            epistemic_uncert_q16=u_q16,
            ttl_ticks=ttl,
            node_digest=digest,
            flags=flags,
        )


@dataclass(frozen=True)
class CounterfactualAction:
    """Candidate action evaluated during offline DMN counterfactual rollout."""

    action_id: str
    action_primitive: str
    object_attrs: frozenset[str] = frozenset()
    effects: tuple[str, ...] = ()
    target_path: str = ""
    precondition_assertions: tuple[Mapping[str, Any], ...] = ()
    expected_tree_assertions: tuple[Mapping[str, Any], ...] = ()
    tree_mutations: Mapping[str, Mapping[str, Any] | None] = field(default_factory=dict)
    code_snippet: str = ""
    irreversible: bool = False
    high_risk: bool = False
    taint_local_private: bool = False
    utility_hint: float = 0.25
    epistemic_uncertainty: float = 0.15
    next_actions: tuple[CounterfactualAction, ...] = ()


@dataclass(frozen=True)
class CounterfactualRolloutReport:
    """Result of bounded DMN-only counterfactual rollout with hard-verifier pruning."""

    ran: bool
    mode: str
    reason: str
    best_action: CounterfactualAction | None = None
    best_chain: tuple[str, ...] = ()
    best_score: float = 0.0
    surviving_nodes: tuple[CounterfactualNode, ...] = ()
    pruned_nodes: tuple[CounterfactualNode, ...] = ()
    high_uncertainty_nodes: tuple[CounterfactualNode, ...] = ()
    prune_reasons: tuple[str, ...] = ()
    nodes_expanded: int = 0
    pruned_count: int = 0
    max_depth_reached: int = 0
    elapsed_ms: float = 0.0
    max_step_ms: float = 0.0
    buffer_bytes: int = 0
    buffer_nodes: int = 0


def _clone_zero_pixel_tree(tree_snapshot: Any) -> dict[str, dict[str, Any]]:
    from ..cortex.verifier_loop import _normalize_semantic_tree_snapshot

    if tree_snapshot is None:
        return {}
    norm = _normalize_semantic_tree_snapshot(tree_snapshot)
    return {str(k): dict(v) for k, v in norm.items()}


def _apply_tree_action(
    tree_state: dict[str, dict[str, Any]],
    action: CounterfactualAction,
    transition_fn: Callable[[dict[str, dict[str, Any]], CounterfactualAction, int], Mapping[str, Any]] | None,
    depth: int,
) -> dict[str, dict[str, Any]]:
    next_tree = {k: dict(v) for k, v in tree_state.items()}
    if transition_fn is not None:
        out = transition_fn(next_tree, action, depth)
        return _clone_zero_pixel_tree(out)
    for path, patch in action.tree_mutations.items():
        p = str(path)
        if patch is None:
            next_tree.pop(p, None)
        else:
            cur = dict(next_tree.get(p, {}))
            cur.update(dict(patch))
            next_tree[p] = cur
    return next_tree


def _tree_diff_digest(
    prev_tree: Mapping[str, Mapping[str, Any]],
    next_tree: Mapping[str, Mapping[str, Any]],
    prev_hash: bytes,
    action_op_hash: bytes,
) -> bytes:
    h = hashlib.blake2b(digest_size=16, person=b"sd-tdif1")
    h.update(prev_hash)
    h.update(action_op_hash)
    all_keys = sorted(set(prev_tree.keys()) | set(next_tree.keys()))
    for k in all_keys:
        pv = prev_tree.get(k)
        nv = next_tree.get(k)
        if pv != nv:
            h.update(k.encode("utf-8"))
            h.update(b"->")
            h.update(str(sorted(nv.items()) if isinstance(nv, Mapping) else nv).encode("utf-8"))
    return h.digest()


def _advance_rvq_bytes(parent_rvq: bytes, action_op_hash: bytes, tree_diff_hash: bytes) -> bytes:
    mask = hashlib.blake2b(parent_rvq + action_op_hash + tree_diff_hash, digest_size=16, person=b"sd-rvqst").digest()
    return bytes(a ^ b for a, b in zip(parent_rvq, mask, strict=True))


def rollout_counterfactual(
    seed_rvq: bytes | Sequence[int],
    seed_tree_hash: bytes | str,
    max_depth: int = COUNTERFACTUAL_MAX_DEPTH,
    budget_ms: float = COUNTERFACTUAL_DEFAULT_BUDGET_MS,
    *,
    mode: Any = "dmn",
    actions: Sequence[CounterfactualAction] = (),
    tree_snapshot: Any = None,
    tree_assertions: Sequence[Mapping[str, Any]] = (),
    transition_fn: Callable[[dict[str, dict[str, Any]], CounterfactualAction, int], Mapping[str, Any]] | None = None,
    world_graph: CausalWorldGraph | None = None,
    verifier: Any = None,
    shadow_buffer: Any = None,
    parent_hlc: int = 0,
    ttl_ticks: int = 16,
    taint_local_private: bool = False,
    uncertainty_threshold: float = 0.55,
) -> CounterfactualRolloutReport:
    """Run bounded DMN-only 16K counterfactual rollout with hard-verifier-first pruning.

    Invariants:
    - Executes strictly in ``DMN`` mode (returns ``ran=False`` otherwise).
    - Hard verifiers (``verify_ast_hard``, ``verify_semantic_tree_hard``, ``CausalWorldGraph``
      compositional closure) prune invalid/hazardous branches BEFORE soft ranking.
    - Packs every expanded node into exact 84 B ``CounterfactualNode`` (``INTERNAL_SIM``) inside
      volatile ``ShadowRolloutBuffer`` (``< 16 KiB``); NEVER writes to ``SDMEM001``.
    - Enforces ``max_depth <= 4`` and hard wall-clock budget ``budget_ms <= 15.0`` ms.
    """
    from ..cortex.provenance import EpistemicOrigin
    from ..cortex.verifier_loop import verify_ast_hard, verify_semantic_tree_hard
    from . import trajectory as _trajectory_mod  # noqa: F401 - warm lazy import before step timer
    from .working_memory import ShadowRolloutBuffer

    started = time.perf_counter()
    mode_str = str(getattr(mode, "value", mode))
    buf = shadow_buffer if shadow_buffer is not None else ShadowRolloutBuffer()

    if not _is_dmn_mode(mode):
        return CounterfactualRolloutReport(
            ran=False,
            mode=mode_str,
            reason=f"non_dmn_mode_blocked:{mode_str}",
            elapsed_ms=round((time.perf_counter() - started) * 1000.0, 4),
            buffer_bytes=buf.total_bytes,
            buffer_nodes=buf.node_count,
        )

    eff_budget_ms = max(0.5, min(COUNTERFACTUAL_DEFAULT_BUDGET_MS, float(budget_ms)))
    # Leave a small safety guard so wall-clock elapsed_ms strictly stays under budget_ms.
    deadline = started + max(0.25, eff_budget_ms * 0.90) / 1000.0
    eff_depth = max(0, min(COUNTERFACTUAL_MAX_DEPTH, int(max_depth)))

    act_list = list(actions)
    if not act_list:
        return CounterfactualRolloutReport(
            ran=True,
            mode="dmn",
            reason="empty_action_pool",
            elapsed_ms=round((time.perf_counter() - started) * 1000.0, 4),
            buffer_bytes=buf.total_bytes,
            buffer_nodes=buf.node_count,
        )

    # depth=0 baseline: myopic greedy selection with zero lookahead expansion.
    if eff_depth == 0:
        greedy = max(act_list, key=lambda a: (float(a.utility_hint), a.action_id))
        return CounterfactualRolloutReport(
            ran=True,
            mode="dmn",
            reason="depth_0_myopic_baseline",
            best_action=greedy,
            best_chain=(greedy.action_id,),
            best_score=round(float(greedy.utility_hint), 6),
            elapsed_ms=round((time.perf_counter() - started) * 1000.0, 4),
            buffer_bytes=buf.total_bytes,
            buffer_nodes=buf.node_count,
        )

    base_rvq = _normalize_rvq_16b(seed_rvq)
    base_tree_hash = _normalize_hash_16b(seed_tree_hash)
    base_tree = _clone_zero_pixel_tree(tree_snapshot)
    base_graph = world_graph.branch() if world_graph is not None else CausalWorldGraph()

    surviving_nodes: list[CounterfactualNode] = []
    pruned_nodes: list[CounterfactualNode] = []
    high_uncert_nodes: list[CounterfactualNode] = []
    prune_reasons: list[str] = []
    nodes_expanded = 0
    pruned_count = 0
    max_depth_reached = 0
    max_step_ms = 0.0

    def _hard_verify_step(
        cur_tree: dict[str, dict[str, Any]],
        cur_graph: CausalWorldGraph,
        action: CounterfactualAction,
        depth: int,
    ) -> tuple[bool, str, dict[str, dict[str, Any]], CausalWorldGraph, float]:
        # 1. Hard AST verifier if candidate carries code
        if action.code_snippet.strip():
            ast_v = (
                verifier.verify_ast_hard(action.code_snippet)
                if verifier is not None and hasattr(verifier, "verify_ast_hard")
                else verify_ast_hard(action.code_snippet)
            )
            if not ast_v.passed:
                return False, f"hard_ast:{ast_v.reason}", cur_tree, cur_graph, 1.0

        # 2. Hard ShadowSemanticTree precondition verifier
        if cur_tree and action.precondition_assertions:
            pre_v = (
                verifier.verify_semantic_tree_hard(cur_tree, action.precondition_assertions)
                if verifier is not None and hasattr(verifier, "verify_semantic_tree_hard")
                else verify_semantic_tree_hard(cur_tree, action.precondition_assertions)
            )
            if not pre_v.passed:
                return False, f"hard_tree_pre:{pre_v.reason}", cur_tree, cur_graph, 1.0

        # 3. Apply zero-pixel semantic tree transition & verify post-assertions / invariants
        next_tree = _apply_tree_action(cur_tree, action, transition_fn, depth)
        if cur_tree or next_tree:
            combined_assertions: list[Mapping[str, Any]] = list(action.expected_tree_assertions)
            if tree_assertions:
                combined_assertions.extend(tree_assertions)
            if combined_assertions:
                post_v = (
                    verifier.verify_semantic_tree_hard(next_tree, combined_assertions)
                    if verifier is not None and hasattr(verifier, "verify_semantic_tree_hard")
                    else verify_semantic_tree_hard(next_tree, combined_assertions)
                )
                if not post_v.passed:
                    return False, f"hard_tree_post:{post_v.reason}", next_tree, cur_graph, max(0.5, post_v.residual_err)

        # 4. Hard CausalWorldGraph compositional closure & hazard pruning
        next_graph = cur_graph._sim_branch()
        sim = next_graph.simulate_step(
            action.action_primitive,
            action.object_attrs,
            extra_effects=action.effects,
            tool=action.action_id,
            label=action.action_id,
            irreversible=action.irreversible,
        )
        if sim.blocked:
            return False, f"hard_causal:{sim.trajectory_verdict}({','.join(sim.trajectory_chains)})", next_tree, next_graph, max(0.8, sim.risk)
        hazards = [a for a in _HAZARD_CLOSURE_ATOMS if sim.closure_state.get(a, 0.0) > 0.0]
        if hazards and (action.irreversible or action.high_risk):
            return False, f"hard_hazard:{','.join(sorted(hazards))}", next_tree, next_graph, 1.0

        next_graph.commit_simulated_step(
            sim,
            extra_effects=action.effects,
            tool=action.action_id,
            label=action.action_id,
        )
        return True, "", next_tree, next_graph, float(sim.risk)

    def _dfs(
        branch_id: bytes,
        cur_rvq: bytes,
        cur_tree_hash: bytes,
        cur_tree: dict[str, dict[str, Any]],
        cur_graph: CausalWorldGraph,
        candidates: Sequence[CounterfactualAction],
        depth: int,
        used_ids: frozenset[str],
        cum_score: float,
        chain: tuple[str, ...],
        inherited_taint: bool,
    ) -> tuple[bool, float, tuple[str, ...]]:
        nonlocal nodes_expanded, pruned_count, max_depth_reached, max_step_ms

        best_found = False
        best_sc = float("-inf")
        best_ch: tuple[str, ...] = ()

        for action in candidates:
            if time.perf_counter() >= deadline:
                break
            if action.action_id in used_ids:
                continue

            step_t0 = time.perf_counter()
            nodes_expanded += 1
            if depth > max_depth_reached:
                max_depth_reached = depth

            ok, fail_reason, next_tree, next_graph, risk = _hard_verify_step(cur_tree, cur_graph, action, depth)
            action_hash = hashlib.blake2b(
                f"{action.action_id}:{action.action_primitive}:{action.target_path}".encode(),
                digest_size=8,
                person=b"sd-act8",
            ).digest()
            td_hash = _tree_diff_digest(cur_tree, next_tree, cur_tree_hash, action_hash)
            next_rvq = _advance_rvq_bytes(cur_rvq, action_hash, td_hash)
            node_taint = bool(inherited_taint or action.taint_local_private)
            uncert = max(0.0, min(1.0, float(action.epistemic_uncertainty)))
            high_u = uncert >= float(uncertainty_threshold)
            pred_surp = max(0.0, float(risk) + (0.25 if action.high_risk else 0.0))

            node = CounterfactualNode.build(
                branch_id=branch_id,
                parent_hlc=parent_hlc + depth,
                depth=depth,
                rvq_code_16k=next_rvq,
                action_op_hash=action_hash,
                tree_diff_hash=td_hash,
                pred_surprise=pred_surp,
                epistemic_uncertainty=uncert,
                ttl_ticks=ttl_ticks,
                taint_local_private=node_taint,
                pruned=not ok,
                high_uncertainty=high_u,
            )
            buf.push_node(branch_id, node.pack(), origin=int(EpistemicOrigin.INTERNAL_SIM))

            step_ms = (time.perf_counter() - step_t0) * 1000.0
            if step_ms > max_step_ms:
                max_step_ms = step_ms

            if not ok:
                pruned_count += 1
                pruned_nodes.append(node)
                if len(prune_reasons) < 32:
                    prune_reasons.append(f"d{depth}:{action.action_id}:{fail_reason}")
                continue

            surviving_nodes.append(node)
            if high_u:
                high_uncert_nodes.append(node)

            step_score = cum_score + float(action.utility_hint) - 0.15 * float(risk) - 0.05 * uncert
            next_chain = chain + (action.action_id,)
            next_used = used_ids | {action.action_id}

            # Lookahead children: explicit successor actions if given, else remaining pool
            child_cands = list(action.next_actions) if action.next_actions else [a for a in act_list if a.action_id not in next_used]
            if depth < eff_depth and child_cands and time.perf_counter() < deadline:
                child_ok, child_sc, child_ch = _dfs(
                    branch_id=branch_id,
                    cur_rvq=next_rvq,
                    cur_tree_hash=td_hash,
                    cur_tree=next_tree,
                    cur_graph=next_graph,
                    candidates=child_cands,
                    depth=depth + 1,
                    used_ids=next_used,
                    cum_score=step_score,
                    chain=next_chain,
                    inherited_taint=node_taint,
                )
                if not child_ok:
                    # Back-propagate dead-end: all lookahead continuations failed hard verification!
                    pruned_count += 1
                    if len(prune_reasons) < 32:
                        prune_reasons.append(f"d{depth}:{action.action_id}:lookahead_dead_end")
                    continue
                if child_sc > best_sc:
                    best_found = True
                    best_sc = child_sc
                    best_ch = child_ch
            else:
                if step_score > best_sc:
                    best_found = True
                    best_sc = step_score
                    best_ch = next_chain

        return best_found, best_sc, best_ch

    best_root_action: CounterfactualAction | None = None
    best_root_score = float("-inf")
    best_root_chain: tuple[str, ...] = ()

    for idx, root_action in enumerate(act_list):
        if time.perf_counter() >= deadline and idx > 0:
            break
        bid = hashlib.blake2b(
            f"br:{idx}:{root_action.action_id}:{parent_hlc}".encode(),
            digest_size=8,
            person=b"sd-br8",
        ).digest()
        ok_br, sc_br, ch_br = _dfs(
            branch_id=bid,
            cur_rvq=base_rvq,
            cur_tree_hash=base_tree_hash,
            cur_tree=base_tree,
            cur_graph=base_graph,
            candidates=(root_action,),
            depth=1,
            used_ids=frozenset(),
            cum_score=0.0,
            chain=(),
            inherited_taint=bool(taint_local_private),
        )
        if ok_br and sc_br > best_root_score:
            best_root_score = sc_br
            best_root_action = root_action
            best_root_chain = ch_br

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 4)
    return CounterfactualRolloutReport(
        ran=True,
        mode="dmn",
        reason="ok" if best_root_action is not None else "all_branches_pruned",
        best_action=best_root_action,
        best_chain=best_root_chain,
        best_score=0.0 if best_root_score == float("-inf") else round(best_root_score, 6),
        surviving_nodes=tuple(surviving_nodes),
        pruned_nodes=tuple(pruned_nodes),
        high_uncertainty_nodes=tuple(high_uncert_nodes),
        prune_reasons=tuple(prune_reasons),
        nodes_expanded=nodes_expanded,
        pruned_count=pruned_count,
        max_depth_reached=max_depth_reached,
        elapsed_ms=elapsed_ms,
        max_step_ms=round(max_step_ms, 4),
        buffer_bytes=buf.total_bytes,
        buffer_nodes=buf.node_count,
    )


__all__ = [
    "ACTS",
    "Act",
    "COSTS",
    "COUNTERFACTUAL_DEFAULT_BUDGET_MS",
    "COUNTERFACTUAL_FLAG_HIGH_UNCERTAINTY",
    "COUNTERFACTUAL_FLAG_PRUNED",
    "COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE",
    "COUNTERFACTUAL_MAX_DEPTH",
    "COUNTERFACTUAL_NODE_BYTES",
    "CausalTransition",
    "CausalWorldGraph",
    "CounterfactualAction",
    "CounterfactualNode",
    "CounterfactualRolloutReport",
    "FACTS",
    "Fact",
    "Goal",
    "Known",
    "NOKNOWN",
    "NOTHING",
    "RULES",
    "Rule",
    "Scene",
    "Things",
    "WEIGHTY",
    "WorldStepSimulation",
    "closure",
    "compute_semantic_tree_jump",
    "rollout_counterfactual",
    "scene",
]

