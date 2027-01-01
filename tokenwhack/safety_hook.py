#!/usr/bin/env python3
"""TokenWhack Destructive-Command Safety Guard (`PreToolUse` hook).

Reads a tool-call JSON payload on stdin and blocks catastrophic shell commands
(e.g., `rm -rf ~`, `rm -rf /`, `git push --force`, `git reset --hard`,
`DROP DATABASE`) before an autonomous coding agent executes them.
"""
from __future__ import annotations


import json
import re
import sys
from typing import Optional

_BLOCK_RULES = [
    (
        re.compile(r"\brm\s+-[a-zA-Z]*[rR][a-zA-Z]*f[a-zA-Z]*\s+(?:/\s*$|/\*|~(?:/\s*$|\s|$)|\$HOME(?:/\s*$|\s|$)|\.(?:/\s*$|\s|$))"),
        "Blocked destructive `rm -rf` targeting root, home directory, or current workspace root.",
    ),
    (
        re.compile(r"\brm\s+-[a-zA-Z]*f[a-zA-Z]*[rR][a-zA-Z]*\s+(?:/\s*$|/\*|~(?:/\s*$|\s|$)|\$HOME(?:/\s*$|\s|$)|\.(?:/\s*$|\s|$))"),
        "Blocked destructive `rm -fr` targeting root, home directory, or current workspace root.",
    ),
    (
        re.compile(r"\bgit\s+push\b(?!.*--force-with-lease).*(?:\s--force\b|\s-f\b)"),
        "Blocked `git push --force`. Use `--force-with-lease` or run manually if intended.",
    ),
    (
        re.compile(r"\bgit\s+reset\s+--hard\b"),
        "Blocked `git reset --hard` to protect uncommitted work. Create a TokenWhack Checkpoint first.",
    ),
    (
        re.compile(r"\bgit\s+clean\s+-(?:[a-zA-Z]*f[a-zA-Z]*[dx]|[a-zA-Z]*[dx][a-zA-Z]*f)\b"),
        "Blocked destructive `git clean -fd`/`-fx` that deletes untracked files.",
    ),
    (
        re.compile(r"\bchmod\s+-R\s+777\s+/(?:\s|$)"),
        "Blocked `chmod -R 777 /`.",
    ),
    (
        re.compile(r"\bmkfs\.[a-z0-9]+\b|\bdd\b[^\n]*\bof=/dev/"),
        "Blocked raw disk write (`mkfs` / `dd of=/dev/...`).",
    ),
    (
        re.compile(r"\bDROP\s+(?:DATABASE|SCHEMA)\b", re.IGNORECASE),
        "Blocked destructive SQL `DROP DATABASE` / `DROP SCHEMA`.",
    ),
]


def check_command_safety(command: str) -> Optional[str]:
    """Returns a blocking reason if `command` matches a catastrophic pattern, else None."""
    if not command or not isinstance(command, str):
        return None
    for pattern, reason in _BLOCK_RULES:
        if pattern.search(command):
            return reason
    return None


def _extract_command(payload: dict) -> str:
    tool_input = payload.get("tool_input") or payload.get("input") or {}
    if isinstance(tool_input, dict):
        for key in ("command", "CommandLine", "cmd"):
            val = tool_input.get(key)
            if isinstance(val, str) and val.strip():
                return val
    for key in ("command", "CommandLine"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload = json.loads(raw)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0

    cmd = _extract_command(payload)
    reason = check_command_safety(cmd)
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
