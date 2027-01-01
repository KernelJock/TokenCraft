from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional

# Path to the centralized telemetry database
DB_PATH = os.path.expanduser("~/.tokenwhack/telemetry.db")

_CRAFT_SOURCES = ("claude", "claude_code", "codex", "opencode", "local")
_FORBIDDEN_META_KEYS = frozenset({
    "prompt",
    "completion",
    "prompt_text",
    "completion_text",
    "messages",
    "user_prompt",
    "gen_ai.prompt",
    "gen_ai.completion",
    "body",
    "content",
    "input_text",
    "output_text",
    "input.value",
    "output.value",
})


def _sanitize_metadata(metadata: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Privacy hard-stop: strips prompt/completion text keys before SQLite persistence."""
    if not metadata:
        return None
    clean: Dict[str, Any] = {}
    for k, v in metadata.items():
        lk = str(k).lower().strip()
        if (
            lk in _FORBIDDEN_META_KEYS
            or lk.startswith("gen_ai.prompt")
            or lk.startswith("gen_ai.completion")
            or lk.startswith("llm.input_messages.")
            or lk.startswith("llm.output_messages.")
            or lk == "llm.input_messages"
            or lk == "llm.output_messages"
        ):
            continue
        clean[k] = v
    return clean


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
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)

    def _get_connection(self):
        """Returns a new connection to the SQLite database."""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Initializes the database schema and idempotently migrates v0.8.1 OTel columns."""
        with self._get_connection() as conn:
            with conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                        source TEXT NOT NULL,
                        session_id TEXT,
                        model_name TEXT,
                        event_type TEXT NOT NULL,
                        prompt_tokens INTEGER DEFAULT 0,
                        completion_tokens INTEGER DEFAULT 0,
                        cache_read_tokens INTEGER DEFAULT 0,
                        billed_tokens INTEGER DEFAULT 0,
                        vram_gb REAL,
                        cpu_usage REAL,
                        metadata TEXT,
                        ingest_source TEXT DEFAULT 'sqlite',
                        trace_id TEXT,
                        parent_span_id TEXT,
                        agent_role TEXT
                    )
                """)

                cols = {row[1] for row in conn.execute("PRAGMA table_info(events)").fetchall()}
                migrations = [
                    ("ingest_source", "ALTER TABLE events ADD COLUMN ingest_source TEXT DEFAULT 'sqlite'"),
                    ("trace_id", "ALTER TABLE events ADD COLUMN trace_id TEXT"),
                    ("parent_span_id", "ALTER TABLE events ADD COLUMN parent_span_id TEXT"),
                    ("agent_role", "ALTER TABLE events ADD COLUMN agent_role TEXT"),
                ]
                for col_name, ddl in migrations:
                    if col_name not in cols:
                        conn.execute(ddl)

                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_source ON events(source);")
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_events_ingest ON events(ingest_source, source, timestamp);"
                )

    def log_event(
        self,
        source: str,
        event_type: str,
        model_name: Optional[str] = None,
        session_id: Optional[str] = None,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cache_read_tokens: int = 0,
        vram_gb: Optional[float] = None,
        cpu_usage: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ingest_source: str = "sqlite",
        trace_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        agent_role: Optional[str] = None,
        timestamp_utc: Optional[str] = None,
    ):
        """Logs a single telemetry event with strict prompt/completion privacy filtering."""
        billed_tokens = int(prompt_tokens or 0) + int(completion_tokens or 0)
        total_billed = billed_tokens + int(cache_read_tokens or 0)

        enriched_meta = _sanitize_metadata(metadata)
        if source.lower() in _CRAFT_SOURCES and enriched_meta:
            cwd = enriched_meta.get("cwd") or enriched_meta.get("workspace_dir")
            label = resolve_workspace_label(str(cwd)) if cwd else None
            if label:
                enriched_meta["workspace_label"] = "Craft Anything"
                enriched_meta["craft_workspace"] = label
        meta_str = json.dumps(enriched_meta) if enriched_meta else None

        with self._get_connection() as conn:
            with conn:
                if timestamp_utc:
                    conn.execute(
                        """
                        INSERT INTO events (
                            timestamp, source, event_type, model_name, session_id,
                            prompt_tokens, completion_tokens, cache_read_tokens,
                            billed_tokens, vram_gb, cpu_usage, metadata,
                            ingest_source, trace_id, parent_span_id, agent_role
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            timestamp_utc, source, event_type, model_name, session_id,
                            int(prompt_tokens or 0), int(completion_tokens or 0), int(cache_read_tokens or 0),
                            total_billed, vram_gb, cpu_usage, meta_str,
                            ingest_source or "sqlite", trace_id, parent_span_id, agent_role,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO events (
                            source, event_type, model_name, session_id,
                            prompt_tokens, completion_tokens, cache_read_tokens,
                            billed_tokens, vram_gb, cpu_usage, metadata,
                            ingest_source, trace_id, parent_span_id, agent_role
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            source, event_type, model_name, session_id,
                            int(prompt_tokens or 0), int(completion_tokens or 0), int(cache_read_tokens or 0),
                            total_billed, vram_gb, cpu_usage, meta_str,
                            ingest_source or "sqlite", trace_id, parent_span_id, agent_role,
                        ),
                    )

    def log_usage_summary(self, session_id: str, model_name: str, stats: Dict[str, Any]):
        """High-level method to log a block of usage stats at once."""
        self.log_event(
            source="cloud",
            event_type="session_summary",
            model_name=model_name,
            session_id=session_id,
            prompt_tokens=stats.get("input_tokens", 0),
            completion_tokens=stats.get("output_tokens", 0),
            cache_read_tokens=stats.get("cache_read_tokens", 0),
            metadata=stats,
        )

    def active_otel_clients(self, within_minutes: int = 10) -> List[str]:
        """Returns distinct client source names emitting OTel events within the last N minutes."""
        if not os.path.exists(self.db_path):
            return []
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=int(within_minutes))).strftime("%Y-%m-%d %H:%M:%S")
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT source FROM events WHERE ingest_source = 'otel' AND timestamp >= ?",
                (cutoff,),
            ).fetchall()
        return sorted({str(r[0]) for r in rows if r[0]})

    def get_ingest_counts(self, within_hours: int = 24) -> Dict[str, int]:
        """Counts OTel vs fallback-log events in the last N hours."""
        if not os.path.exists(self.db_path):
            return {"otel": 0, "fallback": 0}
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=int(within_hours))).strftime("%Y-%m-%d %H:%M:%S")
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT COALESCE(ingest_source, 'sqlite'), COUNT(*) FROM events WHERE timestamp >= ? GROUP BY 1",
                (cutoff,),
            ).fetchall()
        otel = 0
        fallback = 0
        for src, cnt in rows:
            if src == "otel":
                otel += int(cnt or 0)
            else:
                fallback += int(cnt or 0)
        return {"otel": otel, "fallback": fallback}

    def get_otel_telemetry(self, since_utc: Optional[datetime] = None) -> Dict[str, Any]:
        """Aggregates OTel-ingested events including orchestrator vs subagent attribution."""
        out: Dict[str, Any] = {
            "turns": 0,
            "input_tokens": 0,
            "cache_read_tokens": 0,
            "output_tokens": 0,
            "billed_tokens": 0,
            "orchestrator_tokens": 0,
            "subagent_tokens": 0,
            "clients": {},
            "models": {},
            "buckets": {},
        }
        if not os.path.exists(self.db_path):
            return out
        with self._get_connection() as conn:
            if since_utc is not None:
                cutoff = since_utc.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                rows = conn.execute(
                    "SELECT timestamp, source, model_name, prompt_tokens, completion_tokens, cache_read_tokens, agent_role "
                    "FROM events WHERE ingest_source = 'otel' AND event_type = 'token_usage' AND timestamp >= ?",
                    (cutoff,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT timestamp, source, model_name, prompt_tokens, completion_tokens, cache_read_tokens, agent_role "
                    "FROM events WHERE ingest_source = 'otel' AND event_type = 'token_usage'"
                ).fetchall()

        for ts, source, model_name, p_in, e_out, c_read, role in rows:
            p_in_i = int(p_in or 0)
            e_out_i = int(e_out or 0)
            c_read_i = int(c_read or 0)
            billed = p_in_i + e_out_i
            if billed == 0 and c_read_i == 0:
                continue
            out["turns"] += 1
            out["input_tokens"] += p_in_i
            out["cache_read_tokens"] += c_read_i
            out["output_tokens"] += e_out_i
            out["billed_tokens"] += billed
            if role == "subagent":
                out["subagent_tokens"] += billed
            else:
                out["orchestrator_tokens"] += billed
            src_key = str(source or "otel")
            client_entry = out["clients"].setdefault(
                src_key,
                {
                    "turns": 0,
                    "input_tokens": 0,
                    "cache_read_tokens": 0,
                    "output_tokens": 0,
                    "billed_tokens": 0,
                },
            )
            client_entry["turns"] += 1
            client_entry["input_tokens"] += p_in_i
            client_entry["cache_read_tokens"] += c_read_i
            client_entry["output_tokens"] += e_out_i
            client_entry["billed_tokens"] += billed
            m_key = str(model_name or src_key)
            out["models"][m_key] = out["models"].get(m_key, 0) + billed
            if isinstance(ts, str) and len(ts) >= 10:
                b_key = ts[5:10]
                out["buckets"][b_key] = out["buckets"].get(b_key, 0) + billed
        return out

    def get_latest_metrics(self, limit: int = 10):
        """Returns the most recent N metric events."""
        with self._get_connection() as conn:
            return conn.execute(
                "SELECT * FROM events WHERE event_type IN ('token_usage', 'session_summary', 'vram_metric', 'system_stat') ORDER BY timestamp DESC LIMIT ?",
                (limit,),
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
