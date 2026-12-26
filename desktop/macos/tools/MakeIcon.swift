import AppKit

@main
enum MakeIcon {
    static func main() throws {
        let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        for points in [16, 32, 128, 256, 512] {
            for scale in [1, 2] {
                let side = points * scale
                let bitmap = NSBitmapImageRep(
                    bitmapDataPlanes: nil, pixelsWide: side, pixelsHigh: side, bitsPerSample: 8,
                    samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                    bytesPerRow: 0, bitsPerPixel: 0
                )!
                let context = NSGraphicsContext(bitmapImageRep: bitmap)!.cgContext
                context.scaleBy(x: CGFloat(side) / 100, y: CGFloat(side) / 100)
                context.clear(CGRect(x: 0, y: 0, width: 100, height: 100))
                let bounds = CGRect(x: 9, y: 9, width: 82, height: 82)
                let tile = CGPath(roundedRect: bounds, cornerWidth: 19, cornerHeight: 19, transform: nil)
                context.saveGState()
                context.setShadow(offset: CGSize(width: 0, height: -2), blur: CGFloat(side) * 0.035,
                                  color: Brand.ink.withAlphaComponent(0.28).cgColor)
                context.setFillColor(Brand.ink.cgColor)
                context.addPath(tile)
                context.fillPath()
                context.restoreGState()
                context.addPath(tile)
                context.clip()
                let wash = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
                                      colors: [Brand.ink.cgColor, Brand.blue.cgColor] as CFArray,
                                      locations: nil)!
                context.drawLinearGradient(wash, start: CGPoint(x: 80, y: 9),
                                           end: CGPoint(x: 20, y: 91),
                                           options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
                // Slightly enlarge the glyph at small sizes to keep the counters clear.
                let inset: CGFloat = points <= 32 ? 14 : 18
                context.translateBy(x: inset, y: inset)
                context.scaleBy(x: 1 - inset / 50, y: 1 - inset / 50)
                Brand.drawMark(context, template: false)
                let suffix = scale == 1 ? "" : "@2x"
                let filename = "icon_\(points)x\(points)\(suffix).png"
                let image = bitmap.representation(using: .png, properties: [:])!
                try image.write(to: directory.appendingPathComponent(filename))
            }
        }
    }
}
