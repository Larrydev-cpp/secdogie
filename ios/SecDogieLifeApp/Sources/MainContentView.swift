import SwiftUI

private struct ThemeButtonOriginKey: PreferenceKey {
    static var defaultValue: CGPoint = .zero
    static func reduce(value: inout CGPoint, nextValue: () -> CGPoint) {
        let next = nextValue()
        if next != .zero { value = next }
    }
}

/// Root Tidal Coral 4-tab container with sliding coral tab indicator,
/// native Ocean Wave theme toggle transition, and Full-Screen Vortex -> Coral Morph sync overlay.
struct MainContentView: View {
    @ObservedObject var store: SecDogieLifeStore
    @Namespace private var tabNamespace
    @State private var themeButtonOrigin: CGPoint = .zero

    private var p: TidalCoralPalette { store.palette }
    private var isVortexActive: Bool { store.vortexToken != nil }

    var body: some View {
        ZStack {
            // Live Application Viewport (subtle GPU pull ONLY while vortex sync is active)
            ZStack {
                TidalAmbientBackdrop(palette: p)

                VStack(spacing: 0) {
                    topBar
                    tabContent
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .scaleEffect(isVortexActive ? 0.962 : 1.0)
            .rotationEffect(.degrees(isVortexActive ? -1.4 : 0.0))
            .animation(.easeInOut(duration: 0.34), value: isVortexActive)

            // Signature Motion 2: Full-Screen Fluid Vortex -> Canonical Ocean Coral Morph
            if let vToken = store.vortexToken {
                VortexCoralOverlay(
                    token: vToken,
                    palette: p,
                    onMidSync: { store.executeVortexMidSync() },
                    onComplete: { store.finishVortexSync() }
                )
                .zIndex(10)
            }

            // Signature Motion 1: Ocean Wave Light <-> Dark Theme Transition
            if let wToken = store.waveToken {
                WaveThemeTransition(
                    token: wToken,
                    onFlipTheme: { next in store.applyWaveThemeFlip(next) },
                    onComplete: { store.finishWaveTransition() }
                )
                .zIndex(20)
            }
        }
        .coordinateSpace(name: "rootCanvas")
        .onPreferenceChange(ThemeButtonOriginKey.self) { pt in
            themeButtonOrigin = pt
        }
        .preferredColorScheme(store.theme.colorScheme)
        .sheet(
            isPresented: Binding(
                get: { store.activeTraceSheet != nil },
                set: { if !$0 { store.activeTraceSheet = nil } }
            )
        ) {
            TraceDrawerSheet(
                traces: store.activeTraceSheet ?? [],
                palette: p,
                onClose: { store.activeTraceSheet = nil }
            )
            .presentationDetents([.medium, .large])
            .presentationDragIndicator(.visible)
        }
    }

    /// Minimal single-line top bar aligned with secdogie.com mobile layout & comfortable tap targets.
    private var topBar: some View {
        HStack(spacing: 8) {
            CoralBrandSeal(size: 24, isDark: p.isDark)

            Spacer(minLength: 4)

            HStack(spacing: 14) {
                ForEach(AppTab.allCases) { tab in
                    let isSelected = store.activeTab == tab
                    Button {
                        withAnimation(.spring(response: 0.36, dampingFraction: 0.80)) {
                            store.activeTab = tab
                        }
                    } label: {
                        VStack(spacing: 5) {
                            Text(tab.label)
                                .font(.system(size: 13.5, weight: isSelected ? .medium : .regular))
                                .foregroundStyle(isSelected ? p.ink : p.inkMuted)
                                .lineLimit(1)
                            if isSelected {
                                Capsule()
                                    .fill(p.coral)
                                    .frame(height: 2)
                                    .matchedGeometryEffect(id: "tabIndicator", in: tabNamespace)
                            } else {
                                Color.clear.frame(height: 2)
                            }
                        }
                        .fixedSize(horizontal: true, vertical: false)
                        .padding(.vertical, 6)
                    }
                    .buttonStyle(.plain)
                }
            }

            Spacer(minLength: 4)

            HStack(spacing: 4) {
                Button {
                    store.triggerOceanWaveThemeToggle(origin: themeButtonOrigin)
                } label: {
                    Image(systemName: store.theme == .dark ? "sun.max" : "moon")
                        .font(.system(size: 14.5, weight: .regular))
                        .foregroundStyle(p.inkSoft)
                        .frame(width: 34, height: 36)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(store.theme == .dark ? "切换至浅海晨光" : "切换至深海夜潮")
                .background(
                    GeometryReader { geo in
                        let frame = geo.frame(in: .named("rootCanvas"))
                        Color.clear.preference(
                            key: ThemeButtonOriginKey.self,
                            value: CGPoint(x: frame.midX, y: frame.midY)
                        )
                    }
                )

                Button {
                    store.syncWithEdgeNow()
                } label: {
                    Image(systemName: "arrow.triangle.2.circlepath")
                        .font(.system(size: 14.5, weight: .regular))
                        .foregroundStyle(p.inkSoft)
                        .frame(width: 34, height: 36)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("保存并同步")
            }
        }
        .padding(.horizontal, 16)
        .frame(height: 54)
        .background(p.glass)
        .overlay(alignment: .bottom) {
            Rectangle().fill(p.hairline).frame(height: 0.8)
        }
    }

    @ViewBuilder
    private var tabContent: some View {
        switch store.activeTab {
        case .dialogue:
            DialogueStreamView(store: store)
        case .pulse:
            PulseTopologyView(store: store)
        case .sync:
            AnchorSyncView(store: store)
        case .settings:
            NodeSettingsView(store: store)
        }
    }
}

private struct TraceDrawerSheet: View {
    let traces: [TraceRecord]
    let palette: TidalCoralPalette
    let onClose: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    ForEach(traces) { entry in
                        VStack(alignment: .leading, spacing: 6) {
                            Text(entry.title)
                                .font(.system(size: 13.5, weight: .medium))
                                .foregroundStyle(palette.ink)
                            Text(entry.detail)
                                .font(.system(size: 12, design: .monospaced))
                                .foregroundStyle(palette.inkMuted)
                                .textSelection(.enabled)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.bottom, 12)
                        .overlay(alignment: .bottom) {
                            Rectangle().fill(palette.hairline).frame(height: 0.8)
                        }
                    }
                }
                .padding(20)
            }
            .background(palette.paperPure.ignoresSafeArea())
            .navigationTitle("计算流与门控脉络")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("收起", action: onClose)
                        .foregroundStyle(palette.coral)
                }
            }
        }
        .preferredColorScheme(palette.isDark ? .dark : .light)
    }
}
