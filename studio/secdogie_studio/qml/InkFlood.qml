// Signature Ocean Wave theme transition (浅海晨光 <-> 深海夜潮).
// Sweeps a multi-frequency organic ocean swell across the window with foam rim
// shimmer and subtle coral/celadon crest depth, flips the theme underneath when
// covered (`covered()`), then glides smoothly away once the next frame swaps.
// Keeps the `InkFlood` component name & `play(toColor, x, y)` contract for compatibility.
import QtQuick
import QtQuick.Window
import "."

Item {
    id: flood
    anchors.fill: parent
    visible: running
    z: 1000

    property bool running: false
    property color ink: "#0C131C"
    property real fromX: width * 0.85
    property real fromY: 28
    property real level: 1.0       // 1.0 bottom -> 0.0 fully covered
    property real phase: 0.0
    property bool toDark: true
    property bool underneath: false
    signal covered()

    function changeUnderneath() {
        flood.covered()
        flood.underneath = true
        fallback.restart()
    }
    function lift() {
        if (!underneath) return
        underneath = false
        fallback.stop()
        if (Theme.still) quickLift.restart()
        else waveLift.restart()
    }
    Connections {
        target: flood.Window.window
        enabled: flood.underneath
        function onFrameSwapped() { flood.lift() }
    }
    Timer { id: fallback; interval: 420; onTriggered: flood.lift() }

    function play(toColor, x, y) {
        if (running) return
        ink = toColor
        const c = Qt.color(toColor)
        toDark = (0.299 * c.r + 0.587 * c.g + 0.114 * c.b) < 0.5
        fromX = x
        fromY = y
        level = 1.0
        phase = 0.0
        opacity = 1.0
        running = true
        waveCanvas.requestPaint()
        if (Theme.still) quick.restart()
        else oceanSweep.restart()
    }

    onLevelChanged: if (running) waveCanvas.requestPaint()
    onPhaseChanged: if (running) waveCanvas.requestPaint()

    MouseArea { anchors.fill: parent; enabled: flood.running; hoverEnabled: true }

    Canvas {
        id: waveCanvas
        anchors.fill: parent
        visible: flood.running
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const W = width, H = height
            if (W <= 0 || H <= 0) return
            const p = flood.level
            const env = Math.sin(Math.min(1, Math.max(0, 1 - p)) * Math.PI)
            const base = p * (H + 90) - 45

            function drawWave(offsetY, amp, freq1, freq2, spd, fillStyle, strokeStyle, strokeW) {
                ctx.beginPath()
                const steps = 36
                for (let i = 0; i <= steps; i++) {
                    const u = i / steps
                    const x = u * W
                    const y = base + offsetY
                        + Math.sin(u * Math.PI * freq1 + flood.phase * spd) * amp * (0.25 + 0.75 * env)
                        + Math.cos(u * Math.PI * freq2 - flood.phase * (spd * 1.45)) * (amp * 0.42) * env
                    if (i === 0) ctx.moveTo(x, y)
                    else ctx.lineTo(x, y)
                }
                if (strokeStyle && strokeW > 0) {
                    ctx.strokeStyle = strokeStyle
                    ctx.lineWidth = strokeW
                    ctx.stroke()
                }
                ctx.lineTo(W, H + 60)
                ctx.lineTo(0, H + 60)
                ctx.closePath()
                ctx.fillStyle = fillStyle
                ctx.fill()
            }

            // Back translucent swell (pelagic celadon / warm coral)
            drawWave(
                -26 * env, 26, 2.2, 4.6, 1.15,
                flood.toDark ? "rgba(45, 106, 115, 0.34)" : "rgba(193, 86, 71, 0.20)",
                null, 0
            )
            // Mid luminous undertow
            drawWave(
                -12 * env, 20, 2.8, 5.4, 1.4,
                flood.toDark ? "rgba(109, 179, 188, 0.28)" : "rgba(243, 221, 208, 0.56)",
                null, 0
            )
            // Foreground target theme canvas + crisp sea-foam crest highlight
            const foam = flood.toDark
                ? Qt.rgba(0.90, 0.51, 0.44, 0.55 * env)
                : Qt.rgba(1.00, 0.99, 0.97, 0.85 * env)
            drawWave(0, 18, 2.4, 5.1, 1.6, flood.ink, foam, 3.0)
        }
    }

    SequentialAnimation {
        id: oceanSweep
        ParallelAnimation {
            NumberAnimation { target: flood; property: "level"; from: 1.0; to: -0.04; duration: 640; easing.type: Easing.InOutCubic }
            NumberAnimation { target: flood; property: "phase"; from: 0.0; to: Math.PI * 3.2; duration: 640 }
        }
        ScriptAction { script: flood.changeUnderneath() }
    }
    SequentialAnimation {
        id: waveLift
        PauseAnimation { duration: 40 }
        NumberAnimation { target: flood; property: "opacity"; to: 0.0; duration: 280; easing.type: Easing.OutCubic }
        ScriptAction { script: flood.running = false }
    }
    SequentialAnimation {
        id: quick
        ScriptAction { script: { flood.level = -0.04; flood.opacity = 0 } }
        NumberAnimation { target: flood; property: "opacity"; to: 1; duration: 80 }
        ScriptAction { script: flood.changeUnderneath() }
    }
    SequentialAnimation {
        id: quickLift
        NumberAnimation { target: flood; property: "opacity"; to: 0; duration: 110 }
        ScriptAction { script: flood.running = false }
    }
}
