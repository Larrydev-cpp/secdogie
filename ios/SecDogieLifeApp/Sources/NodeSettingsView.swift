import SwiftUI
import SecDogieLife

/// Tab 4: Node & secdogie.com HTTP/WebSocket signaling configuration + Apple 4-tier BackgroundTasks status.
struct NodeSettingsView: View {
    @ObservedObject var store: SecDogieLifeStore
    @State private var pairCode: String = ""

    private var p: TidalCoralPalette { store.palette }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("节点设置")
                        .font(.system(size: 27, design: .serif))
                        .foregroundStyle(p.ink)
                    Text("仅保存于当前设备，严禁上传对话明文或外部 API Key")
                        .font(.system(size: 13))
                        .foregroundStyle(p.inkMuted)
                }
                .padding(.bottom, 6)
                .overlay(alignment: .bottom) { Rectangle().fill(p.hairline).frame(height: 0.8) }

                // Local Identity & Username Card
                VStack(alignment: .leading, spacing: 14) {
                    Text("本机身份与称呼")
                        .font(.system(size: 13.5, weight: .medium))
                        .foregroundStyle(p.ink)

                    labeledField("用户名称", text: $store.username, placeholder: "输入你的称呼")
                    labeledField("本机节点标识", text: $store.localNodeName, placeholder: "iphone-local")

                    if !store.localDID.isEmpty {
                        Text("Ed25519 DID：\(store.localDID)")
                            .font(.system(size: 10.5, design: .monospaced))
                            .foregroundStyle(p.inkMuted)
                            .lineLimit(2)
                            .textSelection(.enabled)
                    }
                }
                .padding(18)
                .background(cardBackground())

                // Edge Signaling & Passwordless DID / Pair-Code Login Card
                VStack(alignment: .leading, spacing: 14) {
                    Text("边缘信令与免 OAuth 直连")
                        .font(.system(size: 13.5, weight: .medium))
                        .foregroundStyle(p.ink)

                    labeledField("边缘域名（HTTPS）", text: $store.signalingEndpoint, placeholder: "https://ai.am000.dpdns.org")
                    labeledField("WebSocket 信令路径", text: $store.wsSignalingPath, placeholder: "/api/hub/ws")

                    HStack(spacing: 12) {
                        Button {
                            store.saveSignalingSettings()
                        } label: {
                            Text("保存并同步")
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(p.ink)
                                .padding(.bottom, 4)
                                .overlay(alignment: .bottom) {
                                    Rectangle().fill(p.coral).frame(height: 1.4)
                                }
                        }
                        .buttonStyle(.plain)

                        Text("·").foregroundStyle(p.inkMuted)

                        Button {
                            store.authenticateWithDID()
                        } label: {
                            Text("DID 签名登录")
                                .font(.system(size: 12.5))
                                .foregroundStyle(p.celadon)
                        }
                        .buttonStyle(.plain)

                        Text("·").foregroundStyle(p.inkMuted)

                        Button {
                            store.toggleWebSocketSignaling()
                        } label: {
                            let connected: Bool = {
                                if case .websocketConnected = store.linkState { return true }
                                return false
                            }()
                            Text(connected ? "断开 WS" : "握手 WS")
                                .font(.system(size: 12.5))
                                .foregroundStyle(p.inkSoft)
                        }
                        .buttonStyle(.plain)
                    }

                    HStack(spacing: 10) {
                        TextField("输入桌面 6 位配对码", text: $pairCode)
                            .font(.system(size: 13, design: .monospaced))
                            .keyboardType(.numberPad)
                            .padding(.vertical, 6)
                            .overlay(alignment: .bottom) {
                                Rectangle().fill(p.hairlineStrong).frame(height: 0.9)
                            }
                        Button("绑定") {
                            store.claimPairCodeWithEdge(pairCode)
                        }
                        .font(.system(size: 12.5, weight: .medium))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(Capsule().fill(p.coral))
                        .buttonStyle(.plain)
                    }

                    Text("状态：\(store.linkState.shortLabel)")
                        .font(.system(size: 11.5, design: .monospaced))
                        .foregroundStyle(p.inkMuted)

                    if !store.pairNotice.isEmpty {
                        Text(store.pairNotice)
                            .font(.system(size: 11.5))
                            .foregroundStyle(p.coral)
                    }
                }
                .padding(18)
                .background(cardBackground())

                // iOS 4-Tier BackgroundTasks Compliance Card
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text("Apple 后台生命节律")
                            .font(.system(size: 13.5, weight: .medium))
                            .foregroundStyle(p.ink)
                        Spacer()
                        Toggle("", isOn: $store.backgroundSyncEnabled)
                            .labelsHidden()
                            .tint(p.coral)
                    }

                    tierRow("BGAppRefreshTask", LifeBackgroundCoordinator.refreshTaskIdentifier, "≤ 30s 增量 30B 锚点")
                    Divider().overlay(p.hairline)
                    tierRow("BGProcessingTask", LifeBackgroundCoordinator.sleepTaskIdentifier, "充电空闲离线整理")
                    Divider().overlay(p.hairline)
                    tierRow(
                        "Silent APNs",
                        "content-available: 1",
                        "\(store.silentWakesThisHour) / \(LifeBackgroundCoordinator.maxSilentPushesPerHour) 次/小时"
                    )
                }
                .padding(18)
                .background(cardBackground())

                // Privacy & Red Lines Card
                VStack(alignment: .leading, spacing: 8) {
                    Text("隐私与工程红线")
                        .font(.system(size: 13.5, weight: .medium))
                        .foregroundStyle(p.ink)
                    Text("• 零云端明文存储（Durable Object 仅中转 ≤ 256 B 脉搏与密文信封）")
                        .font(.system(size: 12.5))
                        .foregroundStyle(p.inkMuted)
                    Text("• 零像素采集、零第三方追踪、零外部预训练权重")
                        .font(.system(size: 12.5))
                        .foregroundStyle(p.inkMuted)
                    Text("• Bundle ID: \(Bundle.main.bundleIdentifier ?? "com.secdogie.life")")
                        .font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(p.inkMuted)
                        .padding(.top, 2)
                }
                .padding(18)
                .background(cardBackground())
            }
            .padding(.horizontal, 16)
            .padding(.top, 14)
            .padding(.bottom, 32)
        }
    }

    private func labeledField(_ label: String, text: Binding<String>, placeholder: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label)
                .font(.system(size: 11.5))
                .foregroundStyle(p.inkMuted)
            TextField(placeholder, text: text)
                .font(.system(size: 13.5, design: .monospaced))
                .foregroundStyle(p.ink)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .padding(.vertical, 6)
                .overlay(alignment: .bottom) {
                    Rectangle().fill(p.hairlineStrong).frame(height: 0.9)
                }
        }
    }

    private func tierRow(_ title: String, _ id: String, _ note: String) -> some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(p.ink)
                Text(id)
                    .font(.system(size: 10.5, design: .monospaced))
                    .foregroundStyle(p.inkMuted)
            }
            Spacer()
            Text(note)
                .font(.system(size: 11.5))
                .foregroundStyle(p.inkSoft)
                .multilineTextAlignment(.trailing)
        }
    }

    private func cardBackground() -> some View {
        RoundedRectangle(cornerRadius: 18, style: .continuous)
            .fill(p.paperPure)
            .overlay(RoundedRectangle(cornerRadius: 18).stroke(p.hairline, lineWidth: 1))
            .shadow(color: p.shadowColor, radius: 10, y: 3)
    }
}
