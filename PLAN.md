# SecDogie Engineering Plan

This document tracks what is implemented and verified on `main` (`V2.0.0`), active next milestones with explicit exit criteria, current engineering boundaries, and frozen architectural decisions referenced by code comments. See [`README.md`](README.md) for architecture overview and quick start, and [`docs/ALI_ARCHITECTURE_BLUEPRINT.md`](docs/ALI_ARCHITECTURE_BLUEPRINT.md) for detailed component specifications.

Every milestone is bound by the six CI-enforced Red Lines in [`README.md`](README.md#six-hard-engineering-red-lines):
1. Zero third-party pretrained weights (`SDBAS16K`, `SDMEM001` v2, and `SDT158` v2 only).
2. Zero regex or keyword blocklists on `citadel/` decision paths (`test_no_text.py`).
3. Absolute zero pixels / zero screenshots across Studio, pure-UIA Atlas, `DesktopHarness`, and training ETL (`test_purity.py`, `strip_pixel_fields()`).
4. Zero MCP hard dependency (OS-native UIA / AX / AT-SPI2 + driverless HID).
5. Zero kernel drivers or memory injection (frozen `citadel/secdogie_citadel/cortex/born/`).
6. Zero cloud plaintext (`secdogie.com` returns HTTP 400 fail-closed on `plaintext`, `api_key`, and `messages`).

---

## 1. Completed & Verified on `main`

| Milestone | Scope & Key Artifacts | Verification | Status |
| --- | --- | --- | --- |
| **Gen-1 SNN / VSA Prefrontal Foundation** | 1,280-neuron spiking cortex (`citadel/secdogie_citadel/cortex/`), character n-gram hash encoding, 14 Socratic questions, e-prop local learning, hippocampus, sleep replay, recursive self-improvement (`rsi.py`), causal deliberation (`mind/world.py`, `belief.py`, `plan.py`, `decide.py`, `trajectory.py`), N-device SNN model sharding (`shard.py`), two-layer slang/OOV sememe mapping (PR #87), Ed25519 DID identity (`identity/`), tighten-only signed policy bundles (`policy/`), P2P UDP/WebRTC mesh (`transport/`, `webrtc/`), C + `libsodium` tunnel (`tunnel/`), Rust-WASM `graph/` + TypeScript `symbiont/`, desktop Studio (`studio/`), optional `secdogie-mcp` guard | Frozen exam `242/265 (91.3%)`; `test_no_text.py`; `test_purity.py`; cross-language golden vectors; tunnel ASan/UBSan + 1M packet fuzz | Done |
| **Sub-10ms Zero-Pixel OS Control** | C++20 `native/atlas/` pure semantic backend (UIA / AX / AT-SPI2, `SECDOGIE_ATLAS_MCT_MEMORY_FALLBACK=OFF`), isolated optional `atlas-memory-plugin`, 16-byte `SDAT` binary IPC daemon (`AtlasIpcServer`), `ShadowSemanticTree`, 152-byte `UIMacroCache`, `agent/secdogie_agent/desktop_harness.py`, FNV-1a protected-process hashing with zero plaintext AV/credential tokens (PR #85, #86) | `atlas-tests` on Linux, Windows, macOS arm64 & Intel x86_64; `test_desktop_harness.py` (`< 10 ms` CI gate; `p50 = 1.51 ms`, `p99 = 2.91 ms` IPC) | Done |
| **1.58-Bit Sparse Core & Self-Play Pipeline** | 16K Kanerva coordinates, `SDT158` v2 (5-in-1 ternary + block Huffman), PEER sparse Product-Key micro-experts (`peer_layer.py`), PowerInfer NVMe `mmap` slabs (`SDNVME01`), Mode A parallel VTE (`distributed_vte.py`), Mode B `TernaryPipelineMesh` (`ternary_core.py`), `JepaLatentPredictor` / `VsaOneShotBinder` / `PredictiveCodingInverter` (`direct_understanding.py`), AZR verifiable self-play (`azr_self_play.py`) (PR #88, #89) | `citadel/tests/`, `training/tests/test_training_and_azr.py` | Done |
| **24/7 `secdogie-life` Daemon & Proactive Dialogue Stream** | Continuous `LifeDaemon` (`TASK_POSITIVE`, `DMN`, `SYNTHETIC_SLEEP`), signed `<= 256 B` `StatePulse` (`SDLP`, 126 B with Genesis trailer), 48-bit HLC + Merkle-DAG offline-first sync (`hlc.py`), 5-trigger `ProactiveUtteranceScheduler` with `DEEP_FOCUS` avoidance (`utterance_gate.py`), real edge bridge (`edge_bridge.py`), resident `Node` wiring (`node/secdogie_node/node.py`) | `life/tests/test_secdogie_life.py`, real 2-process `secdogie-life` <-> `site/worker.js` E2E (`test_two_process_worker_e2e.py`) | Done |
| **Non-Repetitive Learning Trinity** | Pure-CPU frozen 16,384-dim canonical basis (`born/canonical_basis_16k.bin`, 806.8 KiB, `0.97715` mean RVQ cosine) + `born/weight_manifest.json`, `SDMEM001` one-pass `mmap` memory (`memory_layer.py`), HippoRAG sparse PPR multi-hop recall (`hippo_ppr.py`), DreamCoder wake-sleep AST abstraction library (`abstraction_library.py`), HRM dual-clock recurrent core (`hrm_recurrent.py`), backprop-free μPC + Forward-Forward + Agentic-TTT (`mupc_ttt.py`) (PR #90) | `citadel/tests/test_non_repetitive_frontier_e2e.py`, `training/tests/test_training_and_azr.py` | Done |
| **First-Boot Full-Scale Genesis Ingestion** | `SDMEM001` v2 `StreamingShardWriter` + mmap-paged sorted index with deferred `top_k` decoding, `MultiShardMemoryPool` hot-mounting, adaptive `standard` (2-4 GB) and `frontier-full` (10-32 GB) tiers (`genesis_ingestor.py`), non-blocking bootstrapper (`genesis_bootstrap.py`), exact cursor/byte-offset crash resume, `disk_guard_paused` safety guard, battery throttling, fail-closed zero-pixel A11y ETL, opt-in local directory digestion, LAN HTTP chunked shard relay (PR #91) | `training/tests/test_genesis_full_scale_e2e.py` (18 MB / 9-shard pool, `1.84%` heap overhead, `100%` recall, tamper rejection) | Done |
| **`secdogie.com` Tidal Coral UI & iOS App Scaffold** | Zero-plaintext Cloudflare Worker + `UserEdgeHub` Durable Object (`site/worker.js`), Tidal Coral light/dark dual theme with Canvas Ocean Wave transition, Vortex-to-Coral morph, `?demo=1`-gated simulator controls, `zh` / `en` / `ja` localization; `ios/SecDogieLife` SwiftPM library + XcodeGen `ios/SecDogieLifeApp` iOS 17+ app (`AppIcon`, `PrivacyInfo.xcprivacy`, `ios-testflight.yml`) (PR #92, #93); GitHub Release `V2.0.0` (33 cross-platform assets) | `site/tests/worker.test.mjs`, Playwright visual verification, macOS `swift test`, real `macos-latest` `xcodebuild` iOS Simulator build, `release.yml` 15/15 green | Done |

### Track Index (Preserving Code Comment IDs)

| Track | Subsystem | Status |
| --- | --- | --- |
| **A** | Network: DIDs, UDP sessions, rendezvous, relay, membership gossip, WebRTC carrier (`transport/`) | Done |
| **B** | State: signed hash-chained journal, `StateStore`, anti-entropy mesh replication (`citadel/`) | Done |
| **C** | Mind: causal world rules, Bayesian beliefs, deliberation, cross-turn trajectory closure (`citadel/secdogie_citadel/mind/`) | Done |
| **D** | Perception: zero-pixel C++20 `native/atlas` (`SDAT` IPC) + `DesktopHarness`; legacy V1 `agent/` capture cleanup | Done (core) / Pending legacy removal |
| **E** | Genesis Ingestion: single-pass `SDMEM001` v2 multi-GB streaming, crash resume, LAN relay (`training/`, `life/`) | Done (engine) / Pending M1 full-scale run |
| **G** | Studio: PySide6 / Qt Quick desktop app, local pairing, Gate/Mind/Genesis views (`studio/`) | Done |
| **I** | Structured Web Ingestion: polite origin-sharded collection (`<= 1 req/s`, `robots.txt` enforced) | Deferred behind M1 corpus streaming |
| **K** | Packaging: cross-OS PyInstaller installers + Universal macOS Atlas, CI `--self-test` | Done (unsigned; signing in M4) |
| **L** | Life Daemon: 24/7 `LifeDaemon`, `StatePulse`, 48-bit HLC + Merkle-DAG, `ProactiveUtteranceScheduler` (`life/`) | Done |
| **M** | Inference Mesh: protocol v2 (nominal / degraded / lockdown), Merkle-DAG heartbeats (`inference/`) | Done |
| **N** | Cortex: Gen-1 1,280-neuron spiking prefrontal cortex + recursive self-improvement (`citadel/secdogie_citadel/cortex/`) | Done |
| **P** | Policy: signed, tighten-only declarative bundles, golden vectors (`policy/`) | Done |
| **R** | Non-Repetitive Trinity: 16K basis, `SDMEM001` v2, HippoRAG PPR, DreamCoder + HRM, μPC/TTT (`citadel/`, `born/`) | Done |
| **S** | Own Devices: DID-signed WebRTC pairing & mesh across browser, Studio, and iOS (`webrtc/`, `studio/`, `ios/`) | Done (core) / Ongoing iOS beta |
| **T** | Tunnel Hardening: Noise IK v2 handshake, rekeying, encrypted relay, control socket (`tunnel/`) | Planned (M4) |
| **W** | Edge & iOS Companions: `secdogie.com` Cloudflare Worker + Tidal Coral UI + TestFlight workflow (`site/`, `ios/`) | Code complete / Deploy in M2-M3 |

---

## 2. Active Next Milestones

### M1 — Real-Device 10-32 GB Genesis Ingestion & Public Benchmarks

- **Full-scale shard generation**: Execute `secdogie-life --genesis standard --disk-budget-gb 4` and `secdogie-life --genesis frontier-full --disk-budget-gb 16` (up to 32 GB) end-to-end against public STEM, formal math, code AST, and zero-pixel OS A11y streams (`FineWeb-Edu`, `TextbookReasoning`, `OpenStax`, `MegaMath`, `FineMath`, `Proof-Pile-2`, `NuminaMath-LEAN`, `OpenCodeReasoning-2`, `The Stack v2`, `AgentNet`, `OpenGCUA`, `AndroidControl`, `WorkArena++`).
- **Manifest & mirror publication**: Populate real SHA-256 digests and byte lengths for external `SDMEM001` v2 shards inside [`born/weight_manifest.json`](born/weight_manifest.json) and host pre-compiled shards on Cloudflare R2 (`cloudflare_r2://secdogie-shards/v1/`) for fast `Range`-resumable mirror pulls.
- **Multi-file repository refactoring benchmark**: Evaluate `VerificationCodeBuilder` + AST `CodeGraph` + real `pytest` pass@1 across multi-file repositories, reporting deltas before and after `SYNTHETIC_SLEEP` DreamCoder abstraction compounding and μPC / Agentic-TTT adaptation.
- **OSWorld-V2 zero-pixel evaluation**: Benchmark real desktop task completion and end-to-end action latency purely via `native/atlas` (UIA / AX / AT-SPI2) and `DesktopHarness`, with zero screenshots or pixel encoders.
- **72-hour continuous offline/reconnect stress test**: Run a 4-node owned mesh continuously for 72 hours covering `TASK_POSITIVE` / `DMN` / `SYNTHETIC_SLEEP` cycles, prolonged offline `Last Record` operation on Node 4, reconnect 30-byte Merkle-DAG merge verification, RSS memory stability under multi-GB `mmap` load, and zero-duplicate `SDMEM001` shard replication.

**Exit criteria**: Reproducible benchmark scripts checked into `training/` or `docs/`, published shard SHA-256 checksums, zero OOM / zero Merkle divergence over 72 h, and zero red-line regressions.

### M2 — `secdogie.com` Production Cloudflare Deployment

- Provision Cloudflare Worker secrets (`SESSION_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`) following [`site/DEPLOY.md`](site/DEPLOY.md).
- Deploy `site/worker.js` + `UserEdgeHub` Durable Object via `wrangler deploy` and bind custom domain `secdogie.com` (with `www.secdogie.com` redirect).
- Run and record the production privacy verification checklist:
  - `GET /api/health` -> `200` (`locales: ["zh", "en", "ja"]`)
  - `POST /api/auth/sandbox` with `api_key` or `plaintext` -> `400` fail-closed
  - `GET /api/hub/nodes` without session cookie -> `401`
  - `GET /api/downloads` -> matches verified `V2.0.0` SHA-256 checksums

**Exit criteria**: Live TLS endpoint serving `secdogie.com` passing all privacy checks with zero cloud plaintext persistence.

### M3 — iOS TestFlight Public Beta Release

- Configure the 5 Apple repository secrets in GitHub Settings (`ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_P8`, `IOS_DIST_CERT_P12`, `IOS_PROVISIONING_PROFILE`; instructions in [`ios/TESTFLIGHT_SETUP.md`](ios/TESTFLIGHT_SETUP.md)).
- Tag and push `ios-v2.0.0` (or trigger `.github/workflows/ios-testflight.yml` via `workflow_dispatch`) to archive, sign, and upload the `.ipa` to App Store Connect TestFlight.
- Validate on physical iOS 17+ hardware: QR pairing against Desktop Studio / `secdogie.com`, 30-byte `HippocampalAnchor30B` sync, `BGAppRefreshTask` / `BGProcessingTask` background ticks, and APNs `<= 3/hr` rate limiting.

**Exit criteria**: Signed TestFlight build installable on external tester devices with verified E2EE sync.

### M4 — Community Multi-Node Cooperative Shard Relay & Hardening

- **Cooperative shard relay**: Extend LAN HTTP chunked shard sync (`start_lan_relay_server` / `sync_shards_with_peer`) with NAT-friendly P2P transfer over the user's own mesh, fail-closed streaming SHA-256 checks, and resume offsets so devices fetch each domain once and share across the household/team.
- **Release code signing**: Add Apple Developer ID notarization (`.dmg` / universal binaries) and Windows Authenticode signing (`setup.exe` / `.exe`) to [`.github/workflows/release.yml`](.github/workflows/release.yml).
- **C tunnel hardening (Track T)**: Noise IK v2 handshake, periodic rekeying, end-to-end encrypted relay forwarding, and a local control socket in `tunnel/`.
- **Legacy `agent/` cleanup**: Remove deprecated V1 capture modules in `agent/secdogie_agent/` once remaining legacy loop unit tests are migrated to `DesktopHarness` + `native/atlas`.

---

## 3. Honest Engineering Boundaries

| Boundary | Current State | What Changes It |
| --- | --- | --- |
| **`BOOTSTRAP_PROJECTION` vs. `CORTICAL_TRAINED`** | Out of the box (before external `SDMEM001` shards or `SDT158` v2 codebooks are mounted), `RVQ16KQuantizer` operates in `AnchorEncodingMode.BOOTSTRAP_PROJECTION`: deterministic lexical random projection suitable for protocol, CRC-16, and exact-coordinate plumbing, **not** learned deep semantic compression. | Transitions automatically to `AnchorEncodingMode.CORTICAL_TRAINED` only after mounting SHA-256-verified `SDMEM001` v2 shards (via Genesis ingestion or mirror pull) or verified `SDT158` v2 codebooks. |
| **CI Fixtures vs. Full-Scale Multi-GB Shards** | CI validates `SDMEM001` v2 streaming writes, crash resume, tamper rejection, and `1.84%` heap overhead on bounded test pools (up to 18 MB / 9 shards). Real 10-32 GB streaming ingestions and OSWorld-V2 scores are not yet populated in `born/weight_manifest.json`. | Completed in **M1** on real desktop/server hardware with committed SHA-256 digests and public evaluation logs. |
| **Gen-1 SNN Prefrontal Scope** | Shipped Gen-1 cortex (`1,280` spiking neurons) answers 14 Socratic questions (`242/265 = 91.3%` on the frozen exam, with 2 documented false-allows in [`docs/RED_TEAM.md`](docs/RED_TEAM.md)). It does **not** generate free-form prose. | Red-team bypass submissions expand the frozen adversarial exam; Genesis shards + optional user-owned external LLM (`thinker.py`, key kept locally in `<profile>/thinker.json` mode `0600`) handle open-ended wording. |
| **Binary Signing** | `V2.0.0` desktop releases ship unsigned. | Provisioning Developer ID and Authenticode certificates in **M4**. |
| **Legacy V1 Capture Helpers in `agent/`** | `studio/` (`test_purity.py`), default `native/atlas/`, `agent/secdogie_agent/desktop_harness.py`, `life/`, `citadel/`, and `training/` ETL contain zero pixel/screenshot paths. Early V1 capture files (`screen.py`, `mac_capture.py`) remain in `agent/` solely for legacy unit tests. | Retired in **M4** after legacy loop tests finish migrating to `DesktopHarness`. |

---

## 4. Your Own Devices

Device onboarding follows a closed-ownership model (no public relay nodes are enabled by default):

1. The owner issues a signed, expiring invitation (`fixtures/vectors/pairing.json`).
2. The new device validates the invitation offline and accepts.
3. Both peers establish a direct WebRTC data channel (using Studio's built-in LAN signaling server in `studio/secdogie_studio/local_pairing.py`, or `secdogie.com` zero-plaintext signaling across networks).
4. Both sides sign observed `sha-256` DTLS fingerprints to detect signaling tampering.
5. Both screens display the same 6-digit verification code; the owner admits the device with an Ed25519-signed admission.
6. Each peer pair signs `link-hello` frames before exchanging roster, heartbeat (`StatePulse`), or 30-byte anchor deltas (`fixtures/vectors/meshlink.json`, slice **S5** in `webrtc/mesh.html`).

---

## 5. Frozen Architectural Decisions (Reference)

Numbering matches inline comments across `policy/`, `studio/`, `transport/`, and `webrtc/`:

| # | Decision |
| --- | --- |
| **1** | **Desktop GUI**: PySide6 (`PySide6-Essentials`, no WebEngine) with Qt Quick. |
| **2** | **Python WebRTC**: `aiortc`; only the `sha-256` DTLS fingerprint is transmitted and signed by both ends. |
| **3** | **NAT traversal**: no managed TURN server in v1; symmetric NAT falls back to ciphertext-only relay. |
| **4** | **Policy bundle signing authority**: `gate-rules` and `ingest` require one operator signature; `decision-model` and `allowlist` require a `k-of-n` master threshold. |
| **5** | **Ingestion politeness floor**: at most 1 request/s and 1 concurrent request per origin; `robots.txt` cannot be disabled (`policy/secdogie_policy/floor.py`). |
| **6** | **Structural perception**: OS accessibility trees only (UIA / AX / AT-SPI2); zero pixel capture in Studio, pure-UIA Atlas, `DesktopHarness`, and training ETL. |
| **7** | **Code signing transparency**: releases ship unsigned and explicitly disclose it until signing certificates are provisioned. |
| **8** | **Process lifetime**: default *With Studio* mode binds the local node to the app window; *Always on* runs `secdogie-life` continuously in the background. Login autostart is strictly opt-in and off by default. |
| **9** | **Closed device ownership**: devices join only by signed pairing and 6-digit confirmation (`PeerBook(public=True)` stays off). |
| **10** | **Relay tunnel**: C + `libsodium` (`tunnel/`) forwarding ciphertext strictly between allowlisted peers. |
| **11** | **Revocation**: `k-of-n` threshold of master DIDs, permanent. |
| **12** | **Human in the loop**: low-risk reversible steps may run unattended; high-risk irreversible steps require signed operator confirmation at every entry point. |
| **13** | **Declarative tighten-only policies**: policy bundles are signed data evaluated by a fixed interpreter, never executable code; they may only tighten rules and can never weaken Gate 2, confirmation, `GRANTABLE_SCOPES`, or forbidden acts. |
| **14** | **Deliberation over confirmation prompts**: weighty actions are simulated across causal world rules (`mind/world.py`), Bayesian unknowns (`mind/belief.py`), and alternative plans (`mind/plan.py`). Proceeding is a conclusion, never a default; non-requests are answered without launching tasks; harm to non-consenting parties is refused; distress triggers immediate crisis support. Optional external LLM (`citadel/secdogie_citadel/thinker.py`, local `0600` key) may only raise caution, never lower the gate. |
| **15** | **Active device as dispatcher**: among owned online devices, the active device coordinates Mode A/B dispatch; when idle, coordination falls back to an always-on host. |
| **16** | **Neural Socratic gate**: `citadel/secdogie_citadel/cortex/` scores requests via character n-gram spike hashing (no vocabulary, no regex), local e-prop plasticity, sleep replay, and bounded recursive self-improvement (`rsi.py`) gated against the frozen exam and rollback lineage. |
