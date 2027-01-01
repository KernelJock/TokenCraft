import os
import json
import tempfile
import pytest
from tokenwhack.migrate_db import migrate_jsonl_to_sqlite
from tokenwhack.db import TelemetryDB

def test_migrate_jsonl_to_sqlite():
    # 1. Create a temporary JSONL file with legacy data
    with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.jsonl') as f:
        jsonl_path = f.name
        f.write(json.dumps({"prompt_eval_count": 10, "eval_count": 20, "model": "gemma4"}) + "\n")
        f.write(json.dumps({"prompt_eval_count": 5, "eval_count": 5, "model": "qwen"}) + "\n")
        f.write("invalid-json\n")
        f.write(json.dumps({"prompt_eval_count": 100, "eval_count": 50, "model": "llama3"}) + "\n")

    # 2. Create a temporary SQLite DB
    with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.db') as db_file:
        db_path = db_file.name

    try:
        # 3. Run migration
        migrate_jsonl_to_sqlite(jsonl_path, db_path)
        
        # 4. Verify migration results in DB
        db = TelemetryDB(db_path=db_path)
        metrics = db.get_latest_metrics(limit=10)
        
        assert len(metrics) == 3  # 2 valid lines + 1 llama3 line (wait, let me check logic)
        # Line 1: gemma4 (10/20)
        # Line 2: qwen (5/5)
        # Line 3: invalid (skipped)
        # Line 4: llama3 (100/50)
        # Actually 3 valid ones.
        
        models_found = [m["model_name"] for m in metrics]
        assert "gemma4" in models_found
        assert "qwen" in models_found
        assert "llama3" in models_found
        
        # Total count check
        total_entries = 0
        conn = db._get_connection()
        total_entries = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        assert total_entries == 3
        conn.close()

    finally:
        # Cleanup
        if os.path.exists(jsonl_path):
            os.remove(jsonl_path)
        if os.path.exists(db_path):
            os.remove(db_path)
