// Tidal Coral coastal atmosphere backdrop:
//   * Light (浅海晨光): warm sea-sand paper (#FAF7F2) with delicate, airy peach-coral
//     and pale sea-celadon watercolor washes at the corners, keeping the center crisp.
//   * Dark  (深海夜潮): deep abyssal indigo-slate (#0C131C) with restrained pelagic
//     celadon/coral luminescence and quiet low-saturation starlight dots.
import QtQuick
import ".."

Item {
    id: backdrop
    clip: true
    property int seed: 7
    property bool drift: !Theme.still

    Canvas {
        id: washCanvas
        readonly property real k: 2
        width: Math.max(1, Math.ceil(parent.width * 1.04 / k))
        height: Math.max(1, Math.ceil(parent.height * 1.04 / k))
        scale: k
        transformOrigin: Item.TopLeft
        smooth: true
        x: -parent.width * 0.02 + shift.dx
        y: -parent.height * 0.02 + shift.dy
        readonly property string sig: [width.toFixed(0), height.toFixed(0), Soft.mistGround,
                                       Theme.dark ? "d" : "l", backdrop.seed].join("|")
        property bool stale: false
        onSigChanged: if (visible) requestPaint(); else stale = true
        onVisibleChanged: if (visible && stale) { stale = false; requestPaint() }

        function rng(s) {
            let x = (s >>> 0) || 1
            return function () { x = (x * 1664525 + 1013904223) >>> 0; return x / 4294967296 }
        }
        function glow(ctx, x, y, r, hex, a) {
            const c = Qt.color(hex)
            const g = ctx.createRadialGradient(x, y, 0, x, y, r)
            g.addColorStop(0.0, Qt.rgba(c.r, c.g, c.b, a))
            g.addColorStop(0.5, Qt.rgba(c.r, c.g, c.b, a * 0.38))
            g.addColorStop(1.0, Qt.rgba(c.r, c.g, c.b, 0))
            ctx.fillStyle = g
            ctx.fillRect(x - r, y - r, 2 * r, 2 * r)
        }

        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const W = width, H = height, R = Math.max(W, H)
            if (W <= 0 || H <= 0) return

            // 1. Clean base ground (sea-sand paper or abyssal indigo-slate)
            const base = ctx.createLinearGradient(0, 0, W * 0.35, H)
            if (Theme.dark) {
                base.addColorStop(0.0, "#0C131C")
                base.addColorStop(0.55, "#0F1722")
                base.addColorStop(1.0, "#111B27")
            } else {
                base.addColorStop(0.0, "#FAF7F2")
                base.addColorStop(0.6, "#F8F3EC")
                base.addColorStop(1.0, "#F3EDE3")
            }
            ctx.fillStyle = base
            ctx.fillRect(0, 0, W, H)

            // 2. Perimeter translucent watercolor corner washes (zero muddy full-screen blur)
            if (Theme.dark) {
                glow(ctx, W * 0.12, H * 0.10, R * 0.42, "#2D6A73", 0.16)
                glow(ctx, W * 0.88, H * 0.14, R * 0.38, "#C15647", 0.12)
                glow(ctx, W * 0.82, H * 0.90, R * 0.44, "#1E4B5A", 0.14)
                glow(ctx, W * 0.16, H * 0.88, R * 0.36, "#DFA055", 0.06)
                // Quiet pelagic starlight pinpoints in dark tide
                const rand = rng(backdrop.seed * 2654435761)
                for (let i = 0; i < 36; i++) {
                    const sx = rand() * W
                    const sy = rand() * H * 0.72
                    const sr = 0.55 + rand() * 0.85
                    const sa = 0.08 + rand() * 0.22
                    ctx.fillStyle = Qt.rgba(0.95, 0.93, 0.90, sa)
                    ctx.beginPath()
                    ctx.arc(sx, sy, sr, 0, Math.PI * 2)
                    ctx.fill()
                }
            } else {
                glow(ctx, W * 0.10, H * 0.10, R * 0.42, "#F0C7BA", 0.34)
                glow(ctx, W * 0.90, H * 0.12, R * 0.40, "#C9DFDF", 0.32)
                glow(ctx, W * 0.86, H * 0.92, R * 0.42, "#EED2C6", 0.28)
                glow(ctx, W * 0.14, H * 0.88, R * 0.38, "#D4E1E4", 0.26)
            }

            // 3. Subtle horizontal tide-line veil preserving editorial reading clarity at center
            const veil = ctx.createRadialGradient(W * 0.5, H * 0.48, 0, W * 0.5, H * 0.48, R * 0.48)
            const vc = Qt.color(Soft.mistGround)
            veil.addColorStop(0.0, Qt.rgba(vc.r, vc.g, vc.b, Theme.dark ? 0.38 : 0.62))
            veil.addColorStop(1.0, Qt.rgba(vc.r, vc.g, vc.b, 0.0))
            ctx.fillStyle = veil
            ctx.fillRect(0, 0, W, H)
        }
    }

    Image {
        anchors.fill: parent
        source: Qt.resolvedUrl("../grain.png")
        fillMode: Image.Tile
        opacity: Theme.dark ? 0.32 : 0.45
        smooth: false
    }

    QtObject {
        id: shift
        property real t: 0
        readonly property real dx: Math.sin(t) * backdrop.width * 0.010
        readonly property real dy: Math.cos(t * 0.7) * backdrop.height * 0.008
    }
    NumberAnimation {
        target: shift; property: "t"; from: 0; to: Math.PI * 2; duration: 72000
        loops: Animation.Infinite; running: backdrop.drift && backdrop.visible
    }
}
