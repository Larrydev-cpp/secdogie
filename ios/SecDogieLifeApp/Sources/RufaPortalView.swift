import SwiftUI

/// Main minimalist rufa v1.1 portal view:
/// - Full-bleed 60fps Metal Purple Fluid Vortex (Dark Purple default / Light Purple toggle)
/// - Generous purple fluid whitespace at rest
/// - Signature 3-stage Vortex -> Transparent Pro Liquid Glass -> Center-Outward Radial Electric Blue emergence
/// - Strictly restrained Pro Liquid Glass reserved ONLY for the bottom dialogue input capsule
///   with an embedded right-side solid Electric Blue send button.
struct RufaPortalView: View {
    @ObservedObject var store: RufaAppStore
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var draftText: String = ""
    @State private var showSettingsSheet: Bool = false
    @State private var showHistorySheet: Bool = false
    @State private var dragOffsetY: CGFloat = 0
    @FocusState private var isComposerFocused: Bool

    var body: some View {
        ZStack {
            // 1. Full-viewport 60fps Metal Purple Fluid Vortex
            RufaVortexBackgroundView(
                theme: store.theme,
                vortexEnergy: store.vortexEnergy,
                vortexContraction: store.vortexContraction,
                intensity: store.vortexIntensity
            )
            .onTapGesture {
                isComposerFocused = false
            }

            // 2. Minimalist foreground chrome + centered emerging dialogue stage
            VStack(spacing: 0) {
                topBar
                    .padding(.horizontal, 18)
                    .padding(.top, 10)

                Spacer(minLength: 16)

                vortexEmergenceStage
                    .padding(.horizontal, 22)

                Spacer(minLength: 16)
            }
        }
        // 3. Bottom-anchored Pro Liquid Glass capsule naturally tracking the iOS keyboard
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 10) {
                if store.isCardDismissedToVortex && store.activeRufaMessage != nil {
                    restorePillButton
                }
                bottomLiquidGlassComposer
            }
            .padding(.horizontal, 16)
            .padding(.top, 6)
            .padding(.bottom, 10)
        }
        .sheet(isPresented: $showSettingsSheet) {
            RufaMuseSettingsView(store: store)
                .preferredColorScheme(store.theme.colorScheme)
        }
        .sheet(isPresented: $showHistorySheet) {
            RufaConversationHistorySheet(
                store: store,
                onSelectMessage: { msg in
                    showHistorySheet = false
                    store.presentRufaMessage(msg, animateVortex: !reduceMotion, appendToStream: false)
                }
            )
            .preferredColorScheme(store.theme.colorScheme)
        }
        .task {
            await store.refreshEdgeState()
        }
    }

    // MARK: - Minimal Top Bar

    private var topBar: some View {
        HStack(spacing: 12) {
            Button {
                showSettingsSheet = true
            } label: {
                HStack(spacing: 10) {
                    RufaDeltaBadge(
                        size: 38,
                        cornerRadius: 11,
                        invertedOnBlack: store.theme == .darkPurple
                    )
                    VStack(alignment: .leading, spacing: 2) {
                        Text("rufa")
                            .font(.system(size: 17, weight: .semibold, design: .rounded))
                            .tracking(-0.4)
                            .foregroundStyle(RufaPalette.primaryText(store.theme))
                        HStack(spacing: 5) {
                            Circle()
                                .fill(store.isOfflineLocalMode ? RufaPalette.lightDeep : RufaPalette.electricCyan)
                                .frame(width: 6, height: 6)
                            Text(store.isOfflineLocalMode ? "本地 15B" : store.morphState)
                                .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                                .foregroundStyle(RufaPalette.secondaryText(store.theme))
                        }
                    }
                }
            }
            .buttonStyle(.plain)
            .accessibilityLabel("打开 rufa 设置")

            Spacer()

            HStack(spacing: 8) {
                Button {
                    withAnimation(.easeInOut(duration: 0.32)) {
                        store.setTheme(store.theme == .darkPurple ? .lightPurple : .darkPurple)
                    }
                } label: {
                    Image(systemName: store.theme == .darkPurple ? "sun.max.fill" : "moon.stars.fill")
                        .font(.system(size: 15, weight: .medium))
                        .foregroundStyle(RufaPalette.primaryText(store.theme))
                        .frame(width: 38, height: 38)
                        .background(
                            Circle()
                                .fill(RufaPalette.subtleSurface(store.theme))
                                .overlay(
                                    Circle()
                                        .strokeBorder(RufaPalette.subtleStroke(store.theme), lineWidth: 1)
                                )
                        )
                }
                .buttonStyle(.plain)
                .accessibilityLabel(store.theme == .darkPurple ? "切换到亮紫主题" : "切换到暗紫主题")

                Button {
                    showHistorySheet = true
                } label: {
                    Image(systemName: "clock.arrow.circlepath")
                        .font(.system(size: 15, weight: .medium))
                        .foregroundStyle(RufaPalette.primaryText(store.theme))
                        .frame(width: 38, height: 38)
                        .background(
                            Circle()
                                .fill(RufaPalette.subtleSurface(store.theme))
                                .overlay(
                                    Circle()
                                        .strokeBorder(RufaPalette.subtleStroke(store.theme), lineWidth: 1)
                                )
                        )
                }
                .buttonStyle(.plain)
                .accessibilityLabel("查看最近对话流")
            }
        }
    }

    // MARK: - Vortex Emergence Stage

    @ViewBuilder
    private var vortexEmergenceStage: some View {
        if store.emergencePhase == .vortexContracting {
            // Stage 1 (0–320ms): Vortex contracts inward before glass materializes
            VStack(spacing: 10) {
                ProgressView()
                    .tint(RufaPalette.electricCyan)
                    .scaleEffect(0.95)
                Text("漩涡汇聚中…")
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(RufaPalette.secondaryText(store.theme))
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .transition(.opacity.combined(with: .scale(scale: 0.90)))
        } else if let msg = store.activeRufaMessage, !store.isCardDismissedToVortex {
            emergingDialogueCard(for: msg)
                .offset(y: dragOffsetY)
                .gesture(
                    DragGesture(minimumDistance: 12)
                        .onChanged { value in
                            dragOffsetY = value.translation.height * 0.42
                        }
                        .onEnded { value in
                            if value.translation.height > 64 {
                                store.dismissActiveCardToVortex()
                            } else if value.translation.height < -54 {
                                showHistorySheet = true
                            }
                            withAnimation(.spring(response: 0.34, dampingFraction: 0.82)) {
                                dragOffsetY = 0
                            }
                        }
                )
                .transition(
                    .asymmetric(
                        insertion: .scale(scale: 0.84).combined(with: .opacity),
                        removal: .scale(scale: 0.88).combined(with: .opacity)
                    )
                )
        } else {
            // Quiet breathing purple fluid whitespace (zero clutter)
            EmptyView()
        }
    }

    private func emergingDialogueCard(for message: RufaDialogueMessage) -> some View {
        let isElectricFilled =
            store.emergencePhase == .electricBlueFilling || store.emergencePhase == .settled
        let fillScale: CGFloat = isElectricFilled ? 2.8 : 0.001
        let cornerRadius: CGFloat = 30

        return VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .center, spacing: 8) {
                Circle()
                    .fill(isElectricFilled ? Color.white : RufaPalette.electricCyan)
                    .frame(width: 7, height: 7)

                Text(message.provenance)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(
                        isElectricFilled
                            ? Color.white.opacity(0.88)
                            : RufaPalette.secondaryText(store.theme)
                    )

                Spacer()

                if let hex = message.anchor15bHex, !hex.isEmpty {
                    Text("15B·\(hex.prefix(6))")
                        .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                        .foregroundStyle(
                            isElectricFilled
                                ? Color.white.opacity(0.90)
                                : RufaPalette.secondaryText(store.theme)
                        )
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(
                            Capsule()
                                .fill(
                                    isElectricFilled
                                        ? Color.white.opacity(0.18)
                                        : RufaPalette.subtleSurface(store.theme)
                                )
                        )
                }

                Button {
                    store.dismissActiveCardToVortex()
                } label: {
                    Image(systemName: "xmark")
                        .font(.system(size: 11, weight: .bold))
                        .foregroundStyle(
                            isElectricFilled
                                ? Color.white.opacity(0.86)
                                : RufaPalette.secondaryText(store.theme)
                        )
                        .frame(width: 26, height: 26)
                        .background(
                            Circle()
                                .fill(
                                    isElectricFilled
                                        ? Color.white.opacity(0.16)
                                        : RufaPalette.subtleSurface(store.theme)
                                )
                        )
                }
                .buttonStyle(.plain)
                .accessibilityLabel("收回漩涡")
            }

            ScrollView(.vertical, showsIndicators: false) {
                Text(message.text)
                    .font(.system(size: 16.5, weight: .regular))
                    .lineSpacing(5)
                    .foregroundStyle(
                        isElectricFilled
                            ? Color.white
                            : RufaPalette.primaryText(store.theme)
                    )
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .textSelection(.enabled)
            }
            .frame(maxHeight: 280)

            HStack {
                Text("上滑查看对话流 · 下滑回归漩涡")
                    .font(.system(size: 10.5, weight: .regular))
                    .foregroundStyle(
                        isElectricFilled
                            ? Color.white.opacity(0.68)
                            : RufaPalette.secondaryText(store.theme).opacity(0.75)
                    )
                Spacer()
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 18)
        .frame(maxWidth: 520)
        // Stage 2 (200–520ms): Pure Transparent Pro Liquid Glass base
        .rufaProLiquidGlass(theme: store.theme, cornerRadius: cornerRadius)
        // Stage 3 (420–850ms): Center-outward Gradient Electric Blue radial mask fill
        .background(
            ZStack {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .fill(RufaPalette.electricGradient)
                RadialGradient(
                    colors: [Color.white.opacity(0.24), Color.clear],
                    center: .topLeading,
                    startRadius: 6,
                    endRadius: 240
                )
            }
            .mask(
                GeometryReader { geo in
                    let diameter = hypot(geo.size.width, geo.size.height)
                    Circle()
                        .frame(width: diameter, height: diameter)
                        .scaleEffect(fillScale)
                        .position(x: geo.size.width * 0.5, y: geo.size.height * 0.5)
                }
            )
            .clipShape(RoundedRectangle(cornerRadius: cornerRadius, style: .continuous))
            .allowsHitTesting(false)
        )
        .overlay(
            RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                .strokeBorder(
                    isElectricFilled
                        ? Color.white.opacity(0.36)
                        : Color.clear,
                    lineWidth: 1
                )
                .allowsHitTesting(false)
        )
        .shadow(
            color: isElectricFilled ? RufaPalette.electricBlue.opacity(0.44) : Color.clear,
            radius: 26,
            x: 0,
            y: 12
        )
        .animation(
            reduceMotion ? .easeInOut(duration: 0.16) : .timingCurve(0.22, 1.0, 0.36, 1.0, duration: 0.42),
            value: isElectricFilled
        )
    }

    // MARK: - Restore Floating Pill

    private var restorePillButton: some View {
        Button {
            store.restoreActiveCardFromVortex(reduceMotion: reduceMotion)
        } label: {
            HStack(spacing: 6) {
                Circle()
                    .fill(RufaPalette.electricCyan)
                    .frame(width: 6, height: 6)
                Text("唤醒上一条回复")
                    .font(.system(size: 12.5, weight: .medium))
                    .foregroundStyle(RufaPalette.primaryText(store.theme))
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 7)
            .background(
                Capsule()
                    .fill(RufaPalette.subtleSurface(store.theme))
                    .overlay(
                        Capsule()
                            .strokeBorder(RufaPalette.subtleStroke(store.theme), lineWidth: 1)
                    )
            )
        }
        .buttonStyle(.plain)
    }

    // MARK: - ONLY Persistent Pro Liquid Glass Capsule + Embedded Solid Electric Blue Send Button

    private var bottomLiquidGlassComposer: some View {
        let trimmed = draftText.trimmingCharacters(in: .whitespacesAndNewlines)
        let canSend = !trimmed.isEmpty && !store.isSending

        return HStack(alignment: .bottom, spacing: 10) {
            TextField(
                "与 rufa 对话…",
                text: $draftText,
                axis: .vertical
            )
            .lineLimit(1...4)
            .focused($isComposerFocused)
            .submitLabel(.send)
            .onSubmit {
                submitDraft()
            }
            .font(.system(size: 16))
            .foregroundStyle(RufaPalette.primaryText(store.theme))
            .tint(RufaPalette.electricCyan)
            .padding(.leading, 14)
            .padding(.vertical, 9)

            // Embedded right-side high-saturation solid Electric Blue send button (#007BFF -> #00D4FF)
            Button(action: submitDraft) {
                ZStack {
                    Circle()
                        .fill(RufaPalette.electricGradient)
                        .frame(width: 40, height: 40)
                        .shadow(color: RufaPalette.electricBlue.opacity(canSend ? 0.52 : 0.18), radius: 10, x: 0, y: 4)

                    if store.isSending {
                        ProgressView()
                            .tint(.white)
                            .scaleEffect(0.78)
                    } else {
                        Image(systemName: "arrow.up")
                            .font(.system(size: 16, weight: .bold))
                            .foregroundStyle(.white)
                    }
                }
            }
            .buttonStyle(.plain)
            .disabled(!canSend)
            .opacity(canSend || store.isSending ? 1.0 : 0.48)
            .padding(.trailing, 5)
            .padding(.vertical, 4)
            .accessibilityLabel("发送消息")
        }
        .padding(.horizontal, 4)
        .padding(.vertical, 3)
        .frame(maxWidth: 560)
        .rufaProLiquidGlass(theme: store.theme, cornerRadius: 28)
    }

    private func submitDraft() {
        let text = draftText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !store.isSending else { return }
        draftText = ""
        isComposerFocused = false
        Task {
            await store.sendUserMessage(text, reduceMotion: reduceMotion)
        }
    }
}

/// Clean flat modal sheet for browsing recent dialogue turns and pulling any rufa reply back into the vortex.
private struct RufaConversationHistorySheet: View {
    @ObservedObject var store: RufaAppStore
    let onSelectMessage: (RufaDialogueMessage) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Group {
                if store.messages.isEmpty {
                    ContentUnavailableView(
                        "暂无对话记录",
                        systemImage: "sparkles",
                        description: Text("在底部液态玻璃输入框发送第一条消息，rufa 将从漩涡中显形。")
                    )
                } else {
                    List(store.messages.reversed()) { msg in
                        Button {
                            if msg.role == .rufa {
                                onSelectMessage(msg)
                            }
                        } label: {
                            VStack(alignment: .leading, spacing: 6) {
                                HStack {
                                    Text(msg.provenance)
                                        .font(.system(size: 12, weight: .semibold))
                                        .foregroundStyle(
                                            msg.role == .rufa
                                                ? RufaPalette.electricBlue
                                                : Color.secondary
                                        )
                                    Spacer()
                                    if let hex = msg.anchor15bHex {
                                        Text("15B·\(hex.prefix(6))")
                                            .font(.system(size: 10.5, design: .monospaced))
                                            .foregroundStyle(.secondary)
                                    }
                                    Text(msg.timestamp, style: .time)
                                        .font(.system(size: 11))
                                        .foregroundStyle(.secondary)
                                }
                                Text(msg.text)
                                    .font(.system(size: 15))
                                    .foregroundStyle(.primary)
                                    .multilineTextAlignment(.leading)
                            }
                            .padding(.vertical, 4)
                        }
                        .buttonStyle(.plain)
                    }
                    .listStyle(.insetGrouped)
                }
            }
            .navigationTitle("最近对话流")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("完成") { dismiss() }
                }
            }
        }
    }
}
