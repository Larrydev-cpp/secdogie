// Tidal Coral sun/moon pill switch triggering the Ocean Wave transition.
import QtQuick
import QtQuick.Controls
import "."

AbstractButton {
    id: sw
    property bool dark: Theme.dark
    signal chosen(bool dark, real x, real y)

    implicitWidth: 68
    implicitHeight: 34
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.role: Accessible.CheckBox
    Accessible.checkable: true
    Accessible.checked: sw.dark
    Accessible.name: Theme.t("切换深海夜潮 / 浅海晨光", "Toggle Night Tide / Morning Tide")
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    Keys.onSpacePressed: sw.animateClick()
    Keys.onReturnPressed: sw.animateClick()

    onClicked: {
        const p = knob.mapToItem(null, knob.width / 2, knob.height / 2)
        chosen(!sw.dark, p.x, p.y)
    }

    component Glyph: Canvas {
        property bool moon: false
        property color ink: Theme.soft
        width: 14; height: 14
        onInkChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            ctx.fillStyle = ink
            ctx.strokeStyle = ink
            if (moon) {
                ctx.beginPath(); ctx.arc(7, 7, 5.5, 0, Math.PI * 2); ctx.fill()
                ctx.globalCompositeOperation = "destination-out"
                ctx.beginPath(); ctx.arc(9.8, 4.8, 4.7, 0, Math.PI * 2); ctx.fill()
            } else {
                ctx.beginPath(); ctx.arc(7, 7, 2.8, 0, Math.PI * 2); ctx.fill()
                ctx.lineWidth = 1.4; ctx.lineCap = "round"
                for (let i = 0; i < 8; i++) {
                    const a = i * Math.PI / 4
                    ctx.beginPath()
                    ctx.moveTo(7 + Math.cos(a) * 4.7, 7 + Math.sin(a) * 4.7)
                    ctx.lineTo(7 + Math.cos(a) * 6.3, 7 + Math.sin(a) * 6.3)
                    ctx.stroke()
                }
            }
        }
    }

    background: Rectangle {
        radius: height / 2
        color: sw.dark ? "#1A2433" : "#EFE8DC"
        border.color: sw.visualFocus ? Theme.focus : Theme.hairline
        border.width: sw.visualFocus ? 2 : 1
    }
    contentItem: Item {
        Glyph { x: 9; anchors.verticalCenter: parent.verticalCenter; moon: false
                ink: sw.dark ? Theme.faint : Theme.sealText; z: 2 }
        Glyph { x: parent.width - 23; anchors.verticalCenter: parent.verticalCenter; moon: true
                ink: sw.dark ? "#1B0E0C" : Theme.faint; z: 2 }
        Rectangle {
            id: knob
            width: 28; height: 28; radius: 14
            anchors.verticalCenter: parent.verticalCenter
            x: sw.dark ? parent.width - width - 3 : 3
            color: Theme.coral
            Behavior on x { NumberAnimation { duration: Theme.still ? 0 : 240; easing.type: Easing.OutCubic } }
        }
    }
}
