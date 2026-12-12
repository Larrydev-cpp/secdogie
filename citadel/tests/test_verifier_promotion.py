"""Tests for verify_ast_hard & verify_command_hard HKDF VerifierAttestation promotion."""
from __future__ import annotations

import sys
from pathlib import Path

from secdogie_citadel.cortex.provenance import (
    EpistemicWriteBarrier,
    ProofKind,
    load_or_create_persistent_identity,
)
from secdogie_citadel.cortex.verifier_loop import verify_ast_hard, verify_command_hard


def test_verify_ast_hard_promotes_only_verified_code(tmp_path: Path) -> None:
    keyfile = tmp_path / "persisted_id.json"
    ident = load_or_create_persistent_identity(keyfile)

    # Passing code -> HKDF VerifierAttestation(LOCAL_DETERMINISTIC)
    good_code = "def fib(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n"
    res, att = verify_ast_hard(
        good_code,
        ["assert fib(0) == 0", "assert fib(7) == 13"],
        identity_or_seed=ident,
    )
    assert res.passed is True
    assert att is not None
    assert att.proof_kind == ProofKind.LOCAL_DETERMINISTIC

    # Verify with reloaded persistent identity from disk
    reloaded = load_or_create_persistent_identity(keyfile)
    assert att.verify(reloaded) is True
    barrier = EpistemicWriteBarrier(reloaded)
    assert barrier.evaluate_write(claim_hash=att.claim_hash, attestation=att).allowed is True

    # Failing assertion -> rejected, no attestation issued
    bad_res, bad_att = verify_ast_hard(
        "def add(a, b): return a - b",
        ["assert add(2, 3) == 5"],
        identity_or_seed=ident,
    )
    assert bad_res.passed is False
    assert bad_att is None

    # Unsafe import -> sandbox violation, no attestation issued
    unsafe_res, unsafe_att = verify_ast_hard(
        "import os\ndef f(): return 1",
        ["assert f() == 1"],
        identity_or_seed=ident,
    )
    assert unsafe_res.passed is False
    assert unsafe_res.sandbox_violation is True
    assert unsafe_att is None


def test_verify_command_hard_promotes_only_zero_exit(tmp_path: Path) -> None:
    keyfile = tmp_path / "cmd_id.json"
    ident = load_or_create_persistent_identity(keyfile)

    ok_res, ok_att = verify_command_hard([sys.executable, "-c", "assert 2 + 2 == 4"], identity_or_seed=ident)
    assert ok_res.passed is True
    assert ok_att is not None
    assert ok_att.proof_kind == ProofKind.LOCAL_DETERMINISTIC
    assert ok_att.verify(load_or_create_persistent_identity(keyfile)) is True

    fail_res, fail_att = verify_command_hard([sys.executable, "-c", "raise ValueError('boom')"], identity_or_seed=ident)
    assert fail_res.passed is False
    assert fail_att is None
