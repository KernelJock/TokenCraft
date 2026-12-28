# TokenCraft: Local-First AI Telemetry & Environment Orchestrator
## Architectural Blueprint & Multi-IDE Roadmap

**TokenCraft** is an intelligent local-first development companion that bridges local Apple Silicon / GPU inference with cloud frontier models. It provides real-time token telemetry (Cloud vs. Local), interactive gauge dashboards, and automated hardware/model calibration so developers never spill into CPU swap or exhaust cloud quotas.

---

## 1. Product Identity

- **Name**: **TokenCraft**
- **Brand Alignment**: Native fit with the *Craft* suite (*ContactsCraft*, *VeilCraft*, *PhotoCraft*...)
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
- [ ] Migrate local ledger to SQLite (`~/.tokencraft/telemetry.db`) for multi-month trend analysis.

### Phase 3: Multi-IDE Extensions (In Progress 🟡)
- [x] **VS Code Extension Scaffolded (`extensions/vscode/`)**:
  - Live status bar widget (`💻 local tokens`).
  - Webview panel showing circular SVG gauges.
  - Integrated `tokencraft.runDoctor` command.
- [ ] **Xcode & macOS Menu Bar App**:
  - Native macOS menu bar monitor for Apple Silicon GPU load, loaded models, and active context.
  - Xcode Source Editor extension helper.

### Phase 4: Autonomous Hybrid Router
- Automatically inspect incoming tasks:
  - Single-module compiler errors, unit tests, linting $\rightarrow$ Auto-routed to local `gemma4` / `qwen`.
  - Multi-file architecture, migrations, broad refactors $\rightarrow$ Auto-routed to Cloud Gemini.
- Zero-touch developer experience.
