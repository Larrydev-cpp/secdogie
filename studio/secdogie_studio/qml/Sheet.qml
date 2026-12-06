// Elevated Liquid Glass floating card surface.
import QtQuick
import "."

Item {
    id: sheet
    default property alias content: face.data
    property real radius: 22
    property color color: Theme.card
    LiquidGlass {
        anchors.fill: parent
        variant: "strong"
        radius: sheet.radius
    }
    Item {
        id: face
        anchors.fill: parent
    }
}
