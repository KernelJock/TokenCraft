# TokenCraft: Local-First AI Telemetry & Environment Orchestrator
## Architectural Blueprint & Multi-IDE Roadmap

**TokenCraft** is an intelligent local-first development companion that bridges local Apple Silicon / GPU inference with cloud frontier models. It provides real-time token telemetry (Cloud vs. Local), interactive gauge dashboards, and automated hardware/model calibration so developers never spill into CPU swap or exhaust cloud quotas.

---

## 1. Product Identity

- **Name**: **TokenCraft**
- **Focus**: Local-first AI token optimization, telemetry, and hardware calibration for Apple Silicon & Cloud coding agents.
- **Core Mission**: Precision tracking and optimization of AI token utilization across local compute and cloud quotas.

---

## 2. Core Capabilities

### A. Real-Time Telemetry & Cost Accounting
- **Cloud Telemetry**: Parses Antigravity session JSONL transcripts (`transcript.jsonl`) for:
  - Input tokens (fresh context)
  - Cached prefix tokens (`cache_read_tokens`) & cache hit efficiency
  - Generated output tokens
  - Model variants used
- **Local Telemetry**: Queries Ollama (`http://127.0.0.1:11434`) and local ledger (`~/.tokencraft/local_telemetry.jsonl`) for:
  - Tokens evaluated locally (`prompt_eval_count`, `eval_count`)
  - Inference velocity (`tok/s`)
  - Memory footprint & Metal GPU offload percentage
- **Interactive Cockpit**: Generative UI dashboard with circular SVG gauges for:
  - *Context Cache Efficiency* (Target: >80%)
  - *Hardware Offload Share* (Target: >30% local)
  - *Cloud Quota Health*

### B. Environment Doctor & Auto-Calibration (`tokencraft doctor`)
- **Hardware Audit**: Detects Apple Silicon chip, Unified RAM limit, and Metal GPU buffer ceilings.
- **Model Size vs. VRAM Compatibility**:
  - Warns when models exceed GPU memory (e.g. 30B Q4 on 24GB RAM).
  - Validates Quantization-Aware Training (QAT) vs raw GGUF weights.
- **Context Calibration (`num_ctx`)**:
  - Automatically calculates optimal context limits (e.g. 32K context on 24GB M5 = 100% GPU offload).
  - Eliminates CPU memory thrashing.
- **Local Runner Setup**:
  - Validates and configures `~/.local/bin/agy-local`.
  - Sets recommended Ollama launch flags (`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`).

---

## 3. Phased Roadmap

```mermaid
flowchart TD
    subgraph Phase1["Phase 1: Antigravity Native Plugin & CLI (Completed)"]
        A[Transcript Parser Engine] --> B[Ollama Telemetry Hook]
        B --> C[Generative UI Gauge Dashboard]
        C --> D[Antigravity Plugin plugin.json + Skill]
        D --> E[tokencraft doctor CLI]
    end

    subgraph Phase2["Phase 2: Centralized Ledger & Local MCP Server (Completed)"]
        F[Local JSONL Telemetry Ledger]
        G[Native Stdio MCP Server]
        E --> F
        F --> G
    end

    subgraph Phase3["Phase 3: Multi-IDE Extensions (In Progress)"]
        G --> H[VS Code Extension: Status Bar + Webview]
        G --> I[Xcode Companion / Menu Bar App]
        G --> J[JetBrains Plugin]
    end

    subgraph Phase4["Phase 4: Autonomous Router"]
        K[Intelligent Task Router: Auto-classify prompt complexity -> Local vs Cloud]
    end
    Phase3 --> Phase4
```

### Phase 1: Antigravity Native Plugin & CLI (Completed ✅)
- [x] Session transcript auditor (`tokencraft audit`).
- [x] Interactive SVG Gauge Dashboard (`tokencraft dashboard`).
- [x] Apple Silicon M5 memory & context benchmarking (32K context on `gemma4:26b-a4b-it-qat`).
- [x] Global CLI tool: `~/.local/bin/tokencraft` with `doctor`, `audit`, and `dashboard`.
- [x] Packaged as an official Antigravity Plugin in `~/.gemini/config/plugins/tokencraft/`:
  - `plugin.json`: Metadata, versioning, MCP server hooks.
  - `skills/tokencraft/SKILL.md`: Skill allowing Antigravity to run checkups and display telemetry on demand.
  - `mcp_config.json`: Model Context Protocol server exposing `tokencraft_doctor`, `tokencraft_audit`, `tokencraft_render_dashboard`.

### Phase 2: Centralized Telemetry Ledger & Local MCP Server (Completed ✅)
- [x] Local JSONL Telemetry Ledger (`~/.tokencraft/local_telemetry.jsonl`) recording prompt tokens, eval tokens, and tok/s velocity.
- [x] Integrated `agy-local` automatic telemetry instrumentation.
- [x] Native Python stdio MCP server (`tokencraft/mcp_server.py`) serving Antigravity and other MCP clients.
- [x] Migrate local ledger to SQLite (`~/.tokencraft/telemetry.db`) for multi-month trend analysis.
- [x] Unified OpenCode v2 telemetry plugin (`integrations/opencode-tokencraft/`) logging `model.id`/`providerID`, tokens, and `tok/s` into `~/.tokencraft/telemetry.db`.
- [x] Hybrid environment preflight (`tokencraft doctor` / `--json`) checking Ollama env, `rtk`, `graphify`, OpenCode, Zed, and SQLite DB.
- [x] Idempotent repository bootstrapper (`tokencraft init <repo>`) deploying ignore files, `GEMINI.md` routing/hygiene rules, `.agents/agents/rust-fixer.md`, and `graphify update .`.
- [x] Live **RTK CLI Output Compression** metrics (`rtk gain --format json`) integrated into `tokencraft audit` and the Antigravity MCP App cockpit.
- [x] Self-contained, theme-aware SEP-1865 MCP App cockpit (`tokencraft/dashboard.py`) with live `tools/call` Refresh/Doctor bridge and plugin icon.

### Phase 3: macOS Hybrid Optimizer Mini-App & Menu Bar HUD (Next 🟡)

Goal: Turn **TokenCraft** into a lightweight, downloadable macOS companion app (Vorssaint-style status bar gauges) that calibrates Apple Silicon memory, installs/configures the hybrid local-first stack with explicit user consent, and tracks unified telemetry across every AI coding client.

#### 3A. Menu Bar Status App (`macos_hud/`, SwiftUI `MenuBarExtra` `.window`)
- [ ] **Dynamic Status Bar Icon:** Compact live mini ring/gauge in the macOS menu bar reflecting active GPU model residency, local offload share, or RTK savings %.
- [ ] **Popover Cockpit (Vorssaint-style):**
  - 3 compact circular gauges: **Context Cache Hit**, **Local Offload Share**, and **RTK Compression Savings**.
  - **Apple Silicon Memory Strip:** Active Ollama model, GPU/VRAM footprint vs. safe Metal ceiling (~75–80% unified RAM), and live swap pressure indicator.
  - **Recent Activity Breakdown:** Cloud vs. local model token totals + `rtk` commands compressed & tokens saved.
  - **Quick Actions:** Start/Stop Ollama daemon, Unload idle model, Run Doctor, Bootstrap Repo (folder picker → `tokencraft init`), Copy `opencode pair --remote`, Open Antigravity / OpenCode / Zed.
- [ ] **VS Code Extension Scaffolded (`extensions/vscode/`):**
  - Live status bar widget (`💻 local tokens`).
  - Webview panel showing circular SVG gauges.
  - Integrated `tokencraft.runDoctor` command.

#### 3B. One-Click macOS Hybrid Environment Optimizer (Guided Preflight Wizard)
- [ ] **Hardware & Memory Profiling:** Detect Apple Silicon chip, unified RAM tier (`16 GB` / `24 GB` / `32 GB` / `64 GB+`), and compute safe Metal GPU ceiling + recommended default context (`16k` / `24k` / `32k` / `64k`).
- [ ] **Guided Ollama Tuning (with preview & confirmation):**
  - Pull size-appropriate QAT/coder models (e.g., `gemma4:26b-a4b-it-qat` on 24 GB) and create calibrated `16k`/`24k`/`32k` context aliases.
  - Write persistent `launchctl` env agent + `~/.zshrc` exports: `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_KEEP_ALIVE=15m`, `OLLAMA_CONTEXT_LENGTH=<calibrated>`.
- [ ] **Guided Homebrew & `uv` Tool Installer (explicit user approval per step):**
  - Check & offer to install: `ollama`, `rtk-ai/tap/rtk`, `anomalyco/tap/opencode-v2`, and `uv tool install "graphifyy[mcp]"`.
  - Auto-wire hooks & MCP configs across **Antigravity** (`plugins/rtk`, `mcp_config.json`), **OpenCode** (`opencode.json`, `plugins/rtk.ts`, `plugins/opencode-tokencraft.js`), **Zed** (`settings.json` Ollama + `context_servers.graphify`), and **Claude Code** (`settings.json`).
- [ ] **One-Click Repository Bootstrap:** Folder picker or drag-and-drop running `tokencraft init <repo>` (append-only `.gitignore`, `.geminiignore`, `.antigravityignore`, `GEMINI.md`, `.agents/agents/rust-fixer.md`, `graphify update .`).

#### 3C. Unified Telemetry Collectors
- [x] **Antigravity:** Live session JSONL transcript parsing (`~/.gemini/antigravity/brain/*`).
- [x] **Local Ollama (`agy-local` + OpenCode):** Unified SQLite ledger (`~/.tokencraft/telemetry.db`).
- [x] **RTK CLI Compression:** Live ingestion of `rtk gain --format json`.
- [ ] **Graphify Index Stats:** Node/edge counts, community totals, and cache freshness per indexed repo (`graphify-out/graph.json`).
- [ ] **Multi-Client Expansion:** Zed, Claude Code, and Codex telemetry collectors feeding `~/.tokencraft/telemetry.db`.

#### 3D. Packaging & Distribution (macOS First)
- [ ] Build signed & notarized universal/arm64 `.dmg` with Developer ID.
- [ ] Publish Homebrew Cask (`brew install --cask tokencraft`) and GitHub Releases workflow.
- [ ] Add Sparkle auto-updates, Launch-at-Login toggle, and clear 100% local-only privacy guarantee (zero telemetry leaves the Mac).

### Phase 4: Autonomous Hybrid Router
- Automatically inspect incoming tasks:
  - Single-module compiler errors, unit tests, linting → Auto-routed to local `gemma4` (`--fast` 16k / default 24k).
  - Multi-file architecture, migrations, broad refactors → Auto-routed to Cloud Gemini / Tier 2 subagent.
- Zero-touch developer experience.
