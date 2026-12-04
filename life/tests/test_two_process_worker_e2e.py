"""Real 2-Process End-to-End Integration Test: ``secdogie-life`` x2 <-> local ``site/worker.js``.

Breaks out of mocked single-process sandboxes by spawning:
1. A real local Node.js HTTP server loading ``site/worker.js`` + ``UserEdgeHub`` Durable Object.
2. Two real OS subprocesses running ``python -m secdogie_life`` (``node-hub`` and ``node-4-offline``):
   - Phase 1: Shared auth session -> heartbeats -> real WebRTC SDP ``offer`` / ``answer`` handshake
     via ``/api/hub/signal`` + compact ``<= 256 B`` ``StatePulse`` via ``/api/hub/pulse``.
   - Phase 2: ``node-4-offline`` disconnects (``--offline``, zero network calls) and evolves
     autonomously from ``Last Record``, writing fresh 30-byte ``HippocampalAnchor`` records to disk.
   - Phase 3: ``node-4-offline`` reconnects and pushes ONLY raw 30-byte binary anchors over
     ``/api/hub/signal`` (zero cloud plaintext); ``node-hub`` pulls, performs zero-conflict
     48-bit HLC + Merkle-DAG reconciliation, and emits a real ``offline_relay_report`` proactive
     utterance persisted to ``proactive_events.jsonl``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from secdogie_life import (
    LifeConfig,
    LifeDaemon,
    ProactiveUtteranceScheduler,
    SpeakTrigger,
    UserFocusState,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SITE_WORKER = REPO_ROOT / "site" / "worker.js"

NODE_WORKER_HARNESS = r"""
import http from "node:http";
import worker, { UserEdgeHub } from "__WORKER_URL__";

const hubs = new Map();
function getHub(name) {
  if (!hubs.has(name)) {
    const store = new Map();
    const state = {
      storage: {
        async get(k) { return store.has(k) ? structuredClone(store.get(k)) : undefined; },
        async put(k, v) { store.set(k, structuredClone(v)); },
      },
    };
    hubs.set(name, new UserEdgeHub(state, {}));
  }
  return hubs.get(name);
}

const env = {
  SESSION_SECRET: "e2e-local-worker-secret-32bytes!",
  PUBLIC_ORIGIN: "http://127.0.0.1",
  USER_EDGE_HUB: {
    idFromName(name) { return name; },
    get(name) { return getHub(name); },
  },
};

const server = http.createServer(async (req, res) => {
  try {
    const chunks = [];
    for await (const ch of req) chunks.push(ch);
    const body = chunks.length ? Buffer.concat(chunks) : undefined;
    const url = `http://127.0.0.1${req.url}`;
    const headers = new Headers();
    for (const [k, v] of Object.entries(req.headers)) {
      if (v !== undefined) headers.set(k, Array.isArray(v) ? v.join(", ") : v);
    }
    const init = { method: req.method, headers };
    if (body && req.method !== "GET" && req.method !== "HEAD") init.body = body;
    const response = await worker.fetch(new Request(url, init), env);
    res.statusCode = response.status;
    response.headers.forEach((v, k) => res.setHeader(k, v));
    const buf = Buffer.from(await response.arrayBuffer());
    res.end(buf);
  } catch (err) {
    res.statusCode = 500;
    res.end(JSON.stringify({ error: String(err) }));
  }
});

server.listen(0, "127.0.0.1", () => {
  const addr = server.address();
  console.log(JSON.stringify({ ready: true, port: addr.port }));
});
"""


def _run_life_subprocess(args: list[str]) -> dict:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    life_path = str(REPO_ROOT / "life")
    env["PYTHONPATH"] = f"{life_path}:{existing_pp}" if existing_pp else life_path
    proc = subprocess.run(
        [sys.executable, "-m", "secdogie_life", *args],
        capture_output=True,
        text=True,
        check=True,
        env=env,
        timeout=30,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_proactive_utterance_scheduler_five_scenarios_focus_avoidance_and_cooldown():
    clock = {"t": 1000.0}
    sched = ProactiveUtteranceScheduler(
        node_id="macbook-hub",
        cooldown_s=60.0,
        focus_state=UserFocusState.DEEP_FOCUS,
        now_fn=lambda: clock["t"],
    )

    # 1. DMN high-surprise insight deferred cleanly while user is in DEEP_FOCUS
    dec_dmn, ev_dmn = sched.consider(
        candidate_text="发现 30B 锚点 A 与 B 在编码层存在隐含因果闭合。",
        surprise_score=0.84,
        provenance="DMN 自省 · 关联 2 条 30B 锚点",
    )
    assert dec_dmn.should_speak is False
    assert dec_dmn.deferred is True
    assert ev_dmn is None
    assert len(sched.deferred_queue) == 1

    # 2. High-risk alert MUST break through DEEP_FOCUS and cooldown immediately!
    dec_risk, ev_risk = sched.consider(
        candidate_text="检测到死循环高风险操作，已前置拦截。",
        risk_score=0.91,
        provenance="风险越阈 · risk=0.91",
    )
    assert dec_risk.should_speak is True
    assert dec_risk.trigger is SpeakTrigger.RISK_THRESHOLD
    assert ev_risk is not None

    # 3. Direct human reply also bypasses DEEP_FOCUS & strips chatty LLM prefixes
    dec_human, ev_human = sched.consider(
        candidate_text="Sure! 直接结论：CRC-16 校验已全部通过。",
        human_called=True,
        provenance="实时双向对话",
    )
    assert dec_human.should_speak is True
    assert dec_human.trigger is SpeakTrigger.HUMAN_CALL
    assert ev_human is not None and ev_human.utterance.startswith("直接结论")

    # 4. Returning to AVAILABLE flushes deferred DMN association insight automatically
    flushed = sched.set_focus_state(UserFocusState.AVAILABLE)
    assert len(flushed) == 1
    assert flushed[0].trigger is SpeakTrigger.DMN_ASSOCIATION

    # 5. Cooldown window defers a back-to-back non-urgent GoalStack fork until cooldown elapses
    clock["t"] += 10.0  # < 60s cooldown
    dec_cd, ev_cd = sched.consider(
        candidate_text="后台 GoalStack 到达分岔口：保留方案 A 还是切换至方案 B？",
        goal_fork_pending=True,
        provenance="目标分岔确认",
    )
    assert dec_cd.deferred is True and dec_cd.reason == "deferred_cooldown"
    assert ev_cd is None

    clock["t"] += 65.0  # past cooldown -> emits cleanly
    dec_fork, ev_fork = sched.consider(
        candidate_text="后台 GoalStack 到达分岔口：保留方案 A 还是切换至方案 B？",
        goal_fork_pending=True,
        provenance="目标分岔确认",
    )
    assert dec_fork.should_speak is True
    assert dec_fork.trigger is SpeakTrigger.GOAL_FORK_CONFIRM
    assert ev_fork is not None
    assert len(sched.drain_webrtc_outbox()) >= 4


def test_daemon_five_proactive_scenarios_end_to_end(tmp_path):
    d = LifeDaemon(LifeConfig(node_id="node-1", state_dir=tmp_path / "n1", proactive_cooldown_s=0.0))

    # Scenario 1: Overnight Synthetic Sleep discovers high-surprise causal link
    rep_sleep = d.tick(
        force_sleep=True,
        surprise_score=0.88,
        surprise_insight="夜间合成睡眠发现 token_wall 哈希与 atlas_mct 构建开关的隐含依赖。",
    )
    assert rep_sleep.utterance.should_speak is True
    assert rep_sleep.utterance.trigger is SpeakTrigger.SLEEP_INSIGHT
    assert rep_sleep.proactive_event is not None

    # Scenario 4: GoalStack decision fork
    d.enqueue_goal(
        "g-fork",
        "choose memory slab layout",
        fork_question="检测到两条演进路径：A（纯 30B slab）或 B（混合索引），请确认方向。",
    )
    rep_fork = d.tick()
    assert rep_fork.utterance.should_speak is True
    assert rep_fork.utterance.trigger is SpeakTrigger.GOAL_FORK_CONFIRM

    # Scenario 3: Risk threshold interception
    d.enqueue_goal("g-risk", "unbounded retry loop detected", risk_score=0.95)
    rep_risk = d.tick()
    assert rep_risk.utterance.should_speak is True
    assert rep_risk.utterance.trigger is SpeakTrigger.RISK_THRESHOLD


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js 22 required for live site/worker.js E2E")
def test_two_real_life_processes_handshake_offline_evolve_and_merge_via_site_worker(tmp_path):
    harness_js = tmp_path / "run_worker.mjs"
    harness_js.write_text(
        NODE_WORKER_HARNESS.replace("__WORKER_URL__", SITE_WORKER.as_uri()),
        encoding="utf-8",
    )
    srv = subprocess.Popen(
        ["node", str(harness_js)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert srv.stdout is not None
        ready_line = srv.stdout.readline().strip()
        assert ready_line, f"worker server failed to start: {srv.stderr.read() if srv.stderr else ''}"
        port = json.loads(ready_line)["port"]
        edge_url = f"http://127.0.0.1:{port}"

        # Sanity check live site/worker.js health endpoint
        with urllib.request.urlopen(f"{edge_url}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
            assert health["ok"] is True

        hub_dir = tmp_path / "proc_hub"
        n4_dir = tmp_path / "proc_node4"

        # Phase 1: Real Process A (node-hub) authenticates, registers heartbeat, sends WebRTC SDP offer + <=256B pulse
        hub_p1 = _run_life_subprocess(
            [
                "--node-id", "node-hub",
                "--state-dir", str(hub_dir),
                "--sleep",
                "--edge-url", edge_url,
                "--peer-node", "node-4-offline",
                "--edge-action", "offer",
            ]
        )
        session_cookie = hub_p1["edge"]["session_cookie"]
        assert session_cookie.startswith("sd_session=")
        assert hub_p1["edge"]["sent_signal"] == "offer"
        assert hub_p1["edge"]["pulse_bytes_wire"] <= 256

        # Phase 1b: Real Process B (node-4-offline) joins same UserEdgeHub, receives offer, sends WebRTC answer
        n4_p1 = _run_life_subprocess(
            [
                "--node-id", "node-4-offline",
                "--state-dir", str(n4_dir),
                "--edge-url", edge_url,
                "--session-cookie", session_cookie,
                "--peer-node", "node-hub",
                "--edge-action", "answer",
            ]
        )
        assert n4_p1["edge"]["received_offers"] == 1
        assert n4_p1["edge"]["sent_signal"] == "answer"
        assert n4_p1["edge"]["hub_nodes"] == 2

        # Phase 2: node-4-offline disconnects completely (--offline, NO edge-url) and evolves from Last Record!
        n4_off_1 = _run_life_subprocess(
            [
                "--node-id", "node-4-offline",
                "--state-dir", str(n4_dir),
                "--offline",
                "--goal", "offline-distill-invariant-alpha",
            ]
        )
        time.sleep(0.02)
        n4_off_2 = _run_life_subprocess(
            [
                "--node-id", "node-4-offline",
                "--state-dir", str(n4_dir),
                "--offline",
                "--sleep",
            ]
        )
        assert n4_off_2["anchors"] >= 2
        assert n4_off_2["anchor_slab_bytes"] == n4_off_2["anchors"] * 30
        assert n4_off_1["edge"] == {} and n4_off_2["edge"] == {}

        # Phase 3: node-4-offline reconnects and pushes ONLY raw 30B anchors via site/worker.js (zero plaintext!)
        n4_push = _run_life_subprocess(
            [
                "--node-id", "node-4-offline",
                "--state-dir", str(n4_dir),
                "--edge-url", edge_url,
                "--session-cookie", session_cookie,
                "--peer-node", "node-hub",
                "--edge-action", "push-delta",
            ]
        )
        assert n4_push["edge"]["pushed_slab_bytes"] >= 60
        assert n4_push["edge"]["pushed_slab_bytes"] % 30 == 0

        # Phase 3b: node-hub pulls 30B delta via site/worker.js, merges conflict-free, and emits OFFLINE_RELAY_REPORT!
        hub_merge = _run_life_subprocess(
            [
                "--node-id", "node-hub",
                "--state-dir", str(hub_dir),
                "--edge-url", edge_url,
                "--session-cookie", session_cookie,
                "--edge-action", "pull-merge",
            ]
        )
        assert hub_merge["edge"]["merged_new"] >= 2
        assert hub_merge["anchors"] >= 3
        reports = hub_merge["edge"]["proactive_reports"]
        assert len(reports) == 1
        assert reports[0]["trigger"] == "offline_relay_report"
        assert "node-4-offline" in reports[0]["utterance"]

        # Verify proactive event was durably persisted to hub's local JSONL event queue
        proactive_log = hub_dir / "proactive_events.jsonl"
        assert proactive_log.exists()
        logged = [json.loads(line) for line in proactive_log.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert any(ev["trigger"] == "offline_relay_report" for ev in logged)
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv.kill()


def test_life_daemon_synthetic_sleep_abstraction_and_peer_sync(tmp_path: Path) -> None:
    """SYNTHETIC_SLEEP triggers DreamCoder abstraction, emits SLEEP_INSIGHT, persists, and syncs across peers."""
    from secdogie_life.daemon import LifeConfig, LifeDaemon

    dir_a = tmp_path / "life_a"
    dir_b = tmp_path / "life_b"
    daemon_a = LifeDaemon(LifeConfig(node_id="node-a", state_dir=dir_a, key_count=64, top_k=4))
    daemon_b = LifeDaemon(LifeConfig(node_id="node-b", state_dir=dir_b, key_count=64, top_k=4))

    shared_motif = ("parse_a11y", "strip_pixels", "invoke_uia", "verify_settled")
    for idx in range(3):
        daemon_a.record_verified_trace(f"task_a_{idx}", (*shared_motif, f"log_{idx}"), verified=True)

    sleep_rep = daemon_a.tick(force_sleep=True)
    assert sleep_rep.sleep_abstraction is not None
    assert len(sleep_rep.sleep_abstraction.new_primitives) >= 1
    assert sleep_rep.sleep_abstraction.compression_ratio > 1.5
    assert sleep_rep.proactive_event is not None
    trig_val = getattr(sleep_rep.proactive_event.trigger, "value", str(sleep_rep.proactive_event.trigger))
    assert trig_val == "sleep_insight"
    assert "原语" in sleep_rep.proactive_event.utterance
    assert (dir_a / "abstractions.json").exists()

    # Restart daemon_a from disk and confirm primitives reload with identical Merkle root
    restarted_a = LifeDaemon(LifeConfig(node_id="node-a", state_dir=dir_a, key_count=64, top_k=4))
    assert restarted_a.abstractions.merkle_root_hex() == daemon_a.abstractions.merkle_root_hex()
    assert len(restarted_a.abstractions) == len(daemon_a.abstractions)

    # Bidirectional sync merges synthesized primitives into daemon_b conflict-free
    assert len(daemon_b.abstractions) == 0
    restarted_a.sync_with_peer(daemon_b)
    assert daemon_b.abstractions.merkle_root_hex() == restarted_a.abstractions.merkle_root_hex()
    assert len(daemon_b.abstractions) >= 1
    comp_b, shortcuts_b = daemon_b.abstractions.compress_ops((*shared_motif, "done"))
    assert len(comp_b) == 2 and shortcuts_b == 1

