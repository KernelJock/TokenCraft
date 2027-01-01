# OpenCode TokenWhack Telemetry Plugin

Lightweight ESM plugin for OpenCode (v2 and v1) that records completed assistant turns (`session_id`, `model_name`, `prompt_tokens`, `completion_tokens`, `cache_read_tokens`, `duration_s`, and `tok_s`) into SQLite using the TokenWhack `events` schema (`tokenwhack/db.py`).

## Database Path

- **Default:** `~/.tokenwhack/telemetry.db`
- **Override:** Set `TOKENWHACK_DB_PATH` (legacy fallback: `TOKENCRAFT_DB_PATH`) to write to a different SQLite database path.

## Installation

Globally symlink from the TokenWhack repository root:

```sh
ln -sf "$(pwd)/integrations/opencode-tokenwhack/index.js" \
  ~/.config/opencode/plugins/opencode-tokenwhack.js
```

Requires `/usr/bin/python3` (standard macOS Python 3 with built-in `sqlite3`). Zero npm dependencies.
