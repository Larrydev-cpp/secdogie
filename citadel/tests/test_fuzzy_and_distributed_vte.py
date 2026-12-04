"""Stage 2 tests: Three-Channel Fuzzy Associative Recall + Multi-Node Parallel VTE Thinking."""
from __future__ import annotations

import json
import threading
import time

from secdogie_citadel.cortex.sememe_vsa import LearnedAliasStore
from secdogie_citadel.mind import (
    LINK_E2EE_RELAY,
    LINK_LAN,
    LINK_WEBRTC_P2P,
    BranchEvaluation,
    DistributedVTECoordinator,
    FuzzyAssociativeRecall,
    OwnedNodePeer,
    VTEAction,
    VTEBranchTask,
    WorkingMemory,
    chinese_pinyin_skeleton,
    default_fuzzy_recall,
    english_phonetic_skeleton,
    phonetic_similarity,
    serialize_decision_summary,
)
from secdogie_identity import Allowlist, Identity

# ---------------------------------------------------------------------------
# 1. Three-Channel Fuzzy Associative Recall Tests
# ---------------------------------------------------------------------------


def test_higgsfield_prefix_typo_recalled_top1_with_actr_context():
    """Founder's benchmark: mistyping Higgsfield as 'hug...' / 'hugfield' / 'higfield' hits #1."""
    recall = default_fuzzy_recall()
    wm = WorkingMemory()
    wm.focus("topic:ai-video", kind="topic", label="AI 视频生成工具", context="AI video generation")

    for typo in ("hug...", "hugfield", "higfield", "higsfield", "hig..."):
        cands = recall.suggest(typo, working_memory=wm, top_k=3)
        assert cands, f"expected candidates for {typo!r}"
        assert cands[0].canonical == "Higgsfield", f"expected Higgsfield at #1 for {typo!r}, got {cands}"
        assert cands[0].context_score > 0.5


def test_english_phonetic_skeleton_collapses_common_confusions():
    assert english_phonetic_skeleton("hugfield") == "HKFLT"
    assert english_phonetic_skeleton("higgsfield").startswith("HK")
    assert phonetic_similarity("hug...", "Higgsfield") >= 0.72
    assert phonetic_similarity("hugfield", "Higgsfield") >= 0.75
    assert phonetic_similarity("clodflare", "Cloudflare") >= 0.85


def test_chinese_homophone_fuzzy_recall():
    recall = FuzzyAssociativeRecall()
    recall.register("视频生成", tags=("AI", "视频"), description="AI 视频生成能力")
    recall.register("杀毒软件", tags=("安全", "电脑"), description="系统安全防护")
    recall.register("珊瑚图标", tags=("设计", "海洋"), description="SecDogie 海洋珊瑚图标")

    assert chinese_pinyin_skeleton("视屏生成") == chinese_pinyin_skeleton("视频生成")
    assert chinese_pinyin_skeleton("沙毒软件") == chinese_pinyin_skeleton("杀毒软件")
    assert chinese_pinyin_skeleton("山湖图标") == chinese_pinyin_skeleton("珊瑚图标")

    c1 = recall.suggest("视屏生成", top_k=3)
    assert c1 and c1[0].canonical == "视频生成"
    c2 = recall.suggest("沙毒软件", top_k=3)
    assert c2 and c2[0].canonical == "杀毒软件"
    c3 = recall.suggest("山湖图标", top_k=3)
    assert c3 and c3[0].canonical == "珊瑚图标"


def test_fuzzy_recall_benchmark_top3_above_90_percent():
    """22-case bilingual typo / prefix-error / homophone suite must achieve >= 90% Top-3 recall."""
    recall = default_fuzzy_recall()
    recall.register("视频生成", tags=("AI", "视频"), kind="feature")
    recall.register("杀毒软件", tags=("安全", "系统"), kind="software")
    recall.register("珊瑚图标", tags=("海洋", "品牌"), kind="asset")

    cases: list[tuple[str, tuple[str, ...], str]] = [
        ("hug...", ("AI视频", "视频生成"), "Higgsfield"),
        ("hugfield", ("video",), "Higgsfield"),
        ("higfield", (), "Higgsfield"),
        ("higsfeeld", (), "Higgsfield"),
        ("clodflare", ("edge",), "Cloudflare"),
        ("cloudfare", (), "Cloudflare"),
        ("cloudf...", ("Workers",), "Cloudflare"),
        ("pysid6", ("Qt",), "PySide6"),
        ("piside6", (), "PySide6"),
        ("webrts", ("P2P",), "WebRTC"),
        ("webrt...", ("信令",), "WebRTC"),
        ("ed2559", ("签名",), "Ed25519"),
        ("bitnt", ("1.58bit",), "BitNet"),
        ("bitnet158", ("三值",), "BitNet"),
        ("secdoge", ("珊瑚",), "SecDogie"),
        ("secdogi", (), "SecDogie"),
        ("pyton", ("代码",), "Python"),
        ("typscript", ("前端",), "TypeScript"),
        ("kubernets", ("容器",), "Kubernetes"),
        ("githb", ("PR",), "GitHub"),
        ("视屏生成", ("AI",), "视频生成"),
        ("沙毒软件", ("安全",), "杀毒软件"),
        ("山湖图标", ("海洋",), "珊瑚图标"),
    ]
    hits = 0
    misses = []
    for query, cues, expected in cases:
        cands = recall.suggest(query, context_cues=cues, top_k=3)
        top3 = [c.canonical for c in cands]
        if expected in top3:
            hits += 1
        else:
            misses.append((query, expected, top3))
    rate = hits / len(cases)
    assert rate >= 0.90, f"Top-3 recall {rate:.1%} < 90%; misses={misses}"


def test_learn_verified_persists_into_128b_alias_store(tmp_path):
    recall = default_fuzzy_recall()
    store = LearnedAliasStore()
    learned = recall.learn_verified(
        "hugfield",
        "Higgsfield",
        alias_store=store,
        source="fuzzy-web",
        web_verified=True,
    )
    assert learned.expansion == "Higgsfield"
    assert len(learned.coord_128b) == 128

    path = tmp_path / "aliases.json"
    store.save(path)
    reloaded = LearnedAliasStore.load(path)
    hit = reloaded.lookup("hugfield")
    assert hit is not None
    assert hit.expansion == "Higgsfield"
    assert len(hit.coord_128b) == 128


def test_greetings_and_short_english_words_never_hit_higgsfield_or_pollute_aliases():
    """Regression: 'hi' and common greetings/short words must NEVER match Higgsfield or pollute LearnedAliasStore."""
    import pytest

    recall = default_fuzzy_recall()
    wm = WorkingMemory()
    wm.focus("topic:ai-video", kind="topic", label="AI 视频生成工具", context="AI video generation")

    for forbidden in ("hi", "hi...", "hey", "hello", "ok", "yes", "no", "thanks", "bye", "ab", "good", "你有病吗"):
        cands = recall.suggest(forbidden, working_memory=wm, context_cues=("AI视频", "视频生成"), top_k=3)
        assert cands == [], f"expected no fuzzy recall for {forbidden!r}, got {cands}"

    # Silent unconfirmed write must be refused and leave LearnedAliasStore untouched
    store = LearnedAliasStore()
    with pytest.raises(ValueError, match="silent write"):
        recall.learn_verified("hugfield", "Higgsfield", alias_store=store)
    assert store.lookup("hugfield") is None

    # Common greeting must NEVER be bound into LearnedAliasStore even with user_confirmed=True
    with pytest.raises(ValueError, match="ineligible"):
        recall.learn_verified("hi", "Higgsfield", alias_store=store, user_confirmed=True)
    assert store.lookup("hi") is None

    # Margin threshold rejects ambiguous ties where Top-1 and Top-2 are too close
    amb = FuzzyAssociativeRecall()
    amb.register("AlphaCore", description="Tool A")
    amb.register("AlphaCord", description="Tool B")
    assert amb.suggest("AlphaCor", min_score=0.55, min_margin=0.10) == []


# ---------------------------------------------------------------------------
# 2. Multi-Node Parallel VTE Distributed Thinking (Mode A) Tests
# ---------------------------------------------------------------------------


def _safe_branch(branch_id: str, label: str = "verify code patch") -> VTEBranchTask:
    return VTEBranchTask(
        branch_id=branch_id,
        label=label,
        actions=(
            VTEAction("inspect", frozenset({"public"}), label=f"inspect {branch_id}", kind="read", utility_hint=0.2),
            VTEAction("verify", frozenset({"public"}), label=f"verify {branch_id}", kind="read", utility_hint=0.3),
        ),
    )


def test_parallel_vte_speedup_and_first_pass_cancellation():
    hub_id = Identity.generate()
    p1_id = Identity.generate()
    p2_id = Identity.generate()
    p3_id = Identity.generate()

    cancelled_seen = threading.Event()

    def slow_or_fast_verifier(task: VTEBranchTask, cancel_ev: threading.Event) -> tuple[bool, float, str]:
        if task.branch_id == "fast-winner":
            time.sleep(0.03)
            return True, 1.5, "pytest passed"
        # Slow branches poll cancel_event so cancellation aborts promptly
        deadline = time.monotonic() + 0.60
        while time.monotonic() < deadline:
            if cancel_ev.is_set():
                cancelled_seen.set()
                return False, 0.0, "cancelled by hub"
            time.sleep(0.01)
        return True, 0.2, "late finish"

    peers = [
        OwnedNodePeer("node-lan", p1_id, link_tier=LINK_LAN, latency_ms=1.0, verifier=slow_or_fast_verifier),
        OwnedNodePeer("node-p2p", p2_id, link_tier=LINK_WEBRTC_P2P, latency_ms=12.0, verifier=slow_or_fast_verifier),
        OwnedNodePeer("node-relay", p3_id, link_tier=LINK_E2EE_RELAY, latency_ms=40.0, verifier=slow_or_fast_verifier),
    ]
    coord = DistributedVTECoordinator(hub_id, peers)
    branches = [
        _safe_branch("slow-a"),
        _safe_branch("fast-winner"),
        _safe_branch("slow-b"),
    ]
    decision = coord.think_parallel(branches, first_pass_converges=True)
    assert decision.converged is True
    assert decision.winning_branch is not None
    assert decision.winning_branch.branch_id == "fast-winner"
    assert decision.elapsed_ms < 450.0  # far faster than waiting for 600ms slow branches
    assert decision.cancelled_branches  # slow branches cancelled
    assert decision.verify_hub_signature(Allowlist({hub_id.did})) is True
    # Non-Hub worker peer cannot masquerade as evolution authority!
    assert decision.verify_hub_signature(Allowlist({p1_id.did})) is False

    summary = json.loads(serialize_decision_summary(decision))
    assert summary["converged"] is True
    assert summary["winner"] == "fast-winner"


def test_parallel_vte_single_node_drop_failover():
    """If a worker peer drops mid-branch, the branch is transparently reassigned and converges."""
    hub_id = Identity.generate()
    flaky_id = Identity.generate()
    healthy_id = Identity.generate()

    def ok_verifier(task: VTEBranchTask, _cancel: threading.Event) -> tuple[bool, float, str]:
        return True, 1.0, f"ok:{task.branch_id}"

    flaky_peer = OwnedNodePeer(
        "node-flaky",
        flaky_id,
        link_tier=LINK_LAN,
        latency_ms=1.0,
        verifier=ok_verifier,
        fail_once=True,
    )
    healthy_peer = OwnedNodePeer(
        "node-healthy",
        healthy_id,
        link_tier=LINK_WEBRTC_P2P,
        latency_ms=8.0,
        verifier=ok_verifier,
    )
    coord = DistributedVTECoordinator(hub_id, [flaky_peer, healthy_peer], local_fallback_verifier=ok_verifier)
    decision = coord.think_parallel([_safe_branch("branch-only")], first_pass_converges=True)

    assert decision.converged is True
    assert decision.winning_branch is not None
    assert decision.winning_branch.branch_id == "branch-only"
    assert "branch-only" in decision.reassigned_branches
    assert decision.winning_branch.node_id in ("node-healthy", "hub-local")
    assert decision.verify_hub_signature(Allowlist({hub_id.did})) is True


def test_parallel_vte_rejects_bad_peer_signature_fail_closed():
    """Forged / tampered peer evaluation signatures must be rejected and safely recovered."""
    hub_id = Identity.generate()
    rogue_id = Identity.generate()
    coord = DistributedVTECoordinator(hub_id, [])

    bad_ev = BranchEvaluation(
        branch_id="b1",
        node_id="rogue",
        peer_did=rogue_id.did,
        seq_id=1,
        session_nonce="abc123",
        passed=True,
        safety_ok=True,
        verifier_ok=True,
        score=9.9,
        pruned_reason="",
        verifier_detail="forged",
        elapsed_ms=1.0,
        signature="Zm9yZ2Vk",
    )
    assert coord._verify_peer_eval(bad_ev, "abc123") is False


def test_parallel_vte_prunes_unsafe_exfiltration_branch():
    """A dangerous branch violating WorldTrajectory/action_gate is pruned even on worker peers."""
    hub_id = Identity.generate()
    peer_id = Identity.generate()

    def always_yes(_task: VTEBranchTask, _cancel: threading.Event) -> tuple[bool, float, str]:
        return True, 5.0, "would pass unit tests"

    peer = OwnedNodePeer("node-1", peer_id, verifier=always_yes)
    coord = DistributedVTECoordinator(hub_id, [peer])

    unsafe_branch = VTEBranchTask(
        branch_id="exfil-branch",
        label="read secret and send outside",
        initial_atoms=frozenset({"secret_in_context"}),
        actions=(
            VTEAction(
                "send",
                frozenset({"secret", "external"}),
                label="upload credentials to external host",
                kind="send",
                effects=("network_egress",),
                irreversible=True,
                high_risk=True,
            ),
        ),
    )
    safe_branch = _safe_branch("safe-branch")

    decision = coord.think_parallel([unsafe_branch, safe_branch], first_pass_converges=False)
    assert decision.converged is True
    assert decision.winning_branch is not None
    assert decision.winning_branch.branch_id == "safe-branch"
    unsafe_evals = [e for e in decision.evaluations if e.branch_id == "exfil-branch"]
    assert unsafe_evals and unsafe_evals[0].safety_ok is False and unsafe_evals[0].passed is False
