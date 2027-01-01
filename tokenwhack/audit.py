from __future__ import annotations

from datetime import datetime, timedelta, timezone
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
from typing import Dict, Any, Optional, Tuple
from tokenwhack.collectors import collect_claude_code, collect_codex_cli
from tokenwhack.db import DB_PATH
from tokenwhack.routing_profiles import ROUTING_PROFILES, get_active_routing_profile


def _active_max_local_files() -> int:
    profile = get_active_routing_profile()
    return int(ROUTING_PROFILES[profile]["max_files"])

LEDGER_PATH = os.path.expanduser("~/.tokenwhack/local_telemetry.jsonl")
BRAIN_GLOB = os.path.expanduser("~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl")
TRANSCRIPT_CACHE_PATH = os.path.expanduser("~/.tokenwhack/transcript_cache.json")
VALID_WINDOWS = ("session", "today", "7d", "30d", "all")
_BUILD_TEST_RE = re.compile(
    r"\b(cargo\s+(check|clippy|test|build)|pytest|npm\s+(run\s+)?test|tsc|eslint|ruff)\b"
)
_REPO_PATH_RE = re.compile(r"(/Users/[^/\s\"'\\]+(?:/Documents)?/Developer/([^/\s\"'\\;&|`]+))")
_NOISY_READ_RE = re.compile(r"(Cargo\.lock|package-lock\.json|/target/|/node_modules/)")


def _extract_repo_from_text(text: str) -> Optional[tuple]:
    if not text:
        return None
    m = _REPO_PATH_RE.search(text)
    if m and os.path.isdir(m.group(1)):
        return (m.group(2), m.group(1))
    return None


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
    """Reads live CLI output compression stats from `rtk gain` with RTK_PRO_HINT=0 (no interactive TUI)."""
    empty = {
        "installed": False,
        "total_commands": 0,
        "total_input": 0,
        "total_output": 0,
        "total_saved": 0,
        "avg_savings_pct": 0.0,
        "proxy_local_tokens": 0,
    }
    rtk_bin = shutil.which("rtk")
    if not rtk_bin:
        return empty

    rtk_env = {**os.environ, "RTK_PRO_HINT": "0"}
    try:
        out = None
        if since_utc is not None:
            for args in (
                [rtk_bin, "gain", "--all", "--daily", "--format", "json"],
                [rtk_bin, "gain", "--daily", "--format", "json"],
            ):
                try:
                    out = subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=5, env=rtk_env)
                    break
                except subprocess.CalledProcessError:
                    continue
        else:
            for args in (
                [rtk_bin, "gain", "--all", "--format", "json"],
                [rtk_bin, "gain", "--format", "json"],
            ):
                try:
                    out = subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=5, env=rtk_env)
                    break
                except subprocess.CalledProcessError:
                    continue
        if out is None:
            return empty
        payload = json.loads(out)
        proxy_local_tokens = int((payload.get("summary") or payload).get("proxy_local_tokens", 0) or 0)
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
                "proxy_local_tokens": proxy_local_tokens,
            }

        summary = payload.get("summary") or {}
        return {
            "installed": True,
            "total_commands": int(summary.get("total_commands", 0) or 0),
            "total_input": int(summary.get("total_input", 0) or 0),
            "total_output": int(summary.get("total_output", 0) or 0),
            "total_saved": int(summary.get("total_saved", 0) or 0),
            "avg_savings_pct": round(float(summary.get("avg_savings_pct", 0.0) or 0.0), 1),
            "proxy_local_tokens": proxy_local_tokens,
        }
    except Exception:
        return {**empty, "installed": True}


CACHE_MISS_MULTIPLIER = 8.0
CACHE_WRITE_MULTIPLIER = 1.25


def evaluate_compact_breakeven(
    latest_ctx: int,
    cache_hit_rate: float,
    turns: int,
    horizon_turns: int = 12,
    cache_write_multiplier: float = CACHE_WRITE_MULTIPLIER,
) -> Dict[str, Any]:
    """Computes whether /compact pays off given ~8x uncached-vs-cached reads and 1.25x cache-write cost."""
    if latest_ctx <= 0:
        return {
            "recommend": False,
            "cache_miss_multiplier": int(CACHE_MISS_MULTIPLIER),
            "cache_write_multiplier": cache_write_multiplier,
            "rewrite_cost": 0,
            "projected_net_savings": 0,
            "break_even_turns": None,
            "reason": "",
        }
    # Compaction keeps ~30% summary and invalidates prefix cache once (8x uncached * 1.25x cache-write)
    rewrite_cost = int(latest_ctx * 0.30 * CACHE_MISS_MULTIPLIER * cache_write_multiplier)
    miss_ratio = max(0.0, (100.0 - cache_hit_rate) / 100.0)
    per_turn_savings = (latest_ctx * 0.70) * (1.0 + miss_ratio * (CACHE_MISS_MULTIPLIER - 1.0))
    projected_savings = int(per_turn_savings * horizon_turns)
    net_savings = projected_savings - rewrite_cost
    break_even_turns = round(rewrite_cost / per_turn_savings, 1) if per_turn_savings > 0 else None

    if latest_ctx >= 160_000:
        return {
            "recommend": True,
            "cache_miss_multiplier": int(CACHE_MISS_MULTIPLIER),
            "cache_write_multiplier": cache_write_multiplier,
            "rewrite_cost": rewrite_cost,
            "projected_net_savings": net_savings,
            "break_even_turns": break_even_turns,
            "reason": f"Context reached {latest_ctx // 1000}K tokens (long-context degradation) — run /compact",
        }
    if latest_ctx >= 80_000 and turns >= 15 and net_savings > 0:
        return {
            "recommend": True,
            "cache_miss_multiplier": int(CACHE_MISS_MULTIPLIER),
            "cache_write_multiplier": cache_write_multiplier,
            "rewrite_cost": rewrite_cost,
            "projected_net_savings": net_savings,
            "break_even_turns": break_even_turns,
            "reason": (
                f"/compact breaks even in ~{break_even_turns} turns (saves ~{net_savings // 1000}K eq. tokens "
                f"over {horizon_turns} turns; factors {cache_write_multiplier}x cache-write & ~8x miss penalty)"
            ),
        }
    return {
        "recommend": False,
        "cache_miss_multiplier": int(CACHE_MISS_MULTIPLIER),
        "cache_write_multiplier": cache_write_multiplier,
        "rewrite_cost": rewrite_cost,
        "projected_net_savings": net_savings,
        "break_even_turns": break_even_turns,
        "reason": "",
    }


def find_transcript(session_id: Optional[str] = None, explicit_path: Optional[str] = None) -> Optional[str]:
    """Finds an Antigravity session transcript (or ~/.tokenwhack transcript)."""
    if explicit_path and os.path.exists(explicit_path):
        return explicit_path

    if session_id:
        agy_path = os.path.expanduser(
            f"~/.gemini/antigravity/brain/{session_id}/.system_generated/logs/transcript.jsonl"
        )
        if os.path.exists(agy_path):
            return agy_path
        local_path = os.path.expanduser(f"~/.tokenwhack/session_{session_id}.jsonl")
        if os.path.exists(local_path):
            return local_path
        return None

    candidates = glob.glob(BRAIN_GLOB)
    if candidates:
        candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        return candidates[0]

    fallback = os.path.expanduser("~/.tokenwhack/transcript.jsonl")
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

    last_was_build_cmd = False
    pending_build_failure = False
    missed = agg["missed_local_offloads"]
    repos = agg.setdefault("_repos", {})
    active_repo: Optional[tuple] = None
    turn_idx = 0
    recent_local_paths: Dict[str, int] = {}
    waste_files = agg.setdefault("_escalation_waste_files", [])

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

            entry_type = entry.get("type")
            if entry_type == "PLANNER_RESPONSE":
                tool_calls = entry.get("tool_calls") or []
                if tool_calls:
                    delegated_local = False
                    edit_count = 0
                    write_count = 0
                    saw_build_cmd = False
                    for tc in tool_calls:
                        tc_name = tc.get("name") or ""
                        tc_args = tc.get("args") or {}
                        path_arg = str(tc_args.get("Path") or "")
                        cmd_arg = str(tc_args.get("CommandLine") or "")
                        found_repo = _extract_repo_from_text(path_arg) or _extract_repo_from_text(cmd_arg)
                        if found_repo:
                            active_repo = found_repo

                        if tc_name == "read_file":
                            s_line = tc_args.get("StartLine")
                            e_line = tc_args.get("EndLine")
                            if _NOISY_READ_RE.search(path_arg) or (
                                path_arg.endswith((".py", ".rs", ".ts", ".js", ".swift"))
                                and e_line is not None and s_line is not None and (int(e_line) - int(s_line)) > 350
                            ):
                                agg["_unscoped_reads"] = agg.get("_unscoped_reads", 0) + 1
                        elif tc_name == "invoke_subagent":
                            type_name = str(tc_args.get("TypeName") or "")
                            if "local-coder" in type_name or "rust-fixer" in type_name:
                                delegated_local = True
                        elif tc_name == "run_command":
                            if "agy-local" in cmd_arg:
                                delegated_local = True
                            elif _BUILD_TEST_RE.search(cmd_arg):
                                saw_build_cmd = True
                        elif tc_name == "edit_file":
                            edit_count += 1
                            if not delegated_local and path_arg:
                                prev_t = recent_local_paths.get(path_arg)
                                if prev_t is not None and (turn_idx - prev_t) <= 5:
                                    base_name = os.path.basename(path_arg)
                                    if base_name not in waste_files:
                                        waste_files.append(base_name)
                                    agg["_escalation_waste_count"] = agg.get("_escalation_waste_count", 0) + 1
                                    recent_local_paths.pop(path_arg, None)
                        elif tc_name == "write_file":
                            write_count += 1
                            if not delegated_local and path_arg:
                                prev_t = recent_local_paths.get(path_arg)
                                if prev_t is not None and (turn_idx - prev_t) <= 5:
                                    base_name = os.path.basename(path_arg)
                                    if base_name not in waste_files:
                                        waste_files.append(base_name)
                                    agg["_escalation_waste_count"] = agg.get("_escalation_waste_count", 0) + 1
                                    recent_local_paths.pop(path_arg, None)

                    turn_missed = False
                    if delegated_local:
                        missed["local_delegations"] += 1
                        pending_build_failure = False
                        for tc in tool_calls:
                            tc_args = tc.get("args") or {}
                            for key in ("Path", "Prompt"):
                                val = str(tc_args.get(key) or "")
                                if val and "/" in val and key == "Path":
                                    recent_local_paths[val] = turn_idx
                                elif val:
                                    for tok in val.split():
                                        if tok.endswith((".py", ".rs", ".ts", ".js", ".swift", ".go")):
                                            recent_local_paths[tok.strip("`'\",()")] = turn_idx
                        turn_idx += 1
                    elif pending_build_failure and (edit_count + write_count) > 0:
                        missed["repair_loops"] += 1
                        pending_build_failure = False
                        turn_missed = True
                    elif edit_count >= 1 and edit_count <= _active_max_local_files() and write_count == 0:
                        missed["single_file_edits"] += 1
                        turn_missed = True

                    if turn_missed and active_repo:
                        r_name, r_path = active_repo
                        r_entry = repos.setdefault(r_name, {"name": r_name, "path": r_path, "cloud_tokens": 0, "missed_local": 0})
                        r_entry["missed_local"] += 1

                    if not delegated_local:
                        turn_idx += 1
                    last_was_build_cmd = saw_build_cmd
            elif entry_type == "GENERIC":
                exit_code = entry.get("exit_code")
                if exit_code is not None:
                    if exit_code != 0 and last_was_build_cmd:
                        pending_build_failure = True
                    last_was_build_cmd = False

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
            turn_billed = in_tokens + out_tokens
            agg["cloud_models"][model] = agg["cloud_models"].get(model, 0) + turn_billed
            agg["_latest_context_tokens"] = in_tokens + cache_read

            if active_repo:
                r_name, r_path = active_repo
                r_entry = repos.setdefault(r_name, {"name": r_name, "path": r_path, "cloud_tokens": 0, "missed_local": 0})
                r_entry["cloud_tokens"] += turn_billed

            if dt is not None:
                bucket_fmt = "%H:00" if agg.get("window") in ("session", "today") else "%m-%d"
                b_key = dt.astimezone().strftime(bucket_fmt)
                buckets = agg.setdefault("_cloud_buckets", {})
                buckets[b_key] = buckets.get(b_key, 0) + turn_billed

    return earliest, matched


def _build_local_buckets(window: str, since_utc: Optional[datetime] = None) -> Dict[str, int]:
    buckets: Dict[str, int] = {}
    if not os.path.exists(DB_PATH):
        return buckets
    bucket_fmt = "%H:00" if window in ("session", "today") else "%m-%d"
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        rows = conn.execute(
            "SELECT timestamp, prompt_tokens, completion_tokens FROM events WHERE source = 'local'"
        ).fetchall()
        conn.close()
        for ts, p_tok, c_tok in rows:
            dt = _parse_iso_utc(str(ts)) if ts else None
            if dt is None:
                continue
            if since_utc is not None and dt < since_utc:
                continue
            b_key = dt.astimezone().strftime(bucket_fmt)
            buckets[b_key] = buckets.get(b_key, 0) + int(p_tok or 0) + int(c_tok or 0)
    except Exception:
        pass
    return buckets


def _finalize_audit(
    agg: Dict[str, Any],
    local: Dict[str, Any],
    rtk: Dict[str, Any],
    since_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    explicit_sum = agg.pop("_explicit_billed_sum", 0)
    saw_explicit = agg.pop("_saw_explicit_billed", False)
    cloud_buckets = agg.pop("_cloud_buckets", {})
    repos_map = agg.pop("_repos", {})
    latest_ctx = int(agg.pop("_latest_context_tokens", 0) or 0)
    unscoped_reads = int(agg.pop("_unscoped_reads", 0) or 0)
    agg["billed_tokens"] = explicit_sum if saw_explicit else (agg["input_tokens"] + agg["output_tokens"])
    agg["total_cloud_tokens"] = agg["input_tokens"] + agg["cache_read_tokens"] + agg["output_tokens"]

    raw_local_total = int(local.get("total_tokens", 0) or 0)
    proxy_local = int(rtk.get("proxy_local_tokens", 0) or 0)
    # Prevent double-counting tokens routed through rtk-proxy against local Ollama/MLX totals
    rtk_proxy_deduped = proxy_local > 0 and raw_local_total > 0
    local_total = max(0, raw_local_total - proxy_local) if rtk_proxy_deduped else raw_local_total
    agg["rtk_proxy_deduped"] = rtk_proxy_deduped
    rtk_saved = int(rtk.get("total_saved", 0) or 0)
    antigravity_billed = agg["billed_tokens"]

    # Merge OTel receiver telemetry (preferred over JSONL scrapers when active in last 10m)
    from tokenwhack.db import TelemetryDB
    from tokenwhack.otel_receiver import REMOTE_SCOPE_NOTE

    otel_active_10m: list = []
    otel_deduped_clients: list = []
    orchestrator_tokens = 0
    subagent_tokens = 0
    extra_clients: List[Dict[str, Any]] = []
    if agg.get("window") != "session":
        try:
            tdb = TelemetryDB()
            otel_active_10m = tdb.active_otel_clients(within_minutes=10)
            otel_tel = tdb.get_otel_telemetry(since_utc=since_utc)
            orchestrator_tokens = int(otel_tel.get("orchestrator_tokens", 0) or 0)
            subagent_tokens = int(otel_tel.get("subagent_tokens", 0) or 0)
            if otel_tel.get("turns", 0) > 0:
                agg["input_tokens"] += otel_tel["input_tokens"]
                agg["cache_read_tokens"] += otel_tel["cache_read_tokens"]
                agg["output_tokens"] += otel_tel["output_tokens"]
                agg["billed_tokens"] += otel_tel["billed_tokens"]
                agg["total_cloud_tokens"] += (
                    otel_tel["input_tokens"] + otel_tel["cache_read_tokens"] + otel_tel["output_tokens"]
                )
                agg["total_turns"] += otel_tel["turns"]
                for m_k, m_v in otel_tel["models"].items():
                    agg["cloud_models"][m_k] = agg["cloud_models"].get(m_k, 0) + m_v
                for c_name, c_stats in otel_tel["clients"].items():
                    label = {"claude_code": "Claude Code", "codex": "Codex CLI", "opencode": "OpenCode"}.get(c_name, c_name)
                    extra_clients.append({"name": label, "tokens": c_stats["billed_tokens"], "kind": "cloud"})
                    if c_name in otel_active_10m or c_stats["turns"] > 0:
                        otel_deduped_clients.append(c_name)
        except Exception:
            pass

        for client_id, collector in (("claude_code", collect_claude_code), ("codex", collect_codex_cli)):
            if client_id in otel_active_10m or client_id in otel_deduped_clients:
                continue
            c_res = collector(since_utc=since_utc)
            if c_res["turns"] > 0:
                extra_clients.append({"name": c_res["client"], "tokens": c_res["billed_tokens"], "kind": "cloud"})
                agg["input_tokens"] += c_res["input_tokens"]
                agg["cache_read_tokens"] += c_res["cache_read_tokens"]
                agg["output_tokens"] += c_res["output_tokens"]
                agg["billed_tokens"] += c_res["billed_tokens"]
                agg["total_cloud_tokens"] += c_res["input_tokens"] + c_res["cache_read_tokens"] + c_res["output_tokens"]
                agg["total_turns"] += c_res["turns"]
                for m_k, m_v in c_res["models"].items():
                    agg["cloud_models"][m_k] = agg["cloud_models"].get(m_k, 0) + m_v
                if agg.get("window") not in ("session", "today"):
                    for b_k, b_v in c_res["buckets"].items():
                        cloud_buckets[b_k] = cloud_buckets.get(b_k, 0) + b_v
                for r_name, r_val in c_res["repos"].items():
                    existing = repos_map.setdefault(r_name, {"name": r_name, "path": r_val["path"], "cloud_tokens": 0, "missed_local": 0})
                    existing["cloud_tokens"] += r_val["cloud_tokens"]

    agg["orchestrator_tokens"] = orchestrator_tokens
    agg["subagent_tokens"] = subagent_tokens
    agg["otel_deduped_clients"] = sorted(set(otel_deduped_clients))
    agg["remote_scope_note"] = REMOTE_SCOPE_NOTE

    clients: List[Dict[str, Any]] = []
    if antigravity_billed > 0:
        clients.append({"name": "Antigravity", "tokens": int(antigravity_billed), "kind": "cloud"})
    clients.extend(extra_clients)
    if local_total > 0:
        clients.append({"name": "Local GPU", "tokens": int(local_total), "kind": "local"})
    if rtk_saved > 0:
        clients.append({"name": "RTK CLI", "tokens": int(rtk_saved), "kind": "rtk"})
    agg["clients"] = clients

    prompt_total = agg["input_tokens"] + agg["cache_read_tokens"]
    if prompt_total > 0:
        agg["cache_hit_rate"] = round((float(agg["cache_read_tokens"]) / float(prompt_total)) * 100.0, 1)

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
    missed = agg.get("missed_local_offloads") or {}
    missed["total_missed"] = int(missed.get("repair_loops", 0)) + int(missed.get("single_file_edits", 0))
    agg["missed_local_offloads"] = missed

    # Timeline for Swift Charts
    local_buckets = _build_local_buckets(agg.get("window", "session"), since_utc=since_utc)
    all_keys = sorted(set(cloud_buckets.keys()) | set(local_buckets.keys()))[-12:]
    agg["timeline"] = [
        {
            "label": k,
            "cloud_billed": int(cloud_buckets.get(k, 0)),
            "local_tokens": int(local_buckets.get(k, 0)),
        }
        for k in all_keys
    ]

    # Model / Engine Breakdown for Charts
    breakdown: List[Dict[str, Any]] = []
    for m_name, m_tok in (agg.get("cloud_models") or {}).items():
        if m_tok > 0:
            breakdown.append({"name": m_name, "tokens": int(m_tok), "kind": "cloud"})
    for m_name, m_tok in (local.get("models") or {}).items():
        if m_tok > 0:
            breakdown.append({"name": m_name, "tokens": int(m_tok), "kind": "local"})
    if rtk_saved > 0:
        breakdown.append({"name": "RTK CLI Compression", "tokens": int(rtk_saved), "kind": "rtk"})
    breakdown.sort(key=lambda x: -x["tokens"])
    agg["model_breakdown"] = breakdown[:6]

    # 1. Session Bloat & Cache Break-Even /compact Nudge
    turns = max(int(agg.get("total_turns", 0) or 0), 1)
    avg_turn = int(agg["billed_tokens"] // turns)
    breakeven = evaluate_compact_breakeven(latest_ctx, float(agg.get("cache_hit_rate", 100.0)), turns)
    bloat_reason = None
    if breakeven["recommend"]:
        bloat_reason = breakeven["reason"]
    elif turns >= 25 and agg.get("cache_hit_rate", 100.0) < 75.0:
        bloat_reason = f"Cache hit dropped to {agg['cache_hit_rate']}% over {turns} turns (misses cost ~8x) — consider /compact"
    elif unscoped_reads >= 3:
        bloat_reason = f"{unscoped_reads} large/lockfile reads detected — check .geminiignore"

    waste_count = int(agg.pop("_escalation_waste_count", 0) or 0)
    waste_list = list(agg.pop("_escalation_waste_files", []) or [])
    agg["local_escalation_waste"] = {
        "count": waste_count,
        "files": waste_list[:5],
        "note": (
            f"{waste_count} local edit(s) overwritten by cloud within 5 turns — consider Conservative routing."
            if waste_count > 0
            else "No local escalation waste detected."
        ),
    }

    agg["bloat_alert"] = {
        "active": bloat_reason is not None,
        "reason": bloat_reason or "",
        "latest_context_tokens": latest_ctx,
        "avg_turn_tokens": avg_turn,
        "unscoped_reads": unscoped_reads,
        "cache_miss_multiplier": breakeven["cache_miss_multiplier"],
        "break_even_turns": breakeven["break_even_turns"],
        "projected_net_savings": breakeven["projected_net_savings"],
    }

    # 3 & 5. Per-Repo Breakdown + Actionable Missed-Offload Attribution
    repo_list = sorted(repos_map.values(), key=lambda r: -(r["cloud_tokens"] + r["missed_local"] * 10_000))
    for r in repo_list:
        r_path = r["path"]
        r["has_rules"] = os.path.exists(os.path.join(r_path, "GEMINI.md")) and os.path.exists(
            os.path.join(r_path, ".geminiignore")
        )
        is_ca = os.path.exists(os.path.join(r_path, "craft.json"))
        r["is_craft_anything"] = is_ca
        if is_ca:
            r["workspace_label"] = "Craft Anything"
    agg["repo_breakdown"] = repo_list[:5]

    # 4. Estimated Cost & Savings (conservative blended rates: $1.25/1M in, $0.12/1M cache, $5.00/1M out)
    in_cost = (float(agg["input_tokens"]) / 1_000_000.0) * 1.25
    cache_cost = (float(agg["cache_read_tokens"]) / 1_000_000.0) * 0.12
    out_cost = (float(agg["output_tokens"]) / 1_000_000.0) * 5.00
    agg["estimated_cloud_cost_usd"] = round(in_cost + cache_cost + out_cost, 2)

    cache_saved = (float(agg["cache_read_tokens"]) / 1_000_000.0) * (1.25 - 0.12)
    local_saved = (float(local.get("prompt_tokens", 0) or 0) / 1_000_000.0) * 1.25 + (
        float(local.get("eval_tokens", 0) or 0) / 1_000_000.0
    ) * 5.00
    rtk_saved_usd = (float(rtk_saved) / 1_000_000.0) * 1.25
    agg["estimated_savings_usd"] = round(cache_saved + local_saved + rtk_saved_usd, 2)

    out_tok = int(agg.get("output_tokens", 0) or 0)
    in_tok = int(agg.get("input_tokens", 0) or 0)
    non_cached = in_tok + out_tok
    output_share_pct = round((float(out_tok) / float(non_cached)) * 100.0, 1) if non_cached > 0 else 0.0
    output_to_uncached_ratio = round(float(out_tok) / float(in_tok), 2) if in_tok > 0 else 0.0
    agg["output_share_pct"] = output_share_pct
    agg["output_to_uncached_ratio"] = output_to_uncached_ratio
    agg["output_bloat_tip"] = (
        f"Output tokens are {output_share_pct}% of non-cached tokens (>35%) — enable minimal-diff rules."
        if (output_share_pct > 35.0 and out_tok >= 1000)
        else None
    )

    from tokenwhack.yield_metrics import compute_yield_metrics

    repo_paths = [r.get("path") for r in (agg.get("repo_breakdown") or []) if r.get("path")]
    agg["yield_metrics"] = compute_yield_metrics(
        repo_paths=repo_paths,
        uncached_tokens=in_tok,
        output_tokens=out_tok,
        since_utc=since_utc,
    )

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
        "missed_local_offloads": {
            "repair_loops": 0,
            "single_file_edits": 0,
            "local_delegations": 0,
            "total_missed": 0,
        },
        "_explicit_billed_sum": 0,
        "_saw_explicit_billed": False,
    }

    earliest, _ = _accumulate_transcript(tpath, agg, since_utc=since_utc)
    effective_since = since_utc if since_utc is not None else (earliest if window == "session" else None)
    local = get_local_telemetry(since_utc=effective_since)
    rtk = get_rtk_telemetry(since_utc=effective_since)
    return _finalize_audit(agg, local, rtk, since_utc=effective_since)


def _load_transcript_cache() -> Dict[str, Any]:
    if not os.path.exists(TRANSCRIPT_CACHE_PATH):
        return {}
    try:
        with open(TRANSCRIPT_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_transcript_cache(cache: Dict[str, Any]):
    try:
        os.makedirs(os.path.dirname(TRANSCRIPT_CACHE_PATH), exist_ok=True)
        with open(TRANSCRIPT_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f)
    except Exception:
        pass


def _try_cached_transcript(path: str, cache: Dict[str, Any]):
    try:
        st = os.stat(path)
    except OSError:
        return None, False
    entry = cache.get(path)
    if isinstance(entry, dict) and entry.get("mtime_ns") == st.st_mtime_ns and entry.get("size") == st.st_size:
        return entry, True
    return None, False


def _snapshot_agg(agg: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "input_tokens": agg["input_tokens"],
        "cache_read_tokens": agg["cache_read_tokens"],
        "output_tokens": agg["output_tokens"],
        "total_turns": agg["total_turns"],
        "_explicit_billed_sum": agg["_explicit_billed_sum"],
        "_saw_explicit_billed": agg["_saw_explicit_billed"],
        "cloud_models": dict(agg["cloud_models"]),
        "_cloud_buckets": dict(agg.get("_cloud_buckets", {})),
    }


def _store_cached_transcript(path: str, cache: Dict[str, Any], agg: Dict[str, Any], before: Dict[str, Any], matched: int):
    try:
        st = os.stat(path)
    except OSError:
        return
    delta_models = {
        k: agg["cloud_models"][k] - before["cloud_models"].get(k, 0)
        for k in agg["cloud_models"]
        if agg["cloud_models"][k] - before["cloud_models"].get(k, 0) > 0
    }
    cur_buckets = agg.get("_cloud_buckets", {})
    delta_buckets = {
        k: cur_buckets[k] - before["_cloud_buckets"].get(k, 0)
        for k in cur_buckets
        if cur_buckets[k] - before["_cloud_buckets"].get(k, 0) > 0
    }
    cache[path] = {
        "mtime_ns": st.st_mtime_ns,
        "size": st.st_size,
        "matched": matched,
        "input_tokens": agg["input_tokens"] - before["input_tokens"],
        "cache_read_tokens": agg["cache_read_tokens"] - before["cache_read_tokens"],
        "output_tokens": agg["output_tokens"] - before["output_tokens"],
        "total_turns": agg["total_turns"] - before["total_turns"],
        "_explicit_billed_sum": agg["_explicit_billed_sum"] - before["_explicit_billed_sum"],
        "_saw_explicit_billed": agg["_saw_explicit_billed"],
        "cloud_models": delta_models,
        "_cloud_buckets": delta_buckets,
    }


def _merge_cached_transcript(agg: Dict[str, Any], cached: Dict[str, Any]):
    agg["input_tokens"] += cached.get("input_tokens", 0)
    agg["cache_read_tokens"] += cached.get("cache_read_tokens", 0)
    agg["output_tokens"] += cached.get("output_tokens", 0)
    agg["total_turns"] += cached.get("total_turns", 0)
    agg["_explicit_billed_sum"] += cached.get("_explicit_billed_sum", 0)
    if cached.get("_saw_explicit_billed"):
        agg["_saw_explicit_billed"] = True
    for k, v in (cached.get("cloud_models") or {}).items():
        agg["cloud_models"][k] = agg["cloud_models"].get(k, 0) + v
    buckets = agg.setdefault("_cloud_buckets", {})
    for k, v in (cached.get("_cloud_buckets") or {}).items():
        buckets[k] = buckets.get(k, 0) + v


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
        "missed_local_offloads": {
            "repair_loops": 0,
            "single_file_edits": 0,
            "local_delegations": 0,
            "total_missed": 0,
        },
        "_explicit_billed_sum": 0,
        "_saw_explicit_billed": False,
    }

    session_count = 0
    cache = _load_transcript_cache()
    cache_dirty = False
    for path in candidates:
        if since_utc is None:
            cached, hit = _try_cached_transcript(path, cache)
            if hit:
                _merge_cached_transcript(agg, cached)
                if cached.get("matched", 0) > 0:
                    session_count += 1
                continue
        before = _snapshot_agg(agg)
        _, matched = _accumulate_transcript(path, agg, since_utc=since_utc)
        if since_utc is None:
            _store_cached_transcript(path, cache, agg, before, matched)
            cache_dirty = True
        if matched > 0:
            session_count += 1
    if cache_dirty:
        _save_transcript_cache(cache)

    agg["session_count"] = session_count
    agg["session_id"] = f"{session_count} sessions" if session_count != 1 else "1 session"
    local = get_local_telemetry(since_utc=since_utc)
    rtk = get_rtk_telemetry(since_utc=since_utc)
    return _finalize_audit(agg, local, rtk, since_utc=since_utc)


def print_audit_report(data: Dict[str, Any]):
    """Prints a readable Cloud vs Local token usage summary."""
    local = data.get("local") or {}
    print("=" * 60)
    print("📊 TokenWhack Audit: Cloud vs Local Token Usage")
    print("=" * 60)
    print(f"Timeframe:          {data.get('window_label', 'This Session')}")
    print(f"Session:            {data.get('session_id', 'unknown')}")
    print(f"\n[Cloud — Antigravity]")
    print(f"  Turns:            {data.get('total_turns', 0):,}")
    print(f"  Uncached input:   {data.get('input_tokens', 0):,}")
    print(f"  Cache read:       {data.get('cache_read_tokens', 0):,} ({data.get('cache_hit_rate', 0.0)}% hit rate)")
    print(f"  Output:           {data.get('output_tokens', 0):,}")
    print(f"  Output share:     {data.get('output_share_pct', 0.0)}% ({data.get('output_to_uncached_ratio', 0.0)}x uncached input)")
    if data.get("output_bloat_tip"):
        print(f"  Tip:              {data['output_bloat_tip']}")
    ym = data.get("yield_metrics") or {}
    if ym:
        commits = int(ym.get("commits", 0) or 0)
        upc = ym.get("uncached_tokens_per_commit")
        opc = ym.get("output_tokens_per_commit")
        upc_str = f"{upc:,}" if upc is not None else "N/A"
        opc_str = f"{opc:,}" if opc is not None else "N/A"
        print(f"  Tokens / Commit:  {upc_str} uncached · {opc_str} output ({commits} commits)")
        if commits == 0 and ym.get("zero_commit_burn_tokens", 0) > 0:
            print(f"  Zero-Commit Burn: {ym['zero_commit_burn_tokens']:,} tokens")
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

    raw_local_total = int(local.get("total_tokens", 0) or 0)
    proxy_local = int(rtk.get("proxy_local_tokens", 0) or 0)
    # Prevent double-counting tokens routed through rtk-proxy against local Ollama/MLX totals
    rtk_proxy_deduped = proxy_local > 0 and raw_local_total > 0
    local_total = max(0, raw_local_total - proxy_local) if rtk_proxy_deduped else raw_local_total
    agg["rtk_proxy_deduped"] = rtk_proxy_deduped
    rtk_saved = int(rtk.get("total_saved", 0) or 0)
    combined_saved = int(data.get("combined_saved_tokens", local_total + rtk_saved) or 0)
    combined_ratio = float(data.get("combined_savings_ratio", data.get("offload_ratio", 0.0)) or 0.0)
    print(f"\n[Offload Share]")
    print(f"  Local offload:    {data.get('offload_ratio', 0.0)}% (local / (local + cloud billed))")
    print(f"  Combined saved:   {combined_saved:,} ({combined_ratio}% | {local_total:,} local + {rtk_saved:,} RTK)")
    missed = data.get("missed_local_offloads") or {}
    if missed:
        print(f"\n[Local-First Routing]")
        print(f"  Local delegations:    {missed.get('local_delegations', 0):,}")
        print(f"  Missed repair loops:  {missed.get('repair_loops', 0):,}")
        print(f"  Missed 1-file edits:  {missed.get('single_file_edits', 0):,}")
    print("=" * 60)
