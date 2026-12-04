import SwiftUI

struct VortexSyncToken: Equatable {
    let id = UUID()
    let hintText: String
    let savedText: String
    let startedAt: Date
}

private final class VortexProgressFlags {
    var didMidSync = false
    var didFinish = false
}

/// Native 60fps Full-Screen Fluid Vortex -> Canonical SecDogie Ocean Coral Morph overlay.
/// Mirrors secdogie.com's exact save/sync ocean-current choreography.
struct VortexCoralOverlay: View {
    let token: VortexSyncToken
    let palette: TidalCoralPalette
    let onMidSync: () -> Void
    let onComplete: () -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var flags = VortexProgressFlags()

    private let duration: TimeInterval = 0.96

    private struct RibbonSpec {
        let angle: Double
        let rScale: CGFloat
        let swirl: Double
        let width: CGFloat
        let tone: Int
    }

    private struct SparkSpec {
        let angle: Double
        let startR: CGFloat
        let speed: Double
        let size: CGFloat
        let tone: Int
    }

    private static let ambientRibbons: [RibbonSpec] = {
        var list: [RibbonSpec] = []
        list.reserveCapacity(16)
        for i in 0..<16 {
            let jitter: Double = (i % 2 == 0) ? 0.14 : -0.11
            let angle = (Double(i) / 16.0) * Double.pi * 2.0 + jitter
            let rScale: CGFloat = 0.70 + CGFloat(i % 4) * 0.11
            let swirl: Double = 2.35 + Double(i % 4) * 0.34
            let width: CGFloat = 1.9 + CGFloat(i % 3) * 1.4
            list.append(RibbonSpec(angle: angle, rScale: rScale, swirl: swirl, width: width, tone: i % 3))
        }
        return list
    }()

    private static let sparks: [SparkSpec] = {
        var list: [SparkSpec] = []
        list.reserveCapacity(32)
        for i in 0..<32 {
            let angle = (Double(i) / 32.0) * Double.pi * 2.0 + Double(i % 5) * 0.19
            let startR: CGFloat = 0.22 + CGFloat((i * 37) % 100) / 128.0
            let speed: Double = 0.85 + Double(i % 4) * 0.22
            let size: CGFloat = 1.3 + CGFloat(i % 3) * 0.85
            list.append(SparkSpec(angle: angle, startR: startR, speed: speed, size: size, tone: i % 3))
        }
        return list
    }()

    var body: some View {
        TimelineView(.animation) { timeline in
            let elapsed = timeline.date.timeIntervalSince(token.startedAt)
            let dur = reduceMotion ? 0.30 : duration
            let p = min(1.0, max(0.0, elapsed / dur))
            let stageAlpha = smoothstep(0.0, 0.09, p) * (1.0 - smoothstep(0.84, 1.0, p))
            let sealFade = reduceMotion
                ? smoothstep(0.0, 0.25, p) * (1.0 - smoothstep(0.75, 1.0, p))
                : smoothstep(0.42, 0.62, p) * (1.0 - smoothstep(0.84, 1.0, p))
            let settle = 1.0 - smoothstep(0.30, 0.60, p)
            let pulsePhase = clamp01((p - 0.56) / 0.28)
            let springBoost = sin(pulsePhase * .pi) * exp(-pulsePhase * 1.1) * 0.085
            let coralScale = reduceMotion ? (0.96 + 0.04 * sealFade) : (0.90 + 0.10 * (1.0 - settle) + springBoost)
            let coralRot = reduceMotion ? 0.0 : (-14.0 * settle)
            let hAlpha = smoothstep(0.18, 0.34, p) * (1.0 - smoothstep(0.84, 0.98, p))
            let hOffset = (1.0 - smoothstep(0.18, 0.42, p)) * 8.0

            ZStack {
                Rectangle()
                    .fill(
                        palette.isDark
                            ? Color(red: 0.047, green: 0.075, blue: 0.110, opacity: 0.72)
                            : Color(red: 0.980, green: 0.969, blue: 0.949, opacity: 0.68)
                    )
                    .background(.ultraThinMaterial)
                    .opacity(smoothstep(0.03, 0.22, p) * (1.0 - smoothstep(0.78, 0.98, p)))
                    .ignoresSafeArea()

                if !reduceMotion {
                    Canvas { ctx, size in
                        drawVortex(ctx: &ctx, size: size, p: p)
                    }
                    .ignoresSafeArea()
                }

                // Centered canonical Ocean Coral golden squircle seal + double tidal rings
                GeometryReader { geo in
                    let sealSize = min(196.0, geo.size.width * 0.50)
                    let center = CGPoint(x: geo.size.width * 0.5, y: geo.size.height * 0.5)

                    ZStack {
                        // Outer expanding tidal confirmation rings
                        if !reduceMotion {
                            let rt1 = clamp01((p - 0.54) / 0.38)
                            let ra1 = (rt1 > 0 && rt1 < 1) ? sin(rt1 * .pi) * 0.74 * (1 - rt1 * 0.3) : 0
                            Circle()
                                .stroke(palette.coral.opacity(ra1), lineWidth: 2.0)
                                .frame(width: sealSize * (0.92 + CGFloat(rt1) * 0.52), height: sealSize * (0.92 + CGFloat(rt1) * 0.52))

                            let rt2 = clamp01((p - 0.59) / 0.36)
                            let ra2 = (rt2 > 0 && rt2 < 1) ? sin(rt2 * .pi) * 0.58 * (1 - rt2 * 0.3) : 0
                            Circle()
                                .stroke(palette.celadon.opacity(ra2), lineWidth: 1.4)
                                .frame(width: sealSize * (0.86 + CGFloat(rt2) * 0.42), height: sealSize * (0.86 + CGFloat(rt2) * 0.42))
                        }

                        // Canonical Coral Seal (rotates independently so status capsule stays strictly horizontal)
                        ZStack {
                            Circle()
                                .fill(
                                    RadialGradient(
                                        colors: [
                                            palette.coral.opacity(palette.isDark ? 0.32 : 0.30),
                                            palette.celadon.opacity(0.14),
                                            .clear,
                                        ],
                                        center: .center,
                                        startRadius: 4,
                                        endRadius: sealSize * 0.62
                                    )
                                )
                                .frame(width: sealSize * 1.25, height: sealSize * 1.25)
                                .opacity(sealFade)

                            RoundedRectangle(cornerRadius: sealSize * 0.29, style: .continuous)
                                .fill(palette.paperPure.opacity(0.92))
                                .overlay(
                                    RoundedRectangle(cornerRadius: sealSize * 0.29, style: .continuous)
                                        .stroke(palette.coralBorder, lineWidth: 1.4)
                                )
                                .frame(width: sealSize, height: sealSize)
                                .opacity(sealFade)

                            let strokeGrad = LinearGradient(
                                colors: palette.isDark
                                    ? [Color(red: 0.784, green: 0.373, blue: 0.314), Color(red: 0.898, green: 0.510, blue: 0.435), Color(red: 0.984, green: 0.878, blue: 0.831)]
                                    : [Color(red: 0.561, green: 0.259, blue: 0.239), Color(red: 0.757, green: 0.337, blue: 0.278), Color(red: 0.910, green: 0.698, blue: 0.624)],
                                startPoint: .bottomLeading,
                                endPoint: .topTrailing
                            )

                            ForEach(0..<6, id: \.self) { idx in
                                let drawT = reduceMotion ? 1.0 : smoothstep(0.36 + Double(idx) * 0.02, 0.58 + Double(idx) * 0.018, p)
                                let vis = reduceMotion ? sealFade : smoothstep(0.34, 0.48, p)
                                CoralBranchShape(index: idx)
                                    .trim(from: 0, to: CGFloat(drawT))
                                    .stroke(
                                        strokeGrad,
                                        style: StrokeStyle(
                                            lineWidth: sealSize * CoralGeometry.strokeWidthRatios[idx],
                                            lineCap: .round,
                                            lineJoin: .round
                                        )
                                    )
                                    .frame(width: sealSize, height: sealSize)
                                    .shadow(color: palette.coral.opacity(palette.isDark ? 0.55 : 0.25), radius: 8)
                                    .opacity(vis)
                            }
                        }
                        .scaleEffect(coralScale)
                        .rotationEffect(.degrees(coralRot))
                    }
                    .position(center)

                    // Horizontal status capsule beneath the centered seal
                    Text(p >= 0.58 ? token.savedText : token.hintText)
                        .font(.system(size: 12, weight: .regular))
                        .foregroundStyle(palette.inkSoft)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(
                            Capsule()
                                .fill(palette.paperPure.opacity(0.94))
                                .overlay(Capsule().stroke(palette.hairlineStrong, lineWidth: 0.8))
                                .shadow(color: palette.shadowColor, radius: 10, y: 4)
                        )
                        .opacity(hAlpha)
                        .position(x: center.x, y: center.y + sealSize * 0.5 + 32 + CGFloat(hOffset))
                }
            }
            .opacity(stageAlpha)
            .allowsHitTesting(false)
            .onChange(of: timeline.date) { _, newDate in
                let progress = newDate.timeIntervalSince(token.startedAt) / dur
                if !flags.didMidSync && progress >= 0.50 {
                    flags.didMidSync = true
                    onMidSync()
                }
                if !flags.didFinish && progress >= 1.0 {
                    flags.didFinish = true
                    if !flags.didMidSync {
                        flags.didMidSync = true
                        onMidSync()
                    }
                    onComplete()
                }
            }
        }
        .onChange(of: token.id) { _, _ in
            flags = VortexProgressFlags()
        }
    }

    private func clamp01(_ v: Double) -> Double { min(1.0, max(0.0, v)) }

    private func smoothstep(_ a: Double, _ b: Double, _ x: Double) -> Double {
        let u = clamp01((x - a) / (b - a))
        return u * u * (3 - 2 * u)
    }

    private func drawVortex(ctx: inout GraphicsContext, size: CGSize, p: Double) {
        let cx = size.width * 0.5
        let cy = size.height * 0.5
        let maxR = hypot(size.width, size.height) * 0.56
        let sealSize = min(196.0, size.width * 0.50)
        let ambientEnv = sin(smoothstep(0.0, 0.74, p) * .pi)
        let shrink = CGFloat(1.0 - smoothstep(0.05, 0.68, p) * 0.84)

        let colors: [Color] = palette.isDark
            ? [palette.celadon, palette.coral, palette.ink]
            : [palette.celadon, palette.coral, palette.ink]

        if ambientEnv > 0.02 {
            // Soft concentric slipstream arcs
            for k in 0..<4 {
                let rRing = maxR * CGFloat(0.22 + Double(k) * 0.17) * CGFloat(1.0 - smoothstep(0.0, 0.72, p) * 0.70)
                if rRing < sealSize * 0.22 { continue }
                let startA = Angle(radians: -p * (4.4 + Double(k) * 0.7) + Double(k) * 1.65)
                var arc = Path()
                arc.addArc(center: CGPoint(x: cx, y: cy), radius: rRing, startAngle: startA, endAngle: startA + .radians(.pi * 1.18), clockwise: false)
                ctx.stroke(
                    arc,
                    with: .color(colors[k % 3].opacity(ambientEnv * (palette.isDark ? 0.24 : 0.17))),
                    style: StrokeStyle(lineWidth: 1.4 + CGFloat(k % 2) * 0.7, lineCap: .round)
                )
            }

            // 16 logarithmic-spiral ocean-fluid ribbons
            let segs = 24
            for rib in Self.ambientRibbons {
                var path = Path()
                for j in 0...segs {
                    let s = Double(j) / Double(segs)
                    let r = maxR * rib.rScale * shrink * CGFloat(pow(1.0 - s * 0.86, 1.32)) + sealSize * 0.08 * CGFloat(s)
                    let theta = rib.angle + rib.swirl * s - p * 5.2
                    let pt = CGPoint(x: cx + CGFloat(cos(theta)) * r, y: cy + CGFloat(sin(theta)) * r)
                    if j == 0 { path.move(to: pt) } else { path.addLine(to: pt) }
                }
                let baseCol = colors[rib.tone]
                let peak = ambientEnv * (palette.isDark ? 0.56 : 0.42)
                let shading = GraphicsContext.Shading.radialGradient(
                    Gradient(colors: [baseCol.opacity(peak * 0.94), baseCol.opacity(peak * 0.46), baseCol.opacity(0)]),
                    center: CGPoint(x: cx, y: cy),
                    startRadius: sealSize * 0.12,
                    endRadius: maxR * rib.rScale * shrink + 12
                )
                ctx.stroke(path, with: shading, style: StrokeStyle(lineWidth: rib.width * CGFloat(0.7 + 0.65 * ambientEnv), lineCap: .round, lineJoin: .round))
            }
        }

        // 6 Hero Coral-Morphing Streams aligning onto exact canonical coral coordinates
        let morphT = smoothstep(0.18, 0.56, p)
        let heroAlpha = smoothstep(0.03, 0.16, p) * (1.0 - smoothstep(0.54, 0.68, p))
        if heroAlpha > 0.01 {
            let unwind = (1.0 - morphT) * (1.0 - morphT)
            for b in 0..<6 {
                let pts = CoralGeometry.canonicalNormalized[b]
                let targetW = CoralGeometry.strokeWidthRatios[b] * sealSize
                let spin = -unwind * (1.85 + Double(b) * 0.14)
                let radialLift = CGFloat(unwind) * maxR * CGFloat(0.32 + (b == 0 ? 0.12 : 0.05 * Double(b % 3)))
                let cosS = CGFloat(cos(spin))
                let sinS = CGFloat(sin(spin))

                var path = Path()
                for (j, norm) in pts.enumerated() {
                    let s = CGFloat(j) / CGFloat(max(1, pts.count - 1))
                    let oxC = norm.x * sealSize
                    let oyC = norm.y * sealSize
                    let tailBoost = 1.0 + CGFloat(unwind) * (0.55 + 1.0 * s)
                    let rx = (oxC * cosS - oyC * sinS) * tailBoost
                    let ry = (oxC * sinS + oyC * cosS) * tailBoost
                    let tailAngle = Double(atan2(ry, rx)) - unwind * 0.88 * Double(s)
                    let pt = CGPoint(
                        x: cx + rx + CGFloat(cos(tailAngle)) * radialLift * (0.28 + 0.72 * s),
                        y: cy + ry + CGFloat(sin(tailAngle)) * radialLift * (0.28 + 0.72 * s)
                    )
                    if j == 0 { path.move(to: pt) } else { path.addLine(to: pt) }
                }

                let startColor = morphT < 0.45 ? palette.celadon : palette.coral
                ctx.stroke(
                    path,
                    with: .color(startColor.opacity(heroAlpha * 0.90)),
                    style: StrokeStyle(
                        lineWidth: 3.0 * CGFloat(1.0 - morphT) + targetW * CGFloat(morphT),
                        lineCap: .round,
                        lineJoin: .round
                    )
                )
            }
        }

        // 32 drifting inward sea sparks
        let sparkEnv = sin(smoothstep(0.04, 0.72, p) * .pi)
        if sparkEnv > 0.02 {
            for sp in Self.sparks {
                let r = maxR * sp.startR * CGFloat(max(0.06, 1.0 - p * 1.22 * sp.speed))
                let a = sp.angle - p * (5.2 * sp.speed) + Double(1.0 - r / maxR) * 1.9
                let rr = sp.size * CGFloat(0.65 + 0.55 * sparkEnv)
                let rect = CGRect(x: cx + CGFloat(cos(a)) * r - rr, y: cy + CGFloat(sin(a)) * r - rr, width: rr * 2, height: rr * 2)
                ctx.fill(Path(ellipseIn: rect), with: .color(colors[sp.tone].opacity(sparkEnv * (palette.isDark ? 0.75 : 0.48))))
            }
        }
    }
}
