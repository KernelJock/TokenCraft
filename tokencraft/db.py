from __future__ import annotations

import sqlite3
import os
from datetime import datetime
from typing import Optional, Dict, Any

# Path to the centralized telemetry database
# In a real deployment, this might be a shared application support directory.
# For now, we'll use a path in the user's home directory to ensure multi-process access.
DB_PATH = os.path.expanduser("~/.tokencraft/telemetry.db")

_CRAFT_SOURCES = ("claude", "claude_code", "codex", "opencode", "local")


def resolve_workspace_label(cwd: Optional[str]) -> Optional[str]:
    """Returns 'Craft Anything (<dir>)' when cwd (or its parent) contains craft.json."""
    if not cwd:
        return None
    cur = os.path.abspath(cwd)
    for _ in range(2):
        if os.path.exists(os.path.join(cur, "craft.json")):
            return f"Craft Anything ({os.path.basename(cur) or cur})"
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None

class TelemetryDB:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._ensure_dir()
        self._init_db()

    def _ensure_dir(self):
        """Ensures the directory for the database exists."""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    def _get_connection(self):
        """Returns a new connection to the SQLite database."""
        # We use check_same_thread=False because we expect to use this across 
        # multiple threads if needed, though the main pattern is creating 
        # new connections per-process/request.
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        # Enable Write-Ahead Logging (WAL) mode for better concurrency.
        # This is critical for allowing simultaneous reads and writes.
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Initializes the database schema."""
        with self._get_connection() as conn:
            with conn:
                # 1. Events Table: The core ledger of all telemetry events
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                        source TEXT NOT NULL,       -- 'local' (Ollama), 'cloud' (Antigravity), 'system' (macOS)
                        session_id TEXT,            -- session_id if available
                        model_name TEXT,            -- model identifier
                        event_type TEXT NOT NULL,   -- 'token_usage', 'vram_metric', 'system_stat'
                        prompt_tokens INTEGER DEFAULT 0,
                        completion_tokens INTEGER DEFAULT 0,
                        cache_read_tokens INTEGER DEFAULT 0,
                        billed_tokens INTEGER DEFAULT 0,
                        vram_gb REAL,               -- VRAM usage in GB
                        cpu_usage REAL,             -- CPU usage percentage
                        metadata TEXT              -- JSON string for extra context
                    )
                """)
                
                # 2. Indices for fast lookups by session and time
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_source ON events(source);")

    def log_event(self, 
                  source: str, 
                  event_type: str, 
                  model_name: Optional[str] = None,
                  session_id: Optional[str] = None,
                  prompt_tokens: int = 0,
                  completion_tokens: int = 0,
                  cache_read_tokens: int = 0,
                  vram_gb: Optional[float] = None,
                  cpu_usage: Optional[float] = None,
                  metadata: Optional[Dict[str, Any]] = None):
        """Logs a single telemetry event."""
        billed_tokens = prompt_tokens + completion_tokens
        total_billed = billed_tokens + cache_read_tokens
        
        import json
        enriched_meta: Optional[Dict[str, Any]] = dict(metadata) if metadata else None
        if source.lower() in _CRAFT_SOURCES and enriched_meta:
            cwd = enriched_meta.get("cwd") or enriched_meta.get("workspace_dir")
            label = resolve_workspace_label(str(cwd)) if cwd else None
            if label:
                enriched_meta["workspace_label"] = "Craft Anything"
                enriched_meta["craft_workspace"] = label
        meta_str = json.dumps(enriched_meta) if enriched_meta else None

        with self._get_connection() as conn:
            with conn:
                conn.execute("""
                    INSERT INTO events (
                        source, event_type, model_name, session_id, 
                        prompt_tokens, completion_tokens, cache_read_tokens, 
                        billed_tokens, vram_gb, cpu_usage, metadata
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    source, event_type, model_name, session_id,
                    prompt_tokens, completion_tokens, cache_read_tokens,
                    total_billed, vram_gb, cpu_usage, meta_str
                ))

    def log_usage_summary(self, session_id: str, model_name: str, stats: Dict[str, Any]):
        """
        High-level method to log a block of usage stats at once.
        Useful for the legacy migration or when a session ends.
        """
        self.log_event(
            source="cloud",
            event_type="session_summary",
            model_name=model_name,
            session_id=session_id,
            prompt_tokens=stats.get("input_tokens", 0),
            completion_tokens=stats.get("output_tokens", 0),
            cache_read_tokens=stats.get("cache_read_tokens", 0),
            metadata=stats
        )

    def get_latest_metrics(self, limit: int = 10):
        """Returns the most recent N metric events."""
        with self._get_connection() as conn:
            return conn.execute(
                "SELECT * FROM events WHERE event_type IN ('token_usage', 'session_summary', 'vram_metric', 'system_stat') ORDER BY timestamp DESC LIMIT ?", 
                (limit,)
            ).fetchall()

    def prune_old_events(self, days: int = 90) -> int:
        """Deletes events older than N days and vacuums the SQLite DB."""
        if not os.path.exists(self.db_path):
            return 0
        with self._get_connection() as conn:
            cur = conn.execute(
                "DELETE FROM events WHERE timestamp < datetime('now', ?)",
                (f"-{int(days)} days",),
            )
            deleted = cur.rowcount or 0
            conn.commit()
            conn.execute("VACUUM;")
            return deleted

    def export_csv(self, output_path: str) -> int:
        """Exports all telemetry events to a CSV file."""
        import csv
        if not os.path.exists(self.db_path):
            return 0
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT id, timestamp, source, session_id, model_name, event_type, prompt_tokens, completion_tokens, cache_read_tokens, billed_tokens FROM events ORDER BY timestamp DESC"
            ).fetchall()
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with open(output_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "timestamp", "source", "session_id", "model_name", "event_type", "prompt_tokens", "completion_tokens", "cache_read_tokens", "billed_tokens"])
            for r in rows:
                writer.writerow(list(r))
        return len(rows)

if __name__ == "__main__":
    # Quick test/usage check
    db = TelemetryDB()
    db.log_event("test_source", "token_usage", model_name="gpt-4", prompt_tokens=100, completion_tokens=50)
    print("Test log successful.")
    rows = db.get_latest_metrics()
    for row in rows:
        print(dict(row))
