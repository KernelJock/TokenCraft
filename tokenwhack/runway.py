"""Multi-provider 5-hour & weekly quota runway engine + codexbar/agy adapters (stdlib only)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import glob
import json
import os
import shutil
import sqlite3
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

from tokenwhack.db import DB_PATH
from tokenwhack.routing_profiles import load_config, save_config

FIVE_HOURS_SEC = 5 * 3600
SEVEN_DAYS_SEC = 7 * 24 * 3600
RUNWAY_CACHE_TTL_SEC = 60.0
DEFAULT_5H_FLOOR_TOKENS = 250_000
DEFAULT_WEEKLY_FLOOR_TOKENS = 2_000_000
ROLLOVER_CONTEXT_THRESHOLD = 80_000
ANTIGRAVITY_BRAIN_GLOB = os.path.expanduser("~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl")
RUNWAY_CACHE_PATH = os.path.expanduser("~/.tokenwhack/runway_cache.json")

VALID_PLAN_MODES = ("5h_weekly", "weekly_only")

PROVIDER_LABELS: Dict[str, str] = {
    "antigravity": "Antigravity",
    "claude_code": "Claude Code",
    "codex": "Codex CLI",
    "opencode": "OpenCode",
}

_AGY_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_CODEXBAR_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}


def _normalize_provider(source: str) -> Optional[str]:
    s = str(source or "").strip().lower()
    if not s or s in ("local", "ollama", "mlx", "cloud", "sqlite", "otel", "unknown"):
        return None
    if "antigravity" in s:
        return "antigravity"
    if "claude" in s:
        return "claude_code"
    if "codex" in s:
        return "codex"
    if "opencode" in s:
        return "opencode"
    return s


def _parse_utc(ts_str: Any) -> Optional[datetime]:
    if not ts_str:
        return None
    raw = str(ts_str).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _format_countdown(seconds: int) -> str:
    if seconds <= 0:
        return "ready"
    hrs = seconds // 3600
    mins = (seconds % 3600) // 60
    if hrs > 0:
        return f"{hrs}h {mins:02d}m"
    return f"{max(1, mins)}m"


def compute_pace_label(used_pct: float, elapsed_pct: float) -> str:
    """Compares % quota used vs % window elapsed -> room to spare / on pace / burning fast."""
    diff = float(used_pct) - float(elapsed_pct)
    if diff < -10.0:
        return "room to spare"
    if diff > 10.0:
        return "burning fast"
    return "on pace"


def get_runway_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    raw = cfg.get("runway") if isinstance(cfg.get("runway"), dict) else {}
    return {
        "plans": dict(raw.get("plans") or {}),
        "budgets_5h": dict(raw.get("budgets_5h") or {}),
        "budgets_weekly": dict(raw.get("budgets_weekly") or {}),
        "focus_cap": raw.get("focus_cap"),
    }


def configure_runway(
    provider: Optional[str] = None,
    plan_mode: Optional[str] = None,
    budget_5h: Optional[int] = None,
    budget_weekly: Optional[int] = None,
    focus_cap: Optional[int] = None,
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    rc = get_runway_config(config_path=config_path)
    if provider:
        pid = _normalize_provider(provider) or provider.strip().lower()
        if plan_mode in VALID_PLAN_MODES:
            rc["plans"][pid] = plan_mode
        if budget_5h is not None and int(budget_5h) > 0:
            rc["budgets_5h"][pid] = int(budget_5h)
        if budget_weekly is not None and int(budget_weekly) > 0:
            rc["budgets_weekly"][pid] = int(budget_weekly)
    if focus_cap is not None:
        rc["focus_cap"] = int(focus_cap) if int(focus_cap) > 0 else None
    cfg["runway"] = rc
    save_config(cfg, config_path=config_path)
    return {"ok": True, "runway": rc}


def _extract_pct(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return max(0.0, min(100.0, round(float(val), 1)))
    except (TypeError, ValueError):
        return None


def parse_codexbar_usage_payload(payload: Any, now_utc: Optional[datetime] = None) -> Dict[str, Dict[str, Any]]:
    """Defensively parses `codexbar usage --json` output into per-provider exact quotas."""
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(payload, (list, dict)):
        return out
    now = now_utc or datetime.now(timezone.utc)
    entries = payload if isinstance(payload, list) else (payload.get("providers") or payload.get("items") or [payload])
    if not isinstance(entries, list):
        return out

    for item in entries:
        if not isinstance(item, dict) or item.get("error"):
            continue
        raw_name = str(item.get("provider") or item.get("id") or item.get("name") or "").strip()
        pid = _normalize_provider(raw_name)
        if not pid:
            continue

        used_5h: Optional[float] = _extract_pct(item.get("five_hour_used_pct") or item.get("session_used_pct"))
        used_wk: Optional[float] = _extract_pct(item.get("weekly_used_pct"))
        reset_dt: Optional[datetime] = _parse_utc(item.get("reset_at") or item.get("resets_at"))
        resets_sec: Optional[int] = None

        usage = item.get("usage") if isinstance(item.get("usage"), dict) else item
        details = usage.get("details") if isinstance(usage.get("details"), list) else []
        for det in details:
            if not isinstance(det, dict):
                continue
            label = str(det.get("label") or det.get("window") or "").lower()
            pct = _extract_pct(det.get("used_pct") if det.get("used_pct") is not None else det.get("usedPct"))
            if pct is None and det.get("remaining_pct") is not None:
                rem = _extract_pct(det.get("remaining_pct"))
                pct = round(100.0 - rem, 1) if rem is not None else None
            if pct is None:
                continue
            if "week" in label or "7d" in label:
                used_wk = pct if used_wk is None else max(used_wk, pct)
            else:
                used_5h = pct if used_5h is None else max(used_5h, pct)
                r_dt = _parse_utc(det.get("reset_at") or det.get("resets_at"))
                if r_dt is not None:
                    reset_dt = r_dt

        if used_5h is None and used_wk is None:
            continue
        if resets_sec is None and reset_dt is not None:
            resets_sec = max(0, int((reset_dt - now).total_seconds()))
        out[pid] = {
            "id": pid,
            "label": PROVIDER_LABELS.get(pid, raw_name or pid),
            "source": "codexbar",
            "source_type": "Exact",
            "five_hour_used_pct": used_5h if used_5h is not None else 0.0,
            "five_hour_remaining_pct": round(100.0 - (used_5h or 0.0), 1),
            "weekly_used_pct": used_wk if used_wk is not None else 0.0,
            "weekly_remaining_pct": round(100.0 - (used_wk or 0.0), 1),
            "five_hour_resets_at": reset_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if reset_dt else None,
            "resets_in_seconds": resets_sec or 0,
            "weekly_cap_overrides_5h": (used_wk is not None and used_wk > 90.0),
        }
    return out


def fetch_codexbar_usage(use_cache: bool = True, now_utc: Optional[datetime] = None) -> Dict[str, Dict[str, Any]]:
    """Polls optional `codexbar usage --json` (4s timeout, 60s cache, zero credentials in TokenWhack)."""
    now_mono = time.monotonic()
    if use_cache and _CODEXBAR_CACHE["data"] is not None and (now_mono - float(_CODEXBAR_CACHE["ts"])) < RUNWAY_CACHE_TTL_SEC:
        return _CODEXBAR_CACHE["data"]

    cb_bin = shutil.which("codexbar")
    if not cb_bin:
        return {}
    try:
        proc = subprocess.run([cb_bin, "usage", "--json"], capture_output=True, text=True, timeout=4)
        if proc.returncode != 0 or not proc.stdout.strip():
            return {}
        parsed = parse_codexbar_usage_payload(json.loads(proc.stdout), now_utc=now_utc)
        if use_cache:
            _CODEXBAR_CACHE["ts"] = now_mono
            _CODEXBAR_CACHE["data"] = parsed
        return parsed
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
        return {}


def parse_agy_usage_payload(payload: Any, now_utc: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """Defensively parses `agy usage --json` output into normalized 5h/weekly quota percentages."""
    if not isinstance(payload, (dict, list)):
        return None
    now = now_utc or datetime.now(timezone.utc)

    items: List[Dict[str, Any]] = []
    if isinstance(payload, list):
        items = [x for x in payload if isinstance(x, dict)]
    elif isinstance(payload, dict):
        for key in ("groups", "models", "quotas", "limits", "model_groups"):
            val = payload.get(key)
            if isinstance(val, list):
                items = [x for x in val if isinstance(x, dict)]
                break
            if isinstance(val, dict):
                items = [{"name": k, **v} for k, v in val.items() if isinstance(v, dict)]
                break
        if not items and any(
            k in payload
            for k in ("five_hour_remaining_pct", "5h_remaining_pct", "remaining_5h_pct", "weekly_remaining_pct")
        ):
            items = [payload]

    if not items:
        return None

    best_5h_rem: Optional[float] = None
    best_wk_rem: Optional[float] = None
    reset_dt: Optional[datetime] = None
    resets_sec: Optional[int] = None

    for item in items:
        rem_5h = _extract_pct(
            item.get("five_hour_remaining_pct")
            if item.get("five_hour_remaining_pct") is not None
            else item.get("5h_remaining_pct")
            if item.get("5h_remaining_pct") is not None
            else item.get("remaining_5h_pct")
            if item.get("remaining_5h_pct") is not None
            else item.get("remainingPct")
        )
        if rem_5h is None and item.get("five_hour_used_pct") is not None:
            u5 = _extract_pct(item.get("five_hour_used_pct"))
            rem_5h = round(100.0 - u5, 1) if u5 is not None else None
        if rem_5h is None and item.get("5h_used_pct") is not None:
            u5 = _extract_pct(item.get("5h_used_pct"))
            rem_5h = round(100.0 - u5, 1) if u5 is not None else None

        rem_wk = _extract_pct(
            item.get("weekly_remaining_pct")
            if item.get("weekly_remaining_pct") is not None
            else item.get("7d_remaining_pct")
            if item.get("7d_remaining_pct") is not None
            else item.get("weeklyRemainingPct")
        )
        if rem_wk is None and item.get("weekly_used_pct") is not None:
            uw = _extract_pct(item.get("weekly_used_pct"))
            rem_wk = round(100.0 - uw, 1) if uw is not None else None

        if rem_5h is not None:
            best_5h_rem = rem_5h if best_5h_rem is None else min(best_5h_rem, rem_5h)
        if rem_wk is not None:
            best_wk_rem = rem_wk if best_wk_rem is None else min(best_wk_rem, rem_wk)

        r_dt = _parse_utc(item.get("reset_at") or item.get("resetAt") or item.get("five_hour_resets_at"))
        if r_dt is not None and (reset_dt is None or r_dt < reset_dt):
            reset_dt = r_dt
        r_sec = item.get("resets_in_seconds") or item.get("resetsInSeconds")
        if r_sec is not None:
            try:
                sec_i = max(0, int(float(r_sec)))
                resets_sec = sec_i if resets_sec is None else min(resets_sec, sec_i)
            except (TypeError, ValueError):
                pass

    if best_5h_rem is None and best_wk_rem is None:
        return None

    if resets_sec is None and reset_dt is not None:
        resets_sec = max(0, int((reset_dt - now).total_seconds()))
    if reset_dt is None and resets_sec is not None:
        reset_dt = now + timedelta(seconds=resets_sec)

    used_5h = round(100.0 - best_5h_rem, 1) if best_5h_rem is not None else 0.0
    used_wk = round(100.0 - best_wk_rem, 1) if best_wk_rem is not None else 0.0
    weekly_overrides = best_wk_rem is not None and best_wk_rem < 10.0

    return {
        "five_hour_remaining_pct": best_5h_rem,
        "five_hour_used_pct": used_5h,
        "weekly_remaining_pct": best_wk_rem,
        "weekly_used_pct": used_wk,
        "five_hour_resets_at": reset_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if reset_dt else None,
        "resets_in_seconds": resets_sec or 0,
        "weekly_cap_overrides_5h": weekly_overrides,
    }


def fetch_agy_usage(
    use_cache: bool = True,
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Runs `agy usage --json` (timeout 3s, 60s cache) when `agy` is on PATH."""
    now_mono = time.monotonic()
    if use_cache and _AGY_CACHE["data"] is not None and (now_mono - float(_AGY_CACHE["ts"])) < RUNWAY_CACHE_TTL_SEC:
        return _AGY_CACHE["data"]

    agy_bin = shutil.which("agy")
    if not agy_bin:
        return None
    try:
        proc = subprocess.run([agy_bin, "usage", "--json"], capture_output=True, text=True, timeout=3)
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        parsed = parse_agy_usage_payload(json.loads(proc.stdout), now_utc=now_utc)
        if parsed is not None and use_cache:
            _AGY_CACHE["ts"] = now_mono
            _AGY_CACHE["data"] = parsed
        return parsed
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
        return None


def _compute_5h_windows(rows: List[Tuple[datetime, int]], now_utc: datetime) -> Dict[str, Any]:
    """Anchors 5h windows to the first turn after each prior window expires."""
    if not rows:
        return {
            "active_tokens": 0,
            "window_start": None,
            "window_resets_at": None,
            "resets_in_seconds": 0,
            "peak_5h_tokens": 0,
        }
    ordered = sorted(rows, key=lambda r: r[0])
    win_start: Optional[datetime] = None
    win_end: Optional[datetime] = None
    win_tokens = 0
    peak_5h = 0

    for ts, tok in ordered:
        if win_start is None or ts >= win_end:
            if win_tokens > peak_5h:
                peak_5h = win_tokens
            win_start = ts
            win_end = ts + timedelta(seconds=FIVE_HOURS_SEC)
            win_tokens = tok
        else:
            win_tokens += tok
    if win_tokens > peak_5h:
        peak_5h = win_tokens

    if win_end is not None and now_utc < win_end:
        return {
            "active_tokens": win_tokens,
            "window_start": win_start,
            "window_resets_at": win_end,
            "resets_in_seconds": max(0, int((win_end - now_utc).total_seconds())),
            "peak_5h_tokens": peak_5h,
        }
    return {
        "active_tokens": 0,
        "window_start": win_start,
        "window_resets_at": None,
        "resets_in_seconds": 0,
        "peak_5h_tokens": peak_5h,
    }


def _detect_rollover_nudges(
    session_last_turns: Dict[Tuple[str, str], Tuple[datetime, int]],
    active_window_starts: Dict[str, Optional[datetime]],
    now_utc: datetime,
) -> List[Dict[str, Any]]:
    nudges_by_provider: Dict[str, Dict[str, Any]] = {}
    for (provider, sess_id), (last_ts, ctx_tok) in sorted(
        session_last_turns.items(), key=lambda item: item[1][0], reverse=True
    ):
        if provider in nudges_by_provider:
            continue
        if ctx_tok < ROLLOVER_CONTEXT_THRESHOLD:
            continue
        age_sec = (now_utc - last_ts).total_seconds()
        if age_sec > 24 * 3600 or age_sec < 0:
            continue
        win_start = active_window_starts.get(provider)
        crossed_boundary = (win_start is not None and last_ts < win_start) or age_sec >= FIVE_HOURS_SEC
        if crossed_boundary:
            nudges_by_provider[provider] = {
                "provider": provider,
                "provider_label": PROVIDER_LABELS.get(provider, provider),
                "session_id": sess_id,
                "context_tokens": ctx_tok,
                "message": "Idle session crosses a new 5h window — start a fresh chat to avoid burning fresh quota on stale context.",
            }
    return list(nudges_by_provider.values())


def _collect_antigravity_transcript_rows(
    cutoff_30d: datetime,
    cutoff_7d: datetime,
    brain_glob: str = ANTIGRAVITY_BRAIN_GLOB,
) -> Tuple[List[Tuple[datetime, int]], int, Dict[Tuple[str, str], Tuple[datetime, int]]]:
    """Reads Antigravity local transcript.jsonl files when telemetry.db has no Antigravity rows."""
    rows_out: List[Tuple[datetime, int]] = []
    weekly_total = 0
    sess_last: Dict[Tuple[str, str], Tuple[datetime, int]] = {}
    cutoff_ts = cutoff_30d.timestamp()
    for tpath in glob.glob(brain_glob):
        try:
            if os.path.getmtime(tpath) < cutoff_ts:
                continue
        except OSError:
            continue
        parts = tpath.split(os.sep)
        sess_id = parts[-4] if len(parts) >= 4 else os.path.basename(tpath)
        try:
            with open(tpath, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    in_tok = int(entry.get("input_tokens") or 0)
                    cr_tok = int(entry.get("cache_read_tokens") or 0)
                    out_tok = int(entry.get("output_tokens") or 0)
                    if in_tok == 0 and cr_tok == 0 and out_tok == 0:
                        continue
                    ts = _parse_utc(entry.get("created_at"))
                    if ts is None or ts < cutoff_30d:
                        continue
                    billed = int(entry.get("billed_tokens") or (in_tok + out_tok))
                    rows_out.append((ts, billed))
                    if ts >= cutoff_7d:
                        weekly_total += billed
                    ctx_tok = in_tok + cr_tok
                    prev = sess_last.get(("antigravity", sess_id))
                    if prev is None or ts >= prev[0]:
                        sess_last[("antigravity", sess_id)] = (ts, ctx_tok)
        except OSError:
            continue
    return rows_out, weekly_total, sess_last


def _write_runway_cache(cache_path: Optional[str], data: Dict[str, Any]) -> None:
    if not cache_path:
        return
    try:
        os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    except OSError:
        pass


def get_runway_status(
    db_path: str = DB_PATH,
    config_path: Optional[str] = None,
    cache_path: Optional[str] = RUNWAY_CACHE_PATH,
    now_utc: Optional[datetime] = None,
    use_agy_cache: bool = True,
    focus_cap: Optional[int] = None,
) -> Dict[str, Any]:
    """Computes multi-provider 5-hour & weekly quota runway + pace + rollover nudges."""
    now = now_utc or datetime.now(timezone.utc)
    rc = get_runway_config(config_path=config_path)
    plans = rc["plans"]
    budgets_5h = rc["budgets_5h"]
    budgets_wk = rc["budgets_weekly"]
    eff_focus_cap = focus_cap if focus_cap is not None else rc.get("focus_cap")

    provider_rows: Dict[str, List[Tuple[datetime, int]]] = {}
    session_last_turns: Dict[Tuple[str, str], Tuple[datetime, int]] = {}
    weekly_totals: Dict[str, int] = {}
    peak_weekly: Dict[str, int] = {}

    cutoff_30d = now - timedelta(days=30)
    cutoff_7d = now - timedelta(days=7)

    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT source, session_id, timestamp, prompt_tokens, completion_tokens, cache_read_tokens, billed_tokens
                FROM events
                WHERE event_type = 'token_usage' AND timestamp >= ?
                ORDER BY timestamp ASC
                """,
                (cutoff_30d.strftime("%Y-%m-%d %H:%M:%S"),),
            ).fetchall()
            conn.close()
        except sqlite3.Error:
            rows = []

        for r in rows:
            pid = _normalize_provider(r["source"])
            if not pid:
                continue
            ts = _parse_utc(r["timestamp"])
            if ts is None:
                continue
            billed = int(r["billed_tokens"] or 0)
            if billed <= 0:
                billed = int(r["prompt_tokens"] or 0) + int(r["completion_tokens"] or 0)
            provider_rows.setdefault(pid, []).append((ts, billed))
            if ts >= cutoff_7d:
                weekly_totals[pid] = weekly_totals.get(pid, 0) + billed
            peak_weekly[pid] = max(peak_weekly.get(pid, 0), weekly_totals.get(pid, 0))

            sess_id = str(r["session_id"] or "").strip()
            if sess_id:
                ctx_tok = int(r["prompt_tokens"] or 0) + int(r["cache_read_tokens"] or 0)
                prev = session_last_turns.get((pid, sess_id))
                if prev is None or ts >= prev[0]:
                    session_last_turns[(pid, sess_id)] = (ts, ctx_tok)

    codexbar_available = bool(shutil.which("codexbar"))
    agy_available = bool(shutil.which("agy"))
    codexbar_exact = fetch_codexbar_usage(use_cache=use_agy_cache, now_utc=now)
    agy_exact = fetch_agy_usage(use_cache=use_agy_cache, now_utc=now)

    if "antigravity" not in provider_rows and db_path == DB_PATH:
        agy_rows, agy_wk, agy_sess = _collect_antigravity_transcript_rows(cutoff_30d, cutoff_7d)
        if agy_rows:
            provider_rows["antigravity"] = agy_rows
            weekly_totals["antigravity"] = agy_wk
            peak_weekly["antigravity"] = agy_wk
            session_last_turns.update(agy_sess)

    active_pids = set(provider_rows.keys()) | set(codexbar_exact.keys())
    if agy_exact is not None:
        active_pids.add("antigravity")

    known_order = ["antigravity", "claude_code", "codex", "opencode"]
    ordered_pids = [p for p in known_order if p in active_pids] + sorted(p for p in active_pids if p not in known_order)

    providers_out: List[Dict[str, Any]] = []
    active_window_starts: Dict[str, Optional[datetime]] = {}
    max_used_pct = 0.0
    total_active_5h_tokens = 0

    for pid in ordered_pids:
        plan_mode = str(plans.get(pid) or "5h_weekly")
        if plan_mode not in VALID_PLAN_MODES:
            plan_mode = "5h_weekly"

        win_info = _compute_5h_windows(provider_rows.get(pid, []), now)
        active_window_starts[pid] = win_info["window_start"]
        total_active_5h_tokens += int(win_info["active_tokens"])

        wk_tokens = int(weekly_totals.get(pid, 0))
        b_5h = int(budgets_5h.get(pid) or max(win_info["peak_5h_tokens"], DEFAULT_5H_FLOOR_TOKENS))
        auto_wk = int(peak_weekly.get(pid, 0) * 1.25) if peak_weekly.get(pid, 0) == wk_tokens and wk_tokens > 0 else peak_weekly.get(pid, 0)
        b_wk = int(budgets_wk.get(pid) or max(auto_wk, DEFAULT_WEEKLY_FLOOR_TOKENS))

        if pid == "antigravity" and agy_exact is not None:
            source = "agy"
            source_type = "Exact"
            used_5h_pct = float(agy_exact.get("five_hour_used_pct") or 0.0)
            rem_5h_pct = agy_exact.get("five_hour_remaining_pct")
            used_wk_pct = float(agy_exact.get("weekly_used_pct") or 0.0)
            rem_wk_pct = agy_exact.get("weekly_remaining_pct")
            resets_at = agy_exact.get("five_hour_resets_at")
            resets_sec = int(agy_exact.get("resets_in_seconds") or 0)
            wk_overrides = bool(agy_exact.get("weekly_cap_overrides_5h", False))
        elif pid in codexbar_exact:
            cb = codexbar_exact[pid]
            source = "codexbar"
            source_type = "Exact"
            used_5h_pct = float(cb.get("five_hour_used_pct") or 0.0)
            rem_5h_pct = cb.get("five_hour_remaining_pct")
            used_wk_pct = float(cb.get("weekly_used_pct") or 0.0)
            rem_wk_pct = cb.get("weekly_remaining_pct")
            resets_at = cb.get("five_hour_resets_at")
            resets_sec = int(cb.get("resets_in_seconds") or 0)
            wk_overrides = bool(cb.get("weekly_cap_overrides_5h", False))
        else:
            source = "telemetry.db"
            source_type = "Est."
            used_5h_pct = min(100.0, round((float(win_info["active_tokens"]) / float(max(b_5h, 1))) * 100.0, 1))
            rem_5h_pct = round(100.0 - used_5h_pct, 1)
            used_wk_pct = min(100.0, round((float(wk_tokens) / float(max(b_wk, 1))) * 100.0, 1))
            rem_wk_pct = round(100.0 - used_wk_pct, 1)
            r_dt = win_info["window_resets_at"]
            resets_at = r_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if r_dt else None
            resets_sec = int(win_info["resets_in_seconds"])
            wk_overrides = rem_wk_pct < 10.0

        eff_pct = used_wk_pct if plan_mode == "weekly_only" else max(used_5h_pct, used_wk_pct)
        max_used_pct = max(max_used_pct, eff_pct)
        alert_level = "critical" if eff_pct >= 90.0 else ("warning" if eff_pct >= 80.0 else "ok")

        if plan_mode == "weekly_only":
            elapsed_pct = 50.0
            pace = compute_pace_label(used_wk_pct, elapsed_pct)
        elif resets_sec > 0:
            elapsed_pct = max(0.0, min(100.0, ((FIVE_HOURS_SEC - resets_sec) / float(FIVE_HOURS_SEC)) * 100.0))
            pace = compute_pace_label(used_5h_pct, elapsed_pct)
        else:
            pace = "room to spare"

        providers_out.append({
            "id": pid,
            "label": PROVIDER_LABELS.get(pid, pid),
            "plan_mode": plan_mode,
            "source": source,
            "source_type": source_type,
            "five_hour_used_pct": used_5h_pct,
            "five_hour_remaining_pct": rem_5h_pct,
            "five_hour_tokens": int(win_info["active_tokens"]),
            "five_hour_budget": b_5h,
            "five_hour_resets_at": resets_at,
            "resets_in_seconds": resets_sec,
            "resets_in_label": _format_countdown(resets_sec),
            "weekly_used_pct": used_wk_pct,
            "weekly_remaining_pct": rem_wk_pct,
            "weekly_tokens": wk_tokens,
            "weekly_budget": b_wk,
            "weekly_cap_overrides_5h": wk_overrides,
            "pace_label": pace,
            "alert_level": alert_level,
        })

    nudges = _detect_rollover_nudges(session_last_turns, active_window_starts, now)
    overall_alert = "critical" if max_used_pct >= 90.0 else ("warning" if max_used_pct >= 80.0 else "ok")

    focus_warning = False
    focus_message = None
    if eff_focus_cap and int(eff_focus_cap) > 0:
        cap_val = int(eff_focus_cap)
        pct_of_cap = (float(total_active_5h_tokens) / float(cap_val)) * 100.0
        if pct_of_cap >= 80.0:
            focus_warning = True
            focus_message = f"Focus Mode cap {pct_of_cap:.0f}% reached ({total_active_5h_tokens:,} / {cap_val:,} tokens)."

    result = {
        "providers": providers_out,
        "codexbar_available": codexbar_available,
        "agy_available": agy_available,
        "max_used_pct": round(max_used_pct, 1),
        "alert_level": overall_alert,
        "shift_to_local_recommended": max_used_pct >= 80.0,
        "focus_cap": eff_focus_cap,
        "focus_warning": focus_warning,
        "focus_message": focus_message,
        "rollover_nudges": nudges,
        "summary": {
            "provider_count": len(providers_out),
            "codexbar_available": codexbar_available,
            "agy_available": agy_available,
            "max_used_pct": round(max_used_pct, 1),
            "alert_level": overall_alert,
            "shift_to_local_recommended": max_used_pct >= 80.0,
            "rollover_count": len(nudges),
        },
    }

    _write_runway_cache(
        cache_path,
        {
            "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "codexbar_available": codexbar_available,
            "agy_available": agy_available,
            "max_used_pct": round(max_used_pct, 1),
            "providers": [
                {
                    "id": p["id"],
                    "label": p["label"],
                    "plan_mode": p["plan_mode"],
                    "source": p["source"],
                    "source_type": p["source_type"],
                    "five_hour_used_pct": p["five_hour_used_pct"],
                    "five_hour_resets_at": p["five_hour_resets_at"],
                    "resets_in_seconds": p["resets_in_seconds"],
                    "pace_label": p["pace_label"],
                }
                for p in providers_out
            ],
        },
    )
    return result
