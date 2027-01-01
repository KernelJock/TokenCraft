"""Unit tests for TokenCraft v0.6.3 (competing proxies, telemetry parsers, escalation waste, TCC, py3.9)."""

import glob
import json
import os
from unittest.mock import MagicMock, patch

from tokencraft.audit import _accumulate_transcript
from tokencraft.doctor import check_competing_proxies, check_telemetry_parsers
from tokencraft.setup_env import scan_local_repos


def test_check_competing_proxies_detects_all_common_proxies(tmp_path):
    rtk_dir = tmp_path / ".config" / "rtk"
    rtk_dir.mkdir(parents=True)
    (rtk_dir / "config.toml").write_text("[proxy]\nenabled = true\n", encoding="utf-8")

    ccr_dir = tmp_path / ".claude-code-router"
    ccr_dir.mkdir(parents=True)
    (ccr_dir / "config.json").write_text("{}", encoding="utf-8")

    env = {
        "ANTHROPIC_BASE_URL": "http://127.0.0.1:4000",
        "OPENAI_BASE_URL": "https://api.portkey.ai/v1",
        "HTTP_PROXY": "http://proxy.corp:8080",
        "NO_PROXY": "",
    }
    with patch("tokencraft.doctor.subprocess.run", return_value=MagicMock(returncode=1, stdout="")):
        res = check_competing_proxies(home_dir=str(tmp_path), env=env)

    assert res["rtk_proxy_active"] is True
    for expected in ("rtk_proxy", "litellm", "claude_code_router", "custom_gateway", "system_http_proxy"):
        assert expected in res["detected"]
    assert len(res["warnings"]) >= 5


def test_check_telemetry_parsers_lists_setup_only_clients(tmp_path):
    res = check_telemetry_parsers(home_dir=str(tmp_path))
    names = {s["client"] for s in res["sources"]}
    assert "Antigravity" in names
    assert "Claude Code" in names
    assert "Codex CLI" in names
    assert "OpenCode" in names
    assert "RTK CLI" in names
    assert "Xcode" in res["setup_only_clients"]
    assert "Cursor" in res["setup_only_clients"]


def test_local_escalation_waste_detection(tmp_path):
    transcript = tmp_path / "transcript.jsonl"
    rows = [
        {
            "type": "PLANNER_RESPONSE",
            "created_at": "2026-12-31T10:00:00Z",
            "tool_calls": [
                {"name": "invoke_subagent", "args": {"TypeName": "local-coder", "Prompt": "Fix /repo/src/app.py"}},
                {"name": "edit_file", "args": {"Path": "/repo/src/app.py"}},
            ],
            "input_tokens": 100,
            "cache_read_tokens": 0,
            "output_tokens": 50,
        },
        {
            "type": "PLANNER_RESPONSE",
            "created_at": "2026-12-31T10:01:00Z",
            "tool_calls": [
                {"name": "edit_file", "args": {"Path": "/repo/src/app.py"}},
            ],
            "input_tokens": 200,
            "cache_read_tokens": 0,
            "output_tokens": 60,
        },
    ]
    transcript.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    agg = {
        "session_id": "test",
        "window": "session",
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "total_turns": 0,
        "cloud_models": {},
        "_explicit_billed_sum": 0,
        "_saw_explicit_billed": False,
        "missed_local_offloads": {"repair_loops": 0, "single_file_edits": 0, "local_delegations": 0},
    }
    _accumulate_transcript(str(transcript), agg)
    assert agg.get("_escalation_waste_count") == 1
    assert "app.py" in agg.get("_escalation_waste_files", [])


def test_scan_local_repos_warns_for_tcc_protected_folder(tmp_path):
    fake_docs = tmp_path / "Documents"
    repo = fake_docs / "my-repo"
    (repo / ".git").mkdir(parents=True)

    real_expanduser = os.path.expanduser

    def fake_expand(p):
        if p == "~/Documents":
            return str(fake_docs)
        if p == "~/Desktop":
            return str(tmp_path / "Desktop")
        if p == "~/Downloads":
            return str(tmp_path / "Downloads")
        return real_expanduser(p)

    with patch("tokencraft.setup_env.os.path.expanduser", side_effect=fake_expand):
        scan = scan_local_repos(roots=[str(fake_docs)])

    assert len(scan["tcc_warnings"]) == 1
    assert "TCC" in scan["tcc_warnings"][0]


def test_all_tokencraft_modules_have_future_annotations():
    for path in sorted(glob.glob(os.path.join("tokencraft", "*.py"))):
        txt = open(path, "r", encoding="utf-8").read()
        assert "from __future__ import annotations" in txt, f"Missing future annotations in {path}"
