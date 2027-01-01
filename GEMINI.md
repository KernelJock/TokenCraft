# TokenWhack Workspace Rules

## Local-First Routing (Antigravity)

- Delegate single-module edits, Rust compiler/borrow-checker fixes, lint cleanup, and unit test loops to `~/.local/bin/agy-local --dir <target_dir> "<scoped_task>"`.
- Keep cross-repo architecture, schema migrations, unfamiliar crate discovery, or edits spanning more than 3 files directly in the cloud session.
- If `agy-local` fails to resolve an issue after 2 attempts, inspect `git diff` and take over directly in the cloud session.

## Context Hygiene

- Never read `target/`, `node_modules/`, `Cargo.lock`, or `package-lock.json`.
- Run `cargo check --message-format=short` instead of verbose `cargo build` when checking syntax.
- Remind me to run `/compact` (or start a fresh session) after finishing major multi-file discovery or architectural planning before starting implementation edits.
