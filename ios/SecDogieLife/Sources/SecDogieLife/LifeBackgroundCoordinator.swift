import Foundation
#if canImport(BackgroundTasks)
import BackgroundTasks
#endif

/// Stream-of-Computation cognitive state synchronized across all owned SecDogie devices.
public enum CognitiveMode: UInt8, Sendable, CaseIterable {
    case taskPositive = 0
    case dmn = 1
    case syntheticSleep = 2
}

/// Proactive message pushed by SecDogie ALI (DMN association, Synthetic Sleep insight,
/// Node 4 offline relay merge, risk threshold alert, or GoalStack fork confirmation).
public struct ProactiveUtteranceItem: Equatable, Sendable {
    public let id: String
    public let provenance: String
    public let text: String
    public let surpriseScore: Double
    public let createdAt: Date

    public init(
        id: String,
        provenance: String,
        text: String,
        surpriseScore: Double = 0.0,
        createdAt: Date = Date()
    ) {
        self.id = id
        self.provenance = provenance
        self.text = text
        self.surpriseScore = surpriseScore
        self.createdAt = createdAt
    }
}

/// Four-tier iOS TestFlight lifecycle coordinator strictly complying with Apple BackgroundTasks:
/// 1. Foreground Active: LocalBrainEngine (vDSP 16K VSA + mmap SDMEM001) + live ALI Pulse.
/// 2. BGAppRefreshTask (<= 30s): Merkle-DAG Last Record & 30-byte HippocampalAnchor delta sync.
/// 3. BGProcessingTask (idle + charging): Offline Synthetic Sleep consolidation via LocalBrainEngine.
/// 4. Silent APNs (content-available: 1, apns-priority: 5): strictly rate-limited <= 3 wakes/hour.
public final class LifeBackgroundCoordinator: @unchecked Sendable {
    public static let refreshTaskIdentifier = "com.secdogie.life.refresh"
    public static let sleepTaskIdentifier = "com.secdogie.life.sleep"
    public static let maxSilentPushesPerHour = 3

    private var silentPushTimestamps: [Date] = []
    private let lock = NSLock()
    public let brain: LocalBrainEngine?
    public private(set) var currentMode: CognitiveMode = .dmn
    public private(set) var localAnchors: [HippocampalAnchor30B] = []
    public private(set) var proactiveStream: [ProactiveUtteranceItem] = []

    /// Backwards-compatible default initializer (optionally backed by a real ``LocalBrainEngine``).
    public init(brain: LocalBrainEngine? = nil) {
        self.brain = brain
        if let brain {
            let slab = brain.exportAnchorSlab()
            let count = slab.count / HippocampalAnchor30B.byteSize
            for i in 0..<count {
                let s = i * HippocampalAnchor30B.byteSize
                if let anc = try? HippocampalAnchor30B.fromData(slab[s..<(s + HippocampalAnchor30B.byteSize)]) {
                    self.localAnchors.append(anc)
                }
            }
            self.currentMode = brain.snapshot().mode
        }
    }

    /// Enforce Apple's <= 3 silent APNs pushes per hour budget so iOS never throttles background wakes.
    public func acceptSilentPushWake(now: Date = Date()) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        let cutoff = now.addingTimeInterval(-3600)
        silentPushTimestamps.removeAll { $0 < cutoff }
        guard silentPushTimestamps.count < Self.maxSilentPushesPerHour else {
            return false
        }
        silentPushTimestamps.append(now)
        return true
    }

    /// Record a high-value proactive utterance received via LocalBrainEngine, WebRTC, or APNs push.
    public func enqueueProactiveUtterance(_ item: ProactiveUtteranceItem) {
        lock.lock()
        defer { lock.unlock() }
        proactiveStream.insert(item, at: 0)
        if proactiveStream.count > 32 {
            proactiveStream.removeLast(proactiveStream.count - 32)
        }
    }

    /// Handle a local foreground dialogue turn directly via the attached ``LocalBrainEngine``.
    public func handleLocalDialogue(_ text: String, locale: String = "zh") throws -> LocalDialogueReply? {
        guard let brain else { return nil }
        let reply = try brain.respondToDialogue(text, locale: locale)
        lock.lock()
        currentMode = .taskPositive
        if !localAnchors.contains(reply.anchor) {
            localAnchors.append(reply.anchor)
        }
        lock.unlock()
        return reply
    }

    /// Merge incoming 30-byte anchors (fail-closed CRC-16) during BGAppRefreshTask (<= 30s).
    @discardableResult
    public func mergeDeltaSlab(_ rawSlab: Data, peerLabel: String = "peer", emitNote: Bool = false) -> Int {
        guard rawSlab.count % HippocampalAnchor30B.byteSize == 0 else { return 0 }
        let brainAdded = brain?.mergeAnchorSlab(rawSlab, peerLabel: peerLabel, emitNote: emitNote)
        lock.lock()
        defer { lock.unlock() }
        var added = 0
        var offset = rawSlab.startIndex
        while offset < rawSlab.endIndex {
            let slice = rawSlab[offset..<(offset + HippocampalAnchor30B.byteSize)]
            offset += HippocampalAnchor30B.byteSize
            if let anc = try? HippocampalAnchor30B.fromData(slice), !localAnchors.contains(anc) {
                localAnchors.append(anc)
                added += 1
            }
        }
        return brainAdded ?? added
    }

    /// Execute one Synthetic Sleep consolidation step (scheduled under BGProcessingTask when charging).
    @discardableResult
    public func runSyntheticSleepPass() -> Int {
        if let brain, let rep = try? brain.runSyntheticSleep() {
            lock.lock()
            currentMode = .syntheticSleep
            if !localAnchors.contains(rep.sleepAnchor) {
                localAnchors.append(rep.sleepAnchor)
            }
            let total = rep.anchorsReviewed
            lock.unlock()
            enqueueProactiveUtterance(ProactiveUtteranceItem(
                id: "sleep-\(rep.sleepCycle)",
                provenance: "离线整理 · v\(rep.worldModelVer)",
                text: rep.insightText,
                surpriseScore: 0.72
            ))
            return total
        }
        lock.lock()
        defer { lock.unlock() }
        currentMode = .syntheticSleep
        return localAnchors.count
    }

    #if canImport(BackgroundTasks) && os(iOS)
    /// Register BGAppRefreshTask and BGProcessingTask handlers at app launch.
    public func registerBackgroundTasks(
        onRefreshSync: @escaping () async -> Bool,
        onSyntheticSleep: @escaping () async -> Bool
    ) {
        BGTaskScheduler.shared.register(
            forTaskWithIdentifier: Self.refreshTaskIdentifier,
            using: nil
        ) { task in
            guard let refreshTask = task as? BGAppRefreshTask else { return }
            self.scheduleNextRefresh()
            let job = Task {
                let ok = await onRefreshSync()
                refreshTask.setTaskCompleted(success: ok)
            }
            refreshTask.expirationHandler = { job.cancel() }
        }

        BGTaskScheduler.shared.register(
            forTaskWithIdentifier: Self.sleepTaskIdentifier,
            using: nil
        ) { task in
            guard let sleepTask = task as? BGProcessingTask else { return }
            self.scheduleNextSyntheticSleep()
            let job = Task {
                let ok = await onSyntheticSleep()
                sleepTask.setTaskCompleted(success: ok)
            }
            sleepTask.expirationHandler = { job.cancel() }
        }
    }

    public func scheduleNextRefresh(earliestSeconds: TimeInterval = 15 * 60) {
        let req = BGAppRefreshTaskRequest(identifier: Self.refreshTaskIdentifier)
        req.earliestBeginDate = Date(timeIntervalSinceNow: earliestSeconds)
        try? BGTaskScheduler.shared.submit(req)
    }

    public func scheduleNextSyntheticSleep(earliestSeconds: TimeInterval = 60 * 60) {
        let req = BGProcessingTaskRequest(identifier: Self.sleepTaskIdentifier)
        req.requiresExternalPower = true
        req.requiresNetworkConnectivity = false  // Offline Synthetic Sleep works without internet!
        req.earliestBeginDate = Date(timeIntervalSinceNow: earliestSeconds)
        try? BGTaskScheduler.shared.submit(req)
    }
    #endif
}
