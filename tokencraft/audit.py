from datetime import datetime, timedelta, timezone
import glob
import json
import os
import shutil
import sqlite3
import subprocess
from typing import Dict, Any, Optional, Tuple
from tokencraft.db import DB_PATH

LEDGER_PATH = os.path.expanduser("~/.tokencraft/local_telemetry.jsonl")
BRAIN_GLOB = os.path.expanduser("~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl")
VALID_WINDOWS = ("session", "today", "7d", "30d", "all")


def _parse_iso_utc(ts: Optional[str]) -> Optional[datetime]:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _window_bounds(window: str) -> Tuple[Optional[datetime], str]:
    w = (window or "session").strip().lower()
    if w == "today":
        local_now = datetime.now().astimezone()
        local_midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        return local_midnight.astimezone(timezone.utc), "Today"
    if w == "7d":
        return datetime.now(timezone.utc) - timedelta(days=7), "Last 7 days"
    if w == "30d":
        return datetime.now(timezone.utc) - timedelta(days=30), "Last 30 days"
    if w == "all":
        return None, "All time"
    return None, "This Session"


def get_local_telemetry(
    db_path: str = DB_PATH,
    ledger_path: str = LEDGER_PATH,
    since_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Reads local Ollama runs from unified SQLite DB first, falling back to JSONL."""
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
            try:
                if since_utc is not None:
                    cutoff = since_utc.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                    rows = conn.execute(
                        "SELECT model_name, prompt_tokens, completion_tokens "
                        "FROM events WHERE source='local' AND event_type='token_usage' AND timestamp >= ?",
                        (cutoff,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT model_name, prompt_tokens, completion_tokens "
                        "FROM events WHERE source='local' AND event_type='token_usage'"
                    ).fetchall()
            finally:
                conn.close()
            if rows or since_utc is not None:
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

    # Fallback: legacy JSONL ledger (only used when SQLite is absent/unreadable or empty all-time)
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
    since_ts = since_utc.timestamp() if since_utc is not None else None

    with open(ledger_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                if since_ts is not None:
                    ts = float(entry.get("timestamp", 0) or 0)
                    if ts < since_ts:
                        continue
                runs += 1
                p_in = int(entry.get("prompt_eval_count", 0) or 0)
                e_out = int(entry.get("eval_count", 0) or 0)
                prompt_tokens += p_in
                eval_tokens += e_out
                m = entry.get("model", "unknown")
                models[m] = models.get(m, 0) + p_in + e_out
            except (json.JSONDecodeError, TypeError, ValueError):
                continue

    return {
        "runs": runs,
        "prompt_tokens": prompt_tokens,
        "eval_tokens": eval_tokens,
        "total_tokens": prompt_tokens + eval_tokens,
        "models": models,
        "source": "jsonl",
    }


def get_rtk_telemetry(since_utc: Optional[datetime] = None) -> Dict[str, Any]:
    """Reads live CLI output compression stats from `rtk gain` (filtered by date when since_utc is set)."""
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
        args = [rtk_bin, "gain", "--daily", "--format", "json"] if since_utc is not None else [rtk_bin, "gain", "--format", "json"]
        out = subprocess.check_output(
            args,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        payload = json.loads(out)
        if since_utc is not None:
            cutoff_date = since_utc.astimezone().strftime("%Y-%m-%d")
            total_commands = 0
            total_input = 0
            total_output = 0
            total_saved = 0
            for row in payload.get("daily") or []:
                if str(row.get("date", "")) >= cutoff_date:
                    total_commands += int(row.get("commands", 0) or 0)
                    total_input += int(row.get("input_tokens", 0) or 0)
                    total_output += int(row.get("output_tokens", 0) or 0)
                    total_saved += int(row.get("saved_tokens", 0) or 0)
            avg_pct = round((float(total_saved) / float(total_input)) * 100.0, 1) if total_input > 0 else 0.0
            return {
                "installed": True,
                "total_commands": total_commands,
                "total_input": total_input,
                "total_output": total_output,
                "total_saved": total_saved,
                "avg_savings_pct": avg_pct,
            }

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


def _accumulate_transcript(
    tpath: str,
    agg: Dict[str, Any],
    since_utc: Optional[datetime] = None,
) -> Tuple[Optional[datetime], int]:
    """Accumulates token rows from one transcript file; returns (earliest_dt, matched_turns)."""
    earliest: Optional[datetime] = None
    matched = 0
    if not os.path.exists(tpath):
        return earliest, matched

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
                agg["session_id"] = entry["session_id"]

            dt = _parse_iso_utc(entry.get("created_at"))
            if since_utc is not None and dt is not None and dt < since_utc:
                continue

            in_tokens = int(entry.get("input_tokens", 0) or 0)
            cache_read = int(entry.get("cache_read_tokens", 0) or 0)
            out_tokens = int(entry.get("output_tokens", 0) or 0)

            if in_tokens == 0 and cache_read == 0 and out_tokens == 0:
                continue

            if dt is not None and (earliest is None or dt < earliest):
                earliest = dt

            if "billed_tokens" in entry and entry["billed_tokens"] is not None:
                agg["_explicit_billed_sum"] += int(entry["billed_tokens"])
                agg["_saw_explicit_billed"] = True

            agg["input_tokens"] += in_tokens
            agg["cache_read_tokens"] += cache_read
            agg["output_tokens"] += out_tokens
            agg["total_turns"] += 1
            matched += 1

            model = entry.get("model") or "unknown"
            agg["cloud_models"][model] = agg["cloud_models"].get(model, 0) + in_tokens + out_tokens

    return earliest, matched


def _finalize_audit(agg: Dict[str, Any], local: Dict[str, Any], rtk: Dict[str, Any]) -> Dict[str, Any]:
    explicit_sum = agg.pop("_explicit_billed_sum", 0)
    saw_explicit = agg.pop("_saw_explicit_billed", False)
    agg["billed_tokens"] = explicit_sum if saw_explicit else (agg["input_tokens"] + agg["output_tokens"])
    agg["total_cloud_tokens"] = agg["input_tokens"] + agg["cache_read_tokens"] + agg["output_tokens"]

    prompt_total = agg["input_tokens"] + agg["cache_read_tokens"]
    if prompt_total > 0:
        agg["cache_hit_rate"] = round((float(agg["cache_read_tokens"]) / float(prompt_total)) * 100.0, 1)

    local_total = int(local.get("total_tokens", 0) or 0)
    rtk_saved = int(rtk.get("total_saved", 0) or 0)
    combined = local_total + agg["billed_tokens"]
    if combined > 0:
        agg["offload_ratio"] = round((float(local_total) / float(combined)) * 100.0, 1)

    combined_saved = local_total + rtk_saved
    total_demand = combined_saved + agg["billed_tokens"]
    agg["combined_saved_tokens"] = combined_saved
    agg["combined_savings_ratio"] = (
        round((float(combined_saved) / float(total_demand)) * 100.0, 1) if total_demand > 0 else 0.0
    )

    agg["local"] = local
    agg["rtk"] = rtk
    return agg


def parse_transcript(
    tpath: str,
    since_utc: Optional[datetime] = None,
    window: str = "session",
    window_label: Optional[str] = None,
) -> Dict[str, Any]:
    """Parses a JSONL transcript file and combines cloud metrics with matching local + RTK telemetry."""
    label = window_label or _window_bounds(window)[1]
    agg: Dict[str, Any] = {
        "session_id": _derive_session_id(tpath),
        "transcript_path": tpath,
        "window": window,
        "window_label": label,
        "session_count": 1,
        "cache_hit_rate": 0.0,
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "billed_tokens": 0,
        "total_cloud_tokens": 0,
        "total_turns": 0,
        "cloud_models": {},
        "offload_ratio": 0.0,
        "_explicit_billed_sum": 0,
        "_saw_explicit_billed": False,
    }

    earliest, _ = _accumulate_transcript(tpath, agg, since_utc=since_utc)
    effective_since = since_utc if since_utc is not None else (earliest if window == "session" else None)
    local = get_local_telemetry(since_utc=effective_since)
    rtk = get_rtk_telemetry(since_utc=effective_since)
    return _finalize_audit(agg, local, rtk)


def collect_audit(
    window: str = "session",
    session_id: Optional[str] = None,
    explicit_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Collects unified Cloud + Local + RTK telemetry for a given timeframe window."""
    w = (window or "session").strip().lower()
    if w not in VALID_WINDOWS:
        w = "session"

    if w == "session" or session_id or explicit_path:
        tpath = find_transcript(session_id=session_id, explicit_path=explicit_path)
        if not tpath:
            return None
        since_utc, label = _window_bounds(w)
        return parse_transcript(tpath, since_utc=since_utc, window=w, window_label=label)

    since_utc, label = _window_bounds(w)
    candidates = glob.glob(BRAIN_GLOB)
    if since_utc is not None:
        cutoff_mtime = since_utc.timestamp()
        candidates = [p for p in candidates if os.path.getmtime(p) >= cutoff_mtime]

    agg: Dict[str, Any] = {
        "session_id": "0 sessions",
        "transcript_path": "",
        "window": w,
        "window_label": label,
        "session_count": 0,
        "cache_hit_rate": 0.0,
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "billed_tokens": 0,
        "total_cloud_tokens": 0,
        "total_turns": 0,
        "cloud_models": {},
        "offload_ratio": 0.0,
        "_explicit_billed_sum": 0,
        "_saw_explicit_billed": False,
    }

    session_count = 0
    for path in candidates:
        _, matched = _accumulate_transcript(path, agg, since_utc=since_utc)
        if matched > 0:
            session_count += 1

    agg["session_count"] = session_count
    agg["session_id"] = f"{session_count} sessions" if session_count != 1 else "1 session"
    local = get_local_telemetry(since_utc=since_utc)
    rtk = get_rtk_telemetry(since_utc=since_utc)
    return _finalize_audit(agg, local, rtk)


def print_audit_report(data: Dict[str, Any]):
    """Prints a readable Cloud vs Local token usage summary."""
    local = data.get("local") or {}
    print("=" * 60)
    print("📊 TokenCraft Audit: Cloud vs Local Token Usage")
    print("=" * 60)
    print(f"Timeframe:          {data.get('window_label', 'This Session')}")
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

    local_total = int(local.get("total_tokens", 0) or 0)
    rtk_saved = int(rtk.get("total_saved", 0) or 0)
    combined_saved = int(data.get("combined_saved_tokens", local_total + rtk_saved) or 0)
    combined_ratio = float(data.get("combined_savings_ratio", data.get("offload_ratio", 0.0)) or 0.0)
    print(f"\n[Offload Share]")
    print(f"  Local offload:    {data.get('offload_ratio', 0.0)}% (local / (local + cloud billed))")
    print(f"  Combined saved:   {combined_saved:,} ({combined_ratio}% | {local_total:,} local + {rtk_saved:,} RTK)")
    print("=" * 60)
