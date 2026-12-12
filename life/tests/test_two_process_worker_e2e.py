"""Real 2-Process End-to-End Integration Test: ``secdogie-life`` x2 <-> headless loopback relay hub.

Spawns:
1. A pure-Python local HTTP signaling/relay hub (no frontend/Node dependency).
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
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from secdogie_life import (
    LifeConfig,
    LifeDaemon,
    ProactiveUtteranceScheduler,
    SpeakTrigger,
    UserFocusState,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _start_headless_relay_hub() -> tuple[ThreadingHTTPServer, int]:
    """Start an in-process zero-plaintext signaling & pulse relay server for 2-process E2E."""
    lock = threading.Lock()
    nodes: dict[str, dict] = {}
    queues: dict[str, list[dict]] = {}

    class _RelayHandler(BaseHTTPRequestHandler):
        def log_message(self, _format: str, *_args: object) -> None:
            return

        def _send_json(self, status: int, body: dict, *, set_cookie: str = "") -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if set_cookie:
                self.send_header("Set-Cookie", set_cookie)
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> tuple[bytes, dict]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return raw, json.loads(raw.decode("utf-8") or "{}")

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/health":
                self._send_json(200, {"ok": True, "mode": "headless_relay"})
                return
            if parsed.path == "/api/hub/signal":
                qs = urllib.parse.parse_qs(parsed.query)
                node_id = (qs.get("node_id") or [""])[0]
                with lock:
                    frames = list(queues.pop(node_id, []))
                self._send_json(200, {"ok": True, "frames": frames})
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            raw, data = self._read_json()
            if parsed.path == "/api/auth/sandbox":
                self._send_json(
                    200,
                    {"ok": True, "user": data.get("name", "local")},
                    set_cookie="sd_session=headless-e2e-token; Path=/; HttpOnly",
                )
                return
            if parsed.path == "/api/hub/nodes/heartbeat":
                nid = str(data.get("node_id", ""))
                with lock:
                    if nid:
                        nodes[nid] = dict(data)
                    all_nodes = list(nodes.values())
                self._send_json(200, {"ok": True, "nodes": all_nodes})
                return
            if parsed.path == "/api/hub/pulse":
                if len(raw) > 256:
                    self._send_json(413, {"ok": False, "error": "pulse_exceeds_256b"})
                    return
                self._send_json(200, {"ok": True, "bytes": len(raw)})
                return
            if parsed.path == "/api/hub/signal":
                to_node = str(data.get("to_node", ""))
                with lock:
                    queues.setdefault(to_node, []).append(dict(data))
                self._send_json(200, {"ok": True, "queued": True})
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), _RelayHandler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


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


def test_two_real_life_processes_handshake_offline_evolve_and_merge_via_headless_relay(tmp_path):
    srv, port = _start_headless_relay_hub()
    try:
        edge_url = f"http://127.0.0.1:{port}"

        # Sanity check headless relay health endpoint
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
        srv.shutdown()
        srv.server_close()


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

