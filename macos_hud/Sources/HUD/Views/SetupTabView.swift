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
                            .font(.system(size: 12, weight: .semibold))
                        if let doc = service.doctor {
                            Text("\(doc.hardware.chip) · Ollama \(doc.ollama.running ? "Running" : "Stopped")")
                                .font(.system(size: 10))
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
                                onToggle: { service.toggleSetupTarget(target.id) },
                                onCopyHint: { hint in
                                    service.copyToClipboard(hint)
                                    service.copiedCommand = hint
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
                                .font(.system(size: 10.5, weight: .semibold))
                                .foregroundStyle(result.dryRun ? .orange : .green)
                            Spacer()
                            Button {
                                service.applySetupReport = nil
                            } label: {
                                Image(systemName: "xmark")
                                    .font(.system(size: 9))
                                    .foregroundStyle(.secondary)
                            }
                            .buttonStyle(.plain)
                        }
                        ForEach(result.applied) { item in
                            Text("✓ \(item.target): \(item.detail)")
                                .font(.system(size: 9.5))
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                        }
                        ForEach(result.skipped) { item in
                            Text("• \(item.target): \(item.reason)")
                                .font(.system(size: 9.5))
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
                        .font(.system(size: 10, design: .monospaced))
                        .foregroundStyle(.green)
                        .lineLimit(1)
                }

                // Recommended Coding Models (llmfit / catalog)
                if let recs = service.modelRecommendations, !recs.models.isEmpty {
                    VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 6) {
                            Text("Recommended Coding Models")
                                .font(.system(size: 10.5, weight: .semibold))
                            Text(recs.source == "llmfit" ? "llmfit" : "Catalog")
                                .font(.system(size: 8, weight: .bold))
                                .padding(.horizontal, 4)
                                .padding(.vertical, 1)
                                .background((recs.source == "llmfit" ? Color.green : Color.blue).opacity(0.15))
                                .foregroundStyle(recs.source == "llmfit" ? .green : .blue)
                                .clipShape(Capsule())
                            Spacer()
                            Button {
                                service.refreshModelRecommendations(refreshRemote: true)
                            } label: {
                                Image(systemName: "arrow.clockwise")
                                    .font(.system(size: 9.5))
                            }
                            .buttonStyle(.plain)
                            .foregroundStyle(.secondary)
                            .disabled(service.isLoadingModels)
                            .help("Refresh model recommendations")
                        }

                        ForEach(Array(recs.models.prefix(2))) { model in
                            let pullCmd = "ollama pull \(model.name)"
                            HStack(spacing: 6) {
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(model.name)
                                        .font(.system(size: 10, weight: .semibold, design: .monospaced))
                                        .lineLimit(1)
                                    Text(model.displaySubtitle)
                                        .font(.system(size: 9))
                                        .foregroundStyle(.secondary)
                                        .lineLimit(1)
                                }
                                Spacer()
                                Button("Pull") {
                                    service.runInTerminal(pullCmd)
                                }
                                .buttonStyle(.borderedProminent)
                                .controlSize(.mini)

                                Button("Copy") {
                                    service.copyToClipboard(pullCmd)
                                    service.copiedCommand = pullCmd
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                            }
                            .padding(.horizontal, 7)
                            .padding(.vertical, 5)
                            .background(Color.primary.opacity(0.04))
                            .clipShape(RoundedRectangle(cornerRadius: 6))
                        }
                    }
                    .padding(7)
                    .background(Color.primary.opacity(0.03))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // Telemetry DB Maintenance
                HStack(spacing: 8) {
                    Text("Telemetry DB")
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundStyle(.secondary)
                    Spacer()
                    if let status = service.dbMaintStatus {
                        Text(status)
                            .font(.system(size: 9.5))
                            .foregroundStyle(.green)
                    }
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
    let onToggle: () -> Void
    let onCopyHint: (String) -> Void
    let onRunHint: (String) -> Void

    var body: some View {
        HStack(spacing: 8) {
            if target.configured {
                // Already configured: show green check instead of confusing empty checkbox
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
                        .font(.system(size: 11, weight: .semibold))
                    Text(target.configured ? "OK" : "MISSING")
                        .font(.system(size: 8, weight: .bold))
                        .padding(.horizontal, 4)
                        .padding(.vertical, 1)
                        .background((target.configured ? Color.green : Color.orange).opacity(0.15))
                        .foregroundStyle(target.configured ? .green : .orange)
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                }
                Text(target.description)
                    .font(.system(size: 9.5))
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
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
        .background(Color.primary.opacity(0.04))
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}
