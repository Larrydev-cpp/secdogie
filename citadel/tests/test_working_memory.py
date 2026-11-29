"""Unit tests for Module 1: ACT-R Power-Law Working Memory, 152-Byte Exact Cold Memory, and GoalStack."""
from __future__ import annotations

import math

import pytest
from secdogie_citadel.cortex.sememe_vsa import encode_packed
from secdogie_citadel.mind.working_memory import (
    DEFAULT_DECAY,
    MAX_HOT_SLOTS,
    MIN_HOT_SLOTS,
    TRACE_BYTES,
    TRACE_FLAG_EVICTED,
    TRACE_FLAG_MACRO_SKILL,
    ConcreteTrace,
    ConcreteTraceStore,
    EntityDictionary,
    GoalStack,
    WorkingMemory,
    actr_base_activation,
)


def test_actr_power_law_activation_formula_and_spreading():
    clock_t = [1000.0]
    wm = WorkingMemory(
        capacity=5,
        decay=0.4,
        clock=lambda: clock_t[0],
        neighbor_fn=lambda cue: [("auth_service", 0.85)] if "login" in cue.lower() else [],
    )
    ent, evicted = wm.focus("e1", kind="file", label="报表文档", importance=0.5, now=1000.0)
    assert evicted is None
    # Reinforce twice -> use_count == 3 at t=1000.0
    wm.focus("e1", now=1000.0)
    wm.focus("e1", now=1000.0)
    assert ent.use_count == 3

    # Exact ACT-R equation at t = 1010.0 (delta_t = 10.0, d = 0.4)
    expected_base = math.log(3 / (1.0 - 0.4)) - 0.4 * math.log(10.0)
    assert actr_base_activation(3, 10.0, decay=DEFAULT_DECAY) == pytest.approx(expected_base, rel=1e-6)
    total, base, spread = wm.activation(ent, now=1010.0)
    assert base == pytest.approx(expected_base, rel=1e-6)
    assert spread == pytest.approx(0.0)
    assert total == pytest.approx(expected_base + 0.5, rel=1e-6)

    # Power-law decay strictly decreases over time
    a_10, _, _ = wm.activation(ent, now=1010.0)
    a_100, _, _ = wm.activation(ent, now=1100.0)
    a_1000, _, _ = wm.activation(ent, now=2000.0)
    assert a_10 > a_100 > a_1000

    # Spreading activation via Sememe-VSA similarity + CodeGraph neighbor edge
    auth_ent, _ = wm.focus("e2", kind="symbol", label="auth_service", importance=0.0, now=1000.0)
    _, _, sp_sem = wm.activation(ent, now=1010.0, context_cues=[("查看报告文档", 1.0)])
    _, _, sp_graph = wm.activation(auth_ent, now=1010.0, context_cues=[("login handler", 1.2)])
    assert sp_sem > 0.1
    assert sp_graph >= 1.2 * 0.85 - 1e-6


def test_concrete_trace_is_exact_152_bytes_and_enforces_pinned_protection():
    assert TRACE_BYTES == 152
    ed = EntityDictionary()
    e0 = ed.intern("file:/docs/budget.xlsx")
    e1 = ed.intern("file")
    e2 = ed.intern("季度预算表")
    e3 = ed.intern("finance")
    coord = encode_packed("整理季度预算表文件")
    assert len(coord) == 128

    tr = ConcreteTrace(
        vsa_coord=coord,
        entity_ids=(e0, e1, e2, e3),
        verdict_code=7,
        pinned=True,
        flags=TRACE_FLAG_MACRO_SKILL,
        corroboration=0.88,
        use_count=12,
        timestamp=1730000123,
    )
    raw = tr.pack()
    assert len(raw) == 152

    unpacked = ConcreteTrace.unpack(raw)
    assert unpacked.vsa_coord == coord
    assert unpacked.entity_ids == (e0, e1, e2, e3)
    assert unpacked.verdict == "verified"
    assert unpacked.pinned is True
    assert unpacked.is_macro_skill is True
    assert unpacked.corroboration == pytest.approx(0.88, abs=1.0 / 255.0)
    assert unpacked.use_count == 12
    assert unpacked.timestamp == 1730000123
    assert unpacked.decode_entities(ed) == ("file:/docs/budget.xlsx", "file", "季度预算表", "finance")

    # Pinned protection: unforced overwrite must be refused; capacity eviction must skip pinned entries
    store = ConcreteTraceStore(dictionary=ed, capacity=2)
    assert store.put(tr) is True
    assert store.byte_size == 152

    overwrite_attempt = ConcreteTrace(
        vsa_coord=encode_packed("别的东西"),
        entity_ids=(e0, e1, e2, e3),
        verdict_code=1,
        pinned=False,
        corroboration=0.1,
        use_count=1,
        timestamp=1730000200,
    )
    assert store.put(overwrite_attempt, force=False) is False
    assert store.get("file:/docs/budget.xlsx").pinned is True
    assert store.get("file:/docs/budget.xlsx").use_count == 12

    # Add a second (unpinned) record and a third -> unpinned gets evicted, pinned survives
    ok2, _ = store.put_fields(entity_id="temp_1", kind="file", label="临时文件1", pinned=False, timestamp=100)
    ok3, _ = store.put_fields(entity_id="temp_2", kind="file", label="临时文件2", pinned=False, timestamp=200)
    assert ok2 is True and ok3 is True
    assert store.get("file:/docs/budget.xlsx") is not None
    assert store.get("temp_1") is None
    assert store.get("temp_2") is not None

    # Full binary store roundtrip
    blob = store.pack_all()
    restored = ConcreteTraceStore.unpack_all(blob, dictionary=ed)
    assert len(restored) == 2
    assert restored.byte_size == 2 * 152
    assert restored.get("file:/docs/budget.xlsx").pinned is True


def test_working_memory_capacity_bounds_soft_eviction_and_instant_reactivation():
    # Capacity clamps to [4, 7]
    assert WorkingMemory(capacity=2).capacity == MIN_HOT_SLOTS
    assert WorkingMemory(capacity=12).capacity == MAX_HOT_SLOTS

    wm = WorkingMemory(capacity=4)
    # Fill 4 slots with distinct timestamps so e1 is coldest
    wm.focus("e1", kind="file", label="发票报销单", now=10.0)
    wm.focus("e2", kind="file", label="会议日程", now=20.0)
    wm.focus("e3", kind="file", label="音乐歌单", now=30.0)
    wm.focus("e4", kind="file", label="周报文档", now=40.0)
    assert len(wm) == 4

    # Adding 5th entity softly evicts e1 into 152-byte cold memory (NOT deleted!)
    _, evicted = wm.focus("e5", kind="file", label="代码脚本", now=50.0)
    assert evicted is not None and evicted.entity_id == "e1"
    assert len(wm) == 4
    assert wm.get_hot("e1") is None
    cold_e1 = wm.cold_store.get("e1")
    assert cold_e1 is not None
    assert len(cold_e1.pack()) == 152
    assert (cold_e1.flags & TRACE_FLAG_EVICTED) != 0

    # Subsequent semantic/related mention instantaneously reactivates e1 from cold memory!
    ranked = wm.rank(query="帮我查一下那张发票报销单", now=60.0)
    assert wm.get_hot("e1") is not None
    assert wm.reactivation_count >= 1
    e1_ranked = next(r for r in ranked if r.entity.entity_id == "e1")
    assert e1_ranked.reactivated is True
    assert e1_ranked.entity.use_count == 2  # preserved from cold trace + incremented


def test_goal_stack_anchors_root_backfills_clarify_and_handles_cross_turn_references():
    wm = WorkingMemory(capacity=5)
    stack = GoalStack(wm, disambig_margin=0.35)

    # 1. Parent goal stays pinned at bottom of stack
    root = stack.push_goal(
        "整理今年的项目报销资料",
        goal_id="root-1",
        entities=[
            ("doc-a", "file", "Q3报销单.xlsx"),
            ("doc-b", "file", "差旅发票汇总.pdf"),
        ],
        now=100.0,
    )
    assert stack.root is root and root.is_root is True

    # 2. Clarification click arrives as clarify_answer -> backfills parent slot, NEVER overwrites title!
    stack.request_clarify("clear", slot="target_folder", now=101.0)
    assert root.status == "waiting_clarify"
    res_c = stack.process_turn(
        "财务归档目录",
        event_type="clarify_answer",
        qid="clear",
        slot="target_folder",
        now=102.0,
    )
    assert res_c.status == "clarified"
    assert stack.root is root
    assert stack.root.title == "整理今年的项目报销资料"  # root title preserved intact!
    assert stack.root.slots["target_folder"] == "财务归档目录"
    assert stack.root.status == "active"
    assert len(stack.frames) == 1  # did not overwrite or spawn spurious root

    # 3. Top-2 activation close -> asks ONLY one brief confirmation sentence
    wm_close = WorkingMemory(capacity=5)
    stack_close = GoalStack(wm_close, disambig_margin=0.35)
    stack_close.push_goal("打开刚才的文件", now=200.0)
    wm_close.focus("f1", kind="file", label="季度报告.docx", now=200.0)
    wm_close.focus("f2", kind="file", label="年度总结.docx", now=200.1)
    ambig = stack_close.process_turn("打开刚才那个", kind="file", now=205.0)
    assert ambig.status == "ambiguous"
    assert len(ambig.alternatives) == 2
    assert "季度报告.docx" in ambig.confirm_prompt and "年度总结.docx" in ambig.confirm_prompt
    assert ambig.confirm_prompt.count("？") == 1  # single short confirmation sentence

    # 4. Clear winner -> "刚才那个 / 它" binds highest-activation entity; "换一个" switches candidate
    wm_clear = WorkingMemory(capacity=5)
    stack_clear = GoalStack(wm_clear, disambig_margin=0.35)
    stack_clear.push_goal("处理文档", now=300.0)
    wm_clear.focus("old", kind="file", label="旧草案.md", now=100.0)
    wm_clear.focus("hot", kind="file", label="正式合同.pdf", importance=1.2, now=300.0)
    wm_clear.focus("hot", now=301.0)
    wm_clear.focus("hot", now=302.0)

    resolved = stack_clear.process_turn("把刚才那个发我看看", kind="file", now=305.0)
    assert resolved.status == "resolved"
    assert resolved.entity is not None and resolved.entity.entity_id == "hot"
    assert stack_clear.active.slots["target"] == "正式合同.pdf"

    switched = stack_clear.process_turn("换一个", kind="file", now=306.0)
    assert switched.status == "switched"
    assert switched.entity is not None and switched.entity.entity_id == "old"
    assert stack_clear.active.slots["target"] == "旧草案.md"

    # 5. "先别管它" parks active GoalFrame and preserves recoverability anytime
    sub = stack_clear.push_goal("顺便查下差旅报销标准", goal_id="sub-2", now=310.0)
    assert stack_clear.active is sub
    parked = stack_clear.process_turn("先别管它", now=312.0)
    assert parked.status == "parked"
    assert sub.status == "parked"
    assert stack_clear.active is stack_clear.root  # parent root still safely at stack bottom!
    assert len(stack_clear.parked_frames()) == 1

    # Resume parked goal later
    resumed = stack_clear.process_turn("恢复刚才的差旅报销标准", now=350.0)
    assert resumed.status == "resumed"
    assert resumed.frame is sub
    assert sub.status == "active"
    assert stack_clear.active is sub
