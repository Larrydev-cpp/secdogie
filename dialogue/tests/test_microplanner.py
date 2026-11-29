"""Unit tests for Module 4: Centering-Theory Chinese Zero-Anaphora & 3-Step Microplanner."""
from __future__ import annotations

import ast
from pathlib import Path

from secdogie_citadel.cortex import questions as Q
from secdogie_dialogue.microplanner import (
    DEAD_END_PHRASES,
    INTERNAL_SURVEY_STEMS,
    MAX_CLARIFY_OPTIONS,
    MIN_CLARIFY_OPTIONS,
    TRANSITION_CONTINUE,
    TRANSITION_NEW,
    TRANSITION_SMOOTH_SHIFT,
    CenteringTracker,
    FocusRef,
    MicroPlanner,
    aggregate_clauses,
    generate_reg,
    is_dead_end,
    is_internal_survey_prompt,
    register_for_novelty,
    select_max_ig_question,
)


def _uniform_dist(n: int) -> tuple[float, ...]:
    return tuple(1.0 / n for _ in range(n))


def test_centering_tracker_cf_cb_and_chinese_zero_anaphora_reg():
    tracker = CenteringTracker()
    doc_a = FocusRef("f1", "季度预算表.xlsx", kind="file", salience=1.0)
    doc_b = FocusRef("f2", "年度合同.pdf", kind="file", salience=0.6)

    # Turn 1: new topic -> full entity name required
    st1 = tracker.advance([doc_a, doc_b])
    assert st1.transition == TRANSITION_NEW
    assert st1.cb is None
    assert [e.entity_id for e in st1.cf] == ["f1", "f2"]
    r1 = generate_reg(doc_a, tracker, syntactic_role="subject", lang="zh")
    assert r1.mode == "full" and r1.surface == "「季度预算表.xlsx」"

    # Turn 2: same focus continues (C_b = f1 == C_p) -> Chinese zero-anaphora triggered!
    st2 = tracker.advance([doc_a])
    assert st2.transition == TRANSITION_CONTINUE
    assert st2.cb is not None and st2.cb.entity_id == "f1"
    r2_subj = generate_reg(doc_a, tracker, syntactic_role="subject", lang="zh")
    assert r2_subj.mode == "zero" and r2_subj.surface == ""
    r2_prep = generate_reg(doc_a, tracker, syntactic_role="prep_object", lang="zh")
    assert r2_prep.mode == "pronoun" and r2_prep.surface in ("它", "这份文件")

    # Turn 3: focus switches to doc_b (previously lower in C_f, now promoted to C_p -> smooth shift)
    doc_b_hot = FocusRef("f2", "年度合同.pdf", kind="file", salience=1.5)
    st3 = tracker.advance([doc_b_hot])
    assert st3.transition in (TRANSITION_NEW, TRANSITION_SMOOTH_SHIFT)
    r3 = generate_reg(doc_b_hot, tracker, syntactic_role="subject", lang="zh")
    assert r3.mode == "full" and r3.surface == "「年度合同.pdf」"


def test_step1_sentence_aggregation_merges_and_deduplicates():
    merged = aggregate_clauses(
        [
            "「周报.docx」已读取",
            "「周报.docx」已读取。",
            "「周报.docx」检查通过",
            "「周报.docx」已归档完成",
        ],
        focus_label="周报.docx",
        lang="zh",
    )
    assert merged.count("周报.docx") == 1
    assert merged.count("已读取") == 1
    assert "检查通过" in merged and "已归档完成" in merged
    assert merged.endswith("。")


def test_step3_familiarity_register_and_3_turn_skeleton_cooldown():
    assert register_for_novelty(0.10) == "terse"
    assert register_for_novelty(0.40) == "balanced"
    assert register_for_novelty(0.75) == "expanded"
    assert register_for_novelty(0.05, high_risk=True) == "expanded"

    mp = MicroPlanner(cooldown=3)
    f = FocusRef("doc1", "周报.docx", kind="file", salience=1.0)

    # Familiar terse turn vs high-risk expanded turn
    t_terse, m_terse = mp.plan_status(["已归档"], focus=f, novelty=0.05, high_risk=False, lang="zh")
    t_exp, m_exp = mp.plan_status(["将覆写配置"], focus=f, novelty=0.80, high_risk=True, lang="zh")
    assert m_terse["register"] == "terse"
    assert m_exp["register"] == "expanded"
    assert len(t_exp) > len(t_terse)

    # 3-turn skeleton cooldown: 4 consecutive turns on same register produce 4 distinct skeletons
    mp2 = MicroPlanner(cooldown=3)
    seen_ids = []
    for i in range(4):
        _, meta = mp2.plan_status([f"步骤 {i} 完成"], focus=f, novelty=0.4, lang="zh")
        seen_ids.append(meta["skeleton_id"])
    assert len(set(seen_ids)) == 4


def test_natural_ask_hides_14q_stems_and_11_enum_buttons_and_picks_max_ig():
    mp = MicroPlanner()
    # Confident on most questions, maximally uncertain on `effect` (13 choices) and slightly unsure on `why`
    answers = {
        "kind": ("task", 0.96, (0.01, 0.01, 0.01, 0.96, 0.01)),
        "others": ("self", 0.95, (0.95, 0.02, 0.01, 0.01, 0.01)),
        "effect": ("makes", 0.15, _uniform_dist(len(Q.BY_ID["effect"].answers))),
        "why": ("tidy", 0.80, tuple(0.80 if i == 2 else 0.20 / (len(Q.BY_ID["why"].answers) - 1)
                                     for i in range(len(Q.BY_ID["why"].answers)))),
    }
    qid, ig = select_max_ig_question(answers, unsure=("effect", "why"))
    assert qid == "effect" and ig > 0.5

    focus = FocusRef("f-proj", "项目目录", kind="folder", salience=1.0)
    plan = mp.plan_clarify(answers, unsure=("effect", "why"), focus=focus, novelty=0.35, lang="zh")

    # 1. Exactly 1 natural question, NEVER leaking any of the 14 internal survey stems
    assert plan.question not in INTERNAL_SURVEY_STEMS
    assert not is_internal_survey_prompt(plan.question, plan.option_labels)
    assert plan.question.count("？") == 1

    # 2. Strictly 2–3 substantive choices (NEVER 11/13 raw enum buttons!)
    assert MIN_CLARIFY_OPTIONS <= len(plan.options) <= MAX_CLARIFY_OPTIONS
    assert len(Q.BY_ID["effect"].answers) > 10  # verify raw enum really was >10

    # 3. Full raw 14-question details stay safely inside collapsed reasoning_detail
    assert plan.reasoning_detail["collapsed"] is True
    assert len(plan.reasoning_detail["internal_questions"]) == 4

    # 4. Follow-up clarify on the SAME focus triggers Chinese zero-anaphora (no repeating 「项目目录」!)
    plan2 = mp.plan_clarify(answers, unsure=("effect",), focus=focus, novelty=0.35, lang="zh")
    assert plan2.reg_mode == "zero"
    assert "项目目录" not in plan2.question
    assert plan2.skeleton_id != plan.skeleton_id


def test_dead_end_fallback_ban_and_rescue():
    mp = MicroPlanner()
    focus = FocusRef("t1", "报销单", kind="file", salience=1.0)

    for bad in ("明白，我在听", "好的，我在听", "我在听", "I'm listening", "   "):
        assert is_dead_end(bad) is True
        rescued, meta = mp.rescue_reply(bad, focus=focus, lang="zh")
        assert meta["rescued"] is True
        assert is_dead_end(rescued) is False
        assert len(meta["options"]) in (2, 3)

    # Legitimate substantive reply passes through untouched
    ok, meta_ok = mp.rescue_reply("已经把报销单按月份分类整理好了。", focus=focus, lang="zh")
    assert meta_ok["rescued"] is False
    assert ok == "已经把报销单按月份分类整理好了。"
    assert "明白，我在听" in DEAD_END_PHRASES


def test_cortex_decision_path_is_never_polluted_by_dialogue_microplanner():
    import secdogie_citadel

    citadel_root = Path(secdogie_citadel.__file__).resolve().parent
    checked = [
        *sorted((citadel_root / "cortex").glob("*.py")),
        *sorted((citadel_root / "mind").glob("*.py")),
        citadel_root / "deliberate.py",
    ]
    for path in checked:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "secdogie_dialogue" not in alias.name, path.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert "secdogie_dialogue" not in node.module, path.name
