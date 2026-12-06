// Tidal Coral Ocean Canvas + Liquid Glass backdrop palette, spacing rhythm, and spring tokens.
pragma Singleton
import QtQuick
import ".."

QtObject {
    readonly property color mistGround: Theme.dark ? "#0C131C" : "#FAF7F2"
    readonly property var mist: Theme.dark
        ? ["#163848", "#0C2938", "#2B1E24", "#12343C", "#0C131C"]
        : ["#96E3E0", "#55BDC9", "#FAF7F2", "#F1C4B4", "#3B9BAE"]
    readonly property color sheet: Theme.dark
        ? Qt.rgba(0.032, 0.102, 0.150, 0.62)
        : Qt.rgba(0.962, 0.994, 0.991, 0.64)
    readonly property color ink: Theme.dark ? "#F4F1EA" : "#0D242B"
    readonly property color caption: Theme.dark ? "#A4BCC8" : "#2D505A"

    // ---- 8-point spacing rhythm ----
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 24
    readonly property int s6: 32
    readonly property int s7: 48
    readonly property int s8: 64
    readonly property int s9: 96

    // ---- Editorial display scale ----
    readonly property string display: Theme.sans
    readonly property int hero: 52
    readonly property int headline: 36

    // ---- Damped-spring feel ----
    readonly property real spring: 4.2
    readonly property real damping: 0.30
    readonly property real overshoot: Theme.still ? 0 : 1.25
    readonly property int arrive: Theme.still ? 80 : 420
    readonly property int stagger: Theme.still ? 0 : 50
}
