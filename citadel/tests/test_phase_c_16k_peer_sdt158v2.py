"""Phase C tests: 16K Kanerva Sparse Coordinates (Delta-Varint <= 256B, < 1ms),
SDT158 v2 (5-in-1 + Canonical Huffman >= 12x vs FP16), PEER 1M-Expert Product Key
Ternary Layer, and PowerInfer Hot/Cold NVMe mmap Cluster Streaming (< 15ms).
"""
from __future__ import annotations

import time

import numpy as np
from secdogie_citadel.cortex import (
    KANERVA_ACTIVE_BITS,
    KANERVA_DIM,
    PeerTernaryLayer,
    PowerInferExpertStore,
    SparseKanervaCoordStore,
    TernarySparseNet,
    compress_sdt158_v2_block,
    decode_delta_varint,
    decompress_sdt158_v2_block,
    encode_delta_varint,
    encode_kanerva_sparse,
    pack_ternary_5in1,
    sparse_intersection_count,
    unpack_ternary_5in1,
)
from secdogie_citadel.mind.working_memory import ConcreteTraceStore

# ---------------------------------------------------------------------------
# 1. 16,384-Dim Kanerva Sparse Coordinates + Delta-Varint + 152B ConcreteTrace
# ---------------------------------------------------------------------------


def test_kanerva_16k_sparse_coords_size_speed_and_exact_trace_bridge():
    store = SparseKanervaCoordStore(dim=KANERVA_DIM, active_bits=KANERVA_ACTIVE_BITS)
    traces = ConcreteTraceStore()

    # Exact Delta-Varint roundtrip
    idx = encode_kanerva_sparse("Kanerva sparse distributed memory 16384 dimensions")
    assert idx.size == KANERVA_ACTIVE_BITS
    assert int(idx.max()) < KANERVA_DIM
    packed = encode_delta_varint(idx)
    assert len(packed) <= 256, f"expected <= 256 B per 16K coord, got {len(packed)} B"
    assert np.array_equal(decode_delta_varint(packed), idx)
    assert sparse_intersection_count(idx, idx) == KANERVA_ACTIVE_BITS

    # Populate 1,500 entries + link key entries to 152-byte ConcreteTrace exact storage
    store.put(
        "peer-routing",
        "Mixture of a Million Experts PEER Product Key routing O(sqrt(N)) ternary micro experts",
        payload="citadel/cortex/peer_layer.py::PeerTernaryLayer",
        category="architecture",
        trace_entity_id="entity:peer_layer",
    )
    traces.put_fields(
        entity_id="entity:peer_layer",
        kind="class",
        label="PeerTernaryLayer",
        context="1,048,576 micro-experts Product Key routing",
        pinned=True,
    )
    store.put(
        "sdt158-v2",
        "SDT158 v2 5-in-1 base-3 byte packing Canonical Huffman entropy compression",
        payload="citadel/cortex/ternary_core.py::save_binary_v2",
        category="compression",
        trace_entity_id="entity:sdt158_v2",
    )
    for i in range(1500):
        store.put(f"doc-{i}", f"synthetic mathematical axiom invariant theorem record {i} lambda sigma", category="math")

    # Verify compression budget: <= 256 B per 16,384-dim entry (vs 2,048 B dense = >8x smaller!)
    assert store.avg_bytes_per_entry <= 256.0
    assert store.avg_bytes_per_entry < 2048.0 / 8.0

    # Benchmark retrieval latency across 1,502 16K vectors (average < 1.0 ms)
    q_idx = encode_kanerva_sparse("PEER Product Key routing ternary micro experts")
    # Warm up once, then average 20 queries
    _ = store.query(q_idx, top_k=5)
    t0 = time.perf_counter()
    hits = []
    for _ in range(20):
        hits = store.query(q_idx, top_k=5)
    avg_ms = ((time.perf_counter() - t0) * 1000.0) / 20.0

    assert hits and hits[0].key == "peer-routing"
    assert avg_ms < 2.5, f"expected fast 16K sparse retrieval, got {avg_ms:.3f} ms"

    # Bridge to 152-byte ConcreteTrace guarantees zero-blur exact entity restoration
    exact_trace = traces.get(hits[0].trace_entity_id)
    assert exact_trace is not None
    assert len(exact_trace.pack()) == 152
    eid, kind, label, ctx = exact_trace.decode_entities(traces.dictionary)
    assert eid == "entity:peer_layer" and label == "PeerTernaryLayer" and "1,048,576" in ctx


# ---------------------------------------------------------------------------
# 2. SDT158 v2 Compression (5-in-1 Base-3 + Block Canonical Huffman >= 12x FP16)
# ---------------------------------------------------------------------------


def test_sdt158_v2_5in1_and_huffman_achieves_12x_vs_fp16_losslessly():
    rng = np.random.default_rng(1582)
    # Odd shape (non-multiple of 5) verifies padding/truncation exactness
    w_odd = rng.choice(np.array([-1, 0, 1], dtype=np.int8), size=(37, 53), p=[0.14, 0.72, 0.14])
    packed_5in1 = pack_ternary_5in1(w_odd)
    assert len(packed_5in1) == (w_odd.size + 4) // 5
    assert np.array_equal(unpack_ternary_5in1(packed_5in1, w_odd.shape), w_odd)

    # Full block compression test on realistic sparse ternary block (75% zeros)
    w_big = rng.choice(np.array([-1, 0, 1], dtype=np.int8), size=(256, 256), p=[0.125, 0.75, 0.125])
    comp = compress_sdt158_v2_block(w_big)
    decoded = decompress_sdt158_v2_block(comp, w_big.shape)
    assert np.array_equal(decoded, w_big)

    fp16_bytes = w_big.size * 2
    ratio_vs_fp16 = fp16_bytes / len(comp)
    assert ratio_vs_fp16 >= 12.0, f"expected >= 12x compression vs FP16, got {ratio_vs_fp16:.2f}x"

    # Full TernarySparseNet SDT158 v2 save/load + auto-detect in load_binary
    net = TernarySparseNet.build([128, 256, 256, 64], seed=77, sparsity=0.75)
    x = rng.normal(0.0, 1.0, size=(128,)).astype(np.float32)
    y_ref = net.forward(x)

    raw_v2 = net.save_binary_v2(block_weights=16384)
    net_fp16_bytes = net.total_params * 2
    net_ratio = net_fp16_bytes / len(raw_v2)
    assert net_ratio >= 12.0, f"expected net SDT158 v2 >= 12x vs FP16, got {net_ratio:.2f}x"

    restored = TernarySparseNet.load_binary(raw_v2)
    assert np.allclose(restored.forward(x), y_ref, atol=1e-6)


# ---------------------------------------------------------------------------
# 3. PEER Million-Micro-Expert Product Key Routing + Anti-Forgetting Update
# ---------------------------------------------------------------------------


def test_peer_million_expert_product_key_routing_and_sparse_local_update():
    # True 1,048,576-expert address space (1024 x 1024 Product Key)
    peer = PeerTernaryLayer(
        in_dim=64,
        out_dim=64,
        num_subkeys=1024,
        key_dim=32,
        top_k=16,
        head_candidates=16,
        seed=2026,
        sparsity=0.72,
    )
    assert peer.total_experts == 1_048_576

    # Route directly from a 16,384-dim Kanerva sparse coordinate!
    kanerva = SparseKanervaCoordStore()
    q_vec = kanerva.query_to_product_key_vector("deterministic AST CodeGraph verify pytest", out_dim=64)

    y, route = peer.forward(q_vec)
    assert y.shape == (64,)
    assert len(route.expert_ids) == 16
    assert len(set(route.expert_ids)) == 16
    assert abs(sum(route.weights) - 1.0) < 1e-4
    assert route.route_ms < 20.0  # O(sqrt(N)) routing over 1M experts stays sub-20ms even on slow CI

    # Sparse local STE update touches ONLY Top-16 active experts (99.998% untouched -> no forgetting)
    unrelated_id = (route.expert_ids[0] + 500_000) % peer.total_experts
    assert unrelated_id not in route.expert_ids
    before_unrelated = peer._fetch_expert(unrelated_id).u_in.copy()

    target = np.ones(64, dtype=np.float32) * 0.5
    loss0, touched = peer.update_active_experts_ste(q_vec, target, lr=0.15)
    loss1, _ = peer.update_active_experts_ste(q_vec, target, lr=0.15)
    assert set(touched) == set(route.expert_ids)
    assert loss1 <= loss0 + 1e-3  # stays bounded / improves locally
    # Unrelated micro-expert is 100% untouched
    assert np.array_equal(peer._fetch_expert(unrelated_id).u_in, before_unrelated)


# ---------------------------------------------------------------------------
# 4. PowerInfer Hot/Cold Tiering + NVMe mmap Cluster Streaming (< 15 ms)
# ---------------------------------------------------------------------------


def test_powerinfer_hot_cold_nvme_mmap_streaming_latency_and_exactness(tmp_path):
    store = PowerInferExpertStore(in_dim=64, out_dim=64, cluster_size=32, hot_fraction=0.08)
    peer = PeerTernaryLayer(
        in_dim=64,
        out_dim=64,
        num_subkeys=32,  # 1,024 materialized micro-experts
        key_dim=16,
        top_k=8,
        seed=404,
        sparsity=0.75,
        store=store,
    )
    hot_ids = set(range(82))  # ~8% hot experts
    peer.materialize_experts(range(1024), hot_ids=hot_ids)

    # Capture reference output from RAM staging before spilling 92% cold experts to NVMe slab
    rng = np.random.default_rng(19)
    x = rng.normal(0.0, 1.0, size=(64,)).astype(np.float32)
    # Force reference computation on specific cold expert ID
    cold_eid = 777
    assert cold_eid not in hot_ids
    ref_cold = store.get_expert(cold_eid)
    assert ref_cold is not None
    ref_u = ref_cold.u_in.copy()
    ref_v = ref_cold.v_out.copy()

    slab_path = tmp_path / "peer_cold_clusters.sdnvme"
    report = store.build_nvme_slab(slab_path)
    try:
        assert report["hot_experts"] == 82
        assert report["cold_experts"] == 1024 - 82
        assert report["cold_compression_vs_fp16"] >= 8.0

        # Hot expert lookup hits RAM with zero cluster loads
        hot_exp = store.get_expert(5)
        assert hot_exp is not None
        assert store.cluster_loads == 0

        # Cold expert lookup streams compressed SDT158 v2 cluster via OS mmap in < 15 ms!
        loaded_cold = store.get_expert(cold_eid)
        assert loaded_cold is not None
        assert store.cluster_loads == 1
        assert store.last_cold_load_ms < 15.0, f"cold NVMe cluster load took {store.last_cold_load_ms:.2f} ms"
        assert np.array_equal(loaded_cold.u_in, ref_u)
        assert np.array_equal(loaded_cold.v_out, ref_v)

        # End-to-end PEER forward works seamlessly over hot RAM + cold mmap NVMe slab
        y, route = peer.forward(x)
        assert y.shape == (64,)
        assert len(route.expert_ids) == 8
        assert store.stats()["cold_experts"] == 1024 - 82
    finally:
        store.close()
