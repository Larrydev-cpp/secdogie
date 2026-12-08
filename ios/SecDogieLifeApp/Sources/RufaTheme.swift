import SwiftUI

/// Dual purple fluid visual themes for rufa v1.1 (Dark Purple default, Light Purple toggle).
enum RufaThemeMode: String, CaseIterable, Identifiable {
    case darkPurple = "dark"
    case lightPurple = "light"

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .darkPurple: return "暗紫（默认）"
        case .lightPurple: return "亮紫"
        }
    }

    var colorScheme: ColorScheme {
        self == .darkPurple ? .dark : .light
    }
}

/// Exact rufa v1.1 color tokens matching the Web portal and Metal shader.
enum RufaPalette {
    // Dark Purple Fluid (#0C0618 -> #1B0B36 -> #2D1159)
    static let darkVoid = Color(red: 0.047, green: 0.024, blue: 0.094)
    static let darkMid = Color(red: 0.106, green: 0.043, blue: 0.212)
    static let darkGlow = Color(red: 0.176, green: 0.067, blue: 0.349)

    // Light Purple Fluid (#F2ECFF -> #D9C8FF -> #BFA4FF)
    static let lightZenith = Color(red: 0.949, green: 0.925, blue: 1.000)
    static let lightMid = Color(red: 0.851, green: 0.784, blue: 1.000)
    static let lightDeep = Color(red: 0.749, green: 0.643, blue: 1.000)

    // Electric Blue (#007BFF -> #00D4FF)
    static let electricBlue = Color(red: 0.000, green: 0.482, blue: 1.000)
    static let electricMid = Color(red: 0.000, green: 0.659, blue: 1.000)
    static let electricCyan = Color(red: 0.000, green: 0.831, blue: 1.000)

    static let electricGradient = LinearGradient(
        colors: [electricBlue, electricMid, electricCyan],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    static func primaryText(_ mode: RufaThemeMode) -> Color {
        mode == .darkPurple
            ? Color(red: 0.969, green: 0.961, blue: 1.0)
            : Color(red: 0.075, green: 0.031, blue: 0.161)
    }

    static func secondaryText(_ mode: RufaThemeMode) -> Color {
        mode == .darkPurple
            ? Color(red: 0.78, green: 0.73, blue: 0.92)
            : Color(red: 0.31, green: 0.24, blue: 0.47)
    }

    static func subtleSurface(_ mode: RufaThemeMode) -> Color {
        mode == .darkPurple
            ? Color(red: 0.11, green: 0.055, blue: 0.22).opacity(0.76)
            : Color.white.opacity(0.80)
    }

    static func subtleStroke(_ mode: RufaThemeMode) -> Color {
        mode == .darkPurple
            ? Color.white.opacity(0.16)
            : Color(red: 0.176, green: 0.067, blue: 0.349).opacity(0.14)
    }
}

/// Restrained Pro Liquid Glass optical surface modifier reserved STRICTLY for:
/// 1) The bottom dialogue input capsule, and
/// 2) The initial transparent-glass frame of an emerging rufa dialogue card.
struct RufaProLiquidGlassModifier: ViewModifier {
    let theme: RufaThemeMode
    let cornerRadius: CGFloat

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
        content
            .background(
                shape
                    .fill(.ultraThinMaterial)
                    .overlay(
                        shape.fill(
                            theme == .darkPurple
                                ? Color(red: 0.09, green: 0.04, blue: 0.19).opacity(0.24)
                                : Color.white.opacity(0.24)
                        )
                    )
            )
            // Outer crisp Fresnel specular bevel
            .overlay(
                shape.strokeBorder(
                    LinearGradient(
                        colors: [
                            Color.white.opacity(theme == .darkPurple ? 0.88 : 0.96),
                            Color.white.opacity(0.18),
                            RufaPalette.electricCyan.opacity(theme == .darkPurple ? 0.36 : 0.24),
                            Color.white.opacity(0.58),
                        ],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    ),
                    lineWidth: 1.25
                )
            )
            // Inner delicate optical refraction rim
            .overlay(
                shape
                    .inset(by: 1.5)
                    .strokeBorder(
                        Color.white.opacity(theme == .darkPurple ? 0.14 : 0.45),
                        lineWidth: 0.6
                    )
            )
            .shadow(
                color: Color.black.opacity(theme == .darkPurple ? 0.46 : 0.14),
                radius: 20,
                x: 0,
                y: 10
            )
    }
}

extension View {
    func rufaProLiquidGlass(theme: RufaThemeMode, cornerRadius: CGFloat = 28) -> some View {
        modifier(RufaProLiquidGlassModifier(theme: theme, cornerRadius: cornerRadius))
    }
}
