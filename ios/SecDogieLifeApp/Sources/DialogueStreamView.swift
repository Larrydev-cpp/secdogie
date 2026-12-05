import SwiftUI
import SecDogieLife

/// Tab 1: Minimalist, high-breathing ALI Proactive Dialogue Stream (zero debug buttons on surface).
struct DialogueStreamView: View {
    @ObservedObject var store: SecDogieLifeStore
    @State private var draftText: String = ""
    @State private var dotExpanded: Bool = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var p: TidalCoralPalette { store.palette }

    private var modeDotColor: Color {
        switch store.cognitiveMode {
        case .dmn: return p.celadon
        case .taskPositive: return p.coral
        case .syntheticSleep: return p.sage
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            // Single-line natural status strip (leaves >75% first-screen height for dialogue cards)
            HStack(spacing: 8) {
                HStack(spacing: 9) {
                    ZStack {
                        Circle()
                            .stroke(modeDotColor.opacity(dotExpanded ? 0.55 : 0.22), lineWidth: 1)
                            .frame(width: 16, height: 16)
                            .scaleEffect(dotExpanded ? 1.18 : 0.86)
                        Circle()
                            .fill(modeDotColor)
                            .frame(width: 7.5, height: 7.5)
                    }
                    .onAppear {
                        guard !reduceMotion else { return }
                        withAnimation(.easeInOut(duration: 3.4).repeatForever(autoreverses: true)) {
                            dotExpanded = true
                        }
                    }

                    Text("\(store.awakeLabel) · \(store.onlineNodeCount) 节点在线")
                        .font(.system(size: 12.5))
                        .foregroundStyle(p.inkSoft)
                        .lineLimit(1)
                }

                Spacer(minLength: 6)

                Button {
                    withAnimation(.spring(response: 0.36, dampingFraction: 0.82)) {
                        store.activeTab = .pulse
                    }
                } label: {
                    Text(store.compactGenesisLabel)
                        .font(.system(size: 10.5, design: .monospaced))
                        .foregroundStyle(p.inkSoft)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(
                            Capsule()
                                .stroke(p.hairlineStrong, lineWidth: 0.9)
                        )
                }
                .buttonStyle(.plain)

                Button {
                    store.deepFocus.toggle()
                } label: {
                    Text(store.deepFocus ? "勿扰中" : "可开口")
                        .font(.system(size: 11.5))
                        .foregroundStyle(store.deepFocus ? p.amber : p.inkMuted)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 4)
                        .background(
                            Capsule()
                                .fill(store.deepFocus ? p.amberSoft : .clear)
                        )
                }
                .buttonStyle(.plain)
            }
            .padding(.horizontal, 18)
            .padding(.top, 10)
            .padding(.bottom, 12)
            .overlay(alignment: .bottom) {
                Rectangle()
                    .fill(p.hairline)
                    .frame(height: 0.8)
                    .padding(.horizontal, 18)
            }

            // High-breathing proactive dialogue stream
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 18) {
                        if store.dialogueItems.isEmpty {
                            VStack(spacing: 14) {
                                CoralBrandSeal(size: 48, isDark: p.isDark)
                                Text(store.username.isEmpty ? "潮汐平稳，本地在线。" : "\(store.username)，一切平稳。")
                                    .font(.system(size: 22, design: .serif))
                                    .foregroundStyle(p.ink)
                                Text("纯 Swift 16K 基底已就绪（离线可用）。\n直接说点什么，每条记录都会写入 30B 记忆锚点并持久化在本机。")
                                    .font(.system(size: 13))
                                    .lineSpacing(5)
                                    .multilineTextAlignment(.center)
                                    .foregroundStyle(p.inkMuted)
                            }
                            .padding(.horizontal, 24)
                            .padding(.top, 76)
                        }
                        ForEach(store.dialogueItems) { item in
                            if item.isUser {
                                userBubble(item)
                                    .id(item.id)
                            } else {
                                aliCard(item)
                                    .id(item.id)
                            }
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.top, 18)
                    .padding(.bottom, 26)
                }
                .refreshable {
                    store.syncWithEdgeNow()
                }
                .onChange(of: store.dialogueItems.count) { _, _ in
                    if let last = store.dialogueItems.last {
                        withAnimation(.spring(response: 0.36, dampingFraction: 0.84)) {
                            proxy.scrollTo(last.id, anchor: .bottom)
                        }
                    }
                }
            }

            // Floating frosted reply composer pinned cleanly above home indicator
            composerDock
        }
    }

    @ViewBuilder
    private func aliCard(_ item: DialogueEntry) -> some View {
        VStack(alignment: .leading, spacing: 11) {
            HStack {
                HStack(spacing: 7) {
                    Circle()
                        .fill(toneColor(item.tone))
                        .frame(width: 6.5, height: 6.5)
                    Text(item.provenance)
                        .font(.system(size: 12))
                        .foregroundStyle(p.inkMuted)
                }
                Spacer()
                Text(item.timeLabel)
                    .font(.system(size: 11.5, design: .monospaced))
                    .foregroundStyle(p.inkMuted)
            }

            Text(item.text)
                .font(.system(size: 15.2))
                .lineSpacing(6.5)
                .foregroundStyle(p.ink)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: 12) {
                Button("回复") {
                    store.replyingTo = item
                }
                .font(.system(size: 12.5))
                .foregroundStyle(p.inkSoft)
                .buttonStyle(.plain)

                if !item.traces.isEmpty {
                    Button("· 查看脉络") {
                        store.activeTraceSheet = item.traces
                    }
                    .font(.system(size: 12))
                    .foregroundStyle(p.inkMuted)
                    .buttonStyle(.plain)
                }
                Spacer()
            }
            .padding(.top, 3)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 19)
        .background(
            RoundedRectangle(cornerRadius: 20, style: .continuous)
                .fill(item.tone == .risk ? p.coralCard : p.paperPure)
                .overlay(
                    RoundedRectangle(cornerRadius: 20, style: .continuous)
                        .stroke(item.tone == .risk ? p.coralBorder : p.hairline, lineWidth: 1)
                )
                .shadow(color: p.shadowColor, radius: 12, y: 4)
        )
    }

    @ViewBuilder
    private func userBubble(_ item: DialogueEntry) -> some View {
        HStack {
            Spacer(minLength: 52)
            VStack(alignment: .leading, spacing: 4) {
                if let ref = item.replyToProvenance {
                    Text("↩ \(ref)")
                        .font(.system(size: 11))
                        .foregroundStyle(p.inkMuted)
                        .padding(.leading, 7)
                        .overlay(alignment: .leading) {
                            Rectangle().fill(p.coralBorder).frame(width: 2)
                        }
                }
                Text(item.text)
                    .font(.system(size: 14.8))
                    .lineSpacing(4)
                    .foregroundStyle(p.ink)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 11)
            .background(
                UnevenRoundedRectangle(
                    topLeadingRadius: 18,
                    bottomLeadingRadius: 18,
                    bottomTrailingRadius: 6,
                    topTrailingRadius: 18
                )
                .fill(p.paperTint)
                .overlay(
                    UnevenRoundedRectangle(
                        topLeadingRadius: 18,
                        bottomLeadingRadius: 18,
                        bottomTrailingRadius: 6,
                        topTrailingRadius: 18
                    )
                    .stroke(p.hairline, lineWidth: 0.9)
                )
            )
        }
    }

    private var composerDock: some View {
        VStack(spacing: 8) {
            if let ref = store.replyingTo {
                HStack {
                    Text("回复：\(ref.provenance)")
                        .font(.system(size: 12))
                        .foregroundStyle(p.inkSoft)
                        .lineLimit(1)
                    Spacer()
                    Button("取消") {
                        store.replyingTo = nil
                    }
                    .font(.system(size: 12))
                    .foregroundStyle(p.coral)
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 6)
                .background(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(p.paperPure.opacity(0.92))
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(p.hairline, lineWidth: 0.8))
                )
            }

            HStack(spacing: 10) {
                TextField("写点什么…", text: $draftText)
                    .font(.system(size: 15))
                    .foregroundStyle(p.ink)
                    .submitLabel(.send)
                    .onSubmit(submitDraft)

                Button(action: submitDraft) {
                    Image(systemName: "arrow.up")
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundStyle(Color(red: 1.0, green: 0.992, blue: 0.976))
                        .frame(width: 34, height: 34)
                        .background(Circle().fill(p.coral))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("发送")
            }
            .padding(.leading, 18)
            .padding(.trailing, 7)
            .padding(.vertical, 7)
            .background(
                Capsule()
                    .fill(p.paperPure.opacity(0.94))
                    .overlay(Capsule().stroke(p.hairlineStrong, lineWidth: 0.9))
                    .shadow(color: p.shadowColor, radius: 14, y: 6)
            )
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .padding(.bottom, 12)
        .background(
            LinearGradient(
                colors: [p.canvas.opacity(0), p.canvas.opacity(0.94), p.canvas],
                startPoint: .top,
                endPoint: .bottom
            )
            .ignoresSafeArea(edges: .bottom)
        )
    }

    private func submitDraft() {
        let out = draftText
        draftText = ""
        store.sendHumanReply(out)
    }

    private func toneColor(_ tone: UtteranceTone) -> Color {
        switch tone {
        case .dmn: return p.celadon
        case .sleep: return p.sage
        case .offline, .fork: return p.amber
        case .risk: return p.coral
        }
    }
}
