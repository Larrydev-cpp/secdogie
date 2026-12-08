import SwiftUI

/// Exact pure minimalist geometric Delta Δ with bold right edge
/// matching ``site/assets/rufa-delta.svg`` (64x64 viewBox).
/// Outer subpath is clockwise and inner cutout is counter-clockwise so both
/// non-zero and even-odd fill rules produce a crisp hollow Delta mark.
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
        // Outer equilateral triangle (clockwise)
        path.move(to: pt(32.0, 8.0))
        path.addLine(to: pt(56.0, 54.0))
        path.addLine(to: pt(8.0, 54.0))
        path.closeSubpath()

        // Inner cutout shifted left so the right diagonal leg is bold (counter-clockwise)
        path.move(to: pt(27.1, 26.6))
        path.addLine(to: pt(15.2, 49.5))
        path.addLine(to: pt(39.0, 49.5))
        path.closeSubpath()
        return path
    }
}

/// Crisp pure-black geometric badge displaying the right-bolded Delta Δ mark.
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
                .fill(
                    invertedOnBlack ? Color.white : Color.black,
                    style: FillStyle(eoFill: true)
                )
                .frame(width: size * 0.56, height: size * 0.56)
        }
        .frame(width: size, height: size)
        .shadow(color: Color.black.opacity(invertedOnBlack ? 0.36 : 0.14), radius: 10, x: 0, y: 4)
    }
}
