"""Stage 2 tests: 30-Byte HippocampalAnchor (8-Level RVQ over 16K coords) & 100K+ Recurrent PEER Loop."""
from __future__ import annotations

import pytest
from secdogie_citadel.cortex import (
    ANCHOR_SIZE_BYTES,
    MODALITY_CAUSAL,
    MODALITY_CONCEPT,
    MODALITY_EPISODE,
    HippocampalAnchor,
    HippocampalAnchorStore,
    RecurrentPeerCortex,
    RVQ16KQuantizer,
    crc16_ccitt,
    pack_causal_epoch_6b,
    pack_header_flags,
    unpack_causal_epoch_6b,
    unpack_header_flags,
)


def test_hippocampal_anchor_exact_30_byte_wire_format_and_crc16_fail_closed():
    flags = pack_header_flags(version=1, modality=MODALITY_CAUSAL, confidence=14, consolidation=7)
    assert unpack_header_flags(flags) == (1, MODALITY_CAUSAL, 14, 7)

    epoch = pack_causal_epoch_6b(hlc_ms=1_733_000_123, logical_counter=42, parent_short_hash=0xAB)
    assert len(epoch) == 6
    assert unpack_causal_epoch_6b(epoch) == (1_733_000_123, 42, 0xAB)

    anchor = HippocampalAnchor(
        header_flags=flags,
        rvq_codes=(11, 22, 33, 44, 55, 66, 77, 88),
        causal_epoch=epoch,
        snapshot_ver=3,
        activation_seed=0xBEEF,
    )
    raw = anchor.to_bytes()
    assert len(raw) == ANCHOR_SIZE_BYTES == 30
    assert crc16_ccitt(raw[:28]) == int.from_bytes(raw[28:30], "little")

    decoded = HippocampalAnchor.from_bytes(raw)
    assert decoded == anchor
    assert decoded.version == 1
    assert decoded.modality == MODALITY_CAUSAL
    assert decoded.confidence == 14
    assert decoded.consolidation == 7
    assert decoded.world_model_ver == ((3 << 16) | 0xBEEF)

    # Flip 1 bit anywhere in the 30-byte frame -> fail-closed CRC-16 error
    for bit_byte in (0, 5, 19, 25, 29):
        corrupted = bytearray(raw)
        corrupted[bit_byte] ^= 0x01
        with pytest.raises(ValueError, match="CRC-16"):
            HippocampalAnchor.from_bytes(bytes(corrupted))


def test_700_word_article_compresses_to_30_bytes_with_non_destructive_cortical_recall(tmp_path):
    """700-word article compresses into a 30 B hippocampal index that activates matching cortical propositions."""
    article_700w = " ".join(
        [
            "Hippocampal indexing theory explains how biological brains reference vast neocortical knowledge "
            "using tiny compact index codes instead of duplicating raw sensory text inside the hippocampus. "
            "Combined with 16384-dimensional Kanerva sparse distributed memory and 8-level residual vector "
            "quantization, each episodic memory maps into a 30-byte anchor carrying causal epoch metadata "
            "and a CRC-16 integrity check for zero-corruption multi-device WebRTC synchronization. "
            "During synthetic sleep, offline devices consolidate episodic traces into cortical world models "
            "while preserving non-destructive semantic reconstruction of propositions and causal chains."
        ]
        * 9
    )
    assert len(article_700w.split()) >= 700

    store = HippocampalAnchorStore(quantizer=RVQ16KQuantizer(codebook_size=256, seed=16384))
    store.register_cortical_concept("Hippocampal indexing theory 30-byte anchor 16384 Kanerva RVQ")
    store.register_cortical_concept("Synthetic sleep offline multi-device WebRTC memory consolidation")
    store.register_cortical_concept("Classical watercolor botanical composition peach lavender paper")

    slot, anc = store.remember_text(
        article_700w,
        modality=MODALITY_CONCEPT,
        confidence=15,
        consolidation=5,
        hlc_tick=1001,
        logical_counter=1,
        external_ref="cas://sha256/article-700w-verbatim",
    )
    assert slot == 0
    assert len(anc.to_bytes()) == 30
    assert store.slab_bytes == 30

    # Add distractor anchors
    for idx in range(1, 200):
        store.remember_text(
            f"Distractor botanical recipe number {idx} with watercolor pigments and linen canvas",
            modality=MODALITY_EPISODE,
            hlc_tick=1001 + idx,
        )
    assert len(store) == 200
    assert store.slab_bytes == 200 * 30  # exact 30 B/record

    # Query recalls the 700-word article anchor at #1 and reconstructs its cortical propositions
    hits = store.query("hippocampal indexing 16384 Kanerva RVQ synthetic sleep consolidation", top_k=3)
    assert hits and hits[0].slot_index == 0
    assert hits[0].external_ref == "cas://sha256/article-700w-verbatim"
    assert any("Hippocampal indexing" in c or "Synthetic sleep" in c for c in hits[0].reconstructed_concepts)

    # Disk slab roundtrip preserves exact 30 B/record size and CRC integrity
    slab_path = tmp_path / "anchors.sd30"
    written = store.save_slab(slab_path)
    assert written == 200 * 30
    reloaded = HippocampalAnchorStore.load_slab(slab_path, quantizer=store.quantizer)
    assert len(reloaded) == 200
    assert reloaded.get_anchor(0) == anc


def test_recurrent_peer_cortex_262k_experts_multi_step_sparse_settling():
    """RecurrentPeerCortex scales >= 100K+ (262,144) micro-experts with < 1% firing and fast settling."""
    q = RVQ16KQuantizer(codebook_size=64, seed=99)
    cortex = RecurrentPeerCortex(dim=64, key_count=512, top_k=8, world_model_ver=2, seed=42)
    assert cortex.total_experts == 262_144  # 512^2 >= 100,000+

    anc = q.encode_text("Multi-device distributed recurrent thinking circuit with sparse ternary experts")
    sensory = q.decode_codes(anc.rvq_codes)
    res = cortex.think_recurrent(sensory, max_steps=8, tol=0.05)

    assert res.steps_taken >= 2
    assert res.state.shape == (64,)
    assert res.mean_firing_fraction < 0.01  # strictly < 1% active neurons per step (8 / 262,144)
    assert res.elapsed_ms < 250.0  # fast CPU recurrent settling
    assert all(len(st.routed_experts) == 8 for st in res.trace)
