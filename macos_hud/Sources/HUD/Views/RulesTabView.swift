import SwiftUI

struct RulesTabView: View {
    @ObservedObject var service: TokenWhackService

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            // Routing Aggressiveness Selector
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 6) {
                    Text("Routing Aggressiveness")
                        .font(.system(size: 13, weight: .semibold))
                    if let rec = service.doctor?.routing?.recommended {
                        Button {
                            service.setRoutingProfile(rec)
                        } label: {
                            Text("Rec: \(rec.capitalized)")
                                .font(.system(size: 10, weight: .bold))
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(Color.blue.opacity(0.15))
                                .foregroundStyle(.blue)
                                .clipShape(Capsule())
                        }
                        .buttonStyle(.plain)
                        .help("Apply recommended routing profile")
                    }
                    Spacer()
                }

                Picker("Routing", selection: Binding(
                    get: { service.routingProfile },
                    set: { newValue in
                        if newValue != service.routingProfile {
                            service.setRoutingProfile(newValue)
                        }
                    }
                )) {
                    Text("Conservative (≤2)").tag("conservative")
                    Text("Balanced (≤3)").tag("balanced")
                    Text("Aggressive (≤6)").tag("aggressive")
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .disabled(service.isSettingRouting)

                if let reason = service.doctor?.routing?.reason {
                    Text(reason)
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            .padding(8)
            .background(Color.primary.opacity(0.04))
            .clipShape(RoundedRectangle(cornerRadius: 8))

            // Local GitHub Repos Scanner Header
            HStack {
                VStack(alignment: .leading, spacing: 1) {
                    Text("Local Git Repositories")
                        .font(.system(size: 13, weight: .semibold))
                    if let scan = service.repoScan {
                        Text("\(scan.totalRepos) repos found · \(scan.unconfiguredCount) \(scan.unconfiguredCount == 1 ? "needs" : "need") routing rules")
                            .font(.system(size: 11.5))
                            .foregroundStyle(scan.unconfiguredCount > 0 ? .orange : .green)
                    }
                }
                Spacer()
                Button("Scan Folder…") {
                    service.chooseScanRootFolder()
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Button {
                    service.refreshRepoScan()
                } label: {
                    Image(systemName: "arrow.clockwise")
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }

            if let denied = service.repoScan?.permissionDenied, !denied.isEmpty {
                HStack(spacing: 6) {
                    Image(systemName: "lock.shield")
                        .foregroundStyle(.orange)
                    Text("macOS blocked access to Documents. Click 'Scan Folder…' or allow in Privacy & Security.")
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                }
                .padding(7)
                .background(Color.orange.opacity(0.08))
                .clipShape(RoundedRectangle(cornerRadius: 7))
            }

            if let tcc = service.repoScan?.tccWarnings, !tcc.isEmpty {
                HStack(spacing: 6) {
                    Image(systemName: "folder.badge.questionmark")
                        .foregroundStyle(.orange)
                    Text(tcc[0])
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                }
                .padding(7)
                .background(Color.orange.opacity(0.07))
                .clipShape(RoundedRectangle(cornerRadius: 7))
            }

            if let scan = service.repoScan, !scan.repos.isEmpty {
                ScrollView {
                    VStack(alignment: .leading, spacing: 5) {
                        ForEach(scan.repos) { repo in
                            HStack(spacing: 8) {
                                Image(systemName: repo.configured ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                                    .foregroundStyle(repo.configured ? .green : .orange)
                                    .font(.system(size: 12))

                                VStack(alignment: .leading, spacing: 1) {
                                    HStack(spacing: 4) {
                                        Text(repo.name)
                                            .font(.system(size: 12.5, weight: .semibold))
                                        if repo.isRust {
                                            Text("Rust")
                                                .font(.system(size: 10, weight: .bold))
                                                .padding(.horizontal, 5)
                                                .background(Color.orange.opacity(0.15))
                                                .foregroundStyle(.orange)
                                                .clipShape(RoundedRectangle(cornerRadius: 3))
                                        }
                                        if repo.hasGraphify {
                                            Text(repo.graphNodes.map { "Graph (\($0))" } ?? "Graph")
                                                .font(.system(size: 10, weight: .bold))
                                                .padding(.horizontal, 5)
                                                .background(Color.blue.opacity(0.15))
                                                .foregroundStyle(.blue)
                                                .clipShape(RoundedRectangle(cornerRadius: 3))
                                            if repo.graphStale == true {
                                                Text("Stale")
                                                    .font(.system(size: 10, weight: .bold))
                                                    .padding(.horizontal, 5)
                                                    .background(Color.orange.opacity(0.18))
                                                    .foregroundStyle(.orange)
                                                    .clipShape(RoundedRectangle(cornerRadius: 3))
                                            }
                                        }
                                    }
                                    Text(repo.configured ? "Routing rules & ignores active" : "Missing GEMINI.md / ignore rules")
                                        .font(.system(size: 11.5))
                                        .foregroundStyle(.secondary)
                                }

                                Spacer()

                                if !repo.hasGraphify || repo.graphStale == true {
                                    Button(repo.hasGraphify ? "Update" : "Graph") {
                                        service.buildGraphForRepo(repo.path)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.mini)
                                }

                                Button(repo.configured ? "Select" : "Setup") {
                                    service.selectedRepoPath = repo.path
                                    service.runInit(dryRun: repo.configured)
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 5)
                            .background(Color.primary.opacity(0.04))
                            .clipShape(RoundedRectangle(cornerRadius: 7))
                        }
                    }
                }
                .frame(minHeight: 140, maxHeight: 165)
            }

            Divider()

            // Manual folder picker / selected repo actions
            HStack(spacing: 6) {
                TextField("Or choose any project folder...", text: $service.selectedRepoPath)
                    .textFieldStyle(.roundedBorder)
                    .font(.system(size: 11.5, design: .monospaced))

                Button("Browse…") {
                    service.chooseFolder()
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }

            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 14) {
                    Button {
                        service.skipGraphify.toggle()
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: service.skipGraphify ? "checkmark.square.fill" : "square")
                                .foregroundStyle(service.skipGraphify ? .blue : .secondary)
                            Text("Skip Graphify")
                        }
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 11.5))

                    Button {
                        service.forceRustFixer.toggle()
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: service.forceRustFixer ? "checkmark.square.fill" : "square")
                                .foregroundStyle(service.forceRustFixer ? .blue : .secondary)
                            Text("Force rust-fixer")
                        }
                    }
                    .buttonStyle(.plain)
                    .font(.system(size: 11.5))

                    Spacer()
                }

                HStack(spacing: 8) {
                    Spacer()
                    Button(service.isCreatingCheckpoint ? "Saving…" : "Checkpoint") {
                        service.createCheckpoint(for: service.selectedRepoPath)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(service.selectedRepoPath.isEmpty || !service.selectedRepoIsGit || service.isCreatingCheckpoint)
                    .help("Commit uncommitted changes locally before a big AI prompt")

                    Button("Preview") {
                        service.runInit(dryRun: true)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(service.selectedRepoPath.isEmpty || service.isRunningInit)

                    Button(service.isRunningInit ? "Applying…" : "Apply") {
                        service.runInit(dryRun: false)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                    .disabled(service.selectedRepoPath.isEmpty || service.isRunningInit)
                }
            }

            if !service.selectedRepoPath.isEmpty && !service.selectedRepoIsGit {
                HStack(spacing: 6) {
                    Image(systemName: "folder.badge.questionmark")
                        .foregroundStyle(.orange)
                    Text("Not a Git repo yet — initialize locally to enable Checkpoints & Graphify hooks.")
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Initialize Git") {
                        service.initializeGitRepo(for: service.selectedRepoPath)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.mini)
                }
                .padding(7)
                .background(Color.orange.opacity(0.08))
                .clipShape(RoundedRectangle(cornerRadius: 7))
            }

            if let cp = service.checkpointStatus {
                Text(cp)
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(.blue)
            }

            Text("Non-destructive: appends only missing rules & ignores — never overwrites existing files.")
                .font(.system(size: 11))
                .foregroundStyle(.secondary)

            if let err = service.initError {
                Text(err)
                    .font(.system(size: 11.5))
                    .foregroundStyle(.red)
            }

            if let report = service.initReport {
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(report.dryRun ? "Dry-Run Preview" : "Rules Applied")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(report.dryRun ? .orange : .green)
                        Spacer()
                        Text("\(report.created.count) new · \(report.updated.count) updated · \(report.unchanged.count) ok")
                            .font(.system(size: 11))
                            .foregroundStyle(.secondary)
                        Button {
                            service.initReport = nil
                        } label: {
                            Image(systemName: "xmark")
                                .font(.system(size: 10.5))
                                .foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                    }
                    ForEach(report.created, id: \.self) { path in
                        FileStatusLine(badge: "NEW", color: .green, path: path)
                    }
                    ForEach(report.updated, id: \.self) { path in
                        FileStatusLine(badge: "UPD", color: .blue, path: path)
                    }
                    ForEach(report.unchanged, id: \.self) { path in
                        FileStatusLine(badge: "OK", color: .secondary, path: path)
                    }
                }
                .padding(7)
                .background(Color.primary.opacity(0.04))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
    }
}

private struct FileStatusLine: View {
    let badge: String
    let color: Color
    let path: String

    var body: some View {
        HStack(spacing: 6) {
            Text(badge)
                .font(.system(size: 10, weight: .bold, design: .monospaced))
                .padding(.horizontal, 5)
                .padding(.vertical, 1)
                .background(color.opacity(0.15))
                .foregroundStyle(color)
                .clipShape(RoundedRectangle(cornerRadius: 3))

            Text((path as NSString).lastPathComponent)
                .font(.system(size: 11.5, design: .monospaced))
                .lineLimit(1)
                .truncationMode(.middle)
        }
    }
}
