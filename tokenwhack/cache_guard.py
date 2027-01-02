"""Pre-Flight Cold-Cache Guard for Claude Code & Codex CLI Stop + UserPromptSubmit hooks (stdlib only)."""
from __future__ import annotations

from datetime import datetime, timezone
import glob
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

from tokenwhack.backup import snapshot_file

CACHE_GUARD_STATE_PATH = os.path.expanduser("~/.tokenwhack/cache_guard_state.json")
CLAUDE_SETTINGS_PATH = os.path.expanduser("~/.claude/settings.json")
CODEX_HOOKS_PATH = os.path.expanduser("~/.codex/hooks.json")
CODEX_SESSIONS_DIR = os.path.expanduser("~/.codex/sessions")
CONFIG_PATH = os.path.expanduser("~/.tokenwhack/config.json")
RUNWAY_CACHE_PATH = os.path.expanduser("~/.tokenwhack/runway_cache.json")

COLD_CACHE_CONTEXT_THRESHOLD = 100_000
ROLLOVER_CONTEXT_THRESHOLD = 80_000
CONFIRM_WINDOW_SECONDS = 120
FIVE_HOURS_SECONDS = 5 * 3600
VALID_CLIENTS = ("claude", "codex")


def _read_json(path: str) -> Dict[str, Any]:
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json(path: str, data: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def _parse_stdin_json(stdin_text: Optional[str]) -> Dict[str, Any]:
    raw = stdin_text
    if raw is None and not sys.stdin.isatty():
        try:
            raw = sys.stdin.read()
        except Exception:
            raw = ""
    if raw and raw.strip():
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def _normalize_client(client: Optional[str]) -> str:
    c = str(client or "claude").strip().lower()
    return c if c in VALID_CLIENTS else "claude"


def _infer_codex_context_tokens(codex_sessions_dir: Optional[str] = None) -> int:
    """Best-effort context token inference from the latest local Codex session JSONL."""
    root = codex_sessions_dir or CODEX_SESSIONS_DIR
    if not os.path.isdir(root):
        return 0
    files = glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True)
    if not files:
        return 0
    try:
        latest = max(files, key=os.path.getmtime)
        with open(latest, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.read().splitlines()[-40:]
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except Exception:
                continue
            payload = entry.get("payload") if isinstance(entry, dict) else None
            if not isinstance(payload, dict):
                continue
            info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
            usage = info.get("last_token_usage") or info.get("total_token_usage") or payload.get("usage")
            if isinstance(usage, dict):
                in_tok = int(usage.get("input_tokens") or 0)
                cached_tok = int(usage.get("cached_input_tokens") or usage.get("cache_read_input_tokens") or 0)
                if in_tok + cached_tok > 0:
                    return in_tok + cached_tok
    except Exception:
        return 0
    return 0


def _ttl_minutes_for_client(client: str, cfg: Dict[str, Any], env: Dict[str, str]) -> int:
    if env.get("TOKENWHACK_CACHE_TTL_MINUTES"):
        try:
            return max(1, int(env["TOKENWHACK_CACHE_TTL_MINUTES"]))
        except ValueError:
            pass
    by_client = cfg.get("cache_ttl_minutes_by_client")
    if isinstance(by_client, dict) and by_client.get(client) is not None:
        try:
            return max(1, int(by_client[client]))
        except (TypeError, ValueError):
            pass
    if cfg.get("cache_ttl_minutes") is not None:
        try:
            return max(1, int(cfg["cache_ttl_minutes"]))
        except (TypeError, ValueError):
            pass
    if client == "codex":
        return 30
    return 5 if env.get("ANTHROPIC_API_KEY") else 60


def detect_competing_cache_guard(settings_path: str = CLAUDE_SETTINGS_PATH) -> Optional[str]:
    """Detects existing cold-cache-guard or Cache Tax hooks in ~/.claude/settings.json."""
    cfg = _read_json(settings_path)
    hooks = cfg.get("hooks")
    if not isinstance(hooks, dict):
        return None
    blob = json.dumps(hooks).lower()
    if "cold-cache-guard" in blob:
        return "cold-cache-guard"
    if "cache tax" in blob or "cache_tax" in blob or "cache-tax" in blob:
        return "Cache Tax"
    return None


def record_cache_stop(
    stdin_text: Optional[str] = None,
    state_path: str = CACHE_GUARD_STATE_PATH,
    now_ts: Optional[float] = None,
    client: str = "claude",
    codex_sessions_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Records namespaced `<client>:<session_id>` stop timestamp and context tokens."""
    now = time.time() if now_ts is None else float(now_ts)
    cl = _normalize_client(client)
    payload = _parse_stdin_json(stdin_text)
    state = _read_json(state_path)
    sessions = state.get("sessions") if isinstance(state.get("sessions"), dict) else {}

    sess_id = str(payload.get("session_id") or payload.get("thread_id") or state.get("session_id") or "default")
    ns_key = f"{cl}:{sess_id}"
    prev_entry = sessions.get(ns_key) if isinstance(sessions.get(ns_key), dict) else {}

    ctx_tokens = 0
    if payload.get("context_tokens") is not None:
        ctx_tokens = int(payload.get("context_tokens") or 0)
    elif isinstance(payload.get("context_window"), dict):
        cw = payload["context_window"]
        ctx_tokens = int(cw.get("total_input_tokens") or cw.get("used_tokens") or 0)
    elif cl == "codex":
        ctx_tokens = _infer_codex_context_tokens(codex_sessions_dir) or int(prev_entry.get("last_context_tokens") or 0)
    else:
        ctx_tokens = int(prev_entry.get("last_context_tokens") or 0)

    sessions[ns_key] = {
        "client": cl,
        "session_id": sess_id,
        "last_stop_ts": now,
        "last_context_tokens": ctx_tokens,
        "pending_confirm_ts": prev_entry.get("pending_confirm_ts"),
    }
    state["sessions"] = sessions
    # Preserve top-level fields for statusline / legacy readers
    state.update({
        "session_id": sess_id,
        "last_stop_ts": now,
        "last_context_tokens": ctx_tokens,
    })
    _write_json(state_path, state)
    return {"ok": True, "key": ns_key, "state": state}


def _crossed_5h_rollover(client: str, last_stop_ts: float, runway_cache_path: str) -> bool:
    """Checks cached runway_cache.json (non-blocking) for a 5h window reset since last_stop_ts."""
    if last_stop_ts <= 0 or not runway_cache_path or not os.path.exists(runway_cache_path):
        return False
    cache = _read_json(runway_cache_path)
    providers = cache.get("providers")
    if not isinstance(providers, list):
        return False
    target_id = "claude_code" if client == "claude" else client
    for p in providers:
        if not isinstance(p, dict) or p.get("id") != target_id:
            continue
        resets_at = p.get("five_hour_resets_at")
        if not resets_at:
            continue
        try:
            dt = datetime.fromisoformat(str(resets_at).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            window_start_ts = dt.timestamp() - FIVE_HOURS_SECONDS
            if last_stop_ts < window_start_ts:
                return True
        except Exception:
            continue
    return False


def evaluate_cache_submit(
    stdin_text: Optional[str] = None,
    state_path: str = CACHE_GUARD_STATE_PATH,
    config_path: str = CONFIG_PATH,
    now_ts: Optional[float] = None,
    env: Optional[Dict[str, str]] = None,
    client: str = "claude",
    codex_sessions_dir: Optional[str] = None,
    runway_cache_path: str = RUNWAY_CACHE_PATH,
) -> Dict[str, Any]:
    """Evaluates UserPromptSubmit: blocks once on cold >=100K or >=80K 5h rollover, allows retry within 120s."""
    now = time.time() if now_ts is None else float(now_ts)
    cl = _normalize_client(client)
    e = env if env is not None else os.environ
    if str(e.get("TOKENWHACK_CACHE_GUARD", "1")).strip() == "0" or str(e.get("CI", "")).strip() in ("1", "true"):
        return {"allow": True, "reason": "env_bypass"}

    payload = _parse_stdin_json(stdin_text)
    if payload.get("headless") or payload.get("non_interactive"):
        return {"allow": True, "reason": "headless_bypass"}

    prompt = str(payload.get("prompt") or payload.get("user_prompt") or "").strip()
    if prompt.startswith("/compact") or prompt.startswith("/clear"):
        return {"allow": True, "reason": "slash_command_bypass"}

    state = _read_json(state_path)
    sessions = state.get("sessions") if isinstance(state.get("sessions"), dict) else {}
    sess_id = str(payload.get("session_id") or payload.get("thread_id") or state.get("session_id") or "default")
    ns_key = f"{cl}:{sess_id}"
    entry = sessions.get(ns_key) if isinstance(sessions.get(ns_key), dict) else {}

    ctx_tokens = int(payload.get("context_tokens") or entry.get("last_context_tokens") or 0)
    if ctx_tokens == 0 and cl == "codex":
        ctx_tokens = _infer_codex_context_tokens(codex_sessions_dir)
    if ctx_tokens < ROLLOVER_CONTEXT_THRESHOLD:
        return {"allow": True, "reason": "under_threshold"}

    last_stop = float(entry.get("last_stop_ts") or 0.0)
    if last_stop <= 0:
        return {"allow": True, "reason": "no_prior_stop"}

    rollover = _crossed_5h_rollover(cl, last_stop, runway_cache_path)
    cfg = _read_json(config_path)
    ttl_min = _ttl_minutes_for_client(cl, cfg, e)
    idle_sec = now - last_stop
    is_cold_large = (ctx_tokens >= COLD_CACHE_CONTEXT_THRESHOLD) and (idle_sec >= ttl_min * 60)

    if not rollover and not is_cold_large:
        return {"allow": True, "reason": "cache_warm"}

    pending_ts = float(entry.get("pending_confirm_ts") or 0.0)
    if pending_ts > 0 and (now - pending_ts) <= CONFIRM_WINDOW_SECONDS:
        entry.pop("pending_confirm_ts", None)
        sessions[ns_key] = entry
        state["sessions"] = sessions
        _write_json(state_path, state)
        return {"allow": True, "reason": "confirmed"}

    entry["pending_confirm_ts"] = now
    sessions[ns_key] = entry
    state["sessions"] = sessions
    _write_json(state_path, state)
    if rollover:
        return {
            "allow": False,
            "reason": "window_rollover_warning",
            "client": cl,
            "context_tokens": ctx_tokens,
            "message": "Idle session crosses a new 5h window — run `/compact` or start fresh, or press Enter again within 2m to send.",
        }
    ctx_k = max(1, ctx_tokens // 1000)
    return {
        "allow": False,
        "reason": "cold_cache_warning",
        "client": cl,
        "context_tokens": ctx_tokens,
        "idle_minutes": int(idle_sec // 60),
        "message": f"Cache likely cold on {ctx_k}K context — run `/compact` or press Enter again within 2m to send.",
    }


def _wire_hooks_file(
    path: str,
    stop_cmd: str,
    submit_cmd: str,
    dry_run: bool,
    backup_root: Optional[str],
) -> None:
    cfg = _read_json(path)
    hooks = cfg.setdefault("hooks", {})
    if isinstance(hooks, dict):
        stop_list = hooks.setdefault("Stop", [])
        if isinstance(stop_list, list) and not any("cache-stop" in json.dumps(x) for x in stop_list):
            stop_list.append({"hooks": [{"type": "command", "command": stop_cmd}]})
        sub_list = hooks.setdefault("UserPromptSubmit", [])
        if isinstance(sub_list, list) and not any("cache-submit" in json.dumps(x) for x in sub_list):
            sub_list.append({"hooks": [{"type": "command", "command": submit_cmd}]})
    if not dry_run:
        if os.path.exists(path):
            snapshot_file(path, backup_root=backup_root)
        _write_json(path, cfg)


def _unwire_hooks_file(
    path: str,
    dry_run: bool,
    backup_root: Optional[str],
) -> bool:
    cfg = _read_json(path)
    hooks = cfg.get("hooks")
    changed = False
    if isinstance(hooks, dict):
        for key, marker in (("Stop", "cache-stop"), ("UserPromptSubmit", "cache-submit")):
            lst = hooks.get(key)
            if isinstance(lst, list):
                filtered = [x for x in lst if marker not in json.dumps(x)]
                if len(filtered) != len(lst):
                    changed = True
                    if filtered:
                        hooks[key] = filtered
                    else:
                        hooks.pop(key, None)
        if changed and not hooks:
            cfg.pop("hooks", None)
    if changed and not dry_run:
        if os.path.exists(path):
            snapshot_file(path, backup_root=backup_root)
        _write_json(path, cfg)
    return changed


def enable_cache_guard(
    dry_run: bool = False,
    client: str = "all",
    settings_path: Optional[str] = None,
    codex_hooks_path: Optional[str] = None,
    backup_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Wires Stop + UserPromptSubmit Cold-Cache Guard hooks for Claude Code and/or Codex CLI."""
    target = str(client or "all").lower()
    claude_path = settings_path or CLAUDE_SETTINGS_PATH
    codex_path = codex_hooks_path or CODEX_HOOKS_PATH

    updated: List[str] = []
    skipped: List[str] = []
    competing: Optional[str] = None
    codex_note: Optional[str] = None

    if target in ("all", "claude"):
        if target == "claude" or settings_path is not None or os.path.isdir(os.path.dirname(claude_path)):
            competing = detect_competing_cache_guard(settings_path=claude_path)
            if competing:
                skipped.append(f"claude: stepping aside ({competing} already present)")
            else:
                _wire_hooks_file(
                    claude_path,
                    "tokenwhack hook cache-stop",
                    "tokenwhack hook cache-submit",
                    dry_run=dry_run,
                    backup_root=backup_root,
                )
                updated.append(claude_path)

    if target in ("all", "codex"):
        if target == "codex" or codex_hooks_path is not None or os.path.isdir(os.path.dirname(codex_path)):
            _wire_hooks_file(
                codex_path,
                "tokenwhack hook cache-stop --client codex",
                "tokenwhack hook cache-submit --client codex",
                dry_run=dry_run,
                backup_root=backup_root,
            )
            updated.append(codex_path)
            codex_note = "Codex CLI: approve the new TokenWhack hook once inside Codex via /hooks."

    return {
        "ok": True,
        "dry_run": dry_run,
        "client": target,
        "skipped": bool(skipped and not updated),
        "skipped_details": skipped,
        "competing": competing,
        "enabled": bool(updated),
        "updated_files": updated,
        "path": claude_path if target == "claude" else (codex_path if target == "codex" else claude_path),
        "codex_note": codex_note,
    }


def disable_cache_guard(
    dry_run: bool = False,
    client: str = "all",
    settings_path: Optional[str] = None,
    codex_hooks_path: Optional[str] = None,
    backup_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Removes TokenWhack Cold-Cache Guard hooks while preserving unrelated user hooks."""
    target = str(client or "all").lower()
    claude_path = settings_path or CLAUDE_SETTINGS_PATH
    codex_path = codex_hooks_path or CODEX_HOOKS_PATH
    updated_files: List[str] = []

    if target in ("all", "claude") and os.path.exists(claude_path):
        if _unwire_hooks_file(claude_path, dry_run=dry_run, backup_root=backup_root):
            updated_files.append(claude_path)
    if target in ("all", "codex") and os.path.exists(codex_path):
        if _unwire_hooks_file(codex_path, dry_run=dry_run, backup_root=backup_root):
            updated_files.append(codex_path)

    return {
        "ok": True,
        "dry_run": dry_run,
        "client": target,
        "enabled": False,
        "updated": bool(updated_files),
        "updated_files": updated_files,
        "path": claude_path if target == "claude" else (codex_path if target == "codex" else claude_path),
    }


def get_cache_guard_status(
    settings_path: Optional[str] = None,
    codex_hooks_path: Optional[str] = None,
) -> Dict[str, Any]:
    claude_path = settings_path or CLAUDE_SETTINGS_PATH
    codex_path = codex_hooks_path or CODEX_HOOKS_PATH

    competing = detect_competing_cache_guard(settings_path=claude_path)
    claude_blob = json.dumps(_read_json(claude_path).get("hooks") or {})
    claude_enabled = ("cache-stop" in claude_blob) and ("cache-submit" in claude_blob)

    codex_blob = json.dumps(_read_json(codex_path).get("hooks") or {})
    codex_enabled = ("cache-stop" in codex_blob) and ("cache-submit" in codex_blob)

    return {
        "enabled": claude_enabled or codex_enabled,
        "competing": competing,
        "stepped_aside": bool(competing),
        "settings_path": claude_path,
        "clients": {
            "claude": {
                "enabled": claude_enabled,
                "competing": competing,
                "stepped_aside": bool(competing),
                "path": claude_path,
            },
            "codex": {
                "enabled": codex_enabled,
                "path": codex_path,
            },
        },
    }
