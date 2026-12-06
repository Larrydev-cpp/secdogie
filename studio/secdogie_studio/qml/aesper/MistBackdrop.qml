// Living Ocean Coral Reef Canvas Backdrop (Tidal Coral / 潮汐珊瑚):
//   * Light (浅海晨光 / #FAF7F2 base): sunlit aquamarine-turquoise coral lagoon,
//     portal-cave-light.webp + portal-frame-light.webp, volumetric Tyndall sunbeams,
//     aquatic caustic filaments, and drifting sunlit pearls.
//   * Dark  (深海夜潮 / #0C131C base): abyssal pelagic coral cavern,
//     portal-cave-dark.webp + portal-frame-dark.webp, bioluminescent cyan caustic
//     ribbons, warm coral ambient blooms, and gentle depth-of-field bokeh.
//
// Runs `shaders/ocean_backdrop.frag.qsb` natively on Metal/D3D11/Vulkan/OpenGL,
// with a clean multi-plane Image + Canvas fallback on software/offscreen backends.
import QtQuick
import ".."

Item {
    id: backdrop
    clip: true
    property int seed: 7
    property bool drift: !Theme.still
    property real soften: 1.0          // 1.0 = workspace DoF comfort, 0.0 = crisp portal
    property real scrollY: Theme.oceanScroll

    readonly property color baseGround: Theme.dark ? "#0C131C" : "#FAF7F2"
    readonly property bool gpuBackend: GraphicsInfo.api !== GraphicsInfo.Software
                                    && GraphicsInfo.api !== GraphicsInfo.Unknown
                                    && GraphicsInfo.api !== GraphicsInfo.Null
                                    && GraphicsInfo.api !== GraphicsInfo.OpenVG
    readonly property bool texReady: caveTex.status === Image.Ready && frameTex.status === Image.Ready

    // Hidden native texture providers shared with ShaderEffect (zero extra FBO)
    Image {
        id: caveTex
        visible: false
        asynchronous: false
        smooth: true
        mipmap: true
        source: Qt.resolvedUrl(Theme.dark ? "../portal-cave-dark.webp" : "../portal-cave-light.webp")
    }
    Image {
        id: frameTex
        visible: false
        asynchronous: false
        smooth: true
        mipmap: true
        source: Qt.resolvedUrl(Theme.dark ? "../portal-frame-dark.webp" : "../portal-frame-light.webp")
    }

    // Fallback ground color behind async/edge frames
    Rectangle {
        anchors.fill: parent
        color: backdrop.baseGround
    }

    // ---- GPU Path: Live Animated Ocean Caustics + Coral Reef ShaderEffect ----
    Loader {
        id: oceanShaderLoader
        anchors.fill: parent
        active: backdrop.gpuBackend && backdrop.texReady && backdrop.width > 2 && backdrop.height > 2
        sourceComponent: ShaderEffect {
            anchors.fill: parent
            blending: false
            property variant uCaveTex: caveTex
            property variant uFrameTex: frameTex
            property vector2d uResolution: Qt.vector2d(Math.max(1, backdrop.width), Math.max(1, backdrop.height))
            property real uTime: Theme.oceanTime
            property real uTheme: Theme.dark ? 1.0 : 0.0
            property real uTexAspect: caveTex.implicitHeight > 0
                                      ? (caveTex.implicitWidth / caveTex.implicitHeight)
                                      : (16.0 / 9.0)
            property real uSoften: backdrop.soften
            property real uScrollY: backdrop.scrollY
            fragmentShader: Qt.resolvedUrl("../shaders/ocean_backdrop.frag.qsb")
        }
    }

    // ---- Software / Offscreen Fallback: Multi-Plane Coral Reef + Tyndall Washes ----
    readonly property bool showFallback: !oceanShaderLoader.active
                                      || !oceanShaderLoader.item
                                      || oceanShaderLoader.item.status === ShaderEffect.Error
    Item {
        anchors.fill: parent
        visible: backdrop.showFallback

        Canvas {
            id: washCanvas
            readonly property real k: 2
            width: Math.max(1, Math.ceil(parent.width / k))
            height: Math.max(1, Math.ceil(parent.height / k))
            scale: k
            transformOrigin: Item.TopLeft
            smooth: true
            readonly property string sig: [width.toFixed(0), height.toFixed(0),
                                           Theme.dark ? "d" : "l", backdrop.seed].join("|")
            property bool stale: false
            onSigChanged: if (visible) requestPaint(); else stale = true
            onVisibleChanged: if (visible && stale) { stale = false; requestPaint() }

            function glow(ctx, x, y, r, hex, a) {
                const c = Qt.color(hex)
                const g = ctx.createRadialGradient(x, y, 0, x, y, r)
                g.addColorStop(0.0, Qt.rgba(c.r, c.g, c.b, a))
                g.addColorStop(0.5, Qt.rgba(c.r, c.g, c.b, a * 0.42))
                g.addColorStop(1.0, Qt.rgba(c.r, c.g, c.b, 0))
                ctx.fillStyle = g
                ctx.fillRect(x - r, y - r, 2 * r, 2 * r)
            }

            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                const W = width, H = height, R = Math.max(W, H)
                if (W <= 0 || H <= 0) return

                const g = ctx.createRadialGradient(W * 0.5, H * 0.34, 0, W * 0.5, H * 0.44, R * 0.78)
                if (Theme.dark) {
                    g.addColorStop(0.0, "#1D7084")
                    g.addColorStop(0.42, "#0B293B")
                    g.addColorStop(1.0, "#05101A")
                } else {
                    g.addColorStop(0.0, "#97E4E1")
                    g.addColorStop(0.46, "#4AB6C4")
                    g.addColorStop(1.0, "#237C94")
                }
                ctx.fillStyle = g
                ctx.fillRect(0, 0, W, H)

                if (Theme.dark) {
                    glow(ctx, W * 0.50, H * 0.44, R * 0.36, "#42D4E4", 0.24)
                    glow(ctx, W * 0.14, H * 0.78, R * 0.34, "#D96652", 0.18)
                    glow(ctx, W * 0.86, H * 0.22, R * 0.32, "#E5826F", 0.14)
                } else {
                    glow(ctx, W * 0.18, H * 0.76, R * 0.34, "#EB8A6E", 0.26)
                    glow(ctx, W * 0.84, H * 0.26, R * 0.34, "#F5B07E", 0.24)
                    glow(ctx, W * 0.50, H * 0.24, R * 0.42, "#FAF7F2", 0.28)
                }
            }
        }

        // Plane 2: Organic limestone reef cavern aperture
        Image {
            x: -parent.width * 0.03 + shift.dx * 0.8
            y: -parent.height * 0.03 + shift.dy * 0.8
            width: parent.width * 1.06
            height: parent.height * 1.06
            source: Qt.resolvedUrl(Theme.dark ? "../portal-cave-dark.webp" : "../portal-cave-light.webp")
            fillMode: Image.PreserveAspectCrop
            smooth: true
            mipmap: true
            opacity: Theme.dark ? 0.94 : 0.92
        }

        // Plane 3: Foreground macro branching coral frame
        Image {
            x: -parent.width * 0.03 - shift.dx
            y: -parent.height * 0.03 - shift.dy
            width: parent.width * 1.06
            height: parent.height * 1.06
            source: Qt.resolvedUrl(Theme.dark ? "../portal-frame-dark.webp" : "../portal-frame-light.webp")
            fillMode: Image.PreserveAspectCrop
            smooth: true
            mipmap: true
            opacity: Theme.dark ? 0.88 : 0.90
        }

        // Volumetric Tyndall beams & soft underwater comfort veil
        Canvas {
            id: raysCanvas
            readonly property real k: 2
            width: Math.max(1, Math.ceil(parent.width / k))
            height: Math.max(1, Math.ceil(parent.height / k))
            scale: k
            transformOrigin: Item.TopLeft
            smooth: true
            readonly property string sig: [width.toFixed(0), height.toFixed(0),
                                           Theme.dark ? "d" : "l", backdrop.soften.toFixed(1)].join("|")
            onSigChanged: if (visible) requestPaint()
            onVisibleChanged: if (visible) requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                const W = width, H = height
                if (W <= 0 || H <= 0) return

                // Subtle diagonal sunbeams / pelagic skylight shafts
                ctx.save()
                ctx.translate(W * 0.12, -H * 0.1)
                ctx.rotate(0.32)
                const xs = [0.14, 0.38, 0.62, 0.84]
                const ws = [0.18, 0.24, 0.17, 0.14]
                for (let i = 0; i < xs.length; i++) {
                    const bx = W * xs[i], bw = W * ws[i]
                    const bg = ctx.createLinearGradient(bx - bw * 0.5, 0, bx + bw * 0.5, 0)
                    if (Theme.dark) {
                        bg.addColorStop(0.0, "rgba(72, 204, 224, 0.0)")
                        bg.addColorStop(0.5, "rgba(72, 204, 224, 0.10)")
                        bg.addColorStop(1.0, "rgba(72, 204, 224, 0.0)")
                    } else {
                        bg.addColorStop(0.0, "rgba(255, 251, 236, 0.0)")
                        bg.addColorStop(0.5, "rgba(255, 251, 236, 0.24)")
                        bg.addColorStop(1.0, "rgba(255, 251, 236, 0.0)")
                    }
                    ctx.fillStyle = bg
                    ctx.fillRect(bx - bw * 0.5, 0, bw, H * 1.25)
                }
                ctx.restore()

                // Delicate floating depth-of-field bokeh pearls
                const orbs = Theme.dark
                    ? [[0.20, 0.66, 14, "rgba(229,130,111,0.18)"], [0.43, 0.45, 10, "rgba(229,130,111,0.16)"],
                       [0.76, 0.34, 15, "rgba(96,216,232,0.15)"], [0.54, 0.22, 9, "rgba(140,235,245,0.16)"]]
                    : [[0.18, 0.72, 13, "rgba(255,252,240,0.28)"], [0.78, 0.30, 16, "rgba(255,252,240,0.24)"],
                       [0.44, 0.18, 10, "rgba(255,252,240,0.26)"], [0.25, 0.48, 14, "rgba(242,146,120,0.18)"]]
                for (let j = 0; j < orbs.length; j++) {
                    const o = orbs[j]
                    const ox = W * o[0], oy = H * o[1], orad = o[2]
                    const og = ctx.createRadialGradient(ox, oy, 0, ox, oy, orad)
                    og.addColorStop(0.0, o[3])
                    og.addColorStop(0.7, o[3])
                    og.addColorStop(1.0, "rgba(255,255,255,0)")
                    ctx.fillStyle = og
                    ctx.beginPath(); ctx.arc(ox, oy, orad, 0, Math.PI * 2); ctx.fill()
                }

                // Gentle top/bottom reading-comfort veil when soften > 0
                if (backdrop.soften > 0.05) {
                    const v = ctx.createLinearGradient(0, 0, 0, H)
                    if (Theme.dark) {
                        v.addColorStop(0.0, "rgba(6, 18, 28, 0.28)")
                        v.addColorStop(0.24, "rgba(6, 18, 28, 0.12)")
                        v.addColorStop(0.76, "rgba(6, 18, 28, 0.12)")
                        v.addColorStop(1.0, "rgba(5, 14, 24, 0.30)")
                    } else {
                        v.addColorStop(0.0, "rgba(232, 248, 247, 0.22)")
                        v.addColorStop(0.24, "rgba(232, 248, 247, 0.04)")
                        v.addColorStop(0.78, "rgba(218, 242, 241, 0.05)")
                        v.addColorStop(1.0, "rgba(208, 236, 238, 0.18)")
                    }
                    ctx.fillStyle = v
                    ctx.fillRect(0, 0, W, H)
                }
            }
        }
    }

    QtObject {
        id: shift
        property real t: 0
        readonly property real dx: Math.sin(t) * backdrop.width * 0.012
        readonly property real dy: Math.cos(t * 0.72) * backdrop.height * 0.009
    }
    NumberAnimation {
        target: shift; property: "t"; from: 0; to: Math.PI * 2; duration: 64000
        loops: Animation.Infinite; running: backdrop.drift && backdrop.visible && backdrop.showFallback
    }
}
