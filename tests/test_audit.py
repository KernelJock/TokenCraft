from datetime import datetime, timedelta, timezone
import json
import sqlite3
from unittest.mock import patch, mock_open
from tokenwhack.audit import get_local_telemetry, get_rtk_telemetry


def test_get_local_telemetry_empty():
    with patch("os.path.exists", return_value=False):
        result = get_local_telemetry(db_path="/nonexistent/telemetry.db", ledger_path="/nonexistent/ledger.jsonl")
        assert result["runs"] == 0
        assert result["total_tokens"] == 0
        assert result["models"] == {}


def test_get_local_telemetry_valid_data():
    mock_data = (
        json.dumps({"prompt_eval_count": 10, "eval_count": 20, "model": "gemma4"}) + "\n" +
        json.dumps({"prompt_eval_count": 5, "eval_count": 5, "model": "gemma4"}) + "\n" +
        json.dumps({"prompt_eval_count": 100, "eval_count": 50, "model": "qwen"}) + "\n"
    )

    with patch("os.path.exists", side_effect=lambda p: p == "/mock/ledger.jsonl"):
        with patch("builtins.open", mock_open(read_data=mock_data)):
            result = get_local_telemetry(db_path="/nonexistent/telemetry.db", ledger_path="/mock/ledger.jsonl")

            assert result["runs"] == 3
            assert result["prompt_tokens"] == 115
            assert result["eval_tokens"] == 75
            assert result["total_tokens"] == 190
            assert result["models"]["gemma4"] == 40
            assert result["models"]["qwen"] == 150
            assert result["source"] == "jsonl"


def test_get_local_telemetry_corrupt_line():
    mock_data = (
        json.dumps({"prompt_eval_count": 10, "eval_count": 20, "model": "gemma4"}) + "\n" +
        "this is not json\n" +
        json.dumps({"prompt_eval_count": 5, "eval_count": 5, "model": "gemma4"}) + "\n"
    )

    with patch("os.path.exists", side_effect=lambda p: p == "/mock/ledger.jsonl"):
        with patch("builtins.open", mock_open(read_data=mock_data)):
            result = get_local_telemetry(db_path="/nonexistent/telemetry.db", ledger_path="/mock/ledger.jsonl")

            assert result["runs"] == 2
            assert result["total_tokens"] == 40
            assert result["source"] == "jsonl"


def test_get_local_telemetry_sqlite(tmp_path):
    db_path = str(tmp_path / "telemetry.db")
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            model_name TEXT,
            event_type TEXT NOT NULL,
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0
        )
    """)
    conn.executemany(
        "INSERT INTO events (source, model_name, event_type, prompt_tokens, completion_tokens) VALUES (?, ?, ?, ?, ?)",
        [
            ("local", "ollama/gemma4-26b-24k:latest", "token_usage", 200, 50),
            ("local", "ollama/gemma4-26b-24k:latest", "token_usage", 100, 25),
            ("cloud", "gemini-pro", "token_usage", 999, 999),
        ],
    )
    conn.commit()
    conn.close()

    result = get_local_telemetry(db_path=db_path, ledger_path="/nonexistent/ledger.jsonl")
    assert result["source"] == "sqlite"
    assert result["runs"] == 2
    assert result["prompt_tokens"] == 300
    assert result["eval_tokens"] == 75
    assert result["total_tokens"] == 375
    assert result["models"] == {"ollama/gemma4-26b-24k:latest": 375}


def test_get_rtk_telemetry_installed():
    fake_json = json.dumps({
        "summary": {
            "total_commands": 54,
            "total_input": 21574,
            "total_output": 11432,
            "total_saved": 10185,
            "avg_savings_pct": 47.2096,
        }
    })
    with patch("shutil.which", return_value="/opt/homebrew/bin/rtk"), \
         patch("subprocess.check_output", return_value=fake_json):
        res = get_rtk_telemetry()
        assert res["installed"] is True
        assert res["total_commands"] == 54
        assert res["total_saved"] == 10185
        assert res["avg_savings_pct"] == 47.2


def test_get_rtk_telemetry_missing():
    with patch("shutil.which", return_value=None):
        res = get_rtk_telemetry()
        assert res["installed"] is False
        assert res["total_saved"] == 0


def test_get_local_telemetry_sqlite_since_utc(tmp_path):
    db_path = str(tmp_path / "telemetry.db")
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            source TEXT NOT NULL,
            model_name TEXT,
            event_type TEXT NOT NULL,
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0
        )
    """)
    now = datetime.now(timezone.utc)
    old_ts = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    new_ts = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    conn.executemany(
        "INSERT INTO events (timestamp, source, model_name, event_type, prompt_tokens, completion_tokens) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (old_ts, "local", "ollama/gemma4-26b-24k:latest", "token_usage", 500, 100),
            (new_ts, "local", "ollama/gemma4-26b-24k:latest", "token_usage", 120, 30),
        ],
    )
    conn.commit()
    conn.close()

    res = get_local_telemetry(db_path=db_path, ledger_path="/nonexistent.jsonl", since_utc=now - timedelta(days=7))
    assert res["source"] == "sqlite"
    assert res["runs"] == 1
    assert res["total_tokens"] == 150


def test_get_rtk_telemetry_daily_since_utc():
    fake_daily = json.dumps({
        "daily": [
            {"date": "2026-12-01", "commands": 10, "input_tokens": 1000, "output_tokens": 500, "saved_tokens": 500},
            {"date": "2026-12-29", "commands": 5, "input_tokens": 400, "output_tokens": 100, "saved_tokens": 300},
            {"date": "2026-12-30", "commands": 3, "input_tokens": 600, "output_tokens": 300, "saved_tokens": 300},
        ]
    })
    since = datetime(2026, 12, 28, 0, 0, 0, tzinfo=timezone.utc)
    with patch("shutil.which", return_value="/opt/homebrew/bin/rtk"), \
         patch("subprocess.check_output", return_value=fake_daily):
        res = get_rtk_telemetry(since_utc=since)
        assert res["installed"] is True
        assert res["total_commands"] == 8
        assert res["total_input"] == 1000
        assert res["total_saved"] == 600
        assert res["avg_savings_pct"] == 60.0
