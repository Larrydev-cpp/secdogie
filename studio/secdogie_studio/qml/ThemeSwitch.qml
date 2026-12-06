// Circular Liquid Glass sun/moon toggle triggering the Ocean Wave transition.
import QtQuick
import QtQuick.Controls
import "."

AbstractButton {
    id: sw
    property bool dark: Theme.dark
    property bool glassChrome: true
    signal chosen(bool dark, real x, real y)

    implicitWidth: glassChrome ? 40 : 32
    implicitHeight: glassChrome ? 40 : 32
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
        const p = sw.mapToItem(null, sw.width / 2, sw.height / 2)
        chosen(!sw.dark, p.x, p.y)
    }

    background: Item {
        LiquidGlass {
            visible: sw.glassChrome
            anchors.fill: parent
            variant: "pill"
            radius: width * 0.5
            shadowPad: 14
            hovered: sw.hovered
            focusedRim: sw.visualFocus
        }
        Rectangle {
            visible: !sw.glassChrome
            anchors.fill: parent
            radius: width * 0.5
            color: sw.hovered ? Theme.wash : "transparent"
            border.color: sw.visualFocus ? Theme.focus : "transparent"
            border.width: sw.visualFocus ? 2 : 0
        }
    }
    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: sw.dark ? "sun" : "moon"
            size: 16
            stroke: 1.65
            color: sw.hovered ? Theme.text : Theme.soft
        }
    }
}
