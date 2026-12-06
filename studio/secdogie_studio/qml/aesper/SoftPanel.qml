// Liquid Glass working surface for Gate, Mind, and aesper Gallery pages.
import QtQuick
import ".."

Item {
    id: panel
    property real radius: 24
    property real lift: 1.0
    property real pad: Soft.s5
    property string glassVariant: "strong"
    default property alias content: inner.data
    readonly property alias body: inner

    LiquidGlass {
        anchors.fill: parent
        variant: panel.glassVariant
        radius: panel.radius
        shadowPad: panel.lift > 0 ? Math.round(20 * panel.lift) : 0
    }
    Item {
        id: inner
        x: panel.pad
        y: panel.pad
        width: panel.width - 2 * panel.pad
        height: panel.height - 2 * panel.pad
    }
}
