"""Unit tests for Module 3: Long-Project Deterministic AST CodeGraph & query_ego_graph."""
from __future__ import annotations

import time
from pathlib import Path

from secdogie_citadel.codegraph import (
    RELATION_CALLS,
    RELATION_DEFINES,
    RELATION_IMPORTS,
    RELATION_INHERITS,
    CodeGraph,
)
from secdogie_citadel.cortex.sememe_vsa import PACKED_BYTES
from secdogie_citadel.mind.working_memory import WorkingMemory


def _make_sample_repo(root: Path) -> Path:
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "base.py").write_text(
        '''"""Base repository definitions."""
class BaseService:
    """Common service base class."""
    def audit_log(self, msg: str) -> None:
        pass
''',
        encoding="utf-8",
    )
    (root / "pkg" / "payment.py").write_text(
        '''"""Payment ledger helpers."""
def verify_balance(account: str, amount: float) -> bool:
    """Check whether account balance covers transfer amount."""
    return amount >= 0

def commit_transfer(account: str, amount: float) -> bool:
    """Commit a verified money transfer."""
    if verify_balance(account, amount):
        return True
    return False
''',
        encoding="utf-8",
    )
    (root / "pkg" / "orders.py").write_text(
        '''"""Order checkout orchestration."""
from .base import BaseService
from .payment import commit_transfer

class OrderService(BaseService):
    """Handles customer order checkout."""
    def checkout(self, account: str, amount: float) -> bool:
        """Execute checkout and commit payment transfer."""
        self.audit_log("checkout")
        return commit_transfer(account, amount)

def run_cli_checkout() -> bool:
    """CLI entrypoint invoking OrderService checkout."""
    svc = OrderService()
    return svc.checkout("acct-1", 42.0)
''',
        encoding="utf-8",
    )
    return root


def test_ast_codegraph_extracts_all_four_relations_and_128b_vsa_coords(tmp_path: Path):
    repo = _make_sample_repo(tmp_path)
    cg = CodeGraph(repo)
    stats = cg.stats()
    assert stats["ready"] is True
    assert stats["files_indexed"] == 4
    assert stats["symbols_with_vsa"] >= 6

    # Verify all 4 deterministic relation kinds are present
    rels = stats["relations"]
    assert rels.get(RELATION_DEFINES, 0) >= 5
    assert rels.get(RELATION_CALLS, 0) >= 3
    assert rels.get(RELATION_IMPORTS, 0) >= 2
    assert rels.get(RELATION_INHERITS, 0) >= 1

    # Verify every function/class/method carries an exact 128-byte Sememe-VSA coordinate
    ego_all = cg.query_ego_graph("OrderService.checkout", hops=2, max_nodes=12)
    assert ego_all.seeds
    assert len(ego_all.nodes) <= 12
    for n in ego_all.nodes:
        if n.kind in ("class", "function", "async_function", "method"):
            assert len(n.vsa_coord) == PACKED_BYTES == 128

    names = set(ego_all.symbol_names)
    assert "checkout" in names
    assert "commit_transfer" in names
    assert "OrderService" in names
    assert any(e.relation == RELATION_CALLS for e in ego_all.edges)
    # 2-hop traversal reaches verify_balance (checkout -> commit_transfer -> verify_balance) or BaseService
    assert "verify_balance" in names or "BaseService" in names


def test_codegraph_async_background_build_does_not_block_and_queries_in_ms():
    citadel_pkg = Path(__file__).resolve().parents[1] / "secdogie_citadel"
    cg = CodeGraph()

    t0 = time.monotonic()
    thread = cg.start_background_build(citadel_pkg)
    launch_ms = (time.monotonic() - t0) * 1000.0
    assert thread.daemon is True
    assert launch_ms < 50.0  # non-blocking startup (never delays port bind)

    assert cg.wait_ready(timeout=15.0) is True
    stats = cg.stats()
    assert stats["files_indexed"] >= 20
    assert stats["symbols_with_vsa"] >= 50

    # Exact symbol ego-graph query runs in milliseconds and stays bounded to max_nodes=12
    ego = cg.query_ego_graph("CausalWorldGraph", hops=2, max_nodes=12)
    assert ego.seeds
    assert len(ego.nodes) <= 12
    assert ego.elapsed_ms < 50.0
    assert any(n.name == "CausalWorldGraph" for n in ego.nodes)

    # Natural-language / semantic query locates relevant functions via 128-byte Sememe-VSA
    sem_ego = cg.query_ego_graph("query ego graph ast code", hops=2, max_nodes=12)
    assert sem_ego.seeds
    assert len(sem_ego.nodes) <= 12
    assert sem_ego.elapsed_ms < 50.0
    assert any("ego" in n.name.lower() or "code" in n.name.lower() for n in sem_ego.nodes)


def test_codegraph_spreading_activation_integrates_with_actr_working_memory(tmp_path: Path):
    repo = _make_sample_repo(tmp_path)
    cg = CodeGraph(repo)
    wm = WorkingMemory(capacity=5, code_graph=cg)

    wm.focus("sym:commit_transfer", kind="symbol", label="commit_transfer", now=100.0)
    wm.focus("sym:unrelated", kind="symbol", label="unrelated_widget", now=100.0)

    ranked = wm.rank(query="checkout", now=105.0)
    assert ranked[0].entity.label == "commit_transfer"
    assert ranked[0].spreading > ranked[1].spreading
