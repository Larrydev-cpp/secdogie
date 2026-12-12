"""Tests for 32-byte SelfStateVectorV1 signed negative z-score roundtrip & StatePulse <= 256B wire format."""
from __future__ import annotations

import math

import pytest
from secdogie_identity import Identity
from secdogie_life.pulse import (
    SELF_STATE_VECTOR_SIZE,
    STATE_PULSE_MAX_BYTES,
    CognitiveMode,
    SelfStateVectorV1,
    StatePulse,
)


def test_self_state_vector_preserves_negative_zscores_losslessly() -> None:
    sv = SelfStateVectorV1.from_zscores(
        mode=CognitiveMode.DMN,
        energy_budget=0.85,
        surprise_env_z=-2.75,
        surprise_mem_z=-0.5,
        surprise_user_z=-12.125,
        confidence=0.91,
        novelty=0.12,
        working_load=0.34,
        flags=0x03,
        active_goals=4,
        cycle_epoch=98765,
        state_digest_8b=b"\x11\x22\x33\x44\x55\x66\x77\x88",
    )
    packed = sv.pack()
    assert len(packed) == SELF_STATE_VECTOR_SIZE == 32

    unpacked = SelfStateVectorV1.unpack(packed)
    assert unpacked == sv
    # Negative z-scores MUST NOT be truncated to 0
    assert unpacked.surprise_env_q8 < 0
    assert unpacked.surprise_mem_q8 < 0
    assert unpacked.surprise_user_q8 < 0
    assert math.isclose(unpacked.surprise_env_z, -2.75, abs_tol=1e-3)
    assert math.isclose(unpacked.surprise_mem_z, -0.5, abs_tol=1e-3)
    assert math.isclose(unpacked.surprise_user_z, -12.125, abs_tol=1e-3)
    assert unpacked.mode == CognitiveMode.DMN
    assert unpacked.active_goals == 4
    assert unpacked.cycle_epoch == 98765


def test_self_state_vector_crc8_rejects_corruption() -> None:
    sv = SelfStateVectorV1.from_zscores(surprise_env_z=-1.25, surprise_mem_z=2.5, surprise_user_z=-3.0)
    raw = bytearray(sv.pack())
    raw[5] ^= 0x01
    with pytest.raises(ValueError, match="CRC-8 mismatch"):
        SelfStateVectorV1.unpack(bytes(raw))


def test_state_pulse_with_self_state_fits_256b_and_verifies_ed25519() -> None:
    ident = Identity.generate()
    sv = SelfStateVectorV1.from_zscores(
        mode=CognitiveMode.SYNTHETIC_SLEEP,
        surprise_env_z=-4.5,
        surprise_mem_z=-1.0,
        surprise_user_z=0.25,
        confidence=0.77,
    )
    pulse = StatePulse(
        node_id="node-cli-01",
        mode=CognitiveMode.SYNTHETIC_SLEEP,
        hlc_6b=b"\x00\x01\x02\x03\x04\x05",
        merkle_root_8b=b"\xfe" * 8,
        cycle_count=42,
        active_neurons=256,
        anchor_count=128,
        branch_capacity=8,
        peak_utilization_pct=84,
        self_state=sv,
    ).sign(ident)

    wire = pulse.pack_wire()
    assert len(wire) <= STATE_PULSE_MAX_BYTES
    decoded = StatePulse.unpack_wire(wire)
    assert decoded.verify(ident.did) is True
    assert decoded.self_state is not None
    assert math.isclose(decoded.self_state.surprise_env_z, -4.5, abs_tol=1e-3)
    assert math.isclose(decoded.self_state.surprise_mem_z, -1.0, abs_tol=1e-3)
