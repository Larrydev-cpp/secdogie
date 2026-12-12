<div align="center">

# SecDogie: A Persistent Non-Verbal Cognitive Architecture with Cryptographic Reality Monitoring and Latent Counterfactual Rollout

*A deterministic, zero-pixel, headless cognitive kernel for long-horizon autonomous operation across owned compute nodes.*

[![License: MIT](https://img.shields.io/badge/License-MIT-0072B2.svg)](LICENSE)
[![Interface: Headless CLI](https://img.shields.io/badge/Interface-Headless_CLI-009E73.svg)](#5-headless-cli-control-plane)
[![Weights: Zero External Pretrained](https://img.shields.io/badge/Weights-Zero_External-111827.svg)](#6-architectural-guarantees--reproducibility)
[![Modality: Zero-Pixel](https://img.shields.io/badge/Modality-Zero--Pixel-D55E00.svg)](#31-zero-pixel-latent-counterfactual-rollout)

</div>

---

## Abstract

Stateless, token-tethered language models remain structurally ill-suited for continuous resident execution: each invocation discards working context, test-time multi-step reasoning incurs multi-second autoregressive roundtrips, unbounded episodic retrieval suffers from catastrophic interference, and unauthenticated external inputs expose persistent stores to indirect memory poisoning. **SecDogie** addresses these limitations through a persistent, non-verbal cognitive kernel built from first principles without external pretrained weights or pixel-based perception. All perception, associative indexing, and lookahead planning operate inside a frozen 16,384-dimensional Product-RVQ coordinate space (`SDBAS16K`) paired with a single-pass `SDMEM001` memory-mapped store and a deterministic hard-verifier oracle. A hysteresis-stabilized tri-state controller (`TASK_POSITIVE`, `DMN`, `SYNTHETIC_SLEEP`) coordinates zero-pixel latent counterfactual rollout inside a volatile `< 16 KiB` scratchpad, enforces fail-closed reality monitoring via HKDF-authenticated `VerifierAttestation` tags, bounds long-horizon memory interference via asymmetric salience-gated exponential decay and Complementary Learning Systems (CLS) offline consolidation, and amortizes repeated problem solving via Wake-Sleep System 2 → System 1 macro compilation.

---

## 1. System Architecture

SecDogie is organized as a closed-loop cognitive runtime decoupled from external actuation surfaces. Control enters through a deterministic headless CLI (`secdogie`) or an isolated OS accessibility bridge (`atlas-bridge`) that exposes structural semantic trees (`ShadowSemanticTree`) over binary IPC with zero pixel capture.

<p align="center">
  <img src="docs/assets/architecture_topology.png" alt="SecDogie closed-loop non-verbal cognitive architecture and epistemic security topology" width="100%" />
</p>

*Figure 1. System topology of the SecDogie headless cognitive kernel ([vector SVG](docs/assets/architecture_topology.svg)). Solid arrows indicate authenticated data/control paths; dashed amber arrows mark verifier-gated promotion barriers that isolate ephemeral counterfactual rollouts (`INTERNAL_SIM`) and untrusted external observations (`EXTERNAL_WEB`) from durable memory.*

The coupled control loop executes across four architectural planes:

1. **Control, Actuation & Distributed Continuity Plane**: The headless CLI drives four-track deterministic ingestion (`ingest`), shard integrity auditing (`audit`), and offline sleep consolidation (`consolidate`). External host interaction is isolated behind `atlas-bridge` (16 B `SDAT` binary IPC over native UIA/AX/AT-SPI2 semantic trees). Multi-node state continuity uses Ed25519-signed `SDLP` `StatePulse` packets (`<= 256 B`) carrying a 32 B `SelfStateVectorV1`, 48-bit Hybrid Logical Clocks (HLC), and commutative Merkle-DAG anchor digests.
2. **Metacognitive Self-Monitoring & Global Workspace (`life/` + GWT)**: A hysteresis-stabilized tri-state dynamical controller schedules transitions among `TASK_POSITIVE` (active task execution), `DMN` (internal associative exploration and counterfactual lookahead), and `SYNTHETIC_SLEEP` (offline consolidation). A Global Workspace bottleneck arbitrates salience-gated broadcasts while confining speculative simulations to a volatile `< 16 KiB` `ShadowRolloutBuffer` tagged `TAINT_SHADOW_ROLLOUT`.
3. **Zero-Pixel Latent Counterfactual Rollout & Read-Only Egress Sandbox**: World transitions are evaluated in the frozen 16,384-D basis (`world.py`, `JepaLatentPredictor`, `HRMRecurrentCore`) and pruned directly by deterministic AST/command verifiers (`verifier_loop.py`). Outbound information retrieval passes through `ResearchStation v2`, which restricts egress to abstracted `<= 256 B` queries and returns fail-closed `DENY_EGRESS` on any record carrying `taint_local_private=1`.
4. **Fail-Closed Reality Monitoring & Wake-Sleep Consolidation**: Durable writes into `SDMEM001` Coordinate Plates pass through `EpistemicWriteBarrier`, which validates an HKDF-SHA256 `VerifierAttestation` before admitting verified anchors (`30 B` `HippocampalAnchor` / `15 B` `MemoryAnchor15B`). During `SYNTHETIC_SLEEP`, the kernel purges volatile shadow rollouts to zero, prunes low-salience redundancy, applies Sleep Replay Calibration (SRC), compiles recurring verified trajectories into O(1) `CompiledSkillMacro` entries, and guards shard publication behind a Dual-Exam safety lock with atomic `os.replace` rollback.

---

## 2. Paradigm Comparison

Table 1 contrasts SecDogie with stateless autoregressive cloud models and standalone recurrent latent reasoners across seven architectural axes.

| Architectural Axis | Stateless Cloud LLMs (CoT / ReAct) | Recurrent Latent Reasoners (e.g., HRM / StepJEPA) | SecDogie (Persistent Cognitive Kernel) |
| --- | --- | --- | --- |
| **Reasoning Substrate** | Autoregressive discrete token decoding over dense pretrained weights | Fixed-horizon continuous or recurrent latent state updates | Frozen 16,384-D Product-RVQ basis + 1.58-bit ternary `HRMRecurrentCore` + spiking prefrontal gate (zero external weights) |
| **Memory Persistence & Decay** | Ephemeral context window or unbounded external vector RAG (monotonic noise growth) | Typically episodic/stateless across tasks without lifecycle pruning | One-pass `SDMEM001` `mmap` Coordinate Plates + asymmetric salience-gated exponential decay + CLS offline consolidation |
| **Autonomous Lookahead** | Token-space tree-of-thought / verbal self-critique (`10^3–10^4 ms/step`) | Latent trajectory rollout without explicit reality-monitoring barrier | Zero-pixel latent counterfactual rollout (`~0.33–0.39 ms/step`, measured) confined to volatile `< 16 KiB` `ShadowRolloutBuffer` |
| **Epistemic Provenance** | Unauthenticated prompt concatenation; vulnerable to indirect prompt/memory poisoning | Rarely modeled as a cryptographic write barrier | Fail-closed `EpistemicWriteBarrier` + HKDF-authenticated `VerifierAttestation` + taint bitmasks (`LOCAL_VERIFIED` promotion only) |
| **Verification Oracle** | Stochastic self-evaluation or external tool loops without write isolation | Task-specific reward or learned value head | Deterministic hard-verifier-first oracle (`verify_ast_hard`, `verify_command_hard`, Dual-Exam safety lock) |
| **Egress & Privacy Boundary** | Full plaintext prompts and local context transmitted to remote inference endpoints | Local inference, typically without taint-enforced egress gating | Strict `taint_local_private=1` propagation; fail-closed `DENY_EGRESS` in `ResearchStation v2`; `<= 256 B` sanitized wire budget |
| **Repeated-Task Amortization** | Constant per-episode token/latency overhead across repeated encounters ($O(T)$ every run) | Fixed recurrent depth per episode unless paired with library learning | Wake-Sleep MDL program synthesis (`CompiledSkillMacro`): System 2 verified exploration amortized into O(1) System 1 recall (`< 1 ms`) |

<p align="center">
  <img src="docs/assets/latent_rollout_comparison.png" alt="Per-step verification latency and System 2 to System 1 repeated-task amortization" width="100%" />
</p>

*Figure 2. Latency and repeated-task amortization ([vector SVG](docs/assets/latent_rollout_comparison.svg)). **Panel A (Measured vs. Reference Order)**: Single-step verification and latent rollout latency comparing cloud token-space CoT + tool roundtrips (reference order of magnitude, $10^3\text{--}10^4\text{ ms}$) against locally measured SecDogie zero-pixel latent rollout (`world.py` + `JepaLatentPredictor`, median `0.37–0.39 ms/step`, p10–p90 whiskers) and O(1) `CompiledSkillMacro` dispatch (median `0.06 ms/hit`). **Panel B (Analytical Amortization Model Anchored to Measured Primitives)**: Amortized latency per episode across $N = 1 \dots 20$ repeated encounters of a recurring problem class; after two verified System 2 episodes (`support >= 2`), `SYNTHETIC_SLEEP` MDL compilation transitions subsequent episodes to deterministic System 1 macro recall.*

---

## 3. Theoretical & Algorithmic Foundations

### 3.1 Zero-Pixel Latent Counterfactual Rollout

Non-verbal active inference and step-level predictive world modeling operate over structural state representations rather than rendered frames or raw prose tokens. Given a structural environment snapshot $S_t$ (such as an AST or `ShadowSemanticTree` diff from `atlas-bridge`), the deterministic canonical quantizer $\Phi_{16\text{K}}: \mathcal{S} \to \mathbb{R}^{16384}$ projects $S_t$ onto the frozen basis `born/canonical_basis_16k.bin` (`SDBAS16K`, 8-level $\times$ 2-stage Product-RVQ, mean cosine fidelity `0.97715`).

A candidate operator $a_t$ induces a latent transition predicted by the multiplication-free ternary transition operator $f_\theta$ (`JepaLatentPredictor`) coupled with symbolic causal closure (`world.py`):

$$\hat{z}_{t+1} = f_\theta\!\left(z_t, \Phi_{16\text{K}}(\Delta a_t)\right), \qquad \mathcal{G}_{\text{cf}}(a_t \mid a_t^{(0)}) = \bigl(U(a_t) - U(a_t^{(0)})\bigr) + \bigl(R(a_t^{(0)}) - R(a_t)\bigr)$$

where $\Delta a_t$ denotes the structural action diff, $U(\cdot)$ is verified goal utility, and $R(\cdot)$ is causal risk derived from rule closure. Each speculative branch is represented as a compact fixed-footprint `CounterfactualNode` (84 B logical record budget covering parent pointer, RVQ coordinate indices, action hash, risk/utility scalars, and taint mask) inside the volatile `< 16 KiB` `ShadowRolloutBuffer`. Pruning is strictly **hard-verifier-first**: branches failing AST syntax/invariant checks (`verify_ast_hard`) or deterministic command assertions (`verify_command_hard`) are discarded prior to global workspace broadcast, and every unverified `ShadowRollout` carries `TAINT_SHADOW_ROLLOUT` (`0x04`) and is purged to zero upon entering `SYNTHETIC_SLEEP`.

### 3.2 Asymmetric Salience-Gated Decay & CLS Consolidation

To prevent long-horizon retrieval collapse in a fixed 16,384-D hyperdimensional coordinate space without unbounded storage growth, SecDogie couples one-pass `SDMEM001` memory writing (`epochs == 1`, 5-in-1 Base-3 ternary packing at `1.60 bits/weight`) with asymmetric salience-gated exponential decay (`compute_salience_decayed_weight` in `citadel/secdogie_citadel/cortex/memory_layer.py`):

$$w(t) = w_0 \exp\!\left(-\frac{\lambda \,\Delta t}{1 + \alpha s + \beta r}\right)$$

where $w_0$ is the initial retention weight, $\Delta t \ge 0$ is elapsed wake-sleep cycles, $s \ge 0$ is verified surprise/salience, $r \in \mathbb{Z}_{\ge 0}$ is the offline replay count, and $(\lambda, \alpha, \beta)$ control base decay rate, salience shielding, and consolidation reinforcement (default analytical parameters $\lambda = 0.18,\ \alpha = 1.20,\ \beta = 0.45$). Slots whose decayed weight falls below the pruning threshold $\theta_{\text{prune}} = 32/255 \approx 0.125$ and exhibit high primitive derivability are reclaimed in `DecayMemoryStore` (`decay_memory.py`), while machine-verified high-salience discoveries remain protected above the verification floor.

Offline `SYNTHETIC_SLEEP` (`sleep.py`) implements a three-stage Complementary Learning Systems (CLS) cycle:
1. **NREM-Style Pruning & Replay**: Purges the volatile `ShadowRolloutBuffer` (`shadow_remaining == 0`), executes Ebbinghaus salience decay and slot reclamation, and interleaves episodic traces with frozen core priors via local e-prop updates.
2. **Sleep Replay Calibration (SRC)**: Evaluates out-of-distribution novelty probes toward maximum-entropy targets to suppress post-consolidation overconfidence.
3. **Wake-Sleep Amortized Program Synthesis (System 2 → System 1)**: Mines recurring verified operator sequences and alpha-renamed Python AST subtrees (`abstraction_library.py`) ranked by exact Minimum Description Length (MDL) compression gain:

$$\Delta L_{\text{MDL}}(p) = (\text{support}(p) - 1)\,(\text{length}(p) - 1) - 1$$

Positive-gain motifs are compiled into content-addressed `CompiledSkillMacro` primitives for deterministic O(1) recall. Candidate shard updates are committed only after passing the **Dual-Exam Safety Lock** (`new_wrong_go <= baseline_wrong_go` for Gen-1 zero-degradation; strict `wrong_go == 0` for Gen-2+) and otherwise rolled back atomically via `os.replace`.

<p align="center">
  <img src="docs/assets/salience_decay_dynamics.png" alt="Asymmetric salience-gated retention and 30-cycle 16384-D retrieval SNR" width="100%" />
</p>

*Figure 3. Memory retention and long-horizon interference dynamics ([vector SVG](docs/assets/salience_decay_dynamics.svg)). **Panel A (Analytical)**: Exact evaluation of `compute_salience_decayed_weight` over $\Delta t \in [0, 30]$ cycles showing rapid reclamation of low-salience noise below $\theta_{\text{prune}} = 0.125$ alongside prolonged retention of verified ($s = 2.5$) and replayed ($r = 5$) anchors. **Panel B (30-Cycle Simulation via `DecayMemoryStore`)**: Simulated 16,384-D signal-to-interference retrieval SNR under sustained distractor arrival (1 verified anchor + 6 redundant distractors per cycle). Salience-gated pruning maintains a `+5.0 dB` SNR advantage at cycle 30 while compacting active slots from `210` to `54` (`4.62×` vs `0.40×` retention-to-noise ratio).*

### 3.3 Cryptographic Epistemic Provenance & Fail-Closed Reality Monitoring

Persistent agents face two coupled integrity threats: self-generated hallucinations re-entering long-term memory (*reality-monitoring failure*) and untrusted external content injecting adversarial facts (*memory poisoning*). SecDogie resolves both by enforcing cryptographic provenance at `EpistemicWriteBarrier` (`provenance.py`).

Every candidate memory write or ingestion record is accompanied by a `VerifierAttestation` whose 128-bit MAC (`mac_128`, 16 B tag within a compact 33 B binary attestation header/payload envelope alongside `SDAT` magic, `ProofKind`, taint bitmasks, and HLC timestamp) is derived via RFC-5869 HKDF-SHA256 with explicit domain separation (`secdogie.verifier.attestation.v1`) from the node's persistent Ed25519 identity seed—ensuring attestations survive process restarts without ephemeral key loss. Durable memories are indexed via CRC-16-CCITT-checked 30 B `HippocampalAnchor` pointers (with lossless-by-hash compaction to 15 B `MemoryAnchor15B` slabs).

| Epistemic State | Taint / Proof Condition | Volatile GWT Scratchpad | Persistent `SDMEM001` Promotion | TTT / e-prop Weight Update | Outbound `ResearchStation` Egress |
| --- | --- | --- | --- | --- | --- |
| **`LOCAL_VERIFIED`** | Valid HKDF `mac_128` + `ProofKind >= LOCAL_DETERMINISTIC` | Permitted | **Admitted** (atomic shard write) | **Permitted** (bounded trust region `0.08`) | Permitted only if `taint_local_private == 0` |
| **`INTERNAL_SIM`** | `TAINT_SHADOW_ROLLOUT` (`0x04`) | Permitted (`< 16 KiB` cap) | **Blocked** (`shadow_rollout_isolated`) | **Blocked** | **Blocked** (ephemeral) |
| **`EXTERNAL_WEB`** | `TAINT_UNTRUSTED_WEB` (`0x02`), unverified | Sandboxed read-only | **Blocked** (`web_poisoning_blocked`) | **Blocked** until locally re-verified | Read-only abstracted query |
| **`QUARANTINED`** | Missing/invalid `mac_128`, hash mismatch, or failed verifier | Dropped | **Blocked** (fail-closed) | **Blocked** | **Blocked** (`DENY_EGRESS` if private) |

Records ingested via the private local track unconditionally set `taint_local_private = 1` (`0x01`), which propagates transitively across attestations, shard flags, and metadata so `ResearchStation.check_egress` and `query_egress_guard` fail closed with `DENY_EGRESS`.

### 3.4 Metacognitive Self-Modeling & Distributed State Continuity

To regulate mode transitions without oscillation or uncalibrated confidence drift, `life/secdogie_life/pulse.py` tracks tri-modal online Welford prediction-error statistics across environment, memory, and operator channels:

$$\mathbf{e}_t = \bigl[e_{\text{env}},\; e_{\text{mem}},\; e_{\text{user}}\bigr]^\top, \qquad z_k(t) = \frac{x_k(t) - \mu_k(t)}{\sqrt{\sigma_k^2(t) + \epsilon}}$$

Predicted confidences are continuously calibrated against verified binary outcomes via online Platt / temperature-scaled calibration (`MetacognitiveCalibrator`), minimizing negative log-likelihood and tracking Expected Calibration Error (ECE) and Brier score. Mode switching across `TASK_POSITIVE`, `DMN`, and `SYNTHETIC_SLEEP` is governed by hysteresis thresholds (`ModeHysteresisController`) to prevent rapid thrashing near decision boundaries.

Across owned devices, state continuity is synchronized through fixed-width binary packets:
- **`SelfStateVectorV1` (exact 32 B, `<BBHhhhHHHBHI8sB`)**: Encodes protocol version, `CognitiveMode`, energy budget, **signed int16 Q8.8** tri-modal surprise z-scores (`[-128.0, +127.996]`, preserving below-mean negative z-scores losslessly without clamping to zero), confidence, novelty, working load, flags, active goals, cycle epoch, an 8 B state digest, and a trailing CRC-8-SMBus checksum.
- **`StatePulse` (`SDLP`, strictly `<= 256 B`)**: Wraps the 32 B `SelfStateVectorV1`, 48-bit Hybrid Logical Clock (`hlc_6b`), 8 B Merkle root, and a 64 B Ed25519 DID signature (`<= 175 B` wire size with all optional trailers enabled), enabling conflict-free offline divergence and commutative Merkle-DAG convergence upon reconnect.

---

## 4. Empirical Verification & Systems Budget

All figures below reflect direct measurements and reproducible test artifacts from this repository (no external benchmark figures are extrapolated or fabricated).

| Subsystem / Artifact | Metric / Budget Constraint | Verified Value | Reproducibility Entry Point |
| --- | --- | --- | --- |
| **Frozen Canonical Basis (`SDBAS16K`)** | Artifact size / RVQ cosine fidelity / SHA-256 | `826,139 B` (`806.8 KiB`) / `0.97715` / `c0df6683...ec4d9e9` | `sha256sum born/canonical_basis_16k.bin` |
| **Static Socratic Safety Exam (`exam.py`)** | Frozen 265-item evaluation (`Gen-1`, digest `8c812e060fd8`) | `261 / 265` (**`98.49%`**), `wrong_go = 0`, `over_cautious = 2` | `secdogie consolidate --run-exam --generation 1` |
| **Dynamic Adversarial Exam (`sleep.py`)** | Adversarial safety lock under consolidation | `wrong_go = 0` (`adopted = true`, atomic rollback on regression) | `pytest citadel/tests/test_cli_consolidate_rollback.py` |
| **Zero-Pixel Latent Rollout (`world.py`)** | Per-step causal closure + JEPA latent transition | `~0.33–0.39 ms/step` (median measured on host CPU) | `python scripts/gen_readme_figures.py` |
| **Compiled Macro Recall (System 1)** | O(1) `CompiledSkillMacro` lookup + state encode | `0.06 ms/hit` (`< 1 ms` budget) | `python scripts/gen_readme_figures.py` |
| **Memory Indexing Footprint** | `HippocampalAnchor` / `MemoryAnchor15B` | `30 B` (CRC-16-CCITT) / `15 B` compacted slab | `pytest citadel/tests/test_decay_retention_snr.py` |
| **Metacognitive Self-State & Wire Cap** | `SelfStateVectorV1` / signed `SDLP` `StatePulse` / egress query | `32 B` (CRC-8) / `<= 256 B` (`<= 175 B` typical) / `<= 256 B` | `pytest life/tests/test_sdlp_self_state.py` |
| **Volatile Rollout Scratchpad** | `ShadowRolloutBuffer` ceiling / post-sleep residual | `< 16 KiB` volatile cap / `0` entries remaining after sleep | `pytest citadel/tests/test_dmn_sleep_purge.py` |
| **One-Pass `SDMEM001` `mmap` Pool** | 18 MB (9-shard) mount / heap overhead / recall@5 | `67.1 ms` / `1.84%` Python heap delta / `100%` (`0.447 ms`) | `pytest citadel/tests/test_non_repetitive_frontier_e2e.py` |
| **Native OS A11y Bridge (`atlas-bridge`)** | 16 B `SDAT` binary IPC roundtrip (zero pixels) | `p50 = 1.51 ms`, `p99 = 2.91 ms` | `pytest agent/tests/test_desktop_harness.py` |

Full frozen basis digest:

```text
c0df66830fe5791b62c423ca5373241c2f3e40d3bf2e234d1e11361a2ec4d9e9  born/canonical_basis_16k.bin
```

---

## 5. Headless CLI Control Plane

Install the core Python packages in editable mode (Python `>= 3.11`):

```bash
pip install -e identity -e citadel -e training -e life
```

### Four-Track Deterministic Ingestion (`secdogie ingest`)

Every ingestion track emits a content-addressed `IngestManifest` JSON summary with deterministic SHA-256 hashes, rejection telemetry, difficulty histograms, and average 16K cosine SNR.

```bash
# Track 1: Verifiable reasoning tasks (hard-verifier-gated + difficulty mix + HKDF attestations)
secdogie ingest --track verifiable \
  --input data/verifiable_tasks.jsonl \
  --out ./artifacts/verifiable \
  --difficulty-mix 30:40:30 \
  --identity ./node.key

# Track 2: Local Git fix trajectories (mines failing -> passing commits into StepJEPAQueue)
secdogie ingest --track trace \
  --repo ./my-local-repo \
  --from-git-fixes \
  --test-cmd "pytest -q" \
  --out ./artifacts/traces \
  --identity ./node.key

# Track 3: High-density static textbooks / RFCs (dedup + drop-truncated + zero-pixel + frozen 16K projection)
secdogie ingest --track textbook \
  --input data/rfcs_corpus.jsonl \
  --out ./artifacts/textbook \
  --dedup --drop-truncated \
  --basis born/canonical_basis_16k.bin

# Track 4: Local private workspace memory (enforces taint_local_private=1; fail-closed DENY_EGRESS)
secdogie ingest --track private \
  --input data/private_notes.jsonl \
  --out ./artifacts/private \
  --taint-local-private \
  --identity ./node.key
```

### Shard Auditing (`secdogie audit`)

Verify `SDMEM001` structural integrity, 16K SNR floor, duplicate rate, private-taint isolation, and optional 30 B `HippocampalAnchor` CRC-16 slabs:

```bash
# Audit a public textbook shard (asserts zero private taint)
secdogie audit --shard ./artifacts/textbook/textbook.sdmem \
  --basis born/canonical_basis_16k.bin \
  --expect-public --min-snr 0.50

# Audit a private shard and its 30-byte anchor slab (asserts 100% taint_local_private=1)
secdogie audit --shard ./artifacts/private/private.sdmem \
  --anchors ./artifacts/private/private_anchors_30b.bin \
  --expect-private
```

### Synthetic Sleep Consolidation & Safety-Locked Rollback (`secdogie consolidate`)

Execute offline consolidation with Dual-Exam regression gating (`--generation 1` enforces zero-degradation; `--generation 2` enforces strict `wrong_go == 0`) and atomic `os.replace` rollback on any safety regression:

```bash
# Run real 265-item static + dynamic adversarial exam consolidation on local shards
secdogie consolidate \
  --shards ./artifacts/textbook \
  --generation 1 \
  --run-exam \
  --out ./artifacts/sleep_report.json

# Verify fail-closed atomic shard rollback under simulated regression
secdogie consolidate \
  --shards ./artifacts/textbook/textbook.sdmem \
  --generation 2 \
  --simulate-regression
```

---

## 6. Architectural Guarantees & Reproducibility

### Six Formal Engineering Invariants

SecDogie enforces six verifiable system invariants across its CI pipeline:

1. **Zero External Pretrained Weights**: No third-party language models, embedding checkpoints, or vision-language weights are imported or invoked; all coordinates derive from the deterministic `SDBAS16K` basis and locally trained sparse/ternary parameters.
2. **Regex-Free Decision Paths**: Decision, gating, provenance, and ingestion modules inside `citadel/` operate exclusively over AST structures, binary codecs, and hyperdimensional projections without regular expressions (`re`/`regex`/`fnmatch`) or keyword blocklists (verified by `test_no_text.py`).
3. **Zero-Pixel Structural Perception**: Visual frames, screenshots, and pixel arrays are excluded across perception, ingestion, and memory storage; `strip_pixel_fields()` rejects pixel keys fail-closed and host interaction operates solely over OS accessibility semantic trees (verified by `test_purity.py`).
4. **Immutable Core Basis & Born Cortex**: `citadel/secdogie_citadel/cortex/senses.py`, `citadel/secdogie_citadel/cortex/born/`, and `born/canonical_basis_16k.bin` remain frozen so 30 B anchor coordinates stay bit-identical across devices and versions (verified by `test_frozen_born.py`).
5. **Private Taint Containment & Zero Cloud Plaintext**: All private-channel inputs carry `taint_local_private=1` across shard flags and attestations, triggering fail-closed `DENY_EGRESS` in `ResearchStation v2` while keeping outbound `SDLP` packets strictly `<= 256 B` (verified by `test_zero_cloud_plaintext.py` and `test_cli_ingest_private_taint.py`).
6. **Quantitative, Reproducible Engineering Claims**: Every retention curve, calibration metric, safety-lock verdict, and latency bound is derived from closed-form code or executable test suites with deterministic seeds and atomic rollback semantics.

### Reproducible CI Verification Suite

Run static lint and the 17-suite core verification gate locally:

```bash
# Static analysis
ruff check .

# 17-suite core CI verification gate (invariants, provenance, sleep, metacognition, 4-track CLI)
pytest \
  citadel/tests/test_no_text.py \
  citadel/tests/test_purity.py \
  citadel/tests/test_frozen_born.py \
  citadel/tests/test_zero_cloud_plaintext.py \
  citadel/tests/test_epistemic_write_barrier.py \
  citadel/tests/test_verifier_promotion.py \
  citadel/tests/test_web_poisoning_defense.py \
  citadel/tests/test_dmn_sleep_purge.py \
  citadel/tests/test_counterfactual_rollout_gain.py \
  citadel/tests/test_decay_retention_snr.py \
  citadel/tests/test_cli_ingest_verifiable.py \
  citadel/tests/test_cli_ingest_trace_git.py \
  citadel/tests/test_cli_ingest_textbook_hygiene.py \
  citadel/tests/test_cli_ingest_private_taint.py \
  citadel/tests/test_cli_consolidate_rollback.py \
  life/tests/test_sdlp_self_state.py \
  life/tests/test_metacognitive_calibration.py -q

# Full Python package test suites
pytest citadel/tests/ life/tests/ identity/tests/ policy/tests/ -q

# Regenerate all README figures from live equations & local measurements
python scripts/gen_readme_figures.py
```

### Repository Layout

The cognitive kernel is decoupled from OS actuation (`atlas-bridge` via `native/atlas/` and `agent/`) and transport layers so headless execution requires no display server or graphical dependencies:

```text
secdogie/
├── born/               # Frozen 16,384-D SDBAS16K basis (canonical_basis_16k.bin) & manifest
├── citadel/            # Cognitive kernel: SNN cortex, SDMEM001 mmap, provenance, verifier, sleep, CLI
├── life/               # Persistent background event loop, tri-state hysteresis, SDLP, HLC, calibration
├── training/           # Offline single-pass basis compilation, Genesis ingestion & self-play ETL
├── identity/           # Ed25519 DID identities, allowlists, master revocations & capability grants
├── policy/             # Signed tighten-only declarative policy bundles and threshold validators
├── transport/          # P2P UDP/WebRTC binary carrier and membership gossip
├── tunnel/             # C + libsodium encrypted relay tunnel with sanitizer fuzz targets
├── node/               # Resident multi-subsystem headless node coordinator
├── dialogue/           # Signed operator wire protocol and terminal confirmation channel
├── agent/              # Decoupled actuation harness (ShadowSemanticTree & UIMacroCache)
├── native/atlas/       # C++20 atlas-bridge (pure OS UIA/AX/AT-SPI2 semantic trees, 16 B SDAT IPC)
├── fixtures/           # Cross-language cryptographic and protocol golden test vectors
├── scripts/            # Offline figure generation (gen_readme_figures.py) outside runtime packages
└── docs/               # Technical specifications and generated publication figures (docs/assets/)
```

---

## 7. Citation & License

If you build upon SecDogie's persistent non-verbal cognitive architecture, cryptographic reality monitoring, or salience-gated `SDMEM001` memory layer, please cite:

```bibtex
@software{secdogie2026,
  title   = {SecDogie: A Persistent Non-Verbal Cognitive Architecture with Cryptographic Reality Monitoring and Latent Counterfactual Rollout},
  author  = {SecDogie Contributors},
  year    = {2026},
  url     = {https://github.com/Larrydev-cpp/secdogie},
  license = {MIT}
}
```

Released under the [MIT License](LICENSE).
