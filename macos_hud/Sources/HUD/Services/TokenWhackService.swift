import AppKit
import Foundation
import ServiceManagement

@MainActor
final class TokenWhackService: ObservableObject {
    @Published var window: TimeWindow = .session {
        didSet {
            if !demoMode {
                refreshAudit()
            }
        }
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
    @Published var customScanRoot: String = UserDefaults.standard.string(forKey: "tokenwhack.customScanRoot") ?? ""
    @Published var showOnboarding: Bool = !UserDefaults.standard.bool(forKey: "tokenwhack.onboardingDismissed")
    @Published var launchAtLogin: Bool = (SMAppService.mainApp.status == .enabled)
    @Published var pythonMissing: Bool = false
    @Published var availableUpdateVersion: String?
    @Published var availableUpdateURL: URL?
    @Published var availableUpdateAssetURL: URL?
    @Published var availableUpdateAssetName: String?
    @Published var isDownloadingUpdate: Bool = false
    @Published var isCheckingUpdates: Bool = false
    @Published var updateStatusText: String?
    @Published var benchmarkResult: BenchmarkResult?
    @Published var isRunningBenchmark: Bool = false
    @Published var dbMaintStatus: String?
    @Published var routingProfile: String = "balanced"
    @Published var isSettingRouting: Bool = false
    @Published var modelRecommendations: ModelRecommendationSet?
    @Published var isLoadingModels: Bool = false
    @Published var checkpointStatus: String?
    @Published var isCreatingCheckpoint: Bool = false
    @Published var autoPreempt: Bool = true
    @Published var preemptStatus: String?
    @Published var mlxServeCommand: String?
    @Published var expandedSetupHelpId: String?
    @Published var expandedGaugeHelpTitle: String?
    @Published var isUpdatingStaleGraphs: Bool = false
    @Published var cloudOverflowEnabled: Bool = false
    @Published var activeMcpProfile: String = "dev"
    @Published var showModelsAdvanced: Bool = false
    @Published var batteryStepDown: Bool = false
    @Published var kvCacheStatus: String?
    @Published var isCleaningKvCache: Bool = false
    @Published var otelEnabled: Bool = false
    @Published var copiedOtlpEnv: Bool = false
    @Published var showOtelHelp: Bool = false
    @Published var watchdogAlerts: [WatchdogAlertItem] = []
    @Published var runway: RunwayStatusInfo?
    @Published var previousRoutingProfileBeforeShift: String?
    private var notifiedWatchdogIds: Set<String> = []

    static let sponsorURL = URL(string: "https://github.com/sponsors/TheronSmash")!
    static let githubReleasesAPI = URL(string: "https://api.github.com/repos/TheronSmash/TokenWhack/releases/latest")!

    private let demoMode: Bool
    private var timer: Timer?
    private var pollTick: Int = 0

    init(demoMode: Bool = false) {
        self.demoMode = demoMode
        if demoMode {
            populateDemoData()
        } else {
            if showOnboarding {
                selectedTab = .setup
            }
            checkPythonAvailability()
            refreshAll()
            startPolling()
            checkForUpdatesIfNeeded()
        }
    }

    private func populateDemoData() {
        showOnboarding = false
        pythonMissing = false
        launchAtLogin = true
        window = .today
        lastUpdated = Date()

        doctor = DoctorReport(
            hardware: HardwareInfo(
                os: "Darwin",
                arch: "arm64",
                chip: "Apple M4 Pro",
                ramGb: 36.0,
                gpuBudgetGb: 28.1,
                memoryBandwidthGbs: 273.0,
                isAppleSilicon: true
            ),
            ollama: OllamaInfo(
                running: true,
                models: [
                    OllamaModel(
                        name: "gemma4-26b-24k:latest",
                        sizeGb: 16.4,
                        quant: "Q4_K_M",
                        family: "gemma4",
                        paramSize: "26B"
                    )
                ],
                activeModel: "gemma4-26b-24k:latest",
                activeGpuPercent: 100.0,
                activeContext: 24576
            ),
            agyLocal: AgyLocalInfo(
                exists: true,
                executable: true,
                inPath: true,
                path: "~/.local/bin/agy-local",
                defaultModel: "gemma4-26b-24k:latest",
                defaultCtx: 24576
            ),
            hybrid: HybridInfo(
                ollamaEnv: ["OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0", "OLLAMA_KEEP_ALIVE": "15m"],
                recommendedKeepAlive: KeepAliveRecommendation(keepAlive: "15m", reason: "36–48 GB unified memory balances warm reuse against reclaim."),
                rtk: RtkCheck(installed: true, version: "0.2.8", antigravityHook: true, opencodePlugin: true),
                graphify: GraphifyCheck(installed: true, mcpInstalled: true, antigravityMcp: true, zedMcp: true),
                opencode: OpenCodeCheck(installed: true, configExists: true, defaultModel: "gemma4-26b-24k", telemetryPlugin: true),
                zed: ZedCheck(configExists: true, defaultProvider: "ollama", defaultModel: "gemma4-26b-24k", contextWindow: 24576, graphifyMcp: true),
                telemetryDb: DbCheck(path: "~/.tokenwhack/telemetry.db", exists: true, hasEventsTable: true, eventCount: 4820),
                memoryThrashing: MemoryThrashing(
                    supported: true,
                    status: "healthy",
                    thrashing: false,
                    pressureLevel: "normal",
                    swapinPerSec: 0,
                    swapoutPerSec: 0,
                    staticSwapGb: 0.0,
                    gpuOffloadPct: 100.0
                ),
                startupContextTax: nil,
                swarmConcurrency: SwarmConcurrencyInfo(
                    slotCap: 2,
                    maxQueue: 6,
                    recommendedNumParallel: 2,
                    recommendedMaxQueue: 6,
                    activeAgents: 0,
                    queuedAgents: 0,
                    congested: false,
                    cloudOverflowEnabled: false,
                    batchingRecommendation: nil
                ),
                kvCache: nil,
                batteryGuard: nil,
                editorDrift: nil,
                otelReceiver: nil,
                watchdog: nil,
                runway: nil,
                remoteScopeNote: nil,
                localBackends: [
                    LocalBackend(name: "Ollama", url: "http://127.0.0.1:11434", running: true, models: ["gemma4-26b-24k:latest"]),
                    LocalBackend(name: "LM Studio", url: "http://127.0.0.1:1234", running: false, models: []),
                    LocalBackend(name: "MLX / llama-server", url: "http://127.0.0.1:8080", running: false, models: []),
                    LocalBackend(name: "Docker Model Runner", url: "http://127.0.0.1:12434", running: false, models: []),
                ],
                autoPreempt: true,
                summary: HybridSummary(status: "healthy", issues: [], warnings: [])
            ),
            routing: RoutingInfo(
                active: "balanced",
                activeMaxFiles: 3,
                recommended: "balanced",
                recommendedMaxFiles: 3,
                reason: "gemma4-26b-24k (model 26B, 24K ctx) with 36 GB RAM",
                model: "gemma4-26b-24k:latest",
                ctx: 24576
            ),
            status: "ok"
        )
        routingProfile = "balanced"
        autoPreempt = true
        mlxServeCommand = "mlx_lm.server --model mlx-community/Qwen2.5-Coder-14B-Instruct-4bit --port 8080 --max-kv-size 24576 --kv-bits 8"
        modelRecommendations = ModelRecommendationSet(
            source: "llmfit",
            ramGb: 36.0,
            updatedAt: "2026-12-31",
            models: [
                RecommendedModel(
                    name: "gemma4:26b-a4b-it-qat",
                    quant: "Q4",
                    quantization: nil,
                    ctx: 24576,
                    context: nil,
                    estRamGb: 16.4,
                    estimatedMemoryGb: nil,
                    estTokPerSec: "~55–71 tok/s",
                    notes: "Sweet spot MoE model with fast Metal tok/s"
                ),
                RecommendedModel(
                    name: "qwen3-coder:30b",
                    quant: "Q4_K_M",
                    quantization: nil,
                    ctx: 24576,
                    context: nil,
                    estRamGb: 17.5,
                    estimatedMemoryGb: nil,
                    estTokPerSec: "~74–97 tok/s",
                    notes: "30B MoE (3B active) — fits 24–36 GB Macs with headroom for embeddings"
                ),
                RecommendedModel(
                    name: "qwen2.5-coder:32b",
                    quant: "Q4_K_M",
                    quantization: nil,
                    ctx: 24576,
                    context: nil,
                    estRamGb: 20.5,
                    estimatedMemoryGb: nil,
                    estTokPerSec: "~8–11 tok/s",
                    notes: "32B dense coder — best on 36 GB+ Macs"
                ),
            ]
        )

        setupInspect = SetupInspectReport(
            unconfiguredCount: 1,
            targets: [
                SetupTarget(
                    id: "rtk",
                    title: "RTK Shell Token Trimmer",
                    description: "Strips noisy git, cargo, pytest, and build output before context.",
                    configured: true,
                    recommended: true,
                    canAutoDeploy: true,
                    manualHint: nil,
                    help: SetupTargetHelp(
                        whatItDoes: "CLI proxy that filters noisy terminal output before the LLM reads it.",
                        whyItSaves: "Cuts shell output tokens by 60%–90% while preserving errors and diffs.",
                        howWired: "Installs rtk and hooks shell auto-rewrite rules into supported agents.",
                        docsUrl: "https://theronsmash.github.io/TokenWhack/docs/#rtk"
                    )
                ),
                SetupTarget(
                    id: "graphify",
                    title: "Graphify Code Graph & MCP",
                    description: "Wires structural codebase maps across Antigravity, Claude, Cursor & Zed.",
                    configured: true,
                    recommended: true,
                    canAutoDeploy: true,
                    manualHint: nil,
                    help: SetupTargetHelp(
                        whatItDoes: "Local AST parser that turns your repo into a queryable knowledge graph.",
                        whyItSaves: "Replaces reading dozens of whole files with targeted structure queries.",
                        howWired: "Wires graphify-mcp across editors and adds post-commit Git hooks.",
                        docsUrl: "https://theronsmash.github.io/TokenWhack/docs/#graphify"
                    )
                ),
                SetupTarget(
                    id: "ollama_env",
                    title: "Ollama Metal & KV-Cache Env",
                    description: "Enables FlashAttention, q8_0 KV cache, and calibrated context ceiling.",
                    configured: true,
                    recommended: true,
                    canAutoDeploy: true,
                    manualHint: nil,
                    help: SetupTargetHelp(
                        whatItDoes: "Configures Ollama Metal GPU tuning with FlashAttention and 8-bit KV cache.",
                        whyItSaves: "Halves KV-cache RAM and keeps models resident on GPU without swap.",
                        howWired: "Sets launchctl env vars and appends a marked block to ~/.zshrc.",
                        docsUrl: "https://theronsmash.github.io/TokenWhack/docs/#ollama-mlx"
                    )
                ),
                SetupTarget(
                    id: "model_alias",
                    title: "Calibrated Model Alias (gemma4-26b-24k)",
                    description: "RAM-matched 24K context preset kept 100% resident on Metal GPU.",
                    configured: true,
                    recommended: true,
                    canAutoDeploy: true,
                    manualHint: nil,
                    help: SetupTargetHelp(
                        whatItDoes: "Creates a local Ollama model alias pre-sized for your Mac's memory.",
                        whyItSaves: "Offloads routine edits locally at $0.00 API cost.",
                        howWired: "Runs ollama create with a calibrated num_ctx Modelfile.",
                        docsUrl: "https://theronsmash.github.io/TokenWhack/docs/#ollama-mlx"
                    )
                ),
                SetupTarget(
                    id: "ide_rules",
                    title: "Multi-IDE Routing Rules",
                    description: "Deploy global rules for Cursor, Windsurf, Claude Code & VS Code.",
                    configured: false,
                    recommended: true,
                    canAutoDeploy: true,
                    manualHint: nil,
                    help: SetupTargetHelp(
                        whatItDoes: "Teaches AI editors when to keep scoped edits local vs. cloud.",
                        whyItSaves: "Saves paid cloud quota for architecture and complex refactors.",
                        howWired: "Appends marker-wrapped blocks to GEMINI.md, CLAUDE.md, and AGENTS.md.",
                        docsUrl: "https://theronsmash.github.io/TokenWhack/docs/#routing-rules"
                    )
                ),
                SetupTarget(
                    id: "local_embeddings",
                    title: "Local Embeddings (nomic-embed-text)",
                    description: "~275 MB local embedding model pinned in Ollama for Continue.dev & local RAG.",
                    configured: true,
                    recommended: true,
                    canAutoDeploy: true,
                    manualHint: nil,
                    help: SetupTargetHelp(
                        whatItDoes: "Tiny local model pinned in Ollama for codebase indexing and RAG.",
                        whyItSaves: "Keeps indexing 100% local without evicting your main coding LLM.",
                        howWired: "Sets OLLAMA_MAX_LOADED_MODELS=2 and wires Continue.dev / OpenCode.",
                        docsUrl: "https://theronsmash.github.io/TokenWhack/docs/#local-embeddings"
                    )
                ),
            ]
        )
        selectedSetupTargets = ["ide_rules"]

        repoScan = ScanReposReport(
            rootsScanned: ["~/Developer"],
            permissionDenied: nil,
            tccWarnings: nil,
            totalRepos: 3,
            unconfiguredCount: 1,
            repos: [
                LocalRepoStatus(
                    name: "acme-api",
                    path: "~/Developer/acme-api",
                    configured: true,
                    hasGeminiRules: true,
                    hasIgnores: true,
                    hasGraphify: true,
                    graphNodes: 412,
                    graphStale: false,
                    isRust: true,
                    hasRustFixer: true,
                    isCraftAnything: false
                ),
                LocalRepoStatus(
                    name: "web-dashboard",
                    path: "~/Developer/web-dashboard",
                    configured: true,
                    hasGeminiRules: true,
                    hasIgnores: true,
                    hasGraphify: true,
                    graphNodes: 286,
                    graphStale: false,
                    isRust: false,
                    hasRustFixer: false,
                    isCraftAnything: false
                ),
                LocalRepoStatus(
                    name: "cli-toolkit",
                    path: "~/Developer/cli-toolkit",
                    configured: false,
                    hasGeminiRules: false,
                    hasIgnores: false,
                    hasGraphify: false,
                    graphNodes: nil,
                    graphStale: false,
                    isRust: false,
                    hasRustFixer: false,
                    isCraftAnything: false
                ),
            ]
        )
        selectedRepoPath = "~/Developer/acme-api"
        initReport = InitReport(
            targetDir: "~/Developer/acme-api",
            dryRun: false,
            created: [],
            updated: [],
            unchanged: [".gitignore", ".geminiignore", ".antigravityignore", "GEMINI.md"],
            skipped: []
        )

        audit = AuditReport(
            sessionId: "demo-today",
            window: "today",
            windowLabel: "Today",
            sessionCount: 9,
            cacheHitRate: 92.4,
            inputTokens: 1_540_000,
            cacheReadTokens: 18_720_000,
            outputTokens: 440_000,
            billedTokens: 1_980_000,
            totalCloudTokens: 20_700_000,
            totalTurns: 142,
            offloadRatio: 38.2,
            combinedSavedTokens: 1_652_000,
            combinedSavingsRatio: 54.6,
            missedLocalOffloads: MissedOffloads(repairLoops: 4, singleFileEdits: 7, localDelegations: 64, totalMissed: 11),
            local: LocalTelemetry(runs: 64, promptTokens: 980_000, evalTokens: 260_000, totalTokens: 1_240_000, source: "ollama"),
            rtk: RtkTelemetry(installed: true, totalCommands: 186, totalInput: 642_000, totalOutput: 230_000, totalSaved: 412_000, avgSavingsPct: 64.2),
            timeline: [
                TimelinePoint(label: "09:00", cloudBilled: 210_000, localTokens: 140_000),
                TimelinePoint(label: "10:00", cloudBilled: 340_000, localTokens: 260_000),
                TimelinePoint(label: "11:00", cloudBilled: 420_000, localTokens: 290_000),
                TimelinePoint(label: "12:00", cloudBilled: 180_000, localTokens: 120_000),
                TimelinePoint(label: "13:00", cloudBilled: 310_000, localTokens: 190_000),
                TimelinePoint(label: "14:00", cloudBilled: 290_000, localTokens: 140_000),
                TimelinePoint(label: "15:00", cloudBilled: 230_000, localTokens: 100_000),
            ],
            modelBreakdown: [
                ModelBreakdownItem(name: "claude-sonnet-4", tokens: 960_000, kind: "cloud"),
                ModelBreakdownItem(name: "gemini-2.5-pro", tokens: 1_020_000, kind: "cloud"),
                ModelBreakdownItem(name: "ollama/gemma4-26b-24k", tokens: 1_240_000, kind: "local"),
            ],
            bloatAlert: nil,
            localEscalationWaste: nil,
            repoBreakdown: [
                RepoUsageItem(name: "acme-api", path: "~/Developer/acme-api", cloudTokens: 1_120_000, missedLocal: 4, hasRules: true, isCraftAnything: false, workspaceLabel: nil),
                RepoUsageItem(name: "web-dashboard", path: "~/Developer/web-dashboard", cloudTokens: 860_000, missedLocal: 2, hasRules: true, isCraftAnything: false, workspaceLabel: nil),
            ],
            clients: [
                ClientUsageItem(name: "Antigravity", tokens: 1_180_000, kind: "cloud"),
                ClientUsageItem(name: "Claude Code", tokens: 800_000, kind: "cloud"),
                ClientUsageItem(name: "Local GPU", tokens: 1_240_000, kind: "local"),
            ],
            estimatedSavingsUsd: 18.40,
            estimatedCloudCostUsd: 14.20,
            outputSharePct: 18.4,
            outputToUncachedRatio: 0.23,
            outputBloatTip: nil,
            yieldMetrics: YieldMetricsInfo(
                commits: 4,
                trackedRepos: 2,
                uncachedTokensPerCommit: 12500,
                outputTokensPerCommit: 4200,
                zeroCommitBurnTokens: 0
            )
        )

        runway = RunwayStatusInfo(
            providers: [
                RunwayProviderInfo(
                    id: "antigravity",
                    label: "Antigravity",
                    planMode: "5h_weekly",
                    source: "agy",
                    sourceType: "Exact",
                    fiveHourUsedPct: 64.0,
                    fiveHourRemainingPct: 36.0,
                    resetsInLabel: "1h 42m",
                    weeklyUsedPct: 48.0,
                    weeklyRemainingPct: 52.0,
                    weeklyCapOverrides5h: false,
                    paceLabel: "on pace",
                    alertLevel: "ok"
                ),
                RunwayProviderInfo(
                    id: "claude_code",
                    label: "Claude Code",
                    planMode: "5h_weekly",
                    source: "telemetry.db",
                    sourceType: "Est.",
                    fiveHourUsedPct: 82.0,
                    fiveHourRemainingPct: 18.0,
                    resetsInLabel: "2h 15m",
                    weeklyUsedPct: 56.0,
                    weeklyRemainingPct: 44.0,
                    weeklyCapOverrides5h: false,
                    paceLabel: "burning fast",
                    alertLevel: "warning"
                ),
                RunwayProviderInfo(
                    id: "codex",
                    label: "Codex CLI",
                    planMode: "weekly_only",
                    source: "telemetry.db",
                    sourceType: "Est.",
                    fiveHourUsedPct: 0.0,
                    fiveHourRemainingPct: 100.0,
                    resetsInLabel: "ready",
                    weeklyUsedPct: 31.0,
                    weeklyRemainingPct: 69.0,
                    weeklyCapOverrides5h: false,
                    paceLabel: "room to spare",
                    alertLevel: "ok"
                ),
            ],
            codexbarAvailable: false,
            agyAvailable: true,
            maxUsedPct: 82.0,
            alertLevel: "warning",
            shiftToLocalRecommended: true,
            focusCap: nil,
            focusWarning: false,
            focusMessage: nil,
            rolloverNudges: nil
        )
    }

    var staleGraphCount: Int {
        repoScan?.repos.filter { $0.hasGraphify && ($0.graphStale == true) }.count ?? 0
    }

    var queuedAgentsCount: Int {
        doctor?.hybrid?.swarmConcurrency?.queuedAgents ?? 0
    }

    func setCloudOverflow(_ enabled: Bool) {
        cloudOverflowEnabled = enabled
        let state = enabled ? "on" : "off"
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["set-cloud-overflow", state, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func applyMcpProfile(_ profile: String) {
        activeMcpProfile = profile
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["mcp-profile", profile, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func cleanKvCaches() {
        guard !isCleaningKvCache else { return }
        isCleaningKvCache = true
        kvCacheStatus = "Clearing local KV caches…"
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["clean-cache", "--json"], as: CleanCacheResult.self)
            await MainActor.run {
                guard let self else { return }
                self.isCleaningKvCache = false
                switch result {
                case .success(let res):
                    self.kvCacheStatus = res.message
                case .failure(let err):
                    self.kvCacheStatus = "Cache clear failed: \(err.localizedDescription)"
                }
                self.refreshDoctor()
            }
        }
    }

    func setBatteryStepDown(_ enabled: Bool) {
        batteryStepDown = enabled
        let state = enabled ? "on" : "off"
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["set-battery-guard", state, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func setOtelEnabled(_ enabled: Bool) {
        otelEnabled = enabled
        let action = enabled ? "enable" : "disable"
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["otel", action, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    var otlpEnvSnippet: String {
        let port = doctor?.hybrid?.otelReceiver?.port ?? 4318
        return """
        export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:\(port)"
        export OTEL_EXPORTER_OTLP_PROTOCOL="http/json"
        export OTEL_LOG_USER_PROMPTS="0"
        """
    }

    func copyOtlpEnv() {
        copyToClipboard(otlpEnvSnippet)
        copiedOtlpEnv = true
        Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: 2_500_000_000)
            self?.copiedOtlpEnv = false
        }
    }

    func snoozeWatchdog(minutes: Int = 15) {
        watchdogAlerts = []
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["watchdog", "snooze", "--minutes", "\(minutes)", "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func dismissWatchdogAlert(_ id: String) {
        watchdogAlerts.removeAll { $0.id == id }
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["watchdog", "dismiss", "--alert-id", id, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    private func sendMacNotification(title: String, body: String) {
        let safeTitle = title.replacingOccurrences(of: "\"", with: "'")
        let safeBody = body.replacingOccurrences(of: "\"", with: "'")
        let script = "display notification \"\(safeBody)\" with title \"\(safeTitle)\""
        Task.detached {
            let _ = Self.runProcess(executable: "/usr/bin/osascript", arguments: ["-e", script])
        }
    }

    func rebuildAllStaleGraphs() {
        guard !isUpdatingStaleGraphs else { return }
        let stalePaths = repoScan?.repos
            .filter { $0.hasGraphify && ($0.graphStale == true) }
            .map(\.path) ?? []
        guard !stalePaths.isEmpty else { return }

        isUpdatingStaleGraphs = true
        Task.detached { [weak self] in
            if let exe = Self.resolveTokenwhackExecutable() {
                for path in stalePaths {
                    let _ = Self.runProcess(executable: exe, arguments: ["build-graph", path, "--json"])
                }
            }
            await MainActor.run {
                guard let self else { return }
                self.isUpdatingStaleGraphs = false
                self.refreshRepoScan()
            }
        }
    }

    var menuBarLabel: String {
        guard let audit else { return "TokenWhack" }
        let savedPct = Int(round(audit.combinedSavingsRatio))
        return "\(savedPct)%"
    }

    func startPolling() {
        timer?.invalidate()
        pollTick = 0
        timer = Timer.scheduledTimer(withTimeInterval: 15.0, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self else { return }
                self.pollTick += 1
                self.refreshAudit()
                if self.pollTick % 4 == 0 {
                    self.refreshRepoScan()
                }
            }
        }
    }

    func refreshAll() {
        refreshAudit()
        refreshDoctor()
        refreshSetupInspect()
        refreshRepoScan()
        refreshModelRecommendations()
    }

    func refreshModelRecommendations(refreshRemote: Bool = false) {
        guard !isLoadingModels else { return }
        isLoadingModels = true
        let args = refreshRemote ? ["models", "--refresh", "--json"] : ["models", "--json"]
        Task.detached { [weak self] in
            let result = Self.runCliJSON(args, as: ModelsRecommendationReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isLoadingModels = false
                if case .success(let report) = result {
                    self.modelRecommendations = report.recommendations
                }
            }
        }
    }

    func notifyCopied(_ command: String) {
        copyToClipboard(command)
        copiedCommand = command
        Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            guard let self, self.copiedCommand == command else { return }
            self.copiedCommand = nil
        }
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
                    if let active = report.routing?.active {
                        self.routingProfile = active
                    }
                    if let ap = report.hybrid?.autoPreempt {
                        self.autoPreempt = ap
                    }
                    if let co = report.hybrid?.swarmConcurrency?.cloudOverflowEnabled {
                        self.cloudOverflowEnabled = co
                    }
                    if let bg = report.hybrid?.batteryGuard?.autoStepDown {
                        self.batteryStepDown = bg
                    }
                    if let oe = report.hybrid?.otelReceiver?.enabled {
                        self.otelEnabled = oe
                    }
                    let alerts = report.hybrid?.watchdog?.activeAlerts ?? []
                    self.watchdogAlerts = alerts
                    self.runway = report.hybrid?.runway
                    for alert in alerts where !self.notifiedWatchdogIds.contains(alert.id) {
                        self.notifiedWatchdogIds.insert(alert.id)
                        self.sendMacNotification(title: "TokenWhack Watchdog", body: alert.message)
                    }
                case .failure(let err):
                    self.cliError = err.localizedDescription
                }
            }
        }
    }

    func shiftToLocalAggressive() {
        if routingProfile != "aggressive" {
            previousRoutingProfileBeforeShift = routingProfile
            setRoutingProfile("aggressive")
        }
    }

    func revertLocalShift() {
        let prev = previousRoutingProfileBeforeShift ?? "balanced"
        previousRoutingProfileBeforeShift = nil
        setRoutingProfile(prev)
    }

    func setRoutingProfile(_ profile: String) {
        guard !isSettingRouting else { return }
        routingProfile = profile
        isSettingRouting = true
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["set-routing", profile, "--json"], as: SetRoutingReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isSettingRouting = false
                if case .success(let report) = result {
                    self.routingProfile = report.profile
                    self.refreshDoctor()
                    self.refreshAudit()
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
            UserDefaults.standard.set(url.path, forKey: "tokenwhack.customScanRoot")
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
        UserDefaults.standard.set(true, forKey: "tokenwhack.onboardingDismissed")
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
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["unload", "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func setAutoPreempt(_ enabled: Bool) {
        autoPreempt = enabled
        let state = enabled ? "on" : "off"
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["set-preempt", state, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func preemptRuntimes(target: String = "all") {
        preemptStatus = "Freeing GPU memory…"
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["preempt", "--target", target, "--json"], as: PreemptResult.self)
            await MainActor.run {
                guard let self else { return }
                let msg: String
                switch result {
                case .success(let res):
                    msg = res.message
                    self.refreshDoctor()
                case .failure(let err):
                    msg = err.localizedDescription
                }
                self.preemptStatus = msg
                Task { @MainActor [weak self] in
                    try? await Task.sleep(nanoseconds: 4_000_000_000)
                    guard let self, self.preemptStatus == msg else { return }
                    self.preemptStatus = nil
                }
            }
        }
    }

    func copyOrRunMlxServe(runInTerminal: Bool) {
        let shouldPreempt = autoPreempt && runInTerminal
        Task.detached { [weak self] in
            var args = ["mlx-serve", "--dry-run", "--json"]
            if shouldPreempt {
                let _ = Self.runCliJSON(["preempt", "--target", "mlx", "--json"], as: PreemptResult.self)
            }
            let result = Self.runCliJSON(args, as: MlxServePlan.self)
            await MainActor.run {
                guard let self else { return }
                switch result {
                case .success(let plan):
                    self.mlxServeCommand = plan.command
                    if runInTerminal {
                        self.runInTerminal(plan.command)
                        self.preemptStatus = "Launched MLX (\(plan.maxKvSize / 1024)K KV, \(plan.kvBits)-bit)"
                    } else {
                        self.notifyCopied(plan.command)
                    }
                    self.refreshDoctor()
                case .failure(let err):
                    self.preemptStatus = err.localizedDescription
                }
            }
        }
    }

    func toggleMcpServer(editor: String, server: String, disable: Bool) {
        let flag = disable ? "--disable" : "--enable"
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["toggle-mcp", "--editor", editor, "--server", server, flag, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
            }
        }
    }

    func setContextPreset(_ preset: String) {
        Task.detached { [weak self] in
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["set-ctx", preset, "--json"])
            await MainActor.run {
                self?.refreshDoctor()
                self?.refreshSetupInspect()
            }
        }
    }

    func exportTelemetryCsv() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "tokenwhack_telemetry.csv"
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
            guard let exe = Self.resolveTokenwhackExecutable() else { return }
            let _ = Self.runProcess(executable: exe, arguments: ["build-graph", path, "--json"])
            await MainActor.run {
                self?.isScanningRepos = false
                self?.refreshRepoScan()
            }
        }
    }

    func checkForUpdatesIfNeeded() {
        let lastCheck = UserDefaults.standard.double(forKey: "tokenwhack.lastUpdateCheck")
        let now = Date().timeIntervalSince1970
        if now - lastCheck > 86_400 {
            checkForUpdates(silent: true)
        }
    }

    func checkForUpdates(silent: Bool = false) {
        guard !isCheckingUpdates else { return }
        isCheckingUpdates = true
        if !silent { updateStatusText = "Checking..." }

        let currentVersion = (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "0.8.2"

        Task.detached { [weak self] in
            var req = URLRequest(url: Self.githubReleasesAPI)
            req.setValue("TokenWhack/\(currentVersion)", forHTTPHeaderField: "User-Agent")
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
                struct GHAsset: Decodable {
                    let name: String
                    let browser_download_url: String
                }
                struct GHRelease: Decodable {
                    let tag_name: String
                    let html_url: String
                    let assets: [GHAsset]?
                }
                let rel = try JSONDecoder().decode(GHRelease.self, from: data)
                let remote = rel.tag_name.trimmingCharacters(in: CharacterSet(charactersIn: "vV"))
                UserDefaults.standard.set(Date().timeIntervalSince1970, forKey: "tokenwhack.lastUpdateCheck")

                let dmgAsset = rel.assets?.first(where: { $0.name.lowercased().hasSuffix(".dmg") })
                let isNewer = remote.compare(currentVersion, options: .numeric) == .orderedDescending
                await MainActor.run {
                    guard let self else { return }
                    self.isCheckingUpdates = false
                    if isNewer, let url = URL(string: rel.html_url) {
                        self.availableUpdateVersion = remote
                        self.availableUpdateURL = url
                        self.availableUpdateAssetName = dmgAsset?.name
                        self.availableUpdateAssetURL = dmgAsset.flatMap { URL(string: $0.browser_download_url) }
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

    func downloadAndOpenUpdate() {
        guard !isDownloadingUpdate else { return }
        guard let assetURL = availableUpdateAssetURL else {
            if let fallback = availableUpdateURL {
                NSWorkspace.shared.open(fallback)
            }
            return
        }
        let versionLabel = availableUpdateVersion ?? "latest"
        let filename = availableUpdateAssetName ?? "TokenWhack-\(versionLabel).dmg"
        isDownloadingUpdate = true
        updateStatusText = "Downloading v\(versionLabel)…"

        Task.detached { [weak self] in
            do {
                let (tempURL, _) = try await URLSession.shared.download(from: assetURL)
                let downloads = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
                    ?? FileManager.default.temporaryDirectory
                let destURL = downloads.appendingPathComponent(filename)
                if FileManager.default.fileExists(atPath: destURL.path) {
                    try? FileManager.default.removeItem(at: destURL)
                }
                try FileManager.default.moveItem(at: tempURL, to: destURL)
                await MainActor.run {
                    guard let self else { return }
                    self.isDownloadingUpdate = false
                    self.updateStatusText = "Opened \(filename)"
                    NSWorkspace.shared.open(destURL)
                }
            } catch {
                await MainActor.run {
                    guard let self else { return }
                    self.isDownloadingUpdate = false
                    self.updateStatusText = "Download failed — opened browser"
                    if let fallback = self.availableUpdateURL {
                        NSWorkspace.shared.open(fallback)
                    }
                }
            }
        }
    }

    func updateStackInTerminal() {
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["update-tools", "--dry-run", "--json"], as: UpdateToolsPlan.self)
            await MainActor.run {
                guard let self else { return }
                switch result {
                case .success(let plan):
                    if !plan.shellCommand.isEmpty {
                        self.runInTerminal(plan.shellCommand)
                        self.updateStatusText = "Updating stack in Terminal…"
                    } else {
                        self.updateStatusText = "Registries refreshed"
                    }
                    self.refreshDoctor()
                    self.refreshSetupInspect()
                case .failure(let err):
                    self.updateStatusText = err.localizedDescription
                }
            }
        }
    }

    var selectedRepoIsGit: Bool {
        guard !selectedRepoPath.isEmpty else { return false }
        if demoMode { return true }
        let expanded = (selectedRepoPath as NSString).expandingTildeInPath
        return FileManager.default.fileExists(atPath: (expanded as NSString).appendingPathComponent(".git"))
    }

    func initializeGitRepo(for path: String) {
        guard !isCreatingCheckpoint, !path.isEmpty else { return }
        isCreatingCheckpoint = true
        checkpointStatus = "Initializing Git…"
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["git-init", path, "--json"], as: CheckpointReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isCreatingCheckpoint = false
                let msg: String
                switch result {
                case .success(let report):
                    msg = report.ok ? "Initialized local Git repo." : (report.error ?? "git init failed.")
                    if report.ok {
                        self.refreshRepoScan()
                    }
                case .failure(let err):
                    msg = err.localizedDescription
                }
                self.checkpointStatus = msg
                Task { @MainActor [weak self] in
                    try? await Task.sleep(nanoseconds: 4_000_000_000)
                    guard let self, self.checkpointStatus == msg else { return }
                    self.checkpointStatus = nil
                }
            }
        }
    }

    func createCheckpoint(for path: String) {
        guard !isCreatingCheckpoint, !path.isEmpty else { return }
        isCreatingCheckpoint = true
        checkpointStatus = "Saving checkpoint…"
        Task.detached { [weak self] in
            let result = Self.runCliJSON(["checkpoint", path, "--json"], as: CheckpointReport.self)
            await MainActor.run {
                guard let self else { return }
                self.isCreatingCheckpoint = false
                let msg: String
                switch result {
                case .success(let report):
                    if report.status == "clean" {
                        msg = "Already clean — nothing to checkpoint."
                    } else if report.ok, let sha = report.commit {
                        msg = "Saved checkpoint (\(sha))."
                    } else {
                        msg = report.error ?? "Checkpoint failed."
                    }
                case .failure(let err):
                    msg = err.localizedDescription
                }
                self.checkpointStatus = msg
                Task { @MainActor [weak self] in
                    try? await Task.sleep(nanoseconds: 4_000_000_000)
                    guard let self, self.checkpointStatus == msg else { return }
                    self.checkpointStatus = nil
                }
            }
        }
    }

    nonisolated private static func resolveTokenwhackExecutable() -> String? {
        // Prefer the CLI bundled inside TokenWhack.app so macOS TCC on ~/Documents never blocks execution
        if let resourcePath = Bundle.main.resourcePath {
            let bundled = "\(resourcePath)/tokenwhack_cli/bin/tokenwhack"
            if FileManager.default.isExecutableFile(atPath: bundled) {
                return bundled
            }
        }
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let candidates = [
            "\(home)/.local/bin/tokenwhack",
            "\(home)/Documents/Developer/TokenWhack/bin/tokenwhack",
            "/usr/local/bin/tokenwhack",
            "/opt/homebrew/bin/tokenwhack",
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
        guard let exe = resolveTokenwhackExecutable() else {
            return .failure(NSError(
                domain: "TokenWhack",
                code: 1,
                userInfo: [NSLocalizedDescriptionKey: "Could not find `tokenwhack` CLI in ~/.local/bin or /opt/homebrew/bin."]
            ))
        }

        let (status, stdout, stderr) = runProcess(executable: exe, arguments: arguments)
        guard status == 0 else {
            let msg = stderr.isEmpty ? stdout : stderr
            return .failure(NSError(
                domain: "TokenWhack",
                code: Int(status),
                userInfo: [NSLocalizedDescriptionKey: msg.trimmingCharacters(in: .whitespacesAndNewlines)]
            ))
        }

        guard let data = stdout.data(using: .utf8) else {
            return .failure(NSError(
                domain: "TokenWhack",
                code: 2,
                userInfo: [NSLocalizedDescriptionKey: "Invalid UTF-8 output from tokenwhack."]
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
