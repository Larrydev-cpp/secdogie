import SwiftUI

/// Zero-friction rufa v1.1 iOS login screen:
/// Displays ONLY Deployed Domain + ADMIN_KEY (stored strictly in Apple Keychain).
/// Zero did:key exposure, zero 6-digit pairing code friction.
struct RufaLoginView: View {
    @ObservedObject var store: RufaAppStore
    @State private var domainInput: String = ""
    @State private var adminKeyInput: String = ""
    @FocusState private var focusedField: Field?

    private enum Field {
        case domain
        case adminKey
    }

    var body: some View {
        ZStack {
            RufaVortexBackgroundView(
                theme: .darkPurple,
                vortexEnergy: store.isConnecting ? 0.72 : 0.24,
                vortexContraction: store.isConnecting ? 0.66 : 0.16,
                intensity: store.vortexIntensity
            )

            VStack(spacing: 28) {
                Spacer(minLength: 24)

                // Pure-black mirrored asymmetric Delta Δ emblem + crisp rufa v1.1 brand
                VStack(spacing: 14) {
                    RufaDeltaBadge(size: 74, cornerRadius: 22, invertedOnBlack: true)
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text("rufa")
                            .font(.system(size: 36, weight: .semibold, design: .rounded))
                            .tracking(-1.0)
                            .foregroundStyle(.white)
                        Text("v1.1")
                            .font(.system(size: 12, weight: .semibold, design: .monospaced))
                            .foregroundStyle(RufaPalette.electricCyan)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 3)
                            .background(
                                Capsule()
                                    .fill(RufaPalette.electricBlue.opacity(0.20))
                                    .overlay(
                                        Capsule()
                                            .strokeBorder(RufaPalette.electricCyan.opacity(0.45), lineWidth: 1)
                                    )
                            )
                    }
                    Text("极简人工生命 · 私有 Cloudflare 边缘脑")
                        .font(.system(size: 13.5, weight: .regular))
                        .foregroundStyle(RufaPalette.secondaryText(.darkPurple))
                }

                // Minimal two-field connect group (Domain + ADMIN_KEY)
                VStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("部署域名")
                            .font(.system(size: 12, weight: .medium))
                            .foregroundStyle(RufaPalette.secondaryText(.darkPurple))
                            .padding(.leading, 4)

                        TextField("https://ai.am000.dpdns.org", text: $domainInput)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled(true)
                            .keyboardType(.URL)
                            .submitLabel(.next)
                            .focused($focusedField, equals: .domain)
                            .onSubmit { focusedField = .adminKey }
                            .font(.system(size: 15, design: .monospaced))
                            .foregroundStyle(.white)
                            .padding(.horizontal, 14)
                            .frame(height: 48)
                            .background(
                                RoundedRectangle(cornerRadius: 14, style: .continuous)
                                    .fill(RufaPalette.subtleSurface(.darkPurple))
                                    .overlay(
                                        RoundedRectangle(cornerRadius: 14, style: .continuous)
                                            .strokeBorder(
                                                focusedField == .domain
                                                    ? RufaPalette.electricCyan.opacity(0.75)
                                                    : RufaPalette.subtleStroke(.darkPurple),
                                                lineWidth: 1
                                            )
                                    )
                            )
                    }

                    VStack(alignment: .leading, spacing: 6) {
                        Text("ADMIN_KEY")
                            .font(.system(size: 12, weight: .medium))
                            .foregroundStyle(RufaPalette.secondaryText(.darkPurple))
                            .padding(.leading, 4)

                        SecureField("输入 Cloudflare Secret ADMIN_KEY", text: $adminKeyInput)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled(true)
                            .submitLabel(.go)
                            .focused($focusedField, equals: .adminKey)
                            .onSubmit { submitConnect() }
                            .font(.system(size: 15, design: .monospaced))
                            .foregroundStyle(.white)
                            .padding(.horizontal, 14)
                            .frame(height: 48)
                            .background(
                                RoundedRectangle(cornerRadius: 14, style: .continuous)
                                    .fill(RufaPalette.subtleSurface(.darkPurple))
                                    .overlay(
                                        RoundedRectangle(cornerRadius: 14, style: .continuous)
                                            .strokeBorder(
                                                focusedField == .adminKey
                                                    ? RufaPalette.electricCyan.opacity(0.75)
                                                    : RufaPalette.subtleStroke(.darkPurple),
                                                lineWidth: 1
                                            )
                                    )
                            )
                    }

                    if let err = store.authError, !err.isEmpty {
                        Text(err)
                            .font(.system(size: 12.5))
                            .foregroundStyle(Color(red: 1.0, green: 0.62, blue: 0.68))
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.horizontal, 4)
                    }

                    // Solid Electric Blue primary connect CTA
                    Button(action: submitConnect) {
                        HStack(spacing: 8) {
                            if store.isConnecting {
                                ProgressView()
                                    .tint(.white)
                                    .scaleEffect(0.85)
                            }
                            Text(store.isConnecting ? "正在校验连接…" : "连接边缘脑")
                                .font(.system(size: 16, weight: .semibold))
                        }
                        .foregroundStyle(.white)
                        .frame(maxWidth: .infinity)
                        .frame(height: 50)
                        .background(
                            RoundedRectangle(cornerRadius: 15, style: .continuous)
                                .fill(RufaPalette.electricGradient)
                        )
                        .shadow(color: RufaPalette.electricBlue.opacity(0.45), radius: 16, x: 0, y: 8)
                    }
                    .disabled(store.isConnecting || domainInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || adminKeyInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .opacity((domainInput.isEmpty || adminKeyInput.isEmpty) ? 0.65 : 1.0)
                    .padding(.top, 6)

                    Button {
                        store.enterOfflineLocalMode()
                    } label: {
                        Text("离线本地体验（15B 记忆）")
                            .font(.system(size: 13.5, weight: .medium))
                            .foregroundStyle(RufaPalette.secondaryText(.darkPurple))
                            .padding(.vertical, 8)
                    }
                }
                .padding(.horizontal, 24)
                .frame(maxWidth: 420)

                Spacer(minLength: 24)

                Text("凭证仅加密存储于 iOS Keychain · 零明文日志")
                    .font(.system(size: 11.5))
                    .foregroundStyle(RufaPalette.secondaryText(.darkPurple).opacity(0.70))
                    .padding(.bottom, 16)
            }
        }
        .preferredColorScheme(.dark)
        .onAppear {
            if domainInput.isEmpty {
                domainInput = store.primaryDomain
            }
        }
    }

    private func submitConnect() {
        focusedField = nil
        let dom = domainInput
        let key = adminKeyInput
        Task {
            let ok = await store.connectWithDomain(dom, adminKey: key)
            if ok {
                adminKeyInput = ""
            }
        }
    }
}
