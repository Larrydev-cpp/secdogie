import SwiftUI
import UIKit

/// UIKit AppDelegate bridge required to register Apple BackgroundTasks at launch
/// and rate-limit Silent APNs pushes (<= 3 wakes/hour) via ``LifeBackgroundCoordinator``.
final class SecDogieAppDelegate: NSObject, UIApplicationDelegate {
    func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
    ) -> Bool {
        Task { @MainActor in
            SecDogieLifeStore.shared.registerSystemBackgroundTasks()
        }
        return true
    }

    func application(
        _ application: UIApplication,
        didReceiveRemoteNotification userInfo: [AnyHashable: Any],
        fetchCompletionHandler completionHandler: @escaping (UIBackgroundFetchResult) -> Void
    ) {
        Task { @MainActor in
            let accepted = SecDogieLifeStore.shared.handleSilentPushWake()
            guard accepted else {
                completionHandler(.noData)
                return
            }
            let status = await SecDogieLifeStore.shared.signaling.probeEdge()
            SecDogieLifeStore.shared.linkState = status
            if case .reachable = status {
                completionHandler(.newData)
            } else {
                completionHandler(.noData)
            }
        }
    }
}

@main
struct SecDogieLifeApp: App {
    @UIApplicationDelegateAdaptor(SecDogieAppDelegate.self) private var appDelegate
    @StateObject private var store = SecDogieLifeStore.shared

    var body: some Scene {
        WindowGroup {
            MainContentView(store: store)
        }
    }
}
