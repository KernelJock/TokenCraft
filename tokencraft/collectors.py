"""TokenCraft Multi-Client Collectors: Claude Code & OpenAI Codex CLI local JSONL parsers."""
from __future__ import annotations


import glob
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def collect_claude_code(since_utc: Optional[datetime] = None, base_dir: Optional[str] = None) -> Dict[str, Any]:
    """Parses ~/.claude/projects/*/*.jsonl for Claude Code token usage."""
    root = base_dir or os.path.expanduser("~/.claude/projects")
    result: Dict[str, Any] = {
        "client": "Claude Code",
        "turns": 0,
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "billed_tokens": 0,
        "models": {},
        "buckets": {},
        "repos": {},
    }
    if not os.path.isdir(root):
        return result

    for path in glob.glob(os.path.join(root, "*", "*.jsonl")):
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    dt = _parse_iso(entry.get("timestamp"))
                    if since_utc is not None and dt is not None and dt < since_utc:
                        continue

                    msg = entry.get("message")
                    if not isinstance(msg, dict):
                        continue
                    usage = msg.get("usage")
                    if not isinstance(usage, dict):
                        continue

                    in_tok = int(usage.get("input_tokens", 0) or 0) + int(
                        usage.get("cache_creation_input_tokens", 0) or 0
                    )
                    cache_tok = int(usage.get("cache_read_input_tokens", 0) or 0)
                    out_tok = int(usage.get("output_tokens", 0) or 0)
                    if in_tok == 0 and cache_tok == 0 and out_tok == 0:
                        continue

                    billed = in_tok + out_tok
                    model = str(msg.get("model") or "claude")
                    result["turns"] += 1
                    result["input_tokens"] += in_tok
                    result["cache_read_tokens"] += cache_tok
                    result["output_tokens"] += out_tok
                    result["billed_tokens"] += billed
                    result["models"][model] = result["models"].get(model, 0) + billed

                    if dt is not None:
                        b_key = dt.astimezone().strftime("%m-%d")
                        result["buckets"][b_key] = result["buckets"].get(b_key, 0) + billed

                    cwd = entry.get("cwd")
                    if isinstance(cwd, str) and os.path.isdir(cwd):
                        name = os.path.basename(cwd.rstrip("/")) or cwd
                        r = result["repos"].setdefault(
                            name, {"name": name, "path": cwd, "cloud_tokens": 0, "missed_local": 0}
                        )
                        r["cloud_tokens"] += billed
        except OSError:
            continue

    return result


def collect_codex_cli(since_utc: Optional[datetime] = None, base_dir: Optional[str] = None) -> Dict[str, Any]:
    """Parses ~/.codex/sessions/**/*.jsonl for OpenAI Codex CLI token usage."""
    root = base_dir or os.path.expanduser("~/.codex/sessions")
    result: Dict[str, Any] = {
        "client": "Codex CLI",
        "turns": 0,
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "billed_tokens": 0,
        "models": {},
        "buckets": {},
        "repos": {},
    }
    if not os.path.isdir(root):
        return result

    for path in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        current_model = "codex"
        current_cwd = None
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    payload = entry.get("payload")
                    if not isinstance(payload, dict):
                        continue

                    etype = entry.get("type")
                    if etype in ("session_meta", "turn_context"):
                        if payload.get("model"):
                            current_model = str(payload["model"])
                        if payload.get("cwd"):
                            current_cwd = str(payload["cwd"])
                        continue

                    if etype != "event_msg" or payload.get("type") != "token_count":
                        continue

                    dt = _parse_iso(entry.get("timestamp"))
                    if since_utc is not None and dt is not None and dt < since_utc:
                        continue

                    info = payload.get("info")
                    if not isinstance(info, dict):
                        continue
                    usage = info.get("last_token_usage")
                    if not isinstance(usage, dict):
                        continue

                    raw_in = int(usage.get("input_tokens", 0) or 0)
                    cache_tok = int(usage.get("cached_input_tokens", 0) or 0)
                    in_tok = max(0, raw_in - cache_tok)
                    out_tok = int(usage.get("output_tokens", 0) or 0)
                    if in_tok == 0 and cache_tok == 0 and out_tok == 0:
                        continue

                    billed = in_tok + out_tok
                    result["turns"] += 1
                    result["input_tokens"] += in_tok
                    result["cache_read_tokens"] += cache_tok
                    result["output_tokens"] += out_tok
                    result["billed_tokens"] += billed
                    result["models"][current_model] = result["models"].get(current_model, 0) + billed

                    if dt is not None:
                        b_key = dt.astimezone().strftime("%m-%d")
                        result["buckets"][b_key] = result["buckets"].get(b_key, 0) + billed

                    if current_cwd and os.path.isdir(current_cwd):
                        name = os.path.basename(current_cwd.rstrip("/")) or current_cwd
                        r = result["repos"].setdefault(
                            name, {"name": name, "path": current_cwd, "cloud_tokens": 0, "missed_local": 0}
                        )
                        r["cloud_tokens"] += billed
        except OSError:
            continue

    return result
