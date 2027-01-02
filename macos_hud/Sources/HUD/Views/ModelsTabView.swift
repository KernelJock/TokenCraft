import SwiftUI

struct ModelsTabView: View {
    @ObservedObject var service: TokenWhackService

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Hardware & Runtimes Header
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) {
                    Image(systemName: "cpu.fill")
                        .foregroundStyle(.blue)
                    VStack(alignment: .leading, spacing: 1) {
                        if let hw = service.doctor?.hardware {
                            Text("\(hw.chip) · \(Int(round(hw.ramGb))) GB Unified Memory")
                                .font(.system(size: 13, weight: .semibold))
                            if let bw = hw.memoryBandwidthGbs, bw > 0 {
                                Text(String(format: "Safe Metal ceiling: ~%.1f GB · ~%.0f GB/s", hw.gpuBudgetGb, bw))
                                    .font(.system(size: 11.5))
                                    .foregroundStyle(.secondary)
                            } else {
                                Text(String(format: "Safe Metal GPU ceiling: ~%.1f GB", hw.gpuBudgetGb))
                                    .font(.system(size: 11.5))
                                    .foregroundStyle(.secondary)
                            }
                        } else {
                            Text("Local Models & Runtimes")
                                .font(.system(size: 13, weight: .semibold))
                            Text("Detecting Apple Silicon memory…")
                                .font(.system(size: 11.5))
                                .foregroundStyle(.secondary)
                        }
                    }
                    Spacer()
                    Button {
                        service.refreshDoctor()
                        service.refreshModelRecommendations(refreshRemote: true)
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(service.isLoadingModels)
                }

                if let backends = service.doctor?.hybrid?.localBackends, !backends.isEmpty {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 6) {
                            ForEach(backends) { backend in
                                HStack(spacing: 4) {
                                    Circle()
                                        .fill(backend.running ? Color.green : Color.secondary.opacity(0.45))
                                        .frame(width: 6, height: 6)
                                    Text(backend.name)
                                        .font(.system(size: 10.5, weight: .medium))
                                        .foregroundStyle(backend.running ? .primary : .secondary)
                                }
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background((backend.running ? Color.green : Color.secondary).opacity(0.10))
                                .clipShape(Capsule())
                            }
                        }
                    }
                }
            }
            .padding(8)
            .background(Color.blue.opacity(0.07))
            .clipShape(RoundedRectangle(cornerRadius: 8))

            // Recommended Coding Models Card
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    Text("Recommended Coding Models")
                        .font(.system(size: 13, weight: .semibold))
                    if let source = service.modelRecommendations?.source {
                        Text(source == "llmfit" ? "llmfit" : "Catalog")
                            .font(.system(size: 10, weight: .bold))
                            .padding(.horizontal, 6)
                            .padding(.vertical, 1)
                            .background((source == "llmfit" ? Color.green : Color.blue).opacity(0.15))
                            .foregroundStyle(source == "llmfit" ? .green : .blue)
                            .clipShape(Capsule())
                    }
                    Spacer()
                }

                if let recs = service.modelRecommendations, !recs.models.isEmpty {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(Array(recs.models.prefix(5))) { model in
                                let pullCmd = model.resolvedPullCommand
                                HStack(spacing: 8) {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(model.name)
                                            .font(.system(size: 12.5, weight: .semibold, design: .monospaced))
                                            .lineLimit(1)
                                        Text(model.displaySubtitle)
                                            .font(.system(size: 11.5))
                                            .foregroundStyle(.secondary)
                                            .lineLimit(1)
                                        if let note = model.notes, !note.isEmpty {
                                            Text(note)
                                                .font(.system(size: 11))
                                                .foregroundStyle(.secondary.opacity(0.85))
                                                .lineLimit(1)
                                        }
                                    }
                                    Spacer()
                                    Button(model.isMlx ? "Serve" : "Pull") {
                                        service.runInTerminal(pullCmd)
                                    }
                                    .buttonStyle(.borderedProminent)
                                    .controlSize(.mini)

                                    Button("Copy") {
                                        service.notifyCopied(pullCmd)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.mini)
                                }
                                .padding(.horizontal, 8)
                                .padding(.vertical, 6)
                                .background(Color.primary.opacity(0.04))
                                .clipShape(RoundedRectangle(cornerRadius: 7))
                            }
                        }
                    }
                    .frame(minHeight: 150, maxHeight: 205)

                    if recs.source != "llmfit" {
                        HStack(spacing: 6) {
                            Image(systemName: "info.circle")
                                .foregroundStyle(.secondary)
                            Text("Using fallback catalog. Install llmfit for live scoring.")
                                .font(.system(size: 11))
                                .foregroundStyle(.secondary)
                            Spacer()
                            Button("Install llmfit") {
                                service.runInTerminal("brew install llmfit")
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                        }
                        .padding(.top, 2)
                    }
                } else {
                    HStack {
                        ProgressView().scaleEffect(0.7)
                        Text("Loading coding model recommendations…")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, minHeight: 90)
                }
            }

            if let copied = service.copiedCommand {
                Text("Copied: \(copied)")
                    .font(.system(size: 11, design: .monospaced))
                    .foregroundStyle(.green)
                    .lineLimit(1)
            }

            Divider()

            // Memory Mutual-Exclusion & Calibrated MLX Controls
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Toggle(isOn: Binding(
                        get: { service.autoPreempt },
                        set: { service.setAutoPreempt($0) }
                    )) {
                        Text("Auto-Free GPU Memory")
                            .font(.system(size: 11.5, weight: .semibold))
                    }
                    .toggleStyle(.checkbox)
                    .controlSize(.small)

                    Spacer()

                    Button("Free RAM") {
                        service.preemptRuntimes(target: "all")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)

                    Button("Start MLX") {
                        service.copyOrRunMlxServe(runInTerminal: true)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                    .help("Auto-caps --prompt-cache-bytes to ~28% of free Metal RAM after weights to prevent swap. Note: --kv-bits saves RAM by disabling request batching; use oMLX for multi-request caching.")

                    Button("Copy MLX") {
                        service.copyOrRunMlxServe(runInTerminal: false)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                    .help("Copies the calibrated mlx_lm.server command with auto-sized --prompt-cache-bytes (~28% of free Metal RAM). Note: --kv-bits disables request batching; use oMLX for multi-request caching.")
                }

                Text("Unloads competing local AI apps before starting a new one to prevent Mac slowdowns.")
                    .font(.system(size: 11))
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)

                HStack(spacing: 6) {
                    if let sc = service.doctor?.hybrid?.swarmConcurrency {
                        Text("Metal slots: \(sc.slotCap) · Queue cap: \(sc.maxQueue)")
                            .font(.system(size: 11, design: .monospaced))
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                    Toggle(isOn: Binding(
                        get: { service.cloudOverflowEnabled },
                        set: { service.setCloudOverflow($0) }
                    )) {
                        Text("Allow Cheap Cloud Overflow")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundStyle(.secondary)
                    }
                    .toggleStyle(.checkbox)
                    .controlSize(.small)
                    .help("Strictly opt-in (OFF by default). Never silently spills to frontier models.")
                }
            }

            if let pStatus = service.preemptStatus {
                Text(pStatus)
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(.blue)
                    .lineLimit(1)
            }

            // Quick Context & GPU Controls
            HStack(spacing: 6) {
                Text("Context")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundStyle(.secondary)
                ForEach(["16k", "24k", "32k"], id: \.self) { preset in
                    let isActive = service.doctor?.agyLocal.defaultCtx == (preset == "16k" ? 16384 : preset == "24k" ? 24576 : 32768)
                    Button(preset.uppercased()) {
                        service.setContextPreset(preset)
                    }
                    .buttonStyle(.bordered)
                    .tint(isActive ? .blue : .secondary)
                    .controlSize(.mini)
                }
                Spacer()
                Button(service.isRunningBenchmark ? "Testing…" : "Benchmark") {
                    service.runBenchmark()
                }
                .buttonStyle(.bordered)
                .controlSize(.mini)
                .disabled(service.isRunningBenchmark)

                Button("Unload") {
                    service.unloadModel()
                }
                .buttonStyle(.bordered)
                .controlSize(.mini)
            }

            if let bg = service.doctor?.hybrid?.batteryGuard, bg.guardTriggered {
                HStack(spacing: 6) {
                    Image(systemName: bg.lowPowerMode ? "bolt.badge.a.fill" : "battery.25percent")
                        .foregroundStyle(.orange)
                        .font(.caption)
                    Text(bg.lowPowerMode ? "Low Power Mode active — Metal inference drains battery" : "Battery at \(bg.batteryPct ?? 0)% — consider stepping down routing")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundStyle(.primary)
                        .lineLimit(2)
                    Spacer()
                    Button(service.batteryStepDown ? "Stepped Down" : "Step Down") {
                        service.setBatteryStepDown(!service.batteryStepDown)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.mini)
                }
                .padding(.horizontal, 7)
                .padding(.vertical, 5)
                .background(Color.orange.opacity(0.10))
                .clipShape(RoundedRectangle(cornerRadius: 6))
            }

            if let bench = service.benchmarkResult {
                HStack(spacing: 6) {
                    if bench.ok {
                        let tps = bench.tokPerSec.map { String(format: "%.1f tok/s", $0) } ?? "OK"
                        let reload = (bench.coldReloadSec ?? 0) > 0.05 ? String(format: " · reload %.1fs", bench.coldReloadSec ?? 0) : ""
                        let gpu = bench.gpuOffloadPct.map { String(format: " · %.0f%% GPU", $0) } ?? ""
                        Text("Benchmark: \(tps)\(reload)\(gpu)")
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundStyle(.green)
                    } else {
                        Text(bench.error ?? "Benchmark failed")
                            .font(.system(size: 11.5))
                            .foregroundStyle(.orange)
                    }
                    Spacer()
                }
            }

            // Collapsible Advanced Controls (keeps main popover clean)
            VStack(alignment: .leading, spacing: 5) {
                Button {
                    service.showModelsAdvanced.toggle()
                } label: {
                    HStack(spacing: 4) {
                        Image(systemName: service.showModelsAdvanced ? "chevron.down" : "chevron.right")
                            .font(.system(size: 10, weight: .semibold))
                        Text("Advanced")
                            .font(.system(size: 11.5, weight: .semibold))
                        if let kv = service.doctor?.hybrid?.kvCache, kv.hasCache {
                            Text(String(format: "· %.1f MB cache", kv.totalMb))
                                .font(.system(size: 10.5, design: .monospaced))
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                    }
                    .foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)

                if service.showModelsAdvanced {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 6) {
                            let kvMb = service.doctor?.hybrid?.kvCache?.totalMb ?? 0
                            VStack(alignment: .leading, spacing: 1) {
                                Text("Local KV / Prompt Cache")
                                    .font(.system(size: 11.5, weight: .medium))
                                Text(kvMb > 0 ? String(format: "%.1f MB on disk (may contain repo code)", kvMb) : "Clean (0 MB on disk)")
                                    .font(.system(size: 11))
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            Button(service.isCleaningKvCache ? "Clearing…" : "Clear Local KV Caches") {
                                service.cleanKvCaches()
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                            .disabled(service.isCleaningKvCache)
                        }

                        if let status = service.kvCacheStatus {
                            Text(status)
                                .font(.system(size: 11))
                                .foregroundStyle(.blue)
                                .lineLimit(2)
                        }

                        HStack(spacing: 6) {
                            Toggle(isOn: Binding(
                                get: { service.batteryStepDown },
                                set: { service.setBatteryStepDown($0) }
                            )) {
                                Text("Battery Guard (step down <30% / Low Power Mode)")
                                    .font(.system(size: 11))
                                    .foregroundStyle(.secondary)
                            }
                            .toggleStyle(.checkbox)
                            .controlSize(.small)
                            Spacer()
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Toggle(isOn: Binding(
                                    get: { service.otelEnabled },
                                    set: { service.setOtelEnabled($0) }
                                )) {
                                    Text("Live Usage Tracking (OpenTelemetry · 127.0.0.1 only)")
                                        .font(.system(size: 11))
                                        .foregroundStyle(.secondary)
                                }
                                .toggleStyle(.checkbox)
                                .controlSize(.small)
                                Spacer()
                                Button(service.copiedOtlpEnv ? "Copied" : "Copy OTLP Env") {
                                    service.copyOtlpEnv()
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                                .help("Works with LangGraph, CrewAI, Pydantic AI, Omega, & any OTel agent.")
                            }
                            Text("Works with LangGraph, CrewAI, Pydantic AI, Omega, & any OTel agent.")
                                .font(.system(size: 10))
                                .foregroundStyle(.tertiary)
                                .padding(.leading, 18)
                        }

                        if let ka = service.doctor?.hybrid?.recommendedKeepAlive {
                            Text("Recommended OLLAMA_KEEP_ALIVE: \(ka.keepAlive) · \(ka.reason)")
                                .font(.system(size: 11))
                                .foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(7)
                    .background(Color.primary.opacity(0.04))
                    .clipShape(RoundedRectangle(cornerRadius: 7))
                }
            }
        }
    }
}
