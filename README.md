# TokenCraft ⚡

[![CI](https://github.com/KernelJock/TokenCraft/actions/workflows/ci.yml/badge.svg)](https://github.com/KernelJock/TokenCraft/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/KernelJock/TokenCraft)](https://github.com/KernelJock/TokenCraft/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Sponsor](https://img.shields.io/badge/Sponsor-KernelJock-ea4aaa?logo=github-sponsors)](https://github.com/sponsors/KernelJock)

**Configure a fast, token-efficient hybrid AI coding environment on your Mac in minutes—not hours.**

Wiring **RTK**, **Graphify MCP**, calibrated **Apple Silicon GPU** settings, and per-repo routing rules across half a dozen AI editors is tedious, brittle, and easy to miss. TokenCraft automates the entire setup from your macOS menu bar, detects every missing piece across your tools and Git repos, and then gives you live telemetry to prove what your setup is actually saving.

**100% local · Zero telemetry leaves your Mac.**

---

## Screenshots

| One-Click Setup & IDE Wiring | Repo Routing & Graphify Rules | Live Savings & Telemetry |
|---|---|---|
| ![TokenCraft Setup](docs/screenshots/setup.png) | ![TokenCraft Agent Rules](docs/screenshots/agent-rules.png) | ![TokenCraft Metrics](docs/screenshots/metrics.png) |

---

## Configure Your Entire AI Dev Stack in One Click

Most developers don't hit AI quota limits because their prompts are bad—they hit them because their **environment** leaks tokens on every command and file read. TokenCraft checks what's `OK` vs. `MISSING` and wires the hard parts automatically:

### 1. Automated RTK Setup — *Trim Terminal Noise Before It Hits Context*
Every `git status`, `cargo build`, `pytest`, or compiler run dumps repetitive boilerplate straight into your model's context window. **RTK (Rust Token Killer)** sits between your shell and your AI assistant to strip that noise before the model ever sees it—keeping real errors intact (observed ~64% CLI output reduction via `rtk gain` in our own runs).
- **What TokenCraft handles:** Detects whether RTK is installed and wired, then configures it across your supported editors and hooks automatically—no manual shell wrappers or per-IDE config hunting.

### 2. Automated Graphify Setup — *Give Agents a Structural Map of Your Codebase*
Without a code graph, coding agents burn tens of thousands of tokens opening file after file just to trace callers, imports, and side effects. **Graphify** builds a lightweight structural graph of each repository so agents jump straight to the relevant functions and dependencies.
- **What TokenCraft handles:** Wires the **Graphify MCP** server across **Antigravity**, **Claude Code**, **Cursor**, **Windsurf**, and **Zed**, scans your local developer folders for Git repos missing a graph, and lets you build or update any repo's structural map in one click (`tokencraft build-graph`).

### 3. Apple Silicon GPU & Local Runtime Calibration
Running local models on macOS defaults often spills layers onto CPU swap or wastes Unified Memory—turning "free local edits" into a sluggish slog.
- **What TokenCraft handles:**
  - Detects your Mac's **Unified Memory** and calculates a safe **Metal GPU ceiling**.
  - Configures **Ollama Metal & KV-Cache tuning** (`FlashAttention`, `q8_0` KV cache, and RAM-matched context presets: **`16K` / `24K` / `32K`**).
  - Creates calibrated local model aliases (e.g., RAM-matched `gemma4` `16k` / `24k` / `32k`) so models stay 100% on GPU.
  - Gives you 1-click **Benchmark** (`tok/s` + GPU %) and **Unload** controls to reclaim ~15 GB RAM before heavy builds.

### 4. Multi-IDE Wiring & Smart Per-Repo Routing Rules
Stop copying dotfiles between repos or guessing which editor has the right rules enabled.
- **Global IDE & tool wiring:** Flags `OK` vs. `MISSING` and deploys setup for **Antigravity**, **Claude Code**, **Cursor**, **Windsurf**, **OpenCode**, **Zed**, **VS Code** (`.vsix`), **Continue.dev** (JetBrains & VS Code), and global routing rules.
- **Automatic repo discovery & dotfiles:** Scans your local Git repositories, flags missing setup, and deploys routing & ignore rules (`GEMINI.md`, `.cursor/rules/tokencraft.mdc`, `.windsurfrules`, `.geminiignore`, `.cursorignore`) plus an optional `rust-fixer` subagent—so quick single-file fixes stay local and complex architecture goes to the cloud.
- **Non-destructive & append-only:** Checks existing files first, appends only missing rules/patterns, never overwrites your existing customizations, and supports dry-run **Preview** (`tokencraft init --dry-run`) before writing anything.

---

## Then Measure & Verify the Payoff (Live Menu Bar Telemetry)

Once your environment is tuned and wired, TokenCraft stays quietly in your menu bar so you can verify it's actually working—no dashboards to spin up, no cloud accounts required:

- **Toolbar Savings Readout:** Live combined token savings `%` right in your macOS menu bar.
- **Proof Across Every Dimension:** Circular gauges and trends for **Cache Hit Efficiency**, **Local GPU Offload**, and **Local + RTK** across `Session`, `Today`, `7d`, `30d`, and `All`, plus a **Token Usage Trend** chart and **Compute Breakdown**.
- **Multi-Client Visibility:** Unified local reporting across **Antigravity**, **Claude Code**, **OpenAI Codex CLI**, **OpenCode**, **Zed**, and local GPU runs.
- **Actionable Nudges:** Alerts when a session grows bloated (with 1-click **Copy `/compact`**) or when a workspace keeps sending local-eligible edits to paid cloud models.
- **Local SQLite Ownership:** Stored strictly in `~/.tokencraft/telemetry.db` with built-in CSV export and 90-day pruning.

---

## Quickstart

### Download macOS App (Apple Silicon)
Download the latest signed and notarized installer from **[GitHub Releases](https://github.com/KernelJock/TokenCraft/releases/latest)**:

1. Download **`TokenCraft-0.2.0-arm64.dmg`**.
2. Open the DMG and drag **`TokenCraft.app`** into **Applications**.
3. Launch **TokenCraft** from Applications (macOS 14+ on Apple Silicon), open the **Setup** tab, and deploy what's marked `MISSING`.

### Build & Run from Source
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
ln -sf "$(pwd)/bin/tokencraft" ~/.local/bin/tokencraft
```

| Command | What It Does |
|---|---|
| `tokencraft doctor [--json]` | Audits Apple Silicon RAM, Metal ceiling, Ollama/LM Studio/MLX, `rtk`, `graphify`, editors, and swap health |
| `tokencraft setup [--targets ...] [--dry-run] [--json]` | Inspects or deploys environment tuning, IDE plugins, `rtk`, `graphify-mcp`, and global routing rules |
| `tokencraft scan-repos [--json]` | Scans local developer folders for Git repos missing routing rules or Graphify code graphs |
| `tokencraft init [path] [--dry-run] [--skip-graphify] [--json]` | Deploys routing rules, ignore files, and `rust-fixer` subagent into a repository |
| `tokencraft build-graph [path] [--json]` | Builds or updates a repo's Graphify structural map |
| `tokencraft benchmark [--json]` | Measures live `tok/s` and Metal GPU offload % on Ollama, LM Studio, or Apple MLX |
| `tokencraft set-ctx <16k\|24k\|32k> [--json]` | Switches calibrated context preset in `agy-local` and `launchctl` |
| `tokencraft unload [--json]` | Unloads resident Ollama model to immediately free Unified Memory |
| `tokencraft audit [--window session\|today\|7d\|30d\|all] [--json]` | Audits Cloud vs. Local + RTK usage, cache hit rate, bloat alerts, and per-repo breakdown |
| `tokencraft dashboard [--window ...]` | Generates standalone HTML/SVG gauge cockpit |
| `tokencraft db-maint [--export out.csv] [--prune-days 90]` | Exports SQLite telemetry to CSV or prunes old events |

---

## Repository Layout

```text
TokenCraft/
├── bin/tokencraft              # Executable CLI entrypoint
├── tokencraft/                 # Python setup, benchmark, MCP, telemetry & dashboard engine
├── macos_hud/                  # Native SwiftUI MenuBarExtra app (TokenCraft.app)
├── scripts/                    # build_app.sh, package_dmg.sh, package_vsix.sh, generate_icon.py
├── templates/                  # Bundled agy-local runner template
├── integrations/               # OpenCode v2 telemetry plugin
├── extensions/vscode/          # VS Code extension
├── visualizer_app/             # Rust ratatui terminal telemetry viewer
└── docs/screenshots/           # App screenshots
```

---

## Support & License

Licensed under the [MIT License](LICENSE).

If TokenCraft saves you setup headaches, cloud quota, or time, consider supporting development on [GitHub Sponsors](https://github.com/sponsors/KernelJock).
