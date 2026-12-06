// SecDogie Studio — Real-Time Liquid Glass Optical Surface (Qt 6 RHI + Software fallback).
//
// On GPU backends (macOS Metal, Windows D3D11, Linux OpenGL/Vulkan), instantiates a
// ShaderEffect running `shaders/liquid_glass.frag.qsb` (Snell's law refraction, 22-35%
// curved meniscus bevel, edge RGB chromatic dispersion, Schlick Fresnel specular rim,
// adaptive water-film tint, and ambient drop shadow) sampling the shared live ocean
// backdrop texture (`Theme.oceanSource`).
//
// On software / offscreen backends (`GraphicsInfo.Software`, headless `--self-test`,
// or standalone gallery preview without `oceanSource`), cleanly skips ShaderEffect and
// draws a crystal-clear layered translucent water-film with asymmetric specular sheen.
import QtQuick
import "."

Item {
    id: glass

    // Visual variant: "card" (0), "pill" (1), "user" (2), "strong" (3)
    property string variant: "card"
    property real radius: 22
    // Optional per-corner overrides (negative means inherit `radius`)
    property real topLeftRadius: -1
    property real topRightRadius: -1
    property real bottomRightRadius: -1
    property real bottomLeftRadius: -1

    property bool hovered: false
    property real warmTint: 0.0
    property real shadowPad: variant === "strong" ? 26 : (variant === "pill" ? 16 : 20)
    // Optional 2px vertical breathing accent hairline along the left interior edge
    property bool accentLine: false
    property color accentColor: Theme.coral
    property bool focusedRim: false
    property color focusColor: Theme.coral

    // Optional explicit backdrop overrides; defaults to shared Theme.oceanSource / oceanHost
    property var backdropSource: Theme.oceanSource
    property var backdropHost: Theme.oceanHost
    // Bind inside Flickable delegates to `flick.contentY` so refraction slides smoothly as cards scroll
    property real scrollTick: 0.0

    readonly property int variantCode: variant === "pill" ? 1
                                     : (variant === "user" ? 2
                                     : (variant === "strong" ? 3 : 0))
    readonly property real rTL: topLeftRadius >= 0 ? topLeftRadius : radius
    readonly property real rTR: topRightRadius >= 0 ? topRightRadius : radius
    readonly property real rBR: bottomRightRadius >= 0 ? bottomRightRadius : radius
    readonly property real rBL: bottomLeftRadius >= 0 ? bottomLeftRadius : radius

    readonly property bool gpuBackend: GraphicsInfo.api !== GraphicsInfo.Software
                                    && GraphicsInfo.api !== GraphicsInfo.Unknown
                                    && GraphicsInfo.api !== GraphicsInfo.Null
                                    && GraphicsInfo.api !== GraphicsInfo.OpenVG
    readonly property bool useShader: gpuBackend
                                   && !!backdropSource
                                   && !!backdropHost
                                   && width > 2 && height > 2
                                   && (backdropHost.width || 0) > 2
                                   && (backdropHost.height || 0) > 2

    property real hoverAnim: hovered ? 1.0 : 0.0
    Behavior on hoverAnim { NumberAnimation { duration: Theme.still ? 0 : 180; easing.type: Easing.OutCubic } }

    // Synchronized logical rect in backdropHost coordinate space (centerX, centerY, halfW, halfH)
    property vector4d _rectVec: Qt.vector4d(width * 0.5, height * 0.5, Math.max(1, width * 0.5), Math.max(1, height * 0.5))

    function syncRect() {
        if (!glass.visible || !glass.backdropHost || glass.width <= 0 || glass.height <= 0) return
        const p = glass.mapToItem(glass.backdropHost, 0, 0)
        const hw = Math.max(1, glass.width * 0.5)
        const hh = Math.max(1, glass.height * 0.5)
        const cx = p.x + hw
        const cy = p.y + hh
        if (Math.abs(cx - _rectVec.x) > 0.25 || Math.abs(cy - _rectVec.y) > 0.25
                || Math.abs(hw - _rectVec.z) > 0.25 || Math.abs(hh - _rectVec.w) > 0.25) {
            _rectVec = Qt.vector4d(cx, cy, hw, hh)
        }
    }

    onXChanged: if (useShader) Qt.callLater(syncRect)
    onYChanged: if (useShader) Qt.callLater(syncRect)
    onWidthChanged: if (useShader) Qt.callLater(syncRect)
    onHeightChanged: if (useShader) Qt.callLater(syncRect)
    onVisibleChanged: if (visible && useShader) Qt.callLater(syncRect)
    onScrollTickChanged: if (useShader) syncRect()
    onBackdropHostChanged: if (useShader) Qt.callLater(syncRect)
    Component.onCompleted: if (useShader) Qt.callLater(syncRect)

    Connections {
        target: glass.backdropHost || null
        enabled: glass.useShader && glass.visible
        function onWidthChanged() { Qt.callLater(glass.syncRect) }
        function onHeightChanged() { Qt.callLater(glass.syncRect) }
    }

    // ---- GPU Path: Physical Snell's Law Refraction ShaderEffect ----
    Loader {
        id: shaderLoader
        active: glass.useShader
        x: -glass.shadowPad
        y: -glass.shadowPad
        width: glass.width + glass.shadowPad * 2
        height: glass.height + glass.shadowPad * 2
        sourceComponent: ShaderEffect {
            anchors.fill: parent
            blending: true
            property variant uBackdrop: glass.backdropSource
            property vector2d uResolution: Qt.vector2d(
                Math.max(1, glass.backdropHost ? glass.backdropHost.width : glass.width),
                Math.max(1, glass.backdropHost ? glass.backdropHost.height : glass.height)
            )
            property vector4d uRect: glass._rectVec
            property real uShadowPad: glass.shadowPad
            property vector4d uRadii: Qt.vector4d(glass.rTR, glass.rBR, glass.rTL, glass.rBL)
            property real uVariant: glass.variantCode
            property real uHover: glass.hoverAnim
            property real uWarmTint: glass.warmTint
            property real uTheme: Theme.dark ? 1.0 : 0.0
            property real uTime: Theme.oceanTime
            fragmentShader: Qt.resolvedUrl("shaders/liquid_glass.frag.qsb")
        }
    }

    // ---- Software / Offscreen Fallback: Crystal Translucent Layered Water-Film ----
    readonly property bool showFallback: !shaderLoader.active
                                      || !shaderLoader.item
                                      || shaderLoader.item.status === ShaderEffect.Error
    Item {
        id: fallbackGlass
        anchors.fill: parent
        visible: glass.showFallback

        // Layered soft ambient + contact drop shadow (no blur shader required)
        Rectangle {
            x: -4; y: glass.variant === "strong" ? 10 : 6
            width: parent.width + 8; height: parent.height + 6
            radius: Math.min(glass.radius + 5, height * 0.5)
            color: Theme.dark ? Qt.rgba(0.004, 0.018, 0.036, glass.variant === "strong" ? 0.34 : 0.24)
                              : Qt.rgba(0.02, 0.19, 0.24, glass.variant === "strong" ? 0.14 : 0.09)
        }
        Rectangle {
            x: -1; y: 2
            width: parent.width + 2; height: parent.height + 1
            radius: Math.min(glass.radius + 1, height * 0.5)
            color: Theme.dark ? Qt.rgba(0.004, 0.018, 0.036, 0.26)
                              : Qt.rgba(0.02, 0.19, 0.24, 0.07)
        }

        // Translucent optical water-film base (supports per-corner radii on Qt 6.7+)
        Rectangle {
            anchors.fill: parent
            topLeftRadius: Math.min(glass.rTL, width * 0.5, height * 0.5)
            topRightRadius: Math.min(glass.rTR, width * 0.5, height * 0.5)
            bottomRightRadius: Math.min(glass.rBR, width * 0.5, height * 0.5)
            bottomLeftRadius: Math.min(glass.rBL, width * 0.5, height * 0.5)
            color: {
                if (glass.warmTint > 0.2) {
                    return Theme.dark
                        ? Qt.rgba(0.24, 0.12, 0.12, 0.58)
                        : Qt.rgba(0.99, 0.93, 0.90, 0.66)
                }
                if (glass.variant === "strong") return Theme.glassFillStrong
                if (glass.variant === "user") return Theme.glassFillUser
                if (glass.variant === "pill") return Theme.glassFillPill
                return Theme.glassFill
            }
            border.width: 1
            border.color: glass.warmTint > 0.25 ? Theme.coralBorder : Theme.glassRim

            // Diagonal optical sheen gradient (bright top-left skylight -> clear core -> caustic bounce)
            Rectangle {
                anchors.fill: parent
                anchors.margins: 1
                topLeftRadius: Math.max(0, parent.topLeftRadius - 1)
                topRightRadius: Math.max(0, parent.topRightRadius - 1)
                bottomRightRadius: Math.max(0, parent.bottomRightRadius - 1)
                bottomLeftRadius: Math.max(0, parent.bottomLeftRadius - 1)
                gradient: Gradient {
                    orientation: Gradient.Vertical
                    GradientStop { position: 0.00; color: Theme.glassHighlightTop }
                    GradientStop { position: 0.34; color: Qt.rgba(1, 1, 1, Theme.dark ? 0.03 : 0.10) }
                    GradientStop { position: 0.72; color: Qt.rgba(1, 1, 1, 0.0) }
                    GradientStop { position: 1.00; color: Theme.glassHighlightBot }
                }
            }

            // Inner meniscus contour rim
            Rectangle {
                anchors.fill: parent
                anchors.margins: 2
                topLeftRadius: Math.max(0, parent.topLeftRadius - 2)
                topRightRadius: Math.max(0, parent.topRightRadius - 2)
                bottomRightRadius: Math.max(0, parent.bottomRightRadius - 2)
                bottomLeftRadius: Math.max(0, parent.bottomLeftRadius - 2)
                color: "transparent"
                border.width: 1
                border.color: Theme.glassRimInner
            }

            // Hover lift sheen
            Rectangle {
                anchors.fill: parent
                visible: glass.hoverAnim > 0.01
                opacity: glass.hoverAnim * (Theme.dark ? 0.10 : 0.16)
                topLeftRadius: parent.topLeftRadius
                topRightRadius: parent.topRightRadius
                bottomRightRadius: parent.bottomRightRadius
                bottomLeftRadius: parent.bottomLeftRadius
                color: "#FFFFFF"
            }
        }
    }

    // Subtle focus highlight hairline when composer or input inside is focused
    Rectangle {
        anchors.fill: parent
        visible: glass.focusedRim
        color: "transparent"
        topLeftRadius: Math.min(glass.rTL, width * 0.5, height * 0.5)
        topRightRadius: Math.min(glass.rTR, width * 0.5, height * 0.5)
        bottomRightRadius: Math.min(glass.rBR, width * 0.5, height * 0.5)
        bottomLeftRadius: Math.min(glass.rBL, width * 0.5, height * 0.5)
        border.width: 1.4
        border.color: Theme.tinted(glass.focusColor, Theme.dark ? 0.78 : 0.68)
    }

    // Optional 2px vertical breathing coral/celadon accent edge line (SecDogie dialogue cards)
    Rectangle {
        visible: glass.accentLine && glass.height > 40
        x: 1.5
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: Math.min(18, glass.height * 0.22)
        anchors.bottomMargin: Math.min(18, glass.height * 0.22)
        width: 2.2
        radius: 1.1
        color: glass.accentColor
        SequentialAnimation on opacity {
            running: !Theme.still && glass.visible && glass.accentLine
            loops: Animation.Infinite
            NumberAnimation { from: 0.42; to: 0.96; duration: 2200; easing.type: Easing.InOutSine }
            NumberAnimation { from: 0.96; to: 0.42; duration: 2200; easing.type: Easing.InOutSine }
        }
    }
}
