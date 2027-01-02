import AppKit
import SwiftUI

@MainActor
enum ScreenshotRenderer {
    static func renderAll(to outputDir: String) {
        let fm = FileManager.default
        let outURL = URL(fileURLWithPath: outputDir, isDirectory: true)
        try? fm.createDirectory(at: outURL, withIntermediateDirectories: true)

        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let darkAppearance = NSAppearance(named: .darkAqua)
        app.appearance = darkAppearance

        let service = TokenWhackService(demoMode: true)
        let tabs: [(HUDTab, String)] = [
            (.setup, "setup.png"),
            (.models, "models.png"),
            (.rules, "agent-rules.png"),
            (.metrics, "metrics.png"),
            (.quotas, "quotas.png"),
        ]

        for (tab, filename) in tabs {
            service.selectedTab = tab
            let root = HUDPopoverView(service: service, boundedScroll: false)
                .background(Color(red: 0.11, green: 0.12, blue: 0.14))
                .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .stroke(Color.white.opacity(0.10), lineWidth: 1)
                )
                .shadow(color: Color.black.opacity(0.45), radius: 18, x: 0, y: 10)
                .padding(24)
                .background(Color(red: 0.05, green: 0.07, blue: 0.09))
                .environment(\.colorScheme, .dark)

            let hosting = NSHostingView(rootView: root)
            hosting.appearance = darkAppearance

            let fitting = hosting.fittingSize
            let targetSize = NSSize(width: max(458, ceil(fitting.width)), height: ceil(fitting.height))
            hosting.frame = NSRect(origin: .zero, size: targetSize)

            let window = NSWindow(
                contentRect: NSRect(origin: NSPoint(x: -10000, y: -10000), size: targetSize),
                styleMask: [.borderless],
                backing: .buffered,
                defer: false
            )
            window.appearance = darkAppearance
            window.backgroundColor = NSColor(calibratedRed: 0.05, green: 0.07, blue: 0.09, alpha: 1.0)
            window.contentView = hosting
            window.setContentSize(targetSize)
            window.orderFrontRegardless()

            // Pump the run loop briefly so Swift Charts & ScrollViews settle layout cleanly.
            for _ in 0..<8 {
                RunLoop.main.run(until: Date().addingTimeInterval(0.05))
                hosting.layoutSubtreeIfNeeded()
                hosting.displayIfNeeded()
            }

            let scale: CGFloat = 2.0
            let pixelW = Int(targetSize.width * scale)
            let pixelH = Int(targetSize.height * scale)

            guard let rep = NSBitmapImageRep(
                bitmapDataPlanes: nil,
                pixelsWide: pixelW,
                pixelsHigh: pixelH,
                bitsPerSample: 8,
                samplesPerPixel: 4,
                hasAlpha: true,
                isPlanar: false,
                colorSpaceName: .deviceRGB,
                bytesPerRow: 0,
                bitsPerPixel: 0
            ) else {
                fputs("❌ Failed to allocate bitmap for \(filename)\n", stderr)
                continue
            }
            rep.size = targetSize
            hosting.cacheDisplay(in: hosting.bounds, to: rep)

            guard let pngData = rep.representation(using: .png, properties: [:]) else {
                fputs("❌ Failed to encode PNG for \(filename)\n", stderr)
                continue
            }

            let fileURL = outURL.appendingPathComponent(filename)
            do {
                try pngData.write(to: fileURL)
                print("📸 Rendered \(fileURL.path) (\(pixelW)x\(pixelH))")
            } catch {
                fputs("❌ Failed to write \(fileURL.path): \(error)\n", stderr)
            }

            window.orderOut(nil)
            window.close()
        }
    }
}
