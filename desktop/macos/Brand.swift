import AppKit

/// Shared by the icon builder and the menu bar. Coordinates are in a 100 pt
/// square, with the origin at bottom left. The gap keeps the ring open at 16 px.
enum Brand {
    static let name = "OpenMarketKit"
    static let ink = NSColor(srgbRed: 0x13 / 255, green: 0x49 / 255, blue: 0x72 / 255, alpha: 1)
    static let blue = NSColor(srgbRed: 0x24 / 255, green: 0x80 / 255, blue: 0xc6 / 255, alpha: 1)
    static let mist = NSColor(srgbRed: 0x81 / 255, green: 0xae / 255, blue: 0xcf / 255, alpha: 1)

    static func drawMark(_ context: CGContext, template: Bool) {
        context.saveGState()
        defer { context.restoreGState() }
        let foreground = template ? NSColor.black : NSColor.white
        context.setStrokeColor(foreground.cgColor)
        context.setLineCap(.round)
        context.setLineWidth(12)
        context.addArc(center: CGPoint(x: 49, y: 50), radius: 38,
                       startAngle: .pi / 4, endAngle: 1.75 * .pi, clockwise: false)
        context.strokePath()
        for (x, height) in [(36, 20), (58, 36), (80, 16)] {
            context.setStrokeColor((x == 80 && !template ? mist : foreground).cgColor)
            context.move(to: CGPoint(x: Double(x), y: 50 - Double(height) / 2))
            context.addLine(to: CGPoint(x: Double(x), y: 50 + Double(height) / 2))
            context.strokePath()
        }
    }
}
