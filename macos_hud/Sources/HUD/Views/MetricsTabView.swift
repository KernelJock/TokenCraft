import Charts
import SwiftUI

struct MetricsTabView: View {
    @ObservedObject var service: TokenWhackService

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Timeframe picker + Est. Savings badge
            HStack(spacing: 6) {
                Picker("Window", selection: $service.window) {
                    ForEach(TimeWindow.allCases) { w in
                        Text(w.label).tag(w)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()

                if let savedUsd = service.audit?.estimatedSavingsUsd, savedUsd > 0 {
                    Text(String(format: "~$%.2f saved", savedUsd))
                        .font(.system(size: 11, weight: .bold, design: .monospaced))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(Color.green.opacity(0.15))
                        .foregroundStyle(.green)
                        .clipShape(Capsule())
                }
            }

            if let audit = service.audit {
                // 3 Circular Gauges
                HStack(spacing: 8) {
                    GaugeRingView(
                        title: "Cache Hit",
                        subtitle: "\(formatCompact(audit.cacheReadTokens)) reused",
                        percent: audit.cacheHitRate,
                        color: .green,
                        badgeText: "Cached",
                        helpText: "Uncached input costs ~8x cached reads. Target >85% Cache Hit. Drops below 60% usually mean an eager MCP server or dynamic rule timestamp is breaking prompt caching.",
                        onToggleHelp: {
                            service.expandedGaugeHelpTitle = (service.expandedGaugeHelpTitle == "Cache Hit") ? nil : "Cache Hit"
                        }
                    )

                    GaugeRingView(
                        title: "Local Offload",
                        subtitle: "\(audit.local.runs) runs · \(formatCompact(audit.local.totalTokens))",
                        percent: audit.offloadRatio,
                        color: .blue,
                        badgeText: "Local",
                        helpText: "Share of tokens handled on your Mac's Metal GPU at $0 API cost. Raise it via the Models tab and Rules routing tier.",
                        onToggleHelp: {
                            service.expandedGaugeHelpTitle = (service.expandedGaugeHelpTitle == "Local Offload") ? nil : "Local Offload"
                        }
                    )

                    GaugeRingView(
                        title: "Local + RTK",
                        subtitle: "\(formatCompact(audit.combinedSavedTokens)) saved",
                        percent: audit.combinedSavingsRatio,
                        color: .purple,
                        badgeText: "Saved",
                        helpText: "Combined tokens saved by trimming noisy terminal output (RTK) and running scoped coding edits locally.",
                        onToggleHelp: {
                            service.expandedGaugeHelpTitle = (service.expandedGaugeHelpTitle == "Local + RTK") ? nil : "Local + RTK"
                        }
                    )
                }

                if let helpTitle = service.expandedGaugeHelpTitle {
                    let explanation: String = {
                        switch helpTitle {
                        case "Cache Hit":
                            return "Uncached input costs ~8x cached reads. Target >85% Cache Hit. Drops below 60% usually mean an eager MCP server or dynamic rule timestamp is breaking prompt caching."
                        case "Local Offload":
                            return "Share of tokens handled on your Mac's Metal GPU at $0 API cost. Raise it via the Models tab and Rules routing tier."
                        default:
                            return "Combined tokens saved by trimming noisy terminal output (RTK) and running scoped coding edits locally."
                        }
                    }()
                    HStack(alignment: .top, spacing: 6) {
                        Image(systemName: "info.circle.fill")
                            .foregroundStyle(.blue)
                            .font(.caption)
                        Text("\(helpTitle): \(explanation)")
                            .font(.system(size: 11))
                            .foregroundStyle(.secondary)
                        Spacer()
                        Button {
                            service.expandedGaugeHelpTitle = nil
                        } label: {
                            Image(systemName: "xmark")
                                .font(.system(size: 10))
                                .foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                    }
                    .padding(7)
                    .background(Color.blue.opacity(0.08))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // Vorssaint-style Token Usage Trend Chart (Swift Charts)
                if let timeline = audit.timeline, !timeline.isEmpty {
                    VStack(alignment: .leading, spacing: 5) {
                        HStack {
                            Text("Token Usage Trend")
                                .font(.system(size: 12, weight: .semibold))
                            Spacer()
                            HStack(spacing: 8) {
                                Label("Cloud", systemImage: "circle.fill")
                                    .font(.system(size: 10.5))
                                    .foregroundStyle(.purple)
                                Label("Local GPU", systemImage: "circle.fill")
                                    .font(.system(size: 10.5))
                                    .foregroundStyle(.blue)
                            }
                        }

                        Chart(timeline) { point in
                            BarMark(
                                x: .value("Time", point.label),
                                y: .value("Cloud", point.cloudBilled)
                            )
                            .foregroundStyle(Color.purple.opacity(0.75))

                            BarMark(
                                x: .value("Time", point.label),
                                y: .value("Local", point.localTokens)
                            )
                            .foregroundStyle(Color.blue)
                        }
                        .chartYAxis {
                            AxisMarks(position: .leading, values: .automatic(desiredCount: 3)) { value in
                                AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [2]))
                                AxisValueLabel {
                                    if let intVal = value.as(Int.self) {
                                        Text(formatCompact(intVal))
                                            .font(.system(size: 10, design: .monospaced))
                                    }
                                }
                            }
                        }
                        .chartXAxis {
                            AxisMarks(values: .automatic(desiredCount: 5)) { value in
                                AxisValueLabel {
                                    if let strVal = value.as(String.self) {
                                        Text(strVal)
                                            .font(.system(size: 10, design: .monospaced))
                                    }
                                }
                            }
                        }
                        .frame(height: 82)
                    }
                    .padding(8)
                    .background(Color.primary.opacity(0.04))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // Model Breakdown Bar (Proportional Segmented Bar + 2-Column Legend)
                if let breakdown = audit.modelBreakdown, !breakdown.isEmpty {
                    let topItems = Array(breakdown.prefix(4))
                    let totalTok = max(topItems.reduce(0) { $0 + $1.tokens }, 1)
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Compute Breakdown")
                            .font(.system(size: 12, weight: .semibold))

                        GeometryReader { geo in
                            HStack(spacing: 1.5) {
                                ForEach(topItems) { item in
                                    let w = max(geo.size.width * (Double(item.tokens) / Double(totalTok)) - 1.5, 4)
                                    Rectangle()
                                        .fill(colorForKind(item.kind, index: topItems.firstIndex(where: { $0.id == item.id }) ?? 0))
                                        .frame(width: w)
                                }
                            }
                        }
                        .frame(height: 8)
                        .clipShape(Capsule())

                        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], alignment: .leading, spacing: 4) {
                            ForEach(Array(topItems.enumerated()), id: \.element.id) { idx, item in
                                HStack(spacing: 4) {
                                    Circle()
                                        .fill(colorForKind(item.kind, index: idx))
                                        .frame(width: 6, height: 6)
                                    Text(shortModelName(item.name))
                                        .font(.system(size: 11))
                                        .foregroundStyle(.secondary)
                                        .lineLimit(1)
                                    Spacer()
                                    Text(formatCompact(item.tokens))
                                        .font(.system(size: 10.5, design: .monospaced))
                                        .foregroundStyle(.primary)
                                }
                            }
                        }
                    }
                    .padding(8)
                    .background(Color.primary.opacity(0.04))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // Active Clients Strip
                if let clients = audit.clients, !clients.isEmpty {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 6) {
                            ForEach(clients) { client in
                                HStack(spacing: 4) {
                                    Circle()
                                        .fill(colorForKind(client.kind))
                                        .frame(width: 6, height: 6)
                                    Text(client.name)
                                        .font(.system(size: 11, weight: .semibold))
                                    Text(formatCompact(client.tokens))
                                        .font(.system(size: 11, design: .monospaced))
                                        .foregroundStyle(.secondary)
                                }
                                .padding(.horizontal, 7)
                                .padding(.vertical, 4)
                                .background(Color.primary.opacity(0.05))
                                .clipShape(Capsule())
                            }
                        }
                    }
                }

                // Token Breakdown Grid
                HStack(spacing: 8) {
                    CompactStatPill(
                        label: "Cloud Billed",
                        value: formatCompact(audit.billedTokens),
                        accent: .primary
                    )
                    CompactStatPill(
                        label: "Local GPU",
                        value: formatCompact(audit.local.totalTokens),
                        accent: .blue
                    )
                    CompactStatPill(
                        label: "RTK Saved",
                        value: formatCompact(audit.rtk?.totalSaved ?? 0),
                        accent: .teal
                    )
                }

                // 1. Context Bloat & /compact Nudge
                if let bloat = audit.bloatAlert, bloat.active {
                    HStack(spacing: 6) {
                        Image(systemName: "exclamationmark.bubble.fill")
                            .foregroundStyle(.red)
                            .font(.caption)
                        Text(bloat.reason)
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundStyle(.primary)
                        Spacer()
                        Button("Copy /compact") {
                            service.copyToClipboard("/compact")
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                    }
                    .padding(7)
                    .background(Color.red.opacity(0.10))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // OpenRouter Sticky Routing Tip on Low Cache Hit
                let hasOpenRouter = (service.doctor?.hybrid?.startupContextTax?.openrouter?.configured == true)
                    || (audit.modelBreakdown?.contains(where: { $0.name.lowercased().contains("openrouter") }) == true)
                if hasOpenRouter && audit.cacheHitRate < 75.0 {
                    HStack(spacing: 6) {
                        Image(systemName: "arrow.triangle.2.circlepath")
                            .foregroundStyle(.orange)
                            .font(.caption)
                        Text("Low cache hit on OpenRouter — verify session_id / prompt_cache_key sticky routing to avoid 1.25x cache-write & ~8x miss costs.")
                            .font(.system(size: 11))
                            .foregroundStyle(.secondary)
                        Spacer()
                    }
                    .padding(7)
                    .background(Color.orange.opacity(0.08))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // 3 & 5. Top Workspaces & Actionable Missed Offloads
                if let repos = audit.repoBreakdown, !repos.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Top Workspaces")
                                .font(.system(size: 12, weight: .semibold))
                            Spacer()
                            Text("Cloud · Missed Local")
                                .font(.system(size: 10.5))
                                .foregroundStyle(.secondary)
                        }
                        ForEach(repos.prefix(3)) { repo in
                            HStack(spacing: 6) {
                                Image(systemName: repo.hasRules ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                                    .foregroundStyle(repo.hasRules ? .green : .orange)
                                    .font(.system(size: 11.5))
                                Text(repo.name)
                                    .font(.system(size: 11.5, weight: .medium))
                                    .lineLimit(1)
                                Spacer()
                                Text(formatCompact(repo.cloudTokens))
                                    .font(.system(size: 11, design: .monospaced))
                                    .foregroundStyle(.secondary)
                                if repo.missedLocal > 0 {
                                    Text("\(repo.missedLocal) missed")
                                        .font(.system(size: 10, weight: .semibold))
                                        .padding(.horizontal, 5)
                                        .padding(.vertical, 1)
                                        .background(Color.orange.opacity(0.15))
                                        .foregroundStyle(.orange)
                                        .clipShape(RoundedRectangle(cornerRadius: 3))
                                }
                                if !repo.hasRules {
                                    Button("Setup") {
                                        service.selectedRepoPath = repo.path
                                        service.selectedTab = .rules
                                        service.runInit(dryRun: true)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.mini)
                                }
                            }
                        }
                    }
                    .padding(8)
                    .background(Color.primary.opacity(0.04))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // Missed local offloads notice if any
                if let missed = audit.missedLocalOffloads, missed.totalMissed > 0 {
                    HStack(spacing: 6) {
                        Image(systemName: "arrow.triangle.branch")
                            .foregroundStyle(.orange)
                            .font(.caption)
                        Text("\(missed.totalMissed) turns could have run locally (\(missed.singleFileEdits) single-file, \(missed.repairLoops) repair loops)")
                            .font(.system(size: 11))
                            .foregroundStyle(.secondary)
                        Spacer()
                        Button("Copy agy-local") {
                            let target = audit.repoBreakdown?.first?.path ?? "."
                            service.copyToClipboard("~/.local/bin/agy-local --dir \"\(target)\" \"<scoped_task>\"")
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                    }
                    .padding(7)
                    .background(Color.orange.opacity(0.08))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                // Local Escalation Waste Warning (when cloud overwrites a recent local edit)
                if let waste = audit.localEscalationWaste, waste.count > 0 {
                    HStack(spacing: 6) {
                        Image(systemName: "arrow.uturn.backward.circle.fill")
                            .foregroundStyle(.orange)
                            .font(.caption)
                        Text("Local Escalation Waste: \(waste.count) file\(waste.count == 1 ? "" : "s") edited locally \(waste.count == 1 ? "was" : "were") overwritten by cloud within 5 turns — consider Conservative routing.")
                            .font(.system(size: 11))
                            .foregroundStyle(.primary)
                        Spacer()
                    }
                    .padding(7)
                    .background(Color.orange.opacity(0.10))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }
            } else if let err = service.cliError {
                Text(err)
                    .font(.caption)
                    .foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
                    .padding(8)
            } else {
                HStack {
                    ProgressView().scaleEffect(0.7)
                    Text("Loading telemetry...")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, minHeight: 90)
            }

            // Startup Context Tax Warning + Per-Server Bloat Inspector
            if let tax = service.doctor?.hybrid?.startupContextTax, tax.status != "lean" {
                let activeServers = (tax.servers ?? []).filter { !$0.disabled }
                let breakers = tax.cacheBreakers ?? []
                VStack(alignment: .leading, spacing: 5) {
                    HStack(spacing: 6) {
                        Image(systemName: "scalemass.fill")
                            .foregroundStyle(.orange)
                            .font(.caption)
                        Text("Every chat starts with ~\(formatCompact(tax.totalEstimatedTokens)) extra tokens")
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(.primary)
                            .lineLimit(1)
                        Spacer()
                    }
                    if let summary = tax.plainSummary, !summary.isEmpty {
                        Text(summary)
                            .font(.system(size: 11))
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    HStack(spacing: 4) {
                        Text("MCP Profile:")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundStyle(.secondary)
                        ForEach(["minimal", "dev", "debug", "browser"], id: \.self) { prof in
                            Button(prof.capitalized) {
                                service.applyMcpProfile(prof)
                            }
                            .buttonStyle(.bordered)
                            .tint(service.activeMcpProfile == prof ? .blue : .secondary)
                            .controlSize(.mini)
                        }
                    }
                    if tax.status == "heavy", !activeServers.isEmpty {
                        ForEach(activeServers.prefix(4)) { srv in
                            HStack(spacing: 5) {
                                Text(srv.name)
                                    .font(.system(size: 11, design: .monospaced))
                                    .lineLimit(1)
                                if srv.heavy == true {
                                    Text("HEAVY")
                                        .font(.system(size: 10, weight: .bold))
                                        .padding(.horizontal, 5)
                                        .padding(.vertical, 1)
                                        .background(Color.red.opacity(0.18))
                                        .foregroundStyle(.red)
                                        .clipShape(Capsule())
                                }
                                Text(srv.editorLabel)
                                    .font(.system(size: 10.5))
                                    .foregroundStyle(.secondary)
                                Spacer()
                                Text("~\(srv.estimatedTokens) tok")
                                    .font(.system(size: 10.5, design: .monospaced))
                                    .foregroundStyle(.secondary)
                                Button("Turn Off") {
                                    service.toggleMcpServer(editor: srv.editor, server: srv.name, disable: true)
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                            }
                        }
                    }
                    ForEach(breakers.prefix(2)) { item in
                        Text("Cache tip: \(item.title)")
                            .font(.system(size: 11))
                            .foregroundStyle(.orange)
                            .lineLimit(1)
                    }
                }
                .padding(7)
                .background(Color.orange.opacity(tax.status == "heavy" ? 0.12 : 0.08))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Apple Silicon Memory & GPU Ceiling Strip
            if let doc = service.doctor {
                let modelGb = doc.ollama.models.first(where: { $0.name == doc.agyLocal.defaultModel })?.sizeGb ?? 14.6
                let ceilingGb = max(doc.hardware.gpuBudgetGb, 1.0)
                let fillRatio = min(max(modelGb / ceilingGb, 0.0), 1.0)

                VStack(alignment: .leading, spacing: 5) {
                    HStack {
                        Image(systemName: "cpu")
                            .foregroundStyle(.blue)
                        Text("\(doc.hardware.chip) · \(String(format: "%.0f", doc.hardware.ramGb)) GB RAM")
                            .font(.system(size: 12.5, weight: .semibold))
                        Spacer()
                        if let mem = doc.hybrid?.memoryThrashing {
                            Text(mem.thrashing ? "SWAP THRASH" : "GPU HEALTHY")
                                .font(.system(size: 10, weight: .bold))
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background((mem.thrashing ? Color.red : Color.green).opacity(0.15))
                                .foregroundStyle(mem.thrashing ? .red : .green)
                                .clipShape(Capsule())
                        }
                    }

                    // Metal VRAM ceiling bar
                    GeometryReader { geo in
                        ZStack(alignment: .leading) {
                            Capsule().fill(Color.primary.opacity(0.10))
                            Capsule()
                                .fill(fillRatio > 0.92 ? Color.orange : Color.blue)
                                .frame(width: geo.size.width * fillRatio)
                        }
                    }
                    .frame(height: 5)

                    HStack {
                        Text("\(String(format: "%.1f", modelGb)) / \(String(format: "%.1f", ceilingGb)) GB Metal ceiling")
                        Spacer()
                        if let active = doc.ollama.activeModel {
                            Text("Loaded: \(active)")
                                .foregroundStyle(.blue)
                        } else if let runningBackends = doc.hybrid?.localBackends?.filter(\.running), !runningBackends.isEmpty {
                            Text("Active: \(runningBackends.map(\.name).joined(separator: ", "))")
                                .foregroundStyle(.green)
                        } else {
                            Text("Local: Stopped")
                        }
                        Button("Models →") {
                            service.selectedTab = .models
                        }
                        .buttonStyle(.plain)
                        .foregroundStyle(.blue)
                    }
                    .font(.system(size: 11))
                    .foregroundStyle(.secondary)
                }
                .padding(8)
                .background(Color.primary.opacity(0.04))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Output Share stat (when available)
            if let audit = service.audit, let outShare = audit.outputSharePct, (audit.outputTokens > 0 || audit.inputTokens > 0) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack {
                        Text("Output Share")
                            .font(.system(size: 11.5, weight: .semibold))
                        Spacer()
                        Text("\(String(format: "%.1f", outShare))% · \(String(format: "%.2f", audit.outputToUncachedRatio ?? 0.0))× uncached")
                            .font(.system(size: 11, design: .monospaced))
                            .foregroundStyle(outShare > 35.0 ? .orange : .secondary)
                    }
                    if let tip = audit.outputBloatTip {
                        Text(tip)
                            .font(.system(size: 10.5))
                            .foregroundStyle(.orange)
                    }
                    if let ym = audit.yieldMetrics {
                        HStack {
                            Text("Tokens / Commit")
                                .font(.system(size: 11, weight: .medium))
                                .foregroundStyle(.secondary)
                            Spacer()
                            if let upc = ym.uncachedTokensPerCommit {
                                Text("\(formatCompact(upc)) uncached · \(ym.commits) commit\(ym.commits == 1 ? "" : "s")")
                                    .font(.system(size: 11, design: .monospaced))
                                    .foregroundStyle(.secondary)
                            } else {
                                Text("N/A (0 commits · \(formatCompact(ym.zeroCommitBurnTokens)) burn)")
                                    .font(.system(size: 11, design: .monospaced))
                                    .foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                .padding(7)
                .background(Color.primary.opacity(0.04))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Multi-Provider 5h & Weekly Quota Runway
            if let rw = service.runway, !rw.providers.isEmpty {
                let hasLocalRuntime = (service.doctor?.ollama.running == true)
                    || (service.doctor?.hybrid?.localBackends?.contains(where: { $0.running }) == true)

                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("Quota Runway")
                            .font(.system(size: 12, weight: .semibold))
                        Spacer()
                        if rw.maxUsedPct >= 80.0 {
                            Text("\(Int(rw.maxUsedPct.rounded()))% peak")
                                .font(.system(size: 10, weight: .bold, design: .monospaced))
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background((rw.maxUsedPct >= 90.0 ? Color.red : Color.orange).opacity(0.16))
                                .foregroundStyle(rw.maxUsedPct >= 90.0 ? .red : .orange)
                                .clipShape(Capsule())
                        }
                    }

                    ForEach(rw.providers) { p in
                        VStack(alignment: .leading, spacing: 3) {
                            HStack(spacing: 5) {
                                Text(p.label)
                                    .font(.system(size: 11, weight: .semibold))
                                Text(p.sourceType)
                                    .font(.system(size: 9.5, weight: .medium, design: .monospaced))
                                    .padding(.horizontal, 4)
                                    .padding(.vertical, 1)
                                    .background(Color.primary.opacity(0.08))
                                    .clipShape(RoundedRectangle(cornerRadius: 4))
                                if p.weeklyCapOverrides5h == true {
                                    Text("Weekly Cap Overrides 5h")
                                        .font(.system(size: 9.5, weight: .semibold))
                                        .foregroundStyle(.red)
                                }
                                Spacer()
                                if p.planMode != "weekly_only" {
                                    Text("5h \(Int(p.fiveHourUsedPct.rounded()))% (\(p.resetsInLabel))")
                                        .font(.system(size: 10.5, design: .monospaced))
                                        .foregroundStyle(p.fiveHourUsedPct >= 80.0 ? .orange : .secondary)
                                }
                                Text("Wk \(Int(p.weeklyUsedPct.rounded()))%")
                                    .font(.system(size: 10.5, design: .monospaced))
                                    .foregroundStyle(p.weeklyUsedPct >= 80.0 ? .orange : .secondary)
                            }
                            if p.planMode != "weekly_only" {
                                GeometryReader { geo in
                                    ZStack(alignment: .leading) {
                                        Capsule().fill(Color.primary.opacity(0.10))
                                        Capsule()
                                            .fill(p.fiveHourUsedPct >= 90.0 ? Color.red : (p.fiveHourUsedPct >= 80.0 ? Color.orange : Color.blue))
                                            .frame(width: geo.size.width * min(max(p.fiveHourUsedPct / 100.0, 0.0), 1.0))
                                    }
                                }
                                .frame(height: 4)
                            }
                            GeometryReader { geo in
                                ZStack(alignment: .leading) {
                                    Capsule().fill(Color.primary.opacity(0.10))
                                    Capsule()
                                        .fill(p.weeklyUsedPct >= 90.0 ? Color.red : (p.weeklyUsedPct >= 80.0 ? Color.orange : Color.purple))
                                        .frame(width: geo.size.width * min(max(p.weeklyUsedPct / 100.0, 0.0), 1.0))
                                }
                            }
                            .frame(height: 3.5)
                        }
                    }

                    if let nudges = rw.rolloverNudges, let first = nudges.first {
                        Text("⚠️ \(first.providerLabel): \(first.message)")
                            .font(.system(size: 10.5))
                            .foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    if rw.shiftToLocalRecommended && hasLocalRuntime {
                        HStack {
                            if service.routingProfile != "aggressive" {
                                Button("Shift to Local (Aggressive ≤6 files)") {
                                    service.shiftToLocalAggressive()
                                }
                                .buttonStyle(.borderedProminent)
                                .tint(.orange)
                                .controlSize(.mini)
                            } else if service.previousRoutingProfileBeforeShift != nil {
                                Text("Shifted to Local (Aggressive ≤6)")
                                    .font(.system(size: 10.5, weight: .medium))
                                    .foregroundStyle(.green)
                                Spacer()
                                Button("Revert") {
                                    service.revertLocalShift()
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                            }
                        }
                    }
                }
                .padding(8)
                .background(Color.primary.opacity(0.04))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            // Scope note for remote cloud-sandboxed agents
            Text("Local metrics only — remote cloud-sandboxed agents (Codex Cloud, Claude Code Cloud) are outside local scope.")
                .font(.system(size: 10.5))
                .foregroundStyle(.secondary.opacity(0.85))
                .fixedSize(horizontal: false, vertical: true)

            // Footer actions
            HStack {
                Button {
                    service.refreshAll()
                } label: {
                    Label("Refresh", systemImage: "arrow.clockwise")
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Spacer()

                if let updated = service.lastUpdated {
                    Text(updated, style: .time)
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                }
            }
        }
    }

    private func colorForKind(_ kind: String, index: Int = 0) -> Color {
        switch kind {
        case "local": return .blue
        case "rtk": return .teal
        default:
            let purples: [Color] = [.purple, .pink, .indigo, .orange]
            return purples[index % purples.count]
        }
    }

    private func shortModelName(_ name: String) -> String {
        name.replacingOccurrences(of: ":latest", with: "")
    }

    private func formatCompact(_ value: Int) -> String {
        if value >= 1_000_000 {
            return String(format: "%.1fM", Double(value) / 1_000_000.0)
        } else if value >= 1_000 {
            return String(format: "%.1fK", Double(value) / 1_000.0)
        }
        return "\(value)"
    }
}
