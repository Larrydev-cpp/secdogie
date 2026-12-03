# SecDogie Life — iOS TestFlight Companion

Companion iOS node participating in SecDogie's 24/7 **Artificial Life Intelligence (ALI)** additive mesh.

## Apple BackgroundTasks 4-Layer Architecture

| Runtime State | Apple iOS Mechanism | SecDogie Life Role |
| --- | --- | --- |
| **Foreground Active** | Swift + WebRTC DataChannel + Metal/NEON | Full compute peer for Mode A parallel VTE & Mode B pipeline layers; renders live ALI Pulse Canvas |
| **Short Background Sync** | `BGAppRefreshTask` (`com.secdogie.life.refresh`, <= 30 s) | Delta Merkle-DAG Last Record & 30-byte `HippocampalAnchor` sync; broadcasts signed <= 256 B `StatePulse` |
| **Overnight / Charging Sleep** | `BGProcessingTask` (`com.secdogie.life.sleep`, `requiresExternalPower = true`, `requiresNetworkConnectivity = false`) | Offline **Synthetic Sleep**: local memory consolidation & 16K sparse coordinate compaction |
| **On-Demand Wake** | Silent APNs (`content-available: 1`, `apns-priority: 5`, strictly <= 3 wakes/hr) | Wakes sync only when a desktop node emits a `RISK_THRESHOLD` alert or verified milestone |

## TestFlight Build Steps (macOS + Xcode 15+)

1. Open `ios/SecDogieLife/Package.swift` in Xcode or add `SecDogieLife` as a local Swift Package inside your iOS App target.
2. Merge `ios/SecDogieLife/Info.plist` keys (`BGTaskSchedulerPermittedIdentifiers`, `UIBackgroundModes`, `NSLocalNetworkUsageDescription`) into your app target.
3. Enable **Background Modes** (`Background fetch`, `Background processing`, `Remote notifications`) and **Push Notifications** capabilities.
4. Archive (`Product → Archive`) and upload to **App Store Connect → TestFlight**.
