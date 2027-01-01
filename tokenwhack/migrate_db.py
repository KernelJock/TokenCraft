from __future__ import annotations

import os
import json
from datetime import datetime
from tokenwhack.db import TelemetryDB

def migrate_jsonl_to_sqlite(jsonl_path: str, db_path: str):
    """
    Migrates legacy local_telemetry.jsonl data to the new SQLite database.
    """
    db = TelemetryDB(db_path)
    
    if not os.path.exists(jsonl_path):
        print(f"❌ Source file not found: {jsonl_path}")
        return

    print(f"🚀 Starting migration: {jsonl_path} -> {db_path}")
    
    count = 0
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                
                # Mapping Ollama/Local JSONL fields to our new schema
                # Original fields: prompt_eval_count, eval_count, model
                # Note: audit.py shows prompt_eval_count as the input part.
                
                model = entry.get("model", "unknown")
                prompt_tokens = entry.get("prompt_eval_count", 0)
                eval_tokens = entry.get("eval_count", 0)
                
                db.log_event(
                    source="local",
                    event_type="token_usage",
                    model_name=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=eval_tokens,
                    metadata={
                        "legacy_entry": entry,
                        "migration_date": datetime.now().isoformat()
                    }
                )
                count += 1
            except json.JSONDecodeError:
                print(f"⚠️ Skipping invalid JSON line")
            except Exception as e:
                print(f"⚠️ Error processing entry: {e}")

    print(f"✅ Migration complete. Processed {count} entries.")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Migrate TokenWhack legacy JSONL to SQLite")
    parser.add_argument("--jsonl", default=os.path.expanduser("~/.tokenwhack/local_telemetry.jsonl"), help="Path to JSONL file")
    parser.add_argument("--db", default=os.path.expanduser("~/.tokenwhack/telemetry.db"), help="Path to target SQLite DB")
    
    args = parser.parse_args()
    migrate_jsonl_to_sqlite(args.jsonl, args.db)
