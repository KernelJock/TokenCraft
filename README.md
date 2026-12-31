# TokenCraft ⚡

[![CI](https://github.com/KernelJock/TokenCraft/actions/workflows/ci.yml/badge.svg)](https://github.com/KernelJock/TokenCraft/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/KernelJock/TokenCraft)](https://github.com/KernelJock/TokenCraft/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Sponsor](https://img.shields.io/badge/Sponsor-KernelJock-ea4aaa?logo=github-sponsors)](https://github.com/sponsors/KernelJock)

**Stop burning cloud AI quotas on noisy logs, bloated context, and tasks your Mac can run for free.**

TokenCraft is a native **macOS menu bar cockpit & automated hybrid environment optimizer**. It tunes your Mac for fast local AI, wires your favorite IDEs in one click, and gives you live visibility into every token saved across cloud and local models.

**100% local · Zero telemetry leaves your Mac.**

---

## Why Developers Use TokenCraft

Most AI coding setups waste a significant share of their token budget before writing a single line of code—reading giant build logs, scanning irrelevant folders, and sending simple fixes to paid cloud models when your Mac's GPU is sitting idle.

TokenCraft fixes that automatically:

- **One-Click Hybrid Environment Setup** — Detects your Mac's Unified Memory, configures Ollama / LM Studio / Apple MLX so models stay 100% on GPU (no slow CPU swap), and wires your IDEs (**Antigravity**, **Claude Code**, **Cursor**, **Windsurf**, **OpenCode**, **Zed**, **VS Code**, and **Continue.dev for JetBrains**).
- **Automated RTK Setup (*"A Diet for Your Terminal Logs"*)** — **RTK (Rust Token Killer)** sits between your shell and your AI assistant, automatically stripping repetitive `git`, `cargo`, `pytest`, and build noise before it hits your context window (observed ~64% CLI output reduction via `rtk gain` in our own runs) without hiding real errors.
- **Automated Graphify Setup (*"A GPS Map of Your Codebase"*)** — Instead of forcing your AI to read dozens of files just to understand how your project connects, **Graphify** builds a lightweight structural map of your code so agents jump straight to the right functions in a fraction of the tokens.
- **Smart Repo Routing Rules** — Scans your local Git repositories, flags any missing setup, and deploys routing & ignore rules (`GEMINI.md`, `.cursor/rules/tokencraft.mdc`, `.windsurfrules`, `.geminiignore`, `.cursorignore`) so simple edits stay local and complex architecture goes to the cloud.
- **Live Menu Bar Gauges & Alerts** — Track **Cache Hit Efficiency**, **Local GPU Offload**, **RTK Savings**, **Estimated Cost Saved**, and **Context Bloat `/compact` nudges** right from your toolbar.

---

## Screenshots

| Live Metrics & Swift Charts | One-Click Setup & IDE Wiring | Local Git Repo Routing Rules |
|---|---|---|
| ![TokenCraft Metrics](docs/screenshots/metrics.png) | ![TokenCraft Setup](docs/screenshots/setup.png) | ![TokenCraft Agent Rules](docs/screenshots/agent-rules.png) |

---

## What’s Inside the Cockpit

### 📊 Live Telemetry & Cost Savings
- **Toolbar Readout**: Live combined token savings `%` right in your macOS menu bar.
- **Circular Gauges & Trends**: Track **Cache Hit**, **Local Offload**, and **Local + RTK** across `Session`, `Today`, `7d`, `30d`, and `All`, plus a **Token Usage Trend** chart and **Compute Breakdown**.
- **Multi-Client Tracking**: Unified reporting across **Antigravity**, **Claude Code**, **OpenAI Codex CLI**, **OpenCode**, **Zed**, and local GPU runs.
- **Bloat & Missed-Offload Nudges**: Get alerted when a session grows too large (with 1-click **Copy `/compact`**) or when a workspace keeps sending local-eligible edits to the cloud.
- **Apple Silicon GPU Strip**: Live RAM vs. Safe Metal GPU Ceiling bar, **`16K` / `24K` / `32K`** context switcher, 1-click **Benchmark** (`tok/s` + GPU %), and **Unload** to reclaim ~15 GB RAM before heavy builds.

### 🛠️ Guided Setup & Auto-Wiring
- **Flags What’s Missing**: Shows `OK` vs. `MISSING` across every tool and lets you check exactly what to deploy:
  - **Ollama Metal & KV-Cache Env** (`FlashAttention`, `q8_0` KV cache, calibrated context)
  - **Calibrated Model Alias** (RAM-matched `gemma4` `16k` / `24k` / `32k` alias)
  - **RTK** & **Graphify MCP** wired across Antigravity, Zed, Claude Code, Cursor, and Windsurf
  - **OpenCode**, **VS Code** (`.vsix`), **Continue.dev** (JetBrains & VS Code), and **Global Routing Rules**
  - **Database Maintenance**: Export telemetry to CSV or prune events older than 90 days.

---

## Quickstart

### Download macOS App (Apple Silicon)
Download the latest signed and notarized installer from **[GitHub Releases](https://github.com/KernelJock/TokenCraft/releases/latest)**:

1. Download **`TokenCraft-0.2.0-arm64.dmg`**.
2. Open the DMG and drag **`TokenCraft.app`** into **Applications**.
3. Launch **TokenCraft** from Applications (macOS 14+ on Apple Silicon).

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
| `tokencraft audit [--window session\|today\|7d\|30d\|all] [--json]` | Audits Cloud vs. Local + RTK usage, cache hit rate, bloat alerts, and per-repo breakdown |
| `tokencraft setup [--targets ...] [--dry-run] [--json]` | Inspects or deploys environment tuning, IDE plugins, `rtk`, `graphify-mcp`, and global routing rules |
| `tokencraft init [path] [--dry-run] [--skip-graphify] [--json]` | Deploys routing rules, ignore files, and `rust-fixer` subagent into a repository |
| `tokencraft scan-repos [--json]` | Scans local developer folders for Git repos missing routing rules or code graphs |
| `tokencraft build-graph [path] [--json]` | Builds or updates a repo's Graphify structural map |
| `tokencraft benchmark [--json]` | Measures live `tok/s` and Metal GPU offload % on Ollama, LM Studio, or Apple MLX |
| `tokencraft set-ctx <16k\|24k\|32k> [--json]` | Switches calibrated context preset in `agy-local` and `launchctl` |
| `tokencraft unload [--json]` | Unloads resident Ollama model to immediately free Unified Memory |
| `tokencraft db-maint [--export out.csv] [--prune-days 90]` | Exports SQLite telemetry to CSV or prunes old events |
| `tokencraft dashboard [--window ...]` | Generates standalone HTML/SVG gauge cockpit |

---

## Repository Layout

```text
TokenCraft/
├── bin/tokencraft              # Executable CLI entrypoint
├── tokencraft/                 # Python telemetry, setup, benchmark, MCP & dashboard engine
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

If TokenCraft saves you quota and time, consider supporting development on [GitHub Sponsors](https://github.com/sponsors/KernelJock).
