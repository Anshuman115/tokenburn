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

struct Panel: View {
    let feed: Feed
    var now = Date.now
    @Environment(\.openURL) private var openURL
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            if let status = feed.status {
                Burn(status: status)
                // A menu taller than the screen cannot be used, so a long list scrolls.
                if status.accounts.map(\.windows.count).reduce(status.accounts.count * 2, +) > 24 {
                    ScrollView { accounts(status) }.frame(height: 520)
                } else {
                    accounts(status)
                }
                if status.accounts.isEmpty {
                    Divider()
                    Text("Choose the subscriptions to check in Settings.").font(.system(size: 11)).foregroundStyle(.secondary)
                }
            } else if feed.error == nil {
                ProgressView().controlSize(.small).frame(maxWidth: .infinity, minHeight: 80)
            }
            if let error = feed.error { Problem(text: "Could not read usage: \(error)") }
            Divider()
            footer
        }
        .padding(14)
        .frame(width: 330)
    }

    private func accounts(_ status: Status) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            ForEach(Array(status.accounts.enumerated()), id: \.offset) { _, account in
                Divider()
                AccountRow(account: account, now: now)
            }
            ForEach(status.problems, id: \.name) { Problem(text: "\($0.name): \($0.text)") }
        }
    }

    private var footer: some View {
        HStack(spacing: 10) {
            Button("Open dashboard") {
                Task {
                    await feed.startDashboard()
                    openURL(Feed.dashboard)
                }
            }
            Spacer()
            if let status = feed.status {
                Text("Updated \(status.generated.formatted(date: .omitted, time: .shortened))")
                    .foregroundStyle(.secondary)
            }
            Button { Task { await feed.refresh(force: true) } } label: { Image(systemName: "arrow.clockwise") }
                .buttonStyle(.borderless)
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
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .accessibilityLabel("More")
        }
        .font(.system(size: 11))
    }
}

private struct Burn: View {
    let status: Status

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text(Format.dollars(status.todayCost)).font(.system(size: 24, weight: .semibold))
                Text("today").foregroundStyle(.secondary)
                Spacer()
                Text(Format.dollars(status.hourCost)).fontWeight(.semibold)
                Text("last hour").foregroundStyle(.secondary)
            }
            .font(.system(size: 12))
            .monospacedDigit()
            .help("\(Format.tokens(status.todayTokens)) tokens today, \(Format.tokens(status.hourTokens)) in the last hour, at API prices")

            HStack(alignment: .bottom, spacing: 2) {
                let peak = max(status.hours.max() ?? 0, 0.01)
                ForEach(Array(status.hours.enumerated()), id: \.offset) { index, cost in
                    let start = status.generated.addingTimeInterval(Double(index - 24) * 3600)
                    RoundedRectangle(cornerRadius: 1.5)
                        .fill(index == 23 ? Color.orange : Color.secondary.opacity(cost > 0 ? 0.55 : 0.2))
                        .frame(height: max(2, 36 * cost / peak))
                        .frame(maxWidth: .infinity, maxHeight: 36, alignment: .bottom)
                        .contentShape(.rect)
                        .help("\(start.formatted(date: .omitted, time: .shortened)) for one hour: \(Format.dollars(cost))")
                }
            }
            .accessibilityElement()
            .accessibilityLabel("Cost per hour over the last 24 hours")
        }
    }
}

private struct AccountRow: View {
    let account: Status.Account
    let now: Date

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(account.name).font(.system(size: 13, weight: .semibold)).lineLimit(1).help(account.account)
                if !account.account.isEmpty {
                    Text("\(account.provider) \(account.plan)").foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                if let cost = account.todayCost {
                    Text(Format.dollars(cost)).monospacedDigit().help("Used today on this account, at API prices")
                }
            }
            ForEach(Array(account.windows.enumerated()), id: \.offset) { _, window in
                WindowRow(window: window, now: now)
            }
            if !account.resets.isEmpty { savedResets }
            if now.timeIntervalSince(account.fetchedAt) > 1800 {
                Text("Limits are \(Format.span(to: now, from: account.fetchedAt)) old").foregroundStyle(.secondary)
            }
        }
        .font(.system(size: 11))
    }

    private var savedResets: some View {
        let next = account.resets.first?.expiresAt
        let soon = next.map { $0.timeIntervalSince(now) < 3 * 86400 } ?? false
        return HStack(spacing: 5) {
            Image(systemName: "arrow.counterclockwise.circle.fill").foregroundStyle(soon ? .orange : .secondary)
            Text(account.resets.count == 1 ? "1 saved reset" : "\(account.resets.count) saved resets").fontWeight(.medium)
            if let next {
                Text("expires in \(Format.span(to: next, from: now))").foregroundStyle(.secondary).help(Format.moment(next))
            }
        }
    }
}

private struct WindowRow: View {
    let window: Status.Window
    let now: Date

    private func color(_ left: Double) -> Color { left < 0.1 ? .red : left < 0.25 ? .orange : .primary.opacity(0.75) }

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack {
                Text(window.name)
                Spacer()
                Text(detail).foregroundStyle(.secondary).help(window.resetsAt.map { "Resets \(Format.moment($0))" } ?? "")
                Text(window.money ?? window.left.map { "\(Int(($0 * 100).rounded()))% left" } ?? "")
                    .fontWeight(.medium)
                    .frame(minWidth: 58, alignment: .trailing)
                    .layoutPriority(1)
            }
            .monospacedDigit()
            .lineLimit(1)
            if let left = window.left {
                GeometryReader { box in
                    ZStack(alignment: .leading) {
                        Capsule().fill(.quaternary)
                        if left > 0 {
                            Capsule().fill(color(left)).frame(width: max(5, box.size.width * left))
                        }
                        if let pace = window.evenPace(at: now) {
                            Rectangle().fill(.background).frame(width: 4)
                                .overlay(Rectangle().fill(.secondary).frame(width: 1.5))
                                .offset(x: (box.size.width - 4) * pace)
                        }
                    }
                }
                .frame(height: 5)
                .help("The line marks what would be left at an even pace")
            }
        }
        .accessibilityElement(children: .combine)
    }

    private var detail: String {
        // A money or request count takes the room that the run-out time would need.
        if window.money == nil, let end = window.runsOut(at: now) { return "out in \(Format.span(to: end, from: now)), \(resets)" }
        return resets
    }

    private var resets: String {
        guard let date = window.resetsAt else { return window.left == 1 && window.money == nil ? "not started" : "" }
        return date > now ? "resets in \(Format.span(to: date, from: now))" : "reset due"
    }
}

private struct Problem: View {
    let text: String

    var body: some View {
        Label(text, systemImage: "exclamationmark.triangle")
            .font(.system(size: 11))
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}

