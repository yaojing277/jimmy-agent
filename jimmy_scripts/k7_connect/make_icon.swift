// 產生 App 圖示：make_icon <輸出.iconset 資料夾>
import Cocoa
let out = CommandLine.arguments[1]
for (pt, scale) in [(16,1),(16,2),(32,1),(32,2),(128,1),(128,2),(256,1),(256,2),(512,1),(512,2)] {
    let px = CGFloat(pt * scale)
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(px), pixelsHigh: Int(px), bitsPerSample: 8,
        samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let box = NSRect(x: px*0.1, y: px*0.1, width: px*0.8, height: px*0.8)
    let path = NSBezierPath(roundedRect: box, xRadius: px*0.18, yRadius: px*0.18)
    NSGradient(starting: NSColor(red: 0.20, green: 0.52, blue: 1, alpha: 1),
               ending: NSColor(red: 0.06, green: 0.25, blue: 0.75, alpha: 1))!.draw(in: path, angle: -90)
    let cfg = NSImage.SymbolConfiguration(pointSize: px*0.34, weight: .medium)
        .applying(.init(paletteColors: [.white]))
    let sym = NSImage(systemSymbolName: "keyboard.fill", accessibilityDescription: nil)!.withSymbolConfiguration(cfg)!
    sym.draw(in: NSRect(x: (px-sym.size.width)/2, y: px*0.43, width: sym.size.width, height: sym.size.height))
    let s = NSAttributedString(string: "K7", attributes: [.font: NSFont.systemFont(ofSize: px*0.2, weight: .heavy),
                                                         .foregroundColor: NSColor.white])
    s.draw(at: NSPoint(x: (px-s.size().width)/2, y: px*0.17))
    NSGraphicsContext.restoreGraphicsState()
    let name = "icon_\(pt)x\(pt)\(scale == 2 ? "@2x" : "").png"
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out + "/" + name))
}
