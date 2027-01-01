import SwiftUI

struct SetupTabView: View {
    @ObservedObject var service: TokenCraftService

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let inspect = service.setupInspect {
                let unconfigured = inspect.unconfiguredCount
                HStack(spacing: 8) {
                    Image(systemName: unconfigured == 0 ? "checkmark.shield.fill" : "exclamationmark.triangle.fill")
                        .foregroundStyle(unconfigured == 0 ? .green : .orange)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(unconfigured == 0
                             ? "All integrations configured"
                             : "\(unconfigured) item\(unconfigured == 1 ? "" : "s") not configured")
                            .font(.system(size: 13, weight: .semibold))
                        if let doc = service.doctor {
                            Text("\(doc.hardware.chip) · Ollama \(doc.ollama.running ? "Running" : "Stopped")")
                                .font(.system(size: 11.5))
                                .foregroundStyle(.secondary)
                        }
                    }
                    Spacer()

                    if let doc = service.doctor, !doc.ollama.running {
                        Button("Start Ollama") {
                            service.startOllamaDaemon()
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.mini)
                    }

                    Button {
                        service.refreshSetupInspect()
                        service.refreshDoctor()
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                .padding(8)
                .background((unconfigured == 0 ? Color.green : Color.orange).opacity(0.08))
                .clipShape(RoundedRectangle(cornerRadius: 8))

                // Selectable Targets List (always keeps comfortable height)
                ScrollView {
                    VStack(alignment: .leading, spacing: 5) {
                        ForEach(inspect.targets) { target in
                            SetupTargetRow(
                                target: target,
                                isSelected: service.selectedSetupTargets.contains(target.id),
                                isHelpExpanded: service.expandedSetupHelpId == target.id,
                                onToggle: { service.toggleSetupTarget(target.id) },
                                onToggleHelp: {
                                    service.expandedSetupHelpId = (service.expandedSetupHelpId == target.id) ? nil : target.id
                                },
                                onCopyHint: { hint in
                                    service.notifyCopied(hint)
                                },
                                onRunHint: { hint in
                                    service.runInTerminal(hint)
                                }
                            )
                        }
                    }
                }
                .frame(minHeight: 210, maxHeight: 240)

                // Deploy Actions
                HStack(spacing: 8) {
                    Button("Select Missing") {
                        service.selectAllUnconfiguredTargets()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)

                    Button("Preview") {
                        service.applySelectedSetup(dryRun: true)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(service.selectedSetupTargets.isEmpty || service.isApplyingSetup)

                    Button {
                        service.applySelectedSetup(dryRun: false)
                    } label: {
                        Label(service.isApplyingSetup ? "Deploying…" : "Deploy Selected", systemImage: "arrow.down.circle.fill")
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                    .disabled(service.selectedSetupTargets.isEmpty || service.isApplyingSetup)
                }

                if let result = service.applySetupReport {
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(result.dryRun ? "Dry-Run Preview:" : "Deployment Result:")
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundStyle(result.dryRun ? .orange : .green)
                            Spacer()
                            Button {
                                service.applySetupReport = nil
                            } label: {
                                Image(systemName: "xmark")
                                    .font(.system(size: 11))
                                    .foregroundStyle(.secondary)
                            }
                            .buttonStyle(.plain)
                        }
                        ForEach(result.applied) { item in
                            Text("✓ \(item.target): \(item.detail)")
                                .font(.system(size: 11))
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                        }
                        ForEach(result.skipped) { item in
                            Text("• \(item.target): \(item.reason)")
                                .font(.system(size: 11))
                                .foregroundStyle(.orange)
                        }
                    }
                    .padding(7)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color.primary.opacity(0.04))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                if let copied = service.copiedCommand {
                    Text("Copied command: \(copied)")
                        .font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(.green)
                        .lineLimit(1)
                }

                // Telemetry DB Maintenance
                HStack(spacing: 8) {
                    Text("Telemetry DB")
                        .font(.system(size: 11.5, weight: .semibold))
                        .foregroundStyle(.secondary)
                    Spacer()
                    if let status = service.dbMaintStatus {
                        Text(status)
                            .font(.system(size: 11))
                            .foregroundStyle(.green)
                    }
                    Button("Update Stack") {
                        service.updateStackInTerminal()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                    .help("Upgrade installed brew/uv tools and refresh registries")

                    Button("Export CSV") {
                        service.exportTelemetryCsv()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)

                    Button("Prune >90d") {
                        service.pruneOldDbEvents()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                }
                .padding(.top, 2)
            } else {
                HStack {
                    ProgressView().scaleEffect(0.7)
                    Text("Checking environment & editor plugins...")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, minHeight: 140)
            }
        }
    }
}

private struct SetupTargetRow: View {
    let target: SetupTarget
    let isSelected: Bool
    let isHelpExpanded: Bool
    let onToggle: () -> Void
    let onToggleHelp: () -> Void
    let onCopyHint: (String) -> Void
    let onRunHint: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 8) {
                if target.configured {
                    Button(action: onToggle) {
                        Image(systemName: isSelected ? "checkmark.square.fill" : "checkmark.circle.fill")
                            .foregroundStyle(isSelected ? .blue : .green)
                            .font(.system(size: 14))
                    }
                    .buttonStyle(.plain)
                    .help("Configured (click to select for re-apply)")
                } else {
                    Button(action: onToggle) {
                        Image(systemName: isSelected ? "checkmark.square.fill" : "square")
                            .foregroundStyle(isSelected ? .blue : .orange)
                            .font(.system(size: 14))
                    }
                    .buttonStyle(.plain)
                    .disabled(!target.canAutoDeploy)
                }

                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 5) {
                        Text(target.title)
                            .font(.system(size: 12.5, weight: .semibold))
                            .lineLimit(1)
                        Text(target.configured ? "OK" : "MISSING")
                            .font(.system(size: 10, weight: .bold))
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1)
                            .background((target.configured ? Color.green : Color.orange).opacity(0.15))
                            .foregroundStyle(target.configured ? .green : .orange)
                            .clipShape(RoundedRectangle(cornerRadius: 3))
                        if target.help != nil {
                            Button(action: onToggleHelp) {
                                Image(systemName: isHelpExpanded ? "info.circle.fill" : "info.circle")
                                    .font(.system(size: 11.5))
                                    .foregroundStyle(isHelpExpanded ? .blue : .secondary)
                            }
                            .buttonStyle(.plain)
                            .help("Why TokenCraft configures this")
                        }
                    }
                    Text(target.description)
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }

                Spacer()

                if let hint = target.manualHint {
                    HStack(spacing: 4) {
                        Button("Install") {
                            onRunHint(hint)
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.mini)

                        Button("Copy") {
                            onCopyHint(hint)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                    }
                }
            }

            if isHelpExpanded, let help = target.help {
                VStack(alignment: .leading, spacing: 4) {
                    Text(help.whatItDoes)
                        .font(.system(size: 11))
                    Text("Why it saves: \(help.whyItSaves)")
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                    Text("Wired via: \(help.howWired)")
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                    if let url = URL(string: help.docsUrl) {
                        Button("Read Full Docs →") {
                            NSWorkspace.shared.open(url)
                        }
                        .buttonStyle(.link)
                        .font(.system(size: 11, weight: .medium))
                    }
                }
                .padding(7)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.blue.opacity(0.08))
                .clipShape(RoundedRectangle(cornerRadius: 6))
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
        .background(Color.primary.opacity(0.04))
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}
