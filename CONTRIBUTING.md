# Contributing to TokenCraft

Thank you for your interest in contributing to **TokenCraft**!

## License & Project Conventions
- TokenCraft is licensed under the **MIT License** ([LICENSE](LICENSE)).
- By submitting a contribution, you agree that your work will be licensed under the same license.
- Please review [README.md](README.md) and [SECURITY.md](SECURITY.md) before opening a pull request.

## Local Development Setup

### Python CLI & Telemetry Engine
Requires Python 3 (standard library; `pytest` for unit tests):

```bash
# Run syntax check
python3 -m py_compile bin/tokencraft tokencraft/*.py

# Run unit tests
PYTHONPATH=. pytest -q
```

### macOS Menu Bar App (`macos_hud/`)
Requires macOS 14+ (Apple Silicon) and Swift Command Line Tools (`xcode-select --install`):

```bash
# Build and package dist/TokenCraft.app (stages and signs in /tmp)
./scripts/build_app.sh

# Optional: package distributable .dmg
./scripts/package_dmg.sh
```

### Rust Terminal Visualizer (`visualizer_app/`)
```bash
cd visualizer_app
cargo check
```

### JS Integrations (`sidecars/cockpit/`, `extensions/vscode/`, `integrations/opencode-tokencraft/`)
```bash
node --check sidecars/cockpit/main.mjs extensions/vscode/src/extension.js integrations/opencode-tokencraft/index.js
```

## Contribution Guidelines
1. **Synthetic Data Only:** All tests, fixtures, and screenshots MUST use synthetic data and isolated temporary directories — never real transcripts, personal `telemetry.db` files, or private workspace paths.
2. **Never Commit Secrets or Personal Artifacts:** Never commit `.env`, API keys, `.p12`/`.cer` certificates, `.dmg`/`.app` build outputs, or personal database/log files.
3. **Avoid Hardcoded Local Paths:** Use relative paths, `os.path.expanduser("~")`, or `$(pwd)` in scripts, integrations, and docs.
4. **Preserve Signed Bundle Integrity:** Keep Python bytecode writes disabled (`sys.dont_write_bytecode = True` / `PYTHONDONTWRITEBYTECODE=1`) for the bundled CLI so `TokenCraft.app`'s sealed code signature stays valid.
5. **Keep PRs Focused:** Keep changes scoped to a single bug or feature with clear commit messages and updated tests where applicable.
6. **Adding a New Editor or Model:** Update `tokencraft/ide_registry.json` (editor paths, MCP key, rules/ignore filenames) or `tokencraft/models_catalog.json` (Apple Silicon RAM tier recommendations) and run `PYTHONPATH=. pytest -q` to validate schemas.
