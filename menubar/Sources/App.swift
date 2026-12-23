import SwiftUI

enum BarTitle: String, CaseIterable {
    case today, hour, limit, none

    var label: String {
        switch self {
        case .today: "Cost today"
        case .hour: "Cost in the last hour"
        case .limit: "Lowest limit left"
        case .none: "Icon only"
        }
    }

    func text(_ status: Status?) -> String {
        guard let status else { return "" }
        switch self {
        case .today: return "$\(Int(status.todayCost.rounded()))"
        case .hour: return "$\(Int(status.hourCost.rounded()))/h"
        case .limit:
            return status.tightest.first.map { "\(Int(($0 * 100).rounded()))%" } ?? ""
        case .none: return ""
        }
    }
}

/// One bar per account, up to five with the least left. Its height is the lowest limit left on that account.
func barIcon(_ status: Status?) -> NSImage {
    let levels = status?.tightest.prefix(5).map { $0 } ?? []
    let bars = levels.isEmpty ? [0.4, 1, 0.7] : levels
    let size = NSSize(width: Double(bars.count) * 5 - 2, height: 14)
    let image = NSImage(size: size, flipped: false) { _ in
        for (index, level) in bars.enumerated() {
            let track = NSRect(x: Double(index) * 5, y: 0, width: 3, height: size.height)
            NSColor.black.withAlphaComponent(0.3).setFill()
            NSBezierPath(roundedRect: track, xRadius: 1.5, yRadius: 1.5).fill()
            NSColor.black.setFill()
            let fill = NSRect(x: track.minX, y: 0, width: 3, height: max(1.5, size.height * level))
            NSBezierPath(roundedRect: fill, xRadius: 1.5, yRadius: 1.5).fill()
        }
        return true
    }
    image.isTemplate = true
    return image
}

@main
struct TokenburnApp: App {
    @NSApplicationDelegateAdaptor private var delegate: Delegate
    @AppStorage("title") private var title = BarTitle.today

    var body: some Scene {
        MenuBarExtra {
            Panel(feed: delegate.feed)
                .task { await delegate.feed.refresh(ifOlderThan: 30) }
        } label: {
            let status = delegate.feed.status
            Image(nsImage: barIcon(status))
            Text(title.text(status))
        }
        .menuBarExtraStyle(.window)
        Settings { SettingsView(feed: delegate.feed) }
    }
}

@MainActor
final class Delegate: NSObject, NSApplicationDelegate {
    let feed = Feed()

    func applicationDidFinishLaunching(_: Notification) {
        if let flag = CommandLine.arguments.firstIndex(of: "--snapshot") {
            Task {
                await feed.refresh()
                await feed.loadSources()
                snapshot(to: CommandLine.arguments[flag + 1])
                NSApp.terminate(nil)
            }
            return
        }
        Task { await feed.run() }
    }

    func applicationWillTerminate(_: Notification) { feed.stop() }

    /// Draws the panel and the menu bar label to PNG files, so changes can be checked without clicking.
    private func snapshot(to path: String) {
        for (name, look) in [("light", NSAppearance.Name.aqua), ("dark", .darkAqua)] {
            let bar = HStack(spacing: 4) {
                Image(nsImage: barIcon(feed.status))
                ForEach(BarTitle.allCases, id: \.self) { Text($0.text(self.feed.status)).padding(.trailing, 12) }
            }
            let panels = VStack(alignment: .leading, spacing: 0) {
                bar.padding(14)
                HStack(alignment: .top, spacing: 16) {
                    ForEach([nil, "Claude 1", "today"], id: \.self) { Panel(feed: self.feed, open: $0) }
                }
            }
            draw(panels, look, to: "\(path)-\(name).png")
            draw(SettingsView(feed: feed), look, to: "\(path)-settings-\(name).png")
        }
    }

    private func draw(_ content: some View, _ look: NSAppearance.Name, to path: String) {
        let view = NSHostingView(rootView: content.background(Color(nsColor: .windowBackgroundColor)))
        view.appearance = NSAppearance(named: look)
        view.frame.size = view.fittingSize
        let window = NSWindow(contentRect: view.frame, styleMask: .borderless, backing: .buffered, defer: false)
        window.contentView = view
        view.layoutSubtreeIfNeeded()
        guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: bitmap)
        try? bitmap.representation(using: .png, properties: [:])?.write(to: URL(filePath: path))
    }
}
