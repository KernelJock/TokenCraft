# TokenCraft ⚡

[![CI](https://github.com/KernelJock/TokenCraft/actions/workflows/ci.yml/badge.svg)](https://github.com/KernelJock/TokenCraft/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/KernelJock/TokenCraft)](https://github.com/KernelJock/TokenCraft/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Sponsor](https://img.shields.io/badge/Sponsor-KernelJock-ea4aaa?logo=github-sponsors)](https://github.com/sponsors/KernelJock)

**Configure a fast, token-efficient hybrid AI coding environment on your Mac in minutes—not hours.**

Wiring **RTK**, **Graphify MCP**, **`llmfit`**, **`ast-grep` / `rg` / `fd`**, calibrated **Apple Silicon GPU** settings (**Ollama / Apple MLX**), and per-repo routing rules across half a dozen AI editors is tedious, brittle, and easy to miss. TokenCraft automates the entire open-source, local-first stack from your macOS menu bar, detects every missing piece across your tools and Git repos, and then gives you live telemetry to prove what your setup is actually saving.

**100% local · Zero telemetry leaves your Mac.**

---

## Why TokenCraft Exists

- **Unifies fragmented CLI silos:** RTK, Graphify, `llmfit`, `ast-grep`, Ollama, and Apple MLX are built by separate authors—and every AI editor uses its own config format and rules file. TokenCraft is the single cross-editor glue across **12 editors & AI clients** (including **Xcode**, **Antigravity**, **Claude Code**, **Claude Desktop**, **Codex CLI**, **Cursor**, **Windsurf**, **Zed**, **OpenCode**, **Gemini CLI**, **VS Code Native MCP**, and **Continue.dev**).
- **Not a cloud proxy:** Most AI cost and telemetry tools sit in the middle of your traffic, ask for API keys, and charge per seat. TokenCraft runs 100% locally on your Mac—no proxy, no accounts, no API keys, zero telemetry.
- **Hardware-aware routing:** Connects your Apple Silicon Unified Memory, Metal GPU ceiling, KV-cache tuning, and active local model directly to how aggressively your editors route edits locally (**`Conservative ≤2`**, **`Balanced ≤3`**, **`Aggressive ≤6`**) vs. cloud.

---

## Screenshots

| One-Click Setup & IDE Wiring | Models & Runtimes (`llmfit`) | Repo Routing & Graphify Rules | Live Savings & Telemetry |
|---|---|---|---|
| ![TokenCraft Setup](docs/screenshots/setup.png) | ![TokenCraft Models](docs/screenshots/models.png) | ![TokenCraft Agent Rules](docs/screenshots/agent-rules.png) | ![TokenCraft Metrics](docs/screenshots/metrics.png) |

---

## Configure Your Entire AI Dev Stack in One Click

Most developers don't hit AI quota limits because their prompts are bad—they hit them because their **environment** leaks tokens on every command and file read. TokenCraft checks what's `OK` vs. `MISSING` and wires the hard parts automatically:

### 1. Automated RTK Setup — *Trim Terminal Noise Before It Hits Context*
Every `git status`, `cargo build`, `pytest`, or compiler run dumps repetitive boilerplate straight into your model's context window. **RTK (Rust Token Killer)** sits between your shell and your AI assistant to strip that noise before the model ever sees it—keeping real errors intact (observed ~64% CLI output reduction via `rtk gain` in our own runs).
- **What TokenCraft handles:** Detects whether RTK is installed and wired, then configures it across your supported editors and hooks automatically—no manual shell wrappers or per-IDE config hunting.

### 2. Automated Graphify & Context Mode MCP — *Code Maps + Tool-Output Diet*
Without a code graph, coding agents burn tens of thousands of tokens opening file after file just to trace callers, imports, and side effects. **Graphify** builds a lightweight structural graph of each repository so agents jump straight to the relevant functions—and non-blocking **`post-commit` / `post-checkout` Git hooks** keep it fresh automatically (with an orange **`Stale`** badge + 1-click **Update** fallback in the **Rules** tab).
- **What TokenCraft handles:** Wires **Graphify MCP** across **Antigravity**, **Claude Code**, **Cursor**, **Windsurf**, and **Zed**, scans your local Git repos, and lets you build or update any repo's structural map in one click (`tokencraft build-graph`).
- **Context Mode MCP (`mksglu/context-mode`, optional):** Model-agnostic local SQLite FTS5 layer that sandboxes large MCP/JSON/HTML payloads so tool outputs never choke your context window—wired non-destructively across **Antigravity**, **Claude Code**, **Cursor**, **Windsurf**, **Gemini CLI**, **VS Code**, and **Zed**.

### 3. Model-to-RAM Matching & Apple Silicon GPU Calibration (`llmfit` + Ollama / MLX)
Running local models on macOS defaults often spills layers onto CPU swap or wastes Unified Memory—turning "free local edits" into a sluggish slog.
- **What TokenCraft handles:**
  - Integrates **`llmfit`** (when installed) to query community-maintained coding LLM recommendations tailored to your Mac's Unified Memory—with a cached, offline-capable catalog fallback.
  - Detects your Mac's **Unified Memory** and calculates a safe **Metal GPU ceiling**.
  - Configures **Ollama Metal & KV-Cache tuning** (`FlashAttention`, `q8_0` KV cache, and RAM-matched context presets: **`16K` / `24K` / `32K`**) and auto-detects **Apple MLX (`mlx-lm`)**, **`llama.cpp` (`llama-server`)**, **LM Studio**, and **Docker Model Runner** (`:12434`).
  - Gives you 1-click **Benchmark** (`tok/s` + GPU %) and **Unload** controls to reclaim ~15 GB RAM before heavy builds.

### 4. Structural Search (`ast-grep`, `ripgrep`, `fd`), Multi-IDE Wiring & Routing Profiles
Stop copying dotfiles between repos or letting agents read 15 files just to locate one function.
- **Structural search tools:** Checks for **`ast-grep` (`sg`)**, **`ripgrep` (`rg`)**, and **`fd`** and gives 1-click `brew install` setup so agents locate exact AST patterns and symbols in a single call.
- **3-tier routing aggressiveness:** Switch between **`Conservative (≤2 files)`**, **`Balanced (≤3 files)`**, and **`Aggressive (≤6 files)`**—auto-recommended from your Mac's RAM, loaded model size, coding-model specialization, context window, and live Metal swap health.
- **Global IDE & tool wiring (declarative registry):** Flags `OK` vs. `MISSING` and tracks **12 editors & AI clients** in [tokencraft/ide_registry.json](tokencraft/ide_registry.json)—**Xcode** (`AGENTS.md` + `xcrun mcpbridge`), **Antigravity**, **Claude Code**, **Claude Desktop**, **OpenAI Codex CLI**, **Cursor**, **Windsurf**, **Zed**, **OpenCode**, **Gemini CLI**, **VS Code Native MCP**, and **Continue.dev (JetBrains)**. Adding a new editor or updating a config path is a tiny JSON PR, backed by a weekly upstream drift-check workflow.
- **Automatic repo discovery & dotfiles:** Scans your local Git repositories (works with **GitHub**, **GitLab**, **Bitbucket**, **Codeberg**, or purely local repos—no GitHub account required), flags missing setup, and deploys routing & ignore rules (**`AGENTS.md`**, **`CLAUDE.md`**, `GEMINI.md`, `.cursor/rules/tokencraft.mdc`, `.windsurfrules`, `.geminiignore`, `.cursorignore`) plus an optional `rust-fixer` subagent.
- **Safety & rollback built in for vibe coders:** Optional **`PreToolUse` Safety Guard Hook** blocks catastrophic commands (`rm -rf ~`, `git push --force`, `git reset --hard`, `git clean -fd`, `DROP DATABASE`). Includes 1-click **`Checkpoint`** (local commit before big prompts), 1-click **`Initialize Git`** for plain folders, and 1-click **`Update Stack`** (`brew`/`uv` upgrades + registry refresh).
- **Non-destructive & append-only:** Checks existing files first, wraps TokenCraft's routing section in markers (`<!-- tokencraft:routing:start -->` … `<!-- tokencraft:routing:end -->`) so switching presets never touches your custom rules, and supports dry-run **Preview** (`tokencraft init --dry-run`) before writing anything.

---

## Then Measure & Verify the Payoff (Live Menu Bar Telemetry)

Once your environment is tuned and wired, TokenCraft stays quietly in your menu bar so you can verify it's actually working—no dashboards to spin up, no cloud accounts required:

- **Toolbar Savings Readout:** Live combined token savings `%` right in your macOS menu bar.
- **Proof Across Every Dimension:** Circular gauges and trends for **Cache Hit Efficiency**, **Local GPU Offload**, and **Local + RTK** across `Session`, `Today`, `7d`, `30d`, and `All`, plus a **Token Usage Trend** chart and **Compute Breakdown**.
- **Multi-Client Visibility:** Unified local reporting across **Antigravity**, **Claude Code**, **OpenAI Codex CLI**, **OpenCode**, **Zed**, and local GPU runs.
- **Actionable Nudges & Startup Context Tax Audit:** Alerts when a session grows bloated (with 1-click **Copy `/compact`**), when a workspace keeps sending local-eligible edits to paid cloud models, or when your **Startup Context Tax** (enabled MCP schemas + rule files charged on every turn) gets `heavy` (`>=8K` tokens/turn).
- **Direct In-App Updates:** Checks GitHub Releases and downloads + mounts the latest signed `.dmg` straight to `~/Downloads/`.
- **Local SQLite Ownership:** Stored strictly in `~/.tokencraft/telemetry.db` with built-in CSV export and 90-day pruning.

---

## Quickstart

### Download macOS App (Apple Silicon)
Download the latest signed and notarized installer from **[GitHub Releases](https://github.com/KernelJock/TokenCraft/releases/latest)**:

1. Download **`TokenCraft-0.4.0-arm64.dmg`**.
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
| `tokencraft set-routing <conservative\|balanced\|aggressive> [--json]` | Switches local-vs-cloud routing aggressiveness (`≤2` / `≤3` / `≤6` files) |
| `tokencraft models [--refresh] [--json]` | Recommends coding LLMs for your Mac RAM via `llmfit` (or cached catalog) |
| `tokencraft unload [--json]` | Unloads resident Ollama model to immediately free Unified Memory |
| `tokencraft audit [--window session\|today\|7d\|30d\|all] [--json]` | Audits Cloud vs. Local + RTK usage, cache hit rate, bloat alerts, and per-repo breakdown |
| `tokencraft dashboard [--window ...]` | Generates standalone HTML/SVG gauge cockpit |
| `tokencraft checkpoint [path] [--message "..."] [--json]` | Creates a local git checkpoint commit (no push) before big AI prompts |
| `tokencraft git-init [path] [--json]` | Initializes a local Git repository in a plain folder (no GitHub account needed) |
| `tokencraft update-tools [--dry-run] [--json]` | Refreshes `models_catalog.json` / `ide_registry.json` and upgrades installed `brew`/`uv` tools |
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
