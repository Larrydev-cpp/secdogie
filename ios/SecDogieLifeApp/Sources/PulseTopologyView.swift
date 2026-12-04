import SwiftUI
import SecDogieLife

/// Tab 2: Stream-of-Computation Living Pulse, Genesis Observability & Super-Additive Multi-Node Topology
/// featuring serene amber slow-breathing offline Node 4 and reconnect merge tidal light wave.
struct PulseTopologyView: View {
    @ObservedObject var store: SecDogieLifeStore
    @State private var amberBreath = false
    @State private var mergeSweepX: CGFloat = 1.2
    @State private var showMergeSweep = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var p: TidalCoralPalette { store.palette }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                // Header
                HStack(alignment: .bottom) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("生命脉搏")
                            .font(.system(size: 27, design: .serif))
                            .foregroundStyle(p.ink)
                        Text("多设备离线与后台 24/7 持续演进")
                            .font(.system(size: 13))
                            .foregroundStyle(p.inkMuted)
                    }
                    Spacer()
                    HStack(spacing: 12) {
                        Button("切节律") { store.cycleCognitiveMode() }
                            .font(.system(size: 12.5))
                            .foregroundStyle(p.inkSoft)
                            .buttonStyle(.plain)
                        Text("·").foregroundStyle(p.inkMuted)
                        Button("合成睡眠") { store.runSyntheticSleepNow() }
                            .font(.system(size: 12.5))
                            .foregroundStyle(p.coral)
                            .buttonStyle(.plain)
                    }
                }
                .padding(.bottom, 6)
                .overlay(alignment: .bottom) { Rectangle().fill(p.hairline).frame(height: 0.8) }

                // Cognitive Rhythm Card
                HStack(spacing: 14) {
                    let orbColor: Color = store.cognitiveMode == .taskPositive
                        ? p.coral
                        : (store.cognitiveMode == .syntheticSleep ? p.sage : p.celadon)
                    Circle()
                        .fill(orbColor)
                        .frame(width: 11, height: 11)
                        .overlay(
                            Circle()
                                .stroke(orbColor.opacity(0.45), lineWidth: 1)
                                .frame(width: 22, height: 22)
                                .scaleEffect(amberBreath ? 1.22 : 0.85)
                        )
                    VStack(alignment: .leading, spacing: 3) {
                        Text(store.modeDisplayName)
                            .font(.system(size: 14.5, weight: .medium))
                            .foregroundStyle(p.ink)
                        Text(store.modeDescription)
                            .font(.system(size: 12.5))
                            .foregroundStyle(p.inkMuted)
                    }
                    Spacer()
                }
                .padding(18)
                .background(cardBackground())

                // First-Boot Genesis Strip
                let gbNow = Double(store.genesisTotalMB) / 1024.0
                let ratio = max(0.05, min(1.0, gbNow / max(0.1, store.genesisBudgetGB)))
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("Genesis · SDMEM001")
                            .font(.system(size: 13.5, weight: .medium))
                            .foregroundStyle(p.ink)
                        Text("CORTICAL_TRAINED")
                            .font(.system(size: 9.5, design: .monospaced))
                            .foregroundStyle(p.celadon)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(
                                Capsule()
                                    .fill(p.celadonSoft)
                                    .overlay(Capsule().stroke(p.celadonBorder, lineWidth: 0.8))
                            )
                        Spacer()
                    }

                    Text(String(format: "%d shards · %.2f / %.1f GB · %@ · %@", store.genesisMountedShards, gbNow, store.genesisBudgetGB, store.genesisActiveDomain, store.genesisPaused ? "已暂停" : "后台热挂载中"))
                        .font(.system(size: 12))
                        .foregroundStyle(p.inkMuted)

                    GeometryReader { geo in
                        ZStack(alignment: .leading) {
                            Capsule().fill(p.hairline)
                            Capsule()
                                .fill(LinearGradient(colors: [p.celadon, p.coral], startPoint: .leading, endPoint: .trailing))
                                .frame(width: geo.size.width * ratio)
                        }
                    }
                    .frame(height: 3.5)

                    HStack(spacing: 12) {
                        Button(store.genesisBudgetGB > 10 ? "Frontier · 16 GB" : "Standard · 3 GB") {
                            store.toggleGenesisTier()
                        }
                        .font(.system(size: 12))
                        .foregroundStyle(p.inkSoft)
                        .buttonStyle(.plain)
                        Text("·").foregroundStyle(p.inkMuted)
                        Button(store.genesisPaused ? "继续注入" : "暂停注入") {
                            store.genesisPaused.toggle()
                        }
                        .font(.system(size: 12))
                        .foregroundStyle(p.inkSoft)
                        .buttonStyle(.plain)
                    }
                }
                .padding(18)
                .background(cardBackground())

                // Super-Additive Topology
                HStack(alignment: .bottom) {
                    Text("非线性叠加拓扑")
                        .font(.system(size: 21, design: .serif))
                        .foregroundStyle(p.ink)
                    Spacer()
                    Button("切换 Node 4 离线 / 合流") {
                        store.toggleNode4OfflineMerge()
                    }
                    .font(.system(size: 12))
                    .foregroundStyle(p.coral)
                    .buttonStyle(.plain)
                }
                .padding(.top, 4)

                ZStack {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 12) {
                            ForEach(Array(store.nodes.enumerated()), id: \.element.id) { idx, node in
                                nodeTile(node, isHub: idx == 0)
                                if idx < store.nodes.count - 1 {
                                    let nextOff = store.nodes[idx + 1].offlineAutonomous && !store.nodes[idx + 1].online
                                    Rectangle()
                                        .fill(.clear)
                                        .frame(width: 24, height: 2)
                                        .overlay(
                                            Path { path in
                                                path.move(to: CGPoint(x: 0, y: 1))
                                                path.addLine(to: CGPoint(x: 24, y: 1))
                                            }
                                            .stroke(
                                                nextOff ? p.amberBorder : p.celadon.opacity(0.65),
                                                style: StrokeStyle(lineWidth: 1.6, dash: nextOff ? [4, 4] : [6, 4])
                                            )
                                        )
                                }
                            }
                        }
                        .padding(16)
                    }

                    // Reconnect merge tidal light wave sweeping right-to-left
                    if showMergeSweep {
                        GeometryReader { geo in
                            LinearGradient(
                                colors: [.clear, p.celadonSoft, p.coralSoft, .clear],
                                startPoint: .leading,
                                endPoint: .trailing
                            )
                            .frame(width: geo.size.width * 0.7)
                            .offset(x: geo.size.width * mergeSweepX)
                        }
                        .allowsHitTesting(false)
                    }
                }
                .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
                .background(cardBackground(radius: 20))
                .onChange(of: store.mergeWavePulseID) { _, newVal in
                    guard newVal != nil, !reduceMotion else { return }
                    showMergeSweep = true
                    mergeSweepX = 1.05
                    withAnimation(.easeOut(duration: 1.05)) {
                        mergeSweepX = -0.85
                    }
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.1) {
                        showMergeSweep = false
                    }
                }

                // 4 Key Additive Metrics
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 14) {
                    metricTile(label: "叠加能力指数", value: String(format: "%.1f%%", store.compoundedPeakPct))
                    metricTile(label: "在线设备", value: "\(store.onlineNodeCount) / \(store.nodes.count)")
                    metricTile(label: "30B 锚点", value: "\(store.totalAnchorCount) · \(store.totalAnchorCount * 30) B")
                    metricTile(label: "世界模型版本", value: "v\(store.worldModelVer)")
                }
                .padding(.top, 4)
            }
            .padding(.horizontal, 16)
            .padding(.top, 14)
            .padding(.bottom, 32)
        }
        .onAppear {
            guard !reduceMotion else { return }
            withAnimation(.easeInOut(duration: 3.4).repeatForever(autoreverses: true)) {
                amberBreath = true
            }
        }
    }

    @ViewBuilder
    private func nodeTile(_ node: OwnedNodeItem, isHub: Bool) -> some View {
        let isOffline = node.offlineAutonomous && !node.online
        let border = isOffline ? p.amberBorder : (isHub ? p.coralBorder : p.hairlineStrong)
        let dotCol = isOffline ? p.amber : (isHub ? p.coral : p.celadon)

        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Circle()
                    .fill(dotCol)
                    .frame(width: 7, height: 7)
                    .opacity(isOffline ? (amberBreath ? 1.0 : 0.52) : 1.0)
                Text(node.short)
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(p.ink)
                Spacer()
                Text("\(Int(node.cumulativePct))%")
                    .font(.system(size: 15, design: .serif))
                    .foregroundStyle(isOffline ? p.amber : p.ink)
            }
            Text(node.label)
                .font(.system(size: 11))
                .foregroundStyle(p.inkSoft)
                .lineLimit(1)
            Text(isOffline ? "Last Record · +\(node.pendingAnchors)×30B" : "\(node.linkTier) · \(String(format: "%.1f", node.latencyMs))ms")
                .font(.system(size: 9.5, design: .monospaced))
                .foregroundStyle(isOffline ? p.amber : p.inkMuted)
                .lineLimit(1)
        }
        .padding(12)
        .frame(width: 146)
        .background(
            ZStack {
                if isOffline {
                    RoundedRectangle(cornerRadius: 17, style: .continuous)
                        .stroke(p.amber.opacity(amberBreath ? 0.52 : 0.14), lineWidth: 2)
                        .padding(-4)
                }
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(isOffline ? p.amberCard : p.paperPure)
                    .overlay(
                        RoundedRectangle(cornerRadius: 14, style: .continuous)
                            .stroke(border, style: StrokeStyle(lineWidth: isOffline || isHub ? 1.3 : 1.0, dash: isOffline ? [5, 3.5] : []))
                    )
            }
        )
        .onTapGesture {
            store.activeTraceSheet = [
                TraceRecord(title: "\(node.short) · \(node.label)", detail: "DID: \(node.did)"),
                TraceRecord(title: "Additive Index", detail: "Cumulative \(Int(node.cumulativePct))%"),
                TraceRecord(
                    title: "Sync Status",
                    detail: isOffline
                        ? "Offline autonomous on Last Record · \(node.pendingAnchors) × 30 B queued"
                        : "Online via \(node.linkTier) (\(node.latencyMs) ms) · HLC synced"
                ),
            ]
        }
    }

    private func metricTile(label: String, value: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label)
                .font(.system(size: 11.5))
                .foregroundStyle(p.inkMuted)
            Text(value)
                .font(.system(size: 22, design: .serif))
                .foregroundStyle(p.ink)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .background(cardBackground(radius: 16))
    }

    private func cardBackground(radius: CGFloat = 18) -> some View {
        RoundedRectangle(cornerRadius: radius, style: .continuous)
            .fill(p.paperPure)
            .overlay(
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .stroke(p.hairline, lineWidth: 1)
            )
            .shadow(color: p.shadowColor, radius: 10, y: 3)
    }
}
