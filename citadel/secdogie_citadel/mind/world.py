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

import time
from dataclasses import dataclass, field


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


# ---------------------------------------------------------------------------
# DMN Shadow Rollout Buffer (Counterfactual Simulation) & StepJEPA Queue
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ShadowRollout:
    """One ephemeral DMN counterfactual mental simulation (never written to durable memory directly)."""

    rollout_id: str
    task_id: str
    baseline_action: str
    candidate_action: str
    baseline_risk: float
    candidate_risk: float
    baseline_utility: float
    candidate_utility: float
    verified: bool = False
    taint_flags: int = 0x04  # TAINT_SHADOW_ROLLOUT

    @property
    def counterfactual_gain(self) -> float:
        return round((self.candidate_utility - self.baseline_utility) + (self.baseline_risk - self.candidate_risk), 6)


class ShadowRolloutBuffer:
    """Ephemeral scratchpad for DMN counterfactual rollouts, strictly purged during synthetic sleep."""

    def __init__(self, *, max_entries: int = 512) -> None:
        self.max_entries = max(1, int(max_entries))
        self._items: list[ShadowRollout] = []
        self._purged_total: int = 0

    def __len__(self) -> int:
        return len(self._items)

    @property
    def active_count(self) -> int:
        return len(self._items)

    @property
    def purged_total(self) -> int:
        return self._purged_total

    def add(self, rollout: ShadowRollout) -> None:
        self._items.append(rollout)
        if len(self._items) > self.max_entries:
            overflow = len(self._items) - self.max_entries
            del self._items[:overflow]

    def items(self) -> tuple[ShadowRollout, ...]:
        return tuple(self._items)

    def evaluate_counterfactual_gain(self, *, verified_only: bool = False) -> float:
        """Return mean positive counterfactual gain across stored rollouts."""
        selected = [r for r in self._items if (not verified_only or r.verified)]
        if not selected:
            return 0.0
        return round(sum(r.counterfactual_gain for r in selected) / float(len(selected)), 6)

    def best_rollout(self) -> ShadowRollout | None:
        if not self._items:
            return None
        return max(self._items, key=lambda r: (r.counterfactual_gain, r.verified, r.rollout_id))

    def purge(self) -> int:
        """Purge all ephemeral shadow rollouts during synthetic sleep (returns purged count)."""
        n = len(self._items)
        self._items.clear()
        self._purged_total += n
        return n


@dataclass(frozen=True)
class StepTransition:
    """One verified StepJEPA state-action-state transition tuple."""

    state_t_hash: str
    action_ast_diff: str
    err_code: str
    state_t1_hash: str
    verified_pass: bool
    source_id: str = ""
    ops: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "state_t_hash": self.state_t_hash,
            "action_ast_diff": self.action_ast_diff,
            "err_code": self.err_code,
            "state_t1_hash": self.state_t1_hash,
            "verified_pass": bool(self.verified_pass),
            "source_id": self.source_id,
            "ops": list(self.ops),
        }

    @classmethod
    def from_dict(cls, data: dict) -> StepTransition:
        return cls(
            state_t_hash=str(data["state_t_hash"]),
            action_ast_diff=str(data["action_ast_diff"]),
            err_code=str(data.get("err_code", "")),
            state_t1_hash=str(data["state_t1_hash"]),
            verified_pass=bool(data.get("verified_pass", False)),
            source_id=str(data.get("source_id", "")),
            ops=tuple(str(x) for x in data.get("ops", ())),
        )


class StepJEPAQueue:
    """Verified-only queue of step-level state transitions for StepJEPA world-model training."""

    def __init__(self) -> None:
        self._transitions: list[StepTransition] = []

    def __len__(self) -> int:
        return len(self._transitions)

    def enqueue(self, transition: StepTransition) -> bool:
        """Accept ONLY ``verified_pass == True`` transitions (fail-closed)."""
        if not transition.verified_pass:
            return False
        self._transitions.append(transition)
        return True

    def transitions(self) -> tuple[StepTransition, ...]:
        return tuple(self._transitions)

    def save_jsonl(self, path) -> int:
        import json
        from pathlib import Path

        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8") as fh:
            for tr in self._transitions:
                fh.write(json.dumps(tr.to_dict(), sort_keys=True, ensure_ascii=False) + "\n")
        return len(self._transitions)

    @classmethod
    def load_jsonl(cls, path) -> StepJEPAQueue:
        import json
        from pathlib import Path

        q = cls()
        p = Path(path)
        if not p.exists():
            return q
        for line in p.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            q.enqueue(StepTransition.from_dict(json.loads(s)))
        return q


__all__ = [
    "ACTS",
    "Act",
    "COSTS",
    "CausalTransition",
    "CausalWorldGraph",
    "FACTS",
    "Fact",
    "Goal",
    "Known",
    "NOKNOWN",
    "NOTHING",
    "RULES",
    "Rule",
    "Scene",
    "ShadowRollout",
    "ShadowRolloutBuffer",
    "StepJEPAQueue",
    "StepTransition",
    "Things",
    "WEIGHTY",
    "WorldStepSimulation",
    "closure",
    "scene",
]

