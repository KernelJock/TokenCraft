import glob
import json
import os
import shutil
import sqlite3
import subprocess
from typing import Dict, Any, Optional
from tokencraft.db import DB_PATH

LEDGER_PATH = os.path.expanduser("~/.tokencraft/local_telemetry.jsonl")
BRAIN_GLOB = os.path.expanduser("~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl")


def get_local_telemetry(db_path: str = DB_PATH, ledger_path: str = LEDGER_PATH) -> Dict[str, Any]:
    """Reads local Ollama runs from unified SQLite DB first, falling back to JSONL."""
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
            try:
                rows = conn.execute(
                    "SELECT model_name, prompt_tokens, completion_tokens "
                    "FROM events WHERE source='local' AND event_type='token_usage'"
                ).fetchall()
            finally:
                conn.close()
            if rows:
                runs = 0
                prompt_tokens = 0
                eval_tokens = 0
                models: Dict[str, int] = {}
                for model_name, p_in, e_out in rows:
                    runs += 1
                    p_in = int(p_in or 0)
                    e_out = int(e_out or 0)
                    prompt_tokens += p_in
                    eval_tokens += e_out
                    m = model_name or "unknown"
                    models[m] = models.get(m, 0) + p_in + e_out
                return {
                    "runs": runs,
                    "prompt_tokens": prompt_tokens,
                    "eval_tokens": eval_tokens,
                    "total_tokens": prompt_tokens + eval_tokens,
                    "models": models,
                    "source": "sqlite",
                }
        except Exception:
            pass

    # Fallback: legacy JSONL ledger (only used when SQLite has zero local rows)
    if not os.path.exists(ledger_path):
        return {
            "runs": 0,
            "prompt_tokens": 0,
            "eval_tokens": 0,
            "total_tokens": 0,
            "models": {},
            "source": "none",
        }

    runs = 0
    prompt_tokens = 0
    eval_tokens = 0
    models = {}

    with open(ledger_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                runs += 1
                p_in = int(entry.get("prompt_eval_count", 0) or 0)
                e_out = int(entry.get("eval_count", 0) or 0)
                prompt_tokens += p_in
                eval_tokens += e_out
                m = entry.get("model", "unknown")
                models[m] = models.get(m, 0) + p_in + e_out
            except json.JSONDecodeError:
                continue

    return {
        "runs": runs,
        "prompt_tokens": prompt_tokens,
        "eval_tokens": eval_tokens,
        "total_tokens": prompt_tokens + eval_tokens,
        "models": models,
        "source": "jsonl",
    }


def find_transcript(session_id: Optional[str] = None, explicit_path: Optional[str] = None) -> Optional[str]:
    """Finds an Antigravity session transcript (or legacy ~/.tokencraft transcript)."""
    if explicit_path and os.path.exists(explicit_path):
        return explicit_path

    if session_id:
        agy_path = os.path.expanduser(
            f"~/.gemini/antigravity/brain/{session_id}/.system_generated/logs/transcript.jsonl"
        )
        if os.path.exists(agy_path):
            return agy_path
        legacy_path = os.path.expanduser(f"~/.tokencraft/session_{session_id}.jsonl")
        if os.path.exists(legacy_path):
            return legacy_path
        return None

    candidates = glob.glob(BRAIN_GLOB)
    if candidates:
        candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        return candidates[0]

    fallback = os.path.expanduser("~/.tokencraft/transcript.jsonl")
    if os.path.exists(fallback):
        return fallback

    return None


def _derive_session_id(tpath: str) -> str:
    norm = os.path.normpath(tpath)
    parts = norm.split(os.sep)
    if "brain" in parts:
        idx = parts.index("brain")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return "unknown"


def get_rtk_telemetry() -> Dict[str, Any]:
    """Reads live CLI output compression stats from `rtk gain --format json`."""
    empty = {
        "installed": False,
        "total_commands": 0,
        "total_input": 0,
        "total_output": 0,
        "total_saved": 0,
        "avg_savings_pct": 0.0,
    }
    rtk_bin = shutil.which("rtk")
    if not rtk_bin:
        return empty

    try:
        out = subprocess.check_output(
            [rtk_bin, "gain", "--format", "json"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        payload = json.loads(out)
        summary = payload.get("summary") or {}
        return {
            "installed": True,
            "total_commands": int(summary.get("total_commands", 0) or 0),
            "total_input": int(summary.get("total_input", 0) or 0),
            "total_output": int(summary.get("total_output", 0) or 0),
            "total_saved": int(summary.get("total_saved", 0) or 0),
            "avg_savings_pct": round(float(summary.get("avg_savings_pct", 0.0) or 0.0), 1),
        }
    except Exception:
        return {**empty, "installed": True}


def parse_transcript(tpath: str) -> Dict[str, Any]:
    """Parses a JSONL transcript file and combines cloud metrics with local + RTK telemetry."""
    local = get_local_telemetry()
    rtk = get_rtk_telemetry()
    data: Dict[str, Any] = {
        "session_id": _derive_session_id(tpath),
        "transcript_path": tpath,
        "cache_hit_rate": 0.0,
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "billed_tokens": 0,
        "total_cloud_tokens": 0,
        "total_turns": 0,
        "cloud_models": {},
        "local": local,
        "rtk": rtk,
        "offload_ratio": 0.0,
    }

    if not os.path.exists(tpath):
        return data

    explicit_billed_sum = 0
    saw_explicit_billed = False

    with open(tpath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            if entry.get("session_id"):
                data["session_id"] = entry["session_id"]

            in_tokens = int(entry.get("input_tokens", 0) or 0)
            cache_read = int(entry.get("cache_read_tokens", 0) or 0)
            out_tokens = int(entry.get("output_tokens", 0) or 0)

            if in_tokens == 0 and cache_read == 0 and out_tokens == 0:
                continue

            if "billed_tokens" in entry and entry["billed_tokens"] is not None:
                explicit_billed_sum += int(entry["billed_tokens"])
                saw_explicit_billed = True

            data["input_tokens"] += in_tokens
            data["cache_read_tokens"] += cache_read
            data["output_tokens"] += out_tokens
            data["total_turns"] += 1

            model = entry.get("model") or "unknown"
            data["cloud_models"][model] = data["cloud_models"].get(model, 0) + in_tokens + out_tokens

    data["billed_tokens"] = (
        explicit_billed_sum if saw_explicit_billed else (data["input_tokens"] + data["output_tokens"])
    )
    data["total_cloud_tokens"] = data["input_tokens"] + data["cache_read_tokens"] + data["output_tokens"]

    prompt_total = data["input_tokens"] + data["cache_read_tokens"]
    if prompt_total > 0:
        data["cache_hit_rate"] = round((float(data["cache_read_tokens"]) / float(prompt_total)) * 100.0, 1)

    local_total = int(local.get("total_tokens", 0) or 0)
    combined = local_total + data["billed_tokens"]
    if combined > 0:
        data["offload_ratio"] = round((float(local_total) / float(combined)) * 100.0, 1)

    return data


def print_audit_report(data: Dict[str, Any]):
    """Prints a readable Cloud vs Local token usage summary."""
    local = data.get("local") or {}
    print("=" * 60)
    print("📊 TokenCraft Audit: Cloud vs Local Token Usage")
    print("=" * 60)
    print(f"Session:            {data.get('session_id', 'unknown')}")
    print(f"\n[Cloud — Antigravity]")
    print(f"  Turns:            {data.get('total_turns', 0):,}")
    print(f"  Uncached input:   {data.get('input_tokens', 0):,}")
    print(f"  Cache read:       {data.get('cache_read_tokens', 0):,} ({data.get('cache_hit_rate', 0.0)}% hit rate)")
    print(f"  Output:           {data.get('output_tokens', 0):,}")
    print(f"  Billed tokens:    {data.get('billed_tokens', 0):,}")
    print(f"  Total context:    {data.get('total_cloud_tokens', 0):,}")
    cloud_models = data.get("cloud_models") or {}
    if cloud_models:
        print("  Models:")
        for m, tok in sorted(cloud_models.items(), key=lambda x: -x[1]):
            print(f"    • {m}: {tok:,} billed tokens")

    print(f"\n[Local — Ollama / agy-local / OpenCode ({local.get('source', 'none')})]")
    print(f"  Runs:             {local.get('runs', 0):,}")
    print(f"  Prompt tokens:    {local.get('prompt_tokens', 0):,}")
    print(f"  Eval tokens:      {local.get('eval_tokens', 0):,}")
    print(f"  Total tokens:     {local.get('total_tokens', 0):,}")
    local_models = local.get("models") or {}
    if local_models:
        print("  Models:")
        for m, tok in sorted(local_models.items(), key=lambda x: -x[1]):
            print(f"    • {m}: {tok:,} tokens")

    rtk = data.get("rtk") or {}
    if rtk.get("installed"):
        print(f"\n[RTK — CLI Output Compression]")
        print(f"  Commands:         {rtk.get('total_commands', 0):,}")
        print(f"  Tokens saved:     {rtk.get('total_saved', 0):,} ({rtk.get('avg_savings_pct', 0.0)}% avg savings)")
        print(f"  Raw -> Filtered:  {rtk.get('total_input', 0):,} -> {rtk.get('total_output', 0):,}")

    print(f"\n[Offload Share]")
    print(f"  Local offload:    {data.get('offload_ratio', 0.0)}% (local / (local + cloud billed))")
    print("=" * 60)
