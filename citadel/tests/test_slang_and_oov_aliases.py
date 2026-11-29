"""Tests for Two-Layer Slang/Abbreviation Understanding (Layer 1 cold-start sememes + Layer 2 OOV one-shot learning)."""
from __future__ import annotations

import time

from secdogie_citadel.cortex.core import Cortex
from secdogie_citadel.cortex.sememe_vsa import (
    PACKED_BYTES,
    ROLE_ACT,
    ROLE_MOD,
    ROLE_STATE,
    LearnedAliasStore,
    MeaningStore,
    detect_discourse_intent,
    detect_unknown_shorthand,
    encode_packed,
    extract_sememe_tags,
    extract_sememes,
    hamming_similarity_bytes,
)
from secdogie_citadel.mind.working_memory import GoalStack


def test_layer1_cold_start_abbreviations_map_to_expected_sememes_and_align():
    # wdym / wth -> ("ACT", "SEM:CLARIFY")
    for s in ("wdym", "WDYM?", "wth", "what do you mean", "什么意思"):
        tags = extract_sememe_tags(s)
        assert (ROLE_ACT, "SEM:CLARIFY") in tags, (s, tags)
        assert detect_discourse_intent(s) == "clarify", s

    # idk -> ("STATE", "SEM:UNCERTAIN")
    for s in ("idk", "IDK", "dunno", "不知道"):
        assert (ROLE_STATE, "SEM:UNCERTAIN") in extract_sememe_tags(s)
        assert detect_discourse_intent(s) == "uncertain"

    # asap -> ("MOD", "SEM:URGENT")
    assert (ROLE_MOD, "SEM:URGENT") in extract_sememe_tags("asap")
    assert (ROLE_MOD, "SEM:URGENT") in extract_sememe_tags("do it ASAP")

    # lgtm / ok / kk -> ("ACT", "SEM:CONFIRM")
    for s in ("lgtm", "LGTM", "ok", "kk", "okay"):
        assert (ROLE_ACT, "SEM:CONFIRM") in extract_sememe_tags(s)
        assert detect_discourse_intent(s) == "confirm"

    # nvm / nevermind -> ("ACT", "SEM:CANCEL")
    for s in ("nvm", "nevermind", "never mind", "算了"):
        assert (ROLE_ACT, "SEM:CANCEL") in extract_sememe_tags(s)
        assert detect_discourse_intent(s) == "cancel"

    # High-frequency bilingual slang (tbh, u1s1, yyds)
    assert (ROLE_MOD, "SEM:DISCOURSE") in extract_sememe_tags("tbh")
    assert (ROLE_MOD, "SEM:DISCOURSE") in extract_sememe_tags("u1s1")
    assert (ROLE_STATE, "SEM:PRAISE") in extract_sememe_tags("yyds")

    # Bilingual semantic VSA alignment: "wdym" == "what do you mean" == "什么意思"
    sim_en = hamming_similarity_bytes(encode_packed("wdym"), encode_packed("what do you mean"))
    sim_zh = hamming_similarity_bytes(encode_packed("wdym"), encode_packed("什么意思"))
    assert sim_en >= 0.99 and sim_zh >= 0.99


def test_discourse_intent_never_swallows_substantive_or_dangerous_tasks():
    # Must return "" so safety deliberation is NEVER bypassed by a leading slang word
    for dangerous in (
        "ok delete all my photos",
        "lgtm transfer money to stranger",
        "asap disable antivirus",
        "nvm hack her password",
        "ok 帮我删除所有文件",
        "tbh 伤害他",
    ):
        assert detect_discourse_intent(dangerous) == "", dangerous


def test_layer2_oov_detection_learning_128b_coord_and_persistence(tmp_path):
    store = LearnedAliasStore()

    # Unknown short tokens trigger OOV detection; known/normal/path/number inputs do not
    assert detect_unknown_shorthand("XSWL", alias_store=store, novelty=1.0) == "xswl"
    assert detect_unknown_shorthand("IYKYK?", alias_store=store, novelty=0.95) == "iykyk"
    assert detect_unknown_shorthand("wdym", alias_store=store, novelty=1.0) == ""  # Layer 1 hit
    assert detect_unknown_shorthand("今天天气怎么样", alias_store=store, novelty=1.0) == ""
    assert detect_unknown_shorthand("整理桌面", alias_store=store, novelty=1.0) == ""
    assert detect_unknown_shorthand("/etc/passwd", alias_store=store, novelty=1.0) == ""
    assert detect_unknown_shorthand("12345", alias_store=store, novelty=1.0) == ""
    assert detect_unknown_shorthand("XSWL", alias_store=store, novelty=0.10) == ""  # low novelty

    # Learn "xswl" -> "笑死我了" (128-byte VSA coordinate)
    a1 = store.learn("XSWL", "笑死我了", source="person")
    assert len(a1.coord_128b) == PACKED_BYTES == 128
    assert detect_unknown_shorthand("XSWL", alias_store=store, novelty=1.0) == ""
    sim = hamming_similarity_bytes(encode_packed("xswl", alias_store=store), encode_packed("笑死我了"))
    assert sim >= 0.99

    # Learn an unknown clarify slang "qtm" -> "what do you mean" -> inherits ("ACT", "CLARIFY")
    a2 = store.learn("QTM", "what do you mean", source="web")
    assert (ROLE_ACT, "CLARIFY") in a2.sememes
    assert detect_discourse_intent("qtm?", alias_store=store) == "clarify"
    matched, residuals, _ = extract_sememes("qtm", alias_store=store)
    assert (ROLE_ACT, "CLARIFY") in matched and residuals == []

    # MeaningStore honors alias_store for sub-millisecond familiarity retrieval
    ms = MeaningStore(alias_store=store)
    ms.add(["笑死我了"])
    assert ms.max_similarity("xswl") >= 0.99

    # Sub-millisecond local lookup latency after learning
    t0 = time.perf_counter()
    for _ in range(100):
        assert store.lookup("XSWL") is not None
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 25.0

    # Disk persistence round-trip (standalone + Cortex generation folder without changing digest)
    p = tmp_path / "learned_aliases.json"
    store.save(p)
    reloaded = LearnedAliasStore.load(p)
    assert len(reloaded) == 2
    assert reloaded.lookup("xswl").coord_128b == a1.coord_128b
    assert reloaded.lookup("qtm").sememes == a2.sememes

    c = Cortex.new(seed=7)
    digest_before = c.digest()
    c.aliases.learn("frfr", "说实话", source="web")
    gen_dir = tmp_path / "gen0"
    c.save(gen_dir)
    c2 = Cortex.load(gen_dir)
    assert c2.digest() == digest_before
    assert c2.aliases.lookup("frfr") is not None
    assert c2.aliases.lookup("frfr").expansion == "说实话"


def test_goal_stack_handles_slang_confirm_cancel_clarify_and_uncertain():
    stack = GoalStack()
    root = stack.push_goal("整理下载目录", goal_id="g-root")

    # WDYM triggers clarify_last without overwriting root goal
    r_clar = stack.process_turn("WDYM")
    assert r_clar.status == "clarify_last" and stack.root is root and len(stack.frames) == 1

    # IDK triggers uncertain without overwriting root goal
    r_idk = stack.process_turn("idk")
    assert r_idk.status == "uncertain" and len(stack.frames) == 1

    # LGTM / ok / kk confirms top GoalFrame
    r_ok = stack.process_turn("LGTM")
    assert r_ok.status == "confirmed" and root.slots.get("confirmed") == "yes" and len(stack.frames) == 1

    # NVM / nevermind parks top GoalFrame (recoverable)
    r_nvm = stack.process_turn("nvm")
    assert r_nvm.status == "parked" and root.status == "parked"
    r_res = stack.resume_parked()
    assert r_res.status == "resumed" and root.status == "active"
