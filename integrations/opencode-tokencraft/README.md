# OpenCode TokenCraft Telemetry Plugin

Lightweight ESM plugin for OpenCode (v2 and v1) that records completed assistant turns (`session_id`, `model_name`, `prompt_tokens`, `completion_tokens`, `cache_read_tokens`, `duration_s`, and `tok_s`) into SQLite using the TokenCraft `events` schema (`tokencraft/db.py`).

## Database Path

- **Default:** `~/.tokencraft/telemetry.db`
- **Override:** Set `TOKENCRAFT_DB_PATH` to write to a different SQLite database path.

## Installation

Globally symlinked at:

```sh
ln -sf /Users/therondekok/Documents/Developer/TokenCraft/integrations/opencode-tokencraft/index.js \
  ~/.config/opencode/plugins/opencode-tokencraft.js
```

Requires `/usr/bin/python3` (standard macOS Python 3 with built-in `sqlite3`). Zero npm dependencies.
