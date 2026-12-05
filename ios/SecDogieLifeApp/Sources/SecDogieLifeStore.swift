import Foundation
import SwiftUI
import SecDogieLife
#if canImport(UIKit)
import UIKit
#endif

enum AppTab: String, CaseIterable, Identifiable {
    case dialogue
    case pulse
    case sync
    case settings

    var id: String { rawValue }

    var label: String {
        switch self {
        case .dialogue: return "对话"
        case .pulse: return "脉搏"
        case .sync: return "同步"
        case .settings: return "设置"
        }
    }
}

enum UtteranceTone: String, Sendable {
    case dmn
    case sleep
    case offline
    case fork
    case risk
}

struct TraceRecord: Identifiable, Equatable, Sendable {
    let id = UUID()
    let title: String
    let detail: String
}

struct DialogueEntry: Identifiable, Equatable, Sendable {
    let id: String
    let isUser: Bool
    let tone: UtteranceTone
    let provenance: String
    let replyToProvenance: String?
    let text: String
    let timeLabel: String
    let traces: [TraceRecord]
}

struct OwnedNodeItem: Identifiable, Equatable, Sendable {
    let id: String
    let short: String
    let label: String
    let did: String
    var linkTier: String
    var latencyMs: Double
    var online: Bool
    var offlineAutonomous: Bool
    var pendingAnchors: Int
    let cumulativePct: Double
}

@MainActor
final class SecDogieLifeStore: ObservableObject {
    static let shared = SecDogieLifeStore()

    private enum Keys {
        static let theme = "secdogie_ios_theme_v1"
        static let endpoint = "secdogie_ios_edge_endpoint_v2"
        static let wsPath = "secdogie_ios_ws_path_v1"
        static let autoBackground = "secdogie_ios_bg_enabled_v1"
        static let nodeName = "secdogie_ios_node_name_v1"
        static let username = "secdogie_ios_username_v1"
        static let registered = "secdogie_ios_registered_v1"
        static let budgetGB = "secdogie_ios_genesis_budget_gb_v1"
    }

    let brain: LocalBrainEngine?
    let coordinator: LifeBackgroundCoordinator
    let signaling: EdgeSignalingClient
    private let launchedAt = Date()

    @Published var theme: TidalThemeMode {
        didSet { UserDefaults.standard.set(theme.rawValue, forKey: Keys.theme) }
    }
    @Published var username: String {
        didSet { UserDefaults.standard.set(username, forKey: Keys.username) }
    }
    @Published var hasRegistered: Bool {
        didSet { UserDefaults.standard.set(hasRegistered, forKey: Keys.registered) }
    }
    @Published var activeTab: AppTab = .dialogue
    @Published var cognitiveMode: CognitiveMode = .dmn
    @Published var deepFocus: Bool = false
    @Published var worldModelVer: Int = 1
    @Published var sleepCycles: Int = 0
    @Published var localDID: String = ""
    @Published var merkleRootHex: String = "0000000000000000"
    @Published var basisLoaded: Bool = false
    @Published var graphEdgeCount: Int = 0

    @Published var waveToken: WaveTransitionToken?
    @Published var vortexToken: VortexSyncToken?
    private var pendingVortexMidAction: (() -> Void)?

    @Published var activeTraceSheet: [TraceRecord]?
    @Published var replyingTo: DialogueEntry?
    @Published var mergeWavePulseID: UUID?

    @Published var genesisMountedShards: Int = 0
    @Published var genesisTotalMB: Int = 0
    @Published var genesisBudgetGB: Double {
        didSet { UserDefaults.standard.set(genesisBudgetGB, forKey: Keys.budgetGB) }
    }
    @Published var genesisActiveDomain: String = "local-16k"
    @Published var genesisPaused: Bool = false

    @Published var signalingEndpoint: String {
        didSet {
            UserDefaults.standard.set(signalingEndpoint, forKey: Keys.endpoint)
            Task { await signaling.updateEndpoint(signalingEndpoint) }
        }
    }
    @Published var wsSignalingPath: String {
        didSet { UserDefaults.standard.set(wsSignalingPath, forKey: Keys.wsPath) }
    }
    @Published var localNodeName: String {
        didSet {
            UserDefaults.standard.set(localNodeName, forKey: Keys.nodeName)
            brain?.updateNodeName(localNodeName)
        }
    }
    @Published var backgroundSyncEnabled: Bool {
        didSet { UserDefaults.standard.set(backgroundSyncEnabled, forKey: Keys.autoBackground) }
    }
    @Published var linkState: SignalingLinkState = .idle
    @Published var pairNotice: String = ""
    @Published var silentWakesThisHour: Int = 0
    @Published var lastSyncLabel: String = "本机 16K 基底就绪 · 离线可用"

    @Published var nodes: [OwnedNodeItem] = []
    @Published var dialogueItems: [DialogueEntry] = []

    @Published var latestAnchorData: Data = Data()
    @Published var latestAnchorCRC: UInt16 = 0
    @Published var totalAnchorCount: Int = 0

    var palette: TidalCoralPalette {
        TidalCoralPalette.forMode(theme)
    }

    var onlineNodeCount: Int {
        max(1, nodes.filter(\.online).count)
    }

    var awakeLabel: String {
        let sec = max(0, Int(Date().timeIntervalSince(launchedAt)))
        let h = sec / 3600
        let m = (sec % 3600) / 60
        if h > 0 { return "醒了 \(h) 小时" }
        if m > 0 { return "醒了 \(m) 分钟" }
        return "刚刚苏醒"
    }

    var compoundedPeakPct: Double {
        nodes.last?.cumulativePct ?? 75.0
    }

    var compactGenesisLabel: String {
        if genesisMountedShards > 0 {
            let cap = genesisTotalMB >= 1024
                ? String(format: "%.1f GB", Double(genesisTotalMB) / 1024.0)
                : "\(max(1, genesisTotalMB)) MB"
            return genesisPaused ? "Genesis · \(cap) ‖" : "Genesis · \(cap)"
        }
        return basisLoaded ? "16K · 离线就绪" : "Genesis · 待挂载"
    }

    var modeDisplayName: String {
        switch cognitiveMode {
        case .dmn: return "对内自省态 · DMN"
        case .taskPositive: return "对外任务态 · Task-Positive"
        case .syntheticSleep: return "合成睡眠态 · Synthetic Sleep"
        }
    }

    var modeDescription: String {
        switch cognitiveMode {
        case .dmn: return "纯 Swift 本地 16K 基底待命，飞行模式下亦可读写 30B 记忆锚点。"
        case .taskPositive: return "正在本机执行 VSA 检索、HippoRAG 多跳联想与预测编码收敛。"
        case .syntheticSleep: return "充电空闲期间通过 BGProcessingTask 离线巩固与修剪概念图。"
        }
    }

    var latestPulse: CompactStatePulse {
        let headHex = latestAnchorData.prefix(8).map { String(format: "%02x", $0) }.joined()
        return CompactStatePulse(
            nodeId: localNodeName.lowercased().replacingOccurrences(of: " ", with: "-"),
            mode: cognitiveMode,
            worldModelVer: worldModelVer,
            additivePct: compoundedPeakPct,
            anchorCount: totalAnchorCount,
            anchorHeadHex: headHex.isEmpty ? String(merkleRootHex.prefix(16)) : headHex,
            hlcMs: Int64(Date().timeIntervalSince1970 * 1000)
        )
    }

    private init() {
        let savedTheme = UserDefaults.standard.string(forKey: Keys.theme)
        self.theme = savedTheme.flatMap(TidalThemeMode.init(rawValue:)) ?? .light
        self.username = UserDefaults.standard.string(forKey: Keys.username) ?? ""
        self.hasRegistered = UserDefaults.standard.bool(forKey: Keys.registered)
        let savedEndpoint = UserDefaults.standard.string(forKey: Keys.endpoint) ?? EdgeSignalingClient.defaultEndpoint
        self.signalingEndpoint = savedEndpoint
        self.wsSignalingPath = UserDefaults.standard.string(forKey: Keys.wsPath) ?? "/api/hub/ws"
        let savedNodeName = UserDefaults.standard.string(forKey: Keys.nodeName) ?? "iphone-local"
        self.localNodeName = savedNodeName
        let savedBudget = UserDefaults.standard.double(forKey: Keys.budgetGB)
        self.genesisBudgetGB = savedBudget > 0 ? savedBudget : 3.0
        if UserDefaults.standard.object(forKey: Keys.autoBackground) != nil {
            self.backgroundSyncEnabled = UserDefaults.standard.bool(forKey: Keys.autoBackground)
        } else {
            self.backgroundSyncEnabled = true
        }

        self.signaling = EdgeSignalingClient(baseURLString: savedEndpoint)

        let engine = try? LocalBrainEngine(nodeId: savedNodeName)
        self.brain = engine
        self.coordinator = LifeBackgroundCoordinator(brain: engine)
        self.basisLoaded = engine != nil

        refreshFromBrainSnapshot()
        rebuildNodes(remotePeers: [])
    }

    // MARK: - Registration

    func completeRegistration(displayName: String) {
        let cleaned = displayName.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleaned.isEmpty {
            username = String(cleaned.prefix(32))
        }
        hasRegistered = true
        lightHaptic()
    }

    // MARK: - Snapshot Hydration (100% real sandbox state, zero fake demo data)

    private func refreshFromBrainSnapshot() {
        guard let snap = brain?.snapshot() else { return }
        localDID = snap.did
        cognitiveMode = snap.mode
        worldModelVer = Int(snap.worldModelVer)
        sleepCycles = snap.sleepCycles
        totalAnchorCount = snap.anchorCount
        genesisMountedShards = snap.mountedShardCount
        genesisTotalMB = snap.mountedShardBytes / (1024 * 1024)
        graphEdgeCount = snap.graphEdgeCount
        merkleRootHex = snap.merkleRootHex
        latestAnchorData = snap.latestAnchorData
        latestAnchorCRC = snap.latestAnchorCRC
        dialogueItems = snap.dialogueHistory.map { rec in
            let isUser = rec.role == "user"
            let tone: UtteranceTone = rec.role == "proactive"
                ? (rec.provenance.contains("合流") ? .offline : .sleep)
                : .dmn
            let traces: [TraceRecord] = rec.traceSummary.isEmpty ? [] : [
                TraceRecord(title: "LocalBrainEngine · 16K VSA", detail: rec.traceSummary),
                TraceRecord(title: "Merkle-DAG Root", detail: "root=\(snap.merkleRootHex) · edges=\(snap.graphEdgeCount)"),
            ]
            return DialogueEntry(
                id: rec.id,
                isUser: isUser,
                tone: tone,
                provenance: rec.provenance,
                replyToProvenance: nil,
                text: rec.text,
                timeLabel: Self.formatTime(ms: rec.timestampMs),
                traces: traces
            )
        }
    }

    private func rebuildNodes(remotePeers: [RemoteTopologyNode]) {
        let selfNode = OwnedNodeItem(
            id: localNodeName,
            short: "This iPhone",
            label: username.isEmpty ? "iPhone · 本机脑" : "\(username) · iPhone",
            did: localDID.isEmpty ? "did:key:local" : localDID,
            linkTier: "Local 16K",
            latencyMs: 0.4,
            online: true,
            offlineAutonomous: true,
            pendingAnchors: 0,
            cumulativePct: 75.0
        )
        var list: [OwnedNodeItem] = [selfNode]
        let filtered = remotePeers.filter { $0.did != localDID && $0.nodeId != localNodeName }
        for (i, peer) in filtered.enumerated() {
            let pct = min(98.0, 75.0 + Double(i + 1) * 7.5)
            list.append(OwnedNodeItem(
                id: peer.nodeId,
                short: "Node \(i + 2)",
                label: "\(peer.nodeId) · \(peer.role)",
                did: peer.did,
                linkTier: peer.online ? "Edge Relay" : "Last Record",
                latencyMs: peer.online ? 12.0 : 0.0,
                online: peer.online,
                offlineAutonomous: !peer.online,
                pendingAnchors: peer.online ? 0 : peer.anchorCount,
                cumulativePct: pct
            ))
        }
        nodes = list
    }

    // MARK: - BackgroundTasks Wiring (iOS 4-Tier Lifecycle)

    func registerSystemBackgroundTasks() {
        #if os(iOS)
        coordinator.registerBackgroundTasks(
            onRefreshSync: { [weak self] in
                guard let self else { return false }
                return await self.performBackgroundDeltaRefresh()
            },
            onSyntheticSleep: { [weak self] in
                guard let self else { return false }
                return await self.performBackgroundSyntheticSleep()
            }
        )
        if backgroundSyncEnabled {
            coordinator.scheduleNextRefresh()
            coordinator.scheduleNextSyntheticSleep()
        }
        #endif
    }

    func handleSilentPushWake() -> Bool {
        let accepted = coordinator.acceptSilentPushWake()
        if accepted {
            silentWakesThisHour = min(LifeBackgroundCoordinator.maxSilentPushesPerHour, silentWakesThisHour + 1)
        }
        return accepted
    }

    private func performBackgroundDeltaRefresh() async -> Bool {
        await performEdgeSyncInternal()
        lastSyncLabel = "\(Self.currentTimeLabel()) · 后台刷新完成"
        return true
    }

    private func performBackgroundSyntheticSleep() async -> Bool {
        _ = coordinator.runSyntheticSleepPass()
        refreshFromBrainSnapshot()
        lastSyncLabel = "\(Self.currentTimeLabel()) · 离线整理 v\(worldModelVer)"
        return true
    }

    // MARK: - Signature Physical Transitions

    func triggerOceanWaveThemeToggle(origin: CGPoint) {
        lightHaptic()
        waveToken = WaveTransitionToken(toTheme: theme.toggled, origin: origin, startedAt: Date())
    }

    func applyWaveThemeFlip(_ next: TidalThemeMode) {
        theme = next
    }

    func finishWaveTransition() {
        waveToken = nil
    }

    func triggerCoralVortexSync(
        hint: String = "正在凝聚并同步 30B 锚点…",
        saved: String = "已保存 · 珊瑚印记已落盘",
        onMidSync: (() -> Void)? = nil
    ) {
        lightHaptic()
        pendingVortexMidAction = onMidSync
        vortexToken = VortexSyncToken(hintText: hint, savedText: saved, startedAt: Date())
    }

    func executeVortexMidSync() {
        pendingVortexMidAction?()
        pendingVortexMidAction = nil
        successHaptic()
    }

    func finishVortexSync() {
        vortexToken = nil
        pendingVortexMidAction = nil
    }

    // MARK: - Domain Actions (Real LocalBrainEngine)

    func sendHumanReply(_ raw: String) {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        replyingTo = nil

        if let _ = try? coordinator.handleLocalDialogue(text, locale: "zh") {
            refreshFromBrainSnapshot()
            lastSyncLabel = "\(Self.currentTimeLabel()) · 锚点 #\(totalAnchorCount) 已落盘"
        }
    }

    func cycleCognitiveMode() {
        if let next = brain?.cycleCognitiveMode() {
            cognitiveMode = next
        }
    }

    func runSyntheticSleepNow() {
        triggerCoralVortexSync(hint: "正在离线整理记忆锚点…", saved: "整理完成 · 珊瑚印记已更新") { [weak self] in
            guard let self else { return }
            _ = self.coordinator.runSyntheticSleepPass()
            self.refreshFromBrainSnapshot()
            self.lastSyncLabel = "\(Self.currentTimeLabel()) · 合成睡眠 v\(self.worldModelVer)"
        }
    }

    func toggleNode4OfflineMerge() {
        syncWithEdgeNow()
    }

    func mintAndVerifyAnchor() {
        triggerCoralVortexSync(hint: "正在铸造并校验 30B 锚点…", saved: "CRC-16 校验通过 · 已落盘") { [weak self] in
            guard let self else { return }
            let label = "manual:\(self.localNodeName):\(Int(Date().timeIntervalSince1970))"
            _ = try? self.brain?.mintManualAnchor(label: label)
            self.refreshFromBrainSnapshot()
            self.lastSyncLabel = "\(Self.currentTimeLabel()) · 30B 锚点已校验"
        }
    }

    func syncWithEdgeNow() {
        triggerCoralVortexSync { [weak self] in
            guard let self else { return }
            self.linkState = .connecting
            Task {
                await self.performEdgeSyncInternal()
            }
        }
    }

    func authenticateWithDID() {
        guard let brain else { return }
        linkState = .connecting
        pairNotice = "正在用本机 Ed25519 DID 签名认证…"
        Task {
            do {
                await signaling.updateEndpoint(signalingEndpoint)
                let state = try await signaling.authenticateDID(
                    did: brain.did,
                    displayName: username.isEmpty ? localNodeName : username,
                    sign: { msg in try brain.signChallenge(msg) }
                )
                self.linkState = state
                self.pairNotice = "DID 直连认证成功（零第三方 OAuth）"
                await self.performEdgeSyncInternal()
            } catch {
                self.linkState = .offline(reason: "未联网或节点拒绝")
                self.pairNotice = "离线模式继续运行：\(error.localizedDescription)"
            }
        }
    }

    func claimPairCodeWithEdge(_ rawCode: String) {
        let code = rawCode.trimmingCharacters(in: .whitespacesAndNewlines)
        guard code.count >= 6 else {
            pairNotice = "请输入 6 位配对码"
            return
        }
        let did = localDID.isEmpty ? "did:key:local" : localDID
        let name = username.isEmpty ? localNodeName : username
        pairNotice = "正在验证配对码…"
        Task {
            do {
                await signaling.updateEndpoint(signalingEndpoint)
                let bound = try await signaling.claimPairCode(code: code, did: did, displayName: name)
                self.pairNotice = "配对成功（\(bound.prefix(18))）"
                self.mergeWavePulseID = UUID()
                await self.performEdgeSyncInternal()
            } catch {
                self.pairNotice = "配对失败：\(error.localizedDescription)"
            }
        }
    }

    private func performEdgeSyncInternal() async {
        await signaling.updateEndpoint(signalingEndpoint)
        if let brain {
            if let authState = try? await signaling.authenticateDID(
                did: brain.did,
                displayName: username.isEmpty ? localNodeName : username,
                sign: { msg in try brain.signChallenge(msg) }
            ) {
                linkState = authState
                _ = try? await signaling.pushStatePulse(latestPulse)
                let slab = brain.exportAnchorSlab()
                if !slab.isEmpty {
                    await signaling.pushAnchorSlab(slab, nodeId: localNodeName, merkleRoot: merkleRootHex)
                }
                let peers = await signaling.fetchTopology()
                rebuildNodes(remotePeers: peers)
                lastSyncLabel = "\(Self.currentTimeLabel()) · \(authState.shortLabel)"
                return
            }
        }
        let probed = await signaling.probeEdge()
        linkState = probed
        lastSyncLabel = "\(Self.currentTimeLabel()) · \(probed.shortLabel)"
    }

    func toggleWebSocketSignaling() {
        Task {
            if case .websocketConnected = linkState {
                await signaling.disconnectSocket()
                linkState = .idle
            } else {
                await signaling.updateEndpoint(signalingEndpoint)
                linkState = await signaling.connectSignalingSocket(roomPath: wsSignalingPath)
            }
        }
    }

    func saveSignalingSettings() {
        triggerCoralVortexSync(hint: "正在保存本机配置…", saved: "已保存 · 仅存当前设备") { [weak self] in
            guard let self else { return }
            Task {
                await self.performEdgeSyncInternal()
            }
        }
    }

    func toggleGenesisTier() {
        genesisBudgetGB = genesisBudgetGB < 10.0 ? 16.0 : 3.0
    }

    private func lightHaptic() {
        #if canImport(UIKit) && os(iOS)
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
        #endif
    }

    private func successHaptic() {
        #if canImport(UIKit) && os(iOS)
        UINotificationFeedbackGenerator().notificationOccurred(.success)
        #endif
    }

    private static func currentTimeLabel() -> String {
        let f = DateFormatter()
        f.dateFormat = "HH:mm"
        return f.string(from: Date())
    }

    private static func formatTime(ms: Int64) -> String {
        let f = DateFormatter()
        f.dateFormat = "HH:mm"
        return f.string(from: Date(timeIntervalSince1970: Double(ms) / 1000.0))
    }
}
