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
