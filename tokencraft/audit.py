    import glob
    import json
    import os
    import sys
    from typing import Dict, Any, Optional
    from tokencraft.db import TelemetryDB, DB_PATH

    LEDGER_PATH = os.path.expanduser("~/.tokencraft/local_telemetry.jsonl")

    def get_local_telemetry():
        """Reads local Ollama runs recorded by agy-local."""
        # For the purpose of this migration/transition phase, we maintain the JSONL 
        # reading logic to ensure zero regression while the database is being populated.
        if not os.path.exists(LEDGER_PATH):
            return {"runs": 0, "prompt_tokens": 0, "eval_tokens": 0, "total_tokens": 0, "models": {}}

        runs = 0
        prompt_tokens = 0
        eval_tokens = 0
        models = {}

        with open(LEDGER_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    runs += 1
                    p_in = entry.get("prompt_eval_count", 0)
                    e_out = entry.get("eval_count", 0)
                    prompt_tokens += p_in
                    eval_tokens += e_out
                    m = entry.get("model", "unknown")
                    models.setdefault(m, 0)
                    models[m] += (p_in + e_out)
                except json.JSONDecodeError:
                    continue

        return {
            "runs": runs,
            "prompt_tokens": prompt_tokens,
            "eval_tokens": eval_tokens,
            "total_tokens": prompt_tokens + eval_tokens,
            "models": models
        }
