# TokenCraft Hardening & Trust Roadmap (`v0.6.x`)

This roadmap tracks the seven red-team audit items across three focused releases, keeping every step small, auditable, and non-destructive.

---

## `v0.6.2` — Trust, Atomic Rollback & Zero-Pollution Checkpoints *(In Progress)*

- **#1 Atomic Rollback Snapshots & Idempotent Marker Fences**
  - Before modifying any editor config (`~/.claude*`, `~/.cursor*`, `~/.config/opencode*`, `~/.config/zed*`) or repo markdown file (`GEMINI.md`, `AGENTS.md`, `CLAUDE.md`, `.windsurfrules`), save a timestamped snapshot in `~/.tokencraft/backups/<timestamp>/` with `manifest.json`.
  - Expose `tokencraft restore [--latest | --id <timestamp>] [--list] [--dry-run]`.
  - Wrap injected markdown sections (`routing`, `hygiene`, `craft-anything`) in explicit HTML comment fences (`<!-- tokencraft:<name>:start -->` … `<!-- tokencraft:<name>:end -->`) so re-runs cleanly replace only TokenCraft's own block.
- **#6 Detached Git Checkpoints (Zero Log / Stash Pollution)**
  - Replace commits on `HEAD` with a temporary `GIT_INDEX_FILE` + `git write-tree` + `git commit-tree` + `git update-ref refs/tokencraft/checkpoints/<timestamp>`.
  - Never touches `git log`, `git stash list`, or Husky/Lefthook pre-commit hooks.
  - Expose `tokencraft checkpoint [path] --list` and `--restore [ref]`.
- **#7b Zero-Mutation First Run**
  - Show a read-only health audit summary on first launch (Apple Silicon chip & RAM, Ollama status, missing setup count, Startup Context Tax) before asking permission to modify any file.

---

## `v0.6.3` — Telemetry Honesty, RTK Proxy Coexistence & macOS Polish *(Planned)*

- **#2 RTK v0.30+ Proxy Coexistence**
  - Inspect `~/.config/rtk/config.toml` and `rtk llm-proxy` status inside `tokencraft doctor` to prevent double-interception and read `rtk gain --all --format json` natively when active.
- **#3 Local Escalation Waste Metric & Fanless Thermal Note**
  - Flag sessions where a cloud model overwrites a file a local model edited within 5 turns, verifying whether local routing is actually saving quota.
  - Add thermal guidance for fanless MacBook Airs under sustained local inference.
- **#4 Explicit Telemetry Data Sources & Parser Health Check**
  - Document exact local log files per editor in `website/docs/` and `README.md`, labeling editors without local token logs (e.g., Xcode) as **Setup-Only (No Token Telemetry)**.
  - Warn in `tokencraft doctor` when an active client's log schema shifts or disappears.
- **#5 TCC Folder Warning & Stock CLT Python 3.9 Compatibility**
  - Warn during onboarding/scanning when repos live inside TCC-protected folders (`~/Documents`, `~/Desktop`, `~/Downloads`) and recommend `~/Developer` or `~/code`.
  - Add `from __future__ import annotations` across `tokencraft/*.py` for full stock macOS Python 3.9 compatibility.

---

## `v0.6.4` — Distribution & Low-Friction Adoption *(Planned)*

- **#7a Homebrew Cask (`brew install --cask kerneljock/tap/tokencraft`)**
  - Publish `KernelJock/homebrew-tap` with `Casks/tokencraft.rb` and auto-update SHA256/version from `.github/workflows/release.yml` on every release tag.
