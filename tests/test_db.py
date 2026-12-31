import os
import sqlite3
import tempfile
import pytest
from tokencraft.db import TelemetryDB

@pytest.fixture
def temp_db():
    # Create a temporary file for the database
    fd, path = tempfile.mkstemp()
    os.close(fd)
    db = TelemetryDB(db_path=path)
    yield db
    if os.path.exists(path):
        os.remove(path)
    # Also remove WAL/SHM files if they were created
    for ext in [".db-wal", ".db-shm"]:
        if os.path.exists(path + ext):
            os.remove(path + ext)

def test_db_initialization(temp_db):
    conn = temp_db._get_connection()
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='events';")
    row = cursor.fetchone()
    assert row is not None
    assert row[0] == 'events'
    conn.close()

def test_db_logging_and_retrieval(temp_db):
    # Log an event
    temp_db.log_event(
        source="test_source",
        event_type="token_usage",
        model_name="test_model",
        session_id="test_session",
        prompt_tokens=10,
        completion_tokens=20,
        cache_read_tokens=5,
        vram_gb=2.5,
        cpu_usage=15.0,
        metadata={"foo": "bar"}
    )
    
    # Retrieve latest metrics
    metrics = temp_db.get_latest_metrics(limit=1)
    assert len(metrics) == 1
    
    row = metrics[0]
    assert row["source"] == "test_source"
    assert row["event_type"] == "token_usage"
    assert row["model_name"] == "test_model"
    assert row["session_id"] == "test_session"
    assert row["prompt_tokens"] == 10
    assert row["completion_tokens"] == 20
    assert row["cache_read_tokens"] == 5
    assert row["billed_tokens"] == 35 # 10 + 20 + 5
    assert row["vram_gb"] == 2.5
    assert row["cpu_usage"] == 15.0
    assert '"foo": "bar"' in row["metadata"]

def test_db_log_usage_summary(temp_db):
    stats = {
        "input_tokens": 100,
        "output_tokens": 50,
        "cache_read_tokens": 10
    }
    temp_db.log_usage_summary("session-123", "model-abc", stats)
    
    metrics = temp_db.get_latest_metrics(limit=1)
    assert len(metrics) == 1
    assert metrics[0]["model_name"] == "model-abc"
    assert metrics[0]["session_id"] == "session-123"
    assert metrics[0]["billed_tokens"] == 160 # 100+50+10
