// Liquid Glass sheet for structured cards across Studio (`paper`, `seal`, `inverse`).
import QtQuick
import "."
import "aesper"

Item {
    id: card
    property string title
    property string chip
    property bool chipLive: false
    property string kind: "paper"
    default property alias content: body.data
    readonly property color fg: kind === "seal" ? Theme.sealText : (kind === "inverse" ? Theme.inverseText : Theme.text)
    readonly property color fgSoft: kind === "seal" ? Theme.sealSoft : (kind === "inverse" ? Theme.inverseSoft : Theme.soft)
    readonly property color bg: kind === "seal" ? Theme.seal : (kind === "inverse" ? Theme.inverse : Soft.sheet)
    property real pad: 28

    LiquidGlass {
        visible: card.kind === "paper"
        anchors.fill: parent
        variant: "card"
        radius: 26
    }
    Rectangle {
        id: sheet
        visible: card.kind !== "paper"
        anchors.fill: parent
        radius: 26
        color: card.bg
        border.color: Theme.dark ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(1, 1, 1, 0.45)
        Behavior on color { ColorAnimation { duration: Theme.enter } }
    }
    Text {
        id: heading
        x: card.pad
        y: card.pad - 2
        text: card.title
        color: card.fg
        font.pixelSize: 16
        font.weight: Font.Medium
        textFormat: Text.PlainText
    }
    Rectangle {
        visible: card.chip !== ""
        anchors.right: parent.right
        anchors.rightMargin: card.pad - 4
        anchors.verticalCenter: heading.verticalCenter
        height: 24
        width: chipRow.implicitWidth + 18
        radius: 12
        color: card.kind === "paper" ? Theme.wash : Theme.tinted(card.fg, 0.16)
        border.color: card.kind === "paper" ? Theme.hairline : "transparent"
        Row {
            id: chipRow
            anchors.centerIn: parent
            spacing: 5
            Rectangle { visible: card.chipLive; width: 6; height: 6; radius: 3; color: Theme.seal
                        anchors.verticalCenter: parent.verticalCenter }
            Text { text: card.chip; color: card.fgSoft; font.pixelSize: 12; font.weight: Font.Medium
                   textFormat: Text.PlainText; font.features: ({ "tnum": 1 }) }
        }
    }
    Item {
        id: body
        x: card.pad
        y: heading.y + heading.height + 14
        width: card.width - 2 * card.pad
        height: card.height - y - card.pad
    }
}
