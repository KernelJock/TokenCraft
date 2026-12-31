import AppKit
import Foundation
import ServiceManagement

@MainActor
final class TokenCraftService: ObservableObject {
    @Published var window: TimeWindow = .session {
        didSet { refreshAudit() }
    }
    @Published var audit: AuditReport?
    @Published var doctor: DoctorReport?
    @Published var isLoadingAudit = false
    @Published var isLoadingDoctor = false
    @Published var lastUpdated: Date?
    @Published var cliError: String?

    @Published var selectedRepoPath: String = ""
    @Published var skipGraphify = false
    @Published var forceRustFixer = false
    @Published var initReport: InitReport?
    @Published var isRunningInit = false
    @Published var initError: String?
    @Published var copiedCommand: String?
    @Published var selectedTab: HUDTab = .metrics
    @Published var setupInspect: SetupInspectReport?
    @Published var selectedSetupTargets: Set<String> = []
    @Published var applySetupReport: ApplySetupReport?
    @Published var isApplyingSetup = false
    @Published var repoScan: ScanReposReport?
    @Published var isScanningRepos = false
    @Published var customScanRoot: String = UserDefaults.standard.string(forKey: "tokencraft.customScanRoot") ?? ""
    @Published var showOnboarding: Bool = !UserDefaults.standard.bool(forKey: "tokencraft.onboardingDismissed")
    @Published var launchAtLogin: Bool = (SMAppService.mainApp.status == .enabled)
    @Published var pythonMissing: Bool = false
    @Published var availableUpdateVersion: String?
    @Published var availableUpdateURL: URL?
    @Published var isCheckingUpdates: Bool = false
    @Published var updateStatusText: String?
    @Published var benchmarkResult: BenchmarkResult?
    @Published var isRunningBenchmark: Bool = false
    @Published var dbMaintStatus: String?

    static let sponsorURL = URL(string: "https://github.com/sponsors/KernelJock")!
    static let githubReleasesAPI = URL(string: "https://api.github.com/repos/KernelJock/TokenCraft/releases/latest")!

    private var timer: Timer?

    init() {
        checkPythonAvailability()
        refreshAll()
        startPolling()
        checkForUpdatesIfNeeded()
    }

    var menuBarLabel: String {
        guard let audit else { return "TokenCraft" }
        let savedPct = Int(round(audit.combinedSavingsRatio))
        return "\(savedPct)%"
    }

    func startPolling() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 15.0, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.refreshAudit()
            }
        }
    }

    func refreshAll() {
        refreshAudit()
        refreshDoctor()
        refreshSetupInspect()
        refreshRepoScan()
    }

    func refreshAudit() {
        guard !isLoadingAudit else { return }
        isLoadingAudit = true
        let currentWindow = window.rawValue

        Task.detached { [weak self] in
            let result = Self.runCliJSON(["audit", "--window", currentWindow, "--json"], as: AuditReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isLoadingAudit = false
                switch result {
                case .success(let report):
                    self.audit = report
                    self.lastUpdated = Date()
                    self.cliError = nil
                case .failure(let err):
                    self.cliError = err.localizedDescription
                }
            }
        }
    }

    func refreshDoctor() {
        guard !isLoadingDoctor else { return }
        isLoadingDoctor = true

        Task.detached { [weak self] in
            let result = Self.runCliJSON(["doctor", "--json"], as: DoctorReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isLoadingDoctor = false
                switch result {
                case .success(let report):
                    self.doctor = report
                case .failure(let err):
                    self.cliError = err.localizedDescription
                }
            }
        }
    }

    func refreshSetupInspect() {
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["setup", "--json"], as: SetupInspectReport.self)
            await MainActor.run {
                guard let self else { return }
                if case .success(let report) = result {
                    self.setupInspect = report
                    if self.selectedSetupTargets.isEmpty {
                        let defaults = report.targets
                            .filter { !$0.configured && $0.canAutoDeploy && $0.recommended }
                            .map(\.id)
                        self.selectedSetupTargets = Set(defaults)
                    }
                }
            }
        }
    }

    func toggleSetupTarget(_ id: String) {
        if selectedSetupTargets.contains(id) {
            selectedSetupTargets.remove(id)
        } else {
            selectedSetupTargets.insert(id)
        }
    }

    func selectAllUnconfiguredTargets() {
        guard let targets = setupInspect?.targets else { return }
        selectedSetupTargets = Set(targets.filter { !$0.configured && $0.canAutoDeploy }.map(\.id))
    }

    func applySelectedSetup(dryRun: Bool) {
        let targets = Array(selectedSetupTargets).sorted()
        guard !targets.isEmpty else { return }
        isApplyingSetup = true

        var args = ["setup", "--targets"] + targets + ["--json"]
        if dryRun { args.append("--dry-run") }

        Task.detached { [weak self] in
            let result = Self.runCliJSON(args, as: ApplySetupReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isApplyingSetup = false
                if case .success(let report) = result {
                    self.applySetupReport = report
                    if !dryRun {
                        self.refreshSetupInspect()
                        self.refreshDoctor()
                    }
                }
            }
        }
    }

    func refreshRepoScan() {
        guard !isScanningRepos else { return }
        isScanningRepos = true
        let customRoot = customScanRoot
        Task.detached { [weak self] in
            // Trigger native macOS TCC Documents permission prompt if needed
            let home = FileManager.default.homeDirectoryForCurrentUser.path
            let _ = try? FileManager.default.contentsOfDirectory(atPath: "\(home)/Documents/Developer")

            var args = ["scan-repos", "--json"]
            if !customRoot.isEmpty {
                args += ["--root", customRoot]
            }
            let result = Self.runCliJSON(args, as: ScanReposReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isScanningRepos = false
                if case .success(let report) = result {
                    self.repoScan = report
                }
            }
        }
    }

    func chooseScanRootFolder() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.prompt = "Scan Folder"
        panel.message = "Choose your Developer/Projects folder to scan for Git repositories."
        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK, let url = panel.url {
            customScanRoot = url.path
            UserDefaults.standard.set(url.path, forKey: "tokencraft.customScanRoot")
            refreshRepoScan()
        }
    }

    func runInit(dryRun: Bool) {
        let target = selectedRepoPath.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !target.isEmpty else {
            initError = "Choose a repository folder first."
            return
        }
        isRunningInit = true
        initError = nil

        var args = ["init", target, "--json"]
        if dryRun { args.append("--dry-run") }
        if skipGraphify { args.append("--skip-graphify") }
        if forceRustFixer { args.append("--with-rust-fixer") }

        Task.detached { [weak self] in
            let result = Self.runCliJSON(args, as: InitReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isRunningInit = false
                switch result {
                case .success(let report):
                    self.initReport = report
                    if !dryRun {
                        self.refreshRepoScan()
                    }
                case .failure(let err):
                    self.initError = err.localizedDescription
                }
            }
        }
    }

    func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.prompt = "Select Repository"
        panel.message = "Choose a project folder to configure local & remote agent routing rules."

        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK, let url = panel.url {
            selectedRepoPath = url.path
            runInit(dryRun: true)
        }
    }

    func openDashboardInBrowser() {
        let currentWindow = window.rawValue
        Task.detached {
            guard let exe = Self.resolveTokencraftExecutable() else { return }
            let outPath = FileManager.default.temporaryDirectory
                .appendingPathComponent("tokencraft_cockpit_\(currentWindow).html").path
            let _ = Self.runProcess(executable: exe, arguments: ["dashboard", "--window", currentWindow, "--out", outPath])
            if FileManager.default.fileExists(atPath: outPath) {
                NSWorkspace.shared.open(URL(fileURLWithPath: outPath))
            }
        }
    }

    func startOllamaDaemon() {
        Task.detached { [weak self] in
            let candidates = ["/opt/homebrew/bin/ollama", "/usr/local/bin/ollama"]
            guard let ollama = candidates.first(where: { FileManager.default.isExecutableFile(atPath: $0) }) else {
                return
            }
            let proc = Process()
            proc.executableURL = URL(fileURLWithPath: ollama)
            proc.arguments = ["serve"]
            proc.standardOutput = Pipe()
            proc.standardError = Pipe()
            try? proc.run()
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func copyToClipboard(_ text: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }

    func openSponsorPage() {
        NSWorkspace.shared.open(Self.sponsorURL)
    }

    func dismissOnboarding() {
        showOnboarding = false
        UserDefaults.standard.set(true, forKey: "tokencraft.onboardingDismissed")
    }

    func setLaunchAtLogin(_ enabled: Bool) {
        do {
            if enabled {
                try SMAppService.mainApp.register()
            } else {
                try SMAppService.mainApp.unregister()
            }
            launchAtLogin = (SMAppService.mainApp.status == .enabled)
        } catch {
            launchAtLogin = (SMAppService.mainApp.status == .enabled)
        }
    }

    func checkPythonAvailability() {
        let candidates = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
        let hasPython = candidates.contains { FileManager.default.isExecutableFile(atPath: $0) }
        pythonMissing = !hasPython
    }

    func installCommandLineTools() {
        Task.detached {
            let proc = Process()
            proc.executableURL = URL(fileURLWithPath: "/usr/bin/xcode-select")
            proc.arguments = ["--install"]
            try? proc.run()
        }
    }

    func runInTerminal(_ command: String) {
        let escaped = command
            .replacingOccurrences(of: "\\", with: "\\\\")
            .replacingOccurrences(of: "\"", with: "\\\"")
        let script = """
        tell application "Terminal"
            activate
            do script "\(escaped)"
        end tell
        """
        Task.detached {
            let proc = Process()
            proc.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
            proc.arguments = ["-e", script]
            try? proc.run()
        }
    }

    func runBenchmark() {
        guard !isRunningBenchmark else { return }
        isRunningBenchmark = true
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["benchmark", "--json"], as: BenchmarkResult.self)
            await MainActor.run {
                guard let self else { return }
                self.isRunningBenchmark = false
                if case .success(let res) = result {
                    self.benchmarkResult = res
                    self.refreshDoctor()
                }
            }
        }
    }

    func unloadModel() {
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokencraftExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["unload", "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func setContextPreset(_ preset: String) {
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokencraftExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["set-ctx", preset, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
                self?.refreshSetupInspect()
            }
        }
    }

    func exportTelemetryCsv() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "tokencraft_telemetry.csv"
        NSApp.activate(ignoringOtherApps: true)
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let outPath = url.path
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["db-maint", "--export", outPath, "--json"], as: DbMaintResult.self)
            await MainActor.run {
                if case .success(let res) = result {
                    self?.dbMaintStatus = "Exported \(res.exported ?? 0) rows"
                }
            }
        }
    }

    func pruneOldDbEvents() {
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["db-maint", "--prune-days", "90", "--json"], as: DbMaintResult.self)
            await MainActor.run {
                if case .success(let res) = result {
                    self?.dbMaintStatus = "Pruned \(res.pruned ?? 0) old rows"
                    self?.refreshDoctor()
                }
            }
        }
    }

    func buildGraphForRepo(_ path: String) {
        isScanningRepos = true
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokencraftExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["build-graph", path, "--json"])
            await MainActor.run {
                self?.isScanningRepos = false
                self?.refreshRepoScan()
            }
        }
    }

    func checkForUpdatesIfNeeded() {
        let lastCheck = UserDefaults.standard.double(forKey: "tokencraft.lastUpdateCheck")
        let now = Date().timeIntervalSince1970
        if now - lastCheck > 86_400 {
            checkForUpdates(silent: true)
        }
    }

    func checkForUpdates(silent: Bool = false) {
        guard !isCheckingUpdates else { return }
        isCheckingUpdates = true
        if !silent { updateStatusText = "Checking..." }

        let currentVersion = (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "0.2.0"

        Task.detached { [weak self] in
            var req = URLRequest(url: Self.githubReleasesAPI)
            req.setValue("TokenCraft/\(currentVersion)", forHTTPHeaderField: "User-Agent")
            req.timeoutInterval = 6.0

            do {
                let (data, response) = try await URLSession.shared.data(for: req)
                guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
                    await MainActor.run {
                        self?.isCheckingUpdates = false
                        if !silent { self?.updateStatusText = "Up to date (v\(currentVersion))" }
                    }
                    return
                }
                struct GHRelease: Decodable {
                    let tag_name: String
                    let html_url: String
                }
                let rel = try JSONDecoder().decode(GHRelease.self, from: data)
                let remote = rel.tag_name.trimmingCharacters(in: CharacterSet(charactersIn: "vV"))
                UserDefaults.standard.set(Date().timeIntervalSince1970, forKey: "tokencraft.lastUpdateCheck")

                let isNewer = remote.compare(currentVersion, options: .numeric) == .orderedDescending
                await MainActor.run {
                    guard let self else { return }
                    self.isCheckingUpdates = false
                    if isNewer, let url = URL(string: rel.html_url) {
                        self.availableUpdateVersion = remote
                        self.availableUpdateURL = url
                        self.updateStatusText = "Update v\(remote) available"
                    } else if !silent {
                        self.updateStatusText = "Up to date (v\(currentVersion))"
                    }
                }
            } catch {
                await MainActor.run {
                    self?.isCheckingUpdates = false
                    if !silent { self?.updateStatusText = "Offline / Up to date" }
                }
            }
        }
    }

    nonisolated private static func resolveTokencraftExecutable() -> String? {
        // Prefer the CLI bundled inside TokenCraft.app so macOS TCC on ~/Documents never blocks execution
        if let resourcePath = Bundle.main.resourcePath {
            let bundled = "\(resourcePath)/tokencraft_cli/bin/tokencraft"
            if FileManager.default.isExecutableFile(atPath: bundled) {
                return bundled
            }
        }
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let candidates = [
            "\(home)/.local/bin/tokencraft",
            "\(home)/Documents/Developer/TokenCraft/bin/tokencraft",
            "/usr/local/bin/tokencraft",
            "/opt/homebrew/bin/tokencraft",
        ]
        if let found = candidates.first(where: { FileManager.default.isExecutableFile(atPath: $0) }) {
            return found
        }
        return nil
    }

    nonisolated private static func runProcess(executable: String, arguments: [String]) -> (Int32, String, String) {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments

        var env = ProcessInfo.processInfo.environment
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let extraPath = "\(home)/.local/bin:/opt/homebrew/bin:/usr/local/bin"
        env["PATH"] = extraPath + ":" + (env["PATH"] ?? "/usr/bin:/bin")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        process.environment = env

        let outPipe = Pipe()
        let errPipe = Pipe()
        process.standardOutput = outPipe
        process.standardError = errPipe

        do {
            try process.run()
            let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
            let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            return (
                process.terminationStatus,
                String(data: outData, encoding: .utf8) ?? "",
                String(data: errData, encoding: .utf8) ?? ""
            )
        } catch {
            return (-1, "", error.localizedDescription)
        }
    }

    nonisolated private static func runCliJSON<T: Decodable>(_ arguments: [String], as type: T.Type) -> Result<T, Error> {
        guard let exe = resolveTokencraftExecutable() else {
            return .failure(NSError(
                domain: "TokenCraft",
                code: 1,
                userInfo: [NSLocalizedDescriptionKey: "Could not find `tokencraft` CLI in ~/.local/bin or /opt/homebrew/bin."]
            ))
        }

        let (status, stdout, stderr) = runProcess(executable: exe, arguments: arguments)
        guard status == 0 else {
            let msg = stderr.isEmpty ? stdout : stderr
            return .failure(NSError(
                domain: "TokenCraft",
                code: Int(status),
                userInfo: [NSLocalizedDescriptionKey: msg.trimmingCharacters(in: .whitespacesAndNewlines)]
            ))
        }

        guard let data = stdout.data(using: .utf8) else {
            return .failure(NSError(
                domain: "TokenCraft",
                code: 2,
                userInfo: [NSLocalizedDescriptionKey: "Invalid UTF-8 output from tokencraft."]
            ))
        }

        do {
            let decoded = try JSONDecoder().decode(T.self, from: data)
            return .success(decoded)
        } catch {
            return .failure(error)
        }
    }
}
