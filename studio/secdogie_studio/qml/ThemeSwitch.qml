// Minimal editorial monochrome sun/moon toggle triggering the Ocean Wave transition.
import QtQuick
import QtQuick.Controls
import "."

AbstractButton {
    id: sw
    property bool dark: Theme.dark
    signal chosen(bool dark, real x, real y)

    implicitWidth: 32
    implicitHeight: 32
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

    background: Rectangle {
        radius: 16
        color: sw.hovered ? Theme.wash : "transparent"
        border.color: sw.visualFocus ? Theme.focus : "transparent"
        border.width: sw.visualFocus ? 2 : 0
    }
    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: sw.dark ? "sun" : "moon"
            size: 16
            stroke: 1.5
            color: sw.hovered ? Theme.text : Theme.soft
        }
    }
}
