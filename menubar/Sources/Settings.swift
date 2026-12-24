import ServiceManagement
import SwiftUI

struct SettingsView: View {
    let feed: Feed
    @State private var search = ""

    private func matches(_ source: Source) -> Bool {
        search.isEmpty || source.name.localizedCaseInsensitiveContains(search)
    }

    var body: some View {
        let shown = feed.sources.filter(matches)
        Form {
            if search.isEmpty { General() }
            Section {
                ForEach(shown.filter { $0.found || $0.on }) { SourceRow(source: $0, feed: feed) }
            } header: {
                Text("On this Mac")
            } footer: {
                Text("Turning one on sends its saved login to that provider only, to read the limits. tokenburn never changes a login.")
            }
            Section("Others") {
                ForEach(shown.filter { !$0.found && !$0.on }) { SourceRow(source: $0, feed: feed) }
            }
        }
        .formStyle(.grouped)
        .searchable(text: $search, prompt: "Find a subscription")
        .frame(width: 480, height: 560)
        .task { await feed.loadSources() }
    }
}

private struct General: View {
    @AppStorage(Alerts.setting) private var alerts = false
    @AppStorage(Alerts.lowSetting) private var low = Alerts.Rules().low
    @AppStorage(Alerts.earlySetting) private var early = Alerts.Rules().early
    @AppStorage(Alerts.unusedSetting) private var unused = Alerts.Rules().unused
    @State private var atLogin = SMAppService.mainApp.status == .enabled
    @State private var asking = false
    @State private var blocked = false
    @Environment(\.openURL) private var openURL

    var body: some View {
        Section {
            BarTitlePicker()
            UnitPicker()
            Toggle("Open at login", isOn: Binding(get: { atLogin }, set: { wanted in
                try? wanted ? SMAppService.mainApp.register() : SMAppService.mainApp.unregister()
                atLogin = SMAppService.mainApp.status == .enabled
            }))
            Toggle(isOn: Binding(get: { alerts }, set: { wanted in
                guard wanted else { alerts = false; return }
                // macOS refuses a second request while its banner is open.
                guard !asking else { return }
                (asking, blocked) = (true, false)
                Task { blocked = !(await Alerts.turnOn()); asking = false }
            })) {
                Text("Notify me")
                if !alerts, asking || blocked {
                    Text(asking ? "Waiting for you to allow notifications in the macOS banner"
                                : "Allow notifications for Tokenburn in System Settings first")
                    Button("Open System Settings") { openURL(Alerts.permission) }.buttonStyle(.link).font(.system(size: 11))
                } else {
                    Text("When a limit gets low, or a saved reset expires within a day")
                }
            }
            if alerts {
                Picker("Low means under", selection: $low) {
                    ForEach([5, 10, 20, 30], id: \.self) { Text("\($0)% left") }
                }
                Toggle(isOn: $early) {
                    Text("Also when a limit will run out early")
                    Text("Over half is used, too fast to last until the reset")
                }
                Toggle(isOn: $unused) {
                    Text("Also when a plan goes unused")
                    Text("Half or more of a week or month is left on its last day")
                }
            }
        }
    }
}

private struct SourceRow: View {
    let source: Source
    let feed: Feed
    @State private var values: [String: String] = [:]
    @State private var editing = false

    private var complete: Bool {
        source.found || source.settings.allSatisfy { $0.optional || !values[$0.name, default: ""].isEmpty }
    }

    var body: some View {
        // omp keeps its own logins and is always asked, so there is nothing to turn on.
        if source.id == "omp" {
            LabeledContent { Text("On").foregroundStyle(.secondary) } label: { label }
        } else {
            Toggle(isOn: Binding(get: { source.on || editing }, set: { wanted in
                if wanted, !source.settings.isEmpty, !source.found { editing = true; return }
                editing = false
                Task { await feed.turn(source, on: wanted) }
            })) { label }
            if editing {
                ForEach(source.settings, content: input)
                HStack {
                    if source.found {
                        Button("Remove", role: .destructive) { editing = false; Task { await feed.forget(source) } }
                    }
                    Spacer()
                    Button("Cancel") { (editing, values) = (false, [:]) }
                    Button("Save", action: save).disabled(!complete)
                }
            }
        }
    }

    @ViewBuilder
    private func input(_ field: Source.Field) -> some View {
        let text = Binding(get: { values[field.name] ?? field.value ?? "" }, set: { values[field.name] = $0 })
        let hint = Text(source.found ? "Unchanged" : field.optional ? "Optional" : "Paste it here")
        if !field.choices.isEmpty {
            Picker(field.label, selection: text) {
                ForEach(field.choices, id: \.value) { Text($0.text).tag($0.value) }
            }
        } else if field.secret {
            SecureField(field.label, text: text, prompt: hint).onSubmit(save)
        } else {
            TextField(field.label, text: text, prompt: hint).onSubmit(save)
        }
    }

    private var label: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(source.name)
            Text(source.help).font(.system(size: 11)).foregroundStyle(.secondary)
            if source.on, !source.settings.isEmpty, !editing {
                Button("Change") { editing = true }.buttonStyle(.link).font(.system(size: 11))
            }
        }
    }

    private func save() {
        guard complete else { return }
        editing = false
        Task {
            await feed.save(values.mapValues { $0.trimmingCharacters(in: .whitespacesAndNewlines) }, for: source)
            values = [:]
        }
    }
}
