# SecDogie → ALI (Artificial Life Intelligence) Architecture Blueprint (v2.1)

> **Core Positioning**: 24/7 continuous local-first Artificial Life Intelligence (`S_{t+1} = F(S_t, E_t)`) featuring a **Proactive Dialogue Stream**, **Super-Additive Multi-Node Topology**, **Trinity of Direct Understanding** (JEPA + 16K VSA One-Shot Binding + Predictive Coding), and **Zero-Pixel Real OS Accessibility-Tree ETL**.

---

## 1. Six Non-Negotiable Engineering Red Lines (CI-Enforced)

| Red Line | Invariant | Automated Guard |
|---|---|---|
| **R1** | Zero third-party pretrained weights (no BERT / Llama / GGUF); self-trained `SDT158 v2` only | `training/tests/test_training_and_azr.py` |
| **R2** | Zero regex (`re`/`regex`/`fnmatch`) or keyword blacklists on `citadel/` decision paths | `citadel/tests/test_no_text.py` |
| **R3** | Absolute zero pixel / screenshot APIs (`BitBlt`, `GetDIBits`, `DXGI`, `ScreenCaptureKit`) | `studio/tests/test_purity.py` + `strip_pixel_fields` |
| **R4** | Zero MCP hard dependency — OS-native UIA / AX / AT-SPI2 + driverless HID in `native/atlas/` | `atlas-tests` (Linux/Win/macOS/Intel) |
| **R5** | Zero kernel drivers, zero memory injection; `cortex/senses.py` & `cortex/born/` stay frozen compatible | Cross-OS CI matrix |
| **R6** | Zero cloud plaintext — `secdogie.com` fails closed HTTP 400 on `api_key` / `plaintext` / `messages` | `site-tests` |

---

## 2. Stage 1 — Proactive Dialogue Stream, Real 2-Process E2E, `secdogie.com` & macOS Swift CI

### 2.1 `life/` (`secdogie-life`) Proactive Utterance Scheduler & Real Edge Signaling
- **[`ProactiveUtteranceScheduler`](../life/secdogie_life/utterance_gate.py)**: Governs all 5 ALI proactive speaking scenarios via Information Gain / Surprise (`surprise_score >= 0.65`), Risk (`risk_score >= sure_at`), User Focus Avoidance (`DEEP_FOCUS` defers non-urgent insights until `AVAILABLE`; `RISK_THRESHOLD` & `HUMAN_CALL` break through immediately), and Cooldown Window (`cooldown_s`):
  1. DMN introspection & overnight Synthetic Sleep cross-memory causal insights (`DMN_ASSOCIATION` / `SLEEP_INSIGHT`)
  2. Offline Node 4 `Last Record` reconnect & Merkle-DAG merge briefing (`OFFLINE_RELAY_REPORT`)
  3. High-risk / deadlock interception (`RISK_THRESHOLD`)
  4. Long-horizon `GoalStack` decision fork confirmation (`GOAL_FORK_CONFIRM`)
  5. Direct human reply & topic initiation (`HUMAN_CALL`, zero LLM clichés)
- **Real 2-Process End-to-End Integration** ([`edge_bridge.py`](../life/secdogie_life/edge_bridge.py), [`test_two_process_worker_e2e.py`](../life/tests/test_two_process_worker_e2e.py)): Spawns a real local Node.js `site/worker.js` + `UserEdgeHub` Durable Object server and two separate `python -m secdogie_life` OS subprocesses (`node-hub` and `node-4-offline`) executing WebRTC SDP offer/answer handshake, `<= 256 B` StatePulse relay, true offline `Last Record` evolution, reconnect 30B binary Merkle-DAG merge (zero cloud plaintext), and durable `OFFLINE_RELAY_REPORT` event emission.
- **Resident `node/` Runtime Wiring** ([`node.py`](../node/secdogie_node/node.py)): `Node.attach_life_daemon()` + `Node.flush_proactive_events()` streams proactive utterances to authenticated operator `DialogueSession`s.

### 2.2 `secdogie.com` (`site/`) — Four-Tab Gallery Editorial Workspace
Preserves the Gallery Book-Spread Cover (warm `#FCFBF9` paper, translucent watercolor washes, fibrous hand-torn deckled edge, crisp botanical artwork, Ocean Coral aura, `中 / EN / 日`, physical water-drop refresh) and exposes 4 clean, mobile-zero-wrap tabs:
1. **Dialogue (`对话 / Stream / 対話`)**: Live **ALI Proactive Dialogue Stream** populated with background insights carrying minimal provenance stamps, Focus Avoidance toggle + deferred queue flush, inline direct replies, and honest `coral-engine.js` routing (`"hi"` never hits `Higgsfield`, `"你有病吗"` never falls into fake `"记下了"` filler).
2. **Pulse (`脉搏 / Pulse / 脈動`)**: Continuous `DMN` / `Task-Positive` / `Synthetic Sleep` pulse + interactive Super-Additive Multi-Node Topology (`Node 1 75%` → `+Node 2 76%` → `+Node 3 84%` → `+Node 4 离线 Last Record 93%` + attachable node bridge).
3. **Sync (`同步 / Sync / 同期`)**: Cloudflare Durable Object zero-plaintext WebRTC signaling, `<= 256 B` `/api/hub/pulse`, exact 30B `HippocampalAnchor` CRC-16-CCITT wire inspector, and E2EE AES-GCM-256 archive.
4. **Daemons (`常驻 / Apps / 常駐`)**: `secdogie-life` desktop/server daemons, **SecDogie Life iOS TestFlight Companion**, pure-UIA `Atlas MCT`, and SecDogie Studio releases with SHA-256 checksums.

### 2.3 `ios/SecDogieLife/` Real macOS Swift CI
- Compiles and executes `swift test` on `macos-latest` via `.github/workflows/test.yml` (`ios-swift-tests` job), validating bit-exact 30B `HippocampalAnchor30B` CRC-16-CCITT codec, delta slab deduplication, Synthetic Sleep pass, Apple APNs ≤ 3/hr rate limit, and `ProactiveUtteranceItem` stream queuing.

---

## 3. Stage 2 — Trinity of Direct Understanding + 262K Recurrent PEER + Honest 30B Anchor Boundary

- **Trinity of Direct Understanding** ([`direct_understanding.py`](../citadel/secdogie_citadel/cortex/direct_understanding.py), zero regex, passes `test_no_text.py`):
  1. [`JepaLatentPredictor`](../citadel/secdogie_citadel/cortex/direct_understanding.py): Multiplication-free ternary JEPA causal prediction directly in abstract concept space.
  2. [`VsaOneShotBinder`](../citadel/secdogie_citadel/cortex/direct_understanding.py): 16,384-dim HDC/VSA one-shot structural binding (`Premise ⊗ Operator ⊗ Conclusion`) & superposed relational algebraic unbinding without gradient grinding.
  3. [`PredictiveCodingInverter`](../citadel/secdogie_citadel/cortex/direct_understanding.py): Friston Free-Energy prediction-error minimization with early stopping and normalized `surprise_score` driving proactive dialogue triggers.
- **Honest 30B Anchor Mode Boundary** ([`hippocampal_anchor.py`](../citadel/secdogie_citadel/cortex/hippocampal_anchor.py)): Explicitly distinguishes [`AnchorEncodingMode.BOOTSTRAP_PROJECTION`](../citadel/secdogie_citadel/cortex/hippocampal_anchor.py) (untrained lexical projection for protocol/CRC/retrieval tests) from [`AnchorEncodingMode.CORTICAL_TRAINED`](../citadel/secdogie_citadel/cortex/hippocampal_anchor.py) (entered strictly after loading SHA-256-verified offline-trained SDT158 v2 codebooks).
- **262K+ Recurrent PEER Cortex** ([`peer_layer.py`](../citadel/secdogie_citadel/cortex/peer_layer.py)): `< 1%` sparse firing Product-Key micro-experts with PowerInfer NVMe cold streaming & SDT158 v2 5-in-1 + Huffman lossless compression.

---

## 4. Stage 3 — High-Density Public Corpora, Zero-Pixel OS A11y Trajectories & Passive Shadow Observation

- **[`etl_corpus.py`](../training/secdogie_training/etl_corpus.py)** registers all 5 v2.1 data pillars with ≤ 5% poetics cap (`DEFAULT_MAX_POETICS_RATIO = 0.05`):
  1. First-principles STEM: `FineWeb-Edu`, `TextbookReasoning`, `OpenStax`
  2. Formal math & proofs: `MegaMath`, `FineMath`, `Proof-Pile-2`, `NuminaMath-LEAN`, `OpenMathReasoning`
  3. Verifiable code: `The Stack v2`, `OpenCodeReasoning-2`
  4. **Zero-Pixel Real OS Accessibility-Tree Trajectories**: `xlangai/AgentNet`, `OpenGCUA`, `AndroidControl`, `WorkArena++` — [`strip_pixel_fields()`](../training/secdogie_training/etl_corpus.py) strips ALL screenshot/image/pixel fields fail-closed, preserving ONLY `AccessibilityTree(t) → Action → AccessibilityTree(t+1)`.
  5. **Local 24/7 Passive Shadow Observation**: `passive_shadow_obs` (`local/secdogie-life-shadow`), pure local cadence & utterance-timing trajectories with zero cloud upload.
- **[`azr_self_play.py`](../training/secdogie_training/azr_self_play.py)**: Bounded `TRUST_REGION_CLIP = 0.08` updates + Ed25519-signed versioned `SDT158v2-AZR-SNAPSHOT` NVMe slab export with atomic dual-exam regression rollback.

---

## 5. Stage 4 — Non-Repetitive Learning Trinity (Abandoning Multi-Epoch Backprop)

Instead of repeating epochs of global backpropagation on consumer hardware, SecDogie combines **four complementary non-repetitive learning mechanisms** anchored to a single frozen global 16,384-dim coordinate system — strictly obeying all 6 Red Lines (R1–R6):

1. **Frozen 16,384-Dim Global Canonical Basis & Sharded Weight Manifest** ([`build_canonical_basis.py`](../training/secdogie_training/build_canonical_basis.py), [`hippocampal_anchor.py`](../citadel/secdogie_citadel/cortex/hippocampal_anchor.py)):
   - Pure-CPU deterministic compiler freezes [`born/canonical_basis_16k.bin`](../born/canonical_basis_16k.bin) (`SDBAS16K`, **826,139 B / 0.79 MB**, `<< 20 MB` Git limit, payload SHA-256 verified): sparse 4-hash JL table (`16384 × 4`), CPU k-means calibrated 8-level × 2-stage Product-RVQ codebooks `(8, 2, 256, 8)` achieving **0.9772** mean cosine fidelity across **256** bit-packed 16K bipolar concepts (64 STEM, 64 Math axioms, 64 Code AST/Systems, 64 Zero-Pixel OS A11y).
   - [`born/weight_manifest.json`](../born/weight_manifest.json) pins the basis SHA-256 and tracks optional external multi-GB shards (`born/*.sdmem`, `born/*.sdnvme`, gitignored) so `citadel/secdogie_citadel/cortex/born/` stays untouched (R5).
   - `RVQ16KQuantizer.from_canonical_basis()` guarantees bit-identical 30-byte `HippocampalAnchor` coordinates across every owned device.
2. **One-Pass Product-Key Memory (`SDMEM001` `mmap`) + HippoRAG Multi-Hop PPR** ([`memory_layer.py`](../citadel/secdogie_citadel/cortex/memory_layer.py), [`hippo_ppr.py`](../citadel/secdogie_citadel/cortex/hippo_ppr.py), [`one_pass_ingest.py`](../training/secdogie_training/one_pass_ingest.py)):
   - *Memory Layers at Scale* (arXiv:2412.09764): factored 2D sub-key routing (`O(sqrt(N))`) with Base-3 5-in-1 ternary packing and read-only OS `mmap` paging (`MmapMemoryShard`).
   - *HippoRAG* (arXiv:2405.14831): single-step sparse Personalized PageRank + BFS shortest path + hop-weighted surprise scoring pushing ≥ 3-hop discoveries into `ProactiveUtteranceScheduler`.
   - `run_one_pass_ingest()` streams repo AST quadruples, STEM/Math seeds, and zero-pixel `AgentNet` A11y trajectories **strictly once (`epochs_used == 1`)**, strips all pixel fields fail-closed, verifies shard SHA-256, and transitions `RVQ16KQuantizer` to `AnchorEncodingMode.CORTICAL_TRAINED`.
3. **DreamCoder Wake-Sleep Abstraction Library + HRM Dual-Clock Recurrent Core** ([`abstraction_library.py`](../citadel/secdogie_citadel/mind/abstraction_library.py), [`hrm_recurrent.py`](../citadel/secdogie_citadel/cortex/hrm_recurrent.py), [`daemon.py`](../life/secdogie_life/daemon.py)):
   - *DreamCoder* (arXiv:2006.08381): Wake phase records verified traces; `LifeDaemon`'s `SYNTHETIC_SLEEP` invokes `run_abstraction_sleep()` to mine frequent motifs + alpha-renamed Python AST subtrees (`$0, $1, ...`, zero regex), rank by exact MDL gain `(support - 1) * (length - 1) - 1`, emit `SLEEP_INSIGHT` proactive utterances, persist SHA-256 verified `abstractions.json`, and sync primitives commutatively via `export_merkle_bundle()` / `merge_merkle_bundle()`.
   - *HRM* (arXiv:2506.21734) + *Latent Recurrent Depth* (arXiv:2502.05171): multiplication-free 1.58-bit Slow `H-Module` + Fast `L-Module` halting at 2 steps for simple problems and expanding dynamically up to 17–32 steps for deep derivations.
4. **$\mu$PC Backprop-Free Local Predictive Coding + Agentic-TTT Fast Weights** ([`mupc_ttt.py`](../citadel/secdogie_citadel/cortex/mupc_ttt.py)):
   - *$\mu$PC* (arXiv:2510.23323) + *Forward-Forward* (arXiv:2606.03927) + *Agentic-TTT* (arXiv:2610.12002): surprise-gated local equilibrium relaxation + local Hebbian 1.58-bit fast weights (`MUPC_TRUST_REGION_CLIP = 0.08`), verified commit, and bit-exact atomic snapshot rollback on failed verification or regression.

### 5.1 Reproducible Quantitative Benchmarks (`pytest citadel/tests/test_non_repetitive_frontier_e2e.py -v -s`)

| Benchmark Pillar | Baseline / Before | Trinity / After | Key Property |
| :--- | :--- | :--- | :--- |
| **Canonical Basis 16K (`SDBAS16K`)** | Random per-node bootstrap (`BOOTSTRAP_PROJECTION`) | **806.8 KB** (`<= 20 MB`), **0.9779** mean RVQ cosine, **100%** cross-device 30B match | Pure CPU, SHA-256 fail-closed |
| **One-Pass Memory + HippoRAG (3–4 hop)** | 1-hop lookup: **0.0%** (0/8) on 3–4 hop chains | `mmap` recall@5 **100.0%** (`0.0021%` scan frac, `0.447 ms`); PPR: **100.0%** (8/8, `1.297 ms`) | `epochs == 1`, **8** proactive insights |
| **DreamCoder Sleep + HRM Depth** | Held-out ops **12.8**, HRM steps **13.8**, latency **2.755 ms** | Held-out ops **3.8** (**-70.3%**), HRM steps **4.2** (**-69.6%**), latency **1.033 ms** (**2.67x** faster) | Train MDL `54 → 18` (**3.00x**), trivial=2 / deep=17 steps |
| **$\mu$PC + Agentic-TTT (Zero Backprop)** | TTT OFF: **28.1%** (9/32), error **0.9959** | TTT ON: **100.0%** (32/32), error **0.3685** (`28` local steps, `401.6 ms`) | Zero global backprop, atomic rollback exact |
| **Multi-Device Merkle-DAG Stacking** | Cross-node 4-hop: **0%** (Node A=0, Node B=0); joint task **5** ops | Cross-node 4-hop: **100%** (4 hops); joint task **3** ops (`raw=7`) | Commutative & idempotent Merkle root |

---

## 6. Stage 5 — First-Boot Genesis Full-Scale Ingestion (`SDMEM001` v2 Multi-GB Streaming)

On first launch without complete local shards, SecDogie automatically boots a **non-blocking, single-pass (`epochs == 1`), crash-resumable multi-GB knowledge ingestion pipeline** into the frozen 16,384-dim canonical basis — strictly obeying all 6 Red Lines (R1–R6):

- **Zero-Heap-Bloat `SDMEM001` v2 & Hot-Mount Pool** ([`memory_layer.py`](../citadel/secdogie_citadel/cortex/memory_layer.py)):
  - `StreamingShardWriter` writes packed 5-in-1 ternary records and compact metadata straight to buffered `.part` files, sorts `(slot_id, row_idx)` via NumPy, computes incremental SHA-256 (≤ 4 MB chunk RAM), `fsync`s, and publishes atomically via `os.replace()`.
  - `MmapMemoryShard` (`version=2`) verifies SHA-256 via 4 MB streaming chunks (`sha256_file_streaming`), binary-searches the sorted slot index directly inside OS `mmap`, and **defers `value_vec` & JSON metadata decoding to the final `top_k` winners**.
  - `MultiShardMemoryPool` enables thread-safe live chat/retrieval while new shards hot-mount in the background.
- **Adaptive Full-Scale Ingestor** ([`genesis_ingestor.py`](../training/secdogie_training/genesis_ingestor.py)):
  - `standard` (**default First-Boot tier**): **2–4 GB** compressed `SDMEM001` shards (256 MB chunks; ~20–40 GB raw equivalent).
  - `frontier-full` (**plugged-in / idle tier**): **10–32 GB** compressed `SDMEM001` shards (512 MB chunks; ~100–320 GB raw equivalent).
  - Direct Hugging Face streaming (`datasets` streaming or zero-dependency `datasets-server.huggingface.co/rows`, zero raw dump on disk) + pre-compiled mirror pulls with HTTP `Range` resume and fail-closed SHA-256 (`pull_mirror_shard`).
  - Anti-disk-explosion safety headroom guard (`disk_guard_paused`), atomic `born/weight_manifest.json` registration, exact cursor + byte-offset `genesis_checkpoint.json` resume, and explicit opt-in local directory digestion (skipping `.env` / `.key` / `.pem` secrets).
- **Non-Blocking Bootstrapper, Multi-Node Relay & Observability** ([`genesis_bootstrap.py`](../life/secdogie_life/genesis_bootstrap.py), [`daemon.py`](../life/secdogie_life/daemon.py), [`pulse.py`](../life/secdogie_life/pulse.py), [`node.py`](../node/secdogie_node/node.py), [`controller.py`](../studio/secdogie_studio/controller.py), [`site/`](../site/)):
  - Battery-aware I/O throttling, live `pause()` / `resume()` / `set_disk_budget_gb()`, deterministic cross-node domain partitioning (`partition_domains_for_nodes`), real LAN HTTP chunked shard relay (`start_lan_relay_server` / `sync_shards_with_peer`), and `ProactiveUtteranceScheduler` milestone reporting.
  - Compact 8-byte `GenesisPulseStatus` extension carried inside `StatePulse` (**126 B** wire size, strictly `<= 160 B <= 256 B`) and mirrored across `Node.genesis_status()`, Studio `Snapshot.genesis_status`, Cloudflare Worker `/api/hub/pulse`, and the `secdogie.com` Dialogue/Pulse tabs.

### 6.1 Real-Machine Startup Commands

```bash
# Default First-Boot Standard Genesis (2–4 GB compressed SDMEM001, 256 MB shards, auto background)
secdogie-life --genesis standard --disk-budget-gb 4

# Full-Scale Frontier Genesis (10–32 GB compressed SDMEM001, 512 MB shards, plugged-in desktop/server)
secdogie-life --genesis frontier-full --disk-budget-gb 16

# Include an explicit local project directory (100% on-device, zero upload, skips .env/.key, runs DreamCoder sleep)
secdogie-life --genesis frontier-full --disk-budget-gb 16 --authorize-dir ~/projects/my-repo
```

### 6.2 Measured E2E & Multi-Shard `mmap` Stress Results (`pytest training/tests/test_genesis_full_scale_e2e.py -v -s`)

| Scenario | Measured Result | Key Invariant |
| :--- | :--- | :--- |
| **First-Boot Auto-Launch + Live Chat** | Boot **15.0 ms**, **4** shards / **2,400** slots / **0.67 MB**, **1,200** pixel fields stripped, **4** proactive milestones, `StatePulse` **126 B** | Zero UI blocking; `CORTICAL_TRAINED` active; Red Line R3 clean |
| **Mid-Domain Crash & Exact Resume** | Interrupted at `(stem, cursor=752, byte_off=87546)`, orphan `.part` cleaned, `2 → 16` shards (**5,631** slots, **1.78 MB**) | **0** duplicate shards; exact byte/cursor continuity |
| **18 MB (9-Shard) `mmap` Stress** | Write **1,218 rec/s** (**1.12 MB/s**), streaming SHA-256 mount **67.1 ms** (**268 MB/s**), Python heap delta **0.331 MB** (**1.84%** of 18.00 MB disk), heap peak **6.39 MB**, RSS `70.1 → 81.7 MB`, query avg **18.87 ms** | **12/12 (100%)** cross-shard recall; `top_k` deferred value decode (**58.7×** faster than eager decode) |
| **2-Node Cooperative LAN Relay** | `node-alpha` (`stem, code`, 2 sh) + `node-beta` (`math, a11y`, 2 sh) → synced union **4** shards via loopback HTTP & stream | Zero duplicate parsing; 1-bit tampered mirror rejected & deleted |


