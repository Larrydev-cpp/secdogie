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
/// 1. Foreground Active: WebRTC DataChannel + Metal/NEON sparse vector compute + live ALI Pulse.
/// 2. BGAppRefreshTask (<= 30s): Merkle-DAG Last Record & 30-byte HippocampalAnchor delta sync.
/// 3. BGProcessingTask (idle + charging): Synthetic Sleep consolidation & coordinate compaction.
/// 4. Silent APNs (content-available: 1, apns-priority: 5): strictly rate-limited <= 3 wakes/hour.
public final class LifeBackgroundCoordinator: @unchecked Sendable {
    public static let refreshTaskIdentifier = "com.secdogie.life.refresh"
    public static let sleepTaskIdentifier = "com.secdogie.life.sleep"
    public static let maxSilentPushesPerHour = 3

    private var silentPushTimestamps: [Date] = []
    private let lock = NSLock()
    public private(set) var currentMode: CognitiveMode = .dmn
    public private(set) var localAnchors: [HippocampalAnchor30B] = []
    public private(set) var proactiveStream: [ProactiveUtteranceItem] = []

    public init() {}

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

    /// Record a high-value proactive utterance received via WebRTC or APNs push.
    public func enqueueProactiveUtterance(_ item: ProactiveUtteranceItem) {
        lock.lock()
        defer { lock.unlock() }
        proactiveStream.insert(item, at: 0)
        if proactiveStream.count > 32 {
            proactiveStream.removeLast(proactiveStream.count - 32)
        }
    }

    /// Merge incoming 30-byte anchors (fail-closed CRC-16) during BGAppRefreshTask (<= 30s).
    @discardableResult
    public func mergeDeltaSlab(_ rawSlab: Data) -> Int {
        guard rawSlab.count % HippocampalAnchor30B.byteSize == 0 else { return 0 }
        lock.lock()
        defer { lock.unlock() }
        var added = 0
        var offset = 0
        while offset < rawSlab.count {
            let slice = rawSlab.subdata(in: offset..<(offset + HippocampalAnchor30B.byteSize))
            offset += HippocampalAnchor30B.byteSize
            if let anc = try? HippocampalAnchor30B.fromData(slice), !localAnchors.contains(anc) {
                localAnchors.append(anc)
                added += 1
            }
        }
        return added
    }

    /// Execute one Synthetic Sleep consolidation step (scheduled under BGProcessingTask when charging).
    public func runSyntheticSleepPass() -> Int {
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
