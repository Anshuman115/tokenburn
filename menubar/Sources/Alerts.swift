import Foundation
import UserNotifications

/// Tells the person once about each limit that gets low, will run out early or goes unused, and each saved reset that expires.
@MainActor
enum Alerts {
    static let setting = "alerts", lowSetting = "alertsLow", earlySetting = "alertsEarly", unusedSetting = "alertsUnused"
    static let day: TimeInterval = 86400
    static let permission = URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=\(Bundle.main.bundleIdentifier ?? "")")!

    struct Rules {
        /// Percent left.
        var low = 10
        var early = true
        var unused = true
    }

    static var isOn: Bool { UserDefaults.standard.bool(forKey: setting) }

    private static var chosen: Rules {
        let saved = UserDefaults.standard, usual = Rules()
        return Rules(low: saved.object(forKey: lowSetting) as? Int ?? usual.low,
                     early: saved.object(forKey: earlySetting) as? Bool ?? usual.early,
                     unused: saved.object(forKey: unusedSetting) as? Bool ?? usual.unused)
    }

    /// Returns false if macOS does not allow notifications.
    static func turnOn() async -> Bool {
        let allowed = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])) ?? false
        UserDefaults.standard.set(allowed, forKey: setting)
        return allowed
    }

    static func check(_ status: Status, now: Date = .now) {
        guard isOn else { return }
        var sent = UserDefaults.standard.dictionary(forKey: "alertsSent") as? [String: Date] ?? [:]
        sent = sent.filter { $0.value > now }
        for alert in due(status, chosen, now: now) where sent[alert.id] == nil {
            sent[alert.id] = alert.until
            let content = UNMutableNotificationContent()
            (content.title, content.body, content.sound) = (alert.title, alert.body, .default)
            UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: alert.id, content: content, trigger: nil))
        }
        UserDefaults.standard.set(sent, forKey: "alertsSent")
    }

    struct Alert {
        let id: String, title: String, body: String
        /// Not repeated before this time.
        let until: Date
    }

    static func due(_ status: Status, _ rules: Rules, now: Date) -> [Alert] {
        status.accounts.flatMap { account -> [Alert] in
            let who = account.account.isEmpty ? account.provider : "\(account.provider), \(account.name)"
            let limits = account.windows.compactMap { window -> Alert? in
                guard let left = window.left, let reset = window.resetsAt, reset > now else { return nil }
                if left * 100 < Double(rules.low) {
                    let title = left > 0 ? "\(who): \(Int((left * 100).rounded()))% left" : "\(who): limit reached"
                    return Alert(id: "\(account.id)|\(window.name)|\(left > 0)", title: title,
                                 body: "\(window.name). Resets in \(Format.span(to: reset, from: now)).", until: reset)
                }
                // Early in a window the speed says little, and an end just before the reset does no harm.
                guard rules.early, !account.stale, left < 0.5, let end = window.runsOut(at: now),
                      reset.timeIntervalSince(end) > (window.duration ?? 0) / 10 else { return nil }
                return Alert(id: "\(account.id)|\(window.name)|early", title: "\(who): on course to run out early",
                             body: "\(window.name). At this speed it runs out in \(Format.span(to: end, from: now)), but it resets in \(Format.span(to: reset, from: now)).",
                             until: reset)
            }
            let resets = account.resets.compactMap(\.expiresAt).filter { $0 > now && $0.timeIntervalSince(now) < day }
            return limits + (rules.unused ? unused(account, who, now: now) : []) + resets.prefix(1).map {
                Alert(id: "\(account.id)|reset", title: "\(who): saved reset expires soon",
                      body: "It is lost in \(Format.span(to: $0, from: now)) if you do not use it.", until: $0)
            }
        }
    }

    /// Half or more of a week or month left on its last day. A limit for one model cannot be used once the main one is gone,
    /// so only the lowest counts. What is left of a budget in money is not lost.
    private static func unused(_ account: Status.Account, _ who: String, now: Date) -> [Alert] {
        let long = account.windows.filter { $0.money == nil && $0.left != nil && ($0.duration ?? 0) > 2 * day }
        guard !account.stale, let window = long.min(by: { $0.left! < $1.left! }), let left = window.left, left >= 0.5,
              let reset = window.resetsAt, reset > now, reset.timeIntervalSince(now) < day else { return [] }
        return [Alert(id: "\(account.id)|\(window.name)|unused", title: "\(who): \(Int((left * 100).rounded()))% is still unused",
                      body: "\(window.name). It resets in \(Format.span(to: reset, from: now)).", until: reset)]
    }
}
