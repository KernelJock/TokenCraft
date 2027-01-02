import SwiftUI

struct QuotasTabView: View {
    @ObservedObject var service: TokenWhackService

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            let rw = service.runway
            let providers = rw?.providers ?? []
            let hasLocalRuntime = (service.doctor?.ollama.running == true)
                || (service.doctor?.hybrid?.localBackends?.contains(where: { $0.running }) == true)

            HStack {
                Text("Multi-Provider Quotas & Runway")
                    .font(.system(size: 12.5, weight: .semibold))
                Spacer()
                if let rw, rw.maxUsedPct >= 80.0 {
                    Text("\(Int(rw.maxUsedPct.rounded()))% peak")
                        .font(.system(size: 10.5, weight: .bold, design: .monospaced))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background((rw.maxUsedPct >= 90.0 ? Color.red : Color.orange).opacity(0.16))
                        .foregroundStyle(rw.maxUsedPct >= 90.0 ? .red : .orange)
                        .clipShape(Capsule())
                }
            }

            if providers.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("No active provider quota windows yet.")
                        .font(.system(size: 12, weight: .medium))
                    Text("Run a session in Antigravity, Claude Code, Codex CLI, or OpenCode—or install codexbar for exact multi-provider quotas.")
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.primary.opacity(0.04))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            } else {
                ForEach(providers) { p in
                    VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 5) {
                            Text(p.label)
                                .font(.system(size: 12, weight: .semibold))
                            Text(p.sourceType)
                                .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 1)
                                .background((p.sourceType == "Exact" ? Color.green : Color.secondary).opacity(0.15))
                                .foregroundStyle(p.sourceType == "Exact" ? .green : .secondary)
                                .clipShape(RoundedRectangle(cornerRadius: 4))
                            if let pace = p.paceLabel {
                                Text(pace)
                                    .font(.system(size: 9.5, weight: .semibold))
                                    .padding(.horizontal, 5)
                                    .padding(.vertical, 1)
                                    .background(colorForPace(pace).opacity(0.15))
                                    .foregroundStyle(colorForPace(pace))
                                    .clipShape(Capsule())
                            }
                            if p.weeklyCapOverrides5h == true {
                                Text("Weekly Cap Overrides 5h")
                                    .font(.system(size: 9.5, weight: .semibold))
                                    .foregroundStyle(.red)
                            }
                            Spacer()
                        }

                        if p.planMode != "weekly_only" {
                            HStack {
                                Text("5h Window")
                                    .font(.system(size: 10.5))
                                    .foregroundStyle(.secondary)
                                Spacer()
                                Text("\(Int(p.fiveHourUsedPct.rounded()))% · resets \(p.resetsInLabel)")
                                    .font(.system(size: 10.5, design: .monospaced))
                                    .foregroundStyle(p.fiveHourUsedPct >= 80.0 ? .orange : .secondary)
                            }
                            GeometryReader { geo in
                                ZStack(alignment: .leading) {
                                    Capsule().fill(Color.primary.opacity(0.10))
                                    Capsule()
                                        .fill(p.fiveHourUsedPct >= 90.0 ? Color.red : (p.fiveHourUsedPct >= 80.0 ? Color.orange : Color.blue))
                                        .frame(width: geo.size.width * min(max(p.fiveHourUsedPct / 100.0, 0.0), 1.0))
                                }
                            }
                            .frame(height: 5)
                        }

                        HStack {
                            Text(p.planMode == "weekly_only" ? "Weekly Pool (Weekly Only)" : "Weekly Pool")
                                .font(.system(size: 10.5))
                                .foregroundStyle(.secondary)
                            Spacer()
                            Text("\(Int(p.weeklyUsedPct.rounded()))%")
                                .font(.system(size: 10.5, design: .monospaced))
                                .foregroundStyle(p.weeklyUsedPct >= 80.0 ? .orange : .secondary)
                        }
                        GeometryReader { geo in
                            ZStack(alignment: .leading) {
                                Capsule().fill(Color.primary.opacity(0.10))
                                Capsule()
                                    .fill(p.weeklyUsedPct >= 90.0 ? Color.red : (p.weeklyUsedPct >= 80.0 ? Color.orange : Color.purple))
                                    .frame(width: geo.size.width * min(max(p.weeklyUsedPct / 100.0, 0.0), 1.0))
                            }
                        }
                        .frame(height: 4)
                    }
                    .padding(8)
                    .background(Color.primary.opacity(0.04))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }
            }

            if let rw, rw.focusWarning == true, let msg = rw.focusMessage {
                HStack(spacing: 6) {
                    Image(systemName: "scope")
                        .foregroundStyle(.orange)
                    Text(msg)
                        .font(.system(size: 11))
                        .foregroundStyle(.orange)
                }
                .padding(7)
                .background(Color.orange.opacity(0.10))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            if let nudges = rw?.rolloverNudges, let first = nudges.first {
                Text("⚠️ \(first.providerLabel): \(first.message)")
                    .font(.system(size: 10.5))
                    .foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(7)
                    .background(Color.orange.opacity(0.08))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            if let rw, rw.shiftToLocalRecommended && hasLocalRuntime {
                HStack(spacing: 8) {
                    if service.routingProfile != "aggressive" {
                        Image(systemName: "bolt.shield.fill")
                            .foregroundStyle(.orange)
                        Text("High quota burn — shift scoped edits locally")
                            .font(.system(size: 11, weight: .medium))
                        Spacer()
                        Button("Shift to Local (≤6)") {
                            service.shiftToLocalAggressive()
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(.orange)
                        .controlSize(.mini)
                    } else if service.previousRoutingProfileBeforeShift != nil {
                        Text("Shifted to Local (Aggressive ≤6)")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundStyle(.green)
                        Spacer()
                        Button("Revert") {
                            service.revertLocalShift()
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                    }
                }
                .padding(7)
                .background(Color.orange.opacity(0.10))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            if rw?.codexbarAvailable == false {
                HStack(spacing: 6) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Optional: Install codexbar for exact multi-provider quotas")
                            .font(.system(size: 11, weight: .medium))
                        Text("brew install steipete/tap/codexbar · zero credentials stored in TokenWhack")
                            .font(.system(size: 10, design: .monospaced))
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button("Copy") {
                        service.notifyCopied("brew install steipete/tap/codexbar")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                }
                .padding(7)
                .background(Color.primary.opacity(0.04))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }

            HStack {
                Button {
                    service.refreshDoctor()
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

    private func colorForPace(_ pace: String) -> Color {
        switch pace {
        case "room to spare": return .green
        case "burning fast": return .orange
        default: return .blue
        }
    }
}
