"""Real-corpus compression, accuracy, latency, RAM & Genesis CLI tests for SDMEM001 v4 Coordinate Plates.

Compares:
  (A) Unsorted global Zstd/zlib baseline
  (B) SDMEM001 v4 Coordinate-Plate Reordered (Morton/LSH) + Per-Plate Freq-Token Dict
      + 1-bit FWHT RaBitQ Residual Vectors + Compact mmap HDT BitmapTriples

Run standalone benchmark:
    PYTHONPATH=citadel:training:identity python3 citadel/tests/test_sdmem_v4_plates.py
"""
from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
import time
import tracemalloc
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from secdogie_citadel.cortex.frontier_reasoner import UnifiedFrontierReasoner
from secdogie_citadel.cortex.memory_layer import (
    SDMEM_VERSION_V1,
    SDMEM_VERSION_V2,
    SDMEM_VERSION_V4,
    CoordinatePlateShard,
    CoordinatePlateStore,
    CoordinatePlateWriter,
    MmapHDTIndex,
    MultiShardMemoryPool,
    PlateRecord,
    ProductKeyMemoryLayer,
    _decode_with_token_table,
    _encode_with_token_table,
    _train_plate_token_table,
    encode_hdt_section,
    project_coord_16k_dense,
    rabitq_encode_residuals,
    rabitq_score_batch,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
GENESIS_COMPILER = REPO_ROOT / "training" / "genesis_compiler.py"


def _build_mixed_real_corpus(per_domain: int = 160, *, seed: int = 202612) -> list[PlateRecord]:
    """Generate a deterministic, information-rich mixed corpus across 6 distinct topical domains."""
    rng = random.Random(seed)
    records: list[PlateRecord] = []

    regions = ("Western Europe", "East Asia", "North America", "South America", "Nordic Basin", "Mediterranean", "Central Asia", "Oceania")
    climates = ("temperate oceanic", "humid subtropical", "continental highland", "arid steppe", "subarctic maritime")
    exports = ("precision optics", "semiconductor lithography", "hydroelectric turbines", "marine biotechnology", "aerospace composites", "renewable grid batteries")
    for i in range(per_domain):
        reg = regions[i % len(regions)]
        cli = climates[(i * 3) % len(climates)]
        exp = exports[(i * 5) % len(exports)]
        pop = 420_000 + (i * 137_519) % 18_500_000
        elev = 12 + (i * 29) % 2400
        lat = round(-45.0 + (i * 1.73) % 110.0, 2)
        lon = round(-120.0 + (i * 4.19) % 260.0, 2)
        cid = f"geo:municipality:{reg.lower().replace(' ', '_')}:city_{i:04d}"
        city_ent = f"entity:geography:city:{i:04d}"
        reg_ent = f"entity:geography:region:{reg.lower().replace(' ', '_')}"
        exp_ent = f"entity:economy:sector:{exp.replace(' ', '_')}"
        summary = (
            f"Municipality City-{i:04d} is an administrative hub in {reg} at ({lat}, {lon}), "
            f"elevation {elev} m, climate classified as {cli}, estimated population {pop:,}, "
            f"primary industrial specialization in {exp} with intermodal rail and deep-water port access."
        )
        triples = (
            (city_ent, "geo:located_in_region", reg_ent),
            (city_ent, "geo:climate_class", f"entity:climate:{cli.replace(' ', '_')}"),
            (city_ent, "econ:primary_export", exp_ent),
            (reg_ent, "econ:produces_sector", exp_ent),
        )
        records.append(
            PlateRecord(
                concept_id=cid,
                text=f"geography city {i:04d} {reg} {cli} {exp} population {pop} elevation {elev} coordinates",
                payload={
                    "concept_id": cid,
                    "domain": "geography_encyclopedia",
                    "region": reg,
                    "climate": cli,
                    "population": pop,
                    "elevation_m": elev,
                    "lat": lat,
                    "lon": lon,
                    "primary_export": exp,
                    "summary": summary,
                    "notes": f"Census benchmark record {i:04d} covering municipal infrastructure, watershed drainage, and transit corridors across {reg}.",
                },
                domain="geography_encyclopedia",
                triples=triples,
            )
        )

    ciphers = ("Ed25519", "X25519", "BLAKE2b", "SHA-256", "AES-256-GCM", "ChaCha20-Poly1305", "RSA-PSS", "HKDF-SHA256")
    curves = ("Curve25519", "Edwards25519", "NIST-P256", "secp256r1", "Ristretto255", "Goldilocks-448")
    for i in range(per_domain):
        ciph = ciphers[i % len(ciphers)]
        crv = curves[(i * 2) % len(curves)]
        rfc = 7539 + (i * 17) % 1900
        key_bits = 128 if (i % 3 == 0) else (256 if (i % 3 == 1) else 384)
        nonce_b = 12 if "GCM" in ciph or "ChaCha" in ciph else 16
        cid = f"crypto:protocol:{ciph.lower().replace('-', '_')}:spec_{i:04d}"
        p_ent = f"entity:crypto:protocol:spec_{i:04d}"
        c_ent = f"entity:crypto:primitive:{ciph.lower()}"
        g_ent = f"entity:crypto:group:{crv.lower()}"
        summary = (
            f"Cryptographic profile {cid} specifies {ciph} instantiated over {crv} with {key_bits}-bit security, "
            f"{nonce_b}-byte domain-separated nonce, constant-time scalar multiplication, and fail-closed signature verification per RFC {rfc}."
        )
        triples = (
            (p_ent, "crypto:uses_primitive", c_ent),
            (p_ent, "crypto:over_group", g_ent),
            (p_ent, "crypto:security_level_bits", f"entity:bits:{key_bits}"),
            (c_ent, "crypto:requires_property", "entity:crypto:constant_time_execution"),
        )
        records.append(
            PlateRecord(
                concept_id=cid,
                text=f"cryptography protocol {ciph} {crv} rfc {rfc} key {key_bits} constant time signature verification {i:04d}",
                payload={
                    "concept_id": cid,
                    "domain": "cryptography",
                    "primitive": ciph,
                    "group": crv,
                    "rfc": rfc,
                    "security_bits": key_bits,
                    "nonce_bytes": nonce_b,
                    "fail_closed": True,
                    "summary": summary,
                    "invariant": "verify_payload(envelope, allowlist=Allowlist(trusted_dids)) must reject empty or unauthenticated DID sets.",
                },
                domain="cryptography",
                triples=triples,
            )
        )

    primes = (17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97, 101, 103, 107, 109, 113)
    theorems = ("Euler totient", "Fermat little", "Chinese Remainder", "Bezout identity", "Quadratic reciprocity", "Hensel lifting")
    for i in range(per_domain):
        p = primes[i % len(primes)]
        q = primes[(i * 7 + 3) % len(primes)]
        if p == q:
            q = primes[(i + 1) % len(primes)]
        n_mod = p * q
        phi_n = (p - 1) * (q - 1)
        thm = theorems[i % len(theorems)]
        cid = f"math:number_theory:lemma_{i:04d}"
        l_ent = f"entity:math:lemma:{i:04d}"
        t_ent = f"entity:math:theorem:{thm.lower().replace(' ', '_')}"
        summary = (
            f"Lemma {i:04d} applies {thm} theorem over semiprime modulus n = {p} * {q} = {n_mod} "
            f"with Euler totient phi(n) = {phi_n}; every unit a with gcd(a, {n_mod}) == 1 satisfies pow(a, {phi_n}, {n_mod}) == 1."
        )
        triples = (
            (l_ent, "math:applies_theorem", t_ent),
            (l_ent, "math:prime_factor", f"entity:math:prime:{p}"),
            (l_ent, "math:prime_factor", f"entity:math:prime:{q}"),
            (t_ent, "math:in_field", "entity:math:field:number_theory"),
        )
        records.append(
            PlateRecord(
                concept_id=cid,
                text=f"number theory lemma {i:04d} {thm} prime {p} {q} modulus {n_mod} totient {phi_n} gcd modular inverse",
                payload={
                    "concept_id": cid,
                    "domain": "number_theory",
                    "theorem": thm,
                    "p": p,
                    "q": q,
                    "modulus": n_mod,
                    "phi": phi_n,
                    "proof_sketch": f"Since gcd({p}, {q}) = 1, Z_{n_mod}* is isomorphic to Z_{p}* x Z_{q}* of order {phi_n}.",
                    "summary": summary,
                },
                domain="number_theory",
                triples=triples,
            )
        )

    subsystems = ("mmap_pager", "ring_buffer", "merkle_dag", "ast_verifier", "hlc_clock", "frame_codec")
    for i in range(per_domain):
        sub = subsystems[i % len(subsystems)]
        cap = 64 * (1 + (i % 16))
        cid = f"code:python:{sub}:fn_{i:04d}"
        fn_name = f"verify_{sub}_{i:04d}"
        code_src = (
            f"def {fn_name}(items: list[int], limit: int = {cap}) -> tuple[bool, int]:\n"
            f"    \"\"\"Deterministic bounded-memory invariant check for {sub} batch {i:04d}.\"\"\"\n"
            f"    if limit <= 0 or len(items) > limit:\n"
            f"        return (False, 0)\n"
            f"    checksum = 0xFFFF\n"
            f"    for idx, val in enumerate(items):\n"
            f"        checksum = ((checksum << 5) ^ (val + idx + {i % 97})) & 0xFFFF\n"
            f"    return (True, checksum)\n"
        )
        f_ent = f"entity:code:python:fn:{fn_name}"
        m_ent = f"entity:code:python:module:{sub}"
        triples = (
            (f_ent, "code:defined_in_module", m_ent),
            (f_ent, "code:complexity_time", "entity:complexity:O(N)"),
            (f_ent, "code:verified_by", "entity:tool:ast_sandbox_pytest"),
            (m_ent, "code:language", "entity:lang:python3"),
        )
        records.append(
            PlateRecord(
                concept_id=cid,
                text=f"python code function {fn_name} module {sub} checksum limit {cap} deterministic ast invariant",
                payload={
                    "concept_id": cid,
                    "domain": "python_systems",
                    "module": sub,
                    "function": fn_name,
                    "limit": cap,
                    "code": code_src,
                    "summary": f"Python helper {fn_name} in {sub}.py enforces bound limit={cap} with 16-bit checksum.",
                },
                domain="python_systems",
                triples=triples,
            )
        )

    apps = ("Terminal", "CodeEditor", "FileManager", "BrowserTab", "SettingsPane", "CalendarGrid")
    roles = ("AXButton", "AXTextField", "AXMenuItem", "AXToolbar", "AXTable", "AXScrollArea")
    actions = ("AXPress", "AXConfirm", "AXShowMenu", "AXIncrement", "AXFocus")
    for i in range(per_domain):
        app = apps[i % len(apps)]
        role = roles[(i * 3) % len(roles)]
        act = actions[(i * 2) % len(actions)]
        depth = 2 + (i % 7)
        cid = f"a11y:trajectory:{app.lower()}:step_{i:04d}"
        s_ent = f"entity:a11y:step:{i:04d}"
        a_ent = f"entity:a11y:app:{app.lower()}"
        triples = (
            (s_ent, "a11y:in_application", a_ent),
            (s_ent, "a11y:target_role", f"entity:a11y:role:{role}"),
            (s_ent, "a11y:invokes_action", f"entity:a11y:action:{act}"),
            (a_ent, "a11y:pixel_capture", "entity:policy:strict_zero_pixel"),
        )
        records.append(
            PlateRecord(
                concept_id=cid,
                text=f"accessibility tree trajectory {app} {role} {act} depth {depth} zero pixel step {i:04d}",
                payload={
                    "concept_id": cid,
                    "domain": "os_a11y",
                    "application": app,
                    "role": role,
                    "action": act,
                    "tree_depth": depth,
                    "zero_pixel": True,
                    "summary": f"Zero-pixel OS A11y step {i:04d}: invoke {act} on {role} (depth={depth}) inside {app}.",
                },
                domain="os_a11y",
                triples=triples,
            )
        )

    # Shuffle deterministically so input order is genuinely unsorted!
    rng.shuffle(records)
    return records


def run_compression_benchmark(
    *,
    per_domain: int = 320,
    num_plates: int = 10,
    vector_dim: int = 512,
    codec: str = "auto",
) -> dict[str, Any]:
    """Compare (A) Unsorted global zlib/zstd vs (B) SDMEM001 v4 Coordinate Plates."""
    records = _build_mixed_real_corpus(per_domain=per_domain)
    raw_payloads = [r.payload_bytes() for r in records]
    raw_payload_blob = b"".join(raw_payloads)
    raw_payload_bytes = len(raw_payload_blob)
    raw_vector_bytes = len(records) * vector_dim * 4
    unique_triples = sorted({tr for r in records for tr in r.triples})
    raw_triples_blob = "".join(f"<{s}> <{p}> <{o}> .\n" for s, p, o in unique_triples).encode("utf-8")
    raw_triples_bytes = len(raw_triples_blob)

    # Baseline (A): Unsorted global 64 KB seekable zlib frames (apples-to-apples random-access granularity)
    # + Unsorted monolithic global zlib stream + uncompressed float32 vectors + raw N-Triples zlib
    frame_sz = 65536
    unsorted_seekable_zlib_pay = sum(
        len(zlib.compress(raw_payload_blob[i : i + frame_sz], level=6))
        for i in range(0, raw_payload_bytes, frame_sz)
    )
    unsorted_global_zlib_pay = len(zlib.compress(raw_payload_blob, level=6))
    unsorted_global_zstd_pay: int | None = None
    try:
        import zstandard as zstd

        unsorted_global_zstd_pay = len(zstd.ZstdCompressor(level=3).compress(raw_payload_blob))
    except ImportError:
        pass

    with tempfile.TemporaryDirectory(prefix="sd_v4_bench_") as td:
        root = Path(td) / "plates_v4"
        t_build0 = time.perf_counter()
        manifest = CoordinatePlateStore.build_from_records(
            root,
            records,
            num_plates=num_plates,
            vector_dim=vector_dim,
            codec=codec,
            frame_bytes=65536,
            dict_bytes=65536,
            target_compressed_gb=5.0,
            reorder_locality=True,
        )
        build_ms = round((time.perf_counter() - t_build0) * 1000.0, 2)

        # Standalone HDT compression over full deduplicated triple graph
        hdt_blob, hdt_cnt, hdt_raw_calc = encode_hdt_section(unique_triples)
        hdt_standalone_ratio = round(hdt_raw_calc / max(1, len(hdt_blob)), 3)

        # Measure real recall@5, routing latency, end-to-end query latency, frames decompressed & RAM!
        vecs = np.stack([project_coord_16k_dense(r.text, dim=vector_dim, domain=r.domain) for r in records], axis=0)
        cids = [r.concept_id for r in records]
        rng = random.Random(9911)
        q_indices = rng.sample(range(len(records)), k=min(60, len(records)))

        tracemalloc.start()
        _mem_before, _ = tracemalloc.get_traced_memory()
        with CoordinatePlateStore(root, max_open_plates=8, top_plates=2, verify_sha256_on_open=True) as store:
            route_times: list[float] = []
            query_times: list[float] = []
            max_frames_seen = 0
            max_plates_seen = 0
            recall5_target_hits = 0
            knn5_hits = 0
            total_k = 0
            self_top1_hits = 0

            for qi in q_indices:
                qv = vecs[qi]
                exact_sims = vecs @ qv
                true_top5 = {cids[int(j)] for j in np.argsort(-exact_sims)[:5]}

                t_r0 = time.perf_counter()
                routed = store.route_plates(qv, top_plates=2)
                route_times.append((time.perf_counter() - t_r0) * 1000.0)
                assert 1 <= len(routed) <= 2

                res = store.query(qv, top_k=5, top_plates=2, max_total_frames=3, use_cache=False)
                st = store.last_query_stats
                query_times.append(float(st["total_ms"]))
                max_frames_seen = max(max_frames_seen, int(st["frames_decompressed"]))
                max_plates_seen = max(max_plates_seen, len(st["plates_queried"]))
                got_cids = [h.concept_id for h in res.hits]
                if got_cids and got_cids[0] == cids[qi]:
                    self_top1_hits += 1
                if cids[qi] in got_cids:
                    recall5_target_hits += 1
                knn5_hits += len(true_top5 & set(got_cids))
                total_k += len(true_top5)

            _mem_cur, mem_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

    unsorted_seekable_ratio = round(raw_payload_bytes / max(1, unsorted_seekable_zlib_pay), 3)
    unsorted_global_ratio = round(raw_payload_bytes / max(1, unsorted_global_zlib_pay), 3)
    v4_payload_ratio = float(manifest["payload_compression_ratio"])
    v4_vector_ratio = float(manifest["vector_compression_ratio"])
    v4_hdt_ratio = float(manifest["hdt_compression_ratio"])
    v4_overall_ratio = float(manifest["overall_compression_ratio"])

    return {
        "records": len(records),
        "num_plates": num_plates,
        "active_plates": manifest["active_plates"],
        "vector_dim": vector_dim,
        "codec": manifest["codec"],
        "build_ms": build_ms,
        "raw_payload_bytes": raw_payload_bytes,
        "raw_vector_bytes": raw_vector_bytes,
        "raw_triples_bytes": raw_triples_bytes,
        "hdt_unique_triples": hdt_cnt,
        "baseline_a_seekable_zlib_bytes": unsorted_seekable_zlib_pay,
        "baseline_a_seekable_zlib_ratio": unsorted_seekable_ratio,
        "baseline_a_global_zlib_bytes": unsorted_global_zlib_pay,
        "baseline_a_global_zlib_ratio": unsorted_global_ratio,
        "baseline_a_global_zstd_bytes": unsorted_global_zstd_pay,
        "v4_compressed_payload_bytes": manifest["compressed_payload_bytes"],
        "v4_payload_ratio": v4_payload_ratio,
        "v4_vector_ratio": v4_vector_ratio,
        "v4_hdt_per_plate_ratio": v4_hdt_ratio,
        "v4_hdt_standalone_bytes": len(hdt_blob),
        "v4_hdt_standalone_ratio": hdt_standalone_ratio,
        "v4_total_disk_bytes": manifest["total_disk_bytes"],
        "v4_overall_ratio": v4_overall_ratio,
        "estimated_5gb_raw_equiv_gb": manifest["estimated_equivalent_raw_gb"],
        "recall_at_5": round(recall5_target_hits / max(1, len(q_indices)), 4),
        "knn5_overlap": round(knn5_hits / max(1, total_k), 4),
        "self_top1_recall": round(self_top1_hits / max(1, len(q_indices)), 4),
        "route_p50_ms": round(float(np.median(route_times)), 4),
        "route_p95_ms": round(float(np.percentile(route_times, 95)), 4),
        "query_p50_ms": round(float(np.median(query_times)), 4),
        "query_p95_ms": round(float(np.percentile(query_times, 95)), 4),
        "max_plates_queried": max_plates_seen,
        "max_frames_decompressed_cold": max_frames_seen,
        "peak_traced_ram_mb": round(mem_peak / (1024 * 1024), 3),
    }


def test_lossless_token_transform_all_256_byte_values_and_utf8():
    """Per-plate frequency-ordered token transform must be 100% bit-exact across arbitrary bytes & UTF-8."""
    all_bytes = bytes(range(256))
    samples = [
        all_bytes * 3,
        "SecDogie 坐标板块记忆 SDMEM001 v4 — 100% 无损恢复!\t\r\n".encode() * 5,
        b'{"concept_id":"crypto:ed25519","summary":"RFC 8032 signature verification"}\n' * 12,
        b"def check(x):\n\treturn (x & 0xFFFF) == 0\r\n" * 10,
        b"\x00\x01\x02\x08\x09\x0a\x0d\x0e\x1f\x20\x7f\x80\xff",
        b"",
    ]
    tbl, t2c = _train_plate_token_table(samples)
    assert len(tbl) > 0
    for s in samples:
        enc = _encode_with_token_table(s, t2c)
        dec = _decode_with_token_table(enc, tbl)
        assert dec == s


def test_rabitq_vector_compression_ratio_and_unbiased_accuracy():
    """1-bit FWHT RaBitQ + 2 float32 scalars delivers >25x compression with >=96% recall@5."""
    rng = np.random.default_rng(42)
    n, d = 1200, 512
    # Cohesive topical plate cluster around a unit centroid
    base = rng.standard_normal(d).astype(np.float32)
    base /= np.linalg.norm(base)
    raw_vecs = base[None, :] * 1.4 + rng.standard_normal((n, d)).astype(np.float32) * 0.55
    raw_vecs /= np.linalg.norm(raw_vecs, axis=1, keepdims=True)
    centroid = raw_vecs.mean(axis=0)
    centroid /= np.linalg.norm(centroid)

    bits_u8, scalars = rabitq_encode_residuals(raw_vecs, centroid)
    raw_bytes = raw_vecs.nbytes
    comp_bytes = centroid.nbytes + bits_u8.nbytes + scalars.nbytes
    ratio = raw_bytes / comp_bytes
    assert ratio >= 25.0, f"Expected >=25x RaBitQ vector compression at D=512, got {ratio:.2f}x"

    # Evaluate exact inner-product recall@5 on 50 random unit queries anchored near real items
    hits = 0
    for idx in range(50):
        q = raw_vecs[idx * 17] + rng.standard_normal(d).astype(np.float32) * 0.12
        q /= np.linalg.norm(q)
        exact = raw_vecs @ q
        est = rabitq_score_batch(q, centroid, bits_u8, scalars)
        true_top1 = int(np.argmax(exact))
        est_top5 = set(np.argsort(-est)[:5].tolist())
        if true_top1 in est_top5:
            hits += 1
    assert hits / 50.0 >= 0.96, f"RaBitQ top-1-in-5 recall too low: {hits}/50"


def test_hdt_bitmap_triples_compression_ratio_and_zero_decomp_queries():
    """Compact HDT front-coded dict + delta-varint SPO bitmaps achieve >=15x & exact queries."""
    triples: list[tuple[str, str, str]] = []
    for i in range(400):
        s = f"entity:knowledge:encyclopedia:concept_{i:04d}"
        triples.append((s, "rel:in_domain_category", f"entity:knowledge:domain:cat_{i % 12:02d}"))
        triples.append((s, "rel:has_prerequisite_concept", f"entity:knowledge:encyclopedia:concept_{(i * 7) % 400:04d}"))
        triples.append((s, "rel:verified_by_theorem", f"entity:knowledge:theorem:thm_{i % 25:02d}"))
        triples.append((s, "rel:references_standard", f"entity:knowledge:rfc:RFC_{7000 + (i % 40)}"))
        triples.append((s, "rel:next_in_chain", f"entity:knowledge:encyclopedia:concept_{(i + 1) % 400:04d}"))
        triples.append((s, "rel:shares_coordinate_plate", f"entity:knowledge:plate:p_{i % 16:03d}"))

    blob, count, raw_bytes = encode_hdt_section(triples)
    ratio = raw_bytes / len(blob)
    assert count == len(set(triples))
    assert ratio >= 15.0, f"Expected >=15x HDT compression, got {ratio:.2f}x ({raw_bytes} -> {len(blob)} B)"

    hdt = MmapHDTIndex(blob)
    assert hdt.n_triples == count
    # Exact SPO queries directly over compressed binary buffer
    q_s = hdt.query_spo(subject="entity:knowledge:encyclopedia:concept_0123")
    assert len(q_s) == 6
    assert (
        "entity:knowledge:encyclopedia:concept_0123",
        "rel:next_in_chain",
        "entity:knowledge:encyclopedia:concept_0124",
    ) in q_s
    q_sp = hdt.query_spo(
        subject="entity:knowledge:encyclopedia:concept_0000",
        predicate="rel:in_domain_category",
    )
    assert q_sp == [("entity:knowledge:encyclopedia:concept_0000", "rel:in_domain_category", "entity:knowledge:domain:cat_00")]
    assert hdt.query_spo(subject="entity:does_not_exist") == []

    # Multi-hop traversal for HippoRAG
    hop2 = hdt.multi_hop(["entity:knowledge:encyclopedia:concept_0000"], max_hops=2, limit=30)
    assert any(tr[0] == "entity:knowledge:encyclopedia:concept_0001" for tr in hop2)


def test_sdmem_v4_coordinate_plate_benchmark_and_bit_exact_recovery(tmp_path: Path):
    """Benchmark (A) Unsorted global zlib vs (B) SDMEM001 v4 Coordinate Plates + verify bit-exact recovery."""
    report = run_compression_benchmark(per_domain=320, num_plates=10, vector_dim=512, codec="auto")
    print("\nSDMEM001 v4 Benchmark:", json.dumps(report, indent=2))

    # Dramatic compression-ratio jump over unsorted global/seekable baseline
    assert report["v4_payload_ratio"] >= 8.0, report
    assert report["v4_payload_ratio"] > report["baseline_a_seekable_zlib_ratio"] * 1.4, report
    assert report["v4_payload_ratio"] > report["baseline_a_global_zlib_ratio"] * 1.3, report
    assert report["v4_vector_ratio"] >= 15.0, report
    assert report["v4_hdt_standalone_ratio"] >= 15.0, report
    assert report["v4_overall_ratio"] >= 15.0, report

    # Accuracy, latency & bounded RAM invariants (pure un-reranked 1-bit RaBitQ over mmap)
    assert report["recall_at_5"] >= 0.95, report
    assert report["self_top1_recall"] >= 0.75, report
    assert report["route_p50_ms"] < 0.5, report
    assert report["query_p95_ms"] < 15.0, report
    assert report["max_plates_queried"] <= 2, report
    assert report["max_frames_decompressed_cold"] <= 3, report
    assert report["peak_traced_ram_mb"] < 64.0, report

    # Verify 100% bit-exact lossless payload recovery on BOTH lzma-dict AND zlib-dict codecs!
    sample_recs = _build_mixed_real_corpus(per_domain=35)[:150]
    expected_by_cid = {r.concept_id: r.payload_bytes() for r in sample_recs}
    for codec_name in ("lzma", "zlib"):
        p_file = tmp_path / f"exact_{codec_name}.sdmem"
        ent = CoordinatePlateWriter.write_plate(
            p_file,
            sample_recs,
            plate_id=7,
            vector_dim=256,
            codec=codec_name,
            frame_bytes=16384,
            dict_bytes=32768,
        )
        with CoordinatePlateShard(p_file, expected_sha256=ent.sha256) as sh:
            assert sh.version == SDMEM_VERSION_V4
            assert sh.record_count == len(sample_recs)
            recovered: dict[str, bytes] = {}
            for r_idx in range(sh.record_count):
                raw = sh.get_payload_bytes(r_idx)
                cid = json.loads(raw.decode("utf-8"))["concept_id"]
                recovered[cid] = raw
            assert recovered == expected_by_cid
            # HDT query does NOT decompress extra frames
            sh._frame_cache.clear()
            tr_hits = sh.query_hdt(limit=5)
            assert len(tr_hits) == 5
            assert len(sh._frame_cache) == 0


def test_backward_compatibility_v1_v2_v4_and_tamper_rejection(tmp_path: Path):
    """MultiShardMemoryPool seamlessly mounts SDMEM001 v1, v2, and v4 shards and rejects tampered v4 files."""
    pkm = ProductKeyMemoryLayer(num_subkeys=8, key_dim=64, value_dim=64)
    pkm.write_text_once("legacy:v1_item", "legacy alpha signal v1", "legacy alpha", metadata={"summary": "v1 item"})
    v1_path = tmp_path / "legacy_v1.sdmem"
    e1 = pkm.save_mmap_shard(v1_path, version=SDMEM_VERSION_V1)

    pkm2 = ProductKeyMemoryLayer(num_subkeys=8, key_dim=64, value_dim=64)
    pkm2.write_text_once("legacy:v2_item", "legacy beta signal v2", "legacy beta", metadata={"summary": "v2 item"})
    v2_path = tmp_path / "legacy_v2.sdmem"
    e2 = pkm2.save_mmap_shard(v2_path, version=SDMEM_VERSION_V2)

    v4_path = tmp_path / "plate_000.sdmem"
    e4 = CoordinatePlateWriter.write_plate(
        v4_path,
        [
            PlateRecord(
                concept_id="modern:v4_item",
                text="modern gamma coordinate plate v4",
                payload={"concept_id": "modern:v4_item", "summary": "v4 plate item"},
                domain="modern",
            )
        ],
        plate_id=0,
        vector_dim=256,
    )

    pool = MultiShardMemoryPool()
    try:
        pool.mount_shard("s_v1", v1_path, expected_sha256=e1.sha256)
        pool.mount_shard("s_v2", v2_path, expected_sha256=e2.sha256)
        pool.mount_shard("s_v4", v4_path, expected_sha256=e4.sha256)
        assert len(pool) == 3
        assert any(h.concept_id == "legacy:v1_item" for h in pool.query_text("legacy alpha signal v1").hits)
        assert any(h.concept_id == "legacy:v2_item" for h in pool.query_text("legacy beta signal v2").hits)
        assert any(h.concept_id == "modern:v4_item" for h in pool.query_text("modern gamma coordinate plate v4").hits)
    finally:
        pool.close_all()

    # Flip 1 byte in v4 file -> fail-closed SHA-256 mismatch
    raw = bytearray(v4_path.read_bytes())
    raw[-10] ^= 0x01
    v4_path.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        CoordinatePlateShard(v4_path, expected_sha256=e4.sha256)


def test_genesis_compiler_5gb_manifest_resume_and_hot_plate_000_reason_query(tmp_path: Path):
    """genesis_compiler.py --target-compressed-gb 5.0 compiles resumable verified plates & powers reason_query."""
    # Feed a small JSONL including forbidden pixel fields to verify fail-closed R3 stripping!
    src_jsonl = tmp_path / "extra.jsonl"
    rows = [
        {
            "concept_id": "ext:a11y_rule",
            "domain": "os_a11y",
            "summary": "AXUIElement queries structured desktop accessibility roles without screen pixels.",
            "screenshot_b64": "SHOULD_BE_STRIPPED_BASE64_PIXELS",
            "pixels": [255, 0, 128],
            "triples": [["axuielement", "pixel_capture", "zero"]],
        },
        {
            "concept_id": "ext:python_gc",
            "domain": "python_systems",
            "summary": "CPython combines deterministic reference counting with a cyclic generational garbage collector.",
            "triples": [["cpython", "memory_management", "refcount_plus_cyclic_gc"]],
        },
    ]
    src_jsonl.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    out_dir = tmp_path / "genesis_v4"
    env_py = f"{REPO_ROOT / 'citadel'}:{REPO_ROOT / 'training'}:{REPO_ROOT / 'identity'}"
    cmd = [
        sys.executable,
        str(GENESIS_COMPILER),
        "--out-dir",
        str(out_dir),
        "--target-compressed-gb",
        "5.0",
        "--plates",
        "256",
        "--source-jsonl",
        str(src_jsonl),
        "--register-weight-manifest",
        "--verify",
        "--json",
    ]
    r1 = subprocess.run(cmd, env={"PATH": "/usr/bin:/bin", "PYTHONPATH": env_py}, capture_output=True, text=True, check=True)
    m1 = json.loads(r1.stdout)
    assert m1["format"] == "SDMEM001"
    assert m1["version"] == 4
    assert m1["num_plates"] == 256
    assert m1["target_compressed_gb"] == 5.0
    assert m1["hot_plates"] == [0]
    assert m1["written_plates"] == m1["active_plates"]
    assert m1["resumed_plates"] == 0
    assert m1["verification"]["ok"] is True
    assert (out_dir / "plate_000.sdmem").is_file()
    assert (out_dir / "weight_manifest.json").is_file()

    # Re-run with --resume -> skips 100% of SHA-256 verified plates!
    r2 = subprocess.run([*cmd, "--resume"], env={"PATH": "/usr/bin:/bin", "PYTHONPATH": env_py}, capture_output=True, text=True, check=True)
    m2 = json.loads(r2.stdout)
    assert m2["written_plates"] == 0
    assert m2["resumed_plates"] == m1["active_plates"]

    # Confirm pixel fields were stripped fail-closed from stored plate payloads (R3)
    with CoordinatePlateStore(out_dir, hot_plates=(0,)) as chk_store:
        for pid in chk_store._entries:
            sh = chk_store.open_plate(pid)
            for ri in range(sh.record_count):
                b = sh.get_payload_bytes(ri)
                assert b"SHOULD_BE_STRIPPED_BASE64_PIXELS" not in b
                assert b'"pixels"' not in b

    # Hot-mount Plate #000 and verify UnifiedFrontierReasoner.reason_query works out of the box!
    pool = MultiShardMemoryPool()
    store = pool.mount_plate_store("genesis-v4", out_dir, hot_plates=(0,), max_open_plates=8, top_plates=2)
    try:
        assert 0 in store.open_plate_ids
        reasoner = UnifiedFrontierReasoner(memory_pool=pool, node_id="plate-node")

        # 1) Factual encyclopedia query
        q_fact = reasoner.reason_query("What is the capital of France?", locale="en")
        assert q_fact.solved is True and q_fact.outcome == "grounded_recall", q_fact
        assert "Paris" in q_fact.answer, q_fact.answer
        assert "[SDMEM001:" in q_fact.answer

        # 2) Verifiable math query
        q_math = reasoner.reason_query("solve 3*x + 7 = 28", locale="en")
        assert q_math.solved is True and q_math.verified is True and q_math.outcome == "verified_symbolic"
        assert "7" in q_math.answer

        # 3) Technical cryptography / architecture queries
        q_tech = reasoner.reason_query("Ed25519 RFC 8032 signature bytes public key", locale="en")
        assert q_tech.solved is True and q_tech.outcome == "grounded_recall", q_tech
        assert "64" in q_tech.answer or "Curve25519" in q_tech.answer, q_tech.answer

        # 4) Genuinely absent query -> honest knowledge_gap + queued lookup
        q_gap = reasoner.reason_query("zyxwvut unknown quasar catalog 99991", locale="en")
        assert q_gap.solved is False and q_gap.outcome == "knowledge_gap"
        assert q_gap.answer.strip() != ""
        assert len(reasoner.pending_knowledge_gaps) >= 1
    finally:
        pool.close_all()


if __name__ == "__main__":
    rep = run_compression_benchmark(per_domain=320, num_plates=10, vector_dim=512, codec="auto")
    print(json.dumps(rep, indent=2))
