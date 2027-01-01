# <img src="website/assets/icon.png" alt="TokenWhack" width="28" align="absmiddle" /> TokenWhack

[![CI](https://github.com/TheronSmash/TokenWhack/actions/workflows/ci.yml/badge.svg)](https://github.com/TheronSmash/TokenWhack/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/TheronSmash/TokenWhack)](https://github.com/TheronSmash/TokenWhack/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Sponsor](https://img.shields.io/badge/Sponsor-TheronSmash-ea4aaa?logo=github-sponsors)](https://github.com/sponsors/TheronSmash)

**Configure a fast, token-efficient hybrid AI coding environment on your Mac in minutes—not hours.**

Wiring **RTK**, **Graphify MCP**, **`llmfit`**, **`ast-grep` / `rg` / `fd`**, calibrated **Apple Silicon GPU** settings (**Ollama / Apple MLX**), and per-repo routing rules across half a dozen AI editors is tedious, brittle, and easy to miss. TokenWhack automates the entire open-source, local-first stack from your macOS menu bar, detects every missing piece across your tools and Git repos, and then gives you live telemetry to prove what your setup is actually saving.

**100% local · Zero telemetry leaves your Mac.** · **[Stack Guide &amp; Docs](https://theronsmash.github.io/TokenWhack/docs/)** · **[Roadmap](ROADMAP.md)**

---

## Why TokenWhack Exists

- **Unifies fragmented CLI silos:** RTK, Graphify, `llmfit`, `ast-grep`, Ollama, and Apple MLX are built by separate authors—and every AI editor uses its own config format and rules file. TokenWhack is the single cross-editor glue across **12 editors & AI clients** (including **Xcode**, **Antigravity**, **Claude Code**, **Claude Desktop**, **Codex CLI**, **Cursor**, **Windsurf**, **Zed**, **OpenCode**, **Gemini CLI**, **VS Code Native MCP**, and **Continue.dev**).
- **Not a cloud proxy:** Most AI cost and telemetry tools sit in the middle of your traffic, ask for API keys, and charge per seat. TokenWhack runs 100% locally on your Mac—no proxy, no accounts, no API keys, zero telemetry.
- **Hardware-aware routing:** Connects your Apple Silicon Unified Memory, Metal GPU ceiling, KV-cache tuning, and active local model directly to how aggressively your editors route edits locally (**`Conservative ≤2`**, **`Balanced ≤3`**, **`Aggressive ≤6`**) vs. cloud.

---

## Screenshots

| One-Click Setup & IDE Wiring | Models & Runtimes (`llmfit`) | Repo Routing & Graphify Rules | Live Savings & Telemetry |
|---|---|---|---|
| ![TokenWhack Setup](docs/screenshots/setup.png) | ![TokenWhack Models](docs/screenshots/models.png) | ![TokenWhack Agent Rules](docs/screenshots/agent-rules.png) | ![TokenWhack Metrics](docs/screenshots/metrics.png) |

---

## Configure Your Entire AI Dev Stack in One Click

Most developers don't hit AI quota limits because their prompts are bad—they hit them because their **environment** leaks tokens on every command and file read. TokenWhack checks what's `OK` vs. `MISSING` and wires the hard parts automatically:

### 1. Automated RTK Setup — *Trim Terminal Noise Before It Hits Context*
Every `git status`, `cargo build`, `pytest`, or compiler run dumps repetitive boilerplate straight into your model's context window. **RTK (Rust Token Killer)** sits between your shell and your AI assistant to strip that noise before the model ever sees it—keeping real errors intact (measured **72.8%** CLI output reduction across 542 real commands via `rtk gain`: `217.0K` → `59.9K` tokens).
- **What TokenWhack handles:** Detects whether RTK is installed and wired, then configures it across your supported editors and hooks automatically. If **RTK v0.30+** runs `rtk-proxy` (or if **LiteLLM**, **Claude Code Router**, or a custom gateway is active), `tokenwhack doctor` flags it and reads RTK's native JSON ledger (`rtk gain --all --format json`) instead of competing at the proxy layer.

### 2. Automated Graphify & Context Mode MCP — *Code Maps + Tool-Output Diet*
Without a code graph, coding agents burn tens of thousands of tokens opening file after file just to trace callers, imports, and side effects. **Graphify** builds a lightweight structural graph of each repository so agents jump straight to the relevant functions—and non-blocking **`post-commit` / `post-checkout` Git hooks** keep it fresh automatically (with an orange **`Stale`** badge + 1-click **Update** fallback in the **Rules** tab).
- **What TokenWhack handles:** Wires **Graphify MCP** across **Antigravity**, **Claude Code**, **Cursor**, **Windsurf**, and **Zed**, scans your local Git repos, and lets you build or update any repo's structural map in one click (`tokenwhack build-graph`).
- **Context Mode MCP (`mksglu/context-mode`, optional):** Model-agnostic local SQLite FTS5 layer that sandboxes large MCP/JSON/HTML payloads so tool outputs never choke your context window—wired non-destructively across **Antigravity**, **Claude Code**, **Cursor**, **Windsurf**, **Gemini CLI**, **VS Code**, and **Zed**.

### 3. Model-to-RAM Matching & Apple Silicon GPU Calibration (`llmfit` + Ollama / MLX)
Running local models on macOS defaults often spills layers onto CPU swap or wastes Unified Memory—turning "free local edits" into a sluggish slog.
- **What TokenWhack handles:**
  - Integrates **`llmfit`** (when installed) to query community-maintained coding LLM recommendations tailored to your Mac's Unified Memory—with a cached, offline-capable catalog fallback.
  - Detects your Mac's **Unified Memory** and calculates a safe **Metal GPU ceiling**.
  - Configures **Ollama Metal & KV-Cache tuning** (`FlashAttention`, `q8_0` KV cache, and RAM-matched context presets: **`16K` / `24K` / `32K`**), **first-class Apple MLX (`mlx_lm.server`) calibration** (`--max-kv-size`, `--kv-bits 8`, optional LaunchAgent plist), and auto-detects **`llama.cpp` (`llama-server`)**, **LM Studio**, and **Docker Model Runner** (`:12434`).
  - **Auto-Free GPU Memory (no slowdowns):** Automatically unloads competing local AI apps (**Ollama**, **LM Studio**, **MLX**, and **oMLX**) before starting a new one so your Mac doesn't swap or stutter.
  - **Apple MLX & oMLX Tuning + Port Guard:** Generates ready-to-run `mlx_lm.server` (`--max-kv-size`, `--kv-bits 8`, `--prompt-cache-bytes`) or `oMLX` commands, switches ports automatically if `:8080` is busy, and offers a background LaunchAgent (`tokenwhack mlx-serve --service start|stop|status`).
  - **Local Embeddings (`nomic-embed-text`):** Optional tiny local helper model (~275 MB) pinned alongside your main coding AI (`OLLAMA_MAX_LOADED_MODELS=2`) and wired into **Continue.dev** and **OpenCode** so code indexing stays 100% local (override with `TOKENWHACK_EMBED_MODEL=snowflake-arctic-embed2` or `bge-m3`).
  - Gives you 1-click **Benchmark** (`tok/s` + GPU %), **Free GPU**, and **Unload** controls to reclaim ~15 GB RAM before heavy builds.

#### Auto-Tuned Apple Silicon Tier Defaults

| Unified Memory Tier | Recommended Model Class | Safe `num_ctx` / MLX KV | Routing Preset |
|---|---|---|---|
| **16–18 GB (M1–M4)** | `qwen2.5-coder:7b` / `gemma4-9b-16k` | `16K` (`q8_0` / 8-bit) | Conservative (`≤2 files`) |
| **24–36 GB (M3/M4/M5 Pro)** | `gemma4:26b-a4b-it-qat` / `qwen3-coder:30b` (MoE; `qwen2.5-coder:32b` dense on 36 GB+) | `24K` (`q8_0` / 8-bit) | Balanced (`≤3 files`) |
| **64 GB+ (Max / Ultra)** | `qwen2.5-coder:32b` (Q8) / `devstral:24b` / `llama3.3:70b` | `32K–64K` (`q8_0` / 8-bit) | Aggressive (`≤6 files`) |

### 4. Structural Search (`ast-grep`, `ripgrep`, `fd`), Multi-IDE Wiring & Routing Profiles
Stop copying dotfiles between repos or letting agents read 15 files just to locate one function.
- **Structural search tools:** Checks for **`ast-grep` (`sg`)**, **`ripgrep` (`rg`)**, and **`fd`** and gives 1-click `brew install` setup so agents locate exact AST patterns and symbols in a single call.
- **3-tier routing aggressiveness:** Switch between **`Conservative (≤2 files)`**, **`Balanced (≤3 files)`**, and **`Aggressive (≤6 files)`**—auto-recommended from your Mac's RAM, loaded model size, coding-model specialization, context window, and live Metal swap health.
- **Global IDE & tool wiring (declarative registry):** Flags `OK` vs. `MISSING` and tracks **12 editors & AI clients** in [tokenwhack/ide_registry.json](tokenwhack/ide_registry.json)—**Xcode** (`AGENTS.md` + `xcrun mcpbridge`), **Antigravity**, **Claude Code**, **Claude Desktop**, **OpenAI Codex CLI**, **Cursor**, **Windsurf**, **Zed**, **OpenCode**, **Gemini CLI**, **VS Code Native MCP**, and **Continue.dev (JetBrains)**. Adding a new editor or updating a config path is a tiny JSON PR, backed by a weekly upstream drift-check workflow.
- **Automatic repo discovery & dotfiles:** Scans your local Git repositories (works with **GitHub**, **GitLab**, **Bitbucket**, **Codeberg**, or purely local repos—no GitHub account required), flags missing setup, and deploys routing & ignore rules (**`AGENTS.md`**, **`CLAUDE.md`**, `GEMINI.md`, `.cursor/rules/tokenwhack.mdc`, `.windsurfrules`, `.geminiignore`, `.cursorignore`) plus an optional `rust-fixer` subagent.
- **Safety & rollback built in for vibe coders:** Optional **`PreToolUse` Safety Guard Hook** blocks catastrophic commands (`rm -rf ~`, `git push --force`, `git reset --hard`, `git clean -fd`, `DROP DATABASE`). Includes 1-click **`Checkpoint`** (local commit before big prompts), 1-click **`Initialize Git`** for plain folders, and 1-click **`Update Stack`** (`brew`/`uv` upgrades + registry refresh).
- **Craft Anything (`storytold/craft-anything`) support (ArtCraft-gated):** Only activates when ArtCraft / Craft Anything is installed on your Mac—automatically symlinks the bundled `craft-anything-cli` into `~/.local/bin`, detects `craft.json` workspaces, appends a **Study → Build → Check** routing directive to `AGENTS.md` / `CLAUDE.md`, flags Deep mode (`--all-tools`) MCP schema bloat in the Startup Tax inspector, and reminds users that `claude -p --strict-mcp-config` isolates MCP servers unless Graphify or `context-mode` are explicitly bridged.
- **Live Usage Tracking (Local OpenTelemetry, `127.0.0.1`):** Zero-dependency stdlib OTLP/HTTP JSON receiver bound strictly to `127.0.0.1:4318` (auto-falls back to `14318` if busy). Normalizes `gen_ai.*`, OpenInference, and OpenLLMetry spans with prompts stripped locally (`OTEL_LOG_USER_PROMPTS=0`), tracks orchestrator vs. subagent spend, deduplicates against JSONL scrapers, and preserves any existing custom OTel endpoint. **Bring Your Own Agent (BYOA):** run `tokenwhack otel env` (or click **Copy OTLP Env** in **Models → Advanced**) to export `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_PROTOCOL="http/json"`, and `OTEL_LOG_USER_PROMPTS="0"` for LangGraph, CrewAI, Pydantic AI, Omega, OpenAI Agents SDK, or Google ADK. Remote cloud-sandboxed agents (Codex Cloud, Claude Code Cloud) are outside local scope.
- **Runaway Loop &amp; Stall Watchdog:** Monitors active sessions on a rolling 5m window for high uncached burn (`≥150K`) or rapid turns (`≥12`) with zero Git progress (plus **3× compaction-fatigue** nudges), offering **Snooze 15m**, **Dismiss**, and 1-click hidden **Create Checkpoint** actions.
- **Local KV Cache Privacy, NVMe Cap &amp; Reload Tax:** `tokenwhack clean-cache [--dry-run]` (and **Models → Advanced → Clear Local KV Caches**) wipes on-disk `oMLX`/`mlx_lm`/`llama-server` prompt caches while strictly preserving `.gguf` weights. Adds `--disk-cache-gb` NVMe capping, RAM-tier `OLLAMA_KEEP_ALIVE` (`5m` / `15m` / `30m`), and **Cold-Reload Time (s)** in `tokenwhack benchmark`.
- **OpenRouter Server Tools &amp; Battery Guard:** Classifies OpenRouter `Tool search` as deferred, pins opt-in OpenRouter overflow to a single low-cost model (warning against fan-out tools), factors `1.25×` cache-write cost into `/compact` break-even math, notes that local RTK Bash hooks cannot trim server-side hosted tools, and warns/steps down routing on battery `<30%` or Low Power Mode.
- **In-app &amp; web end-user help:** A single declarative [tokenwhack/tools_catalog.json](tokenwhack/tools_catalog.json) powers `ⓘ` popovers on every Setup row, tooltip targets on Metrics gauges, and the [GitHub Pages Stack Guide &amp; FAQ](https://theronsmash.github.io/TokenWhack/docs/), now with crisp macOS HIG / Vorssaint-aligned typography (`≥10 pt` floor).
- **2-Attempt Local Circuit Breaker:** Routes `≤2–6` file edits locally with an automatic 2-failure escalation rule (plus **Local Escalation Waste** tracking in Metrics) so stuck local retries never bloat cloud context.
- **Idempotent &amp; Reversible:** Wraps injected rules in `tokenwhack:start/end` markers, snapshots every modified config to `~/.tokenwhack/backups/` (`tokenwhack restore --latest`), and stores Git checkpoints in hidden `refs/tokenwhack/checkpoints/*` without touching `HEAD`, `git stash`, or pre-commit hooks. Starts with a zero-mutation read-only health audit on first launch.

---

## Then Measure & Verify the Payoff (Live Menu Bar Telemetry)

Once your environment is tuned and wired, TokenWhack stays quietly in your menu bar so you can verify it's actually working—no dashboards to spin up, no cloud accounts required:

- **Toolbar Savings Readout:** Live combined token savings `%` right in your macOS menu bar.
- **Proof Across Every Dimension:** Circular gauges and trends for **Cache Hit Efficiency**, **Local GPU Offload**, and **Local + RTK** across `Session`, `Today`, `7d`, `30d`, and `All`, plus a **Token Usage Trend** chart and **Compute Breakdown**.
- **Multi-Client Visibility:** Unified local reporting across **Antigravity**, **Claude Code**, **OpenAI Codex CLI**, **OpenCode**, **Zed**, and local GPU runs.
- **Actionable Nudges & Plain-English Startup Tax / Cache-Breaker Linter:** Tells you in plain English when a chat gets bloated (1-click **Copy `/compact`**), when a rule file contains dynamic timestamps that break prompt caching, or when a `HEAVY` add-on tool (like GitHub or Playwright MCP) is adding thousands of tokens to every message—with 1-click **Turn Off** toggles (`tokenwhack toggle-mcp`).
- **Verified Local Measurements (Apple Silicon, via `rtk gain` & `tokenwhack audit --window all`):**
  - **RTK CLI output trimmed:** `217.0K` raw input → `59.9K` output tokens (**`158.0K` saved, `−72.8%`** across `542` commands; e.g., `swift build` `−83.2%`, `cargo check` `−89.0%`, `cargo test` `−91.9%` to `−99.7%`, `git commit` `−96.4%`).
  - **Prompt cache efficiency:** **`95.6%`** cache hit rate across `35` sessions (`5,128` turns; `1.06B` cached tokens reused vs. `48.8M` uncached input tokens).
  - **Local Metal GPU offload:** **`177.4K` tokens** across **`53` local runs** on `gemma4-26b-24k` at `$0` cloud API spend.
- **Direct In-App Updates:** Checks GitHub Releases and downloads + mounts the latest signed `.dmg` straight to `~/Downloads/`.
- **Local SQLite Ownership:** Stored strictly in `~/.tokenwhack/telemetry.db` with built-in CSV export and 90-day pruning.
- **How TokenWhack Measures Without a Cloud Proxy:** Reads local logs directly for **Antigravity** (`~/.gemini/antigravity/brain/*/transcript.jsonl`), **Claude Code** (`~/.claude/projects/*/*.jsonl`), **Codex CLI** (`~/.codex/sessions/*/*.jsonl`), **OpenCode** (`~/.tokenwhack/telemetry.db`), and **RTK** (`rtk gain --all --format json`). Editors without local token logs (**Xcode**, **Cursor**, **Windsurf**, **Claude Desktop**, **Continue.dev**) are clearly labeled **Setup-Only (No Token Telemetry)**.

---

## Quickstart

### Download macOS App (Apple Silicon)
Download the latest signed and notarized installer from **[GitHub Releases](https://github.com/TheronSmash/TokenWhack/releases/latest)**:

1. Download **`TokenWhack-0.8.1-arm64.dmg`**.
2. Open the DMG and drag **`TokenWhack.app`** into **Applications**.
3. Launch **TokenWhack** from Applications (macOS 14+ on Apple Silicon), open the **Setup** tab, and deploy what's marked `MISSING`.

### Build & Run from Source
Requires macOS 14+ (Apple Silicon) and Swift Command Line Tools (`xcode-select --install`):

```bash
git clone https://github.com/TheronSmash/TokenWhack.git
cd TokenWhack

# Build dist/TokenWhack.app
./scripts/build_app.sh

# Launch the menu bar app
open dist/TokenWhack.app

# Optional: create a distributable .dmg installer
./scripts/package_dmg.sh
```

### CLI Installation & Commands

```bash
ln -sf "$(pwd)/bin/tokenwhack" ~/.local/bin/tokenwhack
```

| Command | What It Does |
|---|---|
| `tokenwhack doctor [--json]` | Audits Apple Silicon RAM, Metal ceiling, Ollama/LM Studio/MLX, `rtk`, `graphify`, editors, and swap health |
| `tokenwhack setup [--targets ...] [--dry-run] [--json]` | Inspects or deploys environment tuning, IDE plugins, `rtk`, `graphify-mcp`, and global routing rules |
| `tokenwhack scan-repos [--json]` | Scans local developer folders for Git repos missing routing rules or Graphify code graphs |
| `tokenwhack init [path] [--dry-run] [--skip-graphify] [--concise-output\|--no-concise-output] [--json]` | Deploys routing rules, minimal-diff output discipline, ignore files, and `rust-fixer` subagent into a repository |
| `tokenwhack build-graph [path] [--json]` | Builds or updates a repo's Graphify structural map |
| `tokenwhack benchmark [--json]` | Measures live `tok/s` and Metal GPU offload % on Ollama, LM Studio, or Apple MLX |
| `tokenwhack set-ctx <16k\|24k\|32k> [--json]` | Switches calibrated context preset in `agy-local` and `launchctl` |
| `tokenwhack set-routing <conservative\|balanced\|aggressive> [--json]` | Switches local-vs-cloud routing aggressiveness (`≤2` / `≤3` / `≤6` files) |
| `tokenwhack models [--refresh] [--json]` | Recommends coding LLMs for your Mac RAM via `llmfit` (or cached catalog) |
| `tokenwhack unload [--json]` | Unloads resident Ollama model to immediately free Unified Memory |
| `tokenwhack preempt [--target mlx\|ollama\|all] [--dry-run] [--json]` | Unloads competing local runtimes so the active GPU engine gets full Metal headroom |
| `tokenwhack set-preempt <on\|off> [--json]` | Toggles automatic GPU memory mutual-exclusion in `~/.tokenwhack/config.json` |
| `tokenwhack mlx-serve [--profile mlx_lm\|omlx] [--service start\|stop\|status] [--ctx ...] [--kv-bits 4\|8] [--install-plist] [--dry-run] [--json]` | Builds calibrated `mlx_lm.server` / `oMLX` flags (with port guard & prompt cache) or starts/stops the LaunchAgent |
| `tokenwhack toggle-mcp --editor <id> --server <name> --disable\|--enable [--json]` | Non-destructively disables or re-enables a noisy MCP server entry |
| `tokenwhack audit [--window session\|today\|7d\|30d\|all] [--json]` | Audits Cloud vs. Local + RTK usage, cache hit rate, bloat alerts, and per-repo breakdown |
| `tokenwhack dashboard [--window ...]` | Generates standalone HTML/SVG gauge cockpit |
| `tokenwhack checkpoint [path] [--list] [--restore [ref]] [--json]` | Saves, lists, or restores detached checkpoints (`refs/tokenwhack/checkpoints/*`) with zero `git log`/stash/hook pollution |
| `tokenwhack restore [--latest \| --id <ts>] [--list] [--dry-run] [--json]` | Lists or atomically restores TokenWhack config/rule backup snapshots |
| `tokenwhack mcp-profile <minimal\|dev\|debug\|browser> [--editor <id>] [--dry-run] [--json]` | Switches eager MCP server groups per task without deleting entries |
| `tokenwhack set-cloud-overflow <on\|off> [--json]` | Toggles opt-in cheap cloud overflow during local Metal queue congestion (default `off`) |
| `tokenwhack clean-cache [--dry-run] [--json]` | Clears on-disk `oMLX`/`mlx_lm`/`llama-server` KV/prompt caches while preserving `.gguf` weights |
| `tokenwhack set-battery-guard <on\|off> [--json]` | Steps down local routing by one tier on battery `<30%` or Low Power Mode |
| `tokenwhack otel <enable\|disable\|status\|serve\|env> [--dry-run] [--port 4318] [--json]` | Manages the localhost-only (`127.0.0.1`) OTLP/HTTP JSON telemetry receiver and prints BYOA `OTEL_*` exports |
| `tokenwhack runway [--provider ...] [--plan 5h_weekly\|weekly_only] [--json]` | Shows multi-provider 5-hour & weekly quota runway (`agy usage --json` + local `telemetry.db`), rollover nudges, and local step-up status |
| `tokenwhack statusline [install\|remove] [--dry-run] [--force]` | Sub-50ms in-terminal statusline (tmux/Starship/Claude Code `statusLine`) |
| `tokenwhack cache-guard <enable\|disable\|status> [--client all\|claude\|codex] [--dry-run]` | Manages Pre-Flight Cold-Cache Guard hooks (`Stop` + `UserPromptSubmit`) for Claude Code & Codex CLI |
| `tokenwhack watchdog <status\|test\|snooze\|dismiss\|config> [--json]` | Checks, snoozes, or configures the runaway loop & compaction-fatigue watchdog |
| `tokenwhack export [path] [--out tokenwhack.json] [--json]` | Exports a shareable, zero-secret `tokenwhack.json` workspace profile |
| `tokenwhack apply [path] [--file tokenwhack.json] [--dry-run] [--json]` | Validates and applies a shareable `tokenwhack.json` workspace profile |
| `tokenwhack git-init [path] [--json]` | Initializes a local Git repository in a plain folder (no GitHub account needed) |
| `tokenwhack update-tools [--dry-run] [--json]` | Refreshes `models_catalog.json` / `ide_registry.json` and upgrades installed `brew`/`uv` tools |
| `tokenwhack db-maint [--export out.csv] [--prune-days 90]` | Exports SQLite telemetry to CSV or prunes old events |

---

## Repository Layout

```text
TokenWhack/
├── bin/tokenwhack              # Executable CLI entrypoint
├── tokenwhack/                 # Python setup, benchmark, MCP, telemetry & dashboard engine
├── macos_hud/                  # Native SwiftUI MenuBarExtra app (TokenWhack.app)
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

If TokenWhack saves you setup headaches, cloud quota, or time, consider supporting development on [GitHub Sponsors](https://github.com/sponsors/TheronSmash).
