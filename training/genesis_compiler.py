#!/usr/bin/env python3
"""SDMEM001 v4 Coordinate-Plate Genesis Compiler (``training/genesis_compiler.py``).

Compiles high-density first-principles knowledge streams (encyclopedia facts,
formal math, cryptography, Python/systems code, zero-pixel OS A11y specs, and
structured HDT triples) into a resumable, SHA-256 verified **SDMEM001 v4
Coordinate-Plate** store (default ``--target-compressed-gb 5.0``, ``P=256`` plates)
packing **10x–30x+ equivalent raw high-density knowledge** while keeping query
latency ``< 15 ms`` and resident RAM ``< 64 MB``.

**Plate #000** (``plate_000.sdmem``) is reserved as the immediately hot-mounted
core plate (foundational world facts, math/cryptography invariants, and systems
code primitives) so ``UnifiedFrontierReasoner.reason_query()`` answers factual,
math, and technical queries out of the box with zero third-party pretrained
weights (R1), zero regexes in ``citadel/`` (R2), zero pixels (R3), and zero
cloud plaintext (R6).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

# Allow running directly via `python3 training/genesis_compiler.py` without installing editable wheels
_REPO_ROOT = Path(__file__).resolve().parents[1]
for _pkg_dir in (_REPO_ROOT / "citadel", _REPO_ROOT / "training"):
    _s = str(_pkg_dir)
    if _pkg_dir.is_dir() and _s not in sys.path:
        sys.path.insert(0, _s)

from secdogie_citadel.cortex.corpus import SEED_HIGH_DENSITY_CORPUS  # noqa: E402
from secdogie_citadel.cortex.memory_layer import (  # noqa: E402
    DEFAULT_PLATE_COUNT,
    DEFAULT_V4_DICT_BYTES,
    DEFAULT_V4_FRAME_BYTES,
    DEFAULT_V4_VECTOR_DIM,
    SDMEM_VERSION_V4,
    CoordinatePlateStore,
    MultiShardMemoryPool,
    PlateRecord,
    sha256_file_streaming,
)

# Fail-closed pixel field keys stripped on all incoming JSONL records (Red Line R3)
_FORBIDDEN_PIXEL_KEYS: frozenset[str] = frozenset(
    {
        "screenshot",
        "screenshots",
        "screenshot_b64",
        "image",
        "images",
        "image_bytes",
        "pixels",
        "frame_rgb",
        "png_b64",
        "jpg_b64",
        "bitmap",
    }
)
_CODE_EXTS: frozenset[str] = frozenset({".py", ".pyi", ".rs", ".go", ".c", ".h", ".cpp", ".hpp", ".js", ".mjs", ".ts", ".swift"})
_DOC_EXTS: frozenset[str] = frozenset({".md", ".rst", ".txt"})
_SKIP_DIRS: frozenset[str] = frozenset({".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build", "target"})
_SECRET_SUFFIXES: tuple[str, ...] = (".env", ".pem", ".key", ".p12", ".pfx", ".secret", ".token")

DEFAULT_TARGET_COMPRESSED_GB = 5.0


def _strip_pixels(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_pixels(v) for k, v in obj.items() if str(k).lower() not in _FORBIDDEN_PIXEL_KEYS}
    if isinstance(obj, list):
        return [_strip_pixels(x) for x in obj]
    return obj


def _make_record(
    concept_id: str,
    domain: str,
    summary: str,
    *,
    keywords: str = "",
    triples: Sequence[tuple[str, str, str]] = (),
    extra: dict[str, Any] | None = None,
) -> PlateRecord:
    payload: dict[str, Any] = {
        "concept_id": concept_id,
        "domain": domain,
        "summary": summary,
    }
    if extra:
        payload.update(extra)
    if triples:
        payload["triples"] = [list(t) for t in triples]
    index_text = f"{concept_id.replace(':', ' ').replace('_', ' ')} {summary} {keywords}".strip()
    return PlateRecord(
        concept_id=concept_id,
        text=index_text,
        payload=payload,
        domain=domain,
        triples=tuple((str(s), str(p), str(o)) for s, p, o in triples),
    )


def build_core_hot_plate_records() -> list[PlateRecord]:
    """Build curated Plate #000 records (encyclopedia facts + math/crypto + systems code + HDT triples)."""
    records: list[PlateRecord] = []

    # 1. Core geography / world encyclopedia facts + HDT triples
    capitals: tuple[tuple[str, str, str], ...] = (
        ("france", "Paris", "Europe"),
        ("japan", "Tokyo", "Asia"),
        ("china", "Beijing", "Asia"),
        ("germany", "Berlin", "Europe"),
        ("united_kingdom", "London", "Europe"),
        ("united_states", "Washington, D.C.", "North America"),
        ("italy", "Rome", "Europe"),
        ("spain", "Madrid", "Europe"),
        ("canada", "Ottawa", "North America"),
        ("brazil", "Brasilia", "South America"),
        ("australia", "Canberra", "Oceania"),
        ("india", "New Delhi", "Asia"),
        ("south_korea", "Seoul", "Asia"),
        ("mexico", "Mexico City", "North America"),
        ("egypt", "Cairo", "Africa"),
        ("netherlands", "Amsterdam", "Europe"),
        ("switzerland", "Bern", "Europe"),
        ("sweden", "Stockholm", "Europe"),
        ("norway", "Oslo", "Europe"),
        ("singapore", "Singapore", "Asia"),
    )
    for country, capital, continent in capitals:
        pretty_country = country.replace("_", " ").title()
        records.append(
            _make_record(
                f"geo:capital:{country}",
                "geography",
                f"The capital of {pretty_country} is {capital}, located in {continent}.",
                keywords=f"capital {pretty_country} {capital} {continent} country city",
                triples=(
                    (country, "capital_of_country", capital.lower()),
                    (country, "has_capital", capital),
                    (country, "located_in", continent),
                ),
            )
        )

    # 2. Fundamental physics, chemistry & astronomy invariants
    science_facts: tuple[tuple[str, str, str, tuple[tuple[str, str, str], ...]], ...] = (
        (
            "physics:speed_of_light",
            "physics",
            "The speed of light in vacuum c is exactly 299,792,458 meters per second (m/s).",
            (("speed_of_light", "equals_exact", "299792458_m_s"), ("light", "speed_in_vacuum", "299792458_m_s")),
        ),
        (
            "physics:planck_constant",
            "physics",
            "Planck's constant h is exactly 6.62607015e-34 joule-seconds (J*s), linking photon energy E = h * f.",
            (("planck_constant", "equals_exact", "6.62607015e-34_J_s"), ("photon_energy", "formula", "E=h*f")),
        ),
        (
            "physics:newton_second_law",
            "physics",
            "Newton's second law states that net force equals mass times acceleration: F = m * a (or dp/dt).",
            (("newton_second_law", "formula", "F=m*a"), ("force", "si_unit", "newton")),
        ),
        (
            "physics:mass_energy",
            "physics",
            "Special relativity mass-energy equivalence states E = m * c^2 for rest mass m in vacuum.",
            (("mass_energy_equivalence", "formula", "E=m*c^2"), ("relativity", "proposed_by", "albert_einstein")),
        ),
        (
            "physics:gravity_earth",
            "physics",
            "Standard acceleration due to gravity on Earth's surface is g = 9.80665 m/s^2.",
            (("earth", "surface_gravity", "9.80665_m_s2"),),
        ),
        (
            "chem:water",
            "chemistry",
            "Water has chemical formula H2O, molar mass 18.015 g/mol, freezing point 0 C, and boiling point 100 C at 1 atm.",
            (("water", "chemical_formula", "H2O"), ("water", "boiling_point_1atm", "100_C")),
        ),
        (
            "chem:avogadro",
            "chemistry",
            "The Avogadro constant N_A is exactly 6.02214076e23 entities per mole.",
            (("avogadro_constant", "equals_exact", "6.02214076e23_mol-1"),),
        ),
        (
            "chem:carbon_atomic_number",
            "chemistry",
            "Carbon (symbol C) has atomic number 6 and forms four covalent bonds.",
            (("carbon", "atomic_number", "6"), ("carbon", "symbol", "C")),
        ),
        (
            "astro:solar_system_planets",
            "astronomy",
            "Earth is the third planet from the Sun, orbiting at roughly 1 AU (149,597,870.7 km).",
            (("earth", "orbits", "sun"), ("earth", "distance_from_sun", "1_AU")),
        ),
        (
            "bio:dna_structure",
            "biology",
            "DNA (deoxyribonucleic acid) forms a double helix with complementary base pairs A-T and G-C.",
            (("dna", "structure", "double_helix"), ("dna", "base_pairs", "A-T_and_G-C")),
        ),
    )
    for cid, dom, summary, trs in science_facts:
        records.append(_make_record(cid, dom, summary, triples=trs))

    # 3. Formal mathematics & number theory primitives
    math_facts: tuple[tuple[str, str, str, tuple[tuple[str, str, str], ...]], ...] = (
        (
            "math:euler_theorem",
            "number_theory",
            "Euler's theorem: if gcd(a, n) = 1, then a^phi(n) == 1 (mod n), where phi(n) is Euler's totient function.",
            (("euler_theorem", "requires", "gcd(a,n)=1"), ("euler_theorem", "congruence", "a^phi(n)=1_mod_n")),
        ),
        (
            "math:fermat_little",
            "number_theory",
            "Fermat's little theorem: for prime p and integer a not divisible by p, a^(p-1) == 1 (mod p).",
            (("fermat_little_theorem", "requires", "prime_p"), ("fermat_little_theorem", "congruence", "a^(p-1)=1_mod_p")),
        ),
        (
            "math:crt",
            "number_theory",
            "Chinese Remainder Theorem (CRT): pairwise coprime moduli m_i admit a unique solution modulo prod(m_i).",
            (("crt", "requires", "pairwise_coprime_moduli"), ("crt", "guarantees", "unique_solution_mod_product")),
        ),
        (
            "math:bezout_identity",
            "number_theory",
            "Bezout's identity: for nonzero integers a and b, there exist integers x, y such that a*x + b*y = gcd(a, b).",
            (("bezout_identity", "computed_by", "extended_euclidean_algorithm"),),
        ),
        (
            "math:fundamental_arithmetic",
            "number_theory",
            "Fundamental theorem of arithmetic: every integer n > 1 factors uniquely into primes up to order.",
            (("prime_factorization", "property", "unique_up_to_order"),),
        ),
        (
            "math:pythagorean",
            "mathematics",
            "Pythagorean theorem: in a right triangle with legs a, b and hypotenuse c, a^2 + b^2 = c^2.",
            (("pythagorean_theorem", "formula", "a^2+b^2=c^2"),),
        ),
        (
            "math:euler_identity",
            "mathematics",
            "Euler's identity connects five fundamental constants: e^(i * pi) + 1 = 0.",
            (("euler_identity", "formula", "e^(i*pi)+1=0"),),
        ),
        (
            "math:gauss_sum",
            "mathematics",
            "The sum of the first n positive integers is n * (n + 1) / 2.",
            (("gauss_sum", "formula", "n*(n+1)/2"),),
        ),
        (
            "math:euler_prime_poly",
            "number_theory",
            "Euler's polynomial n^2 + n + 41 is prime for integers 0 <= n <= 39, falsified at n = 40 (1681 = 41 * 41).",
            (("euler_polynomial", "counterexample", "n=40_gives_1681=41^2"),),
        ),
    )
    for cid, dom, summary, trs in math_facts:
        records.append(_make_record(cid, dom, summary, triples=trs))

    # 4. Cryptography, algorithms, Python systems & SecDogie architecture primitives
    tech_facts: tuple[tuple[str, str, str, tuple[tuple[str, str, str], ...]], ...] = (
        (
            "crypto:rsa_modinv",
            "cryptography",
            "RSA key generation selects private exponent d = e^(-1) mod phi(n) so (m^e)^d == m (mod n) for n = p * q.",
            (("rsa", "private_exponent", "modinv(e,phi(n))"), ("rsa", "based_on", "euler_theorem")),
        ),
        (
            "crypto:ed25519",
            "cryptography",
            "Ed25519 (RFC 8032) produces deterministic 64-byte EdDSA signatures over Curve25519 with 32-byte public keys.",
            (("ed25519", "rfc", "RFC_8032"), ("ed25519", "signature_bytes", "64"), ("ed25519", "pubkey_bytes", "32")),
        ),
        (
            "crypto:blake2b",
            "cryptography",
            "BLAKE2b (RFC 7693) is a fast cryptographic hash supporting 1..64 byte digests and 16-byte personalization salts.",
            (("blake2b", "rfc", "RFC_7693"), ("blake2b", "used_by", "SDMEM001")),
        ),
        (
            "crypto:sha256",
            "cryptography",
            "SHA-256 produces a 256-bit (32-byte, 64 hex char) cryptographic digest used to verify SDMEM001 shard integrity.",
            (("sha256", "digest_bits", "256"), ("sha256", "verifies", "SDMEM001")),
        ),
        (
            "crypto:crc16_ccitt",
            "cryptography",
            "CRC-16-CCITT uses polynomial 0x1021 and initial value 0xFFFF; check value for ASCII '123456789' is 0x29B1.",
            (("crc16_ccitt", "polynomial", "0x1021"), ("crc16_ccitt", "check_123456789", "0x29B1")),
        ),
        (
            "algo:binary_search",
            "algorithms",
            "Binary search finds a target key in a sorted array of N items in O(log N) comparisons and O(1) extra space.",
            (("binary_search", "time_complexity", "O(log_N)"), ("binary_search", "requires", "sorted_array")),
        ),
        (
            "algo:dijkstra",
            "algorithms",
            "Dijkstra's algorithm computes shortest paths with non-negative edge weights in O((V + E) log V) with a binary heap.",
            (("dijkstra", "time_complexity", "O((V+E)_log_V)"), ("dijkstra", "requires", "non_negative_weights")),
        ),
        (
            "algo:rabitq",
            "algorithms",
            "RaBitQ quantizes normalized centroid residuals after randomized Hadamard rotation to 1 bit plus 2 float32 correction scalars.",
            (("rabitq", "bits_per_dim", "1"), ("rabitq", "transform", "walsh_hadamard")),
        ),
        (
            "algo:hdt_triples",
            "algorithms",
            "HDT (Header-Dictionary-Triples) stores RDF graphs via a front-coded term dictionary and delta-varint SPO bitmaps.",
            (("hdt", "dictionary", "front_coded"), ("hdt", "triples_encoding", "delta_varint_bitmap")),
        ),
        (
            "py:mmap",
            "python_systems",
            "Python's mmap.mmap maps files read-only into virtual memory so multi-GB shards page on demand with minimal RAM.",
            (("python_mmap", "access_mode", "ACCESS_READ"), ("python_mmap", "avoids", "full_file_heap_copy")),
        ),
        (
            "py:ast_parse",
            "python_systems",
            "Python's ast.parse converts source code into a typed Abstract Syntax Tree for deterministic static verification without eval.",
            (("python_ast", "avoids", "eval"), ("python_ast", "used_for", "symbolic_verification")),
        ),
        (
            "py:dict_complexity",
            "python_systems",
            "Python dict uses open-addressing compact hash tables providing O(1) average lookup/insert and preserving insertion order.",
            (("python_dict", "lookup_complexity", "O(1)_average"), ("python_dict", "order", "insertion_ordered")),
        ),
        (
            "secdogie:identity",
            "architecture",
            "SecDogie is a local-first Artificial Life Intelligence (ALI) built from first principles with zero pretrained weights and zero pixels.",
            (("secdogie", "paradigm", "artificial_life_intelligence"), ("secdogie", "privacy", "local_first_zero_pixel")),
        ),
        (
            "secdogie:sdmem_v4",
            "architecture",
            "SDMEM001 v4 Coordinate-Plate Memory partitions knowledge into P Voronoi plates with Morton/LSH locality, 1-bit RaBitQ vectors, HDT triples, and 64 KB seekable dictionary frames.",
            (("sdmem001_v4", "vector_layer", "rabitq_1bit"), ("sdmem001_v4", "graph_layer", "hdt_bitmap_triples")),
        ),
        (
            "secdogie:anchor_30b",
            "architecture",
            "Each HippocampalAnchor is exactly 30 bytes: 16B 8-level RVQ 16K coordinate, 6B HLC causal epoch, 4B version, 2B flags, and 2B CRC-16-CCITT.",
            (("hippocampal_anchor", "size_bytes", "30"), ("hippocampal_anchor", "integrity", "crc16_ccitt")),
        ),
        (
            "secdogie:merkle_dag",
            "architecture",
            "SecDogie's Merkle-DAG merges 30B anchors commutatively and idempotently across offline peers using Hybrid Logical Clocks (HLC).",
            (("merkle_dag", "uses", "hlc_clock"), ("merkle_dag", "property", "commutative_idempotent")),
        ),
        (
            "secdogie:os_a11y",
            "os_a11y",
            "SecDogie perceives applications strictly via structured zero-pixel OS Accessibility trees (AXUIElement / UIA / AT-SPI2).",
            (("os_a11y", "pixel_capture", "strictly_zero"),),
        ),
    )
    for cid, dom, summary, trs in tech_facts:
        records.append(_make_record(cid, dom, summary, triples=trs))

    # 5. Reuse canonical first-party SEED_HIGH_DENSITY_CORPUS entries
    for idx, entry in enumerate(SEED_HIGH_DENSITY_CORPUS):
        cid = entry.entry_id or f"seed:{entry.category}:{idx:03d}"
        body = (entry.content or entry.spec or "").strip().replace("\n", " ")
        title = (entry.title or "").strip()
        summary = f"{title}: {body}" if (title and body) else (body or title)
        summary = summary[:480]
        if not summary:
            continue
        kw = " ".join(str(t) for t in (entry.tags or ()))
        records.append(
            _make_record(
                cid,
                str(entry.category),
                summary,
                keywords=kw,
                triples=((cid, "in_category", str(entry.category)),),
            )
        )

    return records


def iter_jsonl_plate_records(paths: Sequence[Path], *, max_records: int = 0) -> Iterable[PlateRecord]:
    """Stream JSONL records with fail-closed zero-pixel field stripping (R3)."""
    emitted = 0
    for p in paths:
        with p.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                raw = line.strip()
                if not raw:
                    continue
                obj = _strip_pixels(json.loads(raw))
                if not isinstance(obj, dict):
                    continue
                cid = str(obj.get("concept_id") or obj.get("id") or f"{p.stem}:{line_no}")
                dom = str(obj.get("domain") or obj.get("category") or "general")
                summary = str(obj.get("summary") or obj.get("text") or obj.get("content") or "").strip()
                if not summary:
                    continue
                raw_tr = obj.get("triples") or ()
                triples: list[tuple[str, str, str]] = []
                for tr in raw_tr:
                    if isinstance(tr, (list, tuple)) and len(tr) == 3:
                        triples.append((str(tr[0]), str(tr[1]), str(tr[2])))
                yield PlateRecord(
                    concept_id=cid,
                    text=f"{cid} {summary}",
                    payload=obj,
                    domain=dom,
                    triples=tuple(triples),
                )
                emitted += 1
                if max_records > 0 and emitted >= max_records:
                    return


def iter_local_dir_plate_records(roots: Sequence[Path], *, max_records: int = 0) -> Iterable[PlateRecord]:
    """Stream authorized local code/doc files into chunked ``PlateRecord``s (zero secrets/pixels)."""
    emitted = 0
    for root in roots:
        r_path = Path(root).resolve()
        if not r_path.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(r_path):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
            for fn in sorted(filenames):
                low = fn.lower()
                if any(low.endswith(suf) for suf in _SECRET_SUFFIXES):
                    continue
                fp = Path(dirpath) / fn
                ext = fp.suffix.lower()
                if ext not in _CODE_EXTS and ext not in _DOC_EXTS:
                    continue
                try:
                    txt = fp.read_text(encoding="utf-8", errors="ignore").strip()
                except OSError:
                    continue
                if not txt:
                    continue
                rel = fp.relative_to(r_path).as_posix()
                dom = "code" if ext in _CODE_EXTS else "docs"
                for c_idx in range(0, len(txt), 1200):
                    chunk = txt[c_idx : c_idx + 1200].strip()
                    if len(chunk) < 24:
                        continue
                    cid = f"file:{rel}#c{c_idx // 1200}"
                    yield _make_record(
                        cid,
                        dom,
                        chunk[:320],
                        keywords=rel.replace("/", " "),
                        triples=((f"file:{rel}", "has_domain", dom),),
                        extra={"path": rel, "chunk_index": c_idx // 1200, "text": chunk},
                    )
                    emitted += 1
                    if max_records > 0 and emitted >= max_records:
                        return


FRONTIER_PYRAMID_RATIOS: dict[int, float] = {
    1: 0.03,  # Tier 1 · Low (basic arithmetic/axioms/single-step facts)
    2: 0.10,  # Tier 2 · Low-Mid (linear/multi-var equations, single-function syntax)
    3: 0.27,  # Tier 3 · Mid (rationals/variance/geometry, multi-module code)
    4: 0.38,  # Tier 4 · High (competition math, multi-file debugging, crypto/protocol invariants)
    5: 0.22,  # Tier 5 · Ultra-High (open frontier conjectures, formal theorem proving, extremal constructions)
}
assert abs(sum(FRONTIER_PYRAMID_RATIOS.values()) - 1.0) < 1e-9

_TIER5_DOMAINS: frozenset[str] = frozenset(
    {"formal_proof", "theorem_proving", "lean4", "z3", "open_frontier", "extremal", "research_station"}
)
_TIER4_DOMAINS: frozenset[str] = frozenset(
    {"cryptography", "crypto", "protocol", "olympiad", "competition_math", "systems_debug", "security", "number_theory"}
)
_TIER3_DOMAINS: frozenset[str] = frozenset(
    {"code", "python", "algorithms", "geometry", "statistics", "probability", "physics", "chemistry", "docs"}
)
_TIER2_DOMAINS: frozenset[str] = frozenset({"algebra", "equations", "syntax", "grammar", "intro_code"})


def classify_curriculum_tier(record: PlateRecord) -> int:
    """Assign a deterministic 1..5 difficulty tier for ``--curriculum frontier-pyramid``."""
    payload = record.payload if isinstance(record.payload, dict) else {}
    explicit = payload.get("difficulty_tier") or payload.get("tier") or payload.get("curriculum_tier")
    if explicit is not None:
        try:
            t_int = int(explicit)
            if 1 <= t_int <= 5:
                return t_int
        except (TypeError, ValueError):
            pass

    dom = str(record.domain or payload.get("domain") or "").strip().lower()
    txt = str(record.text or "").lower()
    n_triples = len(record.triples)

    if dom in _TIER5_DOMAINS or any(
        tok in txt for tok in ("theorem", "lean4", "smt2", "conjecture", "pareto frontier", "ramsey", "golomb", "sidon")
    ):
        return 5
    if dom in _TIER4_DOMAINS or any(
        tok in txt
        for tok in ("ed25519", "invariant", "counterexample", "byzantine", "merkle", "replay", "threshold", "olympiad")
    ):
        return 4
    if dom in _TIER3_DOMAINS or n_triples >= 3 or len(txt) >= 260:
        return 3
    if dom in _TIER2_DOMAINS or any(tok in txt for tok in ("solve", "equation", "function", "def ", "class ")):
        return 2
    return 1


def apply_frontier_pyramid_curriculum(
    records: Sequence[PlateRecord],
    *,
    target_total: int = 0,
    seed: int = 261012,
) -> tuple[list[PlateRecord], dict[str, Any]]:
    """Filter and stratify ``records`` into the 5-tier inverted pyramid (3% / 10% / 27% / 38% / 22%).

    Maximizes intelligence density per compressed GB by capping trivial Tier-1 samples
    and concentrating capacity into Tier 3–5 multi-step, competition, crypto/protocol,
    and open-frontier formal records.
    """
    buckets: dict[int, list[PlateRecord]] = {t: [] for t in range(1, 6)}
    for rec in records:
        buckets[classify_curriculum_tier(rec)].append(rec)

    # Sort each tier deterministically by richness (triples + content length + stable hash tiebreak)
    for tier, items in buckets.items():
        items.sort(
            key=lambda r: (
                -len(r.triples),
                -len(r.text),
                hashlib.blake2b(f"{seed}:{tier}:{r.concept_id}".encode(), digest_size=8).hexdigest(),
            )
        )

    avail = {t: len(buckets[t]) for t in range(1, 6)}
    total_in = sum(avail.values())
    if total_in == 0:
        return [], {
            "mode": "frontier-pyramid",
            "target_ratios": dict(FRONTIER_PYRAMID_RATIOS),
            "input_counts": avail,
            "selected_counts": {t: 0 for t in range(1, 6)},
            "actual_ratios": {t: 0.0 for t in range(1, 6)},
            "input_total": 0,
            "selected_total": 0,
        }

    # Determine total cohort budget: if all 5 tiers have samples and target_total==0, pick the
    # largest exact-ratio cohort feasible without starving high tiers or letting Tier 1 dominate.
    if target_total > 0:
        budget = min(int(target_total), total_in)
    else:
        populated = [t for t in range(1, 6) if avail[t] > 0]
        if len(populated) == 5:
            # Largest N where every tier can supply its exact ratio share
            max_exact = min(int(avail[t] / FRONTIER_PYRAMID_RATIOS[t]) for t in range(1, 6))
            budget = max(1, min(total_in, max_exact))
        else:
            # Partial-tier corpus: preserve all Tier 3-5 while capping Tier 1 <= 5% and Tier 2 <= 15% of selected
            high_count = avail[3] + avail[4] + avail[5]
            if high_count > 0:
                budget = min(total_in, max(high_count, round(high_count / 0.87)))
            else:
                budget = total_in

    # Allocate exact quotas via largest-remainder rounding clipped to bucket availability
    raw_quotas = {t: budget * FRONTIER_PYRAMID_RATIOS[t] for t in range(1, 6)}
    quotas = {t: min(avail[t], int(raw_quotas[t])) for t in range(1, 6)}
    remaining = max(0, budget - sum(quotas.values()))
    # Distribute remainder prioritizing highest fractional deficit, preferring Tiers 4/3/5 over Tier 1
    order = sorted(
        range(1, 6),
        key=lambda t: (-(raw_quotas[t] - int(raw_quotas[t])), -FRONTIER_PYRAMID_RATIOS[t]),
    )
    for t in order:
        if remaining <= 0:
            break
        if quotas[t] < avail[t]:
            quotas[t] += 1
            remaining -= 1

    # Hard cap: if Tier 3-5 exist, Tier 1 must never exceed max(1, ceil(budget * 0.05))
    if (avail[3] + avail[4] + avail[5]) > 0:
        t1_cap = max(1, int(round(budget * 0.05))) if avail[1] > 0 and budget >= 15 else min(avail[1], quotas[1])
        quotas[1] = min(quotas[1], t1_cap)

    selected: list[PlateRecord] = []
    # Interleave high-to-low tiers deterministically so plate frames retain rich variety
    for tier in (4, 3, 5, 2, 1):
        selected.extend(buckets[tier][: quotas[tier]])

    sel_total = len(selected)
    sel_counts = {t: quotas[t] for t in range(1, 6)}
    actual_ratios = {t: round(sel_counts[t] / max(1, sel_total), 4) for t in range(1, 6)}
    report = {
        "mode": "frontier-pyramid",
        "target_ratios": dict(FRONTIER_PYRAMID_RATIOS),
        "input_counts": avail,
        "selected_counts": sel_counts,
        "actual_ratios": actual_ratios,
        "input_total": total_in,
        "selected_total": sel_total,
    }
    return selected, report


def compile_coordinate_plates(
    out_dir: str | Path,
    records: Sequence[PlateRecord] = (),
    *,
    target_compressed_gb: float = DEFAULT_TARGET_COMPRESSED_GB,
    num_plates: int = DEFAULT_PLATE_COUNT,
    vector_dim: int = DEFAULT_V4_VECTOR_DIM,
    codec: str = "auto",
    frame_bytes: int = DEFAULT_V4_FRAME_BYTES,
    dict_bytes: int = DEFAULT_V4_DICT_BYTES,
    include_core_hot_plate: bool = True,
    hot_plate_extra: Sequence[PlateRecord] = (),
    resume: bool = False,
    seed: int = 261012,
    register_weight_manifest: bool = False,
    curriculum: str = "none",
    curriculum_target: int = 0,
) -> dict[str, Any]:
    """Compile a resumable, SHA-256 verified ``SDMEM001`` v4 Coordinate-Plate store."""
    if target_compressed_gb <= 0:
        raise ValueError(f"target_compressed_gb must be positive, got {target_compressed_gb}")
    hot_recs: list[PlateRecord] = []
    if include_core_hot_plate:
        hot_recs.extend(build_core_hot_plate_records())
    if hot_plate_extra:
        hot_recs.extend(hot_plate_extra)

    curriculum_report: dict[str, Any] | None = None
    compile_records: Sequence[PlateRecord] = records
    if curriculum == "frontier-pyramid":
        compile_records, curriculum_report = apply_frontier_pyramid_curriculum(
            records,
            target_total=curriculum_target,
            seed=seed,
        )
    elif curriculum != "none":
        raise ValueError(f"Unsupported curriculum mode: {curriculum!r}")

    manifest = CoordinatePlateStore.build_from_records(
        out_dir,
        compile_records,
        num_plates=num_plates,
        vector_dim=vector_dim,
        codec=codec,
        frame_bytes=frame_bytes,
        dict_bytes=dict_bytes,
        hot_plate_records=hot_recs,
        target_compressed_gb=target_compressed_gb,
        resume=resume,
        seed=seed,
    )
    if curriculum_report is not None:
        manifest["curriculum"] = curriculum_report
        mp = Path(out_dir) / "plate_manifest.json"
        if mp.is_file():
            tmp_mp = mp.with_suffix(".json.tmp")
            tmp_mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_mp, mp)
    if register_weight_manifest:
        root = Path(out_dir)
        wm_path = root / "weight_manifest.json"
        wm: dict[str, Any] = {}
        if wm_path.is_file():
            try:
                wm = json.loads(wm_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                wm = {}
        wm["coordinate_plates_v4"] = {
            "schema": manifest["schema"],
            "format": "SDMEM001",
            "version": SDMEM_VERSION_V4,
            "manifest": "plate_manifest.json",
            "manifest_sha256": sha256_file_streaming(root / "plate_manifest.json"),
            "num_plates": manifest["num_plates"],
            "active_plates": manifest["active_plates"],
            "hot_plates": manifest["hot_plates"],
            "target_compressed_gb": manifest["target_compressed_gb"],
            "overall_compression_ratio": manifest["overall_compression_ratio"],
            "curriculum": curriculum_report or {"mode": "none"},
        }
        tmp = wm_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(wm, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, wm_path)
    return manifest


def verify_plate_manifest(path_or_manifest: str | Path) -> dict[str, Any]:
    """Fail-closed streaming SHA-256 verification across ``centroids.bin`` and all active plates."""
    p = Path(path_or_manifest)
    root, mp = (p.parent, p) if p.is_file() else (p, p / "plate_manifest.json")
    manifest = json.loads(mp.read_text(encoding="utf-8"))
    if manifest.get("format") != "SDMEM001" or int(manifest.get("version", 0)) != SDMEM_VERSION_V4:
        raise ValueError(f"Unsupported plate manifest format/version: {manifest.get('format')} v{manifest.get('version')}")
    cent_path = root / str(manifest["centroids_file"])
    got_c = hashlib.sha256(cent_path.read_bytes()).hexdigest()
    if got_c != str(manifest["centroids_sha256"]).lower():
        raise ValueError(f"centroids.bin SHA-256 mismatch: expected {manifest['centroids_sha256']}, got {got_c}")
    verified = 0
    for ent in manifest.get("plates", ()):
        fp = root / str(ent["filename"])
        got = sha256_file_streaming(fp)
        exp = str(ent["sha256"]).lower()
        if got != exp:
            raise ValueError(f"{ent['filename']} SHA-256 mismatch: expected {exp}, got {got}")
        verified += 1
    return {
        "ok": True,
        "manifest": str(mp),
        "verified_plates": verified,
        "centroids_sha256": got_c,
        "total_records": int(manifest.get("total_records", 0)),
        "total_disk_bytes": int(manifest.get("total_disk_bytes", 0)),
    }


def hot_mount_plate_store(
    path_or_manifest: str | Path,
    pool: MultiShardMemoryPool | None = None,
    *,
    store_id: str = "genesis-v4-plates",
    hot_plates: Sequence[int] = (0,),
    max_open_plates: int = 8,
    top_plates: int = 2,
) -> tuple[MultiShardMemoryPool, CoordinatePlateStore]:
    """Immediately hot-mount Plate #000 (core facts/math/code) into ``MultiShardMemoryPool``."""
    target_pool = pool if pool is not None else MultiShardMemoryPool()
    store = target_pool.mount_plate_store(
        store_id,
        path_or_manifest,
        hot_plates=hot_plates,
        max_open_plates=max_open_plates,
        top_plates=top_plates,
    )
    return target_pool, store


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile SDMEM001 v4 Coordinate-Plate Compressed Memory shards & manifest."
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for plate_XXX.sdmem & plate_manifest.json.")
    parser.add_argument(
        "--target-compressed-gb",
        type=float,
        default=DEFAULT_TARGET_COMPRESSED_GB,
        help="Target compressed store budget in GB (default: 5.0 GB).",
    )
    parser.add_argument("--plates", type=int, default=DEFAULT_PLATE_COUNT, help="Number of Voronoi Coordinate Plates P (default: 256).")
    parser.add_argument("--vector-dim", type=int, default=DEFAULT_V4_VECTOR_DIM, help="RaBitQ vector dimension (power of 2, default: 512).")
    parser.add_argument("--codec", choices=("auto", "zstd", "lzma", "zlib"), default="auto", help="Per-plate frame codec (default: auto).")
    parser.add_argument("--frame-bytes", type=int, default=DEFAULT_V4_FRAME_BYTES, help="Seekable frame target size in bytes (default: 65536).")
    parser.add_argument("--dict-bytes", type=int, default=DEFAULT_V4_DICT_BYTES, help="Per-plate dictionary budget in bytes (default: 65536).")
    parser.add_argument(
        "--curriculum",
        choices=("none", "frontier-pyramid"),
        default="none",
        help="Optional difficulty stratification curriculum (frontier-pyramid = 3%/10%/27%/38%/22% inverted pyramid).",
    )
    parser.add_argument(
        "--curriculum-target",
        type=int,
        default=0,
        help="Optional target selected record count under --curriculum frontier-pyramid (0 = maximal balanced cohort).",
    )
    parser.add_argument("--source-jsonl", type=Path, action="append", default=[], help="Optional JSONL corpus file(s) (zero-pixel filtered).")
    parser.add_argument("--source-dir", type=Path, action="append", default=[], help="Optional authorized local code/doc directory.")
    parser.add_argument("--max-records", type=int, default=0, help="Optional max ingested extra records (0 = unlimited).")
    parser.add_argument("--no-core-plate", action="store_true", help="Skip curated Plate #000 hot-mount records.")
    parser.add_argument("--resume", action="store_true", help="Resume cleanly, skipping SHA-256 verified completed plates.")
    parser.add_argument("--verify", action="store_true", help="Run full streaming SHA-256 verification after compiling.")
    parser.add_argument("--register-weight-manifest", action="store_true", help="Also upsert pointer into weight_manifest.json.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable manifest summary JSON.")
    args = parser.parse_args(argv)

    extra_records: list[PlateRecord] = []
    rem = int(args.max_records) if args.max_records > 0 else 0
    if args.source_jsonl:
        for rec in iter_jsonl_plate_records(args.source_jsonl, max_records=rem):
            extra_records.append(rec)
    if args.source_dir and (args.max_records <= 0 or len(extra_records) < args.max_records):
        left = (args.max_records - len(extra_records)) if args.max_records > 0 else 0
        for rec in iter_local_dir_plate_records(args.source_dir, max_records=left):
            extra_records.append(rec)

    manifest = compile_coordinate_plates(
        args.out_dir,
        extra_records,
        target_compressed_gb=args.target_compressed_gb,
        num_plates=args.plates,
        vector_dim=args.vector_dim,
        codec=args.codec,
        frame_bytes=args.frame_bytes,
        dict_bytes=args.dict_bytes,
        include_core_hot_plate=not args.no_core_plate,
        resume=args.resume,
        register_weight_manifest=args.register_weight_manifest,
        curriculum=args.curriculum,
        curriculum_target=args.curriculum_target,
    )
    ver_info: dict[str, Any] | None = None
    if args.verify:
        ver_info = verify_plate_manifest(args.out_dir / "plate_manifest.json")

    if args.json:
        out_obj = {k: v for k, v in manifest.items() if k != "plates"}
        out_obj["plate_count_listed"] = len(manifest.get("plates", ()))
        if ver_info is not None:
            out_obj["verification"] = ver_info
        print(json.dumps(out_obj, ensure_ascii=False, indent=2))
    else:
        print(
            f"SDMEM001 v4 Coordinate Plates built in {args.out_dir}: "
            f"plates={manifest['active_plates']}/{manifest['num_plates']} (hot={manifest['hot_plates']}) · "
            f"records={manifest['total_records']} · triples={manifest['hdt_triple_count']} · "
            f"codec={manifest['codec']} · disk={manifest['total_disk_bytes']:,} B · "
            f"ratios(overall={manifest['overall_compression_ratio']:.2f}x, "
            f"payload={manifest['payload_compression_ratio']:.2f}x, "
            f"vec={manifest['vector_compression_ratio']:.2f}x, "
            f"hdt={manifest['hdt_compression_ratio']:.2f}x) · "
            f"target={manifest['target_compressed_gb']:.1f} GB "
            f"(~{manifest['estimated_equivalent_raw_gb']:.1f} GB raw eq)"
        )
    return 0


__all__ = [
    "DEFAULT_TARGET_COMPRESSED_GB",
    "FRONTIER_PYRAMID_RATIOS",
    "apply_frontier_pyramid_curriculum",
    "build_core_hot_plate_records",
    "classify_curriculum_tier",
    "compile_coordinate_plates",
    "hot_mount_plate_store",
    "iter_jsonl_plate_records",
    "iter_local_dir_plate_records",
    "main",
    "verify_plate_manifest",
]

if __name__ == "__main__":
    sys.exit(main())
