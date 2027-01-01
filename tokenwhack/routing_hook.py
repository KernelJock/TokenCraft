#!/usr/bin/env python3
"""TokenWhack Antigravity Hook: nudges local delegation on failed build/test loops."""
from __future__ import annotations


import json
import re
import sys

BUILD_TEST_RE = re.compile(
    r"\b(cargo\s+(check|clippy|test|build)|pytest|npm\s+(run\s+)?test|tsc|eslint|ruff|swift\s+(build|test))\b"
)


def main():
    try:
        raw = sys.stdin.read().strip()
        if not raw:
            return
        payload = json.loads(raw)
    except Exception:
        return

    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    tool_resp = payload.get("tool_response") or {}

    if tool_name == "run_command":
        cmd = str(tool_input.get("CommandLine") or "")
        if "agy-local" in cmd or not BUILD_TEST_RE.search(cmd):
            return
        exit_code = tool_resp.get("exit_code")
        resp_text = json.dumps(tool_resp) if isinstance(tool_resp, dict) else str(tool_resp)
        failed = (exit_code is not None and exit_code != 0) or ("Command exited with code 1" in resp_text) or ("Command exited with code 2" in resp_text)
        if failed:
            out = {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": (
                        "TokenWhack Routing Nudge: A build/test command failed. "
                        "With RTK + Graphify, fixes spanning <=3 files fit cleanly in 24K local context — "
                        "delegate the repair loop to `~/.local/bin/agy-local --dir <repo> \"<task>\"` or `local-coder`."
                    ),
                }
            }
            sys.stdout.write(json.dumps(out))
            sys.stdout.flush()


if __name__ == "__main__":
    main()
