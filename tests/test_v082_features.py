"""Unit tests for TokenWhack v0.8.2 (Output-Token Discipline + Multi-Provider 5h/Weekly Runway)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import subprocess
import sys
from unittest.mock import patch

from tokenwhack.audit import _finalize_audit
from tokenwhack.db import TelemetryDB
from tokenwhack.doctor import check_hybrid_stack
from tokenwhack.init_project import CONCISE_END_MARKER, CONCISE_START_MARKER, init_project
from tokenwhack.runway import (
    _AGY_CACHE,
    configure_runway,
    fetch_agy_usage,
    get_runway_status,
    parse_agy_usage_payload,
)


def test_concise_output_rule_injection_toggle_and_idempotency(tmp_path):
    # Default / --concise-output ON injects marked block
    r1 = init_project(str(tmp_path), skip_graphify=True, concise_output=True)
    agents_md = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    claude_md = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    gemini_md = (tmp_path / "GEMINI.md").read_text(encoding="utf-8")
    for text in (agents_md, claude_md, gemini_md):
        assert CONCISE_START_MARKER in text
        assert CONCISE_END_MARKER in text
        assert "Output-Token Discipline" in text

    # Re-running with concise_output=True is idempotent
    r2 = init_project(str(tmp_path), skip_graphify=True, concise_output=True)
    assert str(tmp_path / "AGENTS.md") in r2["unchanged"]

    # --no-concise-output removes only the concise-output block
    init_project(str(tmp_path), skip_graphify=True, concise_output=False)
    agents_after = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert CONCISE_START_MARKER not in agents_after
    assert "## Context Hygiene" in agents_after


def test_audit_output_share_math_and_bloat_tip():
    agg = {
        "session_id": "s1",
        "window": "today",
        "window_label": "Today",
        "session_count": 1,
        "cache_hit_rate": 0.0,
        "input_tokens": 1000,
        "cache_read_tokens": 9000,
        "output_tokens": 1500,
        "billed_tokens": 2500,
        "total_cloud_tokens": 11500,
        "total_turns": 4,
        "cloud_models": {"claude-sonnet-4": 2500},
        "offload_ratio": 0.0,
        "missed_local_offloads": {"repair_loops": 0, "single_file_edits": 0, "local_delegations": 0, "total_missed": 0},
    }
    res = _finalize_audit(agg, {"runs": 0, "prompt_tokens": 0, "eval_tokens": 0, "total_tokens": 0, "models": {}}, {"installed": False})
    assert res["output_share_pct"] == 60.0  # 1500 / (1000 + 1500)
    assert res["output_to_uncached_ratio"] == 1.5
    assert res["output_bloat_tip"] is not None
    assert ">35%" in res["output_bloat_tip"]


def test_agy_usage_parsing_fallbacks_and_weekly_override():
    now = datetime(2027, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    payload = {
        "groups": [
            {"name": "Claude", "five_hour_remaining_pct": 65.0, "weekly_remaining_pct": 8.0, "resets_in_seconds": 5400},
            {"name": "Gemini", "five_hour_remaining_pct": 90.0, "weekly_remaining_pct": 50.0, "resets_in_seconds": 7200},
        ]
    }
    parsed = parse_agy_usage_payload(payload, now_utc=now)
    assert parsed is not None
    assert parsed["five_hour_remaining_pct"] == 65.0
    assert parsed["five_hour_used_pct"] == 35.0
    assert parsed["weekly_remaining_pct"] == 8.0
    assert parsed["weekly_cap_overrides_5h"] is True
    assert parsed["resets_in_seconds"] == 5400

    # Missing binary -> None
    _AGY_CACHE["ts"] = 0.0
    _AGY_CACHE["data"] = None
    with patch("tokenwhack.runway.shutil.which", return_value=None):
        assert fetch_agy_usage(use_cache=False) is None

    # Timeout -> None
    with patch("tokenwhack.runway.shutil.which", return_value="/usr/local/bin/agy"), \
         patch("tokenwhack.runway.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="agy", timeout=3)):
        assert fetch_agy_usage(use_cache=False) is None

    # Malformed JSON -> None
    bad_proc = subprocess.CompletedProcess(args=["agy"], returncode=0, stdout="{not-json", stderr="")
    with patch("tokenwhack.runway.shutil.which", return_value="/usr/local/bin/agy"), \
         patch("tokenwhack.runway.subprocess.run", return_value=bad_proc):
        assert fetch_agy_usage(use_cache=False) is None


def test_runway_5h_clock_weekly_only_and_rollover_trap(tmp_path):
    db_path = str(tmp_path / "telemetry.db")
    cfg_path = str(tmp_path / "config.json")
    db = TelemetryDB(db_path=db_path)

    now = datetime(2027, 1, 1, 15, 0, 0, tzinfo=timezone.utc)
    # High-context idle session from 8 hours ago (window expired 3h ago; crossed 5h boundary!)
    stale_ts = (now - timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")
    db.log_event(
        source="claude_code",
        event_type="token_usage",
        session_id="stale-sess",
        prompt_tokens=20_000,
        cache_read_tokens=70_000,  # 90K context >= 80K
        completion_tokens=1_000,
        ingest_source="otel",
        timestamp_utc=stale_ts,
    )
    # Active 5h window started 2 hours ago on claude_code
    active_ts = (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    db.log_event(
        source="claude_code",
        event_type="token_usage",
        session_id="active-sess",
        prompt_tokens=200_000,
        cache_read_tokens=10_000,
        completion_tokens=20_000,
        ingest_source="otel",
        timestamp_utc=active_ts,
    )
    # Codex configured as weekly_only
    configure_runway(provider="codex", plan_mode="weekly_only", budget_weekly=500_000, config_path=cfg_path)
    db.log_event(
        source="codex",
        event_type="token_usage",
        session_id="codex-sess",
        prompt_tokens=100_000,
        completion_tokens=10_000,
        ingest_source="otel",
        timestamp_utc=active_ts,
    )
    configure_runway(provider="claude_code", plan_mode="5h_weekly", budget_5h=250_000, config_path=cfg_path)

    with patch("tokenwhack.runway.fetch_agy_usage", return_value=None):
        rw = get_runway_status(db_path=db_path, config_path=cfg_path, now_utc=now, use_agy_cache=False)

    by_id = {p["id"]: p for p in rw["providers"]}
    assert by_id["claude_code"]["source_type"] == "Est."
    assert by_id["claude_code"]["five_hour_tokens"] == 230_000
    assert by_id["claude_code"]["five_hour_used_pct"] == 92.0
    assert by_id["claude_code"]["resets_in_seconds"] == 3 * 3600  # 5h - 2h = 3h
    assert rw["shift_to_local_recommended"] is True

    assert by_id["codex"]["plan_mode"] == "weekly_only"
    assert len(rw["rollover_nudges"]) == 1
    assert rw["rollover_nudges"][0]["session_id"] == "stale-sess"


def test_runway_cli_and_doctor_json_schema():
    cli_out = subprocess.check_output([sys.executable, "bin/tokenwhack", "runway", "--json"], text=True)
    rw_json = json.loads(cli_out)
    assert "providers" in rw_json
    assert "shift_to_local_recommended" in rw_json
    assert "rollover_nudges" in rw_json

    hybrid = check_hybrid_stack(include_mem_sample=False)
    assert "runway" in hybrid
    assert "providers" in hybrid["runway"]
