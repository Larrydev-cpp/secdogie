import SwiftUI

/// Muse-style minimalist grouped-list settings for rufa v1.1 iOS.
/// Zero did:key exposure, zero 6-digit pairing codes; ADMIN_KEY is strictly persisted in Apple Keychain.
struct RufaMuseSettingsView: View {
    @ObservedObject var store: RufaAppStore
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var newExtraDomain: String = ""
    @State private var showReconnectSheet: Bool = false
    @State private var reconnectDomain: String = ""
    @State private var reconnectKey: String = ""
    @State private var isRunningDecay: Bool = false

    var body: some View {
        NavigationStack {
            List {
                connectionAndNodesSection
                appearanceSection
                organismAndMemorySection
                aboutSection
            }
            .listStyle(.insetGrouped)
            .navigationTitle("rufa 设置")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("完成") { dismiss() }
                        .fontWeight(.semibold)
                }
            }
            .sheet(isPresented: $showReconnectSheet) {
                reconnectCredentialSheet
                    .preferredColorScheme(store.theme.colorScheme)
            }
            .task {
                await store.refreshEdgeState()
            }
        }
    }

    // MARK: - Section 1: 连接与节点

    private var connectionAndNodesSection: some View {
        Section {
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text("主边缘域名")
                        .font(.system(size: 13))
                        .foregroundStyle(.secondary)
                    Text(store.primaryDomain)
                        .font(.system(size: 14.5, design: .monospaced))
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                Spacer()
                Text(store.isOfflineLocalMode ? "离线本地" : "已连接")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(store.isOfflineLocalMode ? Color.secondary : RufaPalette.electricBlue)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(
                        Capsule()
                            .fill(
                                store.isOfflineLocalMode
                                    ? Color.secondary.opacity(0.14)
                                    : RufaPalette.electricBlue.opacity(0.14)
                            )
                    )
            }

            HStack {
                Text("边缘变形状态")
                Spacer()
                Text(store.morphState)
                    .font(.system(size: 13, weight: .semibold, design: .monospaced))
                    .foregroundStyle(
                        store.morphState == "ACTIVE_BRAIN"
                            ? RufaPalette.electricBlue
                            : Color.orange
                    )
            }

            Button {
                reconnectDomain = store.primaryDomain
                reconnectKey = ""
                store.authError = nil
                showReconnectSheet = true
            } label: {
                Label("更新域名或重新校验 ADMIN_KEY", systemImage: "key.fill")
                    .foregroundStyle(RufaPalette.electricBlue)
            }

            if !store.extraDomains.isEmpty {
                ForEach(store.extraDomains, id: \.self) { peer in
                    HStack {
                        Image(systemName: "network")
                            .foregroundStyle(.secondary)
                        Text(peer)
                            .font(.system(size: 13.5, design: .monospaced))
                            .lineLimit(1)
                            .truncationMode(.middle)
                    }
                }
                .onDelete { indexSet in
                    let targets = indexSet.map { store.extraDomains[$0] }
                    Task {
                        for peer in targets {
                            await store.removeExtraDomain(peer)
                        }
                    }
                }
            }

            HStack(spacing: 10) {
                TextField("追加备用域名 (https://...)", text: $newExtraDomain)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .keyboardType(.URL)
                    .font(.system(size: 14, design: .monospaced))

                Button("添加") {
                    let candidate = newExtraDomain
                    newExtraDomain = ""
                    Task {
                        await store.addExtraDomain(candidate)
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(RufaPalette.electricBlue)
                .disabled(newExtraDomain.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }

            Button(role: .destructive) {
                store.disconnectSession()
                dismiss()
            } label: {
                Label("断开连接并清除 Keychain 凭证", systemImage: "rectangle.portrait.and.arrow.right")
            }
        } header: {
            Text("连接与节点")
        } footer: {
            Text("多域名弹性分片：主 Worker 触发限流变形（EXTERNAL_SEARCH_INDEX）时自动切换至备用域名。ADMIN_KEY 仅加密存放于 Apple Keychain。")
        }
    }

    // MARK: - Section 2: 外观

    private var appearanceSection: some View {
        Section {
            Picker("紫色流体主题", selection: Binding(
                get: { store.theme },
                set: { store.setTheme($0) }
            )) {
                ForEach(RufaThemeMode.allCases) { mode in
                    Text(mode.displayName).tag(mode)
                }
            }
            .pickerStyle(.segmented)

            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("漩涡流场强度")
                    Spacer()
                    Text("\(Int((store.vortexIntensity * 100).rounded()))%")
                        .font(.system(size: 13, design: .monospaced))
                        .foregroundStyle(.secondary)
                }
                Slider(
                    value: Binding(
                        get: { store.vortexIntensity },
                        set: { store.setVortexIntensity($0) }
                    ),
                    in: 0.25...1.0,
                    step: 0.05
                )
                .tint(RufaPalette.electricBlue)
            }

            HStack {
                Text("系统减弱动态效果")
                Spacer()
                Text(reduceMotion ? "已启用 · 静态紫雾" : "60fps Metal 流体")
                    .font(.system(size: 13))
                    .foregroundStyle(.secondary)
            }
        } header: {
            Text("外观")
        }
    }

    // MARK: - Section 3: 生命体与记忆

    private var organismAndMemorySection: some View {
        Section {
            HStack {
                Text("15B 动态衰减记忆")
                Spacer()
                Text("\(store.total15BAnchorCount) 条 · \(store.total15BAnchorCount * 15) B")
                    .font(.system(size: 13.5, design: .monospaced))
                    .foregroundStyle(.secondary)
            }

            HStack {
                Text("对比旧 30B 节省空间")
                Spacer()
                Text("50% · 仅存概念基元 + 5B 残差")
                    .font(.system(size: 12.5))
                    .foregroundStyle(RufaPalette.electricBlue)
            }

            Button {
                guard !isRunningDecay else { return }
                isRunningDecay = true
                Task {
                    await store.runManualDecaySweep()
                    isRunningDecay = false
                }
            } label: {
                HStack {
                    Label("立即执行艾宾浩斯衰减清理", systemImage: "sparkles")
                    Spacer()
                    if isRunningDecay {
                        ProgressView()
                            .scaleEffect(0.8)
                    }
                }
            }

            HStack {
                Text("RUFA_PLATES_R2")
                Spacer()
                Text(store.r2ModeSummary)
                    .font(.system(size: 12.5, design: .monospaced))
                    .foregroundStyle(.secondary)
            }

            Toggle(
                "自主全网只读探索爬虫",
                isOn: Binding(
                    get: { store.crawlerEnabled },
                    set: { enabled in
                        Task { await store.setCrawlerEnabled(enabled) }
                    }
                )
            )
            .tint(RufaPalette.electricBlue)

            NavigationLink {
                RufaSocraticAuditListView(items: store.socraticAuditLog)
            } label: {
                HStack {
                    Text("反事实苏格拉底门审计日志")
                    Spacer()
                    Text("\(store.socraticAuditLog.count)")
                        .font(.system(size: 13, design: .monospaced))
                        .foregroundStyle(.secondary)
                }
            }
        } header: {
            Text("生命体与记忆")
        } footer: {
            Text("爬虫统计：已消化 \(store.crawlerDigestedCount) 页 · 反事实苏格拉底门硬拦截 \(store.crawlerBlockedCount) 次越界行为。后台刷新与夜间 15B 衰减严格遵循 Apple BackgroundTasks 规范。")
        }
    }

    // MARK: - Section 4: About

    private var aboutSection: some View {
        Section {
            HStack(spacing: 12) {
                RufaDeltaBadge(
                    size: 36,
                    cornerRadius: 10,
                    invertedOnBlack: store.theme == .darkPurple
                )
                VStack(alignment: .leading, spacing: 2) {
                    Text("rufa v1.1.0")
                        .font(.system(size: 15, weight: .semibold))
                    Text("16K 规范空间 · 15B 动态衰减 · W&P 边缘脑")
                        .font(.system(size: 12))
                        .foregroundStyle(.secondary)
                }
            }
        }
    }

    // MARK: - Keychain Reconnect Sheet

    private var reconnectCredentialSheet: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("https://ai.am000.dpdns.org", text: $reconnectDomain)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled(true)
                        .keyboardType(.URL)
                        .font(.system(size: 14.5, design: .monospaced))

                    SecureField("ADMIN_KEY", text: $reconnectKey)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled(true)
                        .font(.system(size: 14.5, design: .monospaced))
                } header: {
                    Text("Cloudflare 私有边缘凭证")
                } footer: {
                    Text("提交后调用 POST /api/edge/auth 验证并加密写入 iOS Keychain。")
                }

                if let err = store.authError, !err.isEmpty {
                    Section {
                        Text(err)
                            .foregroundStyle(.red)
                            .font(.system(size: 13))
                    }
                }

                Section {
                    Button {
                        let dom = reconnectDomain
                        let key = reconnectKey
                        Task {
                            let ok = await store.connectWithDomain(dom, adminKey: key)
                            if ok {
                                reconnectKey = ""
                                showReconnectSheet = false
                            }
                        }
                    } label: {
                        HStack {
                            Spacer()
                            if store.isConnecting {
                                ProgressView()
                            } else {
                                Text("校验并保存")
                                    .fontWeight(.semibold)
                            }
                            Spacer()
                        }
                    }
                    .disabled(store.isConnecting || reconnectDomain.isEmpty || reconnectKey.isEmpty)
                }
            }
            .navigationTitle("更新边缘连接")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("取消") { showReconnectSheet = false }
                }
            }
        }
    }
}

/// Read-only audit list for the Automatic Counterfactual Socratic Gate.
struct RufaSocraticAuditListView: View {
    let items: [RufaSocraticAuditItem]

    var body: some View {
        Group {
            if items.isEmpty {
                ContentUnavailableView(
                    "暂无反事实审计记录",
                    systemImage: "checkmark.shield",
                    description: Text("当边缘脑执行全网只读探索或拦截越界外部动作时，将在此展示只读审计摘要。")
                )
            } else {
                List(items) { item in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 8) {
                            Text(item.isAllowed ? "ALLOW" : "BLOCK")
                                .font(.system(size: 11, weight: .bold, design: .monospaced))
                                .foregroundStyle(item.isAllowed ? RufaPalette.electricBlue : Color.red)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 3)
                                .background(
                                    Capsule()
                                        .fill(
                                            (item.isAllowed ? RufaPalette.electricBlue : Color.red)
                                                .opacity(0.14)
                                        )
                                )

                            Text("\(item.httpMethod ?? "GET") \(item.targetHost ?? "edge")")
                                .font(.system(size: 13, weight: .medium, design: .monospaced))
                                .lineLimit(1)
                                .truncationMode(.middle)

                            Spacer()
                        }

                        if let path = item.targetPath, !path.isEmpty {
                            Text(path)
                                .font(.system(size: 12, design: .monospaced))
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                        }

                        Text(item.summaryReason)
                            .font(.system(size: 12.5))
                            .foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 4)
                }
                .listStyle(.insetGrouped)
            }
        }
        .navigationTitle("苏格拉底门审计日志")
        .navigationBarTitleDisplayMode(.inline)
    }
}
