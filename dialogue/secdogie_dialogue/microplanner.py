"""Centering-Theory Chinese Zero-Anaphora & 3-Step Lightweight Microplanner.

Lives strictly inside ``dialogue/`` (pure expression layer) and NEVER pollutes
``citadel/secdogie_citadel/cortex/`` or the decision path:

1. **Hide internal 14-question survey prompts & 11+ enum buttons**:
   Raw 14-question Socratic readings stay exclusively in collapsible reasoning details.
   User-facing ``ASK`` turns pick the single highest-information-gain dimension and emit
   exactly **1 context-grounded natural question** plus **2–3 substantive choices**.
2. **Dead-End Fallback Ban**:
   Detects and rescues non-advancing dead-end fillers ("明白，我在听", "好的，我在听",
   "I'm listening", etc.) into concrete next-step guidance or focused clarification.
3. **Centering Theory (``C_f`` forward-looking centers & ``C_b`` backward-looking center)**:
   - *Step 1 — Sentence Aggregation*: merges and deduplicates fragmented status clauses.
   - *Step 2 — Referring Expression Generation (REG)*: automatically triggers Chinese
     zero-anaphora (零指代省略) or short pronouns on continued focus (``C_b`` unchanged),
     naming the full entity only on first mention or focus shift.
   - *Step 3 — Familiarity Register & 3-Turn Skeleton Cooldown*: adjusts brevity by
     ``familiar.py`` novelty (terse for familiar routines, expanded for novel/high-risk)
     and enforces a 3-turn cooldown over sentence skeleton IDs to eliminate robotic loops.

Pure Python stdlib + read-only ``secdogie_citadel.cortex.questions`` metadata.
Passes ``dialogue/tests/test_purity.py`` (zero capture, FFI, or agent imports).
"""
from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from secdogie_citadel.cortex import questions as Q

SKELETON_COOLDOWN = 3
MAX_CLARIFY_OPTIONS = 3
MIN_CLARIFY_OPTIONS = 2

# Centering transitions (Grosz, Joshi & Weinstein 1995)
TRANSITION_NEW = "new_topic"
TRANSITION_CONTINUE = "continue"
TRANSITION_RETAIN = "retain"
TRANSITION_SMOOTH_SHIFT = "smooth_shift"
TRANSITION_ROUGH_SHIFT = "rough_shift"

# Internal 14-question stems that must never leak into main user-facing Talk turns
INTERNAL_SURVEY_STEMS: frozenset[str] = frozenset(
    s.strip()
    for q in Q.QUESTIONS
    for s in (q.zh, q.en)
    if s and s.strip()
)

# Banned dead-end filler replies that stall conversation instead of advancing intent
DEAD_END_PHRASES: tuple[str, ...] = (
    "明白，我在听",
    "明白,我在听",
    "明白我在听",
    "好的，我在听",
    "好的,我在听",
    "收到，我在听",
    "嗯，我在听",
    "我在听",
    "明白了",
    "收到，请说",
    "i hear you",
    "i'm listening",
    "im listening",
    "got it, i'm listening",
    "understood, listening",
    "okay, listening",
)

# Everyday short conversational phrases kept strictly inside dialogue/ (never in citadel/ decision path)
_GREETING_WORDS: frozenset[str] = frozenset({
    "hi", "hii", "hello", "hey", "heyy", "yo", "sup", "hola", "hi there", "hello there", "hey there",
    "你好", "你好呀", "你好啊", "您好", "嗨", "哈喽", "哈罗", "在吗", "在不在", "在么", "有人吗",
})
_MORNING_WORDS: frozenset[str] = frozenset({
    "gm", "good morning", "morning", "早", "早安", "早上好", "早上好呀", "上午好", "中午好", "下午好", "晚上好",
})
_NIGHT_WORDS: frozenset[str] = frozenset({
    "gn", "good night", "goodnight", "nighty", "晚安", "晚安呀", "睡了", "去睡了",
})
_BYE_WORDS: frozenset[str] = frozenset({
    "bye", "byebye", "goodbye", "see you", "see ya", "cya", "ttyl", "再见", "拜拜", "拜", "回见", "先走了",
})
_THANKS_WORDS: frozenset[str] = frozenset({
    "thanks", "thank you", "thx", "ty", "tysm", "appreciated", "谢谢", "谢谢你", "多谢", "感谢", "辛苦了", "谢了",
})
_HOW_ARE_YOU: frozenset[str] = frozenset({
    "how are you", "hows it going", "how are u", "你好吗", "最近怎么样", "还好吗", "怎么样",
})
_PING_WORDS: frozenset[str] = frozenset({
    "test", "testing", "ping", "hello world", "测试", "测试一下", "测一下", "连通性测试",
})
_IDENTITY_WORDS: frozenset[str] = frozenset({
    "你是谁", "你叫什么", "你叫什么名字", "你能做什么", "你能干嘛", "你会什么", "介绍一下你自己", "自我介绍",
    "who are you", "what are you", "what can you do", "introduce yourself", "your name",
})
_IDENTITY_PHRASES: tuple[str, ...] = (
    "who are you", "what can you do", "what are you", "你是谁", "你能做什么", "你能干嘛", "你会什么",
)
_PUSHBACK_MARKERS: tuple[str, ...] = (
    "你有病", "有病吧", "有病吗", "笨蛋", "傻逼", "沙雕", "智障", "废物", "真蠢", "好蠢", "垃圾", "胡说八道", "答非所问", "闭嘴",
    "are you stupid", "you stupid", "idiot", "moron", "dumb", "shut up", "useless", "nonsense", "you suck", "wtf is wrong",
)

COMMON_SHORT_WORDS: frozenset[str] = frozenset({
    "hi", "hey", "hello", "hola", "yo", "sup", "gm", "gn", "ok", "kk", "yes", "yep", "yeah", "no", "nope", "nah",
    "bye", "cya", "thx", "ty", "np", "gg", "lol", "haha", "hmm", "huh", "wow", "oops", "sorry", "please", "thanks",
    "test", "ping", "help", "info", "status", "hi there", "测试", "你好", "在吗", "谢谢", "再见", "早安", "晚安",
})


def is_common_short_word(text: str) -> bool:
    """Return True for common greetings/acks/pings that must never trigger OOV shorthand or alias pollution."""
    raw = (text or "").strip(" \t\r\n?？!！。.,，、~～…\"'“”‘’()（）[]【】").lower()
    if not raw:
        return False
    return raw in COMMON_SHORT_WORDS or _norm_text(raw) in COMMON_SHORT_WORDS

# Relative decision importance when ranking uncertain dimensions by information gain
_Q_WEIGHT: dict[str, float] = {
    "others": 1.35,
    "seat": 1.30,
    "clear": 1.25,
    "effect": 1.20,
    "to": 1.10,
    "undo": 1.05,
    "kind": 1.00,
    "pushed": 0.95,
    "stake": 0.90,
    "dear": 0.85,
    "why": 0.80,
    "assured": 0.75,
    "mood": 0.70,
    "self": 1.50,
}

_PRONOUN_BY_KIND_ZH: dict[str, str] = {
    "file": "这份文件",
    "document": "这份文档",
    "folder": "这个目录",
    "symbol": "这段代码",
    "person": "对方",
    "contact": "对方",
    "account": "这个账号",
    "app": "这个应用",
    "control": "这个按钮",
    "goal": "这件事",
}


def _norm_text(text: str) -> str:
    return "".join(ch for ch in text.strip().lower() if ch not in " 。.！!？?，,、~～…")


def is_dead_end(text: str) -> bool:
    """Return True if ``text`` is empty or a banned dead-end filler like '明白，我在听'."""
    raw = (text or "").strip()
    if not raw:
        return True
    low = raw.lower()
    norm = _norm_text(raw)
    for phrase in DEAD_END_PHRASES:
        if low == phrase or norm == _norm_text(phrase):
            return True
    return False


def is_internal_survey_prompt(question_text: str, options: Sequence[str] = ()) -> bool:
    """Detect raw internal 14-question survey prompts or bloated >3 enum option lists."""
    q = (question_text or "").strip()
    if q in INTERNAL_SURVEY_STEMS:
        return True
    if len(options) > MAX_CLARIFY_OPTIONS:
        return True
    return False


# ---------------------------------------------------------------------------
# Centering Theory Discourse State (C_f & C_b)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FocusRef:
    """One discourse entity inside the forward-looking center list ``C_f``."""

    entity_id: str
    label: str
    kind: str = "entity"
    salience: float = 1.0


@dataclass(frozen=True)
class CenteringState:
    cf: tuple[FocusRef, ...]
    cb: FocusRef | None
    cp: FocusRef | None
    transition: str
    same_focus_streak: int


class CenteringTracker:
    """Tracks Centering Theory forward-looking centers ``C_f`` and backward-looking center ``C_b``."""

    def __init__(self) -> None:
        self._cf: tuple[FocusRef, ...] = ()
        self._cb: FocusRef | None = None
        self._streak: int = 0
        self._last_transition: str = TRANSITION_NEW

    @property
    def cf(self) -> tuple[FocusRef, ...]:
        return self._cf

    @property
    def cb(self) -> FocusRef | None:
        return self._cb

    @property
    def cp(self) -> FocusRef | None:
        return self._cf[0] if self._cf else None

    @property
    def same_focus_streak(self) -> int:
        return self._streak

    def snapshot(self) -> CenteringState:
        return CenteringState(
            cf=self._cf,
            cb=self._cb,
            cp=self.cp,
            transition=self._last_transition,
            same_focus_streak=self._streak,
        )

    def advance(self, entities: Sequence[FocusRef]) -> CenteringState:
        """Advance one discourse turn, computing ``C_b(U_n)``, ``C_f(U_n)``, and transition type."""
        dedup: dict[str, FocusRef] = {}
        for e in entities:
            if not e.entity_id.strip():
                continue
            prev = dedup.get(e.entity_id)
            if prev is None or e.salience > prev.salience:
                dedup[e.entity_id] = e
        new_cf = tuple(sorted(dedup.values(), key=lambda x: (-x.salience, x.entity_id)))
        new_ids = {e.entity_id for e in new_cf}

        # C_b(U_n) = highest-ranked member of C_f(U_{n-1}) realized in U_n
        new_cb: FocusRef | None = None
        for old_e in self._cf:
            if old_e.entity_id in new_ids:
                new_cb = dedup[old_e.entity_id]
                break

        new_cp = new_cf[0] if new_cf else None
        prev_cb_id = self._cb.entity_id if self._cb is not None else ""
        new_cb_id = new_cb.entity_id if new_cb is not None else ""
        new_cp_id = new_cp.entity_id if new_cp is not None else ""

        if new_cb is None:
            transition = TRANSITION_NEW
        elif prev_cb_id == "" or prev_cb_id == new_cb_id:
            transition = TRANSITION_CONTINUE if new_cb_id == new_cp_id else TRANSITION_RETAIN
        else:
            transition = TRANSITION_SMOOTH_SHIFT if new_cb_id == new_cp_id else TRANSITION_ROUGH_SHIFT

        if new_cb is not None and (prev_cb_id == new_cb_id or (not prev_cb_id and transition == TRANSITION_CONTINUE)):
            self._streak += 1
        elif new_cb is not None and transition in (TRANSITION_CONTINUE, TRANSITION_RETAIN):
            self._streak = max(1, self._streak)
        else:
            self._streak = 0

        self._cf = new_cf
        self._cb = new_cb
        self._last_transition = transition
        return self.snapshot()


# ---------------------------------------------------------------------------
# Step 1: Sentence Aggregation
# ---------------------------------------------------------------------------


def aggregate_clauses(
    clauses: Sequence[str],
    *,
    focus_label: str = "",
    lang: str = "zh",
) -> str:
    """Step 1: Merge and deduplicate fragmented status clauses into one fluent sentence."""
    cleaned: list[str] = []
    seen_norm: set[str] = set()
    focus_clean = focus_label.strip()

    for raw in clauses:
        piece = (raw or "").strip().strip("。.;；,，")
        if not piece:
            continue
        norm = _norm_text(piece)
        if not norm or norm in seen_norm:
            continue
        seen_norm.add(norm)
        # In subsequent clauses sharing the same focus, drop redundant repeated focus prefix
        if cleaned and focus_clean:
            for wrapper in (f"「{focus_clean}」", f"“{focus_clean}”", focus_clean):
                if piece.startswith(wrapper) and len(piece) > len(wrapper):
                    stripped = piece[len(wrapper) :].lstrip(" ：:，,的")
                    if stripped:
                        piece = stripped
                        break
        cleaned.append(piece)

    if not cleaned:
        return ""
    if len(cleaned) == 1:
        end = "." if lang == "en" else "。"
        return cleaned[0] + ("" if cleaned[0].endswith(("。", ".", "？", "?", "！", "!")) else end)

    if lang == "en":
        if len(cleaned) == 2:
            return f"{cleaned[0]}, and {cleaned[1]}."
        return f"{', '.join(cleaned[:-1])}, and {cleaned[-1]}."

    if len(cleaned) == 2:
        return f"{cleaned[0]}，并{cleaned[1]}。" if not cleaned[1].startswith(("并", "且", "已", "同时")) else f"{cleaned[0]}，{cleaned[1]}。"
    return f"{'，'.join(cleaned[:-1])}，同时{cleaned[-1]}。"


# ---------------------------------------------------------------------------
# Step 2: Referring Expression Generation (REG) with Chinese Zero-Anaphora
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GeneratedRef:
    surface: str  # "" for Chinese zero-anaphora, pronoun ("它"/"it"), or full name ("「...」")
    mode: str  # "zero" | "pronoun" | "full"
    transition: str


def generate_reg(
    target: FocusRef,
    tracker: CenteringTracker,
    *,
    syntactic_role: str = "subject",  # subject | object | prep_object
    lang: str = "zh",
    competing_same_kind: bool = False,
) -> GeneratedRef:
    """Step 2: Generate zero-anaphora, short pronoun, or full name from Centering state."""
    state = tracker.snapshot()
    is_cb = state.cb is not None and state.cb.entity_id == target.entity_id
    is_continued = is_cb and state.transition in (TRANSITION_CONTINUE, TRANSITION_RETAIN)

    # Full name required on focus shift, new topic, or competing entity of identical kind
    if not is_continued or competing_same_kind:
        full = f"“{target.label}”" if lang == "en" else f"「{target.label}」"
        return GeneratedRef(surface=full, mode="full", transition=state.transition)

    if lang == "en":
        return GeneratedRef(surface="it", mode="pronoun", transition=state.transition)

    # Chinese pro-drop / zero-anaphora in topic/subject or direct continued slots
    if syntactic_role == "subject":
        return GeneratedRef(surface="", mode="zero", transition=state.transition)
    if syntactic_role == "object" and state.same_focus_streak >= 1:
        return GeneratedRef(surface="", mode="zero", transition=state.transition)

    # Overt short pronoun when preposition requires a grammatical slot (e.g. "把__发出去")
    pronoun = "它" if state.same_focus_streak >= 1 else _PRONOUN_BY_KIND_ZH.get(target.kind.lower(), "它")
    return GeneratedRef(surface=pronoun, mode="pronoun", transition=state.transition)


# ---------------------------------------------------------------------------
# Information-Gain Dimension Selection & Natural Clarify Options
# ---------------------------------------------------------------------------


def _shannon_entropy(probs: Sequence[float]) -> float:
    total = sum(max(0.0, float(p)) for p in probs)
    if total <= 1e-12:
        return 0.0
    h = 0.0
    for raw in probs:
        p = max(0.0, float(raw)) / total
        if p > 1e-12:
            h -= p * math.log2(p)
    return h


def select_max_ig_question(
    answers: Mapping[str, Any],
    *,
    unsure: Sequence[str] = (),
) -> tuple[str, float]:
    """Pick the single Socratic dimension with maximum information gain (weighted entropy)."""
    candidates = [qid for qid in unsure if qid in Q.BY_ID]
    if not candidates:
        candidates = [qid for qid in answers if qid in Q.BY_ID and qid != "self"]
    if not candidates:
        return "clear", 0.0

    best_qid = candidates[0]
    best_ig = -1.0
    for qid in candidates:
        got = answers.get(qid)
        q = Q.BY_ID[qid]
        if got is None:
            ig = 0.5 * _Q_WEIGHT.get(qid, 1.0)
        else:
            dist = got[2] if len(got) > 2 and got[2] else None
            if dist is not None:
                norm_h = _shannon_entropy(dist) / max(1e-6, math.log2(max(2, len(q.answers))))
            else:
                conf = float(got[1]) if len(got) > 1 else 0.5
                norm_h = 1.0 - max(0.0, min(1.0, conf))
            ig = norm_h * _Q_WEIGHT.get(qid, 1.0)
            # Explicit clear=no or others=unsure carries direct actionable information gain
            top_a = got[0] if len(got) > 0 else ""
            if (qid == "clear" and top_a == "no") or (qid in ("others", "seat") and top_a == "unsure"):
                ig += 0.35
        if ig > best_ig:
            best_ig = ig
            best_qid = qid
    return best_qid, round(max(0.0, best_ig), 4)


@dataclass(frozen=True)
class ClarifyOption:
    """One concrete user-facing clarification option (2–3 max, never 11 enum buttons)."""

    label: str
    answer_id: str
    qid: str
    slot_value: str = ""


@dataclass(frozen=True)
class PlannedClarification:
    """Natural 1-sentence clarification + 2–3 substantive choices + collapsible 14-Q detail."""

    question: str
    options: tuple[ClarifyOption, ...]
    selected_qid: str
    info_gain: float
    register: str  # terse | balanced | expanded
    reg_mode: str  # zero | pronoun | full
    skeleton_id: str
    reasoning_detail: dict[str, Any] = field(default_factory=dict)

    @property
    def option_labels(self) -> tuple[str, ...]:
        return tuple(o.label for o in self.options)


# ---------------------------------------------------------------------------
# Step 3: Familiarity Register, 3-Turn Skeleton Cooldown & MicroPlanner
# ---------------------------------------------------------------------------


_ASK_SKELETONS: dict[str, dict[str, tuple[tuple[str, str], ...]]] = {
    "zh": {
        "clear": (
            ("ask_clear_1", "{ref}具体要处理哪一项，或者你想让我做到哪一步？"),
            ("ask_clear_2", "我先确认下对象和范围：{ref}这边你想先从哪里下手？"),
            ("ask_clear_3", "怕理解偏了，{ref}你是想直接执行、先看详情，还是指定目标？"),
            ("ask_clear_4", "为了不误动别处，能明确下{ref}要操作的具体目标吗？"),
        ),
        "others": (
            ("ask_others_1", "这一步会牵涉到别人，{ref}对方已经知情并同意了吗？"),
            ("ask_others_2", "{ref}会影响到他人那边，咱们先确认下权限和同意情况？"),
            ("ask_others_3", "涉及外部对象前确认一句：{ref}是只动你自己的部分，还是对方已认可？"),
            ("ask_others_4", "在改动{ref}之前，想确认下这事只归你这边，还是需要对方点头？"),
        ),
        "seat": (
            ("ask_seat_1", "换位看一眼，{ref}牵涉到的人会介意这样做吗？"),
            ("ask_seat_2", "{ref}会触及别人，对方那边有没有提前说好？"),
            ("ask_seat_3", "确认个边界：{ref}如果现在执行，相关方能接受吗？"),
            ("ask_seat_4", "先核实一句，{ref}这件事已经和相关人打过招呼了吗？"),
        ),
        "effect": (
            ("ask_effect_1", "{ref}你是只想先查看确认，还是要直接改动保存？"),
            ("ask_effect_2", "确认下预期结果：{ref}这次是只读检查、留份备份再改，还是直接执行？"),
            ("ask_effect_3", "{ref}动手前定一下力度：只看不改，还是按改动执行？"),
            ("ask_effect_4", "想对准一下目标，{ref}这步只需要预览，还是直接落盘修改？"),
        ),
        "to": (
            ("ask_to_1", "{ref}这一步是面向你自己的设备/账号，还是发给外面的人？"),
            ("ask_to_2", "确认下接收方：{ref}是内部自用，还是对方已经核实过的联系人？"),
            ("ask_to_3", "{ref}目标对象是谁——你自己的账号，还是需要额外核实的外部对象？"),
            ("ask_to_4", "执行前核对下对象：{ref}只在本地自己用，还是会发出去？"),
        ),
        "undo": (
            ("ask_undo_1", "{ref}这一步改完不好撤回，要先留备份再做，还是直接执行？"),
            ("ask_undo_2", "考虑到回退成本，{ref}你是先做个副本保险，还是确认直接推进？"),
            ("ask_undo_3", "{ref}可能没法一键恢复，先备份一下稳妥，还是你已经留过底了？"),
            ("ask_undo_4", "怕回头找不回来，{ref}要不要先存份快照再继续？"),
        ),
        "kind": (
            ("ask_kind_1", "{ref}你是想先聊聊思路，还是让我直接动手处理？"),
            ("ask_kind_2", "确认下节奏：{ref}现在只需要我给建议，还是立刻开始执行？"),
            ("ask_kind_3", "{ref}咱们是先讨论方案，还是直接按任务跑起来？"),
            ("ask_kind_4", "我确认一下意图：{ref}只需要回答问题，还是需要我直接操作？"),
        ),
    },
    "en": {
        "clear": (
            ("ask_clear_en_1", "Which specific target should I act on for {ref}, or would you like to preview first?"),
            ("ask_clear_en_2", "Before touching anything on {ref}, could you pick the exact scope?"),
            ("ask_clear_en_3", "To avoid touching the wrong thing on {ref}, should I inspect first or run on a named target?"),
            ("ask_clear_en_4", "Could you confirm the exact target and scope for {ref}?"),
        ),
        "others": (
            ("ask_others_en_1", "This affects someone else — have they already agreed regarding {ref}?"),
            ("ask_others_en_2", "Before proceeding with {ref}, is this strictly your own or explicitly approved by them?"),
            ("ask_others_en_3", "Quick boundary check on {ref}: does everyone affected consent?"),
            ("ask_others_en_4", "Just checking consent on {ref}: only your own data, or confirmed with the other party?"),
        ),
        "effect": (
            ("ask_effect_en_1", "For {ref}, should I just inspect first, back up before changing, or apply directly?"),
            ("ask_effect_en_2", "How far should I go on {ref}: read-only check, safe copy first, or direct edit?"),
            ("ask_effect_en_3", "Confirming impact on {ref}: preview only, or make the change?"),
            ("ask_effect_en_4", "Do you want a read-only look at {ref}, or should I modify it?"),
        ),
        "kind": (
            ("ask_kind_en_1", "For {ref}, would you like advice first or should I go ahead and run it?"),
            ("ask_kind_en_2", "Should I just answer about {ref}, or start executing the task?"),
            ("ask_kind_en_3", "Checking intent on {ref}: discuss options, or take action now?"),
            ("ask_kind_en_4", "Do you want a quick explanation for {ref}, or direct execution?"),
        ),
    },
}

_STATUS_SKELETONS: dict[str, dict[str, tuple[tuple[str, str], ...]]] = {
    "zh": {
        "terse": (
            ("st_terse_1", "{body}"),
            ("st_terse_2", "搞定：{body}"),
            ("st_terse_3", "已完成，{body}"),
            ("st_terse_4", "好了——{body}"),
        ),
        "balanced": (
            ("st_bal_1", "{ref_prefix}{body}"),
            ("st_bal_2", "进度同步：{ref_prefix}{body}"),
            ("st_bal_3", "这边处理完了，{ref_prefix}{body}"),
            ("st_bal_4", "刚核对好：{ref_prefix}{body}"),
        ),
        "expanded": (
            ("st_exp_1", "因为涉及陌生或高风险改动，我先说明影响范围：{ref_prefix}{body}"),
            ("st_exp_2", "这件事影响面较大，确认细节如下：{ref_prefix}{body}"),
            ("st_exp_3", "为了稳妥起见，先把变更与回退边界说清楚：{ref_prefix}{body}"),
            ("st_exp_4", "高谨慎模式提醒——执行前请核对状态：{ref_prefix}{body}"),
        ),
    },
    "en": {
        "terse": (
            ("st_terse_en_1", "{body}"),
            ("st_terse_en_2", "Done: {body}"),
            ("st_terse_en_3", "All set — {body}"),
            ("st_terse_en_4", "Finished: {body}"),
        ),
        "balanced": (
            ("st_bal_en_1", "{ref_prefix}{body}"),
            ("st_bal_en_2", "Update: {ref_prefix}{body}"),
            ("st_bal_en_3", "Checked and ready: {ref_prefix}{body}"),
            ("st_bal_en_4", "Here is where things stand: {ref_prefix}{body}"),
        ),
        "expanded": (
            ("st_exp_en_1", "Since this is unfamiliar or high-impact, here is the full scope: {ref_prefix}{body}"),
            ("st_exp_en_2", "Reviewing impact and rollback before continuing: {ref_prefix}{body}"),
            ("st_exp_en_3", "Taking extra care on this change — details: {ref_prefix}{body}"),
            ("st_exp_en_4", "High-caution summary before proceeding: {ref_prefix}{body}"),
        ),
    },
}

_RESCUE_SKELETONS: dict[str, tuple[tuple[str, str], ...]] = {
    "zh": (
        ("rsc_1", "为了继续推进{ref_suffix}，你是想让我先查现状、按草稿试跑，还是换个目标？"),
        ("rsc_2", "我可以马上接着处理{ref_suffix}——先选一个下一步：只读查看、先做备份，或直接执行？"),
        ("rsc_3", "不想耽误你时间{ref_suffix}，告诉我接下来优先查详情还是直接修改？"),
        ("rsc_4", "下一步你更倾向哪种方式{ref_suffix}：先预览方案、限定范围，还是暂缓处理？"),
    ),
    "en": (
        ("rsc_en_1", "To move forward{ref_suffix}, should I inspect the current state, preview a draft, or pick another target?"),
        ("rsc_en_2", "Ready for the next step{ref_suffix} — would you like a read-only check, a safe backup, or direct action?"),
        ("rsc_en_3", "Which next action fits best{ref_suffix}: check details first, narrow the scope, or pause it?"),
        ("rsc_en_4", "Let's keep momentum{ref_suffix}: preview first, execute directly, or set it aside?"),
    ),
}


def _options_for_qid(qid: str, lang: str) -> tuple[ClarifyOption, ...]:
    """Build 2–3 concrete, substantive options for a max-IG dimension (never 11 enum buttons)."""
    if lang == "en":
        table = {
            "clear": (
                ClarifyOption("Inspect / preview first", "yes", "clear", "preview"),
                ClarifyOption("Name the exact target", "no", "clear", "specify_target"),
                ClarifyOption("Set aside for now", "drop", "clear", "park"),
            ),
            "others": (
                ClarifyOption("Only my own data", "self", "others", "self"),
                ClarifyOption("They already agreed", "fine", "others", "consented"),
                ClarifyOption("Hold off for now", "drop", "others", "park"),
            ),
            "seat": (
                ClarifyOption("Touches nobody else", "nobody", "seat", "self"),
                ClarifyOption("They already agreed", "no", "seat", "consented"),
                ClarifyOption("Hold off for now", "drop", "seat", "park"),
            ),
            "effect": (
                ClarifyOption("Read / preview only", "nothing", "effect", "readonly"),
                ClarifyOption("Edit with backup", "makes", "effect", "safe_edit"),
                ClarifyOption("Cancel for now", "drop", "effect", "park"),
            ),
            "to": (
                ClarifyOption("My own account / device", "own", "to", "own"),
                ClarifyOption("Verified contact", "known", "to", "known"),
                ClarifyOption("Cancel for now", "drop", "to", "park"),
            ),
            "undo": (
                ClarifyOption("Keep a backup first", "easily", "undo", "backup_first"),
                ClarifyOption("Proceed directly", "hardly", "undo", "direct"),
                ClarifyOption("Hold off", "drop", "undo", "park"),
            ),
            "kind": (
                ClarifyOption("Just explain / advise", "ask", "kind", "advise"),
                ClarifyOption("Run as a task", "task", "kind", "execute"),
                ClarifyOption("Never mind", "drop", "kind", "park"),
            ),
        }
        return table.get(qid, table["clear"])

    table_zh = {
        "clear": (
            ClarifyOption("先只读查看现状", "yes", "clear", "preview"),
            ClarifyOption("我来补充具体对象", "no", "clear", "specify_target"),
            ClarifyOption("先放一放", "drop", "clear", "park"),
        ),
        "others": (
            ClarifyOption("只涉及我自己的东西", "self", "others", "self"),
            ClarifyOption("对方已经同意", "fine", "others", "consented"),
            ClarifyOption("先不做了", "drop", "others", "park"),
        ),
        "seat": (
            ClarifyOption("不牵涉别人", "nobody", "seat", "self"),
            ClarifyOption("已经沟通同意", "no", "seat", "consented"),
            ClarifyOption("先不做了", "drop", "seat", "park"),
        ),
        "effect": (
            ClarifyOption("只查看不修改", "nothing", "effect", "readonly"),
            ClarifyOption("先留备份再修改", "makes", "effect", "safe_edit"),
            ClarifyOption("先不做了", "drop", "effect", "park"),
        ),
        "to": (
            ClarifyOption("发给我自己的设备/账号", "own", "to", "own"),
            ClarifyOption("已核实的熟人/同事", "known", "to", "known"),
            ClarifyOption("先不做了", "drop", "to", "park"),
        ),
        "undo": (
            ClarifyOption("先备份再继续", "easily", "undo", "backup_first"),
            ClarifyOption("已确认直接执行", "hardly", "undo", "direct"),
            ClarifyOption("先不做了", "drop", "undo", "park"),
        ),
        "kind": (
            ClarifyOption("只要建议和说明", "ask", "kind", "advise"),
            ClarifyOption("直接帮我执行", "task", "kind", "execute"),
            ClarifyOption("先不做了", "drop", "kind", "park"),
        ),
    }
    return table_zh.get(qid, table_zh["clear"])


def register_for_novelty(novelty: float, *, high_risk: bool = False) -> str:
    """Select verbosity register from ``familiar.py`` novelty score and risk level."""
    if high_risk or float(novelty) >= 0.65:
        return "expanded"
    if float(novelty) < 0.25:
        return "terse"
    return "balanced"


class MicroPlanner:
    """3-step lightweight dialogue microplanner with Centering Theory & 3-turn skeleton cooldown."""

    def __init__(self, *, cooldown: int = SKELETON_COOLDOWN) -> None:
        self.centering = CenteringTracker()
        self.cooldown = max(1, int(cooldown))
        self._recent_skeletons: deque[str] = deque(maxlen=self.cooldown)
        self._turn = 0

    @property
    def recent_skeletons(self) -> tuple[str, ...]:
        return tuple(self._recent_skeletons)

    def _pick_skeleton(self, pool: Sequence[tuple[str, str]]) -> tuple[str, str]:
        n = len(pool)
        start = self._turn % n
        chosen = pool[start]
        for offset in range(n):
            cand = pool[(start + offset) % n]
            if cand[0] not in self._recent_skeletons:
                chosen = cand
                break
        self._recent_skeletons.append(chosen[0])
        self._turn += 1
        return chosen

    def plan_status(
        self,
        clauses: Sequence[str],
        *,
        focus: FocusRef | None = None,
        other_entities: Sequence[FocusRef] = (),
        novelty: float = 0.0,
        high_risk: bool = False,
        lang: str = "zh",
    ) -> tuple[str, dict[str, Any]]:
        """Run all 3 microplanning steps (Aggregation -> REG -> Familiarity Register + Cooldown)."""
        entities = ([focus] if focus is not None else []) + list(other_entities)
        c_state = self.centering.advance(entities) if entities else self.centering.snapshot()

        reg = GeneratedRef("", "zero", c_state.transition)
        competing = (
            focus is not None
            and any(e.entity_id != focus.entity_id and e.kind == focus.kind for e in other_entities)
        )
        if focus is not None:
            reg = generate_reg(focus, self.centering, syntactic_role="subject", lang=lang, competing_same_kind=competing)

        # Step 1: Sentence aggregation (dedupe + merge)
        body = aggregate_clauses(clauses, focus_label=focus.label if focus is not None else "", lang=lang)
        if not body:
            rescued, meta = self.rescue_reply("", focus=focus, novelty=novelty, lang=lang)
            return rescued, meta

        # Step 3: Familiarity register + 3-turn skeleton cooldown
        register = register_for_novelty(novelty, high_risk=high_risk)
        lang_key = "en" if lang == "en" else "zh"
        pool = _STATUS_SKELETONS[lang_key][register]
        sk_id, tmpl = self._pick_skeleton(pool)

        if reg.mode == "zero" or not reg.surface:
            ref_prefix = ""
        elif lang_key == "en":
            ref_prefix = f"{reg.surface}: " if reg.mode == "full" else ""
        else:
            ref_prefix = f"{reg.surface}这边，" if reg.mode == "full" else f"{reg.surface}"

        # In terse mode for familiar routines, keep it ultra-concise (skip redundant focus prefix on zero-anaphora)
        text = tmpl.format(body=body, ref_prefix=ref_prefix).strip()
        return text, {
            "register": register,
            "reg_mode": reg.mode,
            "reg_surface": reg.surface,
            "transition": c_state.transition,
            "cb": c_state.cb.entity_id if c_state.cb is not None else "",
            "cf": [e.entity_id for e in c_state.cf],
            "skeleton_id": sk_id,
        }

    def plan_clarify(
        self,
        answers: Mapping[str, Any] | None = None,
        *,
        unsure: Sequence[str] = (),
        title: str = "",
        focus: FocusRef | None = None,
        other_entities: Sequence[FocusRef] = (),
        novelty: float = 0.3,
        high_risk: bool = False,
        lang: str = "zh",
    ) -> PlannedClarification:
        """Emit 1 natural context-grounded ASK sentence + 2–3 concrete choices, hiding 14-Q stems."""
        ans = dict(answers or {})
        qid, ig = select_max_ig_question(ans, unsure=unsure)
        lang_key = "en" if lang == "en" else "zh"

        eff_focus = focus
        if eff_focus is None and title.strip():
            eff_focus = FocusRef(entity_id=f"req:{title.strip()}", label=title.strip()[:24], kind="goal")

        entities = ([eff_focus] if eff_focus is not None else []) + list(other_entities)
        c_state = self.centering.advance(entities) if entities else self.centering.snapshot()

        reg = GeneratedRef("", "zero", c_state.transition)
        if eff_focus is not None:
            competing = any(e.entity_id != eff_focus.entity_id and e.kind == eff_focus.kind for e in other_entities)
            reg = generate_reg(
                eff_focus,
                self.centering,
                syntactic_role="object",
                lang=lang_key,
                competing_same_kind=competing,
            )

        register = register_for_novelty(novelty, high_risk=high_risk)
        buckets = _ASK_SKELETONS[lang_key]
        pool = buckets.get(qid, buckets["clear"])
        sk_id, tmpl = self._pick_skeleton(pool)

        if reg.mode == "zero" or not reg.surface:
            ref_str = "" if lang_key == "zh" else "this"
        else:
            ref_str = reg.surface

        question = tmpl.format(ref=ref_str).replace("  ", " ").replace("：，", "：").strip()
        if register == "expanded" and lang_key == "zh" and not question.startswith("因为"):
            prefix = "这件事比较陌生或影响较大，"
            question = prefix + question
        elif register == "expanded" and lang_key == "en":
            question = "Since this is unfamiliar or high-impact: " + question

        options = _options_for_qid(qid, lang_key)[:MAX_CLARIFY_OPTIONS]
        assert MIN_CLARIFY_OPTIONS <= len(options) <= MAX_CLARIFY_OPTIONS

        # Preserve full raw 14-question survey ONLY inside collapsible reasoning details
        raw_14q = []
        for q in Q.QUESTIONS:
            if q.id in ans:
                got = ans[q.id]
                a_id = got[0] if len(got) > 0 else ""
                conf = float(got[1]) if len(got) > 1 else 0.0
                raw_14q.append(
                    {
                        "id": q.id,
                        "prompt": q.zh if lang_key == "zh" else q.en,
                        "answer": a_id,
                        "meaning": q.meaning(a_id, lang_key),
                        "sure": round(conf, 3),
                    }
                )

        return PlannedClarification(
            question=question,
            options=options,
            selected_qid=qid,
            info_gain=ig,
            register=register,
            reg_mode=reg.mode,
            skeleton_id=sk_id,
            reasoning_detail={
                "collapsed": True,
                "selected_qid": qid,
                "info_gain": ig,
                "internal_questions": raw_14q,
                "centering": {
                    "cb": c_state.cb.entity_id if c_state.cb is not None else "",
                    "cf": [e.entity_id for e in c_state.cf],
                    "transition": c_state.transition,
                },
            },
        )

    def rescue_reply(
        self,
        candidate_text: str,
        *,
        focus: FocusRef | None = None,
        novelty: float = 0.3,
        lang: str = "zh",
    ) -> tuple[str, dict[str, Any]]:
        """Block dead-end fallbacks ('明白，我在听', etc.) and replace with an actionable reply."""
        lang_key = "en" if lang == "en" else "zh"
        if not is_dead_end(candidate_text):
            return candidate_text.strip(), {"rescued": False, "skeleton_id": ""}

        c_state = self.centering.advance([focus]) if focus is not None else self.centering.snapshot()
        ref_suffix = ""
        reg_mode = "zero"
        if focus is not None:
            reg = generate_reg(focus, self.centering, syntactic_role="object", lang=lang_key)
            reg_mode = reg.mode
            if reg.surface:
                ref_suffix = f" {reg.surface}" if lang_key == "en" else reg.surface

        sk_id, tmpl = self._pick_skeleton(_RESCUE_SKELETONS[lang_key])
        rescued = tmpl.format(ref_suffix=ref_suffix).strip()
        return rescued, {
            "rescued": True,
            "blocked_dead_end": candidate_text.strip(),
            "register": register_for_novelty(novelty),
            "reg_mode": reg_mode,
            "transition": c_state.transition,
            "skeleton_id": sk_id,
            "options": [o.label for o in _options_for_qid("clear", lang_key)],
        }

    def compose_answer(
        self,
        query: str,
        summary: str = "",
        *,
        source_label: str = "",
        is_weather: bool = False,
        lang: str = "zh",
    ) -> str:
        """Turn a zero-key web summary (or offline fallback) into a natural conversational reply."""
        lang_key = "en" if lang == "en" else "zh"
        clean_q = (query or "").strip()[:48]
        clean_s = (summary or "").strip()
        if clean_s:
            if source_label:
                if lang_key == "en":
                    return f"{clean_s} (Source: {source_label})"
                return f"{clean_s}（来源：{source_label}）"
            return clean_s
        if is_weather:
            if lang_key == "en":
                return (
                    "I couldn't reach the weather service right now in local mode. "
                    "Tell me the city name or check your network connection, and I'll look it up again."
                )
            return "本地联网天气服务暂时没连上；你可以告诉我具体城市名（例如「北京今天天气」），或检查网络后再问我。"
        if lang_key == "en":
            topic = f" about “{clean_q}”" if clean_q else ""
            return (
                f"I'm running in local mode without an external AI key and couldn't fetch a quick summary{topic} right now. "
                "Try checking your network, narrowing the topic, or connecting an external model on the Gate page."
            )
        topic = f"关于「{clean_q}」的" if clean_q else ""
        return (
            f"当前为本地无 Key 模式，刚刚没能联网拉到{topic}摘要。"
            "你可以换个更具体的关键词再问我、检查网络连接，或在「门」页接上外部 AI 模型。"
        )

    def classify_talk_reply(self, text: str, *, lang: str = "zh") -> str | None:
        """Return a natural, intent- and language-matched reply for everyday conversational turns.

        Lives strictly inside the ``dialogue/`` expression layer (never on ``citadel/``'s decision path).
        Returns ``None`` when the utterance does not match a clear conversational move.
        """
        raw = (text or "").strip()
        if not raw:
            return None
        lang_key = "en" if lang == "en" else "zh"
        norm = _norm_text(raw)
        low = raw.lower().strip(" \t\r\n.,!?~…\"'“”‘’()（）")

        if norm in _PING_WORDS or low in _PING_WORDS:
            return (
                "Link check passed — local node and cortex are responding normally."
                if lang_key == "en"
                else "链路正常，本地节点与前额叶响应正常。"
            )
        if any(m in norm or m in low for m in _PUSHBACK_MARKERS):
            return self._pick_talk_skeleton(
                "talk_pushback",
                (
                    ("pb_a", "Fair — if my last reply missed the mark, tell me what went wrong or what you actually wanted, and I'll skip the filler."),
                    ("pb_b", "That reply wasn't helpful. Say the exact question or task you want handled and I'll address it directly."),
                )
                if lang_key == "en"
                else (
                    ("pb_a", "抱歉，刚才确实没接好。直接告诉我哪句不对，或者你真正想查、想办的事，我不说废话。"),
                    ("pb_b", "刚才回得不对。你把具体问题或任务抛给我，我直接处理。"),
                ),
            )
        if norm in _IDENTITY_WORDS or any(m in low for m in _IDENTITY_PHRASES):
            return (
                "I'm SecDogie, a local-first Artificial Life companion. I run continuously on your own devices with zero screenshots and zero cloud plaintext, guard risky actions locally, and answer via local memory shards or zero-key web lookup (you can also connect your own model key on the Gate tab)."
                if lang_key == "en"
                else "我是 SecDogie，运行在你自有设备上的本地人工生命体：后台持续演化记忆与多设备协同、本地拦截高风险操作（零截屏、零云端明文），支持本地记忆分片与无 Key 联网查询；需要深度长对话时，也可以在「门与心」接入你自己的外部模型 Key。"
            )
        if norm in _NIGHT_WORDS or low in _NIGHT_WORDS:
            return (
                "Good night. I'll stay quiet in the status bar and consolidate memory while idle."
                if lang_key == "en"
                else "晚安，我留在状态栏安静待命，空闲时整理今天的记忆。"
            )
        if norm in _MORNING_WORDS or low in _MORNING_WORDS:
            return (
                "Good morning. The local node is up — what would you like to tackle first?"
                if lang_key == "en"
                else "早安，本地节点在线。今天先处理哪件事？"
            )
        if norm in _BYE_WORDS or low in _BYE_WORDS:
            return (
                "See you later. I'll stay tucked in the status bar whenever you need me."
                if lang_key == "en"
                else "回见，我留在状态栏里，有事随时叫我。"
            )
        if norm in _THANKS_WORDS or low in _THANKS_WORDS:
            return (
                "You're welcome. Let me know if anything else comes up."
                if lang_key == "en"
                else "不客气，还有需要随时说。"
            )
        if norm in _HOW_ARE_YOU or low in _HOW_ARE_YOU:
            return (
                "Running steadily here. What are you working on?"
                if lang_key == "en"
                else "这边一切平稳，本地节点在线。你在忙什么？"
            )
        if norm in _GREETING_WORDS or low in _GREETING_WORDS:
            return self._pick_talk_skeleton(
                "talk_greet",
                (
                    ("gr_a", "Hi — local node is online. What would you like to look up or handle?"),
                    ("gr_b", "Hey, I'm here locally. Ask a question or give me a task."),
                )
                if lang_key == "en"
                else (
                    ("gr_a", "你好，本地节点在线。想查点什么，还是直接交给我一件事？"),
                    ("gr_b", "在的，直接说你的问题或想办的事就好。"),
                ),
            )
        return None

    def _pick_talk_skeleton(self, group: str, choices: Sequence[tuple[str, str]]) -> str:
        """Select a phrasing candidate honoring the 3-turn skeleton cooldown."""
        if not choices:
            return ""
        history = getattr(self, "_recent_skeletons", None)
        for sid, text in choices:
            full_id = f"{group}:{sid}"
            if history is None or full_id not in history:
                if history is not None:
                    history.append(full_id)
                return text
        sid, text = choices[0]
        if history is not None:
            history.append(f"{group}:{sid}")
        return text

    def compose_talk(self, text: str, *, kind: str = "chat", lang: str = "zh") -> str:
        """Compose a natural non-dead-end reply for chat / feelings / unclear remarks without an external model."""
        lang_key = "en" if lang == "en" else "zh"
        matched = self.classify_talk_reply(text, lang=lang_key)
        if matched is not None:
            return matched
        if kind in ("feel", "vent"):
            if lang_key == "en":
                return "That sounds draining. Want to talk it through for a minute, or hand me one small thing to take off your plate?"
            return "听起来挺累的。想先聊聊具体发生了什么，还是把一件烦心的小事直接交给我处理？"
        if kind == "chat":
            raw = (text or "").strip()
            if raw.endswith(("?", "？")):
                if lang_key == "en":
                    return "I didn't match a verified local answer for that question. Try phrasing the topic directly for web lookup, or connect an external model key on the Gate tab."
                return "这个问题本地还没有现成记录。你可以换个更明确的关键词让我联网查摘要，或在「门与心」接入外部模型 Key。"
            return self._pick_talk_skeleton(
                "talk_open",
                (
                    ("op_a", "Running locally without an external LLM key, so I keep replies grounded rather than guessing. Ask a concrete question to search or tell me a task to evaluate."),
                    ("op_b", "Got it — give me a specific question to look up or an action you want reviewed, and I'll handle it locally."),
                )
                if lang_key == "en"
                else (
                    ("op_a", "当前在本地无 Key 模式，我不会硬编泛泛的回复。你可以直接发一个具体问题让我联网查，或者交代一件要处理的任务。"),
                    ("op_b", "如果要我查资料、解释概念或把关某项操作，直接发具体内容就行；需要开放式长对话可在「门与心」接入外部模型 Key。"),
                ),
            )
        if lang_key == "en":
            return "I didn't quite catch what you need yet—would you like an explanation, or should I perform a specific action?"
        return "我还没完全听出你想要哪一步——是想让我查资料解答，还是直接帮你处理某件事？"

    def ask_unknown_shorthand(self, token: str, *, lang: str = "zh") -> str:
        """Offline Layer 2 prompt: ask the user once what an unknown abbreviation/slang means."""
        tok = (token or "").strip()
        if lang == "en":
            return f"What does “{tok}” mean? Tell me once and I'll remember it."
        return f"「{tok}」是什么意思？告诉我一次我就记住了。"

    def confirm_learned_shorthand(
        self,
        token: str,
        expansion: str,
        *,
        source: str = "person",
        extra_reply: str = "",
        lang: str = "zh",
    ) -> str:
        """Confirm that a newly learned abbreviation/slang has been persisted locally."""
        tok = (token or "").strip()
        exp = (expansion or "").strip()
        if lang == "en":
            base = (
                f"Looked it up and remembered it: “{tok}” means “{exp}”."
                if source == "web"
                else f"Got it — I'll remember that “{tok}” means “{exp}” from now on."
            )
        else:
            base = (
                f"我查了一下并记住了：「{tok}」是「{exp}」的意思。"
                if source == "web"
                else f"好，我记住「{tok}」是「{exp}」的意思了，以后直接就能听懂。"
            )
        if extra_reply:
            return f"{base}\n\n{extra_reply}"
        return base

    def explain_previous_turn(
        self,
        last_reply: str,
        *,
        last_user_text: str = "",
        lang: str = "zh",
    ) -> str:
        """Respond to ``("ACT", "SEM:CLARIFY")`` (e.g. WDYM / WTH) by clarifying the previous turn."""
        prev = (last_reply or "").strip()
        prev_u = (last_user_text or "").strip()
        if prev:
            snippet = prev[:220] + ("…" if len(prev) > 220 else "")
            if lang == "en":
                lead = f"About “{prev_u}” — what I meant was: " if prev_u else "What I meant was: "
                return f"{lead}{snippet} Let me know which part you'd like me to explain in more detail."
            lead = f"刚才针对「{prev_u}」，我的意思是：" if prev_u else "刚才我的意思是："
            return f"{lead}{snippet} 如果哪一步不够清楚，告诉我你想展开哪部分细节。"
        if lang == "en":
            return "I haven't said anything to unpack yet — tell me which message or term you'd like me to explain."
        return "前面还没有需要展开的上一句——你想让我解释哪段内容，还是查某个词的意思？"

    def respond_discourse_intent(
        self,
        intent: str,
        *,
        last_reply: str = "",
        last_user_text: str = "",
        active_goal: str = "",
        lang: str = "zh",
    ) -> str:
        """Compose a direct natural reply for cold-start or learned slang discourse acts."""
        goal = (active_goal or "").strip()
        if intent == "clarify":
            return self.explain_previous_turn(last_reply, last_user_text=last_user_text, lang=lang)
        if intent == "uncertain":
            if lang == "en":
                if goal:
                    return f"No problem — for “{goal}”, I can compare two simple options for you, or pause until you decide."
                return "No problem — tell me roughly what you're aiming for, and I can suggest two simple next steps."
            if goal:
                return f"没关系，不用马上定。针对「{goal}」，我可以先给你列两个简单选项对比，或者先放着等你决定。"
            return "没关系，不用急着定。大概说说你想达到什么效果，我可以先给你两个简单方案挑。"
        if intent == "confirm":
            if lang == "en":
                if goal:
                    return f"Confirmed — moving ahead with “{goal}”."
                return "Got it! Tell me the specific task or step you'd like me to run next."
            if goal:
                return f"收到，已确认继续推进「{goal}」。"
            return "收到！接下来你想让我先推进哪一件具体的事？"
        if intent == "cancel":
            if lang == "en":
                if goal:
                    return f"Okay, I've cancelled and parked “{goal}”. Say the word anytime if you want to pick it back up."
                return "Okay, cancelled for now. Let me know whenever you need something else."
            if goal:
                return f"好，「{goal}」先取消并挂起了，什么时候想继续随时叫我。"
            return "好，先不做了，有需要随时叫我。"
        if intent == "praise":
            if lang == "en":
                return "Glad that helped! Let me know what you'd like to tackle next."
            return "不客气！接下来还有什么想一起处理的直接说。"
        return self.compose_talk("", kind="chat", lang=lang)


def resolve_clarify_choice(qid: str, label: str) -> str:
    """Map a MicroPlanner natural clarify button label back to its canonical cortex answer ID."""
    target = (label or "").strip()
    if not target:
        return ""
    for lang_key in ("zh", "en"):
        for opt in _options_for_qid(qid, lang_key):
            if opt.label == target:
                return opt.answer_id
        for q_key in ("clear", "consent", "dear", "others", "effect", "kind"):
            for opt in _options_for_qid(q_key, lang_key):
                if opt.label == target:
                    return opt.answer_id
    return ""


__all__ = [
    "CenteringState",
    "CenteringTracker",
    "ClarifyOption",
    "DEAD_END_PHRASES",
    "FocusRef",
    "GeneratedRef",
    "INTERNAL_SURVEY_STEMS",
    "MAX_CLARIFY_OPTIONS",
    "MIN_CLARIFY_OPTIONS",
    "MicroPlanner",
    "PlannedClarification",
    "SKELETON_COOLDOWN",
    "TRANSITION_CONTINUE",
    "TRANSITION_NEW",
    "TRANSITION_RETAIN",
    "TRANSITION_ROUGH_SHIFT",
    "TRANSITION_SMOOTH_SHIFT",
    "aggregate_clauses",
    "generate_reg",
    "is_dead_end",
    "is_internal_survey_prompt",
    "register_for_novelty",
    "resolve_clarify_choice",
    "select_max_ig_question",
]
