// A raised Liquid Glass group panel for related controls.
import QtQuick
import "."

Item {
    id: panel
    default property alias content: column.data
    property alias spacing: column.spacing
    property real inset: 20
    property real radius: 18
    implicitHeight: column.implicitHeight + 2 * inset

    LiquidGlass {
        anchors.fill: parent
        variant: "card"
        radius: panel.radius
        shadowPad: 14
    }
    Column {
        id: column
        x: panel.inset
        y: panel.inset
        width: panel.width - 2 * panel.inset
        spacing: 14
    }
}
