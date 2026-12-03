# SecDogie → ALI (Artificial Life Intelligence) Architecture Blueprint

> **Paradigm Shift**: Abandoning the stateless request-response chatbot box in favor of a **24/7 continuous, local-first Artificial Life Intelligence (ALI)** that lives across the user's own devices, evolves autonomously during offline periods and Synthetic Sleep, and communicates only when summoned or when verifiable thresholds are crossed.

---

## 1. Six Non-Negotiable Engineering Red Lines (CI-Enforced)

| Red Line | Invariant | Automated Guard |
|---|---|---|
| **R1** | Zero third-party pretrained weights (no BERT / Llama / GGUF); self-trained `SDT158` only | `training/tests/test_training_and_azr.py` |
| **R2** | Zero regex (`re`/`regex`/`fnmatch`) or keyword blacklists on `citadel/` decision paths | `citadel/tests/test_no_text.py` |
| **R3** | Absolute zero pixel / screenshot APIs (`BitBlt`, `GetDIBits`, `DXGI`, `ScreenCaptureKit`) | `studio/tests/test_purity.py` |
| **R4** | Zero MCP hard dependency — OS-native UIA / AX / AT-SPI2 + driverless HID in `native/atlas/` | `atlas-tests` |
| **R5** | Zero kernel drivers, zero memory injection; `cortex/senses.py` & `cortex/born/` stay compatible | `citadel/tests/` |
| **R6** | Zero cloud plaintext — `secdogie.com` fails closed HTTP 400 on `api_key` / `plaintext` / `messages` | `site/tests/worker.test.mjs` |

---

## 2. Stage 1 — 24/7 Continuous Computation, Super-Additive Mesh, iOS Companion & ALI Pulse Canvas

### 2.1 `life/` (`secdogie-life` 24/7 Stream-of-Computation Daemon)
- **Continuous Micro-Cycles** ([`daemon.py`](../life/secdogie_life/daemon.py)): Dynamically transitions across:
  - `TASK_POSITIVE` (active multi-node verified execution)
  - `DMN` (Default Mode Network — silent trajectory replay & 16K hyperdimensional association)
  - `SYNTHETIC_SLEEP` (decoupled offline memory consolidation & sparse PEER refinement)
- **Compact Ed25519-Signed `StatePulse`** ([`pulse.py`](../life/secdogie_life/pulse.py)): Strictly **≤ 256 bytes** (38-byte binary header + compact metadata + Ed25519 signature), relayed without plaintext.
- **Super-Additive Multi-Node Topology**: Adding owned devices compounds reasoning depth, VTE parallel width, and 30B anchor memory capacity rather than splitting 100% evenly:
  - `Node 1` (`~75%`) → `+Node 2` (`~76%`) → `+Node 3` (`~84%`) → `+Node 4 (Offline Local · Last Record)` (`~93%`) → `+Attachable Bridge Nodes` (`96%+ → 99.4%`).
- **Offline Autonomy & Zero-Conflict Merkle-DAG Delta Sync** ([`hlc.py`](../life/secdogie_life/hlc.py)): Uses a 48-bit Hybrid Logical Clock (`40-bit ms + 8-bit logical counter`) and idempotent Merkle-DAG reconciliation so an offline node evolves from `Last Record` and merges exact 30-byte anchor deltas cleanly on reconnect.
- **Silent-by-Default `UtteranceGate`** ([`utterance_gate.py`](../life/secdogie_life/utterance_gate.py)): Speaks **only** on (1) explicit Human Call, (2) Risk Threshold crossing (`>= 0.72`), or (3) Verified Milestone. Prohibits unsolicited chatbot filler.

### 2.2 `ios/SecDogieLife/` (iOS TestFlight Companion)
- Swift Package ([`Package.swift`](../ios/SecDogieLife/Package.swift)) implementing Apple's 4-tier background execution budget ([`LifeBackgroundCoordinator.swift`](../ios/SecDogieLife/Sources/SecDogieLife/LifeBackgroundCoordinator.swift)):
  1. Foreground WebRTC + Metal/NEON local compute
  2. `BGAppRefreshTask` (`com.secdogie.life.refresh`, ≤ 30 s compact StatePulse & 30B delta pull)
  3. `BGProcessingTask` (`com.secdogie.life.sleep`, overnight charging Synthetic Sleep consolidation)
  4. Silent APNs wakeups (throttled ≤ 3 wakes/hr)
- Bit-exact 30-byte [`HippocampalAnchor30B`](../ios/SecDogieLife/Sources/SecDogieLife/HippocampalAnchor30B.swift) with CRC-16-CCITT (`poly 0x1021`, `init 0xFFFF`) wire parity with Python and JS.
- SwiftUI [`PulseCanvasView`](../ios/SecDogieLife/Sources/SecDogieLife/PulseCanvasView.swift).

### 2.3 `secdogie.com` (`site/`) — Chatbot Abolished → ALI Pulse & Topology Canvas
- Preserves the museum-grade **Gallery Editorial Book-Spread Cover** (warm `#FCFBF9` paper white, translucent peach/lavender watercolor washes, fibrous hand-torn deckled paper edge, botanical gouache artwork, Ocean Coral seal, `中 / EN / 日` live switcher, physical water-drop refresh).
- Replaces the legacy chatbot box with three purposeful surfaces:
  1. **Pulse & Topology (`脉搏与拓扑`)**: Live Stream-of-Computation pulse ribbon, interactive super-additive multi-node SVG topology with offline Node 4 `Last Record` reconnect merge, optional guest browser compute toggle, and Silent-by-Default threshold utterance journal with a quiet collapsible **Summon ALI** line.
  2. **Signaling & 30B Sync (`信令与同步`)**: Cloudflare `UserEdgeHub` Durable Object zero-plaintext WebRTC signaling & `/api/hub/pulse` (`≤ 256 B` fail-closed HTTP 400 guard), interactive 30-byte `HippocampalAnchor` CRC-16-CCITT wire inspector, and E2EE AES-GCM-256 archive.
  3. **Daemons & TestFlight (`多端与 iOS`)**: `secdogie-life` 24/7 desktop/server daemons, **SecDogie Life iOS TestFlight Companion**, pure-UIA `Atlas MCT`, and full SecDogie Studio desktop releases with SHA-256 checksums.

---

## 3. Stage 2 — 30-Byte RVQ Hippocampal Anchor & 262K Recurrent PEER Cortex

### 3.1 Exact 30-Byte `HippocampalAnchor` ([`hippocampal_anchor.py`](../citadel/secdogie_citadel/cortex/hippocampal_anchor.py))
Fixed-width binary struct (`<H16s6sHHH`, 30 bytes total; **1M memories = 30 MB slab**):
- `2 B` `header_flags`
- `16 B` `rvq_coord_16k` (8 orthogonal 8D subspaces × 2-stage 8-bit+8-bit Product-RVQ over 16K hyperdimensional coordinates, `> 0.91` cosine fidelity)
- `6 B` `causal_epoch` (48-bit HLC)
- `4 B` `world_model_ver`
- `2 B` `crc16_integrity` (CRC-16-CCITT fail-closed verification on load)

Recalling an anchor activates matching cortical concept circuits via Hippocampal Indexing rather than stuffing raw prose into a prompt window.

### 3.2 `RecurrentPeerCortex` ([`peer_layer.py`](../citadel/secdogie_citadel/cortex/peer_layer.py))
- Scales Product-Key routed ternary micro-experts to `262,144` (default, up to `1,048,576`) with `< 1%` sparse firing per step.
- Performs multiplication-free lateral recurrent settling with adaptive convergence early stopping.

---

## 4. Stage 3 — Pure-Principle Corpus Discipline & Trust-Region AZR Evolution

- **Order-Independent ≤ 5% Poetics/Aphorisms Ratio Cap** ([`etl_corpus.py`](../training/secdogie_training/etl_corpus.py)): `DEFAULT_MAX_POETICS_RATIO = 0.05` ensures classical poetry and maxims serve purely as conceptual compression across `TextbookReasoning`/`OpenStax`, `NuminaMath-LEAN`/`OpenMathReasoning`, and `the-stack-v2`/`OpenCodeReasoning-2`.
- **Bounded Trust-Region STE Updates & Signed Versioned Snapshots** ([`azr_self_play.py`](../training/secdogie_training/azr_self_play.py)): `TRUST_REGION_CLIP = 0.08` clamps per-step STE consolidation during idle/Synthetic Sleep AZR self-play; every committed world-model promotion increments `world_model_ver` and optionally exports an Ed25519-signed `SDT158v2-AZR-SNAPSHOT` NVMe slab with atomic rollback on dual-exam regression.
