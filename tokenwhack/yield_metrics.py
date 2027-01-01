"""Git-joined yield metrics: Tokens per Commit and Zero-Commit Burn (stdlib only)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import sqlite3
import subprocess
from typing import Any, Dict, List, Optional, Set

from tokenwhack.db import DB_PATH


def count_git_commits(repo_dir: str, since_utc: Optional[datetime] = None) -> int:
    """Returns commit count in `repo_dir` since `since_utc`, or 0 for non-Git/empty repos."""
    if not repo_dir or not os.path.isdir(repo_dir):
        return 0
    cmd = ["git", "-C", repo_dir, "rev-list", "--count"]
    if since_utc is not None:
        iso = since_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        cmd.append(f"--since={iso}")
    cmd.append("HEAD")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        if proc.returncode != 0:
            return 0
        return max(0, int((proc.stdout or "0").strip()))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return 0


def compute_yield_metrics(
    repo_paths: Optional[List[str]] = None,
    uncached_tokens: int = 0,
    output_tokens: int = 0,
    db_path: str = DB_PATH,
    since_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Joins Git commit counts with local telemetry to compute Tokens/Commit and Zero-Commit Burn."""
    paths: Set[str] = {os.path.abspath(p) for p in (repo_paths or []) if p and os.path.isdir(p)}
    session_burn: Dict[str, Dict[str, Any]] = {}

    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            if since_utc is not None:
                rows = conn.execute(
                    """
                    SELECT session_id, prompt_tokens, completion_tokens, metadata
                    FROM events
                    WHERE event_type = 'token_usage' AND timestamp >= ?
                    """,
                    (since_utc.strftime("%Y-%m-%d %H:%M:%S"),),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT session_id, prompt_tokens, completion_tokens, metadata
                    FROM events
                    WHERE event_type = 'token_usage'
                    """,
                ).fetchall()
            conn.close()
        except sqlite3.Error:
            rows = []

        for r in rows:
            sid = str(r["session_id"] or "").strip() or "_unknown"
            meta_raw = r["metadata"]
            cwd = ""
            if meta_raw:
                try:
                    m = json.loads(meta_raw)
                    cwd = str(m.get("cwd") or m.get("workspace_dir") or "").strip()
                except Exception:
                    cwd = ""
            if cwd and os.path.isdir(cwd):
                paths.add(os.path.abspath(cwd))
            entry = session_burn.setdefault(sid, {"cwd": cwd, "uncached": 0, "output": 0})
            if cwd and not entry["cwd"]:
                entry["cwd"] = cwd
            entry["uncached"] += int(r["prompt_tokens"] or 0)
            entry["output"] += int(r["completion_tokens"] or 0)

    repo_commits: Dict[str, int] = {}
    total_commits = 0
    for p in sorted(paths):
        c = count_git_commits(p, since_utc=since_utc)
        repo_commits[p] = c
        total_commits += c

    zero_commit_burn = 0
    for s_info in session_burn.values():
        cwd = os.path.abspath(s_info["cwd"]) if s_info["cwd"] and os.path.isdir(s_info["cwd"]) else ""
        if cwd and repo_commits.get(cwd, 0) == 0:
            zero_commit_burn += s_info["uncached"] + s_info["output"]
    if total_commits == 0 and zero_commit_burn == 0:
        zero_commit_burn = int(uncached_tokens or 0) + int(output_tokens or 0)

    uncached_per_commit = int(round(float(uncached_tokens) / float(total_commits))) if total_commits > 0 else None
    output_per_commit = int(round(float(output_tokens) / float(total_commits))) if total_commits > 0 else None

    return {
        "commits": total_commits,
        "tracked_repos": len(repo_commits),
        "uncached_tokens_per_commit": uncached_per_commit,
        "output_tokens_per_commit": output_per_commit,
        "zero_commit_burn_tokens": zero_commit_burn,
    }
