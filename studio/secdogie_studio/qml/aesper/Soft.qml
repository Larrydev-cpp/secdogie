// Tidal Coral soft backdrop palette, spacing rhythm, and damped-spring tokens.
pragma Singleton
import QtQuick
import ".."

QtObject {
    readonly property color mistGround: Theme.dark ? "#0C131C" : "#FAF7F2"
    readonly property var mist: Theme.dark
        ? ["#162738", "#1C2434", "#291E24", "#122B30", "#131B26"]
        : ["#F3D9CE", "#E4ECEB", "#F3EDE3", "#E9D9D3", "#DAE6E7"]
    readonly property color sheet: Theme.dark
        ? Qt.rgba(0.075, 0.106, 0.149, 0.94)
        : Qt.rgba(1.000, 0.992, 0.976, 0.94)
    readonly property color ink: Theme.dark ? "#F2EEE6" : "#13252C"
    readonly property color caption: Theme.dark ? "#8FA1AE" : "#53686F"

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
