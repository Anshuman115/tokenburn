import Foundation
import Observation

/// What `status.py` prints.
struct Status: Decodable, Sendable {
    struct Window: Decodable, Sendable {
        let name: String
        /// Missing for a balance that has no limit.
        let left: Double?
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
        let fetchedAt: Date
        /// The numbers are too old to pass for the current ones. problem says why.
        let stale: Bool
        let problem: String
        let windows: [Window]
        let resets: [Reset]
        let todayCost: Double?
        let todayTokens: Double?

        var name: String { account.isEmpty ? provider : String(account.prefix { $0 != "@" }) }
        var lowest: Double? { windows.compactMap(\.left).min() }
        var id: String { "\(provider)|\(account)" }
        /// The two limits worth a place on the closed line: the first two, unless another one has less left.
        var main: [Window] {
            guard windows.count > 2, let least = windows.indices.filter({ windows[$0].left != nil }).min(by: { windows[$0].left! < windows[$1].left! }),
                  least > 1 else { return Array(windows.prefix(2)) }
            return [windows[0], windows[least]]
        }
    }

    struct Named: Decodable, Sendable {
        let name: String
        let cost: Double
        let tokens: Double
    }

    struct Problem: Decodable, Sendable {
        let name: String
        let text: String
    }

    let generated: Date
    let todayCost: Double
    let todayTokens: Double
    let hourCost: Double
    let hourTokens: Double
    /// Cost, then tokens, for each of the last 24 hours.
    let hours: [Double]
    let hoursTokens: [Double]
    /// Used today, highest cost first.
    let repos: [Named]
    let models: [Named]
    let providers: [Named]
    let accounts: [Account]
    let problems: [Problem]

    /// Every provider with limits. The one that cost the most today comes first.
    var groups: [(name: String, used: Named?, accounts: [Account])] {
        let used = Dictionary(uniqueKeysWithValues: providers.map { ($0.name, $0) })
        return Dictionary(grouping: accounts, by: \.provider)
            .map { name, accounts in
                (name, used[name] ?? (accounts.contains { $0.todayCost != nil } ? Named(name: name, cost: 0, tokens: 0) : nil), accounts)
            }
            .sorted { ($0.1?.cost ?? 0, $1.0) > ($1.1?.cost ?? 0, $0.0) }
    }

    /// Providers used today whose limits are not checked.
    var unchecked: [Named] {
        providers.filter { provider in !accounts.contains { $0.provider == provider.name } }
    }

    /// Lowest first. A budget with no fixed length is not a subscription running out, so it is left out.
    var tightest: [Double] {
        accounts.compactMap { $0.windows.filter { $0.money == nil || $0.duration != nil }.compactMap(\.left).min() }.sorted()
    }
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
        guard let left, let resetsAt, let pace = evenPace(at: now), left > 0, left < 1, pace < 0.95 else { return nil }
        let elapsed = (1 - pace) * (duration ?? 0)
        let end = now.addingTimeInterval(left * elapsed / (1 - left))
        return end < resetsAt ? end : nil
    }
}

/// A subscription that can be checked, as `status.py --sources` lists it.
struct Source: Decodable, Sendable, Identifiable {
    let id: String
    let name: String
    let found: Bool
    let on: Bool
    let help: String
    /// What the person must give. Empty if the login is one another tool saved.
    let settings: [Field]

    struct Field: Decodable, Sendable, Identifiable {
        let name: String
        let label: String
        let optional: Bool
        let secret: Bool
        /// What is saved now. Never given for a secret.
        let value: String?
        /// The allowed values, if they are fixed.
        let choices: [Choice]
        var id: String { name }
    }

    struct Choice: Decodable, Sendable {
        let value: String
        let text: String
    }
}

@MainActor @Observable
final class Feed {
    private(set) var status: Status?
    private(set) var sources: [Source] = []
    private(set) var error: String?
    private(set) var loading = false

    private var server: Process?

    static let dashboard = URL(string: "http://localhost:4777")!

    func run() async {
        while !Task.isCancelled {
            await refresh()
            try? await Task.sleep(for: .seconds(wait), tolerance: .seconds(15))
        }
    }

    /// Three minutes, or sooner if a limit resets before that. Slower when the Mac is saving power.
    private var wait: TimeInterval {
        let usual: TimeInterval = ProcessInfo.processInfo.isLowPowerModeEnabled ? 900 : 180
        let next = status?.accounts.flatMap(\.windows).compactMap(\.resetsAt).map(\.timeIntervalSinceNow).filter { $0 > 0 }.min()
        return min(usual, (next ?? usual) + 20)
    }

    func refresh(ifOlderThan age: TimeInterval = 0, force: Bool = false) async {
        if loading || (status.map { Date.now.timeIntervalSince($0.generated) < age } ?? false) { return }
        loading = true
        defer { loading = false }
        do {
            let next = try Self.decoder.decode(Status.self, from: try await script(force ? ["--refresh"] : []))
            (status, error) = (next, nil)
            Alerts.check(next)
        } catch {
            self.error = error.localizedDescription
        }
    }

    func loadSources() async {
        guard let data = try? await script(["--sources"]) else { return }
        sources = (try? Self.decoder.decode([Source].self, from: data)) ?? sources
    }

    func turn(_ source: Source, on: Bool) async {
        _ = try? await script([on ? "--on" : "--off", source.id])
        await loadSources()
        await refresh()
    }

    /// Keys go through standard input, so they never show in the list of running programs.
    func save(_ values: [String: String], for source: Source) async {
        for (name, value) in values {
            _ = try? await script(["--set", name], input: value + "\n")
        }
        _ = try? await script(["--on", source.id])
        await loadSources()
        await refresh(force: true)
    }

    func forget(_ source: Source) async {
        for field in source.settings {
            _ = try? await script(["--set", field.name], input: "\n")
        }
        await turn(source, on: false)
    }

    /// Starts the dashboard server if nothing answers yet. Returns once it does, or after five seconds.
    func startDashboard() async {
        for attempt in 0..<20 {
            if (try? await URLSession.shared.data(from: Self.dashboard)) != nil { return }
            if attempt == 0 {
                let process = Process()
                process.executableURL = Self.python
                process.arguments = Self.running("serve.py") + ["--no-open"]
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

    private static let decoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .secondsSince1970
        return decoder
    }()

    struct Failure: LocalizedError {
        let errorDescription: String?
    }

    private func script(_ arguments: [String], input: String? = nil) async throws -> Data {
        try await Self.output(Self.running("status.py") + arguments, input)
    }

    nonisolated private static let python = Bundle.main.resourceURL!.appending(path: "python/bin/python3.15")

    /// Ignores the person's own Python settings and packages, and writes nothing inside the signed app.
    nonisolated private static func running(_ script: String) -> [String] {
        ["-E", "-s", "-B", Bundle.main.resourceURL!.appending(path: "tokenburn/\(script)").path]
    }

    nonisolated private static func output(_ arguments: [String], _ input: String?) async throws -> Data {
        try await withCheckedThrowingContinuation { done in
            DispatchQueue.global(qos: .utility).async {
                let process = Process(), out = Pipe(), errors = Pipe(), keys = Pipe()
                process.executableURL = python
                process.arguments = arguments
                process.standardInput = input == nil ? FileHandle.nullDevice : keys
                process.standardOutput = out
                process.standardError = errors
                do {
                    try process.run()
                    if let input {
                        try keys.fileHandleForWriting.write(contentsOf: Data(input.utf8))
                        try keys.fileHandleForWriting.close()
                    }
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
