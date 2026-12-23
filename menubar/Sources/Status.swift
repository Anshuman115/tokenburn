import Foundation
import Observation

/// What `status.py` prints.
struct Status: Decodable, Sendable {
    struct Window: Decodable, Sendable {
        let name: String
        let left: Double
        let resetsAt: Date?
        let duration: TimeInterval?
        let money: String?
    }

    struct Reset: Decodable, Sendable {
        let expiresAt: Date?
    }

    struct Account: Decodable, Sendable {
        let provider: String
        let account: String
        let plan: String
        let fetchedAt: Date?
        let windows: [Window]
        let resets: [Reset]
        let todayCost: Double?

        var name: String { account.isEmpty ? provider : String(account.prefix { $0 != "@" }) }
        var lowest: Double { windows.map(\.left).min() ?? 1 }
        var isSubscription: Bool { provider == "Claude" || provider == "Codex" }
    }

    let generated: Date
    let todayCost: Double
    let todayTokens: Double
    let hourCost: Double
    let hourTokens: Double
    let hours: [Double]
    let accounts: [Account]
    let limitsError: String?
}

extension Status.Window {
    /// Share of the window that would be left now if it were used evenly.
    func evenPace(at now: Date) -> Double? {
        guard let resetsAt, let duration, duration > 0 else { return nil }
        let remaining = resetsAt.timeIntervalSince(now) / duration
        return (0...1).contains(remaining) ? remaining : nil
    }

    /// When the limit runs out at the average speed so far, if that comes before the reset.
    func runsOut(at now: Date) -> Date? {
        guard let resetsAt, let pace = evenPace(at: now), left > 0, left < 1, pace < 0.95 else { return nil }
        let elapsed = (1 - pace) * (duration ?? 0)
        let end = now.addingTimeInterval(left * elapsed / (1 - left))
        return end < resetsAt ? end : nil
    }
}

@MainActor @Observable
final class Feed {
    private(set) var status: Status?
    private(set) var error: String?
    private(set) var loading = false

    private let repo = Bundle.main.object(forInfoDictionaryKey: "TBRepo") as? String ?? ""
    private let python = Bundle.main.object(forInfoDictionaryKey: "TBPython") as? String ?? ""
    private var server: Process?

    static let dashboard = URL(string: "http://localhost:4777")!

    func run() async {
        while !Task.isCancelled {
            await refresh()
            try? await Task.sleep(for: .seconds(180), tolerance: .seconds(30))
        }
    }

    func refresh(ifOlderThan age: TimeInterval = 0) async {
        if loading || (status.map { Date.now.timeIntervalSince($0.generated) < age } ?? false) { return }
        loading = true
        defer { loading = false }
        do {
            let data = try await Self.output(python, ["\(repo)/status.py"])
            var next = try Self.decode(data)
            // Keep the last limits on screen when only the limit check failed. Their age is shown.
            if next.limitsError != nil, let old = status, !old.accounts.isEmpty {
                next = Status(generated: next.generated, todayCost: next.todayCost, todayTokens: next.todayTokens,
                              hourCost: next.hourCost, hourTokens: next.hourTokens, hours: next.hours,
                              accounts: old.accounts, limitsError: next.limitsError)
            }
            (status, error) = (next, nil)
        } catch {
            self.error = error.localizedDescription
        }
    }

    static func decode(_ data: Data) throws -> Status {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .secondsSince1970
        return try decoder.decode(Status.self, from: data)
    }

    /// Starts the dashboard server if nothing answers yet. Returns once it does, or after five seconds.
    func startDashboard() async {
        for attempt in 0..<20 {
            if (try? await URLSession.shared.data(from: Self.dashboard)) != nil { return }
            if attempt == 0 {
                let process = Process()
                process.executableURL = URL(filePath: python)
                process.arguments = ["\(repo)/serve.py", "--no-open"]
                process.standardOutput = FileHandle.nullDevice
                process.standardError = FileHandle.nullDevice
                try? process.run()
                server = process
            }
            try? await Task.sleep(for: .milliseconds(250))
        }
    }

    func stop() {
        if server?.isRunning == true { server?.terminate() }
    }

    struct Failure: LocalizedError {
        let errorDescription: String?
    }

    nonisolated private static func output(_ command: String, _ arguments: [String]) async throws -> Data {
        try await withCheckedThrowingContinuation { done in
            DispatchQueue.global(qos: .utility).async {
                let process = Process(), out = Pipe(), errors = Pipe()
                process.executableURL = URL(filePath: command)
                process.arguments = arguments
                process.standardOutput = out
                process.standardError = errors
                do {
                    try process.run()
                    // Error text is a few lines, so it fits in the pipe while the output is read.
                    let data = out.fileHandleForReading.readDataToEndOfFile()
                    process.waitUntilExit()
                    if process.terminationStatus == 0 { return done.resume(returning: data) }
                    let text = String(decoding: errors.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
                    let last = text.split(separator: "\n").last.map(String.init)
                    done.resume(throwing: Failure(errorDescription: last ?? "status.py failed"))
                } catch {
                    done.resume(throwing: error)
                }
            }
        }
    }
}
