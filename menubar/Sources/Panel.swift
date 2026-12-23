import Charts
import SwiftUI

enum Format {
    static func dollars(_ value: Double) -> String {
        value.formatted(.currency(code: "USD").locale(Locale(identifier: "en_US")).precision(.fractionLength(value < 1000 ? 2 : 0)))
    }

    static func tokens(_ value: Double) -> String {
        value.formatted(.number.notation(.compactName).precision(.significantDigits(1...3)).locale(Locale(identifier: "en_US")))
    }

    /// "2d 9h", "4h 7m", "12m".
    static func span(to date: Date, from now: Date) -> String {
        let minutes = max(0, Int((date.timeIntervalSince(now) / 60).rounded(.up)))
        let (days, hours) = (minutes / 1440, minutes / 60 % 24)
        if days > 0 { return hours > 0 ? "\(days)d \(hours)h" : "\(days)d" }
        if hours > 0 { return minutes % 60 > 0 ? "\(hours)h \(minutes % 60)m" : "\(hours)h" }
        return "\(minutes)m"
    }

    static func moment(_ date: Date) -> String {
        date.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).hour().minute())
    }
}

/// The colors the dashboard uses, in the same order.
private let palette: [Color] = [.blue, .orange, .green, .purple, .yellow, .pink, .teal]

/// The system red is too dark on dark glass.
private let warning = Color(nsColor: NSColor(name: nil) { look in
    look.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? NSColor(red: 1, green: 0.6, blue: 0.56, alpha: 1) : NSColor(red: 0.75, green: 0.1, blue: 0.1, alpha: 1)
})

private func percent(_ left: Double) -> String { "\(Int((left * 100).rounded()))%" }

/// Everything is one line until it is clicked. Only one line is open at a time, so the panel stays short.
struct Panel: View {
    let feed: Feed
    var now = Date.now
    @State var open: String?
    @Environment(\.openURL) private var openURL
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            if let status = feed.status {
                line("today") { TodayLine(status: status) } more: { TodayMore(status: status) }
                // A menu taller than the screen cannot be used, so a long list scrolls.
                if status.accounts.count > 8 {
                    ScrollView { accounts(status) }.frame(height: 480)
                } else {
                    accounts(status)
                }
                if status.accounts.isEmpty { Note(text: "Choose the subscriptions to check in Settings.", icon: "gearshape") }
                ForEach(status.problems, id: \.name) { Note(text: "\($0.name): \($0.text)") }
            } else if feed.error == nil {
                ProgressView().controlSize(.small).frame(maxWidth: .infinity, minHeight: 80)
            }
            if let error = feed.error { Note(text: "Could not read usage: \(error)") }
            footer
        }
        .padding(10)
        .frame(width: 320)
    }

    private func accounts(_ status: Status) -> some View {
        VStack(spacing: 4) {
            ForEach(Array(status.accounts.enumerated()), id: \.offset) { index, account in
                line("\(index)") {
                    AccountLine(account: account, now: now, color: palette[index % palette.count])
                } more: {
                    AccountMore(account: account, now: now, color: palette[index % palette.count])
                }
            }
        }
    }

    private func line(_ id: String, @ViewBuilder _ short: () -> some View, @ViewBuilder more: () -> some View) -> some View {
        let isOpen = open == id
        return VStack(alignment: .leading, spacing: 12) {
            Button {
                withAnimation(.snappy(duration: 0.25)) { open = isOpen ? nil : id }
            } label: {
                HStack(spacing: 10) {
                    short()
                    Image(systemName: "chevron.right")
                        .font(.system(size: 9, weight: .bold))
                        .foregroundStyle(.tertiary)
                        .rotationEffect(.degrees(isOpen ? 90 : 0))
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(isOpen ? "Shows less" : "Shows more")
            if isOpen { more().transition(.opacity) }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .modifier(Glass(on: isOpen))
    }

    private var footer: some View {
        HStack(spacing: 12) {
            Button("Dashboard") {
                Task {
                    await feed.startDashboard()
                    openURL(Feed.dashboard)
                }
            }
            .buttonStyle(.plain)
            .fontWeight(.semibold)
            Spacer()
            if let status = feed.status {
                Text(status.generated.formatted(date: .omitted, time: .shortened)).foregroundStyle(.secondary).help("Last updated")
            }
            Button { Task { await feed.refresh(force: true) } } label: { Image(systemName: "arrow.clockwise") }
                .buttonStyle(.plain)
                .disabled(feed.loading)
                .help("Refresh")
                .accessibilityLabel("Refresh")
            Menu {
                Button("Settings…") {
                    NSApp.activate()
                    openSettings()
                }
                Button("Quit tokenburn") { NSApp.terminate(nil) }
            } label: {
                Image(systemName: "gearshape")
            }
            .menuStyle(.button)
            .buttonStyle(.plain)
            .menuIndicator(.hidden)
            .fixedSize()
            .accessibilityLabel("More")
        }
        .font(.system(size: 12))
        .padding(.horizontal, 12)
        .padding(.top, 8)
        .padding(.bottom, 4)
    }
}

/// The open line sits on its own piece of glass. Macs older than macOS 26 get the plain material.
private struct Glass: ViewModifier {
    let on: Bool

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 16, style: .continuous)
        if !on {
            content
        } else if #available(macOS 26, *) {
            // Behind the content, because glass recolors whatever it is put on.
            content.background { Color.clear.glassEffect(.regular, in: shape) }
        } else {
            content.background(.regularMaterial, in: shape).overlay(shape.strokeBorder(.white.opacity(0.15)))
        }
    }
}

// MARK: - Today

private struct TodayLine: View {
    let status: Status

    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(Format.dollars(status.todayCost)).font(.system(size: 32, weight: .semibold)).tracking(-0.8)
            Text("burned today").font(.system(size: 12)).foregroundStyle(.secondary)
        }
        .monospacedDigit()
        Spacer()
    }
}

private struct TodayMore: View {
    let status: Status

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(spacing: 4) {
                Chart(Array(status.hours.enumerated()), id: \.offset) { hour, cost in
                    AreaMark(x: .value("Hour", hour), y: .value("Cost", cost))
                        .foregroundStyle(.linearGradient(colors: [.blue.opacity(0.35), .clear], startPoint: .top, endPoint: .bottom))
                        .interpolationMethod(.monotone)
                    LineMark(x: .value("Hour", hour), y: .value("Cost", cost))
                        .foregroundStyle(.blue)
                        .interpolationMethod(.monotone)
                        .lineStyle(StrokeStyle(lineWidth: 2, lineCap: .round))
                }
                .chartXScale(domain: 0...23)
                .chartXAxis(.hidden)
                .chartYAxis(.hidden)
                .frame(height: 56)
                .accessibilityLabel("Cost for each of the last 24 hours")
                HStack {
                    Text("24 hours ago")
                    Spacer()
                    Text("now")
                }
                .font(.system(size: 11))
                .foregroundStyle(.secondary)
            }
            Facts(rows: [("Last hour", Format.dollars(status.hourCost)), ("Tokens today", Format.tokens(status.todayTokens)),
                         ("Tokens in the last hour", Format.tokens(status.hourTokens))])
            if !status.repos.isEmpty { Facts(title: "Repos today", rows: status.repos.map { ($0.name, Format.dollars($0.cost)) }) }
            if !status.models.isEmpty { Facts(title: "Models today", rows: status.models.map { ($0.name, Format.dollars($0.cost)) }) }
        }
    }
}

private struct Facts: View {
    var title: String?
    let rows: [(name: String, value: String)]

    var body: some View {
        VStack(spacing: 5) {
            if let title { Text(title).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading) }
            ForEach(rows, id: \.name) { row in
                HStack {
                    Text(row.name).lineLimit(1).truncationMode(.middle)
                    Spacer()
                    Text(row.value).fontWeight(.medium).monospacedDigit()
                }
            }
        }
        .font(.system(size: 12))
    }
}

// MARK: - Accounts

private struct AccountLine: View {
    let account: Status.Account
    let now: Date
    let color: Color

    var body: some View {
        let tightest = account.windows.filter { $0.left != nil }.min { $0.left! < $1.left! }
        let soon = account.resets.first?.expiresAt.map { $0.timeIntervalSince(now) < 3 * 86400 } ?? false
        Ring(left: tightest?.left, color: color)
        VStack(alignment: .leading, spacing: 1) {
            HStack(spacing: 5) {
                Text(account.name).font(.system(size: 13, weight: .semibold)).lineLimit(1)
                if soon {
                    Image(systemName: "arrow.counterclockwise.circle.fill").font(.system(size: 11)).foregroundStyle(.orange)
                        .help("A saved reset expires soon")
                }
            }
            Text(tightest.map(detail) ?? account.windows.first?.name ?? account.provider)
                .font(.system(size: 11)).foregroundStyle(.secondary).lineLimit(1)
        }
        Spacer(minLength: 4)
        if let left = tightest?.left {
            Text(percent(left)).font(.system(size: 17, weight: .semibold)).monospacedDigit().foregroundStyle(left < 0.1 ? warning : .primary)
        } else if let money = account.windows.first?.money {
            Text(money).font(.system(size: 12, weight: .medium))
        }
    }

    private func detail(_ window: Status.Window) -> String {
        guard let reset = window.resetsAt, reset > now else { return window.name }
        return "\(window.name), resets in \(Format.span(to: reset, from: now))"
    }
}

private struct Ring: View {
    let left: Double?
    let color: Color
    var size: CGFloat = 27
    var line: CGFloat = 5

    var body: some View {
        ZStack {
            Circle().stroke(.quaternary, lineWidth: line)
            if let left, left > 0 {
                Circle().trim(from: 0, to: left).stroke(color, style: StrokeStyle(lineWidth: line, lineCap: .round)).rotationEffect(.degrees(-90))
            }
        }
        .frame(width: size, height: size)
        .padding(line / 2)
        .accessibilityHidden(true)
    }
}

private struct AccountMore: View {
    let account: Status.Account
    let now: Date
    let color: Color

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(account.windows.enumerated()), id: \.offset) { _, window in
                WindowMore(window: window, now: now, color: color)
            }
            Facts(rows: facts)
            ForEach(Array(account.resets.enumerated()), id: \.offset) { _, reset in
                Label {
                    Text(reset.expiresAt.map { "Saved reset, expires in \(Format.span(to: $0, from: now))" } ?? "Saved reset")
                } icon: {
                    Image(systemName: "arrow.counterclockwise.circle.fill").foregroundStyle(.orange)
                }
                    .help(reset.expiresAt.map(Format.moment) ?? "")
            }
        }
        .font(.system(size: 12))
    }

    private var facts: [(name: String, value: String)] {
        var out: [(name: String, value: String)] = []
        if let cost = account.todayCost { out.append(("Burned today", Format.dollars(cost))) }
        let plan = "\(account.provider) \(account.plan)".trimmingCharacters(in: .whitespaces)
        if plan != account.name { out.append(("Plan", plan)) }
        out.append(("Checked", now.timeIntervalSince(account.fetchedAt) < 60 ? "just now" : "\(Format.span(to: now, from: account.fetchedAt)) ago"))
        return out
    }
}

private struct WindowMore: View {
    let window: Status.Window
    let now: Date
    let color: Color

    var body: some View {
        HStack(spacing: 10) {
            Ring(left: window.left, color: color, size: 18, line: 3.5)
            VStack(alignment: .leading, spacing: 1) {
                HStack {
                    Text(window.name).fontWeight(.medium)
                    Spacer()
                    Text(window.money ?? window.left.map { "\(percent($0)) left" } ?? "").fontWeight(.medium).monospacedDigit()
                }
                if let detail { Text(detail).font(.system(size: 11)).foregroundStyle(.secondary) }
            }
        }
        .accessibilityElement(children: .combine)
    }

    private var detail: String? {
        guard let reset = window.resetsAt else { return window.left == 1 && window.money == nil ? "Not started" : nil }
        guard reset > now else { return "Reset due" }
        let when = "Resets in \(Format.span(to: reset, from: now)), \(Format.moment(reset))"
        guard let end = window.runsOut(at: now) else { return when }
        return "\(when)\nAt this speed it runs out in \(Format.span(to: end, from: now))"
    }
}

private struct Note: View {
    let text: String
    var icon = "exclamationmark.triangle"

    var body: some View {
        Label(text, systemImage: icon)
            .font(.system(size: 11))
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
    }
}
