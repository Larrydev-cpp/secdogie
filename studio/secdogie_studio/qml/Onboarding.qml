// Abyssal / Sunlit Coral Portal Cover & Local Ed25519 Registration (1:1 parity with secdogie.com).
//
// 5-plane passive parallax depth stage:
//   Plane 1: Pelagic bioluminescence (dark) / sunlit turquoise lagoon & Tyndall rays (light)
//   Plane 2: Organic circular limestone reef cavern aperture (portal-cave-{dark,light}.webp)
//   Plane 3: Monumental serif SECDOGIE wordmark (physically occluded by foreground corals)
//   Plane 4: Macro branching coral reef frame (portal-frame-{dark,light}.webp, true RGBA mask)
//   Plane 5: Center floating pure-vector canonical Ocean Coral core with pulsing orbital rings
//
// Supports both first-run onboarding (`peekMode: false`) and returning to admire/re-dive
// through the portal cover from the workspace top-left coral emblem (`peekMode: true`).
// Strictly passive focus handling (never steals keyboard focus).
import QtQuick
import QtQuick.Controls
import "."

Item {
    id: meet
    clip: true

    signal themeRequested(bool dark, real x, real y)
    signal diveRequested(int targetPage)

    property bool peekMode: false
    property bool configureAdvisor: false
    property string advisorProvider: "anthropic"
    property bool diving: false
    property int _pendingDivePage: 0
    property bool _finishAfterDive: false

    readonly property string phase: P.onboarding || ""
    readonly property bool longEnough: pass1.text.length >= 8
    readonly property bool same: pass2.text.length > 0 && pass1.text === pass2.text
    readonly property bool ready: longEnough && same && !P.working
    readonly property bool showFormDock: !peekMode && phase !== "making" && phase !== "ready"
    readonly property bool wideForm: width >= 620

    // Normalized passive mouse offset in [-0.5, +0.5]
    property real px: 0.0
    property real py: 0.0
    Behavior on px { NumberAnimation { duration: Theme.still ? 0 : 280; easing.type: Easing.OutCubic } }
    Behavior on py { NumberAnimation { duration: Theme.still ? 0 : 280; easing.type: Easing.OutCubic } }

    function submit() {
        if (ready) P.welcome(pass1.text, pass2.text, name.text)
    }

    function playDive(targetPage, finishOnboarding) {
        if (diving) return
        _pendingDivePage = targetPage
        _finishAfterDive = !!finishOnboarding
        if (Theme.still) {
            if (_finishAfterDive) P.finishOnboarding()
            else meet.diveRequested(_pendingDivePage)
            return
        }
        diving = true
        diveAnim.restart()
    }

    onVisibleChanged: {
        if (visible && !diving) {
            depthStage.scale = 1.0
            meet.opacity = 1.0
        }
    }

    HoverHandler {
        id: portalHover
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onPointChanged: {
            if (Theme.still || meet.width <= 0 || meet.height <= 0) return
            meet.px = Math.max(-0.5, Math.min(0.5, point.position.x / meet.width - 0.5))
            meet.py = Math.max(-0.5, Math.min(0.5, point.position.y / meet.height - 0.5))
        }
        onHoveredChanged: {
            if (!hovered) {
                meet.px = 0.0
                meet.py = 0.0
            }
        }
    }

    SequentialAnimation {
        id: diveAnim
        ParallelAnimation {
            NumberAnimation {
                target: depthStage; property: "scale"
                from: 1.0; to: 1.38; duration: 420; easing.type: Easing.InOutCubic
            }
            NumberAnimation {
                target: meet; property: "opacity"
                from: 1.0; to: 0.0; duration: 380; easing.type: Easing.InCubic
            }
        }
        ScriptAction {
            script: {
                meet.diving = false
                depthStage.scale = 1.0
                meet.opacity = 1.0
                if (meet._finishAfterDive) P.finishOnboarding()
                else meet.diveRequested(meet._pendingDivePage)
            }
        }
    }

    // Minimal hairline-underlined field harmonizing with translucent Liquid Glass
    component CoverField: Item {
        id: cf
        property alias text: input.text
        property string hint: ""
        property string label: ""
        property bool secret: false
        property bool revealable: false
        property bool revealed: false
        signal accepted()

        implicitHeight: label.length > 0 ? 46 : 36
        Column {
            anchors.fill: parent
            spacing: 2
            Text {
                visible: cf.label.length > 0
                text: cf.label
                color: Theme.faint
                font.family: Theme.sans
                font.pixelSize: 11
                font.weight: Font.Medium
                font.letterSpacing: 0.3
            }
            Item {
                width: parent.width
                height: 30
                TextInput {
                    id: input
                    anchors.left: parent.left
                    anchors.right: cf.revealable ? eyeBtn.left : parent.right
                    anchors.rightMargin: cf.revealable ? 6 : 0
                    anchors.verticalCenter: parent.verticalCenter
                    color: Theme.text
                    selectionColor: Theme.coralSoft
                    selectedTextColor: Theme.text
                    font.family: Theme.sans
                    font.pixelSize: 13
                    echoMode: (cf.secret && !cf.revealed) ? TextInput.Password : TextInput.Normal
                    clip: true
                    onAccepted: cf.accepted()
                    Accessible.name: cf.label || cf.hint
                }
                Text {
                    visible: input.text.length === 0
                    anchors.left: parent.left
                    anchors.right: cf.revealable ? eyeBtn.left : parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: cf.hint
                    elide: Text.ElideRight
                    color: Theme.faint
                    font.family: Theme.sans
                    font.pixelSize: 12
                    opacity: 0.80
                }
                AbstractButton {
                    id: eyeBtn
                    visible: cf.revealable
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: 22; height: 22
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: cf.revealed = !cf.revealed
                    background: Item {}
                    contentItem: Item {
                        Icon {
                            anchors.centerIn: parent
                            name: cf.revealed ? "eyeOff" : "eye"
                            size: 13
                            stroke: 1.5
                            color: Theme.faint
                        }
                    }
                }
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: input.activeFocus ? 1.5 : 1
                    color: input.activeFocus ? Theme.coral : Theme.hairline
                    Behavior on color { ColorAnimation { duration: 150 } }
                }
            }
        }
    }

    // =========================================================================
    // 5-Plane Parallax Coral Portal Depth Stage
    // =========================================================================
    Item {
        id: depthStage
        anchors.fill: parent
        transformOrigin: Item.Center

        readonly property real heroCenterY: meet.showFormDock
            ? Math.max(height * 0.34, 195)
            : height * 0.47

        // Gentle autonomous oceanic drift
        property real driftT: 0
        NumberAnimation on driftT {
            running: !Theme.still && meet.visible
            loops: Animation.Infinite
            from: 0; to: Math.PI * 2; duration: 48000
        }

        // Plane 1: Abyssal Bioluminescence / Sunlit Shallow Tyndall Lagoon
        Canvas {
            id: portalBgCanvas
            readonly property real k: 2
            x: -parent.width * 0.03 - meet.px * 8
            y: -parent.height * 0.03 - meet.py * 6
            width: Math.max(1, Math.ceil(parent.width * 1.06 / k))
            height: Math.max(1, Math.ceil(parent.height * 1.06 / k))
            scale: k
            transformOrigin: Item.TopLeft
            smooth: true
            readonly property string sig: [width.toFixed(0), height.toFixed(0), Theme.dark ? "d" : "l"].join("|")
            onSigChanged: if (visible) requestPaint()
            onVisibleChanged: if (visible) requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                const W = width, H = height, R = Math.max(W, H)
                if (W <= 0 || H <= 0) return

                const g = ctx.createRadialGradient(W * 0.5, H * 0.38, 0, W * 0.5, H * 0.45, R * 0.72)
                if (Theme.dark) {
                    g.addColorStop(0.00, "#24879B")
                    g.addColorStop(0.32, "#0E3C4E")
                    g.addColorStop(0.68, "#061926")
                    g.addColorStop(1.00, "#030B14")
                } else {
                    g.addColorStop(0.00, "#C4F3EE")
                    g.addColorStop(0.36, "#66CFD6")
                    g.addColorStop(0.70, "#2F96AA")
                    g.addColorStop(1.00, "#1A677C")
                }
                ctx.fillStyle = g
                ctx.fillRect(0, 0, W, H)

                // Diagonal sunbeams / pelagic skylight shafts
                ctx.save()
                ctx.translate(W * 0.14, -H * 0.12)
                ctx.rotate(0.30)
                const xs = [0.22, 0.42, 0.58, 0.76]
                const ws = [0.18, 0.26, 0.18, 0.15]
                for (let i = 0; i < xs.length; i++) {
                    const bx = W * xs[i], bw = W * ws[i]
                    const bg = ctx.createLinearGradient(bx - bw * 0.5, 0, bx + bw * 0.5, 0)
                    if (Theme.dark) {
                        bg.addColorStop(0.0, "rgba(88, 224, 240, 0.0)")
                        bg.addColorStop(0.5, "rgba(88, 224, 240, 0.18)")
                        bg.addColorStop(1.0, "rgba(88, 224, 240, 0.0)")
                    } else {
                        bg.addColorStop(0.0, "rgba(255, 253, 242, 0.0)")
                        bg.addColorStop(0.5, "rgba(255, 253, 242, 0.42)")
                        bg.addColorStop(1.0, "rgba(255, 253, 242, 0.0)")
                    }
                    ctx.fillStyle = bg
                    ctx.fillRect(bx - bw * 0.5, 0, bw, H * 1.25)
                }
                ctx.restore()

                // Suspended sunlit dust / bioluminescent plankton specks
                let seed = 1337
                const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296 }
                for (let j = 0; j < 44; j++) {
                    const sx = W * (0.14 + rnd() * 0.72)
                    const sy = H * (0.08 + rnd() * 0.78)
                    const sr = 0.8 + rnd() * 2.2
                    const sa = 0.12 + rnd() * 0.30
                    ctx.fillStyle = Theme.dark
                        ? (j % 4 === 0 ? Qt.rgba(0.95, 0.58, 0.48, sa) : Qt.rgba(0.55, 0.94, 0.98, sa))
                        : Qt.rgba(1.0, 0.99, 0.94, sa * 1.1)
                    ctx.beginPath(); ctx.arc(sx, sy, sr, 0, Math.PI * 2); ctx.fill()
                }
            }
        }

        // Plane 2: Organic Circular Limestone & Reef Cavern Aperture
        Image {
            x: -parent.width * 0.035 - meet.px * 16 + Math.sin(depthStage.driftT) * 7
            y: -parent.height * 0.035 - meet.py * 12 + Math.cos(depthStage.driftT * 0.75) * 5
            width: parent.width * 1.07
            height: parent.height * 1.07
            source: Qt.resolvedUrl(Theme.dark ? "portal-cave-dark.webp" : "portal-cave-light.webp")
            fillMode: Image.PreserveAspectCrop
            smooth: true
            mipmap: true
        }

        // Plane 3: Midground Monumental Serif Wordmark ("SECD   OGIE", occluded by foreground corals!)
        Item {
            id: wordmarkPlane
            width: parent.width
            height: wordmarkRow.implicitHeight
            y: depthStage.heroCenterY - height * 0.50 - meet.py * 18
            x: -meet.px * 26

            property real breathScale: 1.0
            property real breathOpacity: 0.90
            SequentialAnimation on breathScale {
                running: !Theme.still && meet.visible
                loops: Animation.Infinite
                NumberAnimation { from: 0.992; to: 1.016; duration: 4800; easing.type: Easing.InOutSine }
                NumberAnimation { from: 1.016; to: 0.992; duration: 4800; easing.type: Easing.InOutSine }
            }
            SequentialAnimation on breathOpacity {
                running: !Theme.still && meet.visible
                loops: Animation.Infinite
                NumberAnimation { from: 0.84; to: 0.96; duration: 4800; easing.type: Easing.InOutSine }
                NumberAnimation { from: 0.96; to: 0.84; duration: 4800; easing.type: Easing.InOutSine }
            }

            readonly property real wordSize: Math.max(66, Math.min(meet.width * 0.118, meet.showFormDock ? 136 : 162))
            readonly property real trackPx: wordSize * 0.12
            readonly property real centerGap: Math.max(92, Math.min(meet.width * 0.125, meet.showFormDock ? 142 : 176))

            // Soft backlit halo shadow underneath wordmark for atmospheric separation
            Row {
                anchors.centerIn: parent
                anchors.verticalCenterOffset: Theme.dark ? 4 : 1
                scale: wordmarkPlane.breathScale
                opacity: Theme.dark ? 0.50 : 0.45
                spacing: 0
                Text {
                    text: "SECD"
                    font.family: Theme.displaySerif
                    font.pixelSize: wordmarkPlane.wordSize
                    font.letterSpacing: wordmarkPlane.trackPx
                    font.weight: Font.Normal
                    color: Theme.dark ? "#020A12" : "#F4FAF9"
                }
                Item { width: wordmarkPlane.centerGap; height: 1 }
                Text {
                    text: "OGIE"
                    font.family: Theme.displaySerif
                    font.pixelSize: wordmarkPlane.wordSize
                    font.letterSpacing: wordmarkPlane.trackPx
                    font.weight: Font.Normal
                    color: Theme.dark ? "#020A12" : "#F4FAF9"
                }
            }

            Row {
                id: wordmarkRow
                anchors.centerIn: parent
                scale: wordmarkPlane.breathScale
                opacity: wordmarkPlane.breathOpacity
                spacing: 0
                Text {
                    text: "SECD"
                    font.family: Theme.displaySerif
                    font.pixelSize: wordmarkPlane.wordSize
                    font.letterSpacing: wordmarkPlane.trackPx
                    font.weight: Font.Normal
                    color: Theme.dark ? Qt.rgba(0.957, 0.941, 0.910, 0.92)
                                      : Qt.rgba(0.055, 0.149, 0.180, 0.86)
                }
                Item { width: wordmarkPlane.centerGap; height: 1 }
                Text {
                    text: "OGIE"
                    font.family: Theme.displaySerif
                    font.pixelSize: wordmarkPlane.wordSize
                    font.letterSpacing: wordmarkPlane.trackPx
                    font.weight: Font.Normal
                    color: Theme.dark ? Qt.rgba(0.957, 0.941, 0.910, 0.92)
                                      : Qt.rgba(0.055, 0.149, 0.180, 0.86)
                }
            }
        }

        // Plane 4: Foreground Macro Branching Coral Reef Frame (true RGBA occlusion over SECDOGIE)
        Image {
            x: -parent.width * 0.045 - meet.px * 38 - Math.sin(depthStage.driftT + 0.7) * 8
            y: -parent.height * 0.045 - meet.py * 28 - Math.cos(depthStage.driftT * 0.8 + 0.4) * 6
            width: parent.width * 1.09
            height: parent.height * 1.09
            source: Qt.resolvedUrl(Theme.dark ? "portal-frame-dark.webp" : "portal-frame-light.webp")
            fillMode: Image.PreserveAspectCrop
            smooth: true
            mipmap: true
        }

        // Whisper top/bottom ambient edge haze so frameless navigation stays legible
        Rectangle {
            anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
            height: 112
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.dark ? Qt.rgba(0.015, 0.055, 0.095, 0.54) : Qt.rgba(0.95, 0.99, 0.98, 0.44) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }
        Rectangle {
            anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
            height: meet.showFormDock ? 290 : 210
            gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 1.0; color: Theme.dark ? Qt.rgba(0.012, 0.045, 0.082, 0.72) : Qt.rgba(0.88, 0.96, 0.96, 0.56) }
            }
        }

        // Plane 5: Center Floating Luminous Pure-Vector SecDogie Ocean Coral Core
        AbstractButton {
            id: portalCoreBtn
            visible: meet.peekMode || meet.showFormDock
            readonly property real coreSize: Math.max(118, Math.min(meet.width * 0.14, meet.showFormDock ? 142 : 178))
            width: coreSize
            height: coreSize
            x: (parent.width - width) * 0.5 - meet.px * 20
            y: depthStage.heroCenterY - height * 0.5 - meet.py * 14
            hoverEnabled: true
            scale: pressed ? 0.96 : (hovered ? 1.075 : 1.0)
            Behavior on scale { NumberAnimation { duration: Theme.still ? 0 : 260; easing.type: Easing.OutCubic } }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            Accessible.name: Theme.t("穿越珊瑚门户进入工作台", "Dive through the coral portal")
            onClicked: {
                if (meet.peekMode) meet.playDive(0, false)
                else if (meet.ready) meet.submit()
            }

            background: Canvas {
                id: coreGlowDisc
                anchors.fill: parent
                readonly property string sig: [width.toFixed(0), Theme.dark ? "d" : "l"].join("|")
                onSigChanged: if (visible) requestPaint()
                onPaint: {
                    const ctx = getContext("2d")
                    ctx.reset()
                    const r = width * 0.5
                    const g = ctx.createRadialGradient(r, r, 0, r, r, r)
                    if (Theme.dark) {
                        g.addColorStop(0.00, "rgba(5, 22, 33, 0.72)")
                        g.addColorStop(0.50, "rgba(12, 46, 60, 0.36)")
                        g.addColorStop(0.80, "rgba(3, 10, 18, 0.0)")
                    } else {
                        g.addColorStop(0.00, "rgba(255, 253, 248, 0.68)")
                        g.addColorStop(0.48, "rgba(220, 242, 243, 0.32)")
                        g.addColorStop(0.78, "rgba(255, 253, 248, 0.0)")
                    }
                    ctx.fillStyle = g
                    ctx.beginPath(); ctx.arc(r, r, r, 0, Math.PI * 2); ctx.fill()
                }
            }

            // Dual pulsing orbital rings
            Rectangle {
                anchors.fill: parent
                anchors.margins: parent.width * 0.02
                radius: width * 0.5
                color: "transparent"
                border.width: 1
                border.color: Theme.dark ? Qt.rgba(0.43, 0.78, 0.84, 0.28) : Qt.rgba(0.18, 0.42, 0.45, 0.24)
                SequentialAnimation on scale {
                    running: !Theme.still && portalCoreBtn.visible
                    loops: Animation.Infinite
                    NumberAnimation { from: 0.96; to: 1.06; duration: 3400; easing.type: Easing.InOutSine }
                    NumberAnimation { from: 1.06; to: 0.96; duration: 3400; easing.type: Easing.InOutSine }
                }
            }
            Rectangle {
                anchors.fill: parent
                anchors.margins: parent.width * 0.14
                radius: width * 0.5
                color: "transparent"
                border.width: 1
                border.color: Theme.dark ? Qt.rgba(0.90, 0.51, 0.44, 0.26) : Qt.rgba(0.76, 0.34, 0.28, 0.22)
                SequentialAnimation on opacity {
                    running: !Theme.still && portalCoreBtn.visible
                    loops: Animation.Infinite
                    NumberAnimation { from: 0.40; to: 0.90; duration: 2800; easing.type: Easing.InOutSine }
                    NumberAnimation { from: 0.90; to: 0.40; duration: 2800; easing.type: Easing.InOutSine }
                }
            }

            contentItem: Item {
                CoralMark {
                    anchors.centerIn: parent
                    width: parent.width * 0.72
                    height: parent.height * 0.72
                    halo: true
                    sheen: true
                }
            }
        }
    }

    // =========================================================================
    // Frameless Floating Top Navigation (dead-center pure vector Ocean Coral)
    // =========================================================================
    Item {
        id: portalNav
        anchors.top: parent.top
        anchors.topMargin: 16
        anchors.left: parent.left
        anchors.leftMargin: 28
        anchors.right: parent.right
        anchors.rightMargin: 28
        height: 40
        z: 20

        // Left: quick zone links in peekMode, or whisper local-first signature on first-run
        Row {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            spacing: 20

            Repeater {
                model: meet.peekMode ? [
                    { idx: 0, zh: "对话", en: "Stream" },
                    { idx: 1, zh: "脉搏", en: "Pulse" },
                    { idx: 2, zh: "设备", en: "Devices" }
                ] : []
                Text {
                    required property var modelData
                    text: Theme.t(modelData.zh, modelData.en)
                    color: linkHover.hovered ? Theme.text : Theme.soft
                    font.family: Theme.sans
                    font.pixelSize: 13
                    font.weight: Font.Medium
                    HoverHandler { id: linkHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: meet.playDive(modelData.idx, false) }
                }
            }

            Text {
                visible: !meet.peekMode
                text: Theme.t("本地优先 · 零云端明文", "Local-first · Zero cloud plaintext")
                color: Theme.soft
                font.family: Theme.sans
                font.pixelSize: 12
                font.letterSpacing: 0.4
                opacity: 0.88
            }
        }

        // Center: dead-center canonical Ocean Coral icon
        AbstractButton {
            anchors.centerIn: parent
            width: 34; height: 34
            hoverEnabled: true
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            Accessible.name: "SecDogie"
            onClicked: if (meet.peekMode) meet.playDive(0, false)
            background: Item {}
            contentItem: Item {
                CoralMark {
                    anchors.centerIn: parent
                    width: 24; height: 24
                    gradientStroke: false
                    strokeColor: Theme.text
                    thicknessScale: 1.25
                }
            }
        }

        // Right: minimal 中 / EN + Ocean Wave theme toggle
        Row {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: 14

            Row {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Text {
                    text: "中"
                    font.pixelSize: 12
                    font.weight: Theme.lang !== "en" ? Font.DemiBold : Font.Normal
                    color: Theme.lang !== "en" ? Theme.text : Theme.faint
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: P.setLanguage("zh") }
                }
                Text { text: "/"; font.pixelSize: 11; color: Theme.hairline }
                Text {
                    text: "EN"
                    font.pixelSize: 12
                    font.weight: Theme.lang === "en" ? Font.DemiBold : Font.Normal
                    color: Theme.lang === "en" ? Theme.text : Theme.faint
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: P.setLanguage("en") }
                }
            }

            AbstractButton {
                id: coverThemeBtn
                implicitWidth: themeRow.implicitWidth + 16
                implicitHeight: 30
                anchors.verticalCenter: parent.verticalCenter
                hoverEnabled: true
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                Accessible.name: Theme.t("切换深浅海潮", "Toggle theme")
                onClicked: {
                    const p = coverThemeBtn.mapToItem(null, width / 2, height / 2)
                    meet.themeRequested(!Theme.dark, p.x, p.y)
                }
                background: LiquidGlass {
                    anchors.fill: parent
                    variant: "pill"
                    radius: 15
                    shadowPad: 10
                    hovered: coverThemeBtn.hovered
                }
                contentItem: Item {
                    Row {
                        id: themeRow
                        anchors.centerIn: parent
                        spacing: 5
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            name: Theme.dark ? "sun" : "moon"
                            size: 13
                            stroke: 1.6
                            color: Theme.text
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: Theme.dark ? Theme.t("浅海", "Light") : Theme.t("深海", "Dark")
                            color: Theme.text
                            font.pixelSize: 12
                            font.weight: Font.Medium
                        }
                    }
                }
            }
        }
    }

    // =========================================================================
    // Peek Mode: Pure Frameless Bottom Whisper Entry Dock (1:1 secdogie.com)
    // =========================================================================
    Column {
        visible: meet.peekMode
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 44
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width - 64, 520)
        spacing: 16
        z: 18

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: Theme.t("在你的设备间，持续生长、主动开口的意识",
                          "A living consciousness across your own devices.")
            color: Theme.text
            font.family: Theme.serif
            font.pixelSize: 18
            font.letterSpacing: 0.6
        }

        AbstractButton {
            id: peekDiveBtn
            anchors.horizontalCenter: parent.horizontalCenter
            implicitWidth: diveRow.implicitWidth + 40
            implicitHeight: 44
            hoverEnabled: true
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            onClicked: meet.playDive(0, false)
            background: LiquidGlass {
                anchors.fill: parent
                variant: "pill"
                radius: 22
                hovered: peekDiveBtn.hovered
                warmTint: peekDiveBtn.hovered ? 0.35 : 0.0
            }
            contentItem: Item {
                Row {
                    id: diveRow
                    anchors.centerIn: parent
                    spacing: 8
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: Theme.t("潜入工作台", "Enter workspace")
                        color: Theme.text
                        font.pixelSize: 14
                        font.weight: Font.Medium
                        font.letterSpacing: 0.4
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "→"
                        color: Theme.coral
                        font.pixelSize: 15
                        font.weight: Font.Medium
                    }
                }
            }
        }
    }

    // =========================================================================
    // Phase 0 (First Run): Airy Liquid Glass Registration Dock under the Portal
    // =========================================================================
    Item {
        id: regDock
        visible: meet.showFormDock
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Math.max(20, Math.min(38, parent.height * 0.045))
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width - 48, 560)
        implicitHeight: regCol.implicitHeight + 36
        height: implicitHeight
        z: 18

        LiquidGlass {
            anchors.fill: parent
            variant: "strong"
            radius: 26
            shadowPad: 24
        }

        Column {
            id: regCol
            x: 28
            y: 18
            width: parent.width - 56
            spacing: 11

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: Theme.t("在你的设备间，持续生长、主动开口的意识",
                              "A living consciousness across your own devices.")
                color: Theme.text
                font.family: Theme.serif
                font.pixelSize: 15
                font.letterSpacing: 0.3
            }

            // Username + passphrase inputs (kept immediately visible with preserved objectNames)
            CoverField {
                id: name
                objectName: "name"
                width: parent.width
                label: Theme.t("用户名称", "Username")
                hint: Theme.t("怎么称呼你（如：小王）", "What should I call you?")
            }

            Grid {
                width: parent.width
                columns: meet.wideForm ? 2 : 1
                columnSpacing: 16
                rowSpacing: 8

                CoverField {
                    id: pass1
                    objectName: "pass1"
                    width: meet.wideForm ? (parent.width - 16) * 0.5 : parent.width
                    label: Theme.t("本地签名口令", "Signing passphrase")
                    hint: Theme.t("至少 8 位 · 仅存本机", "At least 8 chars · local only")
                    secret: true
                    revealable: true
                }

                CoverField {
                    id: pass2
                    objectName: "pass2"
                    width: meet.wideForm ? (parent.width - 16) * 0.5 : parent.width
                    label: Theme.t("确认口令", "Confirm passphrase")
                    hint: Theme.t("再输入一次口令", "Repeat passphrase")
                    secret: true
                    onAccepted: meet.submit()
                }
            }

            Row {
                width: parent.width
                spacing: 12

                Text {
                    width: parent.width - enterBtn.width - 12
                    anchors.verticalCenter: parent.verticalCenter
                    wrapMode: Text.Wrap
                    font.pixelSize: 11
                    color: (P.feedback || "").length > 0 ? Theme.coral
                           : (pass2.text.length > 0 && !meet.same ? Theme.coral : Theme.faint)
                    text: (P.feedback || "").length > 0 ? P.feedback
                          : (pass1.text.length > 0 && !meet.longEnough
                             ? Theme.t("口令还需至少 " + (8 - pass1.text.length) + " 位",
                                       (8 - pass1.text.length) + " more chars needed")
                             : (pass2.text.length > 0 && !meet.same
                                ? Theme.t("两次输入的口令不一致", "Passphrases do not match")
                                : (meet.ready
                                   ? Theme.t("已就绪 · 生成本机 Ed25519 钥匙并潜入", "Ready · seal local Ed25519 keys")
                                   : Theme.t("无云端账号 · 钥匙由口令加密存于本机", "No cloud account · encrypted locally"))))
                }

                AbstractButton {
                    id: enterBtn
                    objectName: "coverRegisterBtn"
                    implicitWidth: Math.max(196, enterRow.implicitWidth + 30)
                    implicitHeight: 38
                    enabled: meet.ready
                    hoverEnabled: true
                    HoverHandler { cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
                    onClicked: meet.submit()
                    Accessible.name: Theme.t("注册并进入 ALI 主动对话流", "Register and enter dialogue stream")

                    background: Rectangle {
                        radius: 19
                        color: enterBtn.enabled
                               ? (enterBtn.hovered ? Qt.lighter(Theme.coral, 1.07) : Theme.coral)
                               : Theme.wash
                        border.width: 1
                        border.color: enterBtn.enabled
                                      ? Qt.rgba(1, 1, 1, 0.34)
                                      : Theme.hairline
                        Behavior on color { ColorAnimation { duration: 160 } }
                    }
                    contentItem: Item {
                        Row {
                            id: enterRow
                            anchors.centerIn: parent
                            spacing: 7
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: Theme.t("进入主动对话流", "Enter ALI Stream")
                                color: enterBtn.enabled ? "#FFFDF9" : Theme.faint
                                font.family: Theme.sans
                                font.pixelSize: 13
                                font.weight: Font.Medium
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: "→"
                                color: enterBtn.enabled ? "#FFFDF9" : Theme.faint
                                font.pixelSize: 14
                            }
                        }
                    }
                }
            }
        }
    }

    // =========================================================================
    // Phase 1: Generating Local Ed25519 Keys
    // =========================================================================
    Item {
        visible: !meet.peekMode && meet.phase === "making"
        anchors.centerIn: parent
        width: Math.min(parent.width - 64, 420)
        height: makingCol.implicitHeight + 56
        z: 20

        LiquidGlass {
            anchors.fill: parent
            variant: "strong"
            radius: 28
            shadowPad: 28
        }

        Column {
            id: makingCol
            anchors.centerIn: parent
            width: parent.width - 56
            spacing: 16

            CoralMark {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 72; height: 72
                halo: true; sheen: true
                SequentialAnimation on opacity {
                    running: !Theme.still && meet.phase === "making"
                    loops: Animation.Infinite
                    NumberAnimation { from: 0.48; to: 1.0; duration: 900; easing.type: Easing.InOutSine }
                    NumberAnimation { from: 1.0; to: 0.48; duration: 900; easing.type: Easing.InOutSine }
                }
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: Theme.t("正在生成你的本机身份…", "Creating your local identity…")
                color: Theme.text
                font.family: Theme.serif
                font.pixelSize: 22
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: Theme.t("正在用你的口令把 Ed25519 签名钥匙锁在这台设备上，请稍候片刻。",
                              "Sealing your Ed25519 signing key with your passphrase on this device.")
                color: Theme.faint
                font.pixelSize: 13
                lineHeight: 1.55
            }
        }
    }

    // =========================================================================
    // Phase 2: Keys Ready (copyable DIDs + dive into workspace or optional advisor)
    // =========================================================================
    Item {
        visible: !meet.peekMode && meet.phase === "ready" && !meet.configureAdvisor
        anchors.centerIn: parent
        width: Math.min(parent.width - 64, 460)
        height: readyCol.implicitHeight + 52
        z: 20

        LiquidGlass {
            anchors.fill: parent
            variant: "strong"
            radius: 28
            shadowPad: 28
        }

        Column {
            id: readyCol
            anchors.centerIn: parent
            width: parent.width - 56
            spacing: 14

            CoralMark {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 56; height: 56
                halo: true; sheen: true
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: P.you ? Theme.t("欢迎，", "Welcome, ") + P.you + Theme.t("。", ".")
                            : Theme.t("身份已就绪。", "Identity ready.")
                color: Theme.text
                font.family: Theme.serif
                font.pixelSize: 24
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: Theme.t("三把 Ed25519 钥匙已保存在本机，点一下可复制。",
                              "Your three Ed25519 keys stay on this device; click any to copy.")
                color: Theme.faint
                font.pixelSize: 12
            }
            Column {
                width: parent.width
                spacing: 2
                Fact { width: parent.width; labelWidth: 96; label: Theme.t("节点钥匙", "Node DID"); value: (P.keys || {}).node || "" }
                Fact { width: parent.width; labelWidth: 96; label: Theme.t("对话钥匙", "App DID"); value: (P.keys || {}).app || "" }
                Fact { width: parent.width; labelWidth: 96; label: Theme.t("签名钥匙", "Operator DID"); value: (P.keys || {}).operator || "" }
            }
            Item { width: 1; height: 4 }
            AbstractButton {
                id: openSecBtn
                width: Math.min(parent.width, 260)
                height: 42
                anchors.horizontalCenter: parent.horizontalCenter
                hoverEnabled: true
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                onClicked: meet.playDive(0, true)
                background: Rectangle {
                    radius: 21
                    color: openSecBtn.hovered ? Qt.lighter(Theme.coral, 1.07) : Theme.coral
                    border.color: Qt.rgba(1, 1, 1, 0.32)
                }
                contentItem: Item {
                    Row {
                        anchors.centerIn: parent
                        spacing: 7
                        Text {
                            text: Theme.t("潜入 SecDogie", "Open SecDogie")
                            color: "#FFFDF9"; font.pixelSize: 14; font.weight: Font.Medium
                        }
                        Text { text: "→"; color: "#FFFDF9"; font.pixelSize: 14 }
                    }
                }
            }
            Link {
                anchors.horizontalCenter: parent.horizontalCenter
                text: Theme.t("顺便填入外部 AI 顾问 Key（可选）", "Add optional external AI advisor key")
                onClicked: meet.configureAdvisor = true
            }
        }
    }

    // =========================================================================
    // Phase 3: Optional External AI Advisor Key Setup (preserved objectName)
    // =========================================================================
    Item {
        visible: !meet.peekMode && meet.phase === "ready" && meet.configureAdvisor
        anchors.centerIn: parent
        width: Math.min(parent.width - 64, 480)
        height: Math.min(parent.height - 110, advCol.implicitHeight + 56)
        z: 20

        LiquidGlass {
            anchors.fill: parent
            variant: "strong"
            radius: 28
            shadowPad: 28
        }

        Flickable {
            id: advisor
            objectName: "onboardingAdvisor"
            anchors.fill: parent
            anchors.margins: 28
            contentWidth: width
            contentHeight: advCol.implicitHeight
            clip: true

            Column {
                id: advCol
                width: parent.width
                spacing: 12

                Text {
                    width: parent.width
                    text: Theme.t("连接可选 AI 顾问", "Optional AI Advisor")
                    color: Theme.text
                    font.family: Theme.serif
                    font.pixelSize: 22
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: Theme.t("钥匙仅保存在本机 0600 文件中，从不上传；随时可跳过或断开。",
                                  "Stored only in a local 0600 file; skip or remove anytime.")
                    color: Theme.faint
                    font.pixelSize: 12
                    lineHeight: 1.5
                }
                Row {
                    spacing: 10
                    Repeater {
                        model: [["anthropic", "Anthropic"], ["openai", "OpenAI 兼容"]]
                        AbstractButton {
                            required property var modelData
                            readonly property bool active: meet.advisorProvider === modelData[0]
                            implicitHeight: 28
                            implicitWidth: provLbl.implicitWidth + 18
                            hoverEnabled: true
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            onClicked: meet.advisorProvider = modelData[0]
                            background: Rectangle {
                                radius: 14
                                color: active ? Theme.coralSoft : Theme.wash
                                border.color: active ? Theme.coral : Theme.hairline
                                border.width: 1
                            }
                            contentItem: Text {
                                id: provLbl
                                anchors.centerIn: parent
                                text: modelData[1]
                                color: active ? Theme.coral : Theme.soft
                                font.pixelSize: 12
                                font.weight: active ? Font.Medium : Font.Normal
                            }
                        }
                    }
                }
                CoverField {
                    id: advisorKey
                    objectName: "advisorKey"
                    width: parent.width
                    label: "API Key"
                    hint: meet.advisorProvider === "anthropic" ? "sk-ant-..." : "sk-..."
                    secret: true
                    revealable: true
                }
                CoverField {
                    id: advisorBase
                    width: parent.width
                    label: Theme.t("Base URL（可选）", "Base URL (optional)")
                    hint: meet.advisorProvider === "anthropic" ? "https://api.anthropic.com" : "https://api.openai.com/v1"
                }
                CoverField {
                    id: advisorModel
                    width: parent.width
                    label: Theme.t("模型名称（可选）", "Model name (optional)")
                    hint: meet.advisorProvider === "anthropic" ? "claude-sonnet-4-20250514" : "gpt-4o-mini"
                }
                Text {
                    width: parent.width
                    visible: ((P.thinker || {}).note || "").length > 0
                    text: (P.thinker || {}).note || ""
                    color: (P.thinker || {}).on ? Theme.good : Theme.coral
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                Row {
                    width: parent.width
                    spacing: 12
                    Pill {
                        width: (parent.width - 12) / 2
                        primary: false
                        enabled: advisorKey.text.trim().length > 0 && !P.working
                        text: P.working ? Theme.t("测通中…", "Testing…") : Theme.t("一键测通", "Test key")
                        onClicked: P.saveAndTestThinker(meet.advisorProvider, advisorModel.text, advisorBase.text, advisorKey.text)
                    }
                    Pill {
                        width: (parent.width - 12) / 2
                        primary: true
                        tint: Theme.coral
                        text: Theme.t("保存并开始", "Save & open")
                        onClicked: {
                            if (advisorKey.text.trim().length > 0)
                                P.setThinker(meet.advisorProvider, advisorModel.text, advisorBase.text, advisorKey.text)
                            P.finishOnboarding()
                        }
                    }
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 24
                    Link { text: Theme.t("返回钥匙", "Back"); onClicked: meet.configureAdvisor = false }
                    Link { text: Theme.t("先跳过", "Skip"); onClicked: P.finishOnboarding() }
                }
            }
        }
    }
}
