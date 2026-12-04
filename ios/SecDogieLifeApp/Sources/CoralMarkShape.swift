import SwiftUI

/// Exact canonical SecDogie Ocean Coral geometry ported directly from ``site/assets/coral-icon.svg``
/// (viewBox 512x512): 1 diagonal parabolic stem + 5 gracefully anchored cubic branches.
enum CoralGeometry {
    static let strokeWidthRatios: [CGFloat] = [
        21.0 / 512.0, // Main stem
        15.0 / 512.0, // Branch 1: left sweeping frond
        15.0 / 512.0, // Branch 2: tall upper-left frond
        14.0 / 512.0, // Branch 3: upper-right fork
        14.0 / 512.0, // Branch 4: mid-right arm
        15.0 / 512.0, // Branch 5: lower-right arc
    ]

    static let sampleCount = 24

    /// Pre-sampled normalized points relative to icon center in [-0.5, 0.5].
    static let canonicalNormalized: [[CGPoint]] = [
        sampleQuad(
            CGPoint(x: 118, y: 394),
            CGPoint(x: 230, y: 290),
            CGPoint(x: 338, y: 116),
            steps: sampleCount
        ),
        sampleCubic(
            CGPoint(x: 188.6, y: 322.8),
            CGPoint(x: 180, y: 272),
            CGPoint(x: 156, y: 228),
            CGPoint(x: 118, y: 200),
            steps: sampleCount
        ),
        sampleCubic(
            CGPoint(x: 229, y: 272.5),
            CGPoint(x: 240, y: 210),
            CGPoint(x: 230, y: 158),
            CGPoint(x: 202, y: 112),
            steps: sampleCount
        ),
        sampleCubic(
            CGPoint(x: 281.9, y: 200.4),
            CGPoint(x: 322, y: 179),
            CGPoint(x: 362, y: 157),
            CGPoint(x: 396, y: 131),
            steps: sampleCount
        ),
        sampleCubic(
            CGPoint(x: 250.9, y: 244.6),
            CGPoint(x: 302, y: 249),
            CGPoint(x: 354, y: 240),
            CGPoint(x: 400, y: 216),
            steps: sampleCount
        ),
        sampleCubic(
            CGPoint(x: 229, y: 272.5),
            CGPoint(x: 262, y: 338),
            CGPoint(x: 312, y: 374),
            CGPoint(x: 384, y: 374),
            steps: sampleCount
        ),
    ]

    static func branchPath(index: Int, in rect: CGRect) -> Path {
        let sx = rect.width / 512.0
        let sy = rect.height / 512.0
        func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
            CGPoint(x: rect.minX + x * sx, y: rect.minY + y * sy)
        }
        var p = Path()
        switch index {
        case 0:
            p.move(to: pt(118, 394))
            p.addQuadCurve(to: pt(338, 116), control: pt(230, 290))
        case 1:
            p.move(to: pt(188.6, 322.8))
            p.addCurve(to: pt(118, 200), control1: pt(180, 272), control2: pt(156, 228))
        case 2:
            p.move(to: pt(229, 272.5))
            p.addCurve(to: pt(202, 112), control1: pt(240, 210), control2: pt(230, 158))
        case 3:
            p.move(to: pt(281.9, 200.4))
            p.addCurve(to: pt(396, 131), control1: pt(322, 179), control2: pt(362, 157))
        case 4:
            p.move(to: pt(250.9, 244.6))
            p.addCurve(to: pt(400, 216), control1: pt(302, 249), control2: pt(354, 240))
        default:
            p.move(to: pt(229, 272.5))
            p.addCurve(to: pt(384, 374), control1: pt(262, 338), control2: pt(312, 374))
        }
        return p
    }

    static func sheenPath(in rect: CGRect) -> Path {
        let sx = rect.width / 512.0
        let sy = rect.height / 512.0
        func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
            CGPoint(x: rect.minX + x * sx, y: rect.minY + y * sy)
        }
        var p = Path()
        p.move(to: pt(134, 378))
        p.addQuadCurve(to: pt(330, 128), control: pt(232, 286))
        p.move(to: pt(230, 262))
        p.addCurve(to: pt(206, 122), control1: pt(238, 208), control2: pt(228, 162))
        p.move(to: pt(241, 292))
        p.addCurve(to: pt(374, 370), control1: pt(272, 340), control2: pt(316, 369))
        return p
    }

    private static func sampleQuad(_ p0: CGPoint, _ p1: CGPoint, _ p2: CGPoint, steps: Int) -> [CGPoint] {
        (0...steps).map { i in
            let t = CGFloat(i) / CGFloat(steps)
            let mt = 1 - t
            let x = mt * mt * p0.x + 2 * mt * t * p1.x + t * t * p2.x
            let y = mt * mt * p0.y + 2 * mt * t * p1.y + t * t * p2.y
            return CGPoint(x: (x - 256) / 512, y: (y - 256) / 512)
        }
    }

    private static func sampleCubic(_ p0: CGPoint, _ p1: CGPoint, _ p2: CGPoint, _ p3: CGPoint, steps: Int) -> [CGPoint] {
        (0...steps).map { i in
            let t = CGFloat(i) / CGFloat(steps)
            let mt = 1 - t
            let x = mt * mt * mt * p0.x
                + 3 * mt * mt * t * p1.x
                + 3 * mt * t * t * p2.x
                + t * t * t * p3.x
            let y = mt * mt * mt * p0.y
                + 3 * mt * mt * t * p1.y
                + 3 * mt * t * t * p2.y
                + t * t * t * p3.y
            return CGPoint(x: (x - 256) / 512, y: (y - 256) / 512)
        }
    }
}

struct CoralBranchShape: Shape {
    let index: Int

    func path(in rect: CGRect) -> Path {
        CoralGeometry.branchPath(index: index, in: rect)
    }
}

/// Compact pure-vector Ocean Coral brand seal matching ``site/assets/coral-icon.svg``.
struct CoralBrandSeal: View {
    let size: CGFloat
    let isDark: Bool

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
                .fill(
                    LinearGradient(
                        colors: isDark
                            ? [Color(red: 0.11, green: 0.15, blue: 0.21), Color(red: 0.08, green: 0.11, blue: 0.16)]
                            : [Color(red: 1.0, green: 0.992, blue: 0.984), Color(red: 0.953, green: 0.929, blue: 0.894)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )
                .overlay(
                    RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
                        .stroke(
                            isDark
                                ? Color(red: 0.949, green: 0.933, blue: 0.902, opacity: 0.14)
                                : Color(red: 0.075, green: 0.145, blue: 0.173, opacity: 0.12),
                            lineWidth: 0.8
                        )
                )

            let gradient = LinearGradient(
                colors: isDark
                    ? [Color(red: 0.784, green: 0.373, blue: 0.314), Color(red: 0.898, green: 0.510, blue: 0.435), Color(red: 0.984, green: 0.878, blue: 0.831)]
                    : [Color(red: 0.561, green: 0.259, blue: 0.239), Color(red: 0.757, green: 0.337, blue: 0.278), Color(red: 0.910, green: 0.698, blue: 0.624)],
                startPoint: .bottomLeading,
                endPoint: .topTrailing
            )

            ForEach(0..<6, id: \.self) { idx in
                CoralBranchShape(index: idx)
                    .stroke(
                        gradient,
                        style: StrokeStyle(
                            lineWidth: max(1.3, size * CoralGeometry.strokeWidthRatios[idx] * 1.15),
                            lineCap: .round,
                            lineJoin: .round
                        )
                    )
            }
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}
