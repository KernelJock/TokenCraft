"""Sub-50ms stdlib in-terminal statusline for Claude Code and shells."""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, Dict, Optional

from tokenwhack.backup import snapshot_file

CACHE_GUARD_STATE_PATH = os.path.expanduser("~/.tokenwhack/cache_guard_state.json")
CLAUDE_SETTINGS_PATH = os.path.expanduser("~/.claude/settings.json")
CONFIG_PATH = os.path.expanduser("~/.tokenwhack/config.json")
RUNWAY_CACHE_PATH = os.path.expanduser("~/.tokenwhack/runway_cache.json")


def _read_json_fast(path: str) -> Dict[str, Any]:
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _default_ttl_minutes() -> int:
    return 5 if os.environ.get("ANTHROPIC_API_KEY") else 60


def render_statusline(
    stdin_text: Optional[str] = None,
    cache_state_path: str = CACHE_GUARD_STATE_PATH,
    config_path: str = CONFIG_PATH,
    runway_cache_path: str = RUNWAY_CACHE_PATH,
    now_ts: Optional[float] = None,
) -> str:
    """Renders one compact status line in <50ms using local files & optional stdin JSON only."""
    now = time.time() if now_ts is None else float(now_ts)
    payload: Dict[str, Any] = {}

    raw_in = stdin_text
    if raw_in is None and not sys.stdin.isatty():
        try:
            raw_in = sys.stdin.read()
        except Exception:
            raw_in = ""
    if raw_in and raw_in.strip():
        try:
            parsed = json.loads(raw_in)
            if isinstance(parsed, dict):
                payload = parsed
        except Exception:
            payload = {}

    # 1. Context % (from Claude Code stdin JSON or fallback to state file)
    cw = payload.get("context_window") if isinstance(payload.get("context_window"), dict) else {}
    used_pct = cw.get("used_percentage")
    state = _read_json_fast(cache_state_path)

    if used_pct is not None:
        try:
            ctx_label = f"ctx {int(round(float(used_pct)))}%"
        except (TypeError, ValueError):
            ctx_label = "ctx --"
    elif state.get("last_context_tokens"):
        tok = int(state.get("last_context_tokens") or 0)
        ctx_label = f"ctx {tok // 1000}K" if tok >= 1000 else f"ctx {tok}"
    else:
        ctx_label = "ctx --"

    # 2. Cache warmth
    cfg = _read_json_fast(config_path)
    ttl_min = int(cfg.get("cache_ttl_minutes") or _default_ttl_minutes())
    last_stop = float(state.get("last_stop_ts") or 0.0)
    if last_stop > 0 and now >= last_stop:
        idle_min = int((now - last_stop) // 60)
        if idle_min >= ttl_min:
            cache_label = f"cache cold ({idle_min}m)"
        else:
            cache_label = "cache warm"
    else:
        cache_label = "cache warm"

    # 3. Runway pace info (non-blocking cache read only)
    rw_cache = _read_json_fast(runway_cache_path)
    rw_providers = rw_cache.get("providers") if isinstance(rw_cache.get("providers"), list) else []
    pace_part: Optional[str] = None
    if rw_providers:
        valid = [p for p in rw_providers if isinstance(p, dict) and p.get("plan_mode") != "weekly_only"]
        if valid:
            top = max(valid, key=lambda p: float(p.get("five_hour_used_pct") or 0.0))
            pct_i = int(round(float(top.get("five_hour_used_pct") or 0.0)))
            pace_txt = str(top.get("pace_label") or "on pace")
            pace_part = f"5h {pct_i}% ({pace_txt})"

    # 4. Local runtime status (zero subprocess/network calls — plist/config check only)
    mlx_plist = os.path.expanduser("~/Library/LaunchAgents/com.tokenwhack.mlx.plist")
    if os.path.exists(mlx_plist) or str(cfg.get("local_backend") or "").lower() == "mlx":
        local_label = "MLX ready"
    else:
        local_label = "Local idle"

    parts = ["TW", ctx_label, pace_part or cache_label, local_label]
    return " · ".join(parts)


def install_statusline(
    dry_run: bool = False,
    force: bool = False,
    settings_path: Optional[str] = None,
    backup_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Wires `tokenwhack statusline` into ~/.claude/settings.json with atomic backup."""
    path = settings_path or CLAUDE_SETTINGS_PATH
    data = _read_json_fast(path)
    existing = data.get("statusLine")
    if isinstance(existing, dict):
        cmd = str(existing.get("command") or "")
        if cmd and "tokenwhack" not in cmd and not force:
            return {
                "ok": True,
                "dry_run": dry_run,
                "skipped": True,
                "reason": f"preserving existing custom statusLine ({cmd})",
                "path": path,
            }

    data["statusLine"] = {
        "type": "command",
        "command": "tokenwhack statusline",
        "refreshInterval": 30,
    }
    if not dry_run:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if os.path.exists(path):
            snapshot_file(path, backup_root=backup_root)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    return {
        "ok": True,
        "dry_run": dry_run,
        "skipped": False,
        "path": path,
        "statusLine": data["statusLine"],
    }


def remove_statusline(
    dry_run: bool = False,
    settings_path: Optional[str] = None,
    backup_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Removes TokenWhack-managed statusLine from ~/.claude/settings.json."""
    path = settings_path or CLAUDE_SETTINGS_PATH
    data = _read_json_fast(path)
    existing = data.get("statusLine")
    if not isinstance(existing, dict) or "tokenwhack" not in str(existing.get("command") or ""):
        return {"ok": True, "dry_run": dry_run, "removed": False, "path": path}

    data.pop("statusLine", None)
    if not dry_run:
        snapshot_file(path, backup_root=backup_root)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    return {"ok": True, "dry_run": dry_run, "removed": True, "path": path}
