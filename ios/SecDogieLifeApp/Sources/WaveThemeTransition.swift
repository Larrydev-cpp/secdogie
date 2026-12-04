import SwiftUI

struct WaveTransitionToken: Equatable {
    let id = UUID()
    let toTheme: TidalThemeMode
    let origin: CGPoint
    let startedAt: Date
}

private final class WaveProgressFlags {
    var didFlip = false
    var didFinish = false
}

/// Native 60fps Ocean Wave light <-> dark theme transition aligned with secdogie.com:
/// - Vertical 1.5pt gleaming tidal guiding thread drops from the tapped Sun/Moon button
/// - 3-layer multi-frequency organic ocean wave with luminous caustic foam crest & micro-droplets
/// - Dark -> Light: sunlit sea-sand tide rises upward over deep-sea night
/// - Light -> Dark: live UI switches to deep-sea night while morning-sand tide ebbs smoothly downward
struct WaveThemeTransition: View {
    let token: WaveTransitionToken
    let onFlipTheme: (TidalThemeMode) -> Void
    let onComplete: () -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var flags = WaveProgressFlags()

    private let duration: TimeInterval = 0.92

    private static let splashSeeds: [(dir: CGFloat, vx: CGFloat, vy: CGFloat, r: CGFloat, delay: Double)] = [
        (-1, 52, 48, 2.5, 0.00),
        (-1, 30, 64, 2.0, 0.02),
        (-1, 14, 40, 1.6, 0.04),
        (1, 18, 44, 1.8, 0.01),
        (1, 36, 66, 2.2, 0.025),
        (1, 56, 46, 2.4, 0.035),
    ]

    var body: some View {
        TimelineView(.animation) { timeline in
            let elapsed = timeline.date.timeIntervalSince(token.startedAt)
            let p = reduceMotion ? min(1.0, elapsed / 0.22) : min(1.0, max(0.0, elapsed / duration))

            Canvas { ctx, size in
                if reduceMotion {
                    let alpha = sin(p * .pi) * 0.45
                    let fill: Color = token.toTheme == .light
                        ? Color(red: 0.980, green: 0.969, blue: 0.949, opacity: alpha)
                        : Color(red: 0.047, green: 0.075, blue: 0.110, opacity: alpha)
                    ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(fill))
                } else {
                    drawWave(ctx: &ctx, size: size, p: p)
                }
            }
            .ignoresSafeArea()
            .allowsHitTesting(false)
            .onChange(of: timeline.date) { _, newDate in
                let dt = newDate.timeIntervalSince(token.startedAt)
                let progress = reduceMotion ? dt / 0.22 : dt / duration
                let flipPoint = reduceMotion ? 0.45 : (token.toTheme == .light ? 0.74 : 0.16)
                if !flags.didFlip && progress >= flipPoint {
                    flags.didFlip = true
                    onFlipTheme(token.toTheme)
                }
                if !flags.didFinish && progress >= 1.0 {
                    flags.didFinish = true
                    if !flags.didFlip {
                        flags.didFlip = true
                        onFlipTheme(token.toTheme)
                    }
                    onComplete()
                }
            }
        }
        .onChange(of: token.id) { _, _ in
            flags = WaveProgressFlags()
        }
    }

    private func clamp01(_ v: Double) -> Double { min(1.0, max(0.0, v)) }

    private func smoothstep(_ a: Double, _ b: Double, _ x: Double) -> Double {
        let u = clamp01((x - a) / (b - a))
        return u * u * (3 - 2 * u)
    }

    private func sampleY(u: CGFloat, vw: CGFloat, ox: CGFloat, baseY: CGFloat, amp: CGFloat, phase: Double, splashAmp: CGFloat) -> CGFloat {
        let x = u * vw
        let du = Double(u)
        let w = 0.52 * sin(du * .pi * 2.4 + phase)
            + 0.30 * sin(du * .pi * 5.1 - phase * 1.45 + 1.1)
            + 0.18 * cos(du * .pi * 8.3 + phase * 0.9 - 0.6)
        let dx = x - ox
        let bump = splashAmp * exp(-(dx * dx) / (2 * 78 * 78))
        return baseY + CGFloat(w) * amp - bump
    }

    private func makePaths(vw: CGFloat, vh: CGFloat, ox: CGFloat, baseY: CGFloat, amp: CGFloat, phase: Double, splashAmp: CGFloat) -> (fill: Path, crest: Path) {
        let steps = 76
        var crest = Path()
        for i in 0...steps {
            let u = CGFloat(i) / CGFloat(steps)
            let x = u * vw
            let y = sampleY(u: u, vw: vw, ox: ox, baseY: baseY, amp: amp, phase: phase, splashAmp: splashAmp)
            if i == 0 {
                crest.move(to: CGPoint(x: x, y: y))
            } else {
                crest.addLine(to: CGPoint(x: x, y: y))
            }
        }
        var fill = crest
        fill.addLine(to: CGPoint(x: vw, y: vh + 60))
        fill.addLine(to: CGPoint(x: 0, y: vh + 60))
        fill.closeSubpath()
        return (fill, crest)
    }

    private func drawWave(ctx: inout GraphicsContext, size: CGSize, p: Double) {
        let vw = size.width
        let vh = size.height
        let ox = token.origin.x > 0 ? token.origin.x : vw - 76
        let oy = token.origin.y > 0 ? token.origin.y : 64
        let uOx = min(1, max(0, ox / max(1, vw)))

        let sandGradient = GraphicsContext.Shading.linearGradient(
            Gradient(colors: [
                Color(red: 1.000, green: 0.992, blue: 0.976),
                Color(red: 0.980, green: 0.969, blue: 0.949),
                Color(red: 0.945, green: 0.914, blue: 0.867),
            ]),
            startPoint: CGPoint(x: 0, y: 0),
            endPoint: CGPoint(x: 0, y: vh)
        )

        if token.toTheme == .light {
            // Rising sunlit sea-sand tide
            let fade = 1.0 - smoothstep(0.74, 1.0, p)
            ctx.opacity = fade
            let threadDrop = smoothstep(0.0, 0.21, p)
            let tideT = smoothstep(0.17, 0.74, p)
            let baseY = (vh + 84) * CGFloat(1 - tideT) + (-84) * CGFloat(tideT)
            let swell = CGFloat(sin(tideT * .pi))
            let amp: CGFloat = 14 + 28 * swell
            let phase = p * 8.4
            let splashEnv = CGFloat(sin(smoothstep(0.17, 0.62, p) * .pi))
            let splashAmp: CGFloat = 28 * splashEnv

            let back = makePaths(vw: vw, vh: vh, ox: ox, baseY: baseY - 24 * swell - 6, amp: amp * 1.18, phase: phase * 0.78 - 1.05, splashAmp: splashAmp * 1.12)
            let mid = makePaths(vw: vw, vh: vh, ox: ox, baseY: baseY - 12 * swell - 3, amp: amp * 1.08, phase: phase * 1.14 + 0.65, splashAmp: splashAmp * 0.92)
            let front = makePaths(vw: vw, vh: vh, ox: ox, baseY: baseY, amp: amp, phase: phase, splashAmp: splashAmp)

            ctx.fill(back.fill, with: .color(Color(red: 0.427, green: 0.702, blue: 0.737, opacity: 0.36)))
            ctx.fill(mid.fill, with: .color(Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.24)))
            ctx.fill(front.fill, with: sandGradient)

            let rimShading = GraphicsContext.Shading.linearGradient(
                Gradient(colors: [
                    Color(red: 0.427, green: 0.702, blue: 0.737, opacity: 0.8),
                    Color(red: 1.0, green: 0.992, blue: 0.976, opacity: 0.98),
                    Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.85),
                ]),
                startPoint: CGPoint(x: 0, y: baseY),
                endPoint: CGPoint(x: vw, y: baseY)
            )
            ctx.stroke(front.crest, with: rimShading, style: StrokeStyle(lineWidth: 2.2, lineCap: .round))

            let crestAtOx = sampleY(u: uOx, vw: vw, ox: ox, baseY: baseY, amp: amp, phase: phase, splashAmp: splashAmp)
            let endY = p < 0.21 ? oy + (vh - oy) * CGFloat(threadDrop) : max(oy, min(vh, crestAtOx + 2))
            let tAlpha = endY > oy + 6 ? (1 - smoothstep(0.62, 0.75, p)) * smoothstep(0.0, 0.04, p) : 0
            if tAlpha > 0.01 {
                var line = Path()
                line.move(to: CGPoint(x: ox, y: oy))
                line.addLine(to: CGPoint(x: ox, y: endY))
                let threadShading = GraphicsContext.Shading.linearGradient(
                    Gradient(colors: [
                        Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.35 * tAlpha),
                        Color(red: 1.0, green: 0.992, blue: 0.976, opacity: 0.95 * tAlpha),
                    ]),
                    startPoint: CGPoint(x: ox, y: oy),
                    endPoint: CGPoint(x: ox, y: endY)
                )
                ctx.stroke(line, with: threadShading, style: StrokeStyle(lineWidth: 1.5, lineCap: .round))
                let tipR: CGFloat = 2.6 + 1.4 * splashEnv
                ctx.fill(
                    Path(ellipseIn: CGRect(x: ox - tipR, y: endY - tipR, width: tipR * 2, height: tipR * 2)),
                    with: .color(Color.white.opacity(0.95 * tAlpha))
                )
            }

            let sBase = (p - 0.17) / 0.34
            if sBase > 0 && sBase < 1.05 {
                let anchorY = min(vh - 4, crestAtOx + 2)
                for d in Self.splashSeeds {
                    let s = clamp01((sBase - d.delay) / 0.85)
                    if s <= 0 || s >= 1 { continue }
                    let cs = CGFloat(s)
                    let dx = d.dir * d.vx * cs
                    let dy = -d.vy * cs + 46 * cs * cs
                    let rr = d.r * (1 - cs * 0.35)
                    let a = sin(s * .pi) * 0.9
                    ctx.fill(
                        Path(ellipseIn: CGRect(x: ox + dx - rr, y: anchorY + dy - rr, width: rr * 2, height: rr * 2)),
                        with: .color(Color(red: 1.0, green: 0.992, blue: 0.976, opacity: a))
                    )
                }
            }
        } else {
            // Receding ebb tide unveiling crisp Deep Tide UI above
            let fade = 1.0 - smoothstep(0.88, 1.0, p)
            ctx.opacity = fade
            let threadLaunch = smoothstep(0.0, 0.16, p)
            let ebbT = smoothstep(0.16, 0.88, p)

            if p < 0.16 {
                let y2 = oy + vh * 0.42 * CGFloat(threadLaunch)
                var line = Path()
                line.move(to: CGPoint(x: ox, y: oy))
                line.addLine(to: CGPoint(x: ox, y: y2))
                ctx.stroke(
                    line,
                    with: .color(Color(red: 0.176, green: 0.416, blue: 0.451, opacity: 0.85 * threadLaunch)),
                    style: StrokeStyle(lineWidth: 1.5, lineCap: .round)
                )
            } else {
                let baseY = (-72) * CGFloat(1 - ebbT) + (vh + 86) * CGFloat(ebbT)
                let swell = CGFloat(sin(ebbT * .pi))
                let amp: CGFloat = 14 + 28 * swell
                let phase = -p * 8.2 + 1.2
                let splashAmp: CGFloat = 24 * swell

                let back = makePaths(vw: vw, vh: vh, ox: ox, baseY: baseY - 24 * swell - 6, amp: amp * 1.18, phase: phase * 0.8 + 0.9, splashAmp: splashAmp * 1.1)
                let mid = makePaths(vw: vw, vh: vh, ox: ox, baseY: baseY - 12 * swell - 3, amp: amp * 1.08, phase: phase * 1.16 - 0.7, splashAmp: splashAmp * 0.9)
                let front = makePaths(vw: vw, vh: vh, ox: ox, baseY: baseY, amp: amp, phase: phase, splashAmp: splashAmp)

                ctx.fill(back.fill, with: .color(Color(red: 0.427, green: 0.702, blue: 0.737, opacity: 0.32)))
                ctx.fill(mid.fill, with: .color(Color(red: 0.875, green: 0.627, blue: 0.333, opacity: 0.22)))
                ctx.fill(front.fill, with: sandGradient)

                let rimShading = GraphicsContext.Shading.linearGradient(
                    Gradient(colors: [
                        Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.85),
                        Color(red: 0.965, green: 0.945, blue: 0.910, opacity: 0.98),
                        Color(red: 0.427, green: 0.702, blue: 0.737, opacity: 0.85),
                    ]),
                    startPoint: CGPoint(x: 0, y: baseY),
                    endPoint: CGPoint(x: vw, y: baseY)
                )
                ctx.stroke(front.crest, with: rimShading, style: StrokeStyle(lineWidth: 2.2, lineCap: .round))

                let crestAtOx = sampleY(u: uOx, vw: vw, ox: ox, baseY: baseY, amp: amp, phase: phase, splashAmp: splashAmp)
                let endY = max(oy, min(vh, crestAtOx + 2))
                let tAlpha = endY > oy + 8 ? (1 - smoothstep(0.76, 0.90, p)) * 0.90 : 0
                if tAlpha > 0.01 {
                    var line = Path()
                    line.move(to: CGPoint(x: ox, y: oy))
                    line.addLine(to: CGPoint(x: ox, y: endY))
                    let threadShading = GraphicsContext.Shading.linearGradient(
                        Gradient(colors: [
                            Color(red: 0.427, green: 0.702, blue: 0.737, opacity: 0.40 * tAlpha),
                            Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.88 * tAlpha),
                            Color(red: 0.949, green: 0.933, blue: 0.902, opacity: 0.98 * tAlpha),
                        ]),
                        startPoint: CGPoint(x: ox, y: oy),
                        endPoint: CGPoint(x: ox, y: endY)
                    )
                    ctx.stroke(line, with: threadShading, style: StrokeStyle(lineWidth: 1.5, lineCap: .round))
                    let tipR: CGFloat = 2.6 + 1.4 * swell
                    ctx.fill(
                        Path(ellipseIn: CGRect(x: ox - tipR, y: endY - tipR, width: tipR * 2, height: tipR * 2)),
                        with: .color(Color(red: 0.427, green: 0.702, blue: 0.737, opacity: tAlpha))
                    )
                }

                let sBase = (p - 0.24) / 0.56
                if sBase > 0 && sBase < 1.02 {
                    for d in Self.splashSeeds {
                        let s = clamp01((sBase - d.delay * 1.4) / 0.78)
                        if s <= 0 || s >= 1 { continue }
                        let cs = CGFloat(s)
                        let dx = d.dir * d.vx * 1.05 * cs
                        let dy = -d.vy * 0.72 * CGFloat(sin(s * .pi))
                        let rr = d.r * (1 - cs * 0.3)
                        let a = sin(s * .pi) * 0.82
                        let col = d.dir < 0
                            ? Color(red: 0.427, green: 0.702, blue: 0.737, opacity: a)
                            : Color(red: 0.965, green: 0.906, blue: 0.863, opacity: a)
                        ctx.fill(
                            Path(ellipseIn: CGRect(x: ox + dx - rr, y: crestAtOx + dy - 6 - rr, width: rr * 2, height: rr * 2)),
                            with: .color(col)
                        )
                    }
                }
            }
        }
    }
}
