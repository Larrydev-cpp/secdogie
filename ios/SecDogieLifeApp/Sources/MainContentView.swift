import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

private struct ThemeButtonOriginKey: PreferenceKey {
    static var defaultValue: CGPoint = .zero
    static func reduce(value: inout CGPoint, nextValue: () -> CGPoint) {
        let next = nextValue()
        if next != .zero { value = next }
    }
}

/// Root Tidal Coral container: editorial book-spread cover registration on first launch,
/// transitioning into the 4-tab workspace matching secdogie_site_preview.html 1:1.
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

                if !store.hasRegistered {
                    CoverRegistrationView(
                        store: store,
                        onToggleTheme: { origin in
                            store.triggerOceanWaveThemeToggle(origin: origin)
                        }
                    )
                    .transition(.opacity)
                } else {
                    VStack(spacing: 0) {
                        topBar
                        tabContent
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                    .transition(.opacity)
                }
            }
            .scaleEffect(isVortexActive ? 0.962 : 1.0)
            .rotationEffect(.degrees(isVortexActive ? -1.4 : 0.0))
            .animation(.easeInOut(duration: 0.34), value: isVortexActive)
            .animation(.easeInOut(duration: 0.28), value: store.hasRegistered)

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

/// First-launch editorial cover matching secdogie_site_preview.html with username registration.
private struct CoverRegistrationView: View {
    @ObservedObject var store: SecDogieLifeStore
    let onToggleTheme: (CGPoint) -> Void

    @State private var draftName: String = ""
    @State private var pairCode: String = ""
    @State private var showPairInput: Bool = false
    @State private var themeBtnPt: CGPoint = .zero

    private var p: TidalCoralPalette { store.palette }

    private var gardenUIImage: UIImage? {
        #if canImport(UIKit)
        if let url = Bundle.main.url(forResource: "garden-oil", withExtension: "jpg"),
           let data = try? Data(contentsOf: url) {
            return UIImage(data: data)
        }
        #endif
        return nil
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                HStack {
                    Spacer()
                    Button {
                        onToggleTheme(themeBtnPt)
                    } label: {
                        Image(systemName: store.theme == .dark ? "sun.max" : "moon")
                            .font(.system(size: 14))
                            .foregroundStyle(p.inkSoft)
                            .frame(width: 34, height: 32)
                            .background(
                                Capsule()
                                    .fill(p.paperPure.opacity(0.88))
                                    .overlay(Capsule().stroke(p.hairline, lineWidth: 0.9))
                            )
                    }
                    .buttonStyle(.plain)
                    .background(
                        GeometryReader { geo in
                            let f = geo.frame(in: .named("rootCanvas"))
                            Color.clear.onAppear { themeBtnPt = CGPoint(x: f.midX, y: f.midY) }
                        }
                    )
                }
                .padding(.horizontal, 20)
                .padding(.top, 12)

                VStack(spacing: 0) {
                    // Botanical header panel (matches ref_preview_cover.png right painting on phone)
                    #if canImport(UIKit)
                    if let img = gardenUIImage {
                        Image(uiImage: img)
                            .resizable()
                            .scaledToFill()
                            .frame(height: 196)
                            .clipped()
                            .overlay(p.isDark ? Color.black.opacity(0.28) : Color.clear)
                    }
                    #endif

                    // Cream editorial registration page
                    VStack(spacing: 20) {
                        Text("在你的设备间，\n持续生长、主动开口的意识")
                            .font(.system(size: 24, weight: .regular, design: .serif))
                            .lineSpacing(6)
                            .foregroundStyle(p.ink)
                            .frame(maxWidth: .infinity, alignment: .leading)

                        ZStack {
                            Circle()
                                .fill(p.celadon.opacity(p.isDark ? 0.16 : 0.14))
                                .frame(width: 82, height: 82)
                                .blur(radius: 18)
                                .offset(x: -14, y: -6)
                            Circle()
                                .fill(p.coral.opacity(p.isDark ? 0.22 : 0.18))
                                .frame(width: 86, height: 86)
                                .blur(radius: 18)
                                .offset(x: 14, y: 6)
                            CoralBrandSeal(size: 62, isDark: p.isDark)
                        }
                        .padding(.vertical, 4)

                        // Hairline-underlined username input
                        VStack(alignment: .leading, spacing: 4) {
                            Text("用户名称")
                                .font(.system(size: 11.5))
                                .foregroundStyle(p.inkMuted)
                            TextField("输入你的称呼（如：小王）", text: $draftName)
                                .font(.system(size: 15))
                                .foregroundStyle(p.ink)
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled()
                                .padding(.vertical, 8)
                                .overlay(alignment: .bottom) {
                                    Rectangle().fill(p.hairlineStrong).frame(height: 1)
                                }
                        }

                        // Primary hairline editorial CTA
                        Button {
                            store.completeRegistration(displayName: draftName)
                        } label: {
                            HStack(spacing: 8) {
                                CoralBrandSeal(size: 15, isDark: p.isDark)
                                Text("进入 ALI 主动对话流")
                                    .font(.system(size: 15, weight: .medium))
                                    .foregroundStyle(p.ink)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 11)
                            .overlay(alignment: .bottom) {
                                Rectangle().fill(p.ink.opacity(0.75)).frame(height: 1.1)
                            }
                        }
                        .buttonStyle(.plain)

                        // Optional 6-digit pairing code direct bind
                        Button {
                            withAnimation(.easeInOut(duration: 0.2)) {
                                showPairInput.toggle()
                            }
                        } label: {
                            Text("本机节点 DID / 6 位配对码直连")
                                .font(.system(size: 12.5))
                                .foregroundStyle(p.inkSoft)
                        }
                        .buttonStyle(.plain)

                        if showPairInput {
                            HStack(spacing: 10) {
                                TextField("6 位配对码", text: $pairCode)
                                    .font(.system(size: 14, design: .monospaced))
                                    .keyboardType(.numberPad)
                                    .padding(.vertical, 6)
                                    .overlay(alignment: .bottom) {
                                        Rectangle().fill(p.hairlineStrong).frame(height: 1)
                                    }
                                Button("配对并进入") {
                                    store.completeRegistration(displayName: draftName)
                                    store.claimPairCodeWithEdge(pairCode)
                                }
                                .font(.system(size: 12.5, weight: .medium))
                                .foregroundStyle(.white)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 7)
                                .background(Capsule().fill(p.coral))
                                .buttonStyle(.plain)
                            }
                        }

                        Text("纯本地 16K 基底与 Ed25519 身份，飞行模式亦可独立运行；\n发现真正值得告诉你的事时，轻声先开口。")
                            .font(.system(size: 11.5))
                            .lineSpacing(4)
                            .multilineTextAlignment(.center)
                            .foregroundStyle(p.inkMuted)
                            .padding(.top, 4)
                    }
                    .padding(.horizontal, 26)
                    .padding(.vertical, 28)
                    .background(p.paperPure)
                }
                .clipShape(RoundedRectangle(cornerRadius: 24, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 24, style: .continuous)
                        .stroke(p.hairline, lineWidth: 1)
                )
                .shadow(color: p.shadowColor, radius: 22, y: 10)
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
        }
        .onAppear {
            draftName = store.username
        }
    }
}

private struct TraceDrawerSheet: View {
    let traces: [TraceRecord]
    let palette: TidalCoralPalette
    let onClose: () -> Void

    var body: some View {
        NavigationStack {
            List {
                ForEach(traces) { trace in
                    VStack(alignment: .leading, spacing: 6) {
                        Text(trace.title)
                            .font(.system(size: 14, weight: .medium))
                            .foregroundStyle(palette.ink)
                        Text(trace.detail)
                            .font(.system(size: 12.5, design: .monospaced))
                            .foregroundStyle(palette.inkMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.vertical, 6)
                    .listRowBackground(palette.paperPure)
                }
            }
            .scrollContentBackground(.hidden)
            .background(palette.canvas)
            .navigationTitle("思考脉络")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("完成", action: onClose)
                        .foregroundStyle(palette.coral)
                }
            }
        }
    }
}
