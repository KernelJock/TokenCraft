import Foundation

enum TimeWindow: String, CaseIterable, Identifiable {
    case session = "session"
    case today = "today"
    case week = "7d"
    case month = "30d"
    case all = "all"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .session: return "Session"
        case .today: return "Today"
        case .week: return "7d"
        case .month: return "30d"
        case .all: return "All"
        }
    }
}

struct AuditReport: Codable {
    let sessionId: String
    let window: String
    let windowLabel: String
    let sessionCount: Int
    let cacheHitRate: Double
    let inputTokens: Int
    let cacheReadTokens: Int
    let outputTokens: Int
    let billedTokens: Int
    let totalCloudTokens: Int
    let totalTurns: Int
    let offloadRatio: Double
    let combinedSavedTokens: Int
    let combinedSavingsRatio: Double
    let missedLocalOffloads: MissedOffloads?
    let local: LocalTelemetry
    let rtk: RtkTelemetry?
    let timeline: [TimelinePoint]?
    let modelBreakdown: [ModelBreakdownItem]?
    let bloatAlert: BloatAlert?
    let localEscalationWaste: LocalEscalationWaste?
    let repoBreakdown: [RepoUsageItem]?
    let clients: [ClientUsageItem]?
    let estimatedSavingsUsd: Double?
    let estimatedCloudCostUsd: Double?
    let outputSharePct: Double?
    let outputToUncachedRatio: Double?
    let outputBloatTip: String?
    let yieldMetrics: YieldMetricsInfo?

    enum CodingKeys: String, CodingKey {
        case sessionId = "session_id"
        case window
        case windowLabel = "window_label"
        case sessionCount = "session_count"
        case cacheHitRate = "cache_hit_rate"
        case inputTokens = "input_tokens"
        case cacheReadTokens = "cache_read_tokens"
        case outputTokens = "output_tokens"
        case billedTokens = "billed_tokens"
        case totalCloudTokens = "total_cloud_tokens"
        case totalTurns = "total_turns"
        case offloadRatio = "offload_ratio"
        case combinedSavedTokens = "combined_saved_tokens"
        case combinedSavingsRatio = "combined_savings_ratio"
        case missedLocalOffloads = "missed_local_offloads"
        case local
        case rtk
        case timeline
        case modelBreakdown = "model_breakdown"
        case bloatAlert = "bloat_alert"
        case localEscalationWaste = "local_escalation_waste"
        case repoBreakdown = "repo_breakdown"
        case clients
        case estimatedSavingsUsd = "estimated_savings_usd"
        case estimatedCloudCostUsd = "estimated_cloud_cost_usd"
        case outputSharePct = "output_share_pct"
        case outputToUncachedRatio = "output_to_uncached_ratio"
        case outputBloatTip = "output_bloat_tip"
        case yieldMetrics = "yield_metrics"
    }
}

struct YieldMetricsInfo: Codable {
    let commits: Int
    let trackedRepos: Int
    let uncachedTokensPerCommit: Int?
    let outputTokensPerCommit: Int?
    let zeroCommitBurnTokens: Int

    enum CodingKeys: String, CodingKey {
        case commits
        case trackedRepos = "tracked_repos"
        case uncachedTokensPerCommit = "uncached_tokens_per_commit"
        case outputTokensPerCommit = "output_tokens_per_commit"
        case zeroCommitBurnTokens = "zero_commit_burn_tokens"
    }
}

struct LocalEscalationWaste: Codable {
    let count: Int
    let files: [String]?
    let note: String?
}

struct BenchmarkResult: Codable {
    let ok: Bool
    let model: String?
    let numCtx: Int?
    let tokPerSec: Double?
    let coldReloadSec: Double?
    let gpuOffloadPct: Double?
    let vramGb: Double?
    let status: String?
    let error: String?

    enum CodingKeys: String, CodingKey {
        case ok, model, status, error
        case numCtx = "num_ctx"
        case tokPerSec = "tok_per_sec"
        case coldReloadSec = "cold_reload_sec"
        case gpuOffloadPct = "gpu_offload_pct"
        case vramGb = "vram_gb"
    }
}

struct DbMaintResult: Codable {
    let exported: Int?
    let path: String?
    let pruned: Int?
}

struct ClientUsageItem: Codable, Identifiable {
    var id: String { name }
    let name: String
    let tokens: Int
    let kind: String
}

struct BloatAlert: Codable {
    let active: Bool
    let reason: String
    let latestContextTokens: Int
    let avgTurnTokens: Int
    let unscopedReads: Int

    enum CodingKeys: String, CodingKey {
        case active, reason
        case latestContextTokens = "latest_context_tokens"
        case avgTurnTokens = "avg_turn_tokens"
        case unscopedReads = "unscoped_reads"
    }
}

struct RepoUsageItem: Codable, Identifiable {
    var id: String { path }
    let name: String
    let path: String
    let cloudTokens: Int
    let missedLocal: Int
    let hasRules: Bool
    let isCraftAnything: Bool?
    let workspaceLabel: String?

    enum CodingKeys: String, CodingKey {
        case name, path
        case cloudTokens = "cloud_tokens"
        case missedLocal = "missed_local"
        case hasRules = "has_rules"
        case isCraftAnything = "is_craft_anything"
        case workspaceLabel = "workspace_label"
    }
}

struct TimelinePoint: Codable, Identifiable {
    var id: String { label }
    let label: String
    let cloudBilled: Int
    let localTokens: Int

    enum CodingKeys: String, CodingKey {
        case label
        case cloudBilled = "cloud_billed"
        case localTokens = "local_tokens"
    }
}

struct ModelBreakdownItem: Codable, Identifiable {
    var id: String { "\(kind)-\(name)" }
    let name: String
    let tokens: Int
    let kind: String
}

struct MissedOffloads: Codable {
    let repairLoops: Int
    let singleFileEdits: Int
    let localDelegations: Int
    let totalMissed: Int

    enum CodingKeys: String, CodingKey {
        case repairLoops = "repair_loops"
        case singleFileEdits = "single_file_edits"
        case localDelegations = "local_delegations"
        case totalMissed = "total_missed"
    }
}

struct LocalTelemetry: Codable {
    let runs: Int
    let promptTokens: Int
    let evalTokens: Int
    let totalTokens: Int
    let source: String?

    enum CodingKeys: String, CodingKey {
        case runs
        case promptTokens = "prompt_tokens"
        case evalTokens = "eval_tokens"
        case totalTokens = "total_tokens"
        case source
    }
}

struct RtkTelemetry: Codable {
    let installed: Bool
    let totalCommands: Int
    let totalInput: Int
    let totalOutput: Int
    let totalSaved: Int
    let avgSavingsPct: Double

    enum CodingKeys: String, CodingKey {
        case installed
        case totalCommands = "total_commands"
        case totalInput = "total_input"
        case totalOutput = "total_output"
        case totalSaved = "total_saved"
        case avgSavingsPct = "avg_savings_pct"
    }
}

struct DoctorReport: Codable {
    let hardware: HardwareInfo
    let ollama: OllamaInfo
    let agyLocal: AgyLocalInfo
    let hybrid: HybridInfo?
    let routing: RoutingInfo?
    let status: String

    enum CodingKeys: String, CodingKey {
        case hardware
        case ollama
        case agyLocal = "agy_local"
        case hybrid
        case routing
        case status
    }
}

struct RoutingInfo: Codable {
    let active: String
    let activeMaxFiles: Int
    let recommended: String
    let recommendedMaxFiles: Int
    let reason: String
    let model: String?
    let ctx: Int?

    enum CodingKeys: String, CodingKey {
        case active, recommended, reason, model, ctx
        case activeMaxFiles = "active_max_files"
        case recommendedMaxFiles = "recommended_max_files"
    }
}

struct SetRoutingReport: Codable {
    let ok: Bool
    let profile: String
    let maxFiles: Int
    let updatedFiles: [String]

    enum CodingKeys: String, CodingKey {
        case ok, profile
        case maxFiles = "max_files"
        case updatedFiles = "updated_files"
    }
}

struct UpdateToolsPlan: Codable {
    let ok: Bool
    let commands: [String]
    let shellCommand: String
    let refreshedRegistries: [String]

    enum CodingKeys: String, CodingKey {
        case ok, commands
        case shellCommand = "shell_command"
        case refreshedRegistries = "refreshed_registries"
    }
}

struct CheckpointReport: Codable {
    let ok: Bool
    let status: String
    let commit: String?
    let message: String?
    let error: String?
}

struct ModelsRecommendationReport: Codable {
    let recommendations: ModelRecommendationSet
}

struct ModelRecommendationSet: Codable {
    let source: String
    let ramGb: Double
    let updatedAt: String?
    let models: [RecommendedModel]

    enum CodingKeys: String, CodingKey {
        case source, models
        case ramGb = "ram_gb"
        case updatedAt = "updated_at"
    }
}

struct RecommendedModel: Codable, Identifiable {
    var id: String { name }
    let name: String
    let quant: String?
    let quantization: String?
    let ctx: Int?
    let context: Int?
    let estRamGb: Double?
    let estimatedMemoryGb: Double?
    let estTokPerSec: String?
    let notes: String?
    let format: String?
    let pullCommand: String?

    enum CodingKeys: String, CodingKey {
        case name, quant, quantization, ctx, context, notes, format
        case estRamGb = "est_ram_gb"
        case estimatedMemoryGb = "estimated_memory_gb"
        case estTokPerSec = "est_tok_per_sec"
        case pullCommand = "pull_command"
    }

    init(
        name: String,
        quant: String?,
        quantization: String?,
        ctx: Int?,
        context: Int?,
        estRamGb: Double?,
        estimatedMemoryGb: Double?,
        estTokPerSec: String?,
        notes: String?,
        format: String? = nil,
        pullCommand: String? = nil
    ) {
        self.name = name
        self.quant = quant
        self.quantization = quantization
        self.ctx = ctx
        self.context = context
        self.estRamGb = estRamGb
        self.estimatedMemoryGb = estimatedMemoryGb
        self.estTokPerSec = estTokPerSec
        self.notes = notes
        self.format = format
        self.pullCommand = pullCommand
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decode(String.self, forKey: .name)
        quant = try c.decodeIfPresent(String.self, forKey: .quant)
        quantization = try c.decodeIfPresent(String.self, forKey: .quantization)
        ctx = try c.decodeIfPresent(Int.self, forKey: .ctx)
        context = try c.decodeIfPresent(Int.self, forKey: .context)
        estRamGb = try c.decodeIfPresent(Double.self, forKey: .estRamGb)
        estimatedMemoryGb = try c.decodeIfPresent(Double.self, forKey: .estimatedMemoryGb)
        estTokPerSec = try c.decodeIfPresent(String.self, forKey: .estTokPerSec)
        format = try c.decodeIfPresent(String.self, forKey: .format)
        pullCommand = try c.decodeIfPresent(String.self, forKey: .pullCommand)
        if let strNote = try? c.decodeIfPresent(String.self, forKey: .notes) {
            notes = strNote
        } else if let arrNote = try? c.decodeIfPresent([String].self, forKey: .notes) {
            let joined = arrNote.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }.joined(separator: " · ")
            notes = joined.isEmpty ? nil : joined
        } else {
            notes = nil
        }
    }

    var isMlx: Bool {
        if format?.lowercased() == "mlx" { return true }
        if (quant ?? quantization ?? "").lowercased().contains("mlx") { return true }
        return name.lowercased().contains("mlx")
    }

    var resolvedPullCommand: String {
        if let cmd = pullCommand, !cmd.isEmpty { return cmd }
        if isMlx {
            return "python3 -m mlx_lm server --model \(name) --port 8080"
        }
        return "ollama pull \(name)"
    }

    var displaySubtitle: String {
        var parts: [String] = []
        if let q = quant ?? quantization, !q.isEmpty {
            parts.append(q)
        }
        if let c = ctx ?? context, c > 0 {
            parts.append("\(c / 1024)K ctx")
        }
        if let ram = estRamGb ?? estimatedMemoryGb, ram > 0 {
            parts.append(String(format: "~%.1f GB", ram))
        }
        if let tps = estTokPerSec, !tps.isEmpty {
            parts.append(tps)
        }
        if !parts.isEmpty {
            return parts.joined(separator: " · ")
        }
        return notes ?? "Recommended coding model"
    }
}

struct HardwareInfo: Codable {
    let os: String
    let arch: String
    let chip: String
    let ramGb: Double
    let gpuBudgetGb: Double
    let memoryBandwidthGbs: Double?
    let isAppleSilicon: Bool

    enum CodingKeys: String, CodingKey {
        case os, arch, chip
        case ramGb = "ram_gb"
        case gpuBudgetGb = "gpu_budget_gb"
        case memoryBandwidthGbs = "memory_bandwidth_gbs"
        case isAppleSilicon = "is_apple_silicon"
    }
}

struct OllamaInfo: Codable {
    let running: Bool
    let models: [OllamaModel]
    let activeModel: String?
    let activeGpuPercent: Double?
    let activeContext: Int?

    enum CodingKeys: String, CodingKey {
        case running, models
        case activeModel = "active_model"
        case activeGpuPercent = "active_gpu_percent"
        case activeContext = "active_context"
    }
}

struct OllamaModel: Codable, Identifiable {
    var id: String { name }
    let name: String
    let sizeGb: Double
    let quant: String
    let family: String
    let paramSize: String

    enum CodingKeys: String, CodingKey {
        case name
        case sizeGb = "size_gb"
        case quant, family
        case paramSize = "param_size"
    }
}

struct AgyLocalInfo: Codable {
    let exists: Bool
    let executable: Bool
    let inPath: Bool
    let path: String
    let defaultModel: String?
    let defaultCtx: Int?

    enum CodingKeys: String, CodingKey {
        case exists, executable
        case inPath = "in_path"
        case path
        case defaultModel = "default_model"
        case defaultCtx = "default_ctx"
    }
}

struct HybridInfo: Codable {
    let ollamaEnv: [String: String?]?
    let recommendedKeepAlive: KeepAliveRecommendation?
    let rtk: RtkCheck?
    let graphify: GraphifyCheck?
    let opencode: OpenCodeCheck?
    let zed: ZedCheck?
    let telemetryDb: DbCheck?
    let memoryThrashing: MemoryThrashing?
    let startupContextTax: StartupContextTax?
    let swarmConcurrency: SwarmConcurrencyInfo?
    let kvCache: KvCacheInfo?
    let batteryGuard: BatteryGuardInfo?
    let editorDrift: EditorDriftInfo?
    let otelReceiver: OtelStatusInfo?
    let watchdog: WatchdogStatusInfo?
    let runway: RunwayStatusInfo?
    let remoteScopeNote: String?
    let localBackends: [LocalBackend]?
    let autoPreempt: Bool?
    let summary: HybridSummary?

    enum CodingKeys: String, CodingKey {
        case ollamaEnv = "ollama_env"
        case recommendedKeepAlive = "recommended_keep_alive"
        case rtk, graphify, opencode, zed
        case telemetryDb = "telemetry_db"
        case memoryThrashing = "memory_thrashing"
        case startupContextTax = "startup_context_tax"
        case swarmConcurrency = "swarm_concurrency"
        case kvCache = "kv_cache"
        case batteryGuard = "battery_guard"
        case editorDrift = "editor_drift"
        case otelReceiver = "otel_receiver"
        case watchdog
        case runway
        case remoteScopeNote = "remote_scope_note"
        case localBackends = "local_backends"
        case autoPreempt = "auto_preempt"
        case summary
    }
}

struct RunwayProviderInfo: Codable, Identifiable {
    let id: String
    let label: String
    let planMode: String
    let source: String?
    let sourceType: String
    let fiveHourUsedPct: Double
    let fiveHourRemainingPct: Double?
    let resetsInLabel: String
    let weeklyUsedPct: Double
    let weeklyRemainingPct: Double?
    let weeklyCapOverrides5h: Bool?
    let paceLabel: String?
    let alertLevel: String

    enum CodingKeys: String, CodingKey {
        case id, label, source
        case planMode = "plan_mode"
        case sourceType = "source_type"
        case fiveHourUsedPct = "five_hour_used_pct"
        case fiveHourRemainingPct = "five_hour_remaining_pct"
        case resetsInLabel = "resets_in_label"
        case weeklyUsedPct = "weekly_used_pct"
        case weeklyRemainingPct = "weekly_remaining_pct"
        case weeklyCapOverrides5h = "weekly_cap_overrides_5h"
        case paceLabel = "pace_label"
        case alertLevel = "alert_level"
    }
}

struct RunwayRolloverNudge: Codable, Identifiable {
    var id: String { "\(provider):\(sessionId)" }
    let provider: String
    let providerLabel: String
    let sessionId: String
    let message: String

    enum CodingKeys: String, CodingKey {
        case provider
        case providerLabel = "provider_label"
        case sessionId = "session_id"
        case message
    }
}

struct RunwayStatusInfo: Codable {
    let providers: [RunwayProviderInfo]
    let codexbarAvailable: Bool?
    let agyAvailable: Bool?
    let maxUsedPct: Double
    let alertLevel: String
    let shiftToLocalRecommended: Bool
    let focusCap: Int?
    let focusWarning: Bool?
    let focusMessage: String?
    let rolloverNudges: [RunwayRolloverNudge]?

    enum CodingKeys: String, CodingKey {
        case providers
        case codexbarAvailable = "codexbar_available"
        case agyAvailable = "agy_available"
        case maxUsedPct = "max_used_pct"
        case alertLevel = "alert_level"
        case shiftToLocalRecommended = "shift_to_local_recommended"
        case focusCap = "focus_cap"
        case focusWarning = "focus_warning"
        case focusMessage = "focus_message"
        case rolloverNudges = "rollover_nudges"
    }
}

struct OtelStatusInfo: Codable {
    let enabled: Bool
    let listening: Bool
    let host: String
    let port: Int
    let fallbackUsed: Bool?
    let otelEvents24h: Int?
    let fallbackEvents24h: Int?

    enum CodingKeys: String, CodingKey {
        case enabled, listening, host, port
        case fallbackUsed = "fallback_used"
        case otelEvents24h = "otel_events_24h"
        case fallbackEvents24h = "fallback_events_24h"
    }
}

struct WatchdogAlertItem: Codable, Identifiable {
    let id: String
    let kind: String
    let severity: String?
    let sessionId: String?
    let workspace: String?
    let workspacePath: String?
    let uncachedTokens5m: Int?
    let message: String

    enum CodingKeys: String, CodingKey {
        case id, kind, severity, workspace, message
        case sessionId = "session_id"
        case workspacePath = "workspace_path"
        case uncachedTokens5m = "uncached_tokens_5m"
    }
}

struct WatchdogStatusInfo: Codable {
    let enabled: Bool
    let windowMinutes: Int?
    let uncachedThreshold: Int?
    let snoozed: Bool?
    let activeAlerts: [WatchdogAlertItem]?

    enum CodingKeys: String, CodingKey {
        case enabled, snoozed
        case windowMinutes = "window_minutes"
        case uncachedThreshold = "uncached_threshold"
        case activeAlerts = "active_alerts"
    }
}

struct KeepAliveRecommendation: Codable {
    let keepAlive: String
    let reason: String

    enum CodingKeys: String, CodingKey {
        case keepAlive = "keep_alive"
        case reason
    }
}

struct KvCacheEntry: Codable, Identifiable {
    var id: String { path }
    let runtime: String
    let path: String
    let bytes: Int
    let mb: Double
    let fileCount: Int

    enum CodingKeys: String, CodingKey {
        case runtime, path, bytes, mb
        case fileCount = "file_count"
    }
}

struct KvCacheInfo: Codable {
    let entries: [KvCacheEntry]?
    let totalBytes: Int
    let totalMb: Double
    let totalGb: Double
    let fileCount: Int
    let hasCache: Bool
    let privacyNote: String?

    enum CodingKeys: String, CodingKey {
        case entries
        case totalBytes = "total_bytes"
        case totalMb = "total_mb"
        case totalGb = "total_gb"
        case fileCount = "file_count"
        case hasCache = "has_cache"
        case privacyNote = "privacy_note"
    }
}

struct CleanCacheResult: Codable {
    let ok: Bool
    let dryRun: Bool
    let freedBytes: Int
    let freedMb: Double
    let message: String

    enum CodingKeys: String, CodingKey {
        case ok, message
        case dryRun = "dry_run"
        case freedBytes = "freed_bytes"
        case freedMb = "freed_mb"
    }
}

struct BatteryGuardInfo: Codable {
    let supported: Bool
    let onBattery: Bool
    let powerSource: String
    let batteryPct: Int?
    let lowPowerMode: Bool
    let guardTriggered: Bool
    let autoStepDown: Bool
    let effectiveRoutingProfile: String
    let warning: String?

    enum CodingKeys: String, CodingKey {
        case supported, warning
        case onBattery = "on_battery"
        case powerSource = "power_source"
        case batteryPct = "battery_pct"
        case lowPowerMode = "low_power_mode"
        case guardTriggered = "guard_triggered"
        case autoStepDown = "auto_step_down"
        case effectiveRoutingProfile = "effective_routing_profile"
    }
}

struct OpenRouterInfo: Codable {
    let configured: Bool
    let toolSearchEnabled: Bool
    let fanoutToolsDetected: [String]?
    let hostedToolsDetected: [String]?
    let clients: [String]?

    enum CodingKeys: String, CodingKey {
        case configured, clients
        case toolSearchEnabled = "tool_search_enabled"
        case fanoutToolsDetected = "fanout_tools_detected"
        case hostedToolsDetected = "hosted_tools_detected"
    }
}

struct EditorDriftItem: Codable, Identifiable {
    var id: String { target }
    let target: String
    let status: String
    let detail: String
}

struct EditorDriftInfo: Codable {
    let drifted: Bool
    let driftCount: Int
    let items: [EditorDriftItem]?

    enum CodingKeys: String, CodingKey {
        case drifted, items
        case driftCount = "drift_count"
    }
}

struct SwarmConcurrencyInfo: Codable {
    let slotCap: Int
    let maxQueue: Int
    let recommendedNumParallel: Int
    let recommendedMaxQueue: Int
    let activeAgents: Int
    let queuedAgents: Int
    let congested: Bool
    let cloudOverflowEnabled: Bool
    let batchingRecommendation: String?

    enum CodingKeys: String, CodingKey {
        case congested
        case slotCap = "slot_cap"
        case maxQueue = "max_queue"
        case recommendedNumParallel = "recommended_num_parallel"
        case recommendedMaxQueue = "recommended_max_queue"
        case activeAgents = "active_agents"
        case queuedAgents = "queued_agents"
        case cloudOverflowEnabled = "cloud_overflow_enabled"
        case batchingRecommendation = "batching_recommendation"
    }
}

struct McpServerTaxItem: Codable, Identifiable {
    var id: String { "\(editor):\(name)" }
    let name: String
    let editor: String
    let editorLabel: String
    let disabled: Bool
    let loadingMode: String?
    let estimatedTokens: Int
    let heavy: Bool?
    let why: String?

    enum CodingKeys: String, CodingKey {
        case name, editor, disabled, heavy, why
        case editorLabel = "editor_label"
        case loadingMode = "loading_mode"
        case estimatedTokens = "estimated_tokens"
    }
}

struct CacheBreakerItem: Codable, Identifiable {
    var id: String { "\(kind):\(title)" }
    let kind: String
    let title: String
    let detail: String
}

struct StartupContextTax: Codable {
    let mcpServerCount: Int
    let rulesEstimatedTokens: Int
    let totalEstimatedTokens: Int
    let status: String
    let advice: String
    let plainSummary: String?
    let openrouterToolSearchDeferred: Bool?
    let openrouter: OpenRouterInfo?
    let cacheBreakers: [CacheBreakerItem]?
    let servers: [McpServerTaxItem]?

    enum CodingKeys: String, CodingKey {
        case status, advice, servers, openrouter
        case mcpServerCount = "mcp_server_count"
        case rulesEstimatedTokens = "rules_estimated_tokens"
        case totalEstimatedTokens = "total_estimated_tokens"
        case plainSummary = "plain_summary"
        case openrouterToolSearchDeferred = "openrouter_tool_search_deferred"
        case cacheBreakers = "cache_breakers"
    }
}

struct MlxServePlan: Codable {
    let ok: Bool
    let model: String
    let port: Int
    let maxKvSize: Int
    let kvBits: Int
    let command: String

    enum CodingKeys: String, CodingKey {
        case ok, model, port, command
        case maxKvSize = "max_kv_size"
        case kvBits = "kv_bits"
    }
}

struct PreemptResult: Codable {
    let ok: Bool
    let target: String
    let message: String
}

struct LocalBackend: Codable, Identifiable {
    var id: String { name }
    let name: String
    let url: String
    let running: Bool
    let models: [String]
}

struct RtkCheck: Codable {
    let installed: Bool
    let version: String?
    let antigravityHook: Bool?
    let opencodePlugin: Bool?

    enum CodingKeys: String, CodingKey {
        case installed, version
        case antigravityHook = "antigravity_hook"
        case opencodePlugin = "opencode_plugin"
    }
}

struct GraphifyCheck: Codable {
    let installed: Bool
    let mcpInstalled: Bool?
    let antigravityMcp: Bool?
    let zedMcp: Bool?

    enum CodingKeys: String, CodingKey {
        case installed
        case mcpInstalled = "mcp_installed"
        case antigravityMcp = "antigravity_mcp"
        case zedMcp = "zed_mcp"
    }
}

struct OpenCodeCheck: Codable {
    let installed: Bool
    let configExists: Bool?
    let defaultModel: String?
    let telemetryPlugin: Bool?

    enum CodingKeys: String, CodingKey {
        case installed
        case configExists = "config_exists"
        case defaultModel = "default_model"
        case telemetryPlugin = "telemetry_plugin"
    }
}

struct ZedCheck: Codable {
    let configExists: Bool?
    let defaultProvider: String?
    let defaultModel: String?
    let contextWindow: Int?
    let graphifyMcp: Bool?

    enum CodingKeys: String, CodingKey {
        case configExists = "config_exists"
        case defaultProvider = "default_provider"
        case defaultModel = "default_model"
        case contextWindow = "context_window"
        case graphifyMcp = "graphify_mcp"
    }
}

struct DbCheck: Codable {
    let path: String
    let exists: Bool
    let hasEventsTable: Bool
    let eventCount: Int

    enum CodingKeys: String, CodingKey {
        case path, exists
        case hasEventsTable = "has_events_table"
        case eventCount = "event_count"
    }
}

struct MemoryThrashing: Codable {
    let supported: Bool
    let status: String
    let thrashing: Bool
    let pressureLevel: String?
    let swapinPerSec: Int?
    let swapoutPerSec: Int?
    let staticSwapGb: Double?
    let gpuOffloadPct: Double?

    enum CodingKeys: String, CodingKey {
        case supported, status, thrashing
        case pressureLevel = "pressure_level"
        case swapinPerSec = "swapin_per_sec"
        case swapoutPerSec = "swapout_per_sec"
        case staticSwapGb = "static_swap_gb"
        case gpuOffloadPct = "gpu_offload_pct"
    }
}

struct HybridSummary: Codable {
    let status: String
    let issues: [String]
    let warnings: [String]
}

struct InitReport: Codable {
    let targetDir: String
    let dryRun: Bool
    let created: [String]
    let updated: [String]
    let unchanged: [String]
    let skipped: [String]

    enum CodingKeys: String, CodingKey {
        case targetDir = "target_dir"
        case dryRun = "dry_run"
        case created, updated, unchanged, skipped
    }
}

struct SetupInspectReport: Codable {
    let unconfiguredCount: Int
    let targets: [SetupTarget]

    enum CodingKeys: String, CodingKey {
        case unconfiguredCount = "unconfigured_count"
        case targets
    }
}

struct SetupTargetHelp: Codable {
    let whatItDoes: String
    let whyItSaves: String
    let howWired: String
    let docsUrl: String

    enum CodingKeys: String, CodingKey {
        case whatItDoes = "what_it_does"
        case whyItSaves = "why_it_saves"
        case howWired = "how_wired"
        case docsUrl = "docs_url"
    }
}

struct SetupTarget: Codable, Identifiable {
    let id: String
    let title: String
    let description: String
    let configured: Bool
    let recommended: Bool
    let canAutoDeploy: Bool
    let manualHint: String?
    let help: SetupTargetHelp?

    enum CodingKeys: String, CodingKey {
        case id, title, description, configured, recommended, help
        case canAutoDeploy = "can_auto_deploy"
        case manualHint = "manual_hint"
    }
}

struct ApplySetupReport: Codable {
    let dryRun: Bool
    let applied: [SetupResultItem]
    let skipped: [SetupSkippedItem]
    let manualCommands: [String]

    enum CodingKeys: String, CodingKey {
        case dryRun = "dry_run"
        case applied, skipped
        case manualCommands = "manual_commands"
    }
}

struct SetupResultItem: Codable, Identifiable {
    var id: String { target }
    let target: String
    let detail: String
}

struct SetupSkippedItem: Codable, Identifiable {
    var id: String { target }
    let target: String
    let reason: String
}

struct ScanReposReport: Codable {
    let rootsScanned: [String]
    let permissionDenied: [String]?
    let tccWarnings: [String]?
    let totalRepos: Int
    let unconfiguredCount: Int
    let repos: [LocalRepoStatus]

    enum CodingKeys: String, CodingKey {
        case rootsScanned = "roots_scanned"
        case permissionDenied = "permission_denied"
        case tccWarnings = "tcc_warnings"
        case totalRepos = "total_repos"
        case unconfiguredCount = "unconfigured_count"
        case repos
    }
}

struct LocalRepoStatus: Codable, Identifiable {
    var id: String { path }
    let name: String
    let path: String
    let configured: Bool
    let hasGeminiRules: Bool
    let hasIgnores: Bool
    let hasGraphify: Bool
    let graphNodes: Int?
    let graphStale: Bool?
    let isRust: Bool
    let hasRustFixer: Bool
    let isCraftAnything: Bool?

    enum CodingKeys: String, CodingKey {
        case name, path, configured
        case hasGeminiRules = "has_gemini_rules"
        case hasIgnores = "has_ignores"
        case hasGraphify = "has_graphify"
        case graphNodes = "graph_nodes"
        case graphStale = "graph_stale"
        case isRust = "is_rust"
        case hasRustFixer = "has_rust_fixer"
        case isCraftAnything = "is_craft_anything"
    }
}
