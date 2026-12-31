# TokenCraft ⚡

> **Local-first AI telemetry cockpit, macOS menu bar HUD, and hybrid environment optimizer for Apple Silicon & Cloud coding agents.**

**100% local — zero telemetry leaves your Mac.** Built for macOS Apple Silicon and hybrid AI coding workflows.

---

## Screenshots

| Live Metrics & Swift Charts | Selectable Setup & Plugins | Local Git Repo Routing Rules |
|---|---|---|
| ![TokenCraft Metrics](docs/screenshots/metrics.png) | ![TokenCraft Setup](docs/screenshots/setup.png) | ![TokenCraft Agent Rules](docs/screenshots/agent-rules.png) |

---

## Key Features

### 1. macOS Menu Bar App (`TokenCraft.app`)
- **Toolbar Live Indicator**: Shows live combined token savings % right in the macOS menu bar.
- **Circular Gauges & Swift Charts**:
  - **Cache Hit Efficiency**, **Hardware Offload Share**, and **Local + RTK Savings** across `Session`, `Today`, `7d`, `30d`, and `All`.
  - **Token Usage Trend** chart (Cloud Billed vs. Local GPU) + **Compute Breakdown** across models and RTK.
  - **Estimated Cost Savings** (`~$X.XX saved`) and **Active Clients** strip (`Antigravity`, `Claude Code`, `Codex CLI`, `Local GPU`, `RTK CLI`).
  - **Session Bloat & `/compact` Nudges** when context grows past 140K or cache efficiency drops.
  - **Top Workspaces & Missed-Offload Attribution** flagging repos that missed local routing.
- **Apple Silicon GPU Strip**:
  - Displays Unified RAM vs. Safe Metal GPU Ceiling (~78% RAM) and live swap-thrashing health.
  - **`16K` / `24K` / `32K`** context preset switcher, 1-click **Benchmark** (`tok/s` + GPU offload %), and **Unload** to immediately reclaim ~15 GB RAM.

### 2. Guided Setup & Multi-Editor Deployment
- Flags unconfigured items (`OK` vs. `MISSING`) with checkboxes so users choose what to deploy:
  - **Ollama Metal & KV-Cache Env** (`launchctl` + `~/.zshrc`: FlashAttention, `q8_0` KV cache, calibrated context)
  - **Calibrated Model Alias** (pulls RAM-matched `gemma4` model & creates `16k` / `24k` / `32k` alias)
  - **TokenCraft CLI & `agy-local`** (`~/.local/bin/tokencraft` + `~/.local/bin/agy-local`)
  - **Antigravity Plugin & MCP**, **OpenCode Local + Telemetry**, **Zed Ollama & Graphify MCP**, **VS Code Extension**
  - **Global User Routing Rules** (`~/.gemini/GEMINI.md`, `~/.claude/CLAUDE.md`)
  - **RTK CLI Compression** & **Graphify Code Graph MCP** (with Terminal **Install** & **Copy** buttons)
- **Telemetry DB Maintenance**: Export CSV or prune events older than 90 days (`VACUUM`).
- **Update Checker & Launch at Login**: Checks GitHub Releases (`KernelJock/TokenCraft`) and supports macOS `SMAppService` Launch at Login.

### 3. Per-Repo Agent Rules (`tokencraft init` & `scan-repos`)
- Automatically scans local developer folders (`~/Documents/Developer`, `~/Developer`, `~/Projects`, etc.) for `.git` repositories and flags which ones are missing routing rules.
- Idempotently deploys `GEMINI.md` (local vs. remote routing & context hygiene), `.geminiignore`, `.antigravityignore`, `.gitignore`, `.agents/agents/rust-fixer.md`, and `graphify update .`.

### 4. Multi-Client & Multi-Runtime Support
- **AI Coding Clients**: Antigravity (`transcript.jsonl`), Claude Code (`~/.claude/projects/*/*.jsonl`), OpenAI Codex CLI (`~/.codex/sessions/**/*.jsonl`), OpenCode (`opencode-tokencraft`), Zed, and `agy-local` (`~/.tokencraft/telemetry.db`).
- **Local LLM Runtimes**: Auto-detects and benchmarks **Ollama** (`:11434`), **LM Studio** (`:1234/v1`), and **Apple MLX / `llama-server`** (`:8080/v1`).

---

## Quickstart

### Build & Run the macOS Menu Bar App (`TokenCraft.app` / `.dmg`)
Requires macOS 14+ (Apple Silicon) and Swift Command Line Tools (`xcode-select --install`):

```bash
git clone https://github.com/KernelJock/TokenCraft.git
cd TokenCraft

# Build dist/TokenCraft.app
./scripts/build_app.sh

# Launch the menu bar app
open dist/TokenCraft.app

# Optional: create a distributable .dmg installer
./scripts/package_dmg.sh
```

### CLI Installation & Commands

```bash
# Link CLI into ~/.local/bin
ln -sf "$(pwd)/bin/tokencraft" ~/.local/bin/tokencraft
```

| Command | Purpose |
|---|---|
| `tokencraft doctor [--json]` | Audit Apple Silicon RAM, Metal ceiling, Ollama/LM Studio/MLX, `rtk`, `graphify`, editors, and swap thrashing |
| `tokencraft audit [--window session\|today\|7d\|30d\|all] [--json]` | Audit Cloud vs. Local + RTK usage, cache hit rate, bloat alerts, and per-repo breakdown |
| `tokencraft setup [--targets ...] [--dry-run] [--json]` | Inspect or deploy environment vars, editor plugins, and global routing rules |
| `tokencraft init [path] [--dry-run] [--skip-graphify] [--json]` | Deploy `GEMINI.md` routing rules, ignores, and `rust-fixer` agent into a repository |
| `tokencraft scan-repos [--json]` | Scan local developer folders for Git repos missing routing rules |
| `tokencraft benchmark [--json]` | Measure live `tok/s` and Metal GPU offload % on your active local runtime |
| `tokencraft set-ctx <16k\|24k\|32k> [--json]` | Switch calibrated context preset in `agy-local` and `launchctl` |
| `tokencraft unload [--json]` | Unload resident Ollama model to reclaim Unified Memory |
| `tokencraft db-maint [--export out.csv] [--prune-days 90]` | Export SQLite telemetry to CSV or prune old events |
| `tokencraft dashboard [--window ...]` | Generate standalone HTML/SVG gauge cockpit |

---

## Repository Layout

```text
TokenCraft/
├── bin/tokencraft              # Executable CLI entrypoint
├── tokencraft/                 # Python telemetry, setup, benchmark, MCP & dashboard engine
│   ├── audit.py                # Multi-client token aggregator, bloat alerts, repo breakdown
│   ├── collectors.py           # Claude Code & Codex CLI JSONL collectors
│   ├── doctor.py               # Hardware, swap-thrashing & multi-runtime preflight
│   ├── setup_env.py            # Selectable env/plugin deployer & local Git repo scanner
│   ├── init_project.py         # Per-repo routing rules & ignore file bootstrapper
│   ├── benchmark.py            # Live tok/s & Metal GPU offload benchmarker + presets
│   ├── dashboard.py            # Self-contained HTML/SVG gauge cockpit
│   ├── db.py                   # SQLite WAL telemetry ledger (~/.tokencraft/telemetry.db)
│   └── mcp_server.py           # SEP-1865 MCP App server for Antigravity
├── macos_hud/                  # Native SwiftUI MenuBarExtra app (TokenCraft.app)
├── scripts/                    # build_app.sh, package_dmg.sh, generate_icon.py
├── templates/                  # Bundled agy-local runner template
├── integrations/               # OpenCode v2 telemetry plugin
├── extensions/vscode/          # VS Code extension scaffold
├── visualizer_app/             # Rust ratatui terminal telemetry viewer
└── docs/screenshots/           # App screenshots
```

---

## Tests

```bash
PYTHONPATH=. .venv/bin/pytest tests/test_collectors.py tests/test_audit.py tests/test_setup_env.py tests/test_dashboard.py tests/test_mcp_server.py tests/test_hybrid_preflight.py
```

---

## Support & License

Licensed under the [MIT License](LICENSE).

If TokenCraft saves you quota and time, consider supporting development on [GitHub Sponsors](https://github.com/sponsors/KernelJock).
