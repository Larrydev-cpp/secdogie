"""Regression tests for the desktop Studio '开始做 → 没做成（退出码 1）' failure loop
and MultiShardMemoryPool.query_text() wiring inside Node._query_life_memory."""
from __future__ import annotations

import builtins
import time
from types import SimpleNamespace

from secdogie_identity import Allowlist, Identity
from secdogie_node import Node, NodeConfig
from secdogie_node import node as node_mod


def _make_node(*, local_companion_fallback: bool = True, life_daemon=None, issuers=None, unrestricted: bool = False):
    ident = Identity.generate()
    app = Identity.generate()
    op = Identity.generate()
    n = Node(
        NodeConfig(
            identity=ident,
            apps=Allowlist({app.did}),
            operators=Allowlist({op.did}),
            authorized=Allowlist({ident.did}),
            issuers=issuers,
            unrestricted=unrestricted,
            web_search=False,
            local_companion_fallback=local_companion_fallback,
        )
    )
    if life_daemon is not None:
        n.attach_life_daemon(life_daemon)
    sent: list[str] = []
    n._send = lambda pkt: sent.append(getattr(pkt, "content", str(pkt)))
    return n, sent


def test_desktop_companion_never_emits_false_begin_then_exit_1(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    fake_life = SimpleNamespace(
        memory_pool=None,
        respond_dialogue=lambda text, locale="zh": {"anchor_count": 3, "anchor_hits": []},
    )
    n, sent = _make_node(local_companion_fallback=True, life_daemon=fake_life)
    try:
        reply = n.intake("g1", "整理我的周报")
        assert reply.startswith("answered: goal g1:"), (reply, sent)
        assert not any(s.startswith("begin: ") for s in sent), sent
        assert not any("没做成" in s or "finished: exit 1" in s for s in sent), sent
        assert any(s.startswith("say: ") for s in sent), sent
        assert n.supervisor.pending_ready() == []
    finally:
        n.channel.close()


def test_missing_secdogie_agent_falls_back_cleanly_even_without_flag(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "secdogie_agent" or name.startswith("secdogie_agent."):
            raise ImportError("simulated frozen studio without secdogie_agent")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    n, sent = _make_node(local_companion_fallback=False)
    try:
        reply = n.intake("g2", "file the report")
        assert reply == "answered: goal g2: local_companion", (reply, sent)
        assert not any(s.startswith("begin: ") for s in sent), sent
        assert any(s.startswith("say: ") and "saved" in s.lower() for s in sent), sent
    finally:
        n.channel.close()


def test_query_life_memory_calls_query_text_and_len():
    hit = SimpleNamespace(
        concept_id="stem:energy",
        similarity=0.82,
        metadata={"summary": "Total energy is conserved in an isolated system."},
    )

    class _FakePool:
        def __len__(self):
            return 1

        def query_text(self, query: str, *, top_k: int = 1):
            return SimpleNamespace(hits=(hit,))

    n, _ = _make_node(local_companion_fallback=True, life_daemon=SimpleNamespace(memory_pool=_FakePool()))
    try:
        got = n._query_life_memory("energy conservation")
        assert got is not None
        snippet, label = got
        assert "conserved" in snippet
        assert label == "SDMEM:stem:energy"
    finally:
        n.channel.close()


def test_agent_run_task_handles_missing_secdogie_agent_without_crash(monkeypatch):
    from secdogie_citadel.supervisor import agent_run_task

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "secdogie_agent" or name.startswith("secdogie_agent."):
            raise ImportError("No module named 'secdogie_agent'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    code, summary = agent_run_task(
        "tidy desk",
        should_stop=lambda: False,
        on_status=lambda s: None,
        confirm=lambda p, h: False,
    )
    assert code == 1
    assert "secdogie_agent" in summary
    assert node_mod is not None and time.time() > 0
