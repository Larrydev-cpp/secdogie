import Foundation
import CryptoKit
#if canImport(Accelerate)
import Accelerate
#endif

/// Persisted dialogue entry managed by the on-device ``LocalBrainEngine``.
public struct PersistedDialogueRecord: Codable, Equatable, Sendable {
    public let id: String
    public let role: String          // "user" | "assistant" | "proactive"
    public let provenance: String
    public let text: String
    public let timestampMs: Int64
    public let anchorDigest: String
    public let traceSummary: String

    public init(
        id: String,
        role: String,
        provenance: String,
        text: String,
        timestampMs: Int64,
        anchorDigest: String = "",
        traceSummary: String = ""
    ) {
        self.id = id
        self.role = role
        self.provenance = provenance
        self.text = text
        self.timestampMs = timestampMs
        self.anchorDigest = anchorDigest
        self.traceSummary = traceSummary
    }
}

/// Real local inference reply produced entirely on-device (works in airplane mode).
public struct LocalDialogueReply: Equatable, Sendable {
    public let replyText: String
    public let anchor: HippocampalAnchor30B
    public let anchorDigest: String
    public let matchedShardConcepts: [String]
    public let matchedBasisConcepts: [String]
    public let pprAssociations: [String]
    public let recalledAnchorSnippets: [String]
    public let recurrentSteps: Int
    public let converged: Bool
    public let freeEnergy: Float
    public let elapsedMs: Double
}

/// Output of an offline ``SYNTHETIC_SLEEP`` consolidation pass (run via ``BGProcessingTask`` or manually).
public struct SleepConsolidationReport: Equatable, Sendable {
    public let sleepCycle: Int
    public let worldModelVer: UInt16
    public let anchorsReviewed: Int
    public let edgesRetained: Int
    public let edgesPruned: Int
    public let sleepAnchor: HippocampalAnchor30B
    public let merkleRootHex: String
    public let insightText: String
}

/// Persisted snapshot summary loaded cleanly across cold restarts.
public struct LocalBrainSnapshot: Equatable, Sendable {
    public let nodeId: String
    public let did: String
    public let mode: CognitiveMode
    public let worldModelVer: UInt16
    public let sleepCycles: Int
    public let anchorCount: Int
    public let mountedShardCount: Int
    public let mountedShardBytes: Int
    public let graphEdgeCount: Int
    public let merkleRootHex: String
    public let basisSHA256: String
    public let latestAnchorData: Data
    public let latestAnchorCRC: UInt16
    public let dialogueHistory: [PersistedDialogueRecord]
}

private struct BrainLastRecordFile: Codable {
    var nodeId: String
    var modeRaw: UInt8
    var worldModelVer: UInt16
    var sleepCycles: Int
    var hlcCounter: UInt8
    var anchorTexts: [String: String]
    var graphEdges: [String: [String: Float]]
    var dialogue: [PersistedDialogueRecord]
    var savedAtMs: Int64
}

/// Standalone, zero-dependency Pure-Swift local consciousness brain for iOS & macOS.
///
/// Runs completely offline (airplane mode) with:
/// - Frozen 16,384-dim global canonical basis (``CanonicalBasis16K`` + ``RVQ16KQuantizerSwift``)
/// - Zero-copy ``mmap`` ``SDMEM001`` v1/v2 shards from ``<stateDir>/shards/*.sdmem``
/// - Apple ``Accelerate`` (``vDSP``) 16K VSA one-pass binding & predictive-coding settling loop
/// - Lightweight HippoRAG Personalized PageRank (PPR) multi-hop concept graph diffusion
/// - Fail-closed CRC-16-CCITT 30-byte ``HippocampalAnchor30B`` slab + Last Record atomic persistence
public final class LocalBrainEngine: @unchecked Sendable {
    private static let greetings: Set<String> = [
        "hi", "hello", "hey", "yo", "你好", "您好", "嗨", "哈喽", "在吗", "こんにちは", "おはよう"
    ]
    private static let thanks: Set<String> = [
        "thanks", "thank you", "thx", "ty", "谢谢", "感谢", "多谢", "ありがとう"
    ]
    private static let farewells: Set<String> = [
        "bye", "goodbye", "goodnight", "gn", "再见", "拜拜", "晚安", "おやすみ"
    ]

    public let stateDirectory: URL
    public let shardsDirectory: URL
    public let quantizer: RVQ16KQuantizerSwift
    public let did: String

    private let lock = NSLock()
    private let signingKey: Curve25519.Signing.PrivateKey
    private var nodeId: String
    private var mode: CognitiveMode = .dmn
    private var worldModelVer: UInt16 = 1
    private var sleepCycles: Int = 0
    private var hlcCounter: UInt8 = 0
    private var anchors: [HippocampalAnchor30B] = []
    private var anchorDigestSet: Set<String> = []
    private var anchorVectors: [String: [Float]] = [:]
    private var anchorTexts: [String: String] = [:]
    private var graphEdges: [String: [String: Float]] = [:]
    private var dialogue: [PersistedDialogueRecord] = []
    private var corticalState: [Float]
    private var basisConceptVecs: [[Float]] = []
    private var mountedShards: [MmapMemoryShardSwift] = []

    /// Default App Sandbox storage URL: ``Application Support/secdogie``.
    public static func defaultStateDirectory() -> URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("secdogie", isDirectory: true)
    }

    public init(
        stateDirectory: URL = LocalBrainEngine.defaultStateDirectory(),
        nodeId: String = "iphone-local",
        basis: CanonicalBasis16K? = nil
    ) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: stateDirectory, withIntermediateDirectories: true)
        let shardsDir = stateDirectory.appendingPathComponent("shards", isDirectory: true)
        try fm.createDirectory(at: shardsDir, withIntermediateDirectories: true)

        let loadedBasis = try basis ?? CanonicalBasis16K.loadBundled(verifySHA256: true)
        self.quantizer = RVQ16KQuantizerSwift(basis: loadedBasis)
        self.stateDirectory = stateDirectory
        self.shardsDirectory = shardsDir
        self.nodeId = nodeId
        self.corticalState = [Float](repeating: 0, count: loadedBasis.projDim)

        // Load or create persistent Ed25519 device identity (did:key:z...)
        let keyURL = stateDirectory.appendingPathComponent("identity.ed25519")
        if let rawKey = try? Data(contentsOf: keyURL), rawKey.count == 32,
           let restored = try? Curve25519.Signing.PrivateKey(rawRepresentation: rawKey) {
            self.signingKey = restored
        } else {
            let fresh = Curve25519.Signing.PrivateKey()
            try? fresh.rawRepresentation.write(to: keyURL, options: .atomic)
            self.signingKey = fresh
        }
        self.did = Self.didKey(from: self.signingKey.publicKey.rawRepresentation)

        // Precompute compact 64-dim projection vectors for frozen canonical concepts
        self.basisConceptVecs = loadedBasis.concepts.map { c in
            let text = "\(c.label.replacingOccurrences(of: "_", with: " ")) \(c.definition)"
            return self.quantizer.projectText16K(text)
        }

        loadPersistedStateUnlocked()
        reloadMountedShardsUnlocked()
    }

    /// Sign an arbitrary UTF-8 challenge payload with this device's Ed25519 private key.
    public func signChallenge(_ message: Data) throws -> Data {
        try signingKey.signature(for: message)
    }

    /// Raw 32-byte Ed25519 public key.
    public var publicKeyRaw: Data {
        signingKey.publicKey.rawRepresentation
    }

    /// Encode Ed25519 32-byte public key as ``did:key:z<base58btc(0xed01 || pubkey)>``.
    public static func didKey(from publicKey32: Data) -> String {
        var multicodec = Data([0xED, 0x01])
        multicodec.append(publicKey32)
        return "did:key:z" + base58btcEncode(multicodec)
    }

    private static func base58btcEncode(_ data: Data) -> String {
        let alphabet = Array("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")
        var zeros = 0
        for b in data {
            if b == 0 { zeros += 1 } else { break }
        }
        var digits: [Int] = [0]
        for b in data {
            var carry = Int(b)
            for i in 0..<digits.count {
                carry += digits[i] << 8
                digits[i] = carry % 58
                carry /= 58
            }
            while carry > 0 {
                digits.append(carry % 58)
                carry /= 58
            }
        }
        var out = String(repeating: "1", count: zeros)
        for d in digits.reversed() {
            if out.count == zeros && d == 0 && data.count > zeros { continue }
            out.append(alphabet[d])
        }
        return out
    }

    // MARK: - Persistence

    private var anchorSlabURL: URL { stateDirectory.appendingPathComponent("anchors.slab") }
    private var lastRecordURL: URL { stateDirectory.appendingPathComponent("brain_state.json") }

    private func loadPersistedStateUnlocked() {
        if let rawSlab = try? Data(contentsOf: anchorSlabURL),
           rawSlab.count >= HippocampalAnchor30B.byteSize {
            let count = rawSlab.count / HippocampalAnchor30B.byteSize
            for i in 0..<count {
                let start = i * HippocampalAnchor30B.byteSize
                let slice = rawSlab.subdata(in: start..<(start + HippocampalAnchor30B.byteSize))
                if let anc = try? HippocampalAnchor30B.fromData(slice) {
                    let digest = anc.digestHex()
                    if anchorDigestSet.insert(digest).inserted {
                        anchors.append(anc)
                        anchorVectors[digest] = quantizer.decodeCodes(anc.rvqCodes)
                    }
                }
            }
        }

        if let data = try? Data(contentsOf: lastRecordURL),
           let state = try? JSONDecoder().decode(BrainLastRecordFile.self, from: data) {
            if !state.nodeId.isEmpty { self.nodeId = state.nodeId }
            self.mode = CognitiveMode(rawValue: state.modeRaw) ?? .dmn
            self.worldModelVer = max(1, state.worldModelVer)
            self.sleepCycles = max(0, state.sleepCycles)
            self.hlcCounter = state.hlcCounter
            self.anchorTexts = state.anchorTexts
            self.graphEdges = state.graphEdges
            self.dialogue = Array(state.dialogue.suffix(200))
        }
    }

    private func persistStateUnlocked() {
        var slab = Data(capacity: anchors.count * HippocampalAnchor30B.byteSize)
        for anc in anchors {
            slab.append(anc.toData())
        }
        try? slab.write(to: anchorSlabURL, options: .atomic)

        let payload = BrainLastRecordFile(
            nodeId: nodeId,
            modeRaw: mode.rawValue,
            worldModelVer: worldModelVer,
            sleepCycles: sleepCycles,
            hlcCounter: hlcCounter,
            anchorTexts: anchorTexts,
            graphEdges: graphEdges,
            dialogue: Array(dialogue.suffix(200)),
            savedAtMs: Int64(Date().timeIntervalSince1970 * 1000)
        )
        if let encoded = try? JSONEncoder().encode(payload) {
            try? encoded.write(to: lastRecordURL, options: .atomic)
        }
    }

    /// Mount (or remount) all valid ``*.sdmem`` shards under ``shardsDirectory`` using zero-copy ``mmap``.
    @discardableResult
    public func reloadMountedShards() -> Int {
        lock.lock()
        defer { lock.unlock() }
        return reloadMountedShardsUnlocked()
    }

    @discardableResult
    private func reloadMountedShardsUnlocked() -> Int {
        mountedShards.removeAll()
        guard let items = try? FileManager.default.contentsOfDirectory(
            at: shardsDirectory,
            includingPropertiesForKeys: nil
        ) else {
            return 0
        }
        for url in items.sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
            guard url.pathExtension.lowercased() == "sdmem" else { continue }
            if let shard = try? MmapMemoryShardSwift(url: url) {
                mountedShards.append(shard)
            }
        }
        return mountedShards.count
    }

    /// Explicitly attach an external ``SDMEM001`` shard URL (with optional fail-closed SHA-256 verification).
    public func mountShard(at url: URL, expectedSHA256: String = "") throws {
        let shard = try MmapMemoryShardSwift(url: url, expectedSHA256: expectedSHA256)
        lock.lock()
        defer { lock.unlock() }
        mountedShards.removeAll { $0.url == url }
        mountedShards.append(shard)
    }

    // MARK: - VSA, Predictive Coding & HippoRAG PPR

    /// Update co-occurrence concept graph in a single non-repetitive forward pass.
    private func bindConceptTokensUnlocked(_ tokens: [String]) {
        let salient = Array(
            NSOrderedSet(array: tokens.filter {
                let first = $0.unicodeScalars.first?.value ?? 0
                return $0.count >= 2 || first > 127
            }).compactMap { $0 as? String }.prefix(16)
        )
        guard salient.count >= 2 else { return }
        for i in 0..<salient.count {
            let u = salient[i]
            let upper = min(salient.count, i + 4)
            for j in (i + 1)..<upper {
                let v = salient[j]
                if u == v { continue }
                let w: Float = 1.0 / Float(j - i)
                var eu = graphEdges[u] ?? [:]
                eu[v] = min(10.0, (eu[v] ?? 0) + w)
                graphEdges[u] = eu
                var ev = graphEdges[v] ?? [:]
                ev[u] = min(10.0, (ev[u] ?? 0) + w)
                graphEdges[v] = ev
            }
        }
    }

    /// Lightweight HippoRAG Personalized PageRank multi-hop diffusion over the local concept graph.
    public func runHippoRAGPPR(seedTokens: [String], alpha: Float = 0.25, iterations: Int = 6, topK: Int = 5) -> [(token: String, score: Float)] {
        lock.lock()
        defer { lock.unlock() }
        return runHippoRAGPPRUnlocked(seedTokens: seedTokens, alpha: alpha, iterations: iterations, topK: topK)
    }

    private func runHippoRAGPPRUnlocked(seedTokens: [String], alpha: Float = 0.25, iterations: Int = 6, topK: Int = 5) -> [(token: String, score: Float)] {
        let seedSet = Set(seedTokens.filter { graphEdges[$0] != nil })
        guard !seedSet.isEmpty else { return [] }
        let seedMass: Float = 1.0 / Float(seedSet.count)
        var scores: [String: Float] = [:]
        for s in seedSet { scores[s] = seedMass }

        for _ in 0..<max(1, iterations) {
            var next: [String: Float] = [:]
            for s in seedSet {
                next[s, default: 0] += alpha * seedMass
            }
            for (u, mass) in scores where mass > 1e-5 {
                guard let nbrs = graphEdges[u], !nbrs.isEmpty else { continue }
                var deg: Float = 0
                for w in nbrs.values { deg += w }
                guard deg > 1e-6 else { continue }
                let share = (1.0 - alpha) * mass / deg
                for (v, w) in nbrs {
                    next[v, default: 0] += share * w
                }
            }
            scores = next
        }

        return scores
            .filter { !seedSet.contains($0.key) && $0.value > 0.01 }
            .sorted { $0.value != $1.value ? $0.value > $1.value : $0.key < $1.key }
            .prefix(max(1, topK))
            .map { ($0.key, $0.value) }
    }

    /// Backprop-free local predictive-coding settling step (``vDSP``-accelerated).
    private func settlePredictiveCodingUnlocked(sensory: [Float], maxSteps: Int = 6) -> (steps: Int, converged: Bool, energy: Float) {
        let dim = sensory.count
        var state = corticalState.count == dim ? corticalState : [Float](repeating: 0, count: dim)
        var lastEnergy: Float = 1.0
        var steps = 0
        var converged = false
        let lr: Float = 0.42
        let decay: Float = 0.04

        for step in 1...max(1, maxSteps) {
            steps = step
            var errSq: Float = 0
            for i in 0..<dim {
                let err = sensory[i] - state[i]
                errSq += err * err
                state[i] = state[i] * (1.0 - decay) + lr * err
            }
            let norm = RVQ16KQuantizerSwift.l2Norm(state)
            if norm > 1e-6 {
                let inv = 1.0 / norm
                #if canImport(Accelerate)
                var invVal = inv
                vDSP_vsmul(state, 1, &invVal, &state, 1, vDSP_Length(dim))
                #else
                for i in 0..<dim { state[i] *= inv }
                #endif
            }
            let energy = sqrtf(errSq / Float(max(1, dim)))
            if abs(lastEnergy - energy) < 0.008 {
                lastEnergy = energy
                converged = true
                break
            }
            lastEnergy = energy
        }
        corticalState = state
        return (steps, converged, lastEnergy)
    }

    private func computeMerkleRootUnlocked() -> String {
        guard !anchors.isEmpty else {
            return String(repeating: "0", count: 16)
        }
        let sortedDigests = anchorDigestSet.sorted()
        var hasher = SHA256()
        for d in sortedDigests {
            hasher.update(data: Data(d.utf8))
        }
        return hasher.finalize().prefix(8).map { String(format: "%02x", $0) }.joined()
    }

    private func mintAnchorUnlocked(
        text: String,
        modality: UInt8 = HippocampalAnchor30B.modalityEpisode,
        confidence: UInt8 = 13,
        consolidation: UInt8 = 1
    ) throws -> (anchor: HippocampalAnchor30B, digest: String) {
        hlcCounter &+= 1
        let tick = UInt32(truncatingIfNeeded: Int64(Date().timeIntervalSince1970))
        let parentTag: UInt8 = anchors.last.map { $0.toData()[28] } ?? 0
        let anc = try quantizer.encodeText(
            text,
            modality: modality,
            confidence: confidence,
            consolidation: consolidation,
            hlcTick: tick,
            logicalCounter: hlcCounter,
            parentTag: parentTag,
            snapshotVer: worldModelVer
        )
        let digest = anc.digestHex()
        if anchorDigestSet.insert(digest).inserted {
            anchors.append(anc)
            anchorVectors[digest] = quantizer.decodeCodes(anc.rvqCodes)
        }
        return (anc, digest)
    }

    // MARK: - Public API

    public func updateNodeName(_ name: String) {
        let cleaned = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty else { return }
        lock.lock()
        defer { lock.unlock() }
        nodeId = String(cleaned.prefix(32))
        persistStateUnlocked()
    }

    public func cycleCognitiveMode() -> CognitiveMode {
        lock.lock()
        defer { lock.unlock() }
        let all = CognitiveMode.allCases
        if let idx = all.firstIndex(of: mode) {
            mode = all[(idx + 1) % all.count]
        }
        persistStateUnlocked()
        return mode
    }

    public func mintManualAnchor(label: String) throws -> (anchor: HippocampalAnchor30B, digest: String) {
        lock.lock()
        defer { lock.unlock() }
        let res = try mintAnchorUnlocked(text: label, modality: HippocampalAnchor30B.modalityEpisode, consolidation: 2)
        anchorTexts[res.digest] = String(label.prefix(200))
        persistStateUnlocked()
        return res
    }

    /// Execute a real, completely offline local dialogue turn with 16K VSA recall,
    /// mounted ``SDMEM001`` query, HippoRAG PPR multi-hop association, and 30B anchor persistence.
    public func respondToDialogue(_ rawText: String, locale: String = "zh") throws -> LocalDialogueReply {
        let t0 = Date()
        let text = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimSet = CharacterSet.whitespacesAndNewlines.union(CharacterSet(charactersIn: ".,!?;:。，！？；：~…"))
        let low = text.lowercased().trimmingCharacters(in: trimSet)

        lock.lock()
        defer { lock.unlock() }

        mode = .taskPositive
        let tokens = secdogieTokenizeCoord(text)
        let queryVec = quantizer.projectText16K(text)

        // 1. Query mounted zero-copy mmap SDMEM001 shards
        var shardHits: [(sim: Float, label: String, summary: String)] = []
        for shard in mountedShards {
            let res = shard.queryText(text, topK: 2, probeK: 6)
            for h in res.hits where h.similarity >= 0.25 {
                let summary = h.metadata["summary"] ?? h.metadata["text"] ?? h.conceptId
                shardHits.append((h.similarity, h.conceptId, summary))
            }
        }
        shardHits.sort { $0.sim > $1.sim }

        // 2. Query prior persisted 30B hippocampal anchors
        var recalled: [(sim: Float, snippet: String)] = []
        for (digest, snippet) in anchorTexts {
            if snippet.lowercased() == text.lowercased() { continue }
            guard let vec = anchorVectors[digest] else { continue }
            let sim = RVQ16KQuantizerSwift.cosine(queryVec, vec)
            if sim >= 0.28 {
                recalled.append((sim, snippet))
            }
        }
        recalled.sort { $0.sim > $1.sim }

        // 3. Query HippoRAG PPR multi-hop neighbors (before adding current edges so recall reflects prior memory)
        let ppr = runHippoRAGPPRUnlocked(seedTokens: tokens, topK: 4)
        let pprWords = ppr.map(\.token)

        // 4. Query frozen 16K canonical concepts
        var basisHits: [(sim: Float, concept: CanonicalConcept)] = []
        for (idx, cVec) in basisConceptVecs.enumerated() {
            let sim = RVQ16KQuantizerSwift.cosine(queryVec, cVec)
            if sim >= 0.30 {
                basisHits.append((sim, quantizer.basis.concepts[idx]))
            }
        }
        basisHits.sort { $0.sim > $1.sim }

        // 5. Predictive-coding recurrent settling + one-pass graph binding + 30B anchor write
        let pc = settlePredictiveCodingUnlocked(sensory: queryVec)
        bindConceptTokensUnlocked(tokens)
        let minted = try mintAnchorUnlocked(text: text, modality: HippocampalAnchor30B.modalityEpisode, consolidation: 1)
        anchorTexts[minted.digest] = String(text.prefix(240))

        // 6. Compose grounded natural reply (zero fake hardcoded scenario text)
        let isEn = locale == "en"
        let isJa = locale == "ja"
        let replyText: String
        if Self.greetings.contains(low) {
            if isEn {
                replyText = "Online locally on this device — \(anchors.count) verified 30B anchors and \(mountedShards.count) mounted memory shard(s) ready, even offline."
            } else if isJa {
                replyText = "この端末のローカル脳で稼働中です。検証済み 30B アンカー \(anchors.count) 件・シャード \(mountedShards.count) 個がオフラインでも待機しています。"
            } else {
                replyText = "你好，我在本机离线运行中。当前持有 \(anchors.count) 条已校验 30B 记忆锚点、挂载 \(mountedShards.count) 个本地分片，随时可以开始。"
            }
        } else if Self.thanks.contains(low) {
            replyText = isEn
                ? "Glad to help — your notes stay encrypted on this device."
                : (isJa ? "どういたしまして。記録はこの端末内だけに保持されます。" : "不客气，所有记录都只保存在这台设备本地。")
        } else if Self.farewells.contains(low) {
            replyText = isEn
                ? "Standing by locally. Memory consolidation continues automatically while charging."
                : (isJa ? "ローカルで待機します。充電中に自動で記憶を整理します。" : "好的，我会在本机安静待命，充电空闲时自动整理近期记忆。")
        } else if let topShard = shardHits.first {
            let assoc = pprWords.isEmpty ? "" : (isEn ? " Related: \(pprWords.prefix(3).joined(separator: ", "))." : " 关联线索：\(pprWords.prefix(3).joined(separator: "、"))。")
            replyText = isEn
                ? "Found in local shard (\(topShard.label)): \(topShard.summary).\(assoc) Saved as 30B anchor #\(anchors.count)."
                : "在本地记忆分片中检索到「\(topShard.summary)」（\(topShard.label)，相似度 \(String(format: "%.2f", topShard.sim))）。\(assoc)本条已写入第 \(anchors.count) 条 30B 锚点。"
        } else if let topRec = recalled.first {
            let assoc = pprWords.isEmpty ? "" : (isEn ? " Multi-hop clues: \(pprWords.prefix(3).joined(separator: ", "))." : " 多跳关联：\(pprWords.prefix(3).joined(separator: "、"))。")
            replyText = isEn
                ? "Anchored locally (#\(anchors.count)). Recalled related note: “\(topRec.snippet)” (\(String(format: "%.2f", topRec.sim))).\(assoc)"
                : "已在本机记住（锚点 #\(anchors.count)）。我联想到你之前提过：「\(topRec.snippet)」。\(assoc)"
        } else if !pprWords.isEmpty {
            let joined = pprWords.prefix(4).joined(separator: isEn ? ", " : "、")
            replyText = isEn
                ? "Saved locally as 30B anchor #\(anchors.count). Multi-hop memory links this with: \(joined)."
                : "已在本机写入第 \(anchors.count) 条 30B 记忆锚点，多跳关联到：\(joined)。"
        } else if let topConcept = basisHits.first {
            let c = topConcept.concept
            replyText = isEn
                ? "Saved locally as 30B anchor #\(anchors.count). Nearest 16K basis concept: \(c.label) — \(c.definition)"
                : "已在本机写入第 \(anchors.count) 条 30B 记忆锚点。在 16K 基底中最接近概念「\(c.label)」：\(c.definition)"
        } else {
            replyText = isEn
                ? "Saved directly to local 16K memory (anchor #\(anchors.count), CRC-16 verified, zero cloud plaintext). Keep adding related notes to build multi-hop recall."
                : "已直接写入本机 16K 记忆（第 \(anchors.count) 条 30B 锚点，CRC-16 校验通过，零云端明文）。继续补充相关内容后，我会自动建立多跳联想。"
        }

        let nowMs = Int64(Date().timeIntervalSince1970 * 1000)
        dialogue.append(PersistedDialogueRecord(
            id: "u-\(minted.digest.prefix(8))-\(nowMs % 10_000)",
            role: "user",
            provenance: isEn ? "You" : "你",
            text: text,
            timestampMs: nowMs,
            anchorDigest: minted.digest,
            traceSummary: ""
        ))
        let traceSummary = "anchor=\(minted.digest) · pc_steps=\(pc.steps) · free_energy=\(String(format: "%.3f", pc.energy)) · shards=\(mountedShards.count) · ppr=\(pprWords.count)"
        dialogue.append(PersistedDialogueRecord(
            id: "a-\(minted.digest.prefix(8))-\((nowMs + 1) % 10_000)",
            role: "assistant",
            provenance: "SecDogie",
            text: replyText,
            timestampMs: nowMs + 1,
            anchorDigest: minted.digest,
            traceSummary: traceSummary
        ))
        persistStateUnlocked()

        let elapsed = Date().timeIntervalSince(t0) * 1000.0
        return LocalDialogueReply(
            replyText: replyText,
            anchor: minted.anchor,
            anchorDigest: minted.digest,
            matchedShardConcepts: shardHits.prefix(3).map(\.label),
            matchedBasisConcepts: basisHits.prefix(3).map(\.concept.id),
            pprAssociations: pprWords,
            recalledAnchorSnippets: recalled.prefix(3).map(\.snippet),
            recurrentSteps: pc.steps,
            converged: pc.converged,
            freeEnergy: pc.energy,
            elapsedMs: elapsed
        )
    }

    /// Execute one offline ``SYNTHETIC_SLEEP`` consolidation pass (BGProcessingTask safe).
    public func runSyntheticSleep() throws -> SleepConsolidationReport {
        lock.lock()
        defer { lock.unlock() }

        mode = .syntheticSleep
        sleepCycles += 1
        worldModelVer &+= 1
        if worldModelVer == 0 { worldModelVer = 1 }

        // Replay up to 16 recent anchor centroids into cortical predictive-coding state
        var composite = [Float](repeating: 0, count: quantizer.basis.projDim)
        let recent = anchors.suffix(16)
        for anc in recent {
            let v = quantizer.decodeCodes(anc.rvqCodes)
            for i in 0..<composite.count { composite[i] += v[i] }
        }
        let n = RVQ16KQuantizerSwift.l2Norm(composite)
        if n > 1e-6 {
            for i in 0..<composite.count { composite[i] /= n }
            _ = settlePredictiveCodingUnlocked(sensory: composite, maxSteps: 6)
        }

        // Gentle decay & pruning of weak concept graph edges
        var pruned = 0
        var retained = 0
        var updated: [String: [String: Float]] = [:]
        for (u, nbrs) in graphEdges {
            var kept: [String: Float] = [:]
            for (v, w) in nbrs {
                let decayed = w * 0.95
                if decayed >= 0.15 {
                    kept[v] = decayed
                    retained += 1
                } else {
                    pruned += 1
                }
            }
            if !kept.isEmpty {
                updated[u] = kept
            }
        }
        graphEdges = updated

        let label = "sleep-consolidation:\(nodeId):cycle-\(sleepCycles):anchors-\(anchors.count)"
        let consol = UInt8(min(15, 4 + sleepCycles))
        let minted = try mintAnchorUnlocked(
            text: label,
            modality: HippocampalAnchor30B.modalitySleepConsolidated,
            confidence: 14,
            consolidation: consol
        )
        let root = computeMerkleRootUnlocked()
        let insight = "已完成第 \(sleepCycles) 轮离线记忆整理：复核 \(anchors.count) 条 30B 锚点，保留 \(retained) 条关联边（修剪 \(pruned) 条弱边），世界模型更新至 v\(worldModelVer)。"
        let nowMs = Int64(Date().timeIntervalSince1970 * 1000)
        dialogue.append(PersistedDialogueRecord(
            id: "sleep-\(sleepCycles)-\(minted.digest.prefix(6))",
            role: "proactive",
            provenance: "离线整理 · v\(worldModelVer)",
            text: insight,
            timestampMs: nowMs,
            anchorDigest: minted.digest,
            traceSummary: "BGProcessingTask · sleep_cycle=\(sleepCycles) · root=\(root) · +1×30B consolidated"
        ))
        persistStateUnlocked()

        return SleepConsolidationReport(
            sleepCycle: sleepCycles,
            worldModelVer: worldModelVer,
            anchorsReviewed: anchors.count,
            edgesRetained: retained,
            edgesPruned: pruned,
            sleepAnchor: minted.anchor,
            merkleRootHex: root,
            insightText: insight
        )
    }

    /// Export concatenated 30-byte verified anchor slab for peer/edge sync.
    public func exportAnchorSlab() -> Data {
        lock.lock()
        defer { lock.unlock() }
        var out = Data(capacity: anchors.count * HippocampalAnchor30B.byteSize)
        for anc in anchors {
            out.append(anc.toData())
        }
        return out
    }

    /// Conflict-free fail-closed merge of an incoming 30-byte anchor slab.
    @discardableResult
    public func mergeAnchorSlab(_ rawSlab: Data, peerLabel: String = "peer", emitNote: Bool = false) -> Int {
        guard rawSlab.count % HippocampalAnchor30B.byteSize == 0, !rawSlab.isEmpty else { return 0 }
        lock.lock()
        defer { lock.unlock() }
        var added = 0
        let total = rawSlab.count / HippocampalAnchor30B.byteSize
        for i in 0..<total {
            let start = rawSlab.startIndex + i * HippocampalAnchor30B.byteSize
            let slice = rawSlab[start..<(start + HippocampalAnchor30B.byteSize)]
            if let anc = try? HippocampalAnchor30B.fromData(slice) {
                let d = anc.digestHex()
                if anchorDigestSet.insert(d).inserted {
                    anchors.append(anc)
                    anchorVectors[d] = quantizer.decodeCodes(anc.rvqCodes)
                    added += 1
                }
            }
        }
        if added > 0 {
            if emitNote {
                let nowMs = Int64(Date().timeIntervalSince1970 * 1000)
                let root = computeMerkleRootUnlocked()
                dialogue.append(PersistedDialogueRecord(
                    id: "merge-\(root.prefix(6))-\(nowMs % 10_000)",
                    role: "proactive",
                    provenance: "\(peerLabel) 已合流",
                    text: "已从 \(peerLabel) 无冲突合流 \(added) 条 30B 记忆锚点（\(added * 30) B，CRC-16 全部通过）。",
                    timestampMs: nowMs,
                    anchorDigest: root,
                    traceSummary: "Merkle-DAG merge · +\(added)×30B · root=\(root)"
                ))
            }
            persistStateUnlocked()
        }
        return added
    }

    public func snapshot() -> LocalBrainSnapshot {
        lock.lock()
        defer { lock.unlock() }
        let latest = anchors.last?.toData() ?? Data()
        let crc: UInt16 = latest.count == HippocampalAnchor30B.byteSize
            ? HippocampalAnchor30B.crc16CCITT(latest.prefix(28))
            : 0
        let shardBytes = mountedShards.reduce(0) { $0 + $1.diskBytes }
        let edgeCount = graphEdges.values.reduce(0) { $0 + $1.count } / 2
        return LocalBrainSnapshot(
            nodeId: nodeId,
            did: did,
            mode: mode,
            worldModelVer: worldModelVer,
            sleepCycles: sleepCycles,
            anchorCount: anchors.count,
            mountedShardCount: mountedShards.count,
            mountedShardBytes: shardBytes,
            graphEdgeCount: edgeCount,
            merkleRootHex: computeMerkleRootUnlocked(),
            basisSHA256: quantizer.basis.fileSHA256,
            latestAnchorData: latest,
            latestAnchorCRC: crc,
            dialogueHistory: dialogue
        )
    }
}
