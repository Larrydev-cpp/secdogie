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
            RufaAppStore.shared.registerSystemBackgroundTasks()
        }
        return true
    }

    func application(
        _ application: UIApplication,
        didReceiveRemoteNotification userInfo: [AnyHashable: Any],
        fetchCompletionHandler completionHandler: @escaping (UIBackgroundFetchResult) -> Void
    ) {
        Task { @MainActor in
            let accepted = RufaAppStore.shared.handleSilentPushWake()
            guard accepted else {
                completionHandler(.noData)
                return
            }
            let synced = await RufaAppStore.shared.pollEdgeStreamOnce()
            completionHandler(synced ? .newData : .noData)
        }
    }
}

@main
struct SecDogieLifeApp: App {
    @UIApplicationDelegateAdaptor(SecDogieAppDelegate.self) private var appDelegate
    @StateObject private var store = RufaAppStore.shared

    var body: some Scene {
        WindowGroup {
            Group {
                if store.isAuthenticated {
                    RufaPortalView(store: store)
                } else {
                    RufaLoginView(store: store)
                }
            }
            .preferredColorScheme(store.isAuthenticated ? store.theme.colorScheme : .dark)
        }
    }
}
