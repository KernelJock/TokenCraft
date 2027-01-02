# TokenWhack Roadmap

This roadmap tracks completed hardening, calibration, telemetry, and UI milestones across `v0.6.x`–`v0.8.x` plus upcoming work, keeping every step small, auditable, and non-destructive.

---

## `v0.6.2` — Trust, Atomic Rollback & Zero-Pollution Checkpoints *(Completed)*

- [x] **#1 Atomic Rollback Snapshots & Idempotent Marker Fences**
  - Before modifying any editor config (`~/.claude*`, `~/.cursor*`, `~/.config/opencode*`, `~/.config/zed*`) or repo markdown file (`GEMINI.md`, `AGENTS.md`, `CLAUDE.md`, `.windsurfrules`), save a timestamped snapshot in `~/.tokenwhack/backups/<timestamp>/` with `manifest.json`.
  - Expose `tokenwhack restore [--latest | --id <timestamp>] [--list] [--dry-run]`.
  - Wrap injected markdown sections (`routing`, `hygiene`, `craft-anything`) in explicit HTML comment fences (`<!-- tokenwhack:<name>:start -->` … `<!-- tokenwhack:<name>:end -->`) so re-runs cleanly replace only TokenWhack's own block.
- [x] **#6 Detached Git Checkpoints (Zero Log / Stash Pollution)**
  - Replace commits on `HEAD` with a temporary `GIT_INDEX_FILE` + `git write-tree` + `git commit-tree` + `git update-ref refs/tokenwhack/checkpoints/<timestamp>`.
  - Never touches `git log`, `git stash list`, or Husky/Lefthook pre-commit hooks.
  - Expose `tokenwhack checkpoint [path] --list` and `--restore [ref]`.
- [x] **#7b Zero-Mutation First Run**
  - Show a read-only health audit summary on first launch (Apple Silicon chip & RAM, Ollama status, missing setup count, Startup Context Tax) before asking permission to modify any file.

---

## `v0.6.3` — Telemetry Honesty, RTK Proxy Coexistence & macOS Polish *(Completed)*

- [x] **#2 RTK v0.30+ Proxy Coexistence**
  - Inspect `~/.config/rtk/config.toml` and `rtk llm-proxy` status inside `tokenwhack doctor` to prevent double-interception and read `rtk gain --all --format json` natively when active.
- [x] **#3 Local Escalation Waste Metric & Fanless Thermal Note**
  - Flag sessions where a cloud model overwrites a file a local model edited within 5 turns, verifying whether local routing is actually saving quota.
  - Add thermal guidance for fanless MacBook Airs under sustained local inference.
- [x] **#4 Explicit Telemetry Data Sources & Parser Health Check**
  - Document exact local log files per editor in `website/docs/` and `README.md`, labeling editors without local token logs (e.g., Xcode) as **Setup-Only (No Token Telemetry)**.
  - Warn in `tokenwhack doctor` when an active client's log schema shifts or disappears.
- [x] **#5 TCC Folder Warning & Stock CLT Python 3.9 Compatibility**
  - Warn during onboarding/scanning when repos live inside TCC-protected folders (`~/Documents`, `~/Desktop`, `~/Downloads`) and recommend `~/Developer` or `~/code`.
  - Add `from __future__ import annotations` across `tokenwhack/*.py` for full stock macOS Python 3.9 compatibility.

---

## `v0.7.0` — Swarm Concurrency Guard, MCP Profiles, Bandwidth `tok/s` & `tokenwhack.json` *(Completed)*

- [x] Hardware-backed `OLLAMA_NUM_PARALLEL` (`1`/`2`/`4`) and `OLLAMA_MAX_QUEUE` (`4`–`8`) calibration, menu bar queue badge, and opt-in cheap cloud overflow (default `OFF`).
- [x] Client-aware deferred Claude Code Tool Search vs. eager MCP startup tax detection and 1-click MCP profiles (`minimal`, `dev`, `debug`, `browser`).
- [x] Apple Silicon M1–M5 memory bandwidth `tok/s` estimates and `~8×` cache-miss `/compact` break-even heuristic.
- [x] Shareable zero-secret `tokenwhack.json` (`tokenwhack export` / `apply --dry-run`).
- [x] `rtk-proxy` coexistence audit (`rtk llm-proxy status`, `RTK_PRO_HINT=0`, `--all --format json`, double-count deduplication).

---

## `v0.8.0` — KV Cache Privacy, OpenRouter Server Tools & Battery Guard *(Completed)*

- [x] Local KV/prompt cache discovery and `tokenwhack clean-cache [--dry-run]` (plus **Models → Advanced → Clear Local KV Caches**), strictly preserving `.gguf` weights.
- [x] Configurable NVMe disk cache cap (`--disk-cache-gb` / `--disk-cache-max-gb`).
- [x] RAM-tier `OLLAMA_KEEP_ALIVE` (`5m`/`15m`/`30m`) calibration and **Cold-Reload Time (s)** in `tokenwhack benchmark` (speculative decoding intentionally excluded).
- [x] OpenRouter Server Tools awareness: deferred `Tool search` detection, single-model overflow pinning (warning against `Advisor`/`Fusion`/`Subagent`), sticky-routing tips (`session_id` / `prompt_cache_key`), `1.25×` cache-write cost in `/compact` break-even math, and RTK hosted-tool blind spot note.
- [x] macOS Battery / Low Power Mode Guard (`pmset -g batt`, `<30%` / Low Power Mode warning + opt-in 1-tier step-down) and machine-readable editor config drift in `tokenwhack doctor --json`.

---

## `v0.8.1` — Local OpenTelemetry, Runaway Loop Watchdog & macOS HIG UI *(Completed)*

- [x] Zero-dependency localhost-only (`127.0.0.1`) OTLP/HTTP JSON receiver (`4318` → `14318` fallback, `415` on protobuf) wired as **Setup → Live Usage Tracking (OpenTelemetry)** with `OTEL_LOG_USER_PROMPTS=0`, OpenInference / OpenLLMetry / `gen_ai.*` normalization, `tokenwhack otel env` & **Copy OTLP Env** (BYOA for LangGraph, CrewAI, Pydantic AI, Omega, OpenAI Agents SDK, Google ADK), privacy hard-stop (no prompt/completion storage), orchestrator vs. subagent attribution, JSONL deduplication, and preservation of existing custom OTel endpoints.
- [x] Runaway Loop & Stall Watchdog (rolling 5m window, `≥150K` uncached or `≥12` turns + zero Git progress, non-Git fallback threshold, **3× compaction-fatigue** nudge, cooldown/snooze/dismiss, 1-click hidden `Create Checkpoint`).
- [x] ArtCraft-gated Craft Anything integration (hidden when not installed; auto-symlinks bundled `craft-anything-cli` into `~/.local/bin`; Rust/`cargo` or Releases `.dmg` fallback).
- [x] Native macOS HIG / Vorssaint-aligned typography (`≥10 pt` floor, `450 pt` popover), high-contrast `Update All` button, and removal of redundant `Open Cockpit` button from Metrics.
- [x] Full **TokenWhack** release under `TheronSmash/TokenWhack` (`~/.tokenwhack/`, `tokenwhack.json`, `refs/tokenwhack/checkpoints/*`, `.cursor/rules/tokenwhack.mdc`, and `TOKENWHACK_*` env vars).

---

## `v0.8.2` — Output-Token Discipline & Multi-Provider 5h/Weekly Runway *(Completed)*

### 1. Output-Token Discipline (Minimal-Diff & Concise Output Rules)
*Output tokens cost ~5× input tokens (and ~28× cached input) on frontier models.*
- [x] **Opt-In Minimal-Diff Directive:** Injects concise-output and targeted-patch rules into idempotent `tokenwhack:concise-output:start/end` blocks (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursor/rules/tokenwhack.mdc`, `.windsurfrules`), toggleable via `--concise-output` / `--no-concise-output` and `tokenwhack.json`.
- [x] **Output Share Metric:** Surfaces `Output Token %` (`output_share_pct`) and `Output-to-Input Ratio` (`output_to_uncached_ratio`) in `tokenwhack audit` and the Metrics tab (flagging `>35%` output share).

### 2. Multi-Provider 5-Hour & Weekly Runway + Local Step-Up
*Prevents mid-refactor lockouts across Antigravity, Claude Code, and Codex CLI.*
- [x] **Unified Runway Bar (`tokenwhack runway`):** Tracks active 5-hour session windows and 7-day burn across supported providers:
  - **Antigravity:** Reads exact per-model-group 5-hour/weekly percentages and reset timers via `agy usage --json` (read-only, 3s timeout, 60s cache, zero credentials).
  - **Claude Code, Codex CLI & OpenCode:** Tracks active 5-hour session clocks (anchored to first turn after reset) and 7-day burn from local `~/.tokenwhack/telemetry.db` (OTLP + JSONL), with auto-calibrated or user-set ceilings and `5h_weekly` vs. `weekly_only` plan modes.
- [x] **Window-Rollover Trap Nudge:** Warns before resuming a heavy idle session (`≥80K` context) that crosses a 5-hour boundary so stale prefix re-reads don't eat the fresh window.
- [x] **Closed-Loop Apple Silicon Fallback:** At **80% 5-hour or weekly burn**, surfaces a 1-click **Shift to Local (`Aggressive ≤6 files`)** action (with **Revert**) so work continues on Ollama/MLX instead of stalling on a countdown.

---

## Next Up — Planned Roadmap

### Release A — Efficiency, Yield & Terminal Guardrails *(Completed)*
- [x] **Output-Token Discipline:** Opt-in minimal-diff and concise-output rules inside idempotent `tokenwhack:concise-output:start/end` blocks (`--concise-output` / `--no-concise-output`), verified by `Output Share %` in `tokenwhack audit` and Metrics.
- [x] **Tokens per Outcome:** Joins local Git commit history with `~/.tokenwhack/telemetry.db` to track **Tokens per Commit** (uncached + output) and **Zero-Commit Burn**—zero synthetic pricing required.
- [x] **In-Terminal Statusline (`tokenwhack statusline`):** Sub-50ms stdlib command for Claude Code's `statusLine` (`~/.claude/settings.json`), showing live context %, cache state, and local MLX/Ollama status without leaving the terminal (`install`/`remove [--dry-run]`).
- [x] **Pre-Flight Cold-Cache Guard:** Local `Stop` + `UserPromptSubmit` hooks (`tokenwhack cache-guard enable|disable|status`) that hold large (`>= 100K`) prompts once when prompt cache TTL has likely expired so you can `/compact` or press Enter again within 2m to confirm (auto-bypasses in headless `-p` mode and steps aside if `cold-cache-guard` or `Cache Tax` is already installed).

### Release B — Multi-Provider Quotas Tab & Local Step-Up *(Completed)*
- [x] **Multi-Provider Quota Engine (`tokenwhack runway`):** Combines optional `codexbar usage --json` (zero credentials stored in TokenWhack), native `agy usage --json` (Antigravity 5h/weekly pools), and local `telemetry.db` / `transcript.jsonl` 5h/7d fallbacks (`Exact` vs. `Est.`).
- [x] **Dedicated Quotas Tab:** Pace labels (`room to spare`, `on pace`, `burning fast`), reset countdowns, `5h + Weekly` vs. `Weekly Only` plan modes, and a Focus Mode session budget (`--focus-cap`).
- [x] **Closed-Loop Apple Silicon Fallback:** 1-click **Shift to Local (`Aggressive ≤6 files`)** when an active provider hits 80% burn, plus 5-hour window-rollover awareness wired into Cold-Cache Guard and `tokenwhack statusline`.

### Distribution
- [ ] **#7a Homebrew Cask (`brew install --cask theronsmash/tap/tokenwhack`)**
  - Publish `TheronSmash/homebrew-tap` with `Casks/tokenwhack.rb` and auto-update SHA256/version from `.github/workflows/release.yml` on every release tag.

---

## Future Exploration — Scoped Cockpit Controls

- [ ] **Scoped Interactive Approvals:** Extend TokenWhack's existing **Safety Guard Hook** and **Runaway Loop Watchdog** to support high-risk `PermissionRequest` approvals with a strict fail-open heartbeat so a closed app never deadlocks a terminal.
