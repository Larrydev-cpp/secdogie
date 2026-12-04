"""Single-Pass Non-Repetitive Streaming Memory Ingestion (``one_pass_ingest.py``).

Replaces traditional multi-epoch repeated backpropagation training with a strict
**single-pass (``epochs_used == 1``)** write pipeline across four aligned layers:

1. **Frozen 16K Global Canonical Basis**: loads and SHA-256 verifies
   ``born/canonical_basis_16k.bin`` (``SDBAS16K``) so every node writes into the exact
   same global coordinate frame.
2. **Product-Key 5-in-1 Ternary Memory Shard (``.sdmem``)**: streams verified records
   once into ``ProductKeyMemoryLayer`` and exports a SHA-256 verified read-only NVMe
   ``mmap`` shard (``MmapMemoryShard``).
3. **30-Byte Hippocampal Anchor Slab (``.sd30``)**: appends CRC-16 protected 30B index
   coordinates into ``HippocampalAnchorStore``.
4. **HippoRAG Concept Graph (``.hippo.json``)**: extracts one-pass co-occurrence and
   causal/AST dependency edges into ``HippoPPRGraph`` for single-step multi-hop PPR.

Strictly zero third-party pretrained weights, zero repeated epochs, and fail-closed
zero-pixel stripping via ``strip_pixel_fields`` for ``AgentNet`` / OS A11y trajectories
(Red Lines R1 & R3). After verifying shard + basis SHA-256, officially transitions
``RVQ16KQuantizer`` into ``AnchorEncodingMode.CORTICAL_TRAINED``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from secdogie_citadel.cortex.corpus import (
    CAT_CODE_QUADRUPLE,
    CAT_FIRST_PRINCIPLES,
    CAT_FORMAL_MATH,
    SEED_HIGH_DENSITY_CORPUS,
    CorpusEntry,
    CorpusGate,
    default_corpus_gate,
)
from secdogie_citadel.cortex.hippo_ppr import HippoPPRGraph
from secdogie_citadel.cortex.hippocampal_anchor import (
    MODALITY_CAUSAL,
    MODALITY_CODE,
    MODALITY_CONCEPT,
    MODALITY_PRINCIPLE,
    AnchorEncodingMode,
    HippocampalAnchorStore,
    RVQ16KQuantizer,
    load_canonical_basis,
)
from secdogie_citadel.cortex.memory_layer import (
    MmapMemoryShard,
    ProductKeyMemoryLayer,
    ShardManifestEntry,
)
from secdogie_citadel.cortex.ternary_core import _tokenize_coord

from .etl_corpus import extract_repo_quadruples, normalize_external_record, strip_pixel_fields


@dataclass(frozen=True)
class OnePassIngestReport:
    """Reproducible receipt produced by a single-pass (``epochs_used == 1``) ingestion run."""

    epochs_used: int
    encoding_mode: str
    basis_sha256: str
    shard_path: str
    shard_sha256: str
    shard_bytes: int
    slab_path: str
    slab_sha256: str
    slab_bytes: int
    graph_path: str
    graph_merkle_digest: str
    ingestion_sha256: str
    records_seen: int
    records_written: int
    records_rejected: int
    repo_ast_written: int
    seed_written: int
    external_written: int
    a11y_written: int
    pixel_fields_stripped: int
    graph_nodes: int
    graph_edges: int
    virtual_slots: int
    elapsed_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "epochs_used": self.epochs_used,
            "encoding_mode": self.encoding_mode,
            "basis_sha256": self.basis_sha256,
            "shard_path": self.shard_path,
            "shard_sha256": self.shard_sha256,
            "shard_bytes": self.shard_bytes,
            "slab_path": self.slab_path,
            "slab_sha256": self.slab_sha256,
            "slab_bytes": self.slab_bytes,
            "graph_path": self.graph_path,
            "graph_merkle_digest": self.graph_merkle_digest,
            "ingestion_sha256": self.ingestion_sha256,
            "records_seen": self.records_seen,
            "records_written": self.records_written,
            "records_rejected": self.records_rejected,
            "repo_ast_written": self.repo_ast_written,
            "seed_written": self.seed_written,
            "external_written": self.external_written,
            "a11y_written": self.a11y_written,
            "pixel_fields_stripped": self.pixel_fields_stripped,
            "graph_nodes": self.graph_nodes,
            "graph_edges": self.graph_edges,
            "virtual_slots": self.virtual_slots,
            "elapsed_ms": self.elapsed_ms,
        }


def _modality_for_category(category: str) -> int:
    if category == CAT_CODE_QUADRUPLE:
        return MODALITY_CODE
    if category == CAT_FORMAL_MATH:
        return MODALITY_PRINCIPLE
    if category == CAT_FIRST_PRINCIPLES:
        return MODALITY_CAUSAL
    return MODALITY_CONCEPT


def _extract_concepts(title: str, content: str, *, max_terms: int = 8) -> list[str]:
    """Deterministic zero-regex key concept extraction for one-pass HippoPPR graph linking."""
    raw = _tokenize_coord(f"{title} {content}")
    seen: set[str] = set()
    out: list[str] = []
    for tok in raw:
        clean = tok.strip().lower()
        if len(clean) < 3 or clean.isdigit():
            continue
        if clean not in seen:
            seen.add(clean)
            out.append(clean)
            if len(out) >= max_terms:
                break
    return out


def run_one_pass_ingest(
    *,
    basis_path: str | Path,
    output_dir: str | Path,
    shard_name: str = "secdogie_one_pass",
    expected_basis_sha256: str = "",
    repo_root: str | Path | None = None,
    max_repo_entries: int = 128,
    include_seed_corpus: bool = True,
    include_canonical_concepts: bool = True,
    external_records: Iterable[tuple[str, dict[str, Any]]] | None = None,
    a11y_trajectories: Iterable[dict[str, Any]] | None = None,
    num_subkeys: int = 256,
    gate: CorpusGate | None = None,
    node_id: str = "ingest-primary",
) -> tuple[OnePassIngestReport, RVQ16KQuantizer]:
    """Execute strictly single-pass (``epochs == 1``) streaming ingestion into aligned artifacts."""
    t0 = time.perf_counter()
    basis = load_canonical_basis(basis_path, expected_sha256=expected_basis_sha256)
    quantizer = RVQ16KQuantizer.from_canonical_basis(
        basis_path,
        expected_sha256=basis.file_sha256,
        mark_trained=False,
    )
    corpus_gate = gate or default_corpus_gate()
    memory = ProductKeyMemoryLayer(num_subkeys=num_subkeys, key_dim=64, value_dim=64)
    anchor_store = HippocampalAnchorStore(quantizer=quantizer)
    graph = HippoPPRGraph()

    records_seen = 0
    records_written = 0
    records_rejected = 0
    repo_ast_written = 0
    seed_written = 0
    external_written = 0
    a11y_written = 0
    pixel_fields_stripped = 0

    def _ingest_one(
        concept_id: str,
        title: str,
        content: str,
        *,
        category: str,
        source: str,
        triples: tuple[tuple[str, str, str], ...] = (),
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        nonlocal records_written
        meta = {"category": category, "source": source, "title": title}
        if extra_meta:
            meta.update(extra_meta)
        memory.write_text_once(
            concept_id,
            key_text=f"{title} {category} {content[:240]}",
            value_text=content[:512],
            metadata=meta,
        )
        anc = quantizer.encode_text(
            f"{title} {content[:320]}",
            modality=_modality_for_category(category),
            consolidation=3,
            snapshot_ver=1,
        )
        aid = anc.digest_hex()
        anchor_store.append_anchor(anc)

        if triples:
            for src_n, rel, dst_n in triples:
                graph.add_causal_triple(src_n, rel, dst_n, anchor_id=aid, origin_node=node_id)
        concepts = _extract_concepts(title, content, max_terms=6)
        if concept_id not in concepts:
            concepts = [concept_id, *concepts[:5]]
        graph.add_document_concepts(concepts, anchor_id=aid, origin_node=node_id, window=2)
        records_written += 1

    # 1. Optional frozen canonical basis concepts (256 foundation coordinates)
    if include_canonical_concepts:
        for item in basis.concepts:
            records_seen += 1
            dom = str(item.get("domain", "stem"))
            cat = (
                CAT_FORMAL_MATH
                if dom == "math"
                else CAT_CODE_QUADRUPLE
                if dom == "code_ast"
                else CAT_FIRST_PRINCIPLES
            )
            _ingest_one(
                str(item["id"]),
                str(item["label"]),
                str(item["definition"]),
                category=cat,
                source="canonical_basis_16k",
                triples=((f"domain:{dom}", "contains_axiom", str(item["id"])),),
            )

    # 2. Built-in high-density STEM & formal math seed corpus (single pass)
    if include_seed_corpus:
        for idx, entry in enumerate(SEED_HIGH_DENSITY_CORPUS):
            records_seen += 1
            cid = f"seed:{entry.category}:{idx}:{entry.title[:40]}"
            entry_src = str(getattr(entry, "source", "") or getattr(entry, "provenance", "") or "seed_high_density")
            _ingest_one(
                cid,
                entry.title,
                entry.content,
                category=entry.category,
                source=entry_src,
            )
            seed_written += 1

    # 3. Repository Python AST quadruples via deterministic CodeGraph (single pass)
    if repo_root is not None:
        quads: list[CorpusEntry] = extract_repo_quadruples(repo_root, max_entries=max_repo_entries)
        for idx, entry in enumerate(quads):
            records_seen += 1
            verdict = corpus_gate.admit(entry)
            if not verdict.accepted:
                records_rejected += 1
                continue
            cid = f"ast:{idx}:{entry.title}"
            entry_src = str(getattr(entry, "source", "") or getattr(entry, "provenance", "") or "repo_ast")
            mod_name = entry.title.split("::")[0] if "::" in entry.title else entry_src
            _ingest_one(
                cid,
                entry.title,
                entry.content,
                category=entry.category,
                source=entry_src,
                triples=((mod_name, "defines_symbol", entry.title),),
            )
            repo_ast_written += 1

    # 4. External streaming corpus records (fail-closed pixel stripping + CorpusGate)
    if external_records is not None:
        for idx, (source_id, raw) in enumerate(external_records):
            records_seen += 1
            clean_raw, stripped = strip_pixel_fields(raw)
            pixel_fields_stripped += stripped
            entry = normalize_external_record(source_id, clean_raw)
            if entry is None:
                records_rejected += 1
                continue
            verdict = corpus_gate.admit(entry)
            if not verdict.accepted:
                records_rejected += 1
                continue
            cid = f"ext:{source_id}:{idx}:{entry.title[:48]}"
            _ingest_one(
                cid,
                entry.title,
                entry.content,
                category=entry.category,
                source=source_id,
            )
            external_written += 1

    # 5. Zero-pixel OS AccessibilityTree trajectories (AgentNet / OpenGCUA / AndroidControl)
    if a11y_trajectories is not None:
        for idx, raw_traj in enumerate(a11y_trajectories):
            records_seen += 1
            clean, stripped = strip_pixel_fields(raw_traj)
            pixel_fields_stripped += stripped
            before_tree = str(clean.get("a11y_before") or clean.get("accessibility_tree") or "").strip()
            action = str(clean.get("action") or "").strip()
            after_tree = str(clean.get("a11y_after") or clean.get("next_accessibility_tree") or "").strip()
            goal = str(clean.get("goal") or clean.get("instruction") or f"a11y_step_{idx}").strip()
            if not (before_tree and action):
                records_rejected += 1
                continue
            content = f"goal={goal} | before={before_tree} -> action={action} -> after={after_tree or 'settled'}"
            cid = f"a11y:{idx}:{goal[:40]}"
            src_node = f"a11y_state:{hashlib.blake2b(before_tree.encode('utf-8'), digest_size=4).hexdigest()}"
            dst_node = f"a11y_state:{hashlib.blake2b((after_tree or 'settled').encode('utf-8'), digest_size=4).hexdigest()}"
            _ingest_one(
                cid,
                goal,
                content,
                category=CAT_FIRST_PRINCIPLES,
                source=str(clean.get("source") or "agentnet_zero_pixel"),
                triples=((src_node, f"act:{action[:32]}", dst_node),),
                extra_meta={"zero_pixel_verified": True, "stripped_fields": stripped},
            )
            a11y_written += 1

    # Persist artifacts and verify read-only mmap shard SHA-256
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    shard_path = out_dir / f"{shard_name}.sdmem"
    slab_path = out_dir / f"{shard_name}.sd30"
    graph_path = out_dir / f"{shard_name}.hippo.json"
    report_path = out_dir / f"{shard_name}.ingest_report.json"

    shard_entry: ShardManifestEntry = memory.save_mmap_shard(shard_path)
    # Fail-closed read-only mmap verification pass
    mmap_check = MmapMemoryShard(shard_path, expected_sha256=shard_entry.sha256)
    mmap_check.close()

    slab_bytes = anchor_store.save_slab(slab_path)
    slab_sha = hashlib.sha256(slab_path.read_bytes()).hexdigest()

    graph_digest = graph.merkle_digest_hex()
    graph_payload = {
        "schema_version": 1,
        "node_id": node_id,
        "merkle_digest": graph_digest,
        "node_count": len(graph),
        "edge_count": graph.edge_count,
        "edges": graph.export_edges(),
    }
    graph_path.write_text(json.dumps(graph_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Combined cryptographic commitment transitions RVQ16KQuantizer -> CORTICAL_TRAINED
    ingestion_sha = hashlib.sha256(
        f"{basis.file_sha256}:{shard_entry.sha256}:{slab_sha}:{graph_digest}".encode()
    ).hexdigest()
    quantizer.load_trained_codebooks(basis.codebooks, checkpoint_sha256=ingestion_sha)
    assert quantizer.encoding_mode is AnchorEncodingMode.CORTICAL_TRAINED

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    report = OnePassIngestReport(
        epochs_used=1,
        encoding_mode=quantizer.encoding_mode.value,
        basis_sha256=basis.file_sha256,
        shard_path=str(shard_path),
        shard_sha256=shard_entry.sha256,
        shard_bytes=shard_entry.disk_bytes,
        slab_path=str(slab_path),
        slab_sha256=slab_sha,
        slab_bytes=slab_bytes,
        graph_path=str(graph_path),
        graph_merkle_digest=graph_digest,
        ingestion_sha256=ingestion_sha,
        records_seen=records_seen,
        records_written=records_written,
        records_rejected=records_rejected,
        repo_ast_written=repo_ast_written,
        seed_written=seed_written,
        external_written=external_written,
        a11y_written=a11y_written,
        pixel_fields_stripped=pixel_fields_stripped,
        graph_nodes=len(graph),
        graph_edges=graph.edge_count,
        virtual_slots=memory.virtual_slots,
        elapsed_ms=elapsed_ms,
    )
    report_path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report, quantizer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Single-pass (epochs=1) streaming memory ingestion")
    parser.add_argument("--basis", default="born/canonical_basis_16k.bin")
    parser.add_argument("--output-dir", default="born")
    parser.add_argument("--shard-name", default="secdogie_local_00")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--max-repo-entries", type=int, default=128)
    parser.add_argument("--num-subkeys", type=int, default=256)
    args = parser.parse_args(argv)

    rep, _q = run_one_pass_ingest(
        basis_path=args.basis,
        output_dir=args.output_dir,
        shard_name=args.shard_name,
        repo_root=args.repo_root if args.repo_root else None,
        max_repo_entries=args.max_repo_entries,
        num_subkeys=args.num_subkeys,
    )
    print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
    return 0


__all__ = [
    "OnePassIngestReport",
    "main",
    "run_one_pass_ingest",
]

if __name__ == "__main__":
    raise SystemExit(main())
