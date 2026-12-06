// Canonical pure-vector SecDogie Ocean Coral emblem (1 parabolic stem + 5 anchored branches).
// Exact geometry shared with site/index.html and coral-icon.svg (512x512 coordinate space).
import QtQuick
import "."

Canvas {
    id: mark
    property bool gradientStroke: true
    property color strokeColor: Theme.coral
    property real thicknessScale: 1.0
    property bool sheen: false
    property bool halo: false

    readonly property string _sig: [
        Math.round(width), Math.round(height),
        Theme.dark ? "d" : "l",
        gradientStroke ? "g" : strokeColor.toString(),
        thicknessScale.toFixed(2),
        sheen ? "s" : "",
        halo ? "h" : ""
    ].join("|")

    on_SigChanged: if (visible) requestPaint()
    onVisibleChanged: if (visible) requestPaint()

    onPaint: {
        const ctx = getContext("2d")
        ctx.reset()
        if (width <= 0 || height <= 0) return

        const s = Math.min(width, height) / 512.0
        ctx.save()
        ctx.translate((width - 512 * s) * 0.5, (height - 512 * s) * 0.5)
        ctx.scale(s, s)
        ctx.lineCap = "round"
        ctx.lineJoin = "round"

        if (mark.halo) {
            const g1 = ctx.createRadialGradient(236, 246, 8, 236, 246, 224)
            g1.addColorStop(0.0, Theme.dark ? "rgba(86, 178, 196, 0.30)" : "rgba(155, 214, 220, 0.42)")
            g1.addColorStop(0.55, Theme.dark ? "rgba(45, 118, 134, 0.12)" : "rgba(186, 228, 232, 0.16)")
            g1.addColorStop(1.0, "rgba(0, 0, 0, 0)")
            ctx.fillStyle = g1
            ctx.beginPath(); ctx.arc(236, 246, 224, 0, Math.PI * 2); ctx.fill()

            const g2 = ctx.createRadialGradient(274, 264, 8, 274, 264, 198)
            g2.addColorStop(0.0, Theme.dark ? "rgba(229, 130, 111, 0.32)" : "rgba(225, 132, 114, 0.36)")
            g2.addColorStop(0.55, Theme.dark ? "rgba(193, 86, 71, 0.11)" : "rgba(235, 164, 146, 0.14)")
            g2.addColorStop(1.0, "rgba(0, 0, 0, 0)")
            ctx.fillStyle = g2
            ctx.beginPath(); ctx.arc(274, 264, 198, 0, Math.PI * 2); ctx.fill()
        }

        function traceCoral(wMain, wBranch, wSub) {
            ctx.lineWidth = wMain
            ctx.beginPath(); ctx.moveTo(118, 394); ctx.quadraticCurveTo(230, 290, 338, 116); ctx.stroke()
            ctx.lineWidth = wBranch
            ctx.beginPath(); ctx.moveTo(188.6, 322.8); ctx.bezierCurveTo(180, 272, 156, 228, 118, 200); ctx.stroke()
            ctx.beginPath(); ctx.moveTo(229, 272.5); ctx.bezierCurveTo(240, 210, 230, 158, 202, 112); ctx.stroke()
            ctx.lineWidth = wSub
            ctx.beginPath(); ctx.moveTo(281.9, 200.4); ctx.bezierCurveTo(322, 179, 362, 157, 396, 131); ctx.stroke()
            ctx.beginPath(); ctx.moveTo(250.9, 244.6); ctx.bezierCurveTo(302, 249, 354, 240, 400, 216); ctx.stroke()
            ctx.lineWidth = wBranch
            ctx.beginPath(); ctx.moveTo(229, 272.5); ctx.bezierCurveTo(262, 338, 312, 374, 384, 374); ctx.stroke()
        }

        const k = mark.thicknessScale
        if (mark.halo) {
            ctx.strokeStyle = Theme.dark ? "rgba(236, 138, 118, 0.26)" : "rgba(198, 90, 75, 0.22)"
            traceCoral(36 * k, 26 * k, 24 * k)
        }

        if (mark.gradientStroke) {
            const grad = ctx.createLinearGradient(112, 402, 402, 108)
            grad.addColorStop(0.0, Theme.dark ? "#C86252" : "#9E4237")
            grad.addColorStop(0.50, Theme.dark ? "#E5826F" : "#C65A4B")
            grad.addColorStop(1.0, Theme.dark ? "#F5B3A3" : "#E28F7E")
            ctx.strokeStyle = grad
        } else {
            ctx.strokeStyle = mark.strokeColor
        }
        traceCoral(21 * k, 15 * k, 14 * k)

        if (mark.sheen) {
            ctx.strokeStyle = Theme.dark ? "rgba(255, 246, 240, 0.56)" : "rgba(255, 250, 246, 0.62)"
            ctx.lineWidth = 3.0 * k
            ctx.beginPath(); ctx.moveTo(134, 378); ctx.quadraticCurveTo(232, 286, 330, 128); ctx.stroke()
            ctx.lineWidth = 2.2 * k
            ctx.beginPath(); ctx.moveTo(230, 262); ctx.bezierCurveTo(238, 208, 228, 162, 206, 122); ctx.stroke()
            ctx.lineWidth = 2.0 * k
            ctx.beginPath(); ctx.moveTo(290, 195); ctx.bezierCurveTo(325, 176, 360, 157, 388, 137); ctx.stroke()
            ctx.beginPath(); ctx.moveTo(262, 245); ctx.bezierCurveTo(308, 248, 352, 240, 390, 220); ctx.stroke()
            ctx.lineWidth = 2.2 * k
            ctx.beginPath(); ctx.moveTo(241, 292); ctx.bezierCurveTo(272, 340, 316, 369, 374, 370); ctx.stroke()
        }
        ctx.restore()
    }
}
