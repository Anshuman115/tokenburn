import Foundation
import UserNotifications

/// Tells the person once when a limit gets low and once when a saved reset is about to expire.
@MainActor
enum Alerts {
    static let setting = "alerts", low = 0.1, expirySoon: TimeInterval = 86400

    static var isOn: Bool { UserDefaults.standard.bool(forKey: setting) }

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
        for alert in due(status, now: now) where sent[alert.id] == nil {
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

    static func due(_ status: Status, now: Date) -> [Alert] {
        status.accounts.flatMap { account -> [Alert] in
            let who = account.account.isEmpty ? account.provider : "\(account.provider), \(account.name)"
            let limits = account.windows.compactMap { window -> Alert? in
                guard let left = window.left, left < low, let reset = window.resetsAt, reset > now else { return nil }
                let title = left > 0 ? "\(who): \(Int((left * 100).rounded()))% left" : "\(who): limit reached"
                return Alert(id: "\(account.id)|\(window.name)|\(left > 0)", title: title,
                             body: "\(window.name). Resets in \(Format.span(to: reset, from: now)).", until: reset)
            }
            let resets = account.resets.compactMap(\.expiresAt).filter { $0 > now && $0.timeIntervalSince(now) < expirySoon }
            return limits + resets.prefix(1).map {
                Alert(id: "\(account.id)|reset", title: "\(who): saved reset expires soon",
                      body: "It is lost in \(Format.span(to: $0, from: now)) if you do not use it.", until: $0)
            }
        }
    }
}
