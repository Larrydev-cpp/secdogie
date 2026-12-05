// SecDogie Studio — Native Qt Quick "Tidal Coral" (潮汐珊瑚) Workspace (zero WebEngine).
//
// Primary pages:
//   0 · 对话 / Stream  — Default landing view: minimal single-line live status strip,
//                        ALI Proactive Dialogue Stream (humanized cards + collapsible trace),
//                        floating composer dock, read-only Desktop Agent switch.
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

    // ---- Coastal Tidal Coral backdrop ----
    MistBackdrop { anchors.fill: parent; seed: 11 }

    // ---- First-run Onboarding (editorial book-spread cover) ----
    Onboarding {
        objectName: "onboarding"
        anchors.fill: parent
        visible: home.first
        z: 50
        onThemeRequested: (dark, x, y) => {
            if (flood.running) return
            home._pendingDark = dark
            flood.play(dark ? "#0C131C" : "#FAF7F2", x, y)
        }
    }

    property bool editingName: false

    // ---- Main Workspace ----
    Item {
        anchors.fill: parent
        visible: !home.first

        // ==== Top Header Bar (1:1 editorial match to secdogie_site_preview.html) ====
        Rectangle {
            id: headerBar
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 58
            color: Theme.dark ? Qt.rgba(0.047, 0.075, 0.110, 0.90) : Qt.rgba(1.0, 0.992, 0.976, 0.92)
            z: 20

            Rectangle {
                anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
                height: 1; color: Theme.hairline
            }

            // Left: delicate circular coral emblem + serif SecDogie
            Row {
                anchors.left: parent.left
                anchors.leftMargin: 22
                anchors.verticalCenter: parent.verticalCenter
                spacing: 9

                Rectangle {
                    width: 28; height: 28; radius: 14
                    color: Theme.dark ? Qt.rgba(0.76, 0.34, 0.28, 0.12) : Qt.rgba(0.95, 0.89, 0.85, 0.55)
                    border.color: Theme.dark ? Qt.rgba(0.85, 0.45, 0.38, 0.22) : Qt.rgba(0.76, 0.34, 0.28, 0.14)
                    border.width: 1
                    anchors.verticalCenter: parent.verticalCenter
                    Image {
                        anchors.centerIn: parent
                        width: 18; height: 18
                        source: Qt.resolvedUrl("coral-icon.png")
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                        mipmap: true
                    }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "SecDogie"
                    color: Theme.text
                    font.family: Theme.serif
                    font.pixelSize: 17
                    font.weight: Font.Normal
                    font.letterSpacing: 0.2
                }
            }

            // Center: borderless clean text tabs with thin sliding #C15647 coral underline
            Item {
                id: tabRail
                anchors.centerIn: parent
                height: 40
                width: tabRow.implicitWidth

                Row {
                    id: tabRow
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 22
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
                            implicitHeight: 36
                            implicitWidth: lbl.implicitWidth + 4
                            hoverEnabled: true
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            onClicked: home.page = modelData.idx
                            background: Item {}
                            contentItem: Text {
                                id: lbl
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                text: home.t(modelData.zh, modelData.en)
                                color: active ? Theme.text : (parent.hovered ? Theme.text : Theme.faint)
                                font.family: Theme.sans
                                font.pixelSize: 13
                                font.weight: active ? Font.Medium : Font.Normal
                            }
                        }
                    }
                }

                Rectangle {
                    id: tabUnderline
                    height: 2
                    radius: 1
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 2
                    color: Theme.coral
                    readonly property Item activeItem: tabRepeater.itemAt(home.page)
                    x: activeItem ? activeItem.x : 0
                    width: activeItem ? activeItem.width : 28
                    Behavior on x { NumberAnimation { duration: Theme.still ? 0 : 220; easing.type: Easing.OutCubic } }
                    Behavior on width { NumberAnimation { duration: Theme.still ? 0 : 220; easing.type: Easing.OutCubic } }
                }
            }

            // Right: clickable username chip + thin monochrome line icons + 中 / EN
            Row {
                anchors.right: parent.right
                anchors.rightMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8

                // Clickable username chip (edit username anytime)
                AbstractButton {
                    id: userChip
                    objectName: "userNameChip"
                    implicitHeight: 28
                    implicitWidth: userChipRow.implicitWidth + 14
                    anchors.verticalCenter: parent.verticalCenter
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    Accessible.name: home.t("修改用户名称", "Edit username")
                    onClicked: {
                        nameEditInput.text = home.you
                        home.editingName = !home.editingName
                    }
                    background: Rectangle {
                        radius: 14
                        color: parent.hovered ? Theme.wash : "transparent"
                        border.color: parent.hovered || home.editingName ? Theme.hairline : "transparent"
                        border.width: 1
                    }
                    contentItem: Row {
                        id: userChipRow
                        anchors.centerIn: parent
                        spacing: 5
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            name: "user"
                            size: 13
                            stroke: 1.5
                            color: home.you ? Theme.soft : Theme.faint
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: home.you ? home.you : home.t("设置名称", "Set name")
                            color: home.you ? Theme.soft : Theme.faint
                            font.pixelSize: 12
                            elide: Text.ElideRight
                        }
                    }
                }

                Rectangle {
                    width: 1; height: 14
                    anchors.verticalCenter: parent.verticalCenter
                    color: Theme.hairline
                }

                // Signature Ocean Wave Theme Switch (delicate monochrome moon/sun)
                ThemeSwitch {
                    id: themeSwitch
                    objectName: "themeSwitch"
                    anchors.verticalCenter: parent.verticalCenter
                    dark: Theme.dark
                    onChosen: (dark, x, y) => {
                        if (flood.running) return
                        home._pendingDark = dark
                        flood.play(dark ? "#0C131C" : "#FAF7F2", x, y)
                    }
                }

                // Thin key icon shortcut to advisor API key settings (Gate page)
                AbstractButton {
                    implicitWidth: 32; implicitHeight: 32
                    anchors.verticalCenter: parent.verticalCenter
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: home.page = 3
                    Accessible.name: home.t("API 密钥与门控设置", "API key and gate settings")
                    background: Rectangle {
                        radius: 16
                        color: parent.hovered ? Theme.wash : "transparent"
                    }
                    contentItem: Item {
                        Icon {
                            anchors.centerIn: parent
                            name: "key"
                            size: 15
                            stroke: 1.5
                            color: parent.parent.hovered ? Theme.text : Theme.soft
                        }
                    }
                }

                // Thin minimize-to-status-bar icon button (preserved objectName)
                AbstractButton {
                    id: trayMinBtn
                    objectName: "trayMinBtn"
                    implicitWidth: 32; implicitHeight: 32
                    anchors.verticalCenter: parent.verticalCenter
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: P.minimizeToTray()
                    Accessible.name: home.t("最小化到状态栏", "Minimize to status bar")
                    background: Rectangle {
                        radius: 16
                        color: parent.hovered ? Theme.wash : "transparent"
                    }
                    contentItem: Item {
                        Icon {
                            anchors.centerIn: parent
                            name: "tray"
                            size: 15
                            stroke: 1.5
                            color: trayMinBtn.hovered ? Theme.coral : Theme.soft
                        }
                    }
                }

                // Clean inline 中 / EN switch (zero pill chrome)
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    leftPadding: 4
                    spacing: 5
                    Text {
                        text: "中"
                        font.pixelSize: 12
                        font.weight: Theme.lang !== "en" ? Font.Medium : Font.Normal
                        color: Theme.lang !== "en" ? Theme.text : Theme.faint
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: P.setLanguage("zh") }
                    }
                    Text { text: "/"; font.pixelSize: 11; color: Theme.hairline }
                    Text {
                        text: "EN"
                        font.pixelSize: 12
                        font.weight: Theme.lang === "en" ? Font.Medium : Font.Normal
                        color: Theme.lang === "en" ? Theme.text : Theme.faint
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: P.setLanguage("en") }
                    }
                }
            }
        }

        // Compact floating username editor popover
        Rectangle {
            visible: home.editingName
            anchors.top: headerBar.bottom
            anchors.topMargin: 8
            anchors.right: parent.right
            anchors.rightMargin: 24
            width: 268
            height: 98
            radius: 16
            z: 35
            color: Theme.dark ? "#131C28" : "#FFFDF9"
            border.color: Theme.hairline
            border.width: 1

            Column {
                anchors.fill: parent
                anchors.margins: 14
                spacing: 10
                Text {
                    text: home.t("用户名称", "Username")
                    color: Theme.faint
                    font.pixelSize: 11
                }
                Row {
                    width: parent.width
                    spacing: 8
                    TextField {
                        id: nameEditInput
                        width: parent.width - saveNameBtn.width - 8
                        height: 34
                        placeholderText: home.t("输入你的称呼", "Your name")
                        placeholderTextColor: Theme.faint
                        color: Theme.text
                        font.pixelSize: 13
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
                        width: 56; height: 32
                        anchors.verticalCenter: parent.verticalCenter
                        hoverEnabled: true
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        onClicked: {
                            P.setUserName(nameEditInput.text)
                            home.editingName = false
                        }
                        background: Rectangle {
                            radius: 16
                            color: Theme.coral
                        }
                        contentItem: Text {
                            text: home.t("保存", "Save")
                            color: "#FFFDF9"
                            font.pixelSize: 12; font.weight: Font.Medium
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }
        }

        // ==== Page Stack ====
        Item {
            anchors.top: headerBar.bottom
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

                // Minimal single-line status summary strip with subtle bottom hairline
                Item {
                    id: statusStrip
                    anchors.top: parent.top
                    anchors.topMargin: 24
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width - 48, 760)
                    height: 40

                    Rectangle {
                        anchors.bottom: parent.bottom
                        anchors.left: parent.left
                        anchors.right: parent.right
                        height: 1
                        color: Theme.hairline
                    }

                    Row {
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 9

                        // Halo breathing coastal dot
                        Rectangle {
                            width: 14; height: 14; radius: 7
                            anchors.verticalCenter: parent.verticalCenter
                            color: home.node.state === "running"
                                   ? Qt.rgba(0.29, 0.48, 0.52, 0.16)
                                   : Qt.rgba(0.76, 0.52, 0.24, 0.18)
                            Rectangle {
                                id: liveDot
                                width: 6; height: 6; radius: 3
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
                            text: home.awakeLabel(home.node.uptime || 0)
                                  + " · " + home.t(home.totalNodesOnline + " 节点在线", home.totalNodesOnline + " online")
                            color: Theme.soft
                            font.pixelSize: 13
                        }
                    }

                    // Compact hairline Genesis pill + plain text speak state toggle
                    Row {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 14

                        AbstractButton {
                            implicitHeight: 26
                            implicitWidth: gCapRow.implicitWidth + 20
                            hoverEnabled: true
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            onClicked: home.page = 1
                            background: Rectangle {
                                radius: 13
                                color: parent.hovered ? Theme.wash : "transparent"
                                border.color: parent.hovered ? Theme.coralBorder : Theme.hairline
                                border.width: 1
                            }
                            contentItem: Row {
                                id: gCapRow
                                anchors.centerIn: parent
                                spacing: 6
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: Theme.soft
                                    font.family: Theme.mono
                                    font.pixelSize: 11
                                    text: (home.genesis.shards || 0) > 0
                                        ? ("Genesis · " + home.genesis.totalMb + " MB")
                                        : (home.genesis.tier === "off"
                                            ? "Genesis · off"
                                            : "Genesis · 16K")
                                }
                            }
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            color: home.focusAvoidance ? Theme.amber : Theme.faint
                            font.pixelSize: 12
                            text: home.focusAvoidance ? home.t("免打扰", "Quiet") : home.t("可开口", "Can speak")
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: home.focusAvoidance = !home.focusAvoidance
                            }
                        }
                    }
                }

                // External model error banner (honest fallback warning)
                Rectangle {
                    id: thinkerBanner
                    objectName: "thinkerErrorBanner"
                    visible: (P.thinkerError || "") !== ""
                    anchors.top: statusStrip.bottom
                    anchors.topMargin: visible ? 8 : 0
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width - 48, 760)
                    height: visible ? errText.implicitHeight + 20 : 0
                    radius: 14
                    color: Theme.amberSoft
                    border.color: Theme.amber; border.width: 1
                    Text {
                        id: errText
                        anchors.fill: parent; anchors.margins: 10
                        wrapMode: Text.Wrap
                        text: P.thinkerError || ""
                        color: Theme.text
                        font.pixelSize: 13
                    }
                }

                // Scrollable Editorial Dialogue Stream
                Flickable {
                    id: streamFlick
                    anchors.top: thinkerBanner.bottom
                    anchors.topMargin: 12
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: composerDock.top
                    anchors.bottomMargin: 8
                    clip: true
                    contentWidth: width
                    contentHeight: streamCol.implicitHeight + 48
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    onContentHeightChanged: {
                        if (contentHeight > height) {
                            contentY = Math.max(0, contentHeight - height)
                        }
                    }

                    Column {
                        id: streamCol
                        width: Math.min(parent.width - 48, 760)
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 14

                        // Waiting MomentCard (question / Gate 2 signature / memory confirmation)
                        Rectangle {
                            visible: !home.first && !!P.homeCard && (P.homeCard.kind || "") !== "welcome"
                            width: parent.width
                            implicitHeight: visible ? waitingCard.implicitHeight + (P.waiting > 0 ? 64 : 40) : 0
                            radius: Theme.round
                            color: Theme.coralCard
                            border.color: Theme.coralBorder
                            border.width: 1

                            MomentCard {
                                id: waitingCard
                                x: 22; y: 20
                                width: parent.width - 44
                                c: home.first ? null : P.homeCard
                            }
                            Text {
                                visible: P.waiting > 0
                                x: 22; anchors.bottom: parent.bottom; anchors.bottomMargin: 16
                                text: home.t("处理完这件，还有 " + P.waiting + " 件在等你。", P.waiting + " more waiting after this.")
                                color: Theme.faint; font.pixelSize: Theme.meta
                            }
                        }

                        // Calm, high-whitespace empty state (zero cliché hints)
                        Column {
                            visible: home.streamItems.length === 0
                            width: parent.width
                            topPadding: Math.max(52, (streamFlick.height - 250) * 0.34)
                            spacing: 14

                            Image {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: 58; height: 58
                                source: Qt.resolvedUrl("coral-icon.png")
                                fillMode: Image.PreserveAspectFit
                                smooth: true; mipmap: true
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
                                font.pixelSize: 28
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
                                color: Theme.faint
                                font.pixelSize: 13
                                lineHeight: 1.6
                            }
                        }

                        // Live transcript & proactive utterance cards (1:1 editorial paper cards)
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

                                Rectangle {
                                    id: bubble
                                    width: isYou
                                        ? Math.min(parent.width * 0.72, Math.max(64, msgText.implicitWidth + 40))
                                        : parent.width
                                    anchors.right: isYou ? parent.right : undefined
                                    anchors.left: isYou ? undefined : parent.left
                                    implicitHeight: msgCol.implicitHeight + (isYou ? 22 : 34)
                                    radius: isYou ? 20 : 20
                                    color: isYou
                                        ? (Theme.dark ? "#1A2534" : "#F3EDE3")
                                        : (isWarn ? Theme.amberSoft : (Theme.dark ? "#131C28" : "#FFFDF9"))
                                    border.color: isYou
                                        ? (Theme.dark ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0.18, 0.14, 0.10, 0.08))
                                        : (isWarn ? Theme.amber : Theme.hairline)
                                    border.width: 1

                                    Column {
                                        id: msgCol
                                        x: isYou ? 20 : 24
                                        y: isYou ? 11 : 17
                                        width: parent.width - (isYou ? 40 : 48)
                                        spacing: isYou ? 4 : 10

                                        // Minimal dot + provenance header matching ref_preview_stream.png
                                        Row {
                                            visible: !isYou
                                            spacing: 7
                                            Rectangle {
                                                width: 6; height: 6; radius: 3
                                                anchors.verticalCenter: parent.verticalCenter
                                                color: isWarn ? Theme.amber : (isProactive ? Theme.celadon : Theme.coral)
                                            }
                                            Text {
                                                text: isWarn
                                                    ? home.t("提示", "Notice")
                                                    : (isProactive
                                                       ? (modelData.provenance || home.t("主动整理", "Proactive note"))
                                                       : "SecDogie")
                                                color: Theme.faint
                                                font.pixelSize: 12
                                                font.weight: Font.Normal
                                            }
                                        }

                                        Text {
                                            id: msgText
                                            width: parent.width
                                            horizontalAlignment: Text.AlignLeft
                                            wrapMode: Text.Wrap
                                            textFormat: Text.PlainText
                                            text: modelData.text || ""
                                            color: Theme.text
                                            font.family: Theme.sans
                                            font.pixelSize: isYou ? 14 : 15
                                            lineHeight: isYou ? 1.45 : 1.65
                                        }

                                        // Subtle editorial footer: 回复 · 查看脉络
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
                                                color: Theme.faint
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

                // Bottom Floating Composer Dock (pure pill + coral ↑ button)
                Item {
                    id: composerDock
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 22
                    height: dockCol.implicitHeight

                    Column {
                        id: dockCol
                        width: Math.min(parent.width - 48, 760)
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 6

                        // Soft ambient shadow + main floating pill composer
                        Item {
                            width: parent.width
                            height: 54

                            Rectangle {
                                x: -2; y: 4
                                width: parent.width + 4; height: parent.height + 2
                                radius: 28
                                color: Qt.rgba(0.11, 0.09, 0.07, Theme.dark ? 0.28 : 0.045)
                            }

                            Rectangle {
                                anchors.fill: parent
                                radius: 27
                                color: Theme.dark ? "#131C28" : "#FFFDF9"
                                border.color: composerInput.activeFocus ? Theme.coral : Theme.hairline
                                border.width: composerInput.activeFocus ? 1.5 : 1

                                TextField {
                                    id: composerInput
                                    anchors.left: parent.left; anchors.leftMargin: 22
                                    anchors.right: sendBtn.left; anchors.rightMargin: 10
                                    anchors.verticalCenter: parent.verticalCenter
                                    placeholderText: home.t("写点什么…", "Write something…")
                                    placeholderTextColor: Theme.faint
                                    color: Theme.text
                                    font.family: Theme.sans
                                    font.pixelSize: 14
                                    background: Item {}
                                    onAccepted: home.sendDraft()
                                }

                                AbstractButton {
                                    id: sendBtn
                                    anchors.right: parent.right; anchors.rightMargin: 8
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 38; height: 38
                                    enabled: composerInput.text.trim().length > 0
                                    hoverEnabled: true
                                    HoverHandler { cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
                                    onClicked: home.sendDraft()
                                    Accessible.name: home.t("发送", "Send")
                                    background: Rectangle {
                                        radius: 19
                                        color: Theme.coral
                                        opacity: sendBtn.enabled ? (sendBtn.hovered ? 0.92 : 1.0) : 0.80
                                    }
                                    contentItem: Text {
                                        text: "↑"
                                        horizontalAlignment: Text.AlignHCenter
                                        verticalAlignment: Text.AlignVCenter
                                        color: "#FFFDF9"
                                        font.pixelSize: 17; font.weight: Font.Medium
                                    }
                                }
                            }
                        }

                        // Whisper-quiet Read-only Atlas Desktop Agent bar (preserved objectName & bridge hooks)
                        Rectangle {
                            id: desktopAgentBar
                            objectName: "desktopAgentBar"
                            width: parent.width
                            implicitHeight: agentBarCol.implicitHeight + (P.desktopAgent ? 12 : 4)
                            radius: 12
                            color: P.desktopAgent ? Theme.celadonSoft : "transparent"
                            border.color: P.desktopAgent ? Theme.celadon : "transparent"
                            border.width: P.desktopAgent ? 1 : 0

                            Column {
                                id: agentBarCol
                                x: 14; y: P.desktopAgent ? 6 : 2
                                width: parent.width - 28
                                spacing: 4

                                Row {
                                    width: parent.width
                                    spacing: 10
                                    AbstractButton {
                                        id: desktopAgentToggle
                                        objectName: "desktopAgentToggle"
                                        implicitHeight: 20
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
                                            color: P.desktopAgent ? Theme.celadon : (parent.hovered ? Theme.soft : Theme.faint)
                                            opacity: P.desktopAgent ? 1.0 : 0.65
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
                contentHeight: pulseCol.implicitHeight + 64
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                Column {
                    id: pulseCol
                    width: Math.min(parent.width - 56, 860)
                    anchors.horizontalCenter: parent.horizontalCenter
                    topPadding: 28
                    spacing: 20

                    // 1. Live Stream-of-Computation Card
                    Rectangle {
                        width: parent.width
                        implicitHeight: modeCol.implicitHeight + 44
                        radius: Theme.round
                        color: Theme.card
                        border.color: Theme.hairline; border.width: 1

                        Column {
                            id: modeCol
                            x: 24; y: 22
                            width: parent.width - 48
                            spacing: 14

                            Row {
                                width: parent.width
                                spacing: 10
                                Text {
                                    text: home.t("24/7 连续计算流", "24/7 Stream of Computation")
                                    color: Theme.text
                                    font.family: Theme.serif
                                    font.pixelSize: 22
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
                                spacing: 14
                                Repeater {
                                    model: [
                                        { k: home.t("运行时长", "Uptime"), v: home.hm(home.node.uptime || 0) },
                                        { k: home.t("微周期", "Cycles"), v: "" + (home.life.cycle || 0) },
                                        { k: home.t("30B 记忆锚点", "30B Anchors"), v: "" + (home.life.anchors || 0) },
                                        { k: home.t("编码阶段", "Encoding"), v: home.genesis.corticalTrained ? "CORTICAL_TRAINED" : "BOOTSTRAP" }
                                    ]
                                    Rectangle {
                                        required property var modelData
                                        width: (parent.width - 42) / 4
                                        height: 68; radius: 14
                                        color: Theme.sunk
                                        Column {
                                            anchors.verticalCenter: parent.verticalCenter
                                            x: 14; spacing: 4
                                            Text { text: modelData.k; color: Theme.faint; font.pixelSize: 12 }
                                            Text { text: modelData.v; color: Theme.text; font.pixelSize: 15; font.weight: Font.DemiBold }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 2. Super-Additive Multi-Node Topology Canvas
                    Rectangle {
                        width: parent.width
                        height: 240
                        radius: Theme.round
                        color: Theme.card
                        border.color: Theme.hairline; border.width: 1

                        Text {
                            x: 24; y: 18
                            text: home.t("多设备叠加拓扑", "Super-Additive Node Topology")
                            color: Theme.text
                            font.family: Theme.serif
                            font.pixelSize: 20
                        }
                        Text {
                            anchors.right: parent.right; anchors.rightMargin: 24; y: 23
                            text: home.t(
                                "接入节点非线性叠加推理深度与记忆容量 · 离线节点基于 Last Record 独立演进",
                                "Each owned node compounds reasoning depth & memory · offline peers evolve independently"
                            )
                            color: Theme.faint; font.pixelSize: 12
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
                                const cy = H * 0.50
                                const pts = []
                                for (let i = 0; i < n; i++) {
                                    const x = n === 1 ? W * 0.5 : W * (0.14 + 0.72 * (i / (n - 1)))
                                    const y = cy + (i % 2 === 0 ? -6 : 10)
                                    pts.push({ x: x, y: y, d: nodes[i] })
                                }
                                // Links
                                for (let i = 1; i < pts.length; i++) {
                                    const a = pts[0], b = pts[i]
                                    ctx.beginPath()
                                    ctx.moveTo(a.x, a.y)
                                    ctx.quadraticCurveTo((a.x + b.x) / 2, cy - 34, b.x, b.y)
                                    ctx.strokeStyle = b.d.online
                                        ? (Theme.dark ? "rgba(109,179,188,0.55)" : "rgba(45,106,115,0.45)")
                                        : (Theme.dark ? "rgba(223,160,85,0.45)" : "rgba(178,122,52,0.42)")
                                    ctx.lineWidth = b.d.online ? 2.2 : 1.4
                                    ctx.stroke()
                                }
                                // Nodes
                                for (let i = 0; i < pts.length; i++) {
                                    const p = pts[i]
                                    const breath = 0.5 + 0.5 * Math.sin(pulseT + i * 1.1)
                                    const accent = p.d.hub ? Theme.coral : (p.d.online ? Theme.celadon : Theme.amber)
                                    const ac = Qt.color(accent)
                                    ctx.beginPath()
                                    ctx.arc(p.x, p.y, 29 + breath * 7, 0, Math.PI * 2)
                                    ctx.fillStyle = Qt.rgba(ac.r, ac.g, ac.b, p.d.online ? 0.14 : 0.18)
                                    ctx.fill()

                                    ctx.beginPath()
                                    ctx.arc(p.x, p.y, 24, 0, Math.PI * 2)
                                    ctx.fillStyle = Theme.panelHi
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
                                    ctx.fillStyle = Theme.faint
                                    ctx.font = "11px sans-serif"
                                    ctx.fillText(p.d.sub, p.x, p.y + 60)
                                }
                            }
                        }
                    }

                    // 3. First-Boot Genesis Full-Scale Ingestion Card
                    Rectangle {
                        width: parent.width
                        implicitHeight: genCol.implicitHeight + 44
                        radius: Theme.round
                        color: Theme.card
                        border.color: Theme.hairline; border.width: 1

                        Column {
                            id: genCol
                            x: 24; y: 22
                            width: parent.width - 48
                            spacing: 14

                            Row {
                                width: parent.width
                                spacing: 10
                                Text {
                                    text: home.t("First-Boot Genesis 记忆分片", "First-Boot Genesis Memory Shards")
                                    color: Theme.text
                                    font.family: Theme.serif
                                    font.pixelSize: 21
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "SDMEM001 v2 · mmap · " + (home.genesis.shards || 0)
                                          + home.t(" 片 · ", " shards · ") + (home.genesis.totalMb || 0)
                                          + " MB / " + (home.genesis.targetGb || 4) + " GB"
                                    color: Theme.faint; font.pixelSize: 13
                                }
                            }

                            // Celadon -> Coral progress bar
                            Rectangle {
                                width: parent.width; height: 10; radius: 5
                                color: Theme.sunk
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

                            // Tier selector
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
                                            color: sel ? Theme.coral : Theme.sunk
                                        }
                                        contentItem: Text {
                                            id: tl
                                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                            text: home.t(modelData.zh, modelData.en)
                                            color: sel ? "#FFFDF9" : Theme.soft
                                            font.pixelSize: 12; font.weight: sel ? Font.DemiBold : Font.Normal
                                        }
                                    }
                                }
                            }

                            // SSD budget selector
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
                                            color: sel ? Theme.celadon : Theme.sunk
                                        }
                                        contentItem: Text {
                                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                            text: modelData + " GB"
                                            color: sel ? "#FFFDF9" : Theme.soft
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
                    Rectangle {
                        width: parent.width
                        implicitHeight: trayRow.implicitHeight + 32
                        radius: Theme.round
                        color: Theme.card
                        border.color: Theme.hairline; border.width: 1

                        Row {
                            id: trayRow
                            x: 24; y: 16
                            width: parent.width - 48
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
                                    color: Theme.faint; font.pixelSize: 12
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
                                    color: P.floatingOrb ? Theme.coralSoft : Theme.sunk
                                    border.color: P.floatingOrb ? Theme.coralBorder : Theme.hairline
                                }
                                contentItem: Text {
                                    id: orbLbl
                                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                    text: P.floatingOrb ? home.t("切回状态栏模式", "Use status bar") : home.t("改用悬浮光球", "Use floating orb")
                                    color: P.floatingOrb ? Theme.coral : Theme.soft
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
                contentHeight: devRow.implicitHeight + 64
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                Row {
                    id: devRow
                    width: Math.min(parent.width - 56, 980)
                    anchors.horizontalCenter: parent.horizontalCenter
                    topPadding: 28
                    spacing: 28

                    // Left: Mineral Wallet stack (keeps objectName "homeWallet" for tests)
                    Column {
                        width: 360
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

                    // Right: Pairing & Mesh Actions
                    Column {
                        width: parent.width - 388
                        spacing: 16

                        Rectangle {
                            width: parent.width
                            implicitHeight: meshCol.implicitHeight + 40
                            radius: Theme.round
                            color: Theme.card
                            border.color: Theme.hairline; border.width: 1

                            Column {
                                id: meshCol
                                x: 24; y: 20
                                width: parent.width - 48
                                spacing: 12

                                Text {
                                    text: home.t("我的自有设备", "Your Owned Devices")
                                    color: Theme.text; font.family: Theme.serif; font.pixelSize: 22
                                }
                                Text {
                                    width: parent.width; wrapMode: Text.Wrap
                                    color: Theme.faint; font.pixelSize: 13; lineHeight: 1.5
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

                                // Live QR code & 6-digit verify step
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
                        Rectangle {
                            width: parent.width
                            implicitHeight: joinCol.implicitHeight + 36
                            radius: Theme.round
                            color: Theme.card
                            border.color: Theme.hairline; border.width: 1

                            Column {
                                id: joinCol
                                x: 24; y: 18
                                width: parent.width - 48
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
                        Rectangle {
                            width: parent.width
                            implicitHeight: didCol.implicitHeight + 30
                            radius: Theme.round
                            color: Theme.sunk
                            Column {
                                id: didCol
                                x: 20; y: 15; width: parent.width - 40; spacing: 4
                                Text { text: home.t("本机节点 DID", "Local Node DID"); color: Theme.faint; font.pixelSize: 12 }
                                Text {
                                    text: home.shortDid(home.node.did || "") + (home.node.listen ? " · " + home.node.listen : "")
                                    color: Theme.soft; font.family: Theme.mono; font.pixelSize: 12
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
