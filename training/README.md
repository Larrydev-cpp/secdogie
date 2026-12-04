# SecDogie Offline Training & Self-Play Package (`training/`)

> **Strict Separation**: This package is for offline GPU/CPU cluster pretraining and idle multi-node self-play ONLY. It is never bundled into the lightweight `secdogie-studio` runtime installer and imports zero third-party pretrained weights.

## Components

1. **`etl_corpus.py` (Phase D.1)**: High-density corpus ETL for `nvidia/OpenCodeReasoning-2`, `bigcode/the-stack-v2` (with `CodeGraph` cross-file AST subgraph extraction), `project-numina/NuminaMath-LEAN`, `nvidia/OpenMathReasoning`, `TextbookReasoning` / `OpenStax`, and classical aphorisms. Every record is strictly gated by `citadel`'s `CorpusGate` (zero chitchat).
2. **`train_peer_sdt158.py` (Phase D.2)**: 1.58-bit Straight-Through Estimator (STE) QAT trainer with FP32 shadow weights, absmean ternary forward quantization (`{-1, 0, +1}`), PEER Product Key expert training, and PowerInfer hot/cold frequency profiling (PyTorch GPU auto-accelerated when installed; deterministic pure-NumPy engine built in).
3. **`export_sdt158_v2.py` (Phase D.3)**: Exports trained checkpoints into `SDT158 v2` (5-in-1 + block-parallel Canonical Huffman), PowerInfer NVMe `mmap` slabs (`SDNVME01`), and SHA-256 release manifests, plus an offline `VerificationCodeBuilder` pass@1 benchmark harness.
4. **`azr_self_play.py` (Phase E)**: Absolute Zero Reasoner (AZR) Proposer + Solver verifiable self-play loop with real `ast.parse`/`py_compile`/`pytest` sandbox rewards, `DistributedVTECoordinator` multi-node idle scheduling, 152-byte `ConcreteTrace` macro-skill precipitation, single-Hub Ed25519 evolution lock, and dual-exam regression rollback.

## Quick Run

```bash
pip install -e identity -e citadel -e training
pytest training/tests -q
```
