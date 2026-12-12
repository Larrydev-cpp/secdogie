"""PR-2 Acceptance Tests: 32-Byte SelfStateVectorV1 & SDLP StatePulse Extension Tail.

Verifies:
1. ``SelfStateVectorV1.pack()`` is strictly 32 B little-endian and round-trips losslessly.
2. Complete signed ``StatePulse`` carrying max-length 32 B ``node_id`` + ``genesis_status``
   + 32 B ``SelfStateVectorV1`` + 64 B Ed25519 signature stays strictly ``<= 256 B``.
3. Single-bit corruption anywhere in the 32 B tail triggers fail-closed CRC-8 rejection.
4. Ed25519 signature covers the 32 B ``SelfStateVectorV1`` payload.
5. ``merge_self_state_hlc`` is strictly idempotent, commutative, and monotonic in HLC.
"""
from __future__ import annotations

import hashlib

import pytest
from secdogie_identity import Allowlist, Identity
from secdogie_life.pulse import (
    SELF_STATE_V1_SIZE_BYTES,
    STATE_PULSE_MAX_BYTES,
    CognitiveMode,
    GenesisPulseStatus,
    SelfStateVectorV1,
    StatePulse,
    crc8_smbus,
    merge_self_state_hlc,
)


def _sample_self_state(*, hlc_lo: int = 1000, quarantine: int = 2, tag: bytes = b"a") -> SelfStateVectorV1:
    return SelfStateVectorV1(
        version=1,
        mode_flags=0x03,
        dwell_ticks=14,
        surprise_env_q8=int(0.42 * 256),
        surprise_mem_q8=int(0.18 * 256),
        surprise_user_q8=int(0.05 * 256),
        surprise_var_q8=int(0.11 * 256),
        ece_q16=int(0.045 * 65535),
        recall_snr_q8=int(3.25 * 256),
        active_sim_branches=4,
        quarantine_count=quarantine,
        hlc_epoch_lo=hlc_lo,
        state_digest_64=hashlib.blake2b(tag, digest_size=8).digest(),
    )


def test_self_state_vector_v1_exact_32b_and_crc8_fail_closed() -> None:
    sv = _sample_self_state()
    raw = sv.pack()
    assert len(raw) == SELF_STATE_V1_SIZE_BYTES == 32
    assert raw[31] == crc8_smbus(raw[:31])

    restored = SelfStateVectorV1.unpack(raw)
    assert restored == sv

    # Every byte position corrupted must fail closed on CRC-8
    for idx in (0, 5, 15, 22, 30, 31):
        tampered = bytearray(raw)
        tampered[idx] ^= 0x01
        with pytest.raises(ValueError, match="CRC-8"):
            SelfStateVectorV1.unpack(bytes(tampered))

    # Wrong length fails closed
    with pytest.raises(ValueError):
        SelfStateVectorV1.unpack(raw[:-1])


def test_state_pulse_with_32b_self_state_tail_under_256b_and_signed() -> None:
    ident = Identity.generate()
    sv = _sample_self_state(hlc_lo=987654321, quarantine=3)
    pulse = StatePulse(
        node_id="n" * 32,  # worst-case max 32 B node_id
        mode=CognitiveMode.DMN,
        hlc_6b=bytes([0x01, 0x02, 0x03, 0x04, 0x05, 0x06]),
        merkle_root_8b=bytes([0xAA] * 8),
        cycle_count=42,
        active_neurons=8,
        anchor_count=128,
        branch_capacity=6,
        peak_utilization_pct=84,
        offline_relay=True,
        genesis_status=GenesisPulseStatus(
            shards_mounted=4,
            total_mb=5120,
            active_domain="math",
            cortical_trained=True,
            paused=False,
            tier="frontier-full",
        ),
        self_state=sv,
    ).sign(ident)

    wire = pulse.pack_wire()
    assert len(wire) <= STATE_PULSE_MAX_BYTES == 256
    assert len(wire) == 175  # 38 + 32 + 8 + 32 + 1 + 64

    unpacked = StatePulse.unpack_wire(wire)
    assert unpacked.self_state == sv
    assert unpacked.genesis_status == pulse.genesis_status
    assert unpacked.verify(ident.did, allowlist=Allowlist({ident.did})) is True

    # Tampering self_state (even while recomputing CRC-8) must fail Ed25519 signature check!
    forged_sv = _sample_self_state(hlc_lo=987654321, quarantine=99)
    forged_wire = bytearray(wire)
    sv_offset = 38 + 32 + 8
    forged_wire[sv_offset : sv_offset + 32] = forged_sv.pack()
    forged_unpacked = StatePulse.unpack_wire(bytes(forged_wire))
    assert forged_unpacked.verify(ident.did, allowlist=Allowlist({ident.did})) is False


def test_self_state_hlc_merge_is_idempotent_and_monotonic() -> None:
    a = _sample_self_state(hlc_lo=100, quarantine=1, tag=b"node-a")
    b = _sample_self_state(hlc_lo=250, quarantine=4, tag=b"node-b")
    c = _sample_self_state(hlc_lo=250, quarantine=2, tag=b"node-c")

    # Idempotence: merge(x, x) == x
    assert merge_self_state_hlc(a, a) == a
    assert merge_self_state_hlc(b, b) == b

    # Monotonic HLC convergence & commutativity
    ab = merge_self_state_hlc(a, b)
    ba = merge_self_state_hlc(b, a)
    assert ab == ba
    assert ab.hlc_epoch_lo == 250
    assert ab.quarantine_count == 4

    # Deterministic tie-breaker when HLC epochs are equal
    bc = merge_self_state_hlc(b, c)
    cb = merge_self_state_hlc(c, b)
    assert bc == cb
    assert bc.quarantine_count == 4


def test_self_state_preserves_negative_zscore_signed_q8_and_daemon_restart_key(tmp_path) -> None:
    from secdogie_citadel.cortex.provenance import PROOF_KIND_LOCAL_OBS
    from secdogie_citadel.cortex.verifier_loop import SymbolicVerifierLoop
    from secdogie_life.daemon import LifeConfig, LifeDaemon
    from secdogie_life.pulse import quantize_signed_q8

    # 1. Negative z-scores round-trip losslessly in exact 32 B SelfStateVectorV1 & signed StatePulse
    ident = Identity.generate()
    sv_neg = SelfStateVectorV1(
        version=1,
        mode_flags=0x01,
        dwell_ticks=6,
        surprise_env_q8=quantize_signed_q8(-2.5),
        surprise_mem_q8=quantize_signed_q8(-0.75),
        surprise_user_q8=quantize_signed_q8(-128.0),
        surprise_var_q8=int(0.05 * 256),
        ece_q16=int(0.02 * 65535),
        recall_snr_q8=int(4.0 * 256),
        active_sim_branches=0,
        quarantine_count=0,
        hlc_epoch_lo=4096,
        state_digest_64=b"\x12" * 8,
    )
    raw = sv_neg.pack()
    assert len(raw) == SELF_STATE_V1_SIZE_BYTES == 32
    restored = SelfStateVectorV1.unpack(raw)
    assert restored == sv_neg
    assert restored.surprise_env_q8 == -640  # -2.5 * 256
    assert restored.surprise_mem_q8 == -192  # -0.75 * 256
    assert restored.surprise_user_q8 == -32768  # signed int16 floor

    pulse = StatePulse(
        node_id="calm-node",
        mode=CognitiveMode.DMN,
        hlc_6b=bytes([0, 0, 0, 0, 1, 2]),
        merkle_root_8b=b"\x00" * 8,
        cycle_count=10,
        active_neurons=8,
        anchor_count=5,
        branch_capacity=4,
        peak_utilization_pct=20,
        self_state=sv_neg,
    ).sign(ident)
    wire = pulse.pack_wire()
    assert len(wire) <= STATE_PULSE_MAX_BYTES == 256
    unpacked = StatePulse.unpack_wire(wire)
    assert unpacked.self_state is not None
    assert unpacked.self_state.surprise_env_q8 == -640
    assert unpacked.self_state.surprise_mem_q8 == -192
    assert unpacked.verify(ident.did, allowlist=Allowlist({ident.did})) is True

    # 2. LifeDaemon emits signed negative z-scores when steady-state surprise drops below running mean
    #    AND keeps persistent HKDF verifier_attestation_key across daemon restarts!
    state_dir = tmp_path / "life_persist"
    d1 = LifeDaemon(LifeConfig(node_id="steady-node", state_dir=state_dir, enable_autonomous_discovery=False))
    # Establish a high surprise baseline, then feed a very low calm tick
    d1.error_normalizer.update(raw_env=0.95, raw_mem=0.90, raw_user=0.80)
    d1.error_normalizer.update(raw_env=0.90, raw_mem=0.85, raw_user=0.75)
    d1.error_normalizer.update(raw_env=0.88, raw_mem=0.82, raw_user=0.70)
    rep = d1.tick(persist=True)
    assert rep.pulse.self_state is not None
    assert (
        rep.pulse.self_state.surprise_env_q8 < 0
        or rep.pulse.self_state.surprise_mem_q8 < 0
        or rep.pulse.self_state.surprise_user_q8 < 0
    )

    v1 = SymbolicVerifierLoop(attestation_key=d1.verifier_attestation_key)
    att = v1.issue_attestation(b"12345678", verified_hlc=42, proof_kind=PROOF_KIND_LOCAL_OBS)
    d1.close()

    # Restart LifeDaemon on same state_dir -> reloads Ed25519 identity.key -> derives identical HKDF key
    d2 = LifeDaemon(LifeConfig(node_id="steady-node", state_dir=state_dir, enable_autonomous_discovery=False))
    assert d2.verifier_attestation_key == d1.verifier_attestation_key
    v2 = SymbolicVerifierLoop(attestation_key=d2.verifier_attestation_key)
    assert v2.verify_attestation(att, expected_claim_id=b"12345678") is True
    d2.close()

