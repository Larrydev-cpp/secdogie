import Foundation
import SecDogieLife
import SwiftUI

/// Dialogue message rendered inside the vortex portal & recent conversation sheet.
struct RufaDialogueMessage: Identifiable, Equatable {
    enum Role: String {
        case user
        case rufa
    }

    let id: String
    let role: Role
    let provenance: String
    let text: String
    let timestamp: Date
    let anchor15bHex: String?
}

/// Exact 3-stage Vortex Dialogue Emergence choreography:
/// - `.idle`: quiet breathing purple fluid whitespace
/// - `.vortexContracting`: 0–320ms centripetal Inward Vortex acceleration
/// - `.glassEmerging`: 200–520ms pure transparent Pro Liquid Glass card rising from vortex center
/// - `.electricBlueFilling`: 420–850ms center-outward Gradient Electric Blue radial mask fill
/// - `.settled`: crisp solid Gradient Electric Blue card with stable typography
enum RufaEmergencePhase: Equatable {
    case idle
    case vortexContracting
    case glassEmerging
    case electricBlueFilling
    case settled
}

@MainActor
final class RufaAppStore: ObservableObject {
    static let shared = RufaAppStore()

    private enum PrefKeys {
        static let primaryDomain = "rufa_primary_domain_v1"
        static let extraDomains = "rufa_extra_domains_v1"
        static let themeMode = "rufa_theme_mode_v1"
        static let vortexIntensity = "rufa_vortex_intensity_v1"
        static let offlineModeAuthorized = "rufa_offline_mode_v1"
    }

    @Published var isAuthenticated: Bool = false
    @Published var isOfflineLocalMode: Bool = false
    @Published var primaryDomain: String = "https://ai.am000.dpdns.org"
    @Published var extraDomains: [String] = []
    @Published var authError: String? = nil
    @Published var isConnecting: Bool = false

    // Visual & Vortex State
    @Published var theme: RufaThemeMode = .darkPurple
    @Published var vortexIntensity: Double = 0.85
    @Published var emergencePhase: RufaEmergencePhase = .idle
    @Published var isCardDismissedToVortex: Bool = false
    @Published var isSending: Bool = false

    // Dialogue & Live W&P Edge Brain Telemetry
    @Published var messages: [RufaDialogueMessage] = []
    @Published var activeRufaMessage: RufaDialogueMessage? = nil
    @Published var morphState: String = "ACTIVE_BRAIN"
    @Published var r2ModeSummary: String = "OPFS Fallback · <20 MB"
    @Published var crawlerEnabled: Bool = true
    @Published var crawlerDigestedCount: Int = 0
    @Published var crawlerBlockedCount: Int = 0
    @Published var remoteAnchors15bCount: Int = 0
    @Published var localAnchors15bCount: Int = 0
    @Published var hlcTick: Int = 0
    @Published var socraticAuditLog: [RufaSocraticAuditItem] = []

    let edgeClient = RufaEdgeClient()
    let keychain = RufaKeychainStore.shared
    let anchorCache15B: RufaAnchor15BCache
    let localBrain: LocalBrainEngine?
    let backgroundCoordinator: LifeBackgroundCoordinator

    private var emergenceTask: Task<Void, Never>? = nil
    private var backgroundRegistered = false

    private init() {
        let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        let stateDir = appSupport.appendingPathComponent("rufa_v11", isDirectory: true)
        try? FileManager.default.createDirectory(at: stateDir, withIntermediateDirectories: true)

        self.anchorCache15B = RufaAnchor15BCache(directory: stateDir)
        let engine = try? LocalBrainEngine(stateDirectory: stateDir, nodeId: "rufa-ios")
        self.localBrain = engine
        self.backgroundCoordinator = LifeBackgroundCoordinator(brain: engine)
        self.localAnchors15bCount = anchorCache15B.count

        // Restore non-secret preferences (ADMIN_KEY is strictly in Keychain!)
        let defaults = UserDefaults.standard
        if let savedDomain = defaults.string(forKey: PrefKeys.primaryDomain), !savedDomain.isEmpty {
            self.primaryDomain = savedDomain
        }
        if let savedExtras = defaults.stringArray(forKey: PrefKeys.extraDomains) {
            self.extraDomains = savedExtras
        }
        if let savedTheme = defaults.string(forKey: PrefKeys.themeMode),
           let parsedTheme = RufaThemeMode(rawValue: savedTheme) {
            self.theme = parsedTheme
        }
        let savedIntensity = defaults.double(forKey: PrefKeys.vortexIntensity)
        if savedIntensity > 0 {
            self.vortexIntensity = max(0.25, min(1.0, savedIntensity))
        }

        // Auto-resume authenticated session silently if Keychain already holds a valid credential
        if keychain.loadSessionToken() != nil || keychain.loadAdminKey() != nil {
            self.isAuthenticated = true
            self.isOfflineLocalMode = false
        } else if defaults.bool(forKey: PrefKeys.offlineModeAuthorized) {
            self.isAuthenticated = true
            self.isOfflineLocalMode = true
        }
    }

    var allConfiguredDomains: [String] {
        var list: [String] = []
        if let norm = RufaEdgeClient.normalizeOrigin(primaryDomain) {
            list.append(norm)
        }
        for d in extraDomains {
            if let norm = RufaEdgeClient.normalizeOrigin(d), !list.contains(norm) {
                list.append(norm)
            }
        }
        return list
    }

    var vortexEnergy: Double {
        switch emergencePhase {
        case .idle: return isSending ? 0.72 : 0.22
        case .vortexContracting: return 0.92
        case .glassEmerging: return 0.62
        case .electricBlueFilling: return 0.38
        case .settled: return 0.24
        }
    }

    var vortexContraction: Double {
        switch emergencePhase {
        case .idle: return isSending ? 0.78 : 0.14
        case .vortexContracting: return 0.95
        case .glassEmerging: return 0.54
        case .electricBlueFilling: return 0.28
        case .settled: return 0.16
        }
    }

    var total15BAnchorCount: Int {
        max(remoteAnchors15bCount, localAnchors15bCount)
    }

    func setTheme(_ mode: RufaThemeMode) {
        theme = mode
        UserDefaults.standard.set(mode.rawValue, forKey: PrefKeys.themeMode)
    }

    func setVortexIntensity(_ value: Double) {
        vortexIntensity = max(0.25, min(1.0, value))
        UserDefaults.standard.set(vortexIntensity, forKey: PrefKeys.vortexIntensity)
    }

    /// Zero-friction login: ONLY Deployed Domain + ADMIN_KEY (stored strictly in Apple Keychain).
    func connectWithDomain(_ rawDomain: String, adminKey: String) async -> Bool {
        authError = nil
        guard let normalized = RufaEdgeClient.normalizeOrigin(rawDomain) else {
            authError = RufaEdgeClientError.invalidDomain.localizedDescription
            return false
        }
        isConnecting = true
        defer { isConnecting = false }

        do {
            let res = try await edgeClient.authenticate(origin: normalized, adminKey: adminKey)
            guard res.authenticated else {
                authError = RufaEdgeClientError.unauthorized.localizedDescription
                return false
            }
            primaryDomain = normalized
            UserDefaults.standard.set(normalized, forKey: PrefKeys.primaryDomain)
            UserDefaults.standard.set(false, forKey: PrefKeys.offlineModeAuthorized)

            // Persist strictly in iOS Keychain (never UserDefaults)
            _ = keychain.saveAdminKey(adminKey.trimmingCharacters(in: .whitespacesAndNewlines))
            if let token = res.token, !token.isEmpty {
                _ = keychain.saveSessionToken(token)
            }

            isOfflineLocalMode = false
            isAuthenticated = true
            await refreshEdgeState()
            return true
        } catch {
            authError = error.localizedDescription
            return false
        }
    }

    /// Enter local-only on-device 15B/16K mode without exposing any did:key or pairing UI.
    func enterOfflineLocalMode() {
        authError = nil
        isOfflineLocalMode = true
        isAuthenticated = true
        UserDefaults.standard.set(true, forKey: PrefKeys.offlineModeAuthorized)
        if activeRufaMessage == nil {
            presentRufaMessage(
                RufaDialogueMessage(
                    id: "welcome-local-\(UUID().uuidString.prefix(6))",
                    role: .rufa,
                    provenance: "rufa · 本地引擎",
                    text: "rufa 已在设备本地安静苏醒。你可以直接对话，或随时在左上角 Δ 设置中接入你的 Cloudflare 边缘域名。",
                    timestamp: Date(),
                    anchor15bHex: nil
                ),
                animateVortex: true
            )
        }
    }

    func disconnectSession() {
        keychain.clearAllCredentials()
        UserDefaults.standard.set(false, forKey: PrefKeys.offlineModeAuthorized)
        isAuthenticated = false
        isOfflineLocalMode = false
        activeRufaMessage = nil
        emergencePhase = .idle
    }

    func addExtraDomain(_ raw: String) async {
        guard let norm = RufaEdgeClient.normalizeOrigin(raw),
              norm != primaryDomain,
              !extraDomains.contains(norm) else {
            return
        }
        extraDomains.append(norm)
        UserDefaults.standard.set(extraDomains, forKey: PrefKeys.extraDomains)
        if let bearer = activeBearerToken() {
            await edgeClient.syncFederationPeers(origin: primaryDomain, bearer: bearer, peers: extraDomains)
        }
    }

    func removeExtraDomain(_ domain: String) async {
        extraDomains.removeAll { $0 == domain }
        UserDefaults.standard.set(extraDomains, forKey: PrefKeys.extraDomains)
        if let bearer = activeBearerToken() {
            await edgeClient.syncFederationPeers(origin: primaryDomain, bearer: bearer, peers: extraDomains)
        }
    }

    func refreshEdgeState() async {
        guard !isOfflineLocalMode, let bearer = activeBearerToken() else {
            localAnchors15bCount = anchorCache15B.count
            return
        }
        do {
            let st = try await edgeClient.fetchState(origin: primaryDomain, bearer: bearer)
            applyEdgeState(st)
        } catch RufaEdgeClientError.unauthorized {
            // Re-exchange stored Keychain ADMIN_KEY silently once if session JWT expired
            if let key = keychain.loadAdminKey(),
               let auth = try? await edgeClient.authenticate(origin: primaryDomain, adminKey: key),
               let freshToken = auth.token {
                _ = keychain.saveSessionToken(freshToken)
                if let st = try? await edgeClient.fetchState(origin: primaryDomain, bearer: freshToken) {
                    applyEdgeState(st)
                }
            }
        } catch {
            // Preserve local offline cache when unreachable
        }
    }

    func pollEdgeStreamOnce() async -> Bool {
        guard !isOfflineLocalMode, let bearer = activeBearerToken() else {
            return false
        }
        guard let snap = try? await edgeClient.pollStreamSnapshot(origin: primaryDomain, bearer: bearer) else {
            return false
        }
        if let st = snap.state {
            applyEdgeState(st)
        }
        if let latest = snap.events?.last,
           !messages.contains(where: { $0.id == latest.id }) {
            let dim = latest.dimension ?? "self_model"
            let msg = RufaDialogueMessage(
                id: latest.id,
                role: .rufa,
                provenance: "rufa · 主动演化",
                text: "边缘意识在维度 \(dim) 触发了苏格拉底认知锚定（\(latest.reasonCode ?? "epistemic_update")）。",
                timestamp: Date(),
                anchor15bHex: latest.anchor15bHex
            )
            presentRufaMessage(msg, animateVortex: true)
            return true
        }
        return true
    }

    func setCrawlerEnabled(_ enabled: Bool) async {
        crawlerEnabled = enabled
        guard !isOfflineLocalMode, let bearer = activeBearerToken() else { return }
        await edgeClient.updateCrawler(origin: primaryDomain, bearer: bearer, enabled: enabled)
        await refreshEdgeState()
    }

    func runManualDecaySweep() async {
        let bucket = UInt8((hlcTick + 1) & 0xFF)
        _ = anchorCache15B.runDecaySweep(currentBucket: bucket)
        localAnchors15bCount = anchorCache15B.count
        if !isOfflineLocalMode, let bearer = activeBearerToken() {
            await edgeClient.runDecaySweep(origin: primaryDomain, bearer: bearer)
            await refreshEdgeState()
        }
    }

    /// Send a user prompt and choreograph the 3-stage Vortex -> Transparent Glass -> Radial Electric Blue emergence.
    func sendUserMessage(_ rawText: String, reduceMotion: Bool = false) async {
        let text = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !isSending else { return }

        isSending = true
        isCardDismissedToVortex = false

        let userMsg = RufaDialogueMessage(
            id: "u-\(UUID().uuidString.prefix(8))",
            role: .user,
            provenance: "你",
            text: text,
            timestamp: Date(),
            anchor15bHex: nil
        )
        messages.append(userMsg)

        // Stage 1: Engage Inward Vortex immediately while computing / querying Edge Brain
        if !reduceMotion {
            withAnimation(.easeInOut(duration: 0.30)) {
                emergencePhase = .vortexContracting
            }
        }

        var replyText = ""
        var provenance = "rufa"
        var anchorHex: String? = nil

        // 1. Primary path: connected private Cloudflare W&P Edge Brain (with multi-domain failover)
        if !isOfflineLocalMode, let bearer = activeBearerToken(), !allConfiguredDomains.isEmpty {
            if let result = try? await edgeClient.sendMessage(
                domains: allConfiguredDomains,
                bearer: bearer,
                message: text,
                locale: "zh"
            ) {
                if let r = result.response.reply, !r.isEmpty {
                    replyText = r
                    let ms = result.response.morphState ?? morphState
                    provenance = "rufa · Edge (\(ms))"
                    anchorHex = result.response.anchor15bHex
                    if let hex = anchorHex, let decoded15B = try? MemoryAnchor15B.fromHex(hex) {
                        anchorCache15B.upsert(DecayAnchorRecord15B(anchor: decoded15B, surpriseScore: 0.55))
                        localAnchors15bCount = anchorCache15B.count
                    }
                }
            }
        }

        // 2. Fallback path: on-device Pure-Swift 16K VSA + 15B Anchor cache (works in airplane mode!)
        if replyText.isEmpty {
            let localAnchor = MemoryAnchor15B.mint(
                plateId: 0,
                primitiveKey: String(text.prefix(40)),
                noveltyMaterial: "\(Date().timeIntervalSince1970):\(text)",
                decayWeight: 196,
                timeBucket: UInt8(hlcTick & 0xFF)
            )
            anchorCache15B.upsert(DecayAnchorRecord15B(anchor: localAnchor, surpriseScore: 0.5))
            localAnchors15bCount = anchorCache15B.count
            anchorHex = localAnchor.toHex()

            if let localReply = try? backgroundCoordinator.handleLocalDialogue(text, locale: "zh") {
                replyText = localReply.replyText
                provenance = "rufa · 本地引擎"
            } else {
                replyText = "已记录于本地 15B 记忆锚点（\(localAnchor.toHex().prefix(10))），连上边缘域名后将自动同步。"
                provenance = "rufa · 本地离线"
            }
        }

        let rufaMsg = RufaDialogueMessage(
            id: "r-\(UUID().uuidString.prefix(8))",
            role: .rufa,
            provenance: provenance,
            text: replyText,
            timestamp: Date(),
            anchor15bHex: anchorHex
        )
        isSending = false
        presentRufaMessage(rufaMsg, animateVortex: !reduceMotion)
    }

    func dismissActiveCardToVortex() {
        withAnimation(.easeInOut(duration: 0.24)) {
            isCardDismissedToVortex = true
            emergencePhase = .idle
        }
    }

    func restoreActiveCardFromVortex(reduceMotion: Bool = false) {
        guard let msg = activeRufaMessage ?? messages.last(where: { $0.role == .rufa }) else { return }
        isCardDismissedToVortex = false
        presentRufaMessage(msg, animateVortex: !reduceMotion, appendToStream: false)
    }

    /// Execute the exact 3-stage timing choreography:
    /// Stage 1 (0–320ms): Inward Vortex contraction
    /// Stage 2 (200–520ms): Pure Transparent Pro Liquid Glass card emergence
    /// Stage 3 (420–850ms): Center-outward Gradient Electric Blue radial fill
    func presentRufaMessage(
        _ msg: RufaDialogueMessage,
        animateVortex: Bool,
        appendToStream: Bool = true
    ) {
        emergenceTask?.cancel()
        if appendToStream && !messages.contains(where: { $0.id == msg.id }) {
            messages.append(msg)
        }
        activeRufaMessage = msg
        isCardDismissedToVortex = false

        guard animateVortex else {
            emergencePhase = .settled
            return
        }

        emergencePhase = .vortexContracting
        emergenceTask = Task { @MainActor in
            try? await Task.sleep(nanoseconds: 220_000_000) // ~220ms: peak inward swirl -> glass card materializes
            guard !Task.isCancelled else { return }
            withAnimation(.spring(response: 0.36, dampingFraction: 0.82)) {
                emergencePhase = .glassEmerging
            }

            try? await Task.sleep(nanoseconds: 220_000_000) // ~440ms: center-outward Electric Blue radial fill
            guard !Task.isCancelled else { return }
            withAnimation(.timingCurve(0.22, 1.0, 0.36, 1.0, duration: 0.42)) {
                emergencePhase = .electricBlueFilling
            }

            try? await Task.sleep(nanoseconds: 430_000_000) // ~870ms: crisp settled Electric Blue state
            guard !Task.isCancelled else { return }
            withAnimation(.easeOut(duration: 0.20)) {
                emergencePhase = .settled
            }
        }
    }

    /// Register Apple BGAppRefreshTask (<=30s sync) and BGProcessingTask (overnight 15B decay & Synthetic Sleep).
    func registerSystemBackgroundTasks() {
        guard !backgroundRegistered else { return }
        backgroundRegistered = true
        #if os(iOS)
        backgroundCoordinator.registerBackgroundTasks(
            onRefreshSync: { [weak self] in
                guard let self else { return false }
                return await self.pollEdgeStreamOnce()
            },
            onSyntheticSleep: { [weak self] in
                guard let self else { return false }
                return await self.performBackgroundSleepPass()
            }
        )
        backgroundCoordinator.scheduleNextRefresh(earliestSeconds: 15 * 60)
        backgroundCoordinator.scheduleNextSyntheticSleep(earliestSeconds: 60 * 60)
        #endif
    }

    private func performBackgroundSleepPass() async -> Bool {
        await runManualDecaySweep()
        _ = backgroundCoordinator.runSyntheticSleepPass()
        return true
    }

    func handleSilentPushWake() -> Bool {
        backgroundCoordinator.acceptSilentPushWake()
    }

    private func activeBearerToken() -> String? {
        if let tok = keychain.loadSessionToken(), !tok.isEmpty { return tok }
        if let key = keychain.loadAdminKey(), !key.isEmpty { return key }
        return nil
    }

    private func applyEdgeState(_ st: RufaEdgeStateResponse) {
        if let ms = st.morph?.state, !ms.isEmpty {
            morphState = ms.uppercased()
        }
        if let h = st.hlc {
            hlcTick = h
        }
        if let r2 = st.r2Plates {
            let modeLabel = (r2.sourceMode == "r2_range") ? "R2 Range" : "OPFS Fallback"
            let peakMB = Double(r2.peakMemoryBytes ?? 0) / (1024.0 * 1024.0)
            r2ModeSummary = String(format: "%@ · %.2f MB (<20 MB)", modeLabel, peakMB)
        }
        if let cr = st.crawler {
            crawlerEnabled = cr.enabled ?? true
            crawlerDigestedCount = cr.pagesDigested ?? 0
            crawlerBlockedCount = cr.blockedAttempts ?? 0
        }
        if let m15 = st.memory15b {
            remoteAnchors15bCount = m15.activeCount ?? remoteAnchors15bCount
        }
        if let audit = st.socraticAuditLog {
            socraticAuditLog = audit
        }
        if let peers = st.federationPeers {
            var merged = extraDomains
            for p in peers {
                if let norm = RufaEdgeClient.normalizeOrigin(p), norm != primaryDomain, !merged.contains(norm) {
                    merged.append(norm)
                }
            }
            if merged != extraDomains {
                extraDomains = merged
                UserDefaults.standard.set(merged, forKey: PrefKeys.extraDomains)
            }
        }
    }
}
