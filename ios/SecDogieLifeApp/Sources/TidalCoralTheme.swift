import SwiftUI

/// Dual hand-tuned themes matching secdogie.com's original "Tidal Coral" (潮汐珊瑚) design language.
public enum TidalThemeMode: String, CaseIterable, Sendable {
    case light // 浅海晨光
    case dark  // 深海夜潮

    var colorScheme: ColorScheme {
        self == .dark ? .dark : .light
    }

    var toggled: TidalThemeMode {
        self == .dark ? .light : .dark
    }
}

/// Accessible (WCAG >= 4.5:1) color palette with zero purple-on-dark clichés.
struct TidalCoralPalette: Sendable {
    let canvas: Color
    let paperPure: Color
    let paperTint: Color
    let glass: Color
    let ink: Color
    let inkSoft: Color
    let inkMuted: Color
    let coral: Color
    let coralSoft: Color
    let coralBorder: Color
    let coralCard: Color
    let celadon: Color
    let celadonSoft: Color
    let celadonBorder: Color
    let amber: Color
    let amberSoft: Color
    let amberCard: Color
    let amberBorder: Color
    let sage: Color
    let hairline: Color
    let hairlineStrong: Color
    let shadowColor: Color
    let isDark: Bool

    static let light = TidalCoralPalette(
        canvas: Color(red: 0.980, green: 0.969, blue: 0.949),       // #FAF7F2
        paperPure: Color(red: 1.000, green: 0.992, blue: 0.976),    // #FFFDF9
        paperTint: Color(red: 0.953, green: 0.929, blue: 0.890),    // #F3EDE3
        glass: Color(red: 0.980, green: 0.969, blue: 0.949, opacity: 0.88),
        ink: Color(red: 0.075, green: 0.145, blue: 0.173),          // #13252C
        inkSoft: Color(red: 0.180, green: 0.282, blue: 0.318),      // #2E4851
        inkMuted: Color(red: 0.325, green: 0.408, blue: 0.435),     // #53686F
        coral: Color(red: 0.757, green: 0.337, blue: 0.278),        // #C15647
        coralSoft: Color(red: 0.757, green: 0.337, blue: 0.278, opacity: 0.11),
        coralBorder: Color(red: 0.757, green: 0.337, blue: 0.278, opacity: 0.38),
        coralCard: Color(red: 1.000, green: 0.973, blue: 0.961),    // #FFF8F5
        celadon: Color(red: 0.176, green: 0.416, blue: 0.451),      // #2D6A73
        celadonSoft: Color(red: 0.176, green: 0.416, blue: 0.451, opacity: 0.10),
        celadonBorder: Color(red: 0.176, green: 0.416, blue: 0.451, opacity: 0.30),
        amber: Color(red: 0.698, green: 0.478, blue: 0.204),        // #B27A34
        amberSoft: Color(red: 0.698, green: 0.478, blue: 0.204, opacity: 0.11),
        amberCard: Color(red: 0.984, green: 0.961, blue: 0.922),    // #FBF5EB
        amberBorder: Color(red: 0.698, green: 0.478, blue: 0.204, opacity: 0.48),
        sage: Color(red: 0.302, green: 0.455, blue: 0.412),         // #4D7469
        hairline: Color(red: 0.075, green: 0.145, blue: 0.173, opacity: 0.10),
        hairlineStrong: Color(red: 0.075, green: 0.145, blue: 0.173, opacity: 0.20),
        shadowColor: Color(red: 0.075, green: 0.145, blue: 0.173, opacity: 0.06),
        isDark: false
    )

    static let dark = TidalCoralPalette(
        canvas: Color(red: 0.047, green: 0.075, blue: 0.110),       // #0C131C
        paperPure: Color(red: 0.075, green: 0.106, blue: 0.149),    // #131B26
        paperTint: Color(red: 0.102, green: 0.141, blue: 0.200),    // #1A2433
        glass: Color(red: 0.047, green: 0.075, blue: 0.110, opacity: 0.88),
        ink: Color(red: 0.949, green: 0.933, blue: 0.902),          // #F2EEE6
        inkSoft: Color(red: 0.776, green: 0.816, blue: 0.847),      // #C6D0D8
        inkMuted: Color(red: 0.561, green: 0.631, blue: 0.682),     // #8FA1AE
        coral: Color(red: 0.898, green: 0.510, blue: 0.435),        // #E5826F
        coralSoft: Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.15),
        coralBorder: Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.44),
        coralCard: Color(red: 0.110, green: 0.098, blue: 0.125),    // #1C1920
        celadon: Color(red: 0.427, green: 0.702, blue: 0.737),      // #6DB3BC
        celadonSoft: Color(red: 0.427, green: 0.702, blue: 0.737, opacity: 0.14),
        celadonBorder: Color(red: 0.427, green: 0.702, blue: 0.737, opacity: 0.36),
        amber: Color(red: 0.875, green: 0.627, blue: 0.333),        // #DFA055
        amberSoft: Color(red: 0.875, green: 0.627, blue: 0.333, opacity: 0.14),
        amberCard: Color(red: 0.106, green: 0.114, blue: 0.125),    // #1B1D20
        amberBorder: Color(red: 0.875, green: 0.627, blue: 0.333, opacity: 0.56),
        sage: Color(red: 0.471, green: 0.663, blue: 0.604),         // #78A99A
        hairline: Color(red: 0.949, green: 0.933, blue: 0.902, opacity: 0.10),
        hairlineStrong: Color(red: 0.949, green: 0.933, blue: 0.902, opacity: 0.22),
        shadowColor: Color(red: 0.008, green: 0.024, blue: 0.047, opacity: 0.36),
        isDark: true
    )

    static func forMode(_ mode: TidalThemeMode) -> TidalCoralPalette {
        mode == .dark ? .dark : .light
    }
}

/// Subtle edge watercolor washes (light) or pelagic glow + calm breathing starlight micro-dots (dark).
struct TidalAmbientBackdrop: View {
    let palette: TidalCoralPalette
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var starBright = false

    private static let stars: [(Double, Double, Double)] = [
        (0.09, 0.14, 1.3), (0.24, 0.08, 1.1), (0.41, 0.20, 1.4),
        (0.58, 0.11, 1.0), (0.74, 0.18, 1.3), (0.89, 0.09, 1.1),
        (0.14, 0.56, 1.0), (0.08, 0.82, 1.2), (0.31, 0.90, 1.1),
        (0.76, 0.80, 1.2), (0.92, 0.70, 1.3), (0.62, 0.92, 1.0),
    ]

    var body: some View {
        ZStack {
            palette.canvas.ignoresSafeArea()

            GeometryReader { geo in
                let w = geo.size.width
                let h = geo.size.height
                ZStack {
                    if palette.isDark {
                        Circle()
                            .fill(Color(red: 0.176, green: 0.416, blue: 0.451, opacity: 0.22))
                            .frame(width: w * 0.95, height: w * 0.95)
                            .blur(radius: 75)
                            .position(x: w * 0.12, y: h * 0.12)

                        Circle()
                            .fill(Color(red: 0.898, green: 0.510, blue: 0.435, opacity: 0.11))
                            .frame(width: w * 0.78, height: w * 0.78)
                            .blur(radius: 80)
                            .position(x: w * 0.88, y: h * 0.16)

                        Circle()
                            .fill(Color(red: 0.176, green: 0.416, blue: 0.451, opacity: 0.18))
                            .frame(width: w * 0.88, height: w * 0.88)
                            .blur(radius: 85)
                            .position(x: w * 0.84, y: h * 0.88)

                        Canvas { ctx, size in
                            for (idx, s) in Self.stars.enumerated() {
                                let pt = CGPoint(x: s.0 * size.width, y: s.1 * size.height)
                                let r = s.2
                                let rect = CGRect(x: pt.x - r, y: pt.y - r, width: r * 2, height: r * 2)
                                let color: Color = idx % 3 == 0
                                    ? Color(red: 0.949, green: 0.933, blue: 0.902, opacity: 0.45)
                                    : (idx % 3 == 1
                                        ? Color(red: 0.663, green: 0.827, blue: 0.847, opacity: 0.36)
                                        : Color(red: 0.957, green: 0.741, blue: 0.686, opacity: 0.32))
                                ctx.fill(Path(ellipseIn: rect), with: .color(color))
                            }
                        }
                        .opacity(starBright ? 0.75 : 0.38)
                        .onAppear {
                            guard !reduceMotion else { return }
                            withAnimation(.easeInOut(duration: 7.5).repeatForever(autoreverses: true)) {
                                starBright = true
                            }
                        }
                    } else {
                        Circle()
                            .fill(Color(red: 0.886, green: 0.659, blue: 0.573, opacity: 0.24))
                            .frame(width: w * 0.92, height: w * 0.92)
                            .blur(radius: 70)
                            .position(x: w * 0.10, y: h * 0.10)

                        Circle()
                            .fill(Color(red: 0.533, green: 0.737, blue: 0.753, opacity: 0.20))
                            .frame(width: w * 0.80, height: w * 0.80)
                            .blur(radius: 75)
                            .position(x: w * 0.56, y: h * 0.05)

                        Circle()
                            .fill(Color(red: 0.922, green: 0.776, blue: 0.620, opacity: 0.22))
                            .frame(width: w * 0.84, height: w * 0.84)
                            .blur(radius: 75)
                            .position(x: w * 0.90, y: h * 0.86)
                    }
                }
            }
            .ignoresSafeArea()
            .allowsHitTesting(false)
        }
    }
}
