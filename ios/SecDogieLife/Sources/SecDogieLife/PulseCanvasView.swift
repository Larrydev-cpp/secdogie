#if canImport(SwiftUI)
import SwiftUI

/// Gallery-aesthetic ALI Pulse & Additive Multi-Node Canvas for iOS TestFlight (NOT a chatbot box).
/// Displays live Stream-of-Computation state (Task / DMN / Synthetic Sleep), super-additive
/// multi-device topology, and 30-byte HippocampalAnchor sync counter.
public struct PulseCanvasView: View {
    public let modeLabel: String
    public let activeNodes: Int
    public let anchorCount: Int
    public let peakCapabilityPct: Double

    public init(
        modeLabel: String = "DMN · Silent Introspection",
        activeNodes: Int = 4,
        anchorCount: Int = 0,
        peakCapabilityPct: Double = 93.0
    ) {
        self.modeLabel = modeLabel
        self.activeNodes = activeNodes
        self.anchorCount = anchorCount
        self.peakCapabilityPct = peakCapabilityPct
    }

    public var body: some View {
        ZStack {
            Color(red: 0.988, green: 0.984, blue: 0.976).ignoresSafeArea()
            VStack(alignment: .leading, spacing: 24) {
                Text("SecDogie Life")
                    .font(.system(.largeTitle, design: .serif))
                    .foregroundStyle(Color(red: 0.078, green: 0.078, blue: 0.075))

                Text(modeLabel)
                    .font(.footnote)
                    .foregroundStyle(Color(red: 0.557, green: 0.545, blue: 0.525))

                Divider()

                HStack(spacing: 24) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("\(activeNodes)")
                            .font(.system(.title2, design: .serif))
                        Text("Additive Nodes")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text("\(Int(peakCapabilityPct))%")
                            .font(.system(.title2, design: .serif))
                        Text("Compounded Peak")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text("\(anchorCount * 30) B")
                            .font(.system(.title2, design: .serif))
                        Text("30B Anchors")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }

                Spacer()
                Text("Silent by default · Background sync via BGAppRefreshTask & BGProcessingTask")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            .padding(28)
        }
    }
}
#endif
