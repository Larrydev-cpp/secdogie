import SwiftUI

/// Exact pure minimalist geometric horizontally flipped (mirrored asymmetric) Delta Δ
/// matching ``site/assets/rufa-delta.svg`` (64x64 viewBox).
struct RufaDeltaShape: Shape {
    func path(in rect: CGRect) -> Path {
        let sx = rect.width / 64.0
        let sy = rect.height / 64.0
        let ox = rect.minX
        let oy = rect.minY

        func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
            CGPoint(x: ox + x * sx, y: oy + y * sy)
        }

        var path = Path()
        path.move(to: pt(35.0, 8.0))
        path.addLine(to: pt(9.0, 54.0))
        path.addLine(to: pt(42.0, 54.0))
        path.addLine(to: pt(37.5, 45.5))
        path.addLine(to: pt(22.5, 45.5))
        path.addLine(to: pt(34.2, 23.5))
        path.addLine(to: pt(47.2, 46.5))
        path.addLine(to: pt(51.2, 54.0))
        path.addLine(to: pt(56.0, 54.0))
        path.closeSubpath()
        return path
    }
}

/// Crisp pure-black geometric badge displaying the mirrored Delta Δ mark.
struct RufaDeltaBadge: View {
    var size: CGFloat = 40
    var cornerRadius: CGFloat = 12
    var invertedOnBlack: Bool = true

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                .fill(invertedOnBlack ? Color.black : Color(red: 0.969, green: 0.961, blue: 1.0))
                .overlay(
                    RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                        .strokeBorder(
                            invertedOnBlack
                                ? Color.white.opacity(0.18)
                                : Color.black.opacity(0.14),
                            lineWidth: 1
                        )
                )

            RufaDeltaShape()
                .fill(invertedOnBlack ? Color.white : Color.black)
                .frame(width: size * 0.56, height: size * 0.56)
        }
        .frame(width: size, height: size)
        .shadow(color: Color.black.opacity(invertedOnBlack ? 0.36 : 0.14), radius: 10, x: 0, y: 4)
    }
}
