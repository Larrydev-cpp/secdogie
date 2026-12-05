// Tidal Coral editorial book-spread cover & one-step local Ed25519 registration.
// Matches secdogie_site_preview.html 1:1 with visible username + passphrase inputs
// directly on the left cream page and garden-oil.jpg with torn deckle seam on the right.
// Strictly passive focus handling (no focus stealing).
import QtQuick
import QtQuick.Controls
import "."

Item {
    id: meet
    signal themeRequested(bool dark, real x, real y)

    property bool configureAdvisor: false
    property string advisorProvider: "anthropic"
    property bool showPass: false
    readonly property string phase: P.onboarding || ""
    readonly property bool longEnough: pass1.text.length >= 8
    readonly property bool same: pass2.text.length > 0 && pass1.text === pass2.text
    readonly property bool ready: longEnough && same && !P.working
    readonly property bool wideSpread: width >= 780

    function submit() {
        if (ready) P.welcome(pass1.text, pass2.text, name.text)
    }

    // Top-right whisper-quiet pill (moon/sun | 中 / EN) matching preview cover
    Rectangle {
        id: topUtility
        anchors.top: parent.top
        anchors.topMargin: 22
        anchors.right: parent.right
        anchors.rightMargin: 26
        height: 36
        width: utilRow.implicitWidth + 24
        radius: 18
        z: 10
        color: Theme.dark ? Qt.rgba(0.08, 0.12, 0.17, 0.82) : Qt.rgba(1.0, 0.992, 0.976, 0.88)
        border.color: Theme.hairline
        border.width: 1

        Row {
            id: utilRow
            anchors.centerIn: parent
            spacing: 10

            AbstractButton {
                id: coverThemeBtn
                implicitWidth: 26; implicitHeight: 26
                anchors.verticalCenter: parent.verticalCenter
                hoverEnabled: true
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                Accessible.name: Theme.t("切换深浅海潮", "Toggle theme")
                onClicked: {
                    const p = coverThemeBtn.mapToItem(null, width / 2, height / 2)
                    meet.themeRequested(!Theme.dark, p.x, p.y)
                }
                background: Rectangle {
                    radius: 13
                    color: parent.hovered ? Theme.wash : "transparent"
                }
                contentItem: Item {
                    Icon {
                        anchors.centerIn: parent
                        name: Theme.dark ? "sun" : "moon"
                        size: 14
                        stroke: 1.5
                        color: Theme.soft
                    }
                }
            }

            Rectangle {
                width: 1; height: 14
                anchors.verticalCenter: parent.verticalCenter
                color: Theme.hairline
            }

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
        }
    }

    // Minimal hairline-underlined field matching the editorial cover grammar
    component CoverField: Item {
        id: cf
        property alias text: input.text
        property string hint: ""
        property string label: ""
        property bool secret: false
        property bool revealable: false
        property bool revealed: false
        signal accepted()

        implicitHeight: label.length > 0 ? 48 : 38
        Column {
            anchors.fill: parent
            spacing: 2
            Text {
                visible: cf.label.length > 0
                text: cf.label
                color: Theme.faint
                font.family: Theme.sans
                font.pixelSize: 11
                font.letterSpacing: 0.4
            }
            Item {
                width: parent.width
                height: 32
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
                    font.pixelSize: 14
                    echoMode: (cf.secret && !cf.revealed) ? TextInput.Password : TextInput.Normal
                    clip: true
                    onAccepted: cf.accepted()
                    Accessible.name: cf.label || cf.hint
                }
                Text {
                    visible: input.text.length === 0
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: cf.hint
                    color: Theme.faint
                    font.family: Theme.sans
                    font.pixelSize: 13
                    opacity: 0.78
                }
                AbstractButton {
                    id: eyeBtn
                    visible: cf.revealable
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: 24; height: 24
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: cf.revealed = !cf.revealed
                    background: Item {}
                    contentItem: Item {
                        Icon {
                            anchors.centerIn: parent
                            name: cf.revealed ? "eyeOff" : "eye"
                            size: 14
                            stroke: 1.4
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

    // Soft ambient book-spread drop shadow (layered translucent plates, zero shaders)
    Repeater {
        model: [
            { pad: 22, dy: 18, alpha: Theme.dark ? 0.30 : 0.045, r: 40 },
            { pad: 10, dy: 9,  alpha: Theme.dark ? 0.24 : 0.050, r: 32 },
            { pad: 2,  dy: 3,  alpha: Theme.dark ? 0.20 : 0.045, r: 27 }
        ]
        Rectangle {
            required property var modelData
            x: spread.x - modelData.pad
            y: spread.y - modelData.pad + modelData.dy
            width: spread.width + modelData.pad * 2
            height: spread.height + modelData.pad * 2
            radius: modelData.r
            color: Qt.rgba(0.11, 0.09, 0.07, modelData.alpha)
        }
    }

    // Main Book-Spread Container
    Rectangle {
        id: spread
        width: Math.min(parent.width - 72, meet.wideSpread ? 960 : 500)
        height: Math.min(parent.height - 96, 600)
        anchors.centerIn: parent
        radius: 26
        color: Theme.dark ? "#111924" : "#FFFDF9"
        border.color: Theme.dark ? Qt.rgba(1, 1, 1, 0.07) : Qt.rgba(0.18, 0.14, 0.10, 0.06)
        border.width: 1
        clip: true

        // ---- Left Cream Page: Editorial Title + Coral Aura + Registration ----
        Item {
            id: leftPage
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            width: meet.wideSpread ? Math.round(parent.width * 0.505) : parent.width

            // Phase 0: Direct book-spread cover with username & one-step registration
            Flickable {
                visible: meet.phase !== "making" && meet.phase !== "ready"
                anchors.fill: parent
                anchors.leftMargin: 46
                anchors.rightMargin: 46
                anchors.topMargin: 36
                anchors.bottomMargin: 28
                contentWidth: width
                contentHeight: coverCol.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                Column {
                    id: coverCol
                    width: parent.width
                    spacing: 14

                    // Editorial serif headline (matches ref_preview_cover.png)
                    Text {
                        width: parent.width
                        text: Theme.t("在你的设备间，\n持续生长、主动开口的意识",
                                      "A living consciousness\nacross your own devices.")
                        color: Theme.text
                        font.family: Theme.serif
                        font.pixelSize: 25
                        font.weight: Font.Normal
                        lineHeight: 1.32
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                    }

                    // Soft Ocean Coral aura emblem (peach + coastal aqua radial wash)
                    Item {
                        width: 112
                        height: 108
                        anchors.horizontalCenter: parent.horizontalCenter

                        Canvas {
                            id: auraCanvas
                            anchors.fill: parent
                            onPaint: {
                                const ctx = getContext("2d")
                                ctx.reset()
                                const g1 = ctx.createRadialGradient(42, 50, 2, 42, 50, 48)
                                g1.addColorStop(0, Theme.dark ? "rgba(86, 152, 168, 0.22)" : "rgba(155, 206, 214, 0.30)")
                                g1.addColorStop(1, "rgba(155, 206, 214, 0)")
                                ctx.fillStyle = g1
                                ctx.fillRect(0, 0, width, height)

                                const g2 = ctx.createRadialGradient(70, 58, 2, 70, 58, 50)
                                g2.addColorStop(0, Theme.dark ? "rgba(217, 114, 96, 0.28)" : "rgba(235, 164, 146, 0.36)")
                                g2.addColorStop(1, "rgba(235, 164, 146, 0)")
                                ctx.fillStyle = g2
                                ctx.fillRect(0, 0, width, height)
                            }
                            Connections {
                                target: Theme
                                function onDarkChanged() { auraCanvas.requestPaint() }
                            }
                        }

                        Canvas {
                            id: coralStemCanvas
                            anchors.centerIn: parent
                            width: 82; height: 82
                            onPaint: {
                                const ctx = getContext("2d")
                                ctx.reset()
                                const s = width / 512.0
                                ctx.scale(s, s)
                                ctx.lineCap = "round"
                                ctx.lineJoin = "round"
                                const grad = ctx.createLinearGradient(118, 394, 396, 114)
                                grad.addColorStop(0, Theme.dark ? "#C45D4D" : "#9E4237")
                                grad.addColorStop(0.55, Theme.dark ? "#E07D6B" : "#C65A4B")
                                grad.addColorStop(1, Theme.dark ? "#F0A493" : "#DE8A7A")
                                ctx.strokeStyle = grad
                                // Main diagonal coral stem: M 118 394 Q 230 290 338 116
                                ctx.lineWidth = 22
                                ctx.beginPath(); ctx.moveTo(118, 394); ctx.quadraticCurveTo(230, 290, 338, 116); ctx.stroke()
                                // Branch 1
                                ctx.lineWidth = 15
                                ctx.beginPath(); ctx.moveTo(188.6, 322.8); ctx.bezierCurveTo(180, 272, 156, 228, 118, 200); ctx.stroke()
                                // Branch 2
                                ctx.beginPath(); ctx.moveTo(229, 272.5); ctx.bezierCurveTo(240, 210, 230, 158, 202, 112); ctx.stroke()
                                // Branch 3
                                ctx.lineWidth = 14
                                ctx.beginPath(); ctx.moveTo(281.9, 200.4); ctx.bezierCurveTo(322, 179, 362, 157, 396, 131); ctx.stroke()
                                // Branch 4
                                ctx.beginPath(); ctx.moveTo(250.9, 244.6); ctx.bezierCurveTo(302, 249, 354, 240, 400, 216); ctx.stroke()
                                // Branch 5
                                ctx.lineWidth = 15
                                ctx.beginPath(); ctx.moveTo(229, 272.5); ctx.bezierCurveTo(262, 338, 312, 374, 384, 374); ctx.stroke()
                            }
                            Connections {
                                target: Theme
                                function onDarkChanged() { coralStemCanvas.requestPaint() }
                            }
                        }
                    }

                    // Visible Username + One-step Local Ed25519 Registration Form
                    Column {
                        width: Math.min(parent.width, 300)
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 10

                        CoverField {
                            id: name
                            objectName: "name"
                            width: parent.width
                            label: Theme.t("用户名称", "Username")
                            hint: Theme.t("怎么称呼你（如：小王）", "What should I call you?")
                        }

                        CoverField {
                            id: pass1
                            objectName: "pass1"
                            width: parent.width
                            label: Theme.t("本地签名口令", "Signing passphrase")
                            hint: Theme.t("至少 8 位 · 仅存本机", "At least 8 characters · local only")
                            secret: true
                            revealable: true
                        }

                        CoverField {
                            id: pass2
                            objectName: "pass2"
                            width: parent.width
                            label: Theme.t("确认口令", "Confirm passphrase")
                            hint: Theme.t("再输入一次口令", "Enter the same passphrase")
                            secret: true
                            onAccepted: meet.submit()
                        }

                        // Compact status / validation cue
                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.Wrap
                            font.pixelSize: 11
                            color: (P.feedback || "").length > 0 ? Theme.coral
                                   : (pass2.text.length > 0 && !meet.same ? Theme.coral : Theme.faint)
                            text: (P.feedback || "").length > 0 ? P.feedback
                                  : (pass1.text.length > 0 && !meet.longEnough
                                     ? Theme.t("口令还需至少 " + (8 - pass1.text.length) + " 位",
                                               (8 - pass1.text.length) + " more characters needed")
                                     : (pass2.text.length > 0 && !meet.same
                                        ? Theme.t("两次输入的口令不一致", "Passphrases do not match")
                                        : (meet.ready
                                           ? Theme.t("已就绪 · 点击下方生成本机身份并进入", "Ready · register local identity")
                                           : Theme.t("无云端账号 · 钥匙由口令加密存于本机", "Zero cloud account · encrypted locally"))))
                        }

                        Item { width: 1; height: 2 }

                        // Signature hairline CTA matching ref_preview_cover.png
                        AbstractButton {
                            id: enterBtn
                            objectName: "coverRegisterBtn"
                            width: parent.width
                            height: 40
                            enabled: meet.ready
                            hoverEnabled: true
                            HoverHandler { cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
                            onClicked: meet.submit()
                            Accessible.name: Theme.t("注册并进入 ALI 主动对话流", "Register and enter dialogue stream")

                            background: Item {
                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.bottom: parent.bottom
                                    height: enterBtn.hovered && enterBtn.enabled ? 1.5 : 1
                                    color: enterBtn.enabled ? Theme.text : Theme.hairline
                                    opacity: enterBtn.enabled ? (enterBtn.hovered ? 1.0 : 0.78) : 0.65
                                }
                            }
                            contentItem: Row {
                                anchors.centerIn: parent
                                spacing: 7
                                Image {
                                    width: 14; height: 14
                                    anchors.verticalCenter: parent.verticalCenter
                                    source: Qt.resolvedUrl("coral-icon.png")
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
                                    opacity: enterBtn.enabled ? 1.0 : 0.45
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: Theme.t("进入 ALI 主动对话流", "Enter ALI Dialogue Stream")
                                    color: enterBtn.enabled ? Theme.text : Theme.faint
                                    font.family: Theme.sans
                                    font.pixelSize: 14
                                    font.weight: Font.Medium
                                    font.letterSpacing: 0.3
                                }
                            }
                        }
                    }

                    // Quiet gallery colophon
                    Text {
                        width: parent.width
                        topPadding: 6
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        color: Theme.faint
                        font.pixelSize: 11
                        lineHeight: 1.6
                        text: Theme.t("关闭窗口后它仍在你的设备间安静自省与固化记忆，\n并在发现真正值得告诉你的事时，轻声先开口。",
                                      "Keeps evolving quietly across your devices after closing,\nand speaks softly only when something matters.")
                    }
                }
            }

            // Phase 1: Generating local Ed25519 keys
            Column {
                visible: meet.phase === "making"
                anchors.centerIn: parent
                width: parent.width - 80
                spacing: 18

                Image {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 68; height: 68
                    source: Qt.resolvedUrl("coral-icon.png")
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    SequentialAnimation on opacity {
                        running: !Theme.still && meet.phase === "making"
                        loops: Animation.Infinite
                        NumberAnimation { from: 0.45; to: 1.0; duration: 900; easing.type: Easing.InOutSine }
                        NumberAnimation { from: 1.0; to: 0.45; duration: 900; easing.type: Easing.InOutSine }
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
                    text: Theme.t("正在用你的口令把签名钥匙锁在这台设备上，请稍候片刻。",
                                  "Sealing your Ed25519 signing key with your passphrase on this device.")
                    color: Theme.faint
                    font.pixelSize: 13
                    lineHeight: 1.55
                }
            }

            // Phase 2: Keys ready (copyable DIDs + enter or optional advisor)
            Column {
                visible: meet.phase === "ready" && !meet.configureAdvisor
                anchors.centerIn: parent
                width: parent.width - 80
                spacing: 16

                Image {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 52; height: 52
                    source: Qt.resolvedUrl("coral-icon.png")
                    fillMode: Image.PreserveAspectFit
                    smooth: true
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
                    width: Math.min(parent.width, 280)
                    height: 40
                    anchors.horizontalCenter: parent.horizontalCenter
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    onClicked: P.finishOnboarding()
                    background: Item {
                        Rectangle {
                            anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                            height: parent.hovered ? 1.5 : 1
                            color: Theme.text
                        }
                    }
                    contentItem: Row {
                        anchors.centerIn: parent
                        spacing: 7
                        Image { width: 14; height: 14; source: Qt.resolvedUrl("coral-icon.png"); fillMode: Image.PreserveAspectFit; smooth: true }
                        Text {
                            text: Theme.t("开始使用 SecDogie", "Open SecDogie")
                            color: Theme.text; font.pixelSize: 14; font.weight: Font.Medium
                        }
                    }
                }
                Link {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Theme.t("顺便填入外部 AI 顾问 Key（可选）", "Add optional external AI advisor key")
                    onClicked: meet.configureAdvisor = true
                }
            }

            // Phase 3: Optional external AI advisor key setup (preserved objectName)
            Flickable {
                id: advisor
                objectName: "onboardingAdvisor"
                visible: meet.phase === "ready" && meet.configureAdvisor
                anchors.fill: parent
                anchors.margins: 40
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
                        spacing: 12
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
                                    color: active ? Theme.coralSoft : "transparent"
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

        // ---- Right Full-Bleed Botanical Oil Page + Torn Deckle Seam ----
        Item {
            id: rightPage
            visible: meet.wideSpread
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.left: leftPage.right
            anchors.right: parent.right
            clip: true

            Image {
                anchors.fill: parent
                source: Qt.resolvedUrl("garden-oil.jpg")
                fillMode: Image.PreserveAspectCrop
                smooth: true
                mipmap: true
            }

            // Subtle dark-mode nocturnal glaze over painting so it harmonizes with night tide
            Rectangle {
                anchors.fill: parent
                color: Theme.dark ? Qt.rgba(0.05, 0.08, 0.14, 0.34) : "transparent"
            }

            // Torn hand-cut paper deckle edge along the center book seam
            Canvas {
                id: deckleSeam
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                width: 18
                onHeightChanged: requestPaint()
                onPaint: {
                    const ctx = getContext("2d")
                    ctx.reset()
                    const paper = Theme.dark ? "#111924" : "#FFFDF9"
                    const shadow = Theme.dark ? "rgba(0,0,0,0.45)" : "rgba(44,36,28,0.12)"
                    // Subtle right-side paper cast shadow
                    ctx.beginPath()
                    ctx.moveTo(0, 0)
                    for (let y = 0; y <= height; y += 7) {
                        const jag = Math.sin(y * 0.17) * 2.1 + Math.cos(y * 0.43) * 1.4 + Math.sin(y * 0.055) * 1.2
                        ctx.lineTo(7.5 + jag, y)
                    }
                    ctx.lineTo(0, height)
                    ctx.closePath()
                    ctx.fillStyle = shadow
                    ctx.fill()

                    // Crisp torn cream edge overlapping the painting
                    ctx.beginPath()
                    ctx.moveTo(0, 0)
                    for (let y = 0; y <= height; y += 7) {
                        const jag = Math.sin(y * 0.17) * 2.1 + Math.cos(y * 0.43) * 1.4 + Math.sin(y * 0.055) * 1.2
                        ctx.lineTo(5.2 + jag, y)
                    }
                    ctx.lineTo(0, height)
                    ctx.closePath()
                    ctx.fillStyle = paper
                    ctx.fill()
                }
                Connections {
                    target: Theme
                    function onDarkChanged() { deckleSeam.requestPaint() }
                }
            }

            // Soft corner mask for right corners so image respects parent radius: 26 without Qt5Compat
            Canvas {
                id: cornerMask
                anchors.fill: parent
                onWidthChanged: cornerMask.requestPaint()
                onHeightChanged: cornerMask.requestPaint()
                onPaint: {
                    const ctx = getContext("2d")
                    ctx.reset()
                    const r = 26
                    ctx.fillStyle = Theme.dark ? "#0C131C" : "#F6EFE7"
                    // Top-right corner
                    ctx.beginPath()
                    ctx.moveTo(width - r, 0); ctx.lineTo(width, 0); ctx.lineTo(width, r)
                    ctx.arc(width - r, r, r, 0, -Math.PI / 2, true)
                    ctx.closePath(); ctx.fill()
                    // Bottom-right corner
                    ctx.beginPath()
                    ctx.moveTo(width, height - r); ctx.lineTo(width, height); ctx.lineTo(width - r, height)
                    ctx.arc(width - r, height - r, r, Math.PI / 2, 0, true)
                    ctx.closePath(); ctx.fill()
                }
                Connections {
                    target: Theme
                    function onDarkChanged() { cornerMask.requestPaint() }
                }
            }
        }
    }
}
