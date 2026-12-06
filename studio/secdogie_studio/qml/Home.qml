// SecDogie Studio — Native Qt Quick "Ocean Canvas + Liquid Glass" Workspace (zero WebEngine).
// Matches secdogie.com 1:1 across macOS (Metal), Windows (D3D11), and Linux (OpenGL/Vulkan),
// with an automatic crystal translucent software fallback for headless `--self-test`.
//
// Primary pages:
//   0 · 对话 / Stream  — Default landing view: whisper status strip (tap for details),
//                        Liquid Glass ALI Proactive Dialogue cards (2px breathing coral line
//                        + collapsible trace), asymmetric user glass capsule, floating pill
//                        composer + circular ↑ button, quiet zero-pixel Desktop Agent switch.
//   1 · 脉搏 / Pulse   — 24/7 Stream of Computation (TASK_POSITIVE / DMN / SYNTHETIC_SLEEP),
//                        super-additive multi-node topology canvas, First-Boot Genesis
//                        SDMEM001 v2 shard progress & SSD tier controls, tray preference.
//   2 · 设备 / Devices — Owned-device P2P WebRTC / LAN QR pairing & mineral glaze Wallet stack.
//   3 · 门 / Gate      — Socratic Gate trial debugger, tighten-only mesh rules, optional external key.
//   4 · 心 / Mind      — Shipped Gen-1 1,280-neuron spiking prefrontal cortex & growth lineage.
//
// Closing or minimizing hides the window to the OS status bar tray (or optional floating orb)
// without stopping the local node. Strictly passive focus handling.
import QtQuick
import QtQuick.Window
import QtQuick.Controls
import "."
import "aesper"

Window {
    id: home
    title: "SecDogie"
    width: 1180
    height: 780
    minimumWidth: 880
    minimumHeight: 600
    color: Soft.mistGround
    visible: P.homeOpen
    onClosing: (close) => {
        close.accepted = false
        if (P.trayMode) P.minimizeToTray()
        else P.closeHome()
    }
    onVisibilityChanged: (vis) => {
        if (vis === Window.Minimized && P.trayAvailable && P.trayMode && P.homeOpen) {
            P.minimizeToTray()
        }
    }

    property int page: 0
    property int walletPick: 0
    property bool _pendingDark: false
    property bool focusAvoidance: false
    property bool showAgentGuide: false
    property bool menuOpen: false
    property bool editingName: false
    property bool statusDetailOpen: false
    property bool portalPeek: false
    property var expandedTraces: ({})

    readonly property bool first: (P.onboarding || "") !== ""
    readonly property int waitingCount: P.homeCard ? 1 + P.waiting : 0
    readonly property var node: P.node || ({})
    readonly property var life: P.life || ({})
    readonly property var genesis: P.genesis || ({})
    readonly property var dev: P.devices || ({})
    readonly property var pair: dev.pair || ({})
    readonly property var join: dev.join || ({})
    readonly property var desk: P.desktopContext || ({})
    readonly property var deskGuide: P.desktopPrivilegeGuide || ({})
    readonly property string you: P.you || ""
    readonly property int onlinePeers: (dev.devices || []).filter(d => d.state === "online").length
    readonly property int totalNodesOnline: (node.state === "running" ? 1 : 0) + onlinePeers

    Binding { target: Theme; property: "dark"; value: P.theme === "dark" }
    Binding { target: Theme; property: "lang"; value: P.lang || "zh" }
    Component.onCompleted: { Theme.still = P.still }
    Component.onDestruction: {
        if (Theme.oceanHost === oceanHostItem) {
            Theme.oceanSource = null
            Theme.oceanHost = null
        }
    }

    onPageChanged: {
        menuOpen = false
        statusDetailOpen = false
        editingName = false
    }

    // Continuous calm oceanic time clock feeding GPU caustic & glass shimmer shaders
    NumberAnimation {
        target: Theme
        property: "oceanTime"
        from: 0.0
        to: 628.3185
        duration: 628318
        loops: Animation.Infinite
        running: !Theme.still && home.visible && oceanHostItem.gpuBackend
    }

    function t(zh, en) { return Theme.t(zh, en) }
    function shortDid(did) { return did && did.length > 24 ? did.slice(0, 14) + "…" + did.slice(-6) : (did || "") }
    function tail(did) { return did ? did.slice(-5) : "" }
    function two(n) { return n < 10 ? "0" + n : "" + n }
    function awakeLabel(s) {
        s = Math.max(0, Math.floor(s || 0))
        const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
        if (h > 0) return t("醒了 " + h + " 小时 " + (m > 0 ? m + " 分" : ""), "Awake " + h + "h" + (m > 0 ? " " + m + "m" : ""))
        if (m > 0) return t("醒了 " + m + " 分钟", "Awake " + m + "m")
        return t("刚刚苏醒", "Just woke")
    }
    function hm(s) {
        s = Math.max(0, Math.floor(s || 0))
        const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
        return h > 0 ? h + "h " + two(m) + "m" : m + "m"
    }
    function tierWords(d) {
        const tier = (d && d.tier) || "webrtc"
        if (tier === "lan") return t("LAN 直连", "LAN direct")
        if (tier === "relay") return t("E2EE 中继", "E2EE relay")
        return "WebRTC P2P"
    }
    function roleWords(d) {
        const role = (d && d.role) || (d && d.owner ? "hub" : "spoke")
        return role === "hub" ? t("主控 Hub", "Hub") : t("协同节点", "Spoke")
    }
    function stateShort(d) {
        if (!d) return ""
        const unacked = d.unacked || 0
        const q = unacked > 0 ? t(" · 待续传 " + unacked, " · " + unacked + " queued") : ""
        switch (d.state) {
        case "online": return t("在线 · ", "Online · ") + tierWords(d) + q
        case "connecting": return t("连接中…", "Connecting…") + q
        case "refused": return t("被拒绝", "Refused")
        default: return t("离线（独立演进）", "Offline (Last Record)") + q
        }
    }
    function toggleTrace(key) {
        const next = Object.assign({}, expandedTraces)
        next[key] = !next[key]
        expandedTraces = next
    }
    function sendDraft() {
        const txt = composerInput.text.trim()
        if (!txt) return
        P.say(txt)
        composerInput.text = ""
    }

    // ---- Mineral Wallet stack (preserved for Devices tab & compat tests) ----
    readonly property var walletCards: {
        const cards = [{
            what: "node", kind: "dots", title: "SecDogie", figure: hm(node.uptime || 0),
            number: tail(node.did), note: life.modeLabel || node.stateWords || "",
            live: node.state === "running",
            quarters: P.dayQuarters || [], now: P.quarterNow === undefined ? -1 : P.quarterNow
        }, {
            what: "waiting", kind: "glaze", glaze: "yanzhi", key: "waiting",
            title: t("待你确认", "Waiting on you"),
            figure: "" + waitingCount,
            note: waitingCount > 0 ? t("点开对话流处理", "Open Stream to review") : t("一切安静", "All clear"),
            stamped: waitingCount > 0
        }]
        const list = dev.devices || []
        for (let i = 0; i < list.length; i++) {
            const d = list[i]
            cards.push({
                what: "device", did: d.did, kind: "glaze", glaze: Theme.glazeFor(d.did), key: d.did, panel: true,
                title: d.name || t("未命名设备", "Unnamed device"),
                figure: d.state === "online" && d.rtt !== null && d.rtt !== undefined ? d.rtt + " ms" : "",
                note: stateShort(d), live: d.state === "online", number: tail(d.did), label: roleWords(d)
            })
        }
        cards.push({
            what: "add", kind: "add",
            title: t("添加一台自有设备", "Add an owned device"),
            note: t("扫码或粘贴邀请，端到端签名直连", "Scan QR or paste invite for DID-signed P2P")
        })
        return cards
    }
    readonly property var picked: walletCards[Math.max(0, Math.min(walletPick, walletCards.length - 1))] || ({})

    // ---- Combined dialogue stream items ----
    readonly property var streamItems: {
        const out = []
        const pevs = P.proactiveEvents || []
        for (let i = 0; i < pevs.length; i++) {
            const ev = pevs[i]
            if (!ev || !ev.utterance) continue
            out.push({
                key: "pe-" + i,
                who: "proactive",
                tone: ev.trigger === "risk_threshold" ? "warn" : "coral",
                text: ev.utterance,
                provenance: ev.provenance || ev.trigger || "life",
                trace: t("触发源：", "Trigger: ") + (ev.trigger || "dmn")
                       + (ev.surprise_score !== undefined ? " · surprise=" + Number(ev.surprise_score).toFixed(2) : "")
            })
        }
        const conv = P.conversation || []
        for (let j = 0; j < conv.length; j++) {
            const ln = conv[j]
            if (!ln || !ln.text) continue
            out.push({
                key: "cv-" + j,
                who: ln.who || "it",
                tone: ln.tone || "calm",
                text: ln.text,
                provenance: ln.provenance || "",
                trace: ln.who === "proactive"
                    ? t("来源：LifeDaemon 主动调度器", "Source: LifeDaemon proactive scheduler")
                    : (ln.who === "warn" ? t("外部模型异常已自动切回本地模式", "External advisor fallback to local mode") : "")
            })
        }
        return out
    }

    // ---- Continuous Full-Bleed Living Ocean Coral Canvas + Shared GPU Refraction FBO ----
    Item {
        id: oceanHostItem
        anchors.fill: parent
        readonly property bool gpuBackend: GraphicsInfo.api !== GraphicsInfo.Software
                                        && GraphicsInfo.api !== GraphicsInfo.Unknown
                                        && GraphicsInfo.api !== GraphicsInfo.Null
                                        && GraphicsInfo.api !== GraphicsInfo.OpenVG
        onGpuBackendChanged: {
            if (gpuBackend) Theme.oceanHost = oceanHostItem
            else if (Theme.oceanHost === oceanHostItem) Theme.oceanHost = null
        }

        MistBackdrop {
            id: oceanBackdrop
            anchors.fill: parent
            seed: 11
            soften: (home.first || home.portalPeek) ? 0.0 : 1.0
        }

        // Single shared offscreen FBO texture sampled by all LiquidGlass quads on GPU backends
        Loader {
            id: oceanSourceLoader
            anchors.fill: parent
            active: oceanHostItem.gpuBackend && home.visible && width > 2 && height > 2
            onItemChanged: {
                if (item) {
                    Theme.oceanHost = oceanHostItem
                    Theme.oceanSource = item
                } else if (Theme.oceanHost === oceanHostItem) {
                    Theme.oceanSource = null
                }
            }
            sourceComponent: ShaderEffectSource {
                anchors.fill: parent
                sourceItem: oceanBackdrop
                live: true
                hideSource: false
                smooth: true
                recursive: false
                samples: 0
            }
        }
    }

    // Subtle scroll-linked oceanic parallax for active Flickable page
    Binding {
        target: Theme
        property: "oceanScroll"
        value: home.page === 0 ? Math.min(1.0, streamFlick.contentY / 1200.0)
             : (home.page === 1 ? Math.min(1.0, pulsePage.contentY / 1200.0)
             : (home.page === 2 ? Math.min(1.0, devicesPage.contentY / 1200.0) : 0.0))
    }

    // ---- Abyssal / Sunlit Coral Portal Cover (First-run Onboarding + Portal Peek) ----
    Onboarding {
        objectName: "onboarding"
        anchors.fill: parent
        visible: home.first || home.portalPeek
        peekMode: !home.first && home.portalPeek
        z: 50
        onThemeRequested: (dark, x, y) => {
            if (flood.running) return
            home._pendingDark = dark
            flood.play(dark ? "#0C131C" : "#FAF7F2", x, y)
        }
        onDiveRequested: (targetPage) => {
            home.page = targetPage
            home.portalPeek = false
        }
    }

    // ---- Main Liquid Glass Ocean Workspace ----
    Item {
        id: workspaceRoot
        anchors.fill: parent
        visible: !home.first && !home.portalPeek

        // Click-outside catcher for floating More popover / status detail panel
        MouseArea {
            anchors.fill: parent
            visible: home.menuOpen || home.statusDetailOpen || home.editingName
            z: 28
            onClicked: {
                home.menuOpen = false
                home.statusDetailOpen = false
                home.editingName = false
            }
        }

        // ==== 3-Segment Floating Liquid Glass Top Bar (1:1 secdogie.com) ====
        Item {
            id: headerBar
            anchors.top: parent.top
            anchors.topMargin: 16
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(parent.width - 40, 820)
            height: 44
            z: 32

            // Segment 1 (Left): Pure-vector canonical Ocean Coral circular glass button -> Portal peek
            AbstractButton {
                id: brandBtn
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: 40; height: 40
                hoverEnabled: true
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                Accessible.name: home.t("返回珊瑚封面", "Return to coral portal")
                onClicked: {
                    home.menuOpen = false
                    home.statusDetailOpen = false
                    home.portalPeek = true
                }
                background: LiquidGlass {
                    anchors.fill: parent
                    variant: "pill"
                    radius: 20
                    shadowPad: 14
                    hovered: brandBtn.hovered
                    warmTint: brandBtn.hovered ? 0.30 : 0.0
                }
                contentItem: Item {
                    CoralMark {
                        anchors.centerIn: parent
                        width: 22; height: 22
                        thicknessScale: 1.25
                    }
                }
            }

            // Segment 2 (Center): Floating Liquid Glass tab capsule with sliding highlight pill
            Item {
                id: tabCapsule
                anchors.centerIn: parent
                height: 40
                width: tabRow.implicitWidth + 12

                LiquidGlass {
                    anchors.fill: parent
                    variant: "pill"
                    radius: 20
                    shadowPad: 16
                }

                // Sliding translucent active tab indicator pill
                Rectangle {
                    id: tabIndicator
                    readonly property Item activeItem: tabRepeater.itemAt(home.page)
                    x: 6 + (activeItem ? activeItem.x : 0)
                    anchors.verticalCenter: parent.verticalCenter
                    width: activeItem ? activeItem.width : 52
                    height: 30
                    radius: 15
                    color: Theme.dark ? Qt.rgba(0.68, 0.92, 0.96, 0.22)
                                      : Qt.rgba(1.00, 1.00, 1.00, 0.62)
                    border.width: 1
                    border.color: Theme.dark ? Qt.rgba(0.84, 0.98, 1.00, 0.38)
                                             : Qt.rgba(1.00, 1.00, 1.00, 0.92)
                    Behavior on x { NumberAnimation { duration: Theme.still ? 0 : 240; easing.type: Easing.OutCubic } }
                    Behavior on width { NumberAnimation { duration: Theme.still ? 0 : 240; easing.type: Easing.OutCubic } }
                }

                Row {
                    id: tabRow
                    anchors.centerIn: parent
                    spacing: 2
                    Repeater {
                        id: tabRepeater
                        model: [
                            { idx: 0, zh: "对话", en: "Stream" },
                            { idx: 1, zh: "脉搏", en: "Pulse" },
                            { idx: 2, zh: "设备", en: "Devices" },
                            { idx: 3, zh: "门",   en: "Gate" },
                            { idx: 4, zh: "心",   en: "Mind" }
                        ]
                        AbstractButton {
                            required property var modelData
                            readonly property bool active: home.page === modelData.idx
                            implicitHeight: 32
                            implicitWidth: Math.max(46, lbl.implicitWidth + 24)
                            hoverEnabled: true
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            onClicked: home.page = modelData.idx
                            background: Item {}
                            contentItem: Text {
                                id: lbl
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                text: home.t(modelData.zh, modelData.en)
                                color: active ? Theme.text : (parent.hovered ? Theme.text : Theme.soft)
                                font.family: Theme.sans
                                font.pixelSize: 13
                                font.weight: active ? Font.DemiBold : Font.Normal
                            }
                        }
                    }
                }
            }

            // Segment 3 (Right): Strictly 2 circular Liquid Glass buttons (Wave theme + ··· popover)
            Row {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8

                ThemeSwitch {
                    id: themeSwitch
                    objectName: "themeSwitch"
                    anchors.verticalCenter: parent.verticalCenter
                    dark: Theme.dark
                    glassChrome: true
                    onChosen: (dark, x, y) => {
                        if (flood.running) return
                        home._pendingDark = dark
                        flood.play(dark ? "#0C131C" : "#FAF7F2", x, y)
                    }
                }

                AbstractButton {
                    id: moreMenuBtn
                    width: 40; height: 40
                    anchors.verticalCenter: parent.verticalCenter
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    Accessible.name: home.t("节点与更多设置", "Node & preferences")
                    onClicked: {
                        home.statusDetailOpen = false
                        home.menuOpen = !home.menuOpen
                        if (!home.menuOpen) home.editingName = false
                    }
                    background: LiquidGlass {
                        anchors.fill: parent
                        variant: "pill"
                        radius: 20
                        shadowPad: 14
                        hovered: moreMenuBtn.hovered || home.menuOpen
                    }
                    contentItem: Item {
                        Row {
                            anchors.centerIn: parent
                            spacing: 3.5
                            Repeater {
                                model: 3
                                Rectangle {
                                    width: 3.4; height: 3.4; radius: 1.7
                                    color: (moreMenuBtn.hovered || home.menuOpen) ? Theme.text : Theme.soft
                                }
                            }
                        }
                    }
                }
            }
        }

        // ==== Floating Liquid Glass More / Node Preferences Popover ====
        Item {
            id: morePopover
            visible: home.menuOpen
            anchors.top: headerBar.bottom
            anchors.topMargin: 10
            anchors.right: headerBar.right
            width: 280
            height: popCol.implicitHeight + 28
            z: 36

            LiquidGlass {
                anchors.fill: parent
                variant: "strong"
                radius: 22
                shadowPad: 26
            }

            Column {
                id: popCol
                x: 14; y: 14
                width: parent.width - 28
                spacing: 6

                // Profile / clickable username chip (preserved objectName: "userNameChip")
                AbstractButton {
                    id: userChip
                    objectName: "userNameChip"
                    width: parent.width
                    implicitHeight: 42
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    Accessible.name: home.t("修改用户名称", "Edit username")
                    onClicked: {
                        nameEditInput.text = home.you
                        home.editingName = !home.editingName
                    }
                    background: Rectangle {
                        radius: 14
                        color: userChip.hovered || home.editingName ? Theme.wash : "transparent"
                    }
                    contentItem: Row {
                        anchors.fill: parent
                        anchors.leftMargin: 10; anchors.rightMargin: 10
                        spacing: 10
                        Rectangle {
                            width: 26; height: 26; radius: 13
                            anchors.verticalCenter: parent.verticalCenter
                            color: Theme.coralSoft
                            border.color: Theme.coralBorder; border.width: 1
                            CoralMark {
                                anchors.centerIn: parent
                                width: 15; height: 15
                                thicknessScale: 1.3
                            }
                        }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - 54
                            spacing: 1
                            Text {
                                width: parent.width
                                elide: Text.ElideRight
                                text: home.you ? home.you : home.t("设置用户名称", "Set username")
                                color: Theme.text
                                font.pixelSize: 13; font.weight: Font.Medium
                            }
                            Text {
                                text: home.shortDid(home.node.did || "") || home.t("本机 Ed25519 身份", "Local Ed25519 identity")
                                color: Theme.faint
                                font.family: Theme.mono; font.pixelSize: 10
                                elide: Text.ElideRight; width: parent.width
                            }
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: home.editingName ? "⌄" : "›"
                            color: Theme.faint; font.pixelSize: 15
                        }
                    }
                }

                // Inline username editor (slides open cleanly inside popover)
                Row {
                    visible: home.editingName
                    width: parent.width - 12
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 8
                    TextField {
                        id: nameEditInput
                        width: parent.width - saveNameBtn.width - 8
                        height: 32
                        placeholderText: home.t("输入你的称呼", "Your name")
                        placeholderTextColor: Theme.faint
                        color: Theme.text
                        font.pixelSize: 12
                        onAccepted: {
                            P.setUserName(nameEditInput.text)
                            home.editingName = false
                        }
                        background: Rectangle {
                            color: "transparent"
                            Rectangle {
                                anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                                height: 1; color: nameEditInput.activeFocus ? Theme.coral : Theme.hairline
                            }
                        }
                    }
                    AbstractButton {
                        id: saveNameBtn
                        width: 52; height: 28
                        anchors.verticalCenter: parent.verticalCenter
                        hoverEnabled: true
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        onClicked: {
                            P.setUserName(nameEditInput.text)
                            home.editingName = false
                        }
                        background: Rectangle { radius: 14; color: Theme.coral }
                        contentItem: Text {
                            text: home.t("保存", "Save")
                            color: "#FFFDF9"; font.pixelSize: 11; font.weight: Font.Medium
                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                        }
                    }
                }

                Rectangle { width: parent.width; height: 1; color: Theme.hairline }

                // Language selector row
                Item {
                    width: parent.width; height: 34
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: home.t("界面语言", "Language")
                        color: Theme.soft; font.pixelSize: 13
                    }
                    Row {
                        anchors.right: parent.right; anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 4
                        Repeater {
                            model: [{ id: "zh", label: "中文" }, { id: "en", label: "EN" }]
                            AbstractButton {
                                required property var modelData
                                readonly property bool sel: (Theme.lang === "en" ? "en" : "zh") === modelData.id
                                implicitWidth: 42; implicitHeight: 24
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                onClicked: P.setLanguage(modelData.id)
                                background: Rectangle {
                                    radius: 12
                                    color: sel ? Theme.coralSoft : "transparent"
                                    border.color: sel ? Theme.coralBorder : "transparent"
                                }
                                contentItem: Text {
                                    text: modelData.label
                                    color: sel ? Theme.coral : Theme.faint
                                    font.pixelSize: 11; font.weight: sel ? Font.DemiBold : Font.Normal
                                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                }
                            }
                        }
                    }
                }

                // Speak mode toggle (Can speak / Quiet)
                AbstractButton {
                    id: quietMenuBtn
                    width: parent.width; implicitHeight: 34
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: home.focusAvoidance = !home.focusAvoidance
                    background: Rectangle { radius: 12; color: quietMenuBtn.hovered ? Theme.wash : "transparent" }
                    contentItem: Item {
                        anchors.fill: parent
                        Text {
                            anchors.left: parent.left; anchors.leftMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            text: home.t("主动开口策略", "Proactive voice")
                            color: Theme.soft; font.pixelSize: 13
                        }
                        Text {
                            anchors.right: parent.right; anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            text: home.focusAvoidance ? home.t("免打扰", "Quiet") : home.t("可开口", "Can speak")
                            color: home.focusAvoidance ? Theme.amber : Theme.celadon
                            font.pixelSize: 12; font.weight: Font.Medium
                        }
                    }
                }

                // API Key / Socratic Gate shortcut
                AbstractButton {
                    id: apiKeyMenuBtn
                    width: parent.width; implicitHeight: 34
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: { home.menuOpen = false; home.page = 3 }
                    Accessible.name: home.t("API 密钥与门控设置", "API key and gate settings")
                    background: Rectangle { radius: 12; color: apiKeyMenuBtn.hovered ? Theme.wash : "transparent" }
                    contentItem: Row {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                        spacing: 9
                        Icon { anchors.verticalCenter: parent.verticalCenter; name: "key"; size: 14; stroke: 1.5; color: Theme.soft }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: home.t("API 密钥与门控", "API Key & Gate")
                            color: Theme.soft; font.pixelSize: 13
                        }
                    }
                }

                // Genesis shards quick link
                AbstractButton {
                    id: genesisMenuBtn
                    width: parent.width; implicitHeight: 34
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: { home.menuOpen = false; home.page = 1 }
                    background: Rectangle { radius: 12; color: genesisMenuBtn.hovered ? Theme.wash : "transparent" }
                    contentItem: Item {
                        anchors.fill: parent
                        Row {
                            anchors.left: parent.left; anchors.leftMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 9
                            Icon { anchors.verticalCenter: parent.verticalCenter; name: "spark"; size: 14; stroke: 1.5; color: Theme.celadon }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: "Genesis"
                                color: Theme.soft; font.pixelSize: 13
                            }
                        }
                        Text {
                            anchors.right: parent.right; anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            font.family: Theme.mono; font.pixelSize: 11; color: Theme.faint
                            text: (home.genesis.shards || 0) > 0
                                ? (home.genesis.totalMb + " MB")
                                : (home.genesis.tier === "off" ? "off" : "16K")
                        }
                    }
                }

                // Minimize to status bar tray (preserved objectName: "trayMinBtn")
                AbstractButton {
                    id: trayMinBtn
                    objectName: "trayMinBtn"
                    width: parent.width; implicitHeight: 34
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: { home.menuOpen = false; P.minimizeToTray() }
                    Accessible.name: home.t("最小化到状态栏", "Minimize to status bar")
                    background: Rectangle { radius: 12; color: trayMinBtn.hovered ? Theme.wash : "transparent" }
                    contentItem: Row {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                        spacing: 9
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            name: "tray"; size: 14; stroke: 1.5
                            color: trayMinBtn.hovered ? Theme.coral : Theme.soft
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: home.t("收起到状态栏常驻", "Minimize to status bar")
                            color: trayMinBtn.hovered ? Theme.coral : Theme.soft
                            font.pixelSize: 13
                        }
                    }
                }

                Rectangle { width: parent.width; height: 1; color: Theme.hairline }

                // Return to Coral Portal cover
                AbstractButton {
                    id: portalMenuBtn
                    width: parent.width; implicitHeight: 32
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: { home.menuOpen = false; home.portalPeek = true }
                    background: Rectangle { radius: 12; color: portalMenuBtn.hovered ? Theme.wash : "transparent" }
                    contentItem: Row {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                        spacing: 9
                        CoralMark { anchors.verticalCenter: parent.verticalCenter; width: 14; height: 14; thicknessScale: 1.3 }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: home.t("返回珊瑚门户封面", "View coral portal cover")
                            color: Theme.faint; font.pixelSize: 12
                        }
                    }
                }
            }
        }

        // ==== Page Stack (floats seamlessly over continuous living ocean canvas) ====
        Item {
            anchors.top: headerBar.bottom
            anchors.topMargin: 8
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom

            // ----------------------------------------------------------------
            // PAGE 0: 对话流 / Proactive Dialogue Stream (DEFAULT)
            // ----------------------------------------------------------------
            Item {
                id: streamPage
                objectName: "streamPage"
                anchors.fill: parent
                visible: home.page === 0
                opacity: visible ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.still ? 0 : 180 } }

                // Ultra-light centered whisper status line (tap to toggle Liquid Glass node detail)
                AbstractButton {
                    id: statusWhisper
                    anchors.top: parent.top
                    anchors.topMargin: 12
                    anchors.horizontalCenter: parent.horizontalCenter
                    implicitHeight: 28
                    implicitWidth: whisperRow.implicitWidth + 20
                    hoverEnabled: true
                    z: 30
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: {
                        home.menuOpen = false
                        home.statusDetailOpen = !home.statusDetailOpen
                    }
                    background: Rectangle {
                        radius: 14
                        color: statusWhisper.hovered || home.statusDetailOpen
                               ? (Theme.dark ? Qt.rgba(0.03, 0.14, 0.20, 0.44) : Qt.rgba(1, 1, 1, 0.42))
                               : "transparent"
                    }
                    contentItem: Row {
                        id: whisperRow
                        anchors.centerIn: parent
                        spacing: 7

                        Rectangle {
                            width: 14; height: 14; radius: 7
                            anchors.verticalCenter: parent.verticalCenter
                            color: home.node.state === "running"
                                   ? Qt.rgba(0.427, 0.702, 0.737, 0.28)
                                   : Qt.rgba(0.875, 0.627, 0.333, 0.28)
                            border.width: 1
                            border.color: home.node.state === "running"
                                          ? Qt.rgba(0.427, 0.702, 0.737, 0.55)
                                          : Qt.rgba(0.875, 0.627, 0.333, 0.55)
                            Rectangle {
                                id: liveDot
                                width: 5.5; height: 5.5; radius: 2.75
                                anchors.centerIn: parent
                                color: home.node.state === "running" ? Theme.celadon : Theme.amber
                                SequentialAnimation on opacity {
                                    running: !Theme.still && home.page === 0 && home.node.state === "running"
                                    loops: Animation.Infinite
                                    NumberAnimation { from: 0.45; to: 1.0; duration: 1800; easing.type: Easing.InOutSine }
                                    NumberAnimation { from: 1.0; to: 0.45; duration: 1800; easing.type: Easing.InOutSine }
                                }
                            }
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: (home.node.state === "running"
                                   ? home.t("本机在线", "Local online")
                                   : home.t("独立运行", "Standalone"))
                                  + " · " + home.awakeLabel(home.node.uptime || 0)
                                  + " · " + home.t(home.totalNodesOnline + " 节点", home.totalNodesOnline + " node" + (home.totalNodesOnline === 1 ? "" : "s"))
                            color: Theme.dark ? Qt.rgba(0.92, 0.97, 0.99, 0.86) : Qt.rgba(0.05, 0.16, 0.20, 0.86)
                            font.pixelSize: 12
                            font.weight: Font.Medium
                        }
                    }
                }

                // Collapsible Liquid Glass node detail sheet (only revealed when tapping whisper line)
                Item {
                    visible: home.statusDetailOpen
                    anchors.top: statusWhisper.bottom
                    anchors.topMargin: 8
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width - 48, 460)
                    height: detailCol.implicitHeight + 28
                    z: 34

                    LiquidGlass {
                        anchors.fill: parent
                        variant: "strong"
                        radius: 20
                        shadowPad: 22
                    }

                    Column {
                        id: detailCol
                        x: 20; y: 14
                        width: parent.width - 40
                        spacing: 8
                        Row {
                            width: parent.width; spacing: 8
                            Text {
                                text: home.t("节点状态 · ", "Node · ") + (home.life.modeLabel || "DMN")
                                color: Theme.text; font.pixelSize: 13; font.weight: Font.Medium
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: home.shortDid(home.node.did || "")
                                color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11
                            }
                        }
                        Row {
                            spacing: 10
                            AbstractButton {
                                implicitHeight: 26; implicitWidth: gCapLbl.implicitWidth + 18
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                onClicked: { home.statusDetailOpen = false; home.page = 1 }
                                background: Rectangle {
                                    radius: 13; color: Theme.wash
                                    border.color: Theme.hairline; border.width: 1
                                }
                                contentItem: Text {
                                    id: gCapLbl
                                    anchors.centerIn: parent
                                    color: Theme.soft; font.family: Theme.mono; font.pixelSize: 11
                                    text: (home.genesis.shards || 0) > 0
                                        ? ("Genesis · " + home.genesis.totalMb + " MB / " + (home.genesis.targetGb || 4) + " GB")
                                        : (home.genesis.tier === "off" ? "Genesis · off" : "Genesis · 16K")
                                }
                            }
                            AbstractButton {
                                implicitHeight: 26; implicitWidth: spkLbl.implicitWidth + 18
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                onClicked: home.focusAvoidance = !home.focusAvoidance
                                background: Rectangle {
                                    radius: 13
                                    color: home.focusAvoidance ? Theme.amberSoft : Theme.celadonSoft
                                    border.color: home.focusAvoidance ? Theme.amber : Theme.celadon
                                }
                                contentItem: Text {
                                    id: spkLbl
                                    anchors.centerIn: parent
                                    color: home.focusAvoidance ? Theme.amber : Theme.celadon
                                    font.pixelSize: 11; font.weight: Font.Medium
                                    text: home.focusAvoidance ? home.t("免打扰", "Quiet") : home.t("可主动开口", "Can speak")
                                }
                            }
                            AbstractButton {
                                implicitHeight: 26; implicitWidth: pairLbl.implicitWidth + 18
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                onClicked: { home.statusDetailOpen = false; home.page = 2 }
                                background: Rectangle { radius: 13; color: Theme.wash; border.color: Theme.hairline }
                                contentItem: Text {
                                    id: pairLbl
                                    anchors.centerIn: parent
                                    color: Theme.soft; font.pixelSize: 11
                                    text: home.t("设备配对 ›", "Pair device ›")
                                }
                            }
                        }
                    }
                }

                // External model error banner (honest fallback warning, preserved objectName)
                Item {
                    id: thinkerBanner
                    objectName: "thinkerErrorBanner"
                    visible: (P.thinkerError || "") !== ""
                    anchors.top: statusWhisper.bottom
                    anchors.topMargin: visible ? 10 : 0
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width - 48, 740)
                    height: visible ? errText.implicitHeight + 22 : 0

                    LiquidGlass {
                        anchors.fill: parent
                        variant: "card"
                        radius: 16
                        warmTint: 0.72
                        accentLine: true
                        accentColor: Theme.amber
                        shadowPad: 14
                    }
                    Text {
                        id: errText
                        anchors.fill: parent
                        anchors.leftMargin: 18; anchors.rightMargin: 14
                        anchors.topMargin: 11; anchors.bottomMargin: 11
                        wrapMode: Text.Wrap
                        text: P.thinkerError || ""
                        color: Theme.text
                        font.pixelSize: 13
                    }
                }

                // Scrollable Liquid Glass Dialogue Stream
                Flickable {
                    id: streamFlick
                    anchors.top: thinkerBanner.bottom
                    anchors.topMargin: 14
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: composerDock.top
                    anchors.bottomMargin: 10
                    clip: true
                    contentWidth: width
                    contentHeight: streamCol.implicitHeight + 52
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    onContentHeightChanged: {
                        if (contentHeight > height) {
                            contentY = Math.max(0, contentHeight - height)
                        }
                    }

                    Column {
                        id: streamCol
                        width: Math.min(parent.width - 56, 740)
                        anchors.horizontalCenter: parent.horizontalCenter
                        topPadding: 14
                        spacing: 18

                        // Waiting MomentCard (question / Gate 2 signature / memory confirmation)
                        Item {
                            visible: !home.first && !!P.homeCard && (P.homeCard.kind || "") !== "welcome"
                            width: parent.width
                            implicitHeight: visible ? waitingCard.implicitHeight + (P.waiting > 0 ? 64 : 42) : 0

                            LiquidGlass {
                                anchors.fill: parent
                                variant: "card"
                                radius: 22
                                warmTint: 0.42
                                accentLine: true
                                accentColor: Theme.coral
                                scrollTick: streamFlick.contentY
                            }

                            MomentCard {
                                id: waitingCard
                                x: 24; y: 20
                                width: parent.width - 48
                                c: home.first ? null : P.homeCard
                            }
                            Text {
                                visible: P.waiting > 0
                                x: 24; anchors.bottom: parent.bottom; anchors.bottomMargin: 16
                                text: home.t("处理完这件，还有 " + P.waiting + " 件在等你。", P.waiting + " more waiting after this.")
                                color: Theme.faint; font.pixelSize: Theme.meta
                            }
                        }

                        // Calm frameless empty state floating directly over the coral cavern aperture
                        Column {
                            visible: home.streamItems.length === 0
                            width: parent.width
                            topPadding: Math.max(48, (streamFlick.height - 240) * 0.34)
                            spacing: 14

                            CoralMark {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: 76; height: 76
                                halo: true
                                sheen: true
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: Math.min(parent.width, 520)
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.Wrap
                                text: home.you
                                    ? home.t(home.you + "，一切平稳。", "Quiet tide, " + home.you + ".")
                                    : home.t("潮汐平稳，本地在线。", "Calm tide, online locally.")
                                color: Theme.text
                                font.family: Theme.serif
                                font.pixelSize: 29
                                style: Text.Normal
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: Math.min(parent.width, 460)
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.Wrap
                                text: home.t(
                                    "直接问问题、交代任务，或安静放着让我在后台整理记忆。",
                                    "Ask a question, assign a task, or leave me running quietly in the status bar."
                                )
                                color: Theme.soft
                                font.pixelSize: 13
                                lineHeight: 1.6
                            }
                        }

                        // Live transcript & proactive Liquid Glass utterance cards
                        Repeater {
                            model: home.streamItems
                            Item {
                                required property var modelData
                                readonly property bool isYou: modelData.who === "you"
                                readonly property bool isProactive: modelData.who === "proactive"
                                readonly property bool isWarn: modelData.who === "warn"
                                readonly property bool hasTrace: (modelData.trace || "") !== ""
                                readonly property bool traceOpen: !!home.expandedTraces[modelData.key]
                                width: streamCol.width
                                implicitHeight: bubble.implicitHeight

                                Item {
                                    id: bubble
                                    width: isYou
                                        ? Math.min(parent.width * 0.72, Math.max(76, msgText.implicitWidth + 44))
                                        : parent.width
                                    anchors.right: isYou ? parent.right : undefined
                                    anchors.left: isYou ? undefined : parent.left
                                    implicitHeight: msgCol.implicitHeight + (isYou ? 24 : 38)
                                    height: implicitHeight

                                    LiquidGlass {
                                        anchors.fill: parent
                                        variant: isYou ? "user" : "card"
                                        radius: 22
                                        bottomRightRadius: isYou ? 8 : 22
                                        warmTint: isWarn ? 0.72 : 0.0
                                        accentLine: !isYou
                                        accentColor: isWarn ? Theme.amber : (isProactive ? Theme.celadon : Theme.coral)
                                        scrollTick: streamFlick.contentY
                                    }

                                    Column {
                                        id: msgCol
                                        x: isYou ? 22 : 26
                                        y: isYou ? 12 : 19
                                        width: parent.width - (isYou ? 44 : 52)
                                        spacing: isYou ? 4 : 10

                                        // Minimal dot + provenance header matching desktop_dark_docs_v3.png
                                        Row {
                                            visible: !isYou
                                            spacing: 7
                                            Rectangle {
                                                width: 6.5; height: 6.5; radius: 3.25
                                                anchors.verticalCenter: parent.verticalCenter
                                                color: isWarn ? Theme.amber : (isProactive ? Theme.celadon : Theme.coral)
                                            }
                                            Text {
                                                text: isWarn
                                                    ? home.t("提示", "Notice")
                                                    : (isProactive
                                                       ? (modelData.provenance || home.t("主动整理", "Proactive note"))
                                                       : "SecDogie")
                                                color: Theme.soft
                                                font.pixelSize: 12
                                                font.weight: Font.Medium
                                            }
                                        }

                                        Text {
                                            id: msgText
                                            width: isYou ? Math.min(streamCol.width * 0.72 - 44, implicitWidth) : parent.width
                                            horizontalAlignment: Text.AlignLeft
                                            wrapMode: Text.Wrap
                                            textFormat: Text.PlainText
                                            text: modelData.text || ""
                                            color: Theme.text
                                            font.family: Theme.sans
                                            font.pixelSize: isYou ? 14 : 15
                                            lineHeight: isYou ? 1.48 : 1.68
                                        }

                                        // Subtle glass footer: 查看脉络
                                        Column {
                                            visible: !isYou && hasTrace
                                            width: parent.width
                                            spacing: 6
                                            topPadding: 2

                                            Row {
                                                spacing: 8
                                                Text {
                                                    text: traceOpen ? home.t("收起脉络", "Hide trace") : home.t("查看脉络", "View trace")
                                                    color: Theme.faint
                                                    font.pixelSize: 12
                                                    MouseArea {
                                                        anchors.fill: parent
                                                        cursorShape: Qt.PointingHandCursor
                                                        onClicked: home.toggleTrace(modelData.key)
                                                    }
                                                }
                                            }
                                            Text {
                                                visible: traceOpen
                                                width: parent.width
                                                wrapMode: Text.Wrap
                                                text: modelData.trace || ""
                                                color: Theme.soft
                                                font.family: Theme.mono
                                                font.pixelSize: 11
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // ==== Bottom Floating Liquid Glass Composer Pill + Circular ↑ Button ====
                Item {
                    id: composerDock
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 16
                    height: dockCol.implicitHeight

                    Column {
                        id: dockCol
                        width: Math.min(parent.width - 56, 740)
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 7

                        Row {
                            width: parent.width
                            spacing: 10

                            // Standalone floating Liquid Glass input capsule
                            Item {
                                width: parent.width - 58
                                height: 48

                                LiquidGlass {
                                    anchors.fill: parent
                                    variant: "pill"
                                    radius: 24
                                    shadowPad: 16
                                    focusedRim: composerInput.activeFocus
                                    focusColor: Theme.coral
                                }

                                TextField {
                                    id: composerInput
                                    anchors.left: parent.left; anchors.leftMargin: 22
                                    anchors.right: parent.right; anchors.rightMargin: 18
                                    anchors.verticalCenter: parent.verticalCenter
                                    placeholderText: home.t("写点什么…", "Write something…")
                                    placeholderTextColor: Theme.faint
                                    color: Theme.text
                                    font.family: Theme.sans
                                    font.pixelSize: 14
                                    background: Item {}
                                    onAccepted: home.sendDraft()
                                }
                            }

                            // Separate circular Liquid Glass ↑ send button (matching secdogie.com 1:1)
                            AbstractButton {
                                id: sendBtn
                                width: 48; height: 48
                                enabled: composerInput.text.trim().length > 0
                                hoverEnabled: true
                                HoverHandler { cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
                                onClicked: home.sendDraft()
                                Accessible.name: home.t("发送", "Send")
                                scale: pressed ? 0.94 : (hovered && enabled ? 1.05 : 1.0)
                                Behavior on scale { NumberAnimation { duration: Theme.still ? 0 : 140; easing.type: Easing.OutCubic } }

                                background: LiquidGlass {
                                    anchors.fill: parent
                                    variant: "pill"
                                    radius: 24
                                    shadowPad: 16
                                    hovered: sendBtn.hovered && sendBtn.enabled
                                    warmTint: sendBtn.enabled ? (sendBtn.hovered ? 0.65 : 0.35) : 0.0
                                }
                                contentItem: Text {
                                    text: "↑"
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                    color: Theme.coral
                                    opacity: sendBtn.enabled ? 1.0 : 0.72
                                    font.pixelSize: 18; font.weight: Font.DemiBold
                                }
                            }
                        }

                        // Whisper-quiet Read-only Atlas Desktop Agent bar (preserved objectName & bridge hooks)
                        Rectangle {
                            id: desktopAgentBar
                            objectName: "desktopAgentBar"
                            width: parent.width
                            implicitHeight: agentBarCol.implicitHeight + (P.desktopAgent ? 10 : 2)
                            radius: 12
                            color: P.desktopAgent
                                   ? (Theme.dark ? Qt.rgba(0.06, 0.24, 0.28, 0.56) : Qt.rgba(0.86, 0.96, 0.95, 0.66))
                                   : "transparent"
                            border.color: P.desktopAgent ? Theme.celadon : "transparent"
                            border.width: P.desktopAgent ? 1 : 0

                            Column {
                                id: agentBarCol
                                x: 14; y: P.desktopAgent ? 5 : 1
                                width: parent.width - 28
                                spacing: 4

                                Row {
                                    anchors.horizontalCenter: P.desktopAgent ? undefined : parent.horizontalCenter
                                    width: P.desktopAgent ? parent.width : implicitWidth
                                    spacing: 10
                                    AbstractButton {
                                        id: desktopAgentToggle
                                        objectName: "desktopAgentToggle"
                                        implicitHeight: 19
                                        implicitWidth: agLbl.implicitWidth + 6
                                        hoverEnabled: true
                                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                                        onClicked: P.setDesktopAgent(!P.desktopAgent)
                                        background: Item {}
                                        contentItem: Text {
                                            id: agLbl
                                            horizontalAlignment: Text.AlignLeft
                                            verticalAlignment: Text.AlignVCenter
                                            font.pixelSize: 11
                                            color: P.desktopAgent ? Theme.celadon : (parent.hovered ? Theme.text : Theme.soft)
                                            opacity: P.desktopAgent ? 1.0 : 0.72
                                            text: P.desktopAgent
                                                ? home.t("● 零像素桌面感知已开启", "● Zero-pixel A11y on")
                                                : home.t("○ 零像素桌面感知（未开启）", "○ Zero-pixel A11y (off)")
                                        }
                                    }
                                    Text {
                                        visible: P.desktopAgent
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Math.max(0, parent.width - desktopAgentToggle.width - guideBtn.width - 24)
                                        elide: Text.ElideRight
                                        text: home.desk.statusLine || ""
                                        color: Theme.soft
                                        font.pixelSize: 11
                                    }
                                    Text {
                                        id: guideBtn
                                        visible: P.desktopAgent
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: home.showAgentGuide ? home.t("收起边界", "Hide") : home.t("权限边界", "Boundary")
                                        color: Theme.celadon
                                        font.pixelSize: 11
                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: home.showAgentGuide = !home.showAgentGuide
                                        }
                                    }
                                }
                                Text {
                                    visible: P.desktopAgent && home.showAgentGuide
                                    width: parent.width
                                    wrapMode: Text.Wrap
                                    color: Theme.faint
                                    font.pixelSize: 11
                                    text: (P.desktopPrivilegeGuide && P.desktopPrivilegeGuide.refusedBoundary) ? P.desktopPrivilegeGuide.refusedBoundary : ""
                                }
                            }
                        }
                    }
                }
            }

            // ----------------------------------------------------------------
            // PAGE 1: 脉搏 / Pulse + Multi-Node Topology + First-Boot Genesis
            // ----------------------------------------------------------------
            Flickable {
                id: pulsePage
                objectName: "pulsePage"
                anchors.fill: parent
                visible: home.page === 1
                clip: true
                contentWidth: width
                contentHeight: pulseCol.implicitHeight + 68
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                Column {
                    id: pulseCol
                    width: Math.min(parent.width - 56, 840)
                    anchors.horizontalCenter: parent.horizontalCenter
                    topPadding: 20
                    spacing: 20

                    // 1. Live Stream-of-Computation Liquid Glass Card
                    Item {
                        width: parent.width
                        implicitHeight: modeCol.implicitHeight + 44
                        height: implicitHeight

                        LiquidGlass {
                            anchors.fill: parent
                            variant: "card"
                            radius: 24
                            scrollTick: pulsePage.contentY
                        }

                        Column {
                            id: modeCol
                            x: 26; y: 22
                            width: parent.width - 52
                            spacing: 14

                            Row {
                                width: parent.width
                                spacing: 10
                                Text {
                                    text: home.t("24/7 连续计算流", "24/7 Stream of Computation")
                                    color: Theme.text
                                    font.family: Theme.serif
                                    font.pixelSize: 21
                                    font.weight: Font.Medium
                                }
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    height: 24; radius: 12
                                    width: mPill.implicitWidth + 18
                                    color: Theme.celadonSoft
                                    border.color: Theme.celadon; border.width: 1
                                    Text {
                                        id: mPill
                                        anchors.centerIn: parent
                                        text: home.life.modeLabel || home.t("后台自省", "DMN")
                                        color: Theme.celadon; font.pixelSize: 12; font.weight: Font.Medium
                                    }
                                }
                            }

                            Row {
                                width: parent.width
                                spacing: 12
                                Repeater {
                                    model: [
                                        { k: home.t("运行时长", "Uptime"), v: home.hm(home.node.uptime || 0) },
                                        { k: home.t("微周期", "Cycles"), v: "" + (home.life.cycle || 0) },
                                        { k: home.t("30B 记忆锚点", "30B Anchors"), v: "" + (home.life.anchors || 0) },
                                        { k: home.t("编码阶段", "Encoding"), v: home.genesis.corticalTrained ? "CORTICAL" : "BOOTSTRAP" }
                                    ]
                                    Rectangle {
                                        required property var modelData
                                        width: (parent.width - 36) / 4
                                        height: 66; radius: 15
                                        color: Theme.glassWell
                                        border.width: 1
                                        border.color: Theme.hairline
                                        Column {
                                            anchors.verticalCenter: parent.verticalCenter
                                            x: 14; spacing: 4
                                            Text { text: modelData.k; color: Theme.faint; font.pixelSize: 11 }
                                            Text { text: modelData.v; color: Theme.text; font.pixelSize: 15; font.weight: Font.DemiBold }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 2. Super-Additive Multi-Node Topology Canvas
                    Item {
                        width: parent.width
                        height: 244

                        LiquidGlass {
                            anchors.fill: parent
                            variant: "card"
                            radius: 24
                            scrollTick: pulsePage.contentY
                        }

                        Text {
                            x: 26; y: 20
                            text: home.t("多设备叠加拓扑", "Super-Additive Node Topology")
                            color: Theme.text
                            font.family: Theme.serif
                            font.pixelSize: 20
                            font.weight: Font.Medium
                        }
                        Text {
                            anchors.right: parent.right; anchors.rightMargin: 26; y: 25
                            text: home.t(
                                "接入节点非线性叠加推理深度与记忆 · 离线基于 Last Record 独立演进",
                                "Each owned node compounds depth & memory · offline peers evolve independently"
                            )
                            color: Theme.faint; font.pixelSize: 11
                        }

                        Canvas {
                            id: topoCanvas
                            anchors.fill: parent
                            anchors.topMargin: 54
                            anchors.bottomMargin: 16
                            anchors.leftMargin: 24
                            anchors.rightMargin: 24
                            property real pulseT: 0
                            readonly property var peers: home.dev.devices || []
                            onPulseTChanged: if (visible) requestPaint()
                            onPeersChanged: if (visible) requestPaint()
                            onVisibleChanged: if (visible) requestPaint()
                            NumberAnimation on pulseT {
                                running: !Theme.still && home.page === 1
                                loops: Animation.Infinite
                                from: 0; to: Math.PI * 2; duration: 4800
                            }
                            onPaint: {
                                const ctx = getContext("2d")
                                ctx.reset()
                                const W = width, H = height
                                if (W <= 0 || H <= 0) return
                                const nodes = [{
                                    label: home.t("本机 Hub", "Local Hub"),
                                    sub: "16K · " + (home.life.modeLabel || "DMN"),
                                    online: home.node.state === "running",
                                    hub: true
                                }]
                                const list = peers
                                for (let i = 0; i < Math.min(list.length, 4); i++) {
                                    nodes.push({
                                        label: list[i].name || ("Node " + (i + 2)),
                                        sub: list[i].state === "online" ? home.tierWords(list[i]) : "Last Record",
                                        online: list[i].state === "online",
                                        hub: false
                                    })
                                }
                                const n = nodes.length
                                const cy = H * 0.48
                                const pts = []
                                for (let i = 0; i < n; i++) {
                                    const x = n === 1 ? W * 0.5 : W * (0.14 + 0.72 * (i / (n - 1)))
                                    const y = cy + (i % 2 === 0 ? -6 : 10)
                                    pts.push({ x: x, y: y, d: nodes[i] })
                                }
                                for (let i = 1; i < pts.length; i++) {
                                    const a = pts[0], b = pts[i]
                                    ctx.beginPath()
                                    ctx.moveTo(a.x, a.y)
                                    ctx.quadraticCurveTo((a.x + b.x) / 2, cy - 34, b.x, b.y)
                                    ctx.strokeStyle = b.d.online
                                        ? (Theme.dark ? "rgba(109,179,188,0.72)" : "rgba(45,106,115,0.62)")
                                        : (Theme.dark ? "rgba(223,160,85,0.58)" : "rgba(178,122,52,0.54)")
                                    ctx.lineWidth = b.d.online ? 2.2 : 1.4
                                    ctx.stroke()
                                }
                                for (let i = 0; i < pts.length; i++) {
                                    const p = pts[i]
                                    const breath = 0.5 + 0.5 * Math.sin(pulseT + i * 1.1)
                                    const accent = p.d.hub ? Theme.coral : (p.d.online ? Theme.celadon : Theme.amber)
                                    const ac = Qt.color(accent)
                                    ctx.beginPath()
                                    ctx.arc(p.x, p.y, 29 + breath * 7, 0, Math.PI * 2)
                                    ctx.fillStyle = Qt.rgba(ac.r, ac.g, ac.b, 0.20)
                                    ctx.fill()

                                    ctx.beginPath()
                                    ctx.arc(p.x, p.y, 24, 0, Math.PI * 2)
                                    ctx.fillStyle = Theme.dark ? "rgba(10, 32, 46, 0.78)" : "rgba(248, 254, 253, 0.84)"
                                    ctx.fill()
                                    ctx.lineWidth = p.d.hub ? 2.4 : 1.8
                                    ctx.strokeStyle = accent
                                    ctx.stroke()

                                    ctx.beginPath()
                                    ctx.arc(p.x, p.y, p.d.hub ? 7 : 5, 0, Math.PI * 2)
                                    ctx.fillStyle = accent
                                    ctx.fill()

                                    ctx.fillStyle = Theme.text
                                    ctx.font = "600 12px sans-serif"
                                    ctx.textAlign = "center"
                                    ctx.fillText(p.d.label, p.x, p.y + 44)
                                    ctx.fillStyle = Theme.soft
                                    ctx.font = "11px sans-serif"
                                    ctx.fillText(p.d.sub, p.x, p.y + 60)
                                }
                            }
                        }
                    }

                    // 3. First-Boot Genesis Full-Scale Ingestion Card
                    Item {
                        width: parent.width
                        implicitHeight: genCol.implicitHeight + 44
                        height: implicitHeight

                        LiquidGlass {
                            anchors.fill: parent
                            variant: "card"
                            radius: 24
                            scrollTick: pulsePage.contentY
                        }

                        Column {
                            id: genCol
                            x: 26; y: 22
                            width: parent.width - 52
                            spacing: 14

                            Row {
                                width: parent.width
                                spacing: 10
                                Text {
                                    text: home.t("First-Boot Genesis 记忆分片", "First-Boot Genesis Memory Shards")
                                    color: Theme.text
                                    font.family: Theme.serif
                                    font.pixelSize: 20
                                    font.weight: Font.Medium
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "SDMEM001 v2 · mmap · " + (home.genesis.shards || 0)
                                          + home.t(" 片 · ", " shards · ") + (home.genesis.totalMb || 0)
                                          + " MB / " + (home.genesis.targetGb || 4) + " GB"
                                    color: Theme.soft; font.pixelSize: 12
                                }
                            }

                            Rectangle {
                                width: parent.width; height: 10; radius: 5
                                color: Theme.glassWell
                                border.color: Theme.hairline; border.width: 1
                                Rectangle {
                                    height: parent.height; radius: 5
                                    width: Math.max(home.genesis.progress > 0 ? 14 : 0, parent.width * (home.genesis.progress || 0))
                                    gradient: Gradient {
                                        orientation: Gradient.Horizontal
                                        GradientStop { position: 0.0; color: Theme.celadon }
                                        GradientStop { position: 1.0; color: Theme.coral }
                                    }
                                }
                            }

                            Row {
                                spacing: 8
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: home.t("容量档位：", "Tier:")
                                    color: Theme.soft; font.pixelSize: 13
                                }
                                Repeater {
                                    model: [
                                        { id: "standard", zh: "Standard (2-4 GB)", en: "Standard (2-4 GB)" },
                                        { id: "frontier-full", zh: "Frontier Full (10-32 GB)", en: "Frontier Full (10-32 GB)" },
                                        { id: "off", zh: "暂停 / 关闭", en: "Off" }
                                    ]
                                    AbstractButton {
                                        required property var modelData
                                        readonly property bool sel: (home.genesis.tier || "standard") === modelData.id
                                        implicitHeight: 30; implicitWidth: tl.implicitWidth + 22
                                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                                        onClicked: P.setGenesisTier(modelData.id)
                                        background: Rectangle {
                                            radius: 15
                                            color: sel ? Theme.coral : Theme.glassWell
                                            border.color: sel ? Qt.rgba(1, 1, 1, 0.34) : Theme.hairline
                                        }
                                        contentItem: Text {
                                            id: tl
                                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                            text: home.t(modelData.zh, modelData.en)
                                            color: sel ? "#FFFDF9" : Theme.text
                                            font.pixelSize: 12; font.weight: sel ? Font.DemiBold : Font.Normal
                                        }
                                    }
                                }
                            }

                            Row {
                                spacing: 8
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: home.t("SSD 配额：", "SSD budget:")
                                    color: Theme.soft; font.pixelSize: 13
                                }
                                Repeater {
                                    model: [4, 8, 16, 32]
                                    AbstractButton {
                                        required property int modelData
                                        readonly property bool sel: Math.round(home.genesis.targetGb || 4) === modelData
                                        implicitHeight: 28; implicitWidth: 62
                                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                                        onClicked: P.setGenesisBudget(modelData)
                                        background: Rectangle {
                                            radius: 14
                                            color: sel ? Theme.celadon : Theme.glassWell
                                            border.color: sel ? Qt.rgba(1, 1, 1, 0.34) : Theme.hairline
                                        }
                                        contentItem: Text {
                                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                            text: modelData + " GB"
                                            color: sel ? "#FFFDF9" : Theme.text
                                            font.pixelSize: 12
                                        }
                                    }
                                }
                            }

                            Text {
                                width: parent.width; wrapMode: Text.Wrap
                                color: Theme.faint; font.pixelSize: 12
                                text: home.t(
                                    "档位变更会保存至 profile/studio.json，下次启动节点时自动生效；已挂载分片支持断点续传与局域网零重复同步。",
                                    "Tier & budget preferences persist to studio.json and apply on next node restart; shards support crash-safe resume and LAN relay."
                                )
                            }
                        }
                    }

                    // 4. Status Bar / Tray & Floating Orb Preference
                    Item {
                        width: parent.width
                        implicitHeight: trayRow.implicitHeight + 34
                        height: implicitHeight

                        LiquidGlass {
                            anchors.fill: parent
                            variant: "card"
                            radius: 22
                            scrollTick: pulsePage.contentY
                        }

                        Row {
                            id: trayRow
                            x: 26; y: 17
                            width: parent.width - 52
                            spacing: 12
                            Column {
                                width: parent.width - orbBtn.width - 12
                                spacing: 3
                                Text {
                                    text: home.t("关闭或最小化窗口时常驻状态栏", "Stay in status bar on close / minimize")
                                    color: Theme.text; font.pixelSize: 14; font.weight: Font.Medium
                                }
                                Text {
                                    text: P.floatingOrb
                                        ? home.t("当前：关闭窗口后显示桌面角落呼吸光球", "Current: floating corner orb when closed")
                                        : home.t("当前：最小化到系统状态栏托盘（推荐，节点持续运行）", "Current: minimized to OS status bar tray (recommended)")
                                    color: Theme.soft; font.pixelSize: 12
                                }
                            }
                            AbstractButton {
                                id: orbBtn
                                anchors.verticalCenter: parent.verticalCenter
                                implicitHeight: 32; implicitWidth: orbLbl.implicitWidth + 24
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                onClicked: P.setFloatingOrb(!P.floatingOrb)
                                background: Rectangle {
                                    radius: 16
                                    color: P.floatingOrb ? Theme.coralSoft : Theme.glassWell
                                    border.color: P.floatingOrb ? Theme.coralBorder : Theme.hairline
                                }
                                contentItem: Text {
                                    id: orbLbl
                                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                    text: P.floatingOrb ? home.t("切回状态栏模式", "Use status bar") : home.t("改用悬浮光球", "Use floating orb")
                                    color: P.floatingOrb ? Theme.coral : Theme.text
                                    font.pixelSize: 12
                                }
                            }
                        }
                    }
                }
            }

            // ----------------------------------------------------------------
            // PAGE 2: 设备 / Owned Devices & LAN QR Pairing (+ compat Wallet)
            // ----------------------------------------------------------------
            Flickable {
                id: devicesPage
                objectName: "devicesPage"
                anchors.fill: parent
                visible: home.page === 2
                clip: true
                contentWidth: width
                contentHeight: devRow.implicitHeight + 68
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                Row {
                    id: devRow
                    width: Math.min(parent.width - 56, 960)
                    anchors.horizontalCenter: parent.horizontalCenter
                    topPadding: 20
                    spacing: 28

                    // Left: Mineral Wallet stack (keeps objectName "homeWallet" for tests)
                    Column {
                        width: 356
                        spacing: 14
                        Wallet {
                            id: homeWallet
                            objectName: "homeWallet"
                            width: parent.width
                            height: implicitHeight
                            cards: home.walletCards
                            current: home.walletPick
                            onPicked: (idx) => { home.walletPick = idx }
                        }
                    }

                    // Right: Pairing & Mesh Liquid Glass Actions
                    Column {
                        width: parent.width - 384
                        spacing: 18

                        Item {
                            width: parent.width
                            implicitHeight: meshCol.implicitHeight + 42
                            height: implicitHeight

                            LiquidGlass {
                                anchors.fill: parent
                                variant: "card"
                                radius: 24
                                scrollTick: devicesPage.contentY
                            }

                            Column {
                                id: meshCol
                                x: 26; y: 21
                                width: parent.width - 52
                                spacing: 12

                                Text {
                                    text: home.t("我的自有设备", "Your Owned Devices")
                                    color: Theme.text; font.family: Theme.serif; font.pixelSize: 21; font.weight: Font.Medium
                                }
                                Text {
                                    width: parent.width; wrapMode: Text.Wrap
                                    color: Theme.soft; font.pixelSize: 13; lineHeight: 1.5
                                    text: home.t(
                                        "仅限你自己的设备通过 Ed25519 签名邀请与 6 位验证码直连，零中心明文服务器。",
                                        "Closed ownership: pair only your own devices via Ed25519 invites and 6-digit verification."
                                    )
                                }
                                Row {
                                    spacing: 10
                                    Pill {
                                        text: home.dev.online ? home.t("断开互联", "Go offline") : home.t("开启局域网互联", "Go online (LAN)")
                                        primary: !home.dev.online
                                        onClicked: home.dev.online ? P.goOffline() : P.goOnline("")
                                    }
                                    Pill {
                                        text: home.t("生成配对二维码", "Show pairing code")
                                        onClicked: P.writeInvite("", "", "10")
                                    }
                                }

                                Row {
                                    visible: (home.pair.stage || "") !== "" && home.pair.stage !== "idle"
                                    width: parent.width
                                    spacing: 16
                                    QrCode {
                                        visible: (home.pair.qr || []).length > 0
                                        rows: home.pair.qr || []
                                        width: 156; height: 156
                                    }
                                    Column {
                                        width: parent.width - ((home.pair.qr || []).length > 0 ? 172 : 0)
                                        spacing: 8
                                        Text {
                                            width: parent.width; wrapMode: Text.Wrap
                                            color: Theme.text; font.pixelSize: 13
                                            text: home.pair.words || home.t("用同一 Wi-Fi 下的手机扫描二维码。", "Scan with a phone on the same Wi-Fi.")
                                        }
                                        Text {
                                            visible: (home.pair.digits || "") !== ""
                                            text: home.pair.digits || ""
                                            color: Theme.coral; font.family: Theme.mono; font.pixelSize: 26; font.weight: Font.Bold
                                        }
                                        Row {
                                            visible: (home.pair.digits || "") !== ""
                                            spacing: 8
                                            Pill { text: home.t("一致，准入", "Match, admit"); primary: true; onClicked: P.decidePairing(true) }
                                            Pill { text: home.t("拒绝", "Refuse"); onClicked: P.decidePairing(false) }
                                        }
                                        Row {
                                            spacing: 8
                                            Pill {
                                                visible: (home.pair.invite || "") !== ""
                                                text: home.t("复制邀请", "Copy invite")
                                                onClicked: P.copy(home.pair.invite || "")
                                            }
                                            Pill {
                                                text: home.t("撤回", "Cancel")
                                                onClicked: P.withdrawInvite()
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Join another device's invitation
                        Item {
                            width: parent.width
                            implicitHeight: joinCol.implicitHeight + 38
                            height: implicitHeight

                            LiquidGlass {
                                anchors.fill: parent
                                variant: "card"
                                radius: 22
                                scrollTick: devicesPage.contentY
                            }

                            Column {
                                id: joinCol
                                x: 26; y: 19
                                width: parent.width - 52
                                spacing: 10
                                Text {
                                    text: home.t("加入另一台设备", "Join another device")
                                    color: Theme.text; font.pixelSize: 15; font.weight: Font.Medium
                                }
                                Row {
                                    width: parent.width; spacing: 8
                                    Field {
                                        id: invField
                                        width: parent.width - joinBtn.width - 8
                                        hint: home.t("粘贴邀请码…", "Paste invitation…")
                                    }
                                    Pill {
                                        id: joinBtn
                                        text: home.t("读取", "Read")
                                        onClicked: if (invField.text.trim()) P.readInvite(invField.text.trim())
                                    }
                                }
                                Text {
                                    visible: (home.join.words || "") !== ""
                                    width: parent.width; wrapMode: Text.Wrap
                                    text: home.join.words || ""
                                    color: Theme.soft; font.pixelSize: 13
                                }
                                Row {
                                    visible: home.join.stage === "preview"
                                    spacing: 8
                                    Pill { text: home.t("同意并连接", "Agree & connect"); primary: true; onClicked: P.agreeInvite("") }
                                    Pill { text: home.t("取消", "Reset"); onClicked: P.resetJoin() }
                                }
                            }
                        }

                        // Node DID & quick note
                        Item {
                            width: parent.width
                            implicitHeight: didCol.implicitHeight + 30
                            height: implicitHeight

                            LiquidGlass {
                                anchors.fill: parent
                                variant: "card"
                                radius: 20
                                shadowPad: 14
                                scrollTick: devicesPage.contentY
                            }

                            Column {
                                id: didCol
                                x: 22; y: 15; width: parent.width - 44; spacing: 4
                                Text { text: home.t("本机节点 DID", "Local Node DID"); color: Theme.faint; font.pixelSize: 11 }
                                Text {
                                    text: home.shortDid(home.node.did || "") + (home.node.listen ? " · " + home.node.listen : "")
                                    color: Theme.text; font.family: Theme.mono; font.pixelSize: 12
                                }
                            }
                        }
                    }
                }
            }

            // ----------------------------------------------------------------
            // PAGE 3: 门 / Socratic Gate & Rules (kept at page === 3)
            // ----------------------------------------------------------------
            Item {
                anchors.fill: parent
                visible: home.page === 3
                Gate { anchors.fill: parent }
            }

            // ----------------------------------------------------------------
            // PAGE 4: 心 / Shipped Gen-1 Spiking Cortex & Lineage
            // ----------------------------------------------------------------
            Item {
                anchors.fill: parent
                visible: home.page === 4
                Mind { anchors.fill: parent }
            }
        }
    }

    // ---- Signature Ocean Wave Light <-> Dark Transition Overlay ----
    InkFlood {
        id: flood
        objectName: "inkFlood"
        onCovered: P.setTheme(home._pendingDark ? "dark" : "light")
    }
}
