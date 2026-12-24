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

/// Each provider keeps its color, and every account in it has the same one.
private func color(_ provider: String, _ place: Int) -> Color {
    switch provider {
    case "Claude": .orange
    case "Codex": .green
    default: [.blue, .purple, .pink, .teal, .yellow][place % 5]
    }
}

/// The system red is too dark on dark glass.
private let warning = Color(nsColor: NSColor(name: nil) { look in
    look.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? NSColor(red: 1, green: 0.6, blue: 0.56, alpha: 1) : NSColor(red: 0.75, green: 0.1, blue: 0.1, alpha: 1)
})

private func percent(_ left: Double) -> String { "\(Int((left * 100).rounded()))%" }

/// The total, then one card for each provider with its accounts inside. An account opens in place when it is clicked.
struct Panel: View {
    let feed: Feed
    var now = Date.now
    @State var open: String?
    @AppStorage("unit") private var unit = Unit.cost
    @Environment(\.openURL) private var openURL
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let status = feed.status {
                Opening(id: "today", open: $open) { TodayLine(status: status, unit: unit) } more: { TodayMore(status: status, unit: unit) }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                // A menu taller than the screen cannot be used, so a long list scrolls.
                if status.accounts.count > 8 {
                    ScrollView { providers(status) }.frame(height: 480)
                } else {
                    providers(status)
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
        .frame(width: 340)
    }

    private func providers(_ status: Status) -> some View {
        let unchecked = unit.rows(status.unchecked)
        return VStack(spacing: 8) {
            ForEach(Array(status.groups.enumerated()), id: \.offset) { place, group in
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text(group.name).font(.system(size: 13, weight: .semibold))
                        Spacer()
                        if let used = group.used {
                            Text(unit.text(used.cost, used.tokens)).font(.system(size: 13, weight: .semibold)).monospacedDigit()
                                .help(unit == .cost ? "Burned today, at API prices" : "Tokens used today")
                        }
                    }
                    ForEach(Array(group.accounts.enumerated()), id: \.offset) { index, account in
                        Opening(id: "\(group.name) \(index)", open: $open) {
                            AccountLine(account: account, now: now, color: color(group.name, place))
                        } more: {
                            AccountMore(account: account, now: now, color: color(group.name, place), unit: unit)
                        }
                    }
                }
                .modifier(Card())
            }
            if !unchecked.isEmpty { Facts(title: "Also used today", rows: unchecked).modifier(Card()) }
        }
    }

    private var footer: some View {
        HStack(spacing: 10) {
            Button("Dashboard") {
                Task {
                    await feed.startDashboard()
                    openURL(Feed.dashboard)
                }
            }
            .buttonStyle(.plain)
            .fontWeight(.semibold)
            .fixedSize()
            UnitPicker().pickerStyle(.segmented).labelsHidden().controlSize(.mini).fixedSize()
            Spacer(minLength: 0)
            if let status = feed.status {
                Text(status.generated.formatted(date: .omitted, time: .shortened)).lineLimit(1).minimumScaleFactor(0.8).foregroundStyle(.secondary).help("Usage was read at this time. An account says so if its limits are older.")
            }
            Button { Task { await feed.refresh(force: true) } } label: { Image(systemName: "arrow.clockwise") }
                .buttonStyle(.plain)
                .disabled(feed.loading)
                .help("Refresh")
                .accessibilityLabel("Refresh")
            Menu {
                BarTitlePicker()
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

/// A line that shows more below itself when it is clicked. Only one is open at a time, so the panel stays short.
private struct Opening<Short: View, More: View>: View {
    let id: String
    @Binding var open: String?
    @ViewBuilder let short: Short
    @ViewBuilder let more: More

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Button {
                withAnimation(.snappy(duration: 0.25)) { open = open == id ? nil : id }
            } label: {
                HStack(spacing: 8) {
                    short
                    Image(systemName: "chevron.right")
                        .font(.system(size: 9, weight: .bold))
                        .foregroundStyle(.tertiary)
                        .rotationEffect(.degrees(open == id ? 90 : 0))
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(open == id ? "Shows less" : "Shows more")
            if open == id { more.transition(.opacity) }
        }
    }
}

/// A piece of glass. Macs older than macOS 26 get the plain material.
private struct Card: ViewModifier {
    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 16, style: .continuous)
        let inside = content.padding(.horizontal, 12).padding(.vertical, 11).frame(maxWidth: .infinity, alignment: .leading)
        if #available(macOS 26, *) {
            // Behind the content, because glass recolors whatever it is put on.
            inside.background { Color.clear.glassEffect(.regular, in: shape) }
        } else {
            inside.background(.regularMaterial, in: shape).overlay(shape.strokeBorder(.white.opacity(0.15)))
        }
    }
}

// MARK: - Today

private struct TodayLine: View {
    let status: Status
    let unit: Unit

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text(unit.text(status.todayCost, status.todayTokens)).font(.system(size: 30, weight: .semibold)).tracking(-0.8)
                Text(unit == .cost ? "today" : "tokens today").foregroundStyle(.secondary)
                Spacer()
                Text(unit.text(status.hourCost, status.hourTokens)).fontWeight(.semibold)
                Text("last hour").foregroundStyle(.secondary)
            }
            .font(.system(size: 12))
            .monospacedDigit()
            Chart(Array((unit == .cost ? status.hours : status.hoursTokens).enumerated()), id: \.offset) { hour, used in
                AreaMark(x: .value("Hour", hour), y: .value(unit.label, used))
                    .foregroundStyle(.linearGradient(colors: [.blue.opacity(0.35), .clear], startPoint: .top, endPoint: .bottom))
                    .interpolationMethod(.monotone)
                LineMark(x: .value("Hour", hour), y: .value(unit.label, used))
                    .foregroundStyle(.blue)
                    .interpolationMethod(.monotone)
                    .lineStyle(StrokeStyle(lineWidth: 2, lineCap: .round))
            }
            .chartXScale(domain: 0...23)
            .chartXAxis(.hidden)
            .chartYAxis(.hidden)
            .frame(height: 36)
            .help("The last 24 hours")
            .accessibilityLabel("\(unit.label) for each of the last 24 hours")
        }
    }
}

private struct TodayMore: View {
    let status: Status
    let unit: Unit

    var body: some View {
        let (repos, models, other) = (unit.rows(status.repos).prefix(3), unit.rows(status.models).prefix(3), unit.other)
        VStack(alignment: .leading, spacing: 14) {
            Facts(rows: [("\(other.label) today", other.text(status.todayCost, status.todayTokens)),
                         ("\(other.label) in the last hour", other.text(status.hourCost, status.hourTokens))])
            if !repos.isEmpty { Facts(title: "Repos today", rows: Array(repos)) }
            if !models.isEmpty { Facts(title: "Models today", rows: Array(models)) }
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
        let soon = account.resets.first?.expiresAt.map { $0.timeIntervalSince(now) < 3 * 86400 } ?? false
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 5) {
                Text(account.account.isEmpty ? "API key" : account.name).font(.system(size: 12, weight: .medium)).lineLimit(1).minimumScaleFactor(0.8)
                if soon {
                    Image(systemName: "arrow.counterclockwise.circle.fill").font(.system(size: 11)).foregroundStyle(.orange)
                        .help("A saved reset expires soon")
                }
            }
            if account.stale {
                Text("Last answer \(Format.span(to: now, from: account.fetchedAt)) ago")
                    .font(.system(size: 11)).foregroundStyle(warning).lineLimit(1).minimumScaleFactor(0.8)
            } else if let next {
                Text(next).font(.system(size: 11)).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
            }
        }
        .help(account.account)
        Spacer(minLength: 4)
        ForEach(Array(account.main.enumerated()), id: \.offset) { _, window in
            VStack(spacing: 2) {
                if let left = window.left {
                    HStack(spacing: 5) {
                        Ring(left: left, color: left < 0.1 ? warning : color, size: 13, line: 3)
                        Text(percent(left)).font(.system(size: 13, weight: .semibold)).monospacedDigit()
                            .foregroundStyle(left < 0.1 ? warning : .primary)
                    }
                } else {
                    Text(window.money ?? "").font(.system(size: 12, weight: .medium)).lineLimit(1)
                }
                Text(window.name).font(.system(size: 10)).foregroundStyle(.secondary).lineLimit(1)
            }
            .frame(width: 62)
            .opacity(account.stale ? 0.45 : 1)
        }
    }

    /// When the limit with the least left comes back.
    private var next: String? {
        let tightest = account.windows.filter { $0.left != nil }.min { $0.left! < $1.left! }
        guard let tightest, let reset = tightest.resetsAt, reset > now else { return nil }
        let same = account.main.allSatisfy { $0.resetsAt == reset }
        return "\(same ? "Resets" : "\(tightest.name) resets") in \(Format.span(to: reset, from: now))"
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
    let unit: Unit

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if account.stale {
                Text("These numbers are old. \(account.problem)").foregroundStyle(warning).fixedSize(horizontal: false, vertical: true)
            }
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
        if account.account.contains("@") { out.append(("Account", account.account)) }
        if let cost = account.todayCost, let tokens = account.todayTokens { out.append(("Burned today", unit.text(cost, tokens))) }
        let plan = "\(account.provider) \(account.plan)".trimmingCharacters(in: .whitespaces)
        if plan != account.name { out.append(("Plan", plan)) }
        out.append(("Last answer", now.timeIntervalSince(account.fetchedAt) < 60 ? "just now" : "\(Format.span(to: now, from: account.fetchedAt)) ago"))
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
