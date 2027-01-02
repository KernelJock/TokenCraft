import SwiftUI

enum HUDTab: String, CaseIterable, Identifiable {
    case setup = "Setup"
    case models = "Models"
    case rules = "Rules"
    case metrics = "Metrics"
    case quotas = "Quotas"

    var id: String { rawValue }
}

@main
struct HUDApp: App {
    @StateObject private var service = TokenWhackService()

    init() {
        let args = CommandLine.arguments
        if let idx = args.firstIndex(of: "--render-screenshots"), idx + 1 < args.count {
            let outDir = args[idx + 1]
            MainActor.assumeIsolated {
                ScreenshotRenderer.renderAll(to: outDir)
            }
            Foundation.exit(0)
        }
    }

    private static func resourceURL(_ name: String, ext: String) -> URL? {
        if let url = Bundle.main.url(forResource: name, withExtension: ext) {
            return url
        }
        return Bundle.module.url(forResource: name, withExtension: ext)
    }

    private static func loadMenuBarIcon() -> NSImage? {
        guard let url = resourceURL("MenuBarIcon@2x", ext: "png")
            ?? resourceURL("MenuBarIcon", ext: "png"),
            let img = NSImage(contentsOf: url) else {
            return nil
        }
        img.size = NSSize(width: 18, height: 18)
        img.isTemplate = true
        return img
    }

    var body: some Scene {
        MenuBarExtra {
            HUDPopoverView(service: service)
        } label: {
            HStack(spacing: 4) {
                if let menuIcon = Self.loadMenuBarIcon() {
                    Image(nsImage: menuIcon)
                        .renderingMode(.template)
                } else {
                    Image(systemName: "cpu")
                        .symbolRenderingMode(.monochrome)
                }
                Text({
                    var parts = [service.menuBarLabel]
                    if service.queuedAgentsCount > 0 {
                        parts.append("\(service.queuedAgentsCount) queued")
                    }
                    if service.staleGraphCount > 0 {
                        parts.append("↻\(service.staleGraphCount)")
                    }
                    if let rw = service.runway, rw.maxUsedPct >= 80.0 {
                        parts.append("\(Int(rw.maxUsedPct.rounded()))% quota")
                    }
                    return parts.joined(separator: " · ")
                }())
                    .font(.system(size: 12, weight: .semibold, design: .monospaced))
            }
        }
        .menuBarExtraStyle(.window)
    }
}

struct HUDPopoverView: View {
    @ObservedObject var service: TokenWhackService
    var boundedScroll: Bool = true

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Header
            HStack(spacing: 8) {
                if let url = Bundle.main.url(forResource: "AppIcon", withExtension: "png")
                    ?? Bundle.module.url(forResource: "AppIcon", withExtension: "png"),
                   let appIcon = NSImage(contentsOf: url) {
                    Image(nsImage: appIcon)
                        .resizable()
                        .interpolation(.high)
                        .frame(width: 26, height: 26)
                } else {
                    Image(systemName: "bolt.circle.fill")
                        .font(.title2)
                        .foregroundStyle(.blue)
                }
                VStack(alignment: .leading, spacing: 1) {
                    Text("TokenWhack")
                        .font(.headline)
                    Text("Local-First AI Telemetry & Setup")
                        .font(.system(size: 11.5))
                        .foregroundStyle(.secondary)
                }
                Spacer()

                if let updateVer = service.availableUpdateVersion {
                    Button {
                        service.downloadAndOpenUpdate()
                    } label: {
                        Label(
                            service.isDownloadingUpdate ? "Downloading…" : "v\(updateVer)",
                            systemImage: "arrow.down.circle.fill"
                        )
                        .font(.system(size: 11, weight: .semibold))
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(.green)
                    .controlSize(.mini)
                    .disabled(service.isDownloadingUpdate)
                    .help("Download and open TokenWhack v\(updateVer)")
                }

                Button {
                    service.openSponsorPage()
                } label: {
                    Label("Sponsor", systemImage: "heart.fill")
                        .font(.system(size: 11, weight: .semibold))
                }
                .buttonStyle(.bordered)
                .tint(.pink)
                .controlSize(.mini)
                .help("Support TokenWhack development")

                Button {
                    NSApplication.shared.terminate(nil)
                } label: {
                    Image(systemName: "power")
                        .foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)
                .help("Quit TokenWhack")
            }

            // Fresh-Mac Python3 Guard
            if service.pythonMissing {
                HStack(spacing: 8) {
                    Image(systemName: "wrench.and.screwdriver.fill")
                        .foregroundStyle(.orange)
                    Text("Python 3 is required. Install Apple Command Line Tools to enable TokenWhack.")
                        .font(.system(size: 11.5))
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Install") {
                        service.installCommandLineTools()
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.mini)
                }
                .padding(8)
                .background(Color.orange.opacity(0.10))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // First-Run Onboarding Banner
            if service.showOnboarding {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Label("Welcome to TokenWhack", systemImage: "sparkles")
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundStyle(.blue)
                        Spacer()
                        Text("100% Local · Zero Cloud Telemetry")
                            .font(.system(size: 10, weight: .semibold))
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Color.green.opacity(0.15))
                            .foregroundStyle(.green)
                            .clipShape(Capsule())
                        Button {
                            service.dismissOnboarding()
                        } label: {
                            Image(systemName: "xmark")
                                .font(.system(size: 11))
                                .foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                    }

                    Text("Read-only scan complete — TokenWhack has not modified any files yet. Every change creates an automatic backup (`tokenwhack restore --latest`).")
                        .font(.system(size: 11.5))
                        .foregroundStyle(.secondary)

                    if let doc = service.doctor {
                        let missing = service.setupInspect?.unconfiguredCount ?? 0
                        let taxStatus = doc.hybrid?.startupContextTax?.status ?? "lean"
                        Text("Detected: \(doc.hardware.chip) (\(Int(round(doc.hardware.ramGb))) GB) · Ollama \(doc.ollama.running ? "Running" : "Stopped") · \(missing) missing · Startup Tax: \(taxStatus)")
                            .font(.system(size: 10.5, design: .monospaced))
                            .foregroundStyle(.primary.opacity(0.85))
                            .lineLimit(2)
                    }

                    HStack(spacing: 8) {
                        Button("Review Setup") {
                            service.selectedTab = .setup
                            service.dismissOnboarding()
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.mini)

                        Button("Dismiss") {
                            service.dismissOnboarding()
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                    }
                }
                .padding(9)
                .background(Color.blue.opacity(0.08))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Watchdog Stall / Runaway Loop Alert Pill
            if let alert = service.watchdogAlerts.first {
                let isHigh = (alert.severity == "high")
                VStack(alignment: .leading, spacing: 5) {
                    HStack(spacing: 6) {
                        Image(systemName: isHigh ? "exclamationmark.octagon.fill" : "exclamationmark.triangle.fill")
                            .foregroundStyle(isHigh ? .red : .orange)
                            .font(.caption)
                        Text(alert.message)
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundStyle(.primary)
                            .lineLimit(2)
                        Spacer()
                    }
                    HStack(spacing: 6) {
                        Button("Snooze 15m") {
                            service.snoozeWatchdog(minutes: 15)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)

                        Button("Dismiss") {
                            service.dismissWatchdogAlert(alert.id)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)

                        if let wsPath = alert.workspacePath, !wsPath.isEmpty {
                            Button("Create Checkpoint") {
                                service.selectedRepoPath = wsPath
                                service.createCheckpoint(for: wsPath)
                            }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.mini)
                        }
                        Spacer()
                    }
                }
                .padding(7)
                .background((isHigh ? Color.red : Color.orange).opacity(0.12))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Swarm Concurrency Queue Alert (visible when local agents exceed slot cap)
            if service.queuedAgentsCount > 0 {
                HStack(spacing: 6) {
                    Image(systemName: "square.stack.3d.up.fill")
                        .foregroundStyle(.orange)
                        .font(.caption)
                    Text("\(service.queuedAgentsCount) agent\(service.queuedAgentsCount == 1 ? "" : "s") queued on Metal")
                        .font(.system(size: 11.5, weight: .medium))
                        .lineLimit(1)
                    Spacer()
                    Button("Use oMLX") {
                        service.selectedTab = .models
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                    Button(service.cloudOverflowEnabled ? "Overflow ON" : "Overflow OFF") {
                        service.setCloudOverflow(!service.cloudOverflowEnabled)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                    .help("Opt-in cheap cloud overflow (OFF by default)")
                }
                .padding(7)
                .background(Color.orange.opacity(0.12))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Stale Graphify Alert Strip (visible from any tab)
            if service.staleGraphCount > 0 {
                HStack(spacing: 6) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(.orange)
                        .font(.caption)
                    Text("\(service.staleGraphCount) repo\(service.staleGraphCount == 1 ? " has a" : "s have") stale Graphify map\(service.staleGraphCount == 1 ? "" : "s")")
                        .font(.system(size: 11.5, weight: .medium))
                        .lineLimit(1)
                    Spacer()
                    Button("Rules") {
                        service.selectedTab = .rules
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                    Button(service.isUpdatingStaleGraphs ? "Updating…" : "Update All") {
                        service.rebuildAllStaleGraphs()
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.mini)
                    .disabled(service.isUpdatingStaleGraphs)
                }
                .padding(7)
                .background(Color.orange.opacity(0.12))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Tab Bar
            Picker("Section", selection: $service.selectedTab) {
                ForEach(HUDTab.allCases) { tab in
                    Text(tab.rawValue).tag(tab)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()

            Divider()

            // Active Tab Content
            if boundedScroll {
                ScrollView(.vertical, showsIndicators: true) {
                    activeTabContent
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.bottom, 4)
                }
                .frame(minHeight: 460, idealHeight: 520, maxHeight: 560)
            } else {
                activeTabContent
            }

            Divider()

            // Global Footer: Launch at Login + Quick Onboarding Reset
            HStack {
                Button {
                    service.setLaunchAtLogin(!service.launchAtLogin)
                } label: {
                    HStack(spacing: 4) {
                        Image(systemName: service.launchAtLogin ? "checkmark.square.fill" : "square")
                            .foregroundStyle(service.launchAtLogin ? .blue : .secondary)
                        Text("Launch at Login")
                    }
                }
                .buttonStyle(.plain)
                .font(.system(size: 11.5))
                .foregroundStyle(.secondary)

                Spacer()

                if let status = service.updateStatusText {
                    Text(status)
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                }

                Button(service.isCheckingUpdates ? "Checking…" : "Updates") {
                    service.checkForUpdates(silent: false)
                }
                .buttonStyle(.plain)
                .font(.system(size: 11.5))
                .foregroundStyle(.secondary)

                Button("Docs") {
                    if let docsURL = URL(string: "https://theronsmash.github.io/TokenWhack/docs/") {
                        NSWorkspace.shared.open(docsURL)
                    }
                }
                .buttonStyle(.plain)
                .font(.system(size: 11.5))
                .foregroundStyle(.secondary)

                if !service.showOnboarding {
                    Button("Guide") {
                        service.showOnboarding = true
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 11.5))
                    .foregroundStyle(.blue)
                }
            }
        }
        .padding(14)
        .frame(width: 450)
    }

    @ViewBuilder
    private var activeTabContent: some View {
        switch service.selectedTab {
        case .setup:
            SetupTabView(service: service)
        case .models:
            ModelsTabView(service: service)
        case .rules:
            RulesTabView(service: service)
        case .metrics:
            MetricsTabView(service: service)
        case .quotas:
            QuotasTabView(service: service)
        }
    }
}
