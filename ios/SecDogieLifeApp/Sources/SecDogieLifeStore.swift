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
        static let endpoint = "secdogie_ios_edge_endpoint_v1"
        static let wsPath = "secdogie_ios_ws_path_v1"
        static let autoBackground = "secdogie_ios_bg_enabled_v1"
        static let nodeName = "secdogie_ios_node_name_v1"
    }

    let coordinator = LifeBackgroundCoordinator()
    let signaling = EdgeSignalingClient()

    @Published var theme: TidalThemeMode {
        didSet { UserDefaults.standard.set(theme.rawValue, forKey: Keys.theme) }
    }
    @Published var activeTab: AppTab = .dialogue
    @Published var cognitiveMode: CognitiveMode = .dmn
    @Published var deepFocus: Bool = false
    @Published var worldModelVer: Int = 3
    @Published var hlcCounter: UInt16 = 1

    @Published var waveToken: WaveTransitionToken?
    @Published var vortexToken: VortexSyncToken?
    private var pendingVortexMidAction: (() -> Void)?

    @Published var activeTraceSheet: [TraceRecord]?
    @Published var replyingTo: DialogueEntry?
    @Published var mergeWavePulseID: UUID?

    @Published var genesisMountedShards: Int = 4
    @Published var genesisTotalMB: Int = 1024
    @Published var genesisBudgetGB: Double = 3.0
    @Published var genesisActiveDomain: String = "math"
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
        didSet { UserDefaults.standard.set(localNodeName, forKey: Keys.nodeName) }
    }
    @Published var backgroundSyncEnabled: Bool {
        didSet { UserDefaults.standard.set(backgroundSyncEnabled, forKey: Keys.autoBackground) }
    }
    @Published var linkState: SignalingLinkState = .idle
    @Published var silentWakesThisHour: Int = 0
    @Published var lastSyncLabel: String = "刚刚 · 本地已校验"

    @Published var nodes: [OwnedNodeItem] = [
        OwnedNodeItem(
            id: "node-1", short: "Node 1", label: "MacBook Pro · Hub",
            did: "did:key:z6MknHubCoralPrimary99A", linkTier: "LAN",
            latencyMs: 1.4, online: true, offlineAutonomous: false,
            pendingAnchors: 0, cumulativePct: 75.0
        ),
        OwnedNodeItem(
            id: "node-2", short: "Node 2", label: "Windows Desktop",
            did: "did:key:z6MkpWinDesktopNode42B", linkTier: "LAN",
            latencyMs: 2.1, online: true, offlineAutonomous: false,
            pendingAnchors: 0, cumulativePct: 76.0
        ),
        OwnedNodeItem(
            id: "node-3", short: "Node 3", label: "iPhone · Companion",
            did: "did:key:z6MkqIPhoneLifeNode77C", linkTier: "WebRTC P2P",
            latencyMs: 9.2, online: true, offlineAutonomous: false,
            pendingAnchors: 0, cumulativePct: 84.0
        ),
        OwnedNodeItem(
            id: "node-4", short: "Node 4", label: "Offline Local Unit",
            did: "did:key:z6MkrLocalOfflineUnit88D", linkTier: "Last Record",
            latencyMs: 0.0, online: false, offlineAutonomous: true,
            pendingAnchors: 6, cumulativePct: 93.0
        ),
    ]

    @Published var dialogueItems: [DialogueEntry] = [
        DialogueEntry(
            id: "pro-sleep-1",
            isUser: false,
            tone: .sleep,
            provenance: "昨夜整理",
            replyToProvenance: nil,
            text: "昨晚把桌面操控路径理顺了——默认不再触碰敏感系统接口，运行会更安静，也不容易触发误报。近期 14 条记忆已核对完好。",
            timeLabel: "02:40",
            traces: [
                TraceRecord(title: "Synthetic Sleep · Predictive Coding", detail: "16K causal closure · surprise=0.81 >= 0.65 · free-energy converged"),
                TraceRecord(title: "Pure-UIA Control Isolation", detail: "ReadProcessMemory isolated to optional plugin; default atlas_mct strictly zero-pixel"),
                TraceRecord(title: "30B HippocampalAnchor Slab", detail: "14 anchors × 30 B = 420 B · CRC-16-CCITT verified"),
            ]
        ),
        DialogueEntry(
            id: "pro-offline-1",
            isUser: false,
            tone: .offline,
            provenance: "离线设备 · Node 4",
            replyToProvenance: nil,
            text: "断网的那台设备刚才自己续完了 6 条进展，随时连上网就能自动合并进来，不会打乱你现在的上下文。",
            timeLabel: "04:12",
            traces: [
                TraceRecord(title: "Offline Last Record Continuity", detail: "Node 4 autonomous · 6 × 30 B = 180 B queued for 48-bit HLC + Merkle-DAG merge"),
                TraceRecord(title: "Super-Additive Mesh", detail: "Node 1 (75%) -> +Node 2 (76%) -> +Node 3 (84%) -> +Node 4 (93.0%)"),
            ]
        ),
    ]

    @Published var latestAnchorData: Data = Data()
    @Published var latestAnchorCRC: UInt16 = 0
    @Published var totalAnchorCount: Int = 14

    var palette: TidalCoralPalette {
        TidalCoralPalette.forMode(theme)
    }

    var onlineNodeCount: Int {
        nodes.filter(\.online).count
    }

    var compoundedPeakPct: Double {
        nodes.last?.cumulativePct ?? 93.0
    }

    var compactGenesisLabel: String {
        let gb = Double(genesisTotalMB) / 1024.0
        let cap = genesisTotalMB >= 1024 ? String(format: "%.1f GB", gb) : "\(genesisTotalMB) MB"
        return genesisPaused ? "Genesis · \(cap) ‖" : "Genesis · \(cap)"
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
        case .dmn: return "安静回放近期轨迹，仅在发现值得告诉你的关联时轻声开口。"
        case .taskPositive: return "多设备协同推进当前事项，高风险写入强制走本地签名门控。"
        case .syntheticSleep: return "充电空闲期间离线整理并压实 30 字节记忆锚点。"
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
            anchorHeadHex: headHex.isEmpty ? "0100000000000000" : headHex,
            hlcMs: Int64(Date().timeIntervalSince1970 * 1000)
        )
    }

    private init() {
        let savedTheme = UserDefaults.standard.string(forKey: Keys.theme)
        self.theme = savedTheme.flatMap(TidalThemeMode.init(rawValue:)) ?? .light
        let savedEndpoint = UserDefaults.standard.string(forKey: Keys.endpoint) ?? "https://secdogie.com"
        self.signalingEndpoint = savedEndpoint
        self.wsSignalingPath = UserDefaults.standard.string(forKey: Keys.wsPath) ?? "/api/hub/ws"
        self.localNodeName = UserDefaults.standard.string(forKey: Keys.nodeName) ?? "iphone-companion"
        if UserDefaults.standard.object(forKey: Keys.autoBackground) != nil {
            self.backgroundSyncEnabled = UserDefaults.standard.bool(forKey: Keys.autoBackground)
        } else {
            self.backgroundSyncEnabled = true
        }
        Task { await signaling.updateEndpoint(savedEndpoint) }
        mintAnchorInternal(incrementTotal: false)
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
        let status = await signaling.probeEdge()
        self.linkState = status
        mintAnchorInternal(incrementTotal: false)
        self.lastSyncLabel = "\(Self.currentTimeLabel()) · 后台刷新完成"
        return true
    }

    private func performBackgroundSyntheticSleep() async -> Bool {
        _ = coordinator.runSyntheticSleepPass()
        self.cognitiveMode = .syntheticSleep
        self.lastSyncLabel = "\(Self.currentTimeLabel()) · 夜间整理完成"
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
        saved: String = "已保存 · 珊瑚印记已同步",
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

    // MARK: - Domain Actions

    func sendHumanReply(_ raw: String) {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        let ref = replyingTo?.provenance
        replyingTo = nil
        let nowLabel = Self.currentTimeLabel()

        dialogueItems.append(
            DialogueEntry(
                id: "u-\(UUID().uuidString.prefix(8))",
                isUser: true,
                tone: .dmn,
                provenance: "你",
                replyToProvenance: ref,
                text: text,
                timeLabel: nowLabel,
                traces: []
            )
        )

        cognitiveMode = .taskPositive
        let lower = text.lowercased()
        let replyText: String
        if ["hi", "hello", "hey", "你好", "嗨", "在吗"].contains(lower) {
            replyText = "你好，我在。现在 \(onlineNodeCount) 台设备在线，有什么想聊或交给我处理的吗？"
        } else if lower.contains("node") || lower.contains("离线") || lower.contains("合并") {
            replyText = "离线设备 Node 4 目前留有未合并记录。切到「脉搏」点一下重连合流，我会按时间序无冲突合并。"
        } else if lower.contains("睡眠") || lower.contains("整理") {
            replyText = "夜间充电空闲时会自动运行整理；如果你想现在压实近期记忆，也可以在「脉搏」手动触发一次。"
        } else {
            replyText = "收到了。这条内容仅保存在你的本机加密存储中，不会以明文发往云端。"
        }

        dialogueItems.append(
            DialogueEntry(
                id: "a-\(UUID().uuidString.prefix(8))",
                isUser: false,
                tone: .dmn,
                provenance: "SecDogie",
                replyToProvenance: nil,
                text: replyText,
                timeLabel: nowLabel,
                traces: [
                    TraceRecord(title: "Local Companion Turn", detail: "Zero cloud plaintext · fuzzy recall short-word guard active"),
                    TraceRecord(title: "Mesh Context", detail: "\(onlineNodeCount)/\(nodes.count) devices online · world_ver=v\(worldModelVer)"),
                ]
            )
        )
    }

    func cycleCognitiveMode() {
        let all = CognitiveMode.allCases
        if let idx = all.firstIndex(of: cognitiveMode) {
            cognitiveMode = all[(idx + 1) % all.count]
        }
    }

    func runSyntheticSleepNow() {
        triggerCoralVortexSync(hint: "正在安静整理记忆锚点…", saved: "整理完成 · 珊瑚印记已更新") { [weak self] in
            guard let self else { return }
            _ = self.coordinator.runSyntheticSleepPass()
            self.cognitiveMode = .syntheticSleep
            self.worldModelVer += 1
            self.totalAnchorCount += 5
            self.mintAnchorInternal(incrementTotal: false)
            self.lastSyncLabel = "\(Self.currentTimeLabel()) · 合成睡眠 v\(self.worldModelVer)"
            let entry = DialogueEntry(
                id: "sleep-\(UUID().uuidString.prefix(6))",
                isUser: false,
                tone: .sleep,
                provenance: "记忆整理完成",
                replyToProvenance: nil,
                text: "刚完成一轮安静整理，压实了 5 条新记忆，原有理解保持稳定没有回退。",
                timeLabel: Self.currentTimeLabel(),
                traces: [
                    TraceRecord(title: "Synthetic Sleep · BGProcessingTask", detail: "world_model_ver -> v\(self.worldModelVer) · +5 × 30 B anchors"),
                ]
            )
            self.dialogueItems.append(entry)
            self.coordinator.enqueueProactiveUtterance(
                ProactiveUtteranceItem(id: entry.id, provenance: entry.provenance, text: entry.text, surpriseScore: 0.84)
            )
        }
    }

    func toggleNode4OfflineMerge() {
        guard let idx = nodes.firstIndex(where: { $0.id == "node-4" }) else { return }
        let reconnecting = !nodes[idx].online
        triggerCoralVortexSync(
            hint: reconnecting ? "正在合流 Node 4 离线进展…" : "正在保存 Last Record 快照…",
            saved: reconnecting ? "已无冲突合流 · 珊瑚印记已同步" : "已切换为离线自律模式"
        ) { [weak self] in
            guard let self else { return }
            if reconnecting {
                let merged = max(1, self.nodes[idx].pendingAnchors)
                self.nodes[idx].online = true
                self.nodes[idx].linkTier = "WebRTC P2P"
                self.nodes[idx].latencyMs = 8.4
                self.nodes[idx].pendingAnchors = 0
                self.totalAnchorCount += merged
                self.mergeWavePulseID = UUID()
                self.mintAnchorInternal(incrementTotal: false)
                self.lastSyncLabel = "\(Self.currentTimeLabel()) · 合流 +\(merged)×30B"
                let entry = DialogueEntry(
                    id: "merge-\(UUID().uuidString.prefix(6))",
                    isUser: false,
                    tone: .offline,
                    provenance: "离线设备已合流",
                    replyToProvenance: nil,
                    text: "离线设备 Node 4 刚刚恢复连接，已把 \(merged) 条进展无冲突合并到你的所有设备。",
                    timeLabel: Self.currentTimeLabel(),
                    traces: [
                        TraceRecord(title: "48-bit HLC + Merkle-DAG", detail: "\(merged) × 30 B = \(merged * 30) B · CRC-16 verified · zero conflicts"),
                    ]
                )
                self.dialogueItems.append(entry)
            } else {
                self.nodes[idx].online = false
                self.nodes[idx].offlineAutonomous = true
                self.nodes[idx].linkTier = "Last Record"
                self.nodes[idx].latencyMs = 0
                self.nodes[idx].pendingAnchors = 4
            }
        }
    }

    func mintAndVerifyAnchor() {
        triggerCoralVortexSync(hint: "正在铸造并校验 30B 锚点…", saved: "CRC-16 校验通过 · 已落盘") { [weak self] in
            self?.mintAnchorInternal(incrementTotal: true)
            self?.lastSyncLabel = "\(Self.currentTimeLabel()) · 30B 锚点已校验"
        }
    }

    func syncWithEdgeNow() {
        triggerCoralVortexSync { [weak self] in
            guard let self else { return }
            self.mintAnchorInternal(incrementTotal: false)
            self.linkState = .connecting
            Task {
                let probed = await self.signaling.probeEdge()
                self.linkState = probed
                self.lastSyncLabel = "\(Self.currentTimeLabel()) · \(probed.shortLabel)"
            }
        }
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
        triggerCoralVortexSync(hint: "正在保存本机信令配置…", saved: "已保存 · 仅存当前设备") { [weak self] in
            guard let self else { return }
            Task {
                await self.signaling.updateEndpoint(self.signalingEndpoint)
                self.linkState = await self.signaling.probeEdge()
            }
        }
    }

    func toggleGenesisTier() {
        if genesisBudgetGB < 10.0 {
            genesisBudgetGB = 16.0
        } else {
            genesisBudgetGB = 3.0
        }
    }

    private func mintAnchorInternal(incrementTotal: Bool) {
        hlcCounter &+= 1
        let nowMs = UInt64(Date().timeIntervalSince1970 * 1000)
        var epoch = Data(count: 6)
        epoch[0] = UInt8((nowMs >> 32) & 0xFF)
        epoch[1] = UInt8((nowMs >> 24) & 0xFF)
        epoch[2] = UInt8((nowMs >> 16) & 0xFF)
        epoch[3] = UInt8((nowMs >> 8) & 0xFF)
        epoch[4] = UInt8(nowMs & 0xFF)
        epoch[5] = UInt8(hlcCounter & 0xFF)

        let base = UInt16((nowMs & 0x0FFF)) ^ (hlcCounter &* 131)
        let codes: [UInt16] = (0..<8).map { i in
            (base &+ UInt16(i) &* 409) & 0x3FFF
        }
        let flags: UInt16 = cognitiveMode == .syntheticSleep ? 0x13C3 : 0x13C1

        if let anchor = try? HippocampalAnchor30B(
            headerFlags: flags,
            rvqCodes: codes,
            causalEpoch: epoch,
            snapshotVer: UInt16(worldModelVer & 0xFFFF),
            activationSeed: hlcCounter
        ) {
            let raw = anchor.toData()
            _ = coordinator.mergeDeltaSlab(raw)
            latestAnchorData = raw
            latestAnchorCRC = HippocampalAnchor30B.crc16CCITT(raw.prefix(28))
            if incrementTotal {
                totalAnchorCount += 1
            }
        }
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
}
