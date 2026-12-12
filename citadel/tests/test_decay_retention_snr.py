"""Tests for DecayMemoryStore salience pruning strictly improving retention SNR."""
from __future__ import annotations

from secdogie_citadel.cortex.decay_memory import DecayMemoryStore, compute_primitive_id_32b


def test_decay_consolidation_prunes_noise_and_improves_retention_snr() -> None:
    store = DecayMemoryStore()

    # 3 high-salience / machine-verified memories (protected signal)
    signal_slots = []
    for i in range(3):
        sid, _anc = store.record_memory(
            plate_id=10 + i,
            concept_primitive_id=compute_primitive_id_32b(10 + i, f"verified_theorem_{i}"),
            residual=f"irreducible_proof_{i}",
            surprise=0.92,
            derivability=0.10,
            machine_verified=True,
            current_epoch=0,
            detail_payload=f"proof_body_{i}" * 10,
        )
        signal_slots.append(sid)

    # 12 low-salience, highly derivable noise memories
    for i in range(12):
        store.record_memory(
            plate_id=100,
            concept_primitive_id=compute_primitive_id_32b(100, f"trivial_log_{i}"),
            residual=f"noise_{i}",
            surprise=0.05,
            derivability=0.95,
            machine_verified=False,
            current_epoch=0,
            detail_payload=b"verbose redundant log payload " * 8,
        )

    snr_before = store.compute_retention_snr()
    rep = store.consolidate_decay_cycle(current_epoch=60)
    snr_after = store.compute_retention_snr()

    assert rep.reclaimed_slots >= 10
    assert rep.reinforced_slots == 3
    assert snr_after > snr_before
    # Verified signal slots retain full high weight
    for sid in signal_slots:
        assert store.get_anchor(sid).decay_weight >= store.policy.verified_floor_weight
