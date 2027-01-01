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

## Next Up — High-Impact Efficiency, Quota Protection & Distribution *(Planned)*

### 1. Output-Token Discipline (Minimal-Diff & Concise Output Rules)
*Output tokens cost ~5× input tokens (and ~28× cached input) on frontier models.*
- [ ] **Opt-In Minimal-Diff Directive:** Inject concise-output and targeted-patch rules into existing idempotent `tokenwhack:start/end` blocks (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursor/rules/tokenwhack.mdc`, `.windsurfrules`)—discouraging full-file rewrites and verbose post-edit recaps.
- [ ] **Output Share Metric:** Surface `Output Token %` and `Output-to-Input Ratio` in `tokenwhack audit` and the Metrics tab to verify that rule changes cut output bloat over time.

### 2. Multi-Provider 5-Hour & Weekly Runway + Local Step-Up
*Prevents mid-refactor lockouts across Antigravity, Claude Code, and Codex CLI.*
- [ ] **Unified Runway Bar:** Track active 5-hour session windows and 7-day burn across supported providers:
  - **Antigravity:** Read exact per-model-group 5-hour/weekly percentages and reset timers via `agy usage --json` (read-only, zero credentials).
  - **Claude Code & Codex CLI:** Track active 5-hour session clocks (starting from first turn after reset) and 7-day burn from local `~/.tokenwhack/telemetry.db` (OTLP + JSONL), with auto-calibrated or user-set ceilings and a toggle for weekly-only plans (Claude Ultra / ChatGPT Pro).
- [ ] **Window-Rollover Trap Nudge:** Warn before resuming a heavy idle session that crosses a 5-hour boundary so stale prefix re-reads don't immediately eat the fresh window.
- [ ] **Closed-Loop Apple Silicon Fallback:** At **80% 5-hour burn** (or when a weekly pool approaches depletion), surface a 1-click **Shift to Local (`Aggressive ≤6 files`)** action so work continues on Ollama/MLX instead of stalling on a countdown.

### 3. Homebrew Cask Distribution
- [ ] **#7a Homebrew Cask (`brew install --cask theronsmash/tap/tokenwhack`)**
  - Publish `TheronSmash/homebrew-tap` with `Casks/tokenwhack.rb` and auto-update SHA256/version from `.github/workflows/release.yml` on every release tag.

---

## Future Exploration — Scoped Cockpit Controls

### 4. Interactive Safety & Watchdog Approvals (Menu Bar / HUD)
- [ ] Extend TokenWhack's existing **Safety Guard Hook** and **Runaway Loop Watchdog** to support scoped interactive approvals (via Claude Code `PermissionRequest` hooks with a strict fail-open heartbeat so a closed app never deadlocks a terminal).
- [ ] Deliberately scoped to **high-risk shell actions and runaway-loop interventions**—avoiding noisy routine tool-call spam and preserving TokenWhack's calm macOS menu bar footprint.
