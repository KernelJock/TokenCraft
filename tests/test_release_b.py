"""Unit tests for TokenWhack Release B (codexbar, pace labels, Focus Mode, rollover cache, doctor)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import subprocess
from unittest.mock import patch

from tokenwhack.cache_guard import evaluate_cache_submit, record_cache_stop
from tokenwhack.doctor import check_hybrid_stack
from tokenwhack.runway import (
    _CODEXBAR_CACHE,
    compute_pace_label,
    fetch_codexbar_usage,
    get_runway_status,
    parse_agy_usage_payload,
    parse_codexbar_usage_payload,
)
from tokenwhack.statusline import render_statusline


def test_codexbar_parsing_empty_timeout_and_malformed():
    now = datetime(2027, 1, 1, 18, 0, 0, tzinfo=timezone.utc)
    payload = [
        {
            "provider": "claude",
            "usage": {
                "details": [
                    {"label": "5h", "used_pct": 62.0, "reset_at": "2027-01-01T21:00:00Z"},
                    {"label": "weekly", "used_pct": 38.0},
                ]
            },
        },
        {
            "provider": "codex",
            "five_hour_used_pct": 85.0,
            "weekly_used_pct": 92.0,
            "reset_at": "2027-01-01T19:30:00Z",
        },
        {"provider": "broken", "error": "not logged in"},
    ]
    parsed = parse_codexbar_usage_payload(payload, now_utc=now)
    assert "claude_code" in parsed
    assert parsed["claude_code"]["source"] == "codexbar"
    assert parsed["claude_code"]["source_type"] == "Exact"
    assert parsed["claude_code"]["five_hour_used_pct"] == 62.0
    assert parsed["claude_code"]["weekly_used_pct"] == 38.0
    assert parsed["codex"]["weekly_cap_overrides_5h"] is True
    assert "broken" not in parsed

    # Empty [] -> {}
    assert parse_codexbar_usage_payload([]) == {}

    # Timeout -> {}
    _CODEXBAR_CACHE["ts"] = 0.0
    _CODEXBAR_CACHE["data"] = None
    with patch("tokenwhack.runway.shutil.which", return_value="/usr/local/bin/codexbar"), \
         patch("tokenwhack.runway.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="codexbar", timeout=4)):
        assert fetch_codexbar_usage(use_cache=False) == {}

    # Malformed JSON -> {}
    bad = subprocess.CompletedProcess(args=["codexbar"], returncode=0, stdout="{bad", stderr="")
    with patch("tokenwhack.runway.shutil.which", return_value="/usr/local/bin/codexbar"), \
         patch("tokenwhack.runway.subprocess.run", return_value=bad):
        assert fetch_codexbar_usage(use_cache=False) == {}


def test_pace_labels_and_focus_cap_and_agy_weekly_override(tmp_path):
    assert compute_pace_label(15.0, 50.0) == "room to spare"
    assert compute_pace_label(52.0, 50.0) == "on pace"
    assert compute_pace_label(75.0, 50.0) == "burning fast"

    agy = parse_agy_usage_payload({"groups": [{"five_hour_remaining_pct": 80.0, "weekly_remaining_pct": 5.0}]})
    assert agy is not None and agy["weekly_cap_overrides_5h"] is True

    db_path = str(tmp_path / "telemetry.db")
    cfg_path = str(tmp_path / "config.json")
    cache_path = str(tmp_path / "runway_cache.json")

    from tokenwhack.db import TelemetryDB
    db = TelemetryDB(db_path=db_path)
    now = datetime(2027, 1, 1, 18, 0, 0, tzinfo=timezone.utc)
    ts = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    db.log_event(
        source="claude_code",
        event_type="token_usage",
        session_id="s1",
        prompt_tokens=90_000,
        completion_tokens=10_000,
        ingest_source="otel",
        timestamp_utc=ts,
    )
    with patch("tokenwhack.runway.fetch_codexbar_usage", return_value={}), \
         patch("tokenwhack.runway.fetch_agy_usage", return_value=None):
        rw = get_runway_status(
            db_path=db_path,
            config_path=cfg_path,
            cache_path=cache_path,
            now_utc=now,
            use_agy_cache=False,
            focus_cap=100_000,
        )
    assert rw["focus_warning"] is True
    assert "Focus Mode cap" in (rw["focus_message"] or "")
    assert (tmp_path / "runway_cache.json").exists()


def test_rollover_cache_in_cache_guard_and_statusline(tmp_path):
    state_path = str(tmp_path / "cg_state.json")
    cfg_path = str(tmp_path / "config.json")
    rw_cache_path = str(tmp_path / "runway_cache.json")

    now = datetime(2027, 1, 1, 18, 0, 0, tzinfo=timezone.utc)
    t_stop = (now - timedelta(minutes=20)).timestamp()
    # Window reset 10m ago (so five_hour_resets_at = now + 4h50m -> window_start = now - 10m > t_stop)
    resets_at = (now + timedelta(hours=4, minutes=50)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (tmp_path / "runway_cache.json").write_text(
        json.dumps({
            "providers": [
                {
                    "id": "claude_code",
                    "plan_mode": "5h_weekly",
                    "five_hour_used_pct": 64.0,
                    "five_hour_resets_at": resets_at,
                    "pace_label": "on pace",
                }
            ]
        }),
        encoding="utf-8",
    )

    record_cache_stop(
        stdin_text=json.dumps({"session_id": "s-roll", "context_tokens": 90_000}),
        state_path=state_path,
        now_ts=t_stop,
        client="claude",
    )
    res = evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "s-roll", "prompt": "continue"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=now.timestamp(),
        env={},
        client="claude",
        runway_cache_path=rw_cache_path,
    )
    assert res["allow"] is False
    assert res["reason"] == "window_rollover_warning"

    line = render_statusline(
        stdin_text=json.dumps({"context_window": {"used_percentage": 42}}),
        cache_state_path=state_path,
        config_path=cfg_path,
        runway_cache_path=rw_cache_path,
        now_ts=now.timestamp(),
    )
    assert "TW · ctx 42% · 5h 64% (on pace)" in line


def test_doctor_runway_reports_cli_availability():
    hybrid = check_hybrid_stack(include_mem_sample=False)
    assert "codexbar_available" in hybrid["runway"]["summary"]
    assert "agy_available" in hybrid["runway"]["summary"]


def test_llmfit_model_normalization_handles_notes_list_and_fields():
    from tokenwhack.routing_profiles import get_model_recommendations

    llmfit_payload = {
        "models": [
            {
                "name": "br1-pist/Qwen3.8-27B-AgentCoder-MLX-4bit",
                "best_quant": "mlx-4bit",
                "effective_context_length": 16384,
                "memory_required_gb": 13.97,
                "estimated_tps": 6.9,
                "notes": ["Fits comfortably in 24 GB", "MLX 4-bit"],
            }
        ]
    }
    ok_proc = subprocess.CompletedProcess(
        args=["llmfit"], returncode=0, stdout=json.dumps(llmfit_payload), stderr=""
    )
    with patch("tokenwhack.routing_profiles.detect_llmfit", return_value={"installed": True, "path": "/opt/homebrew/bin/llmfit"}), \
         patch("tokenwhack.routing_profiles.subprocess.run", return_value=ok_proc):
        res = get_model_recommendations(ram_gb=24.0, bandwidth_gbs=153.0)

    assert res["source"] == "llmfit"
    m = res["models"][0]
    assert m["quant"] == "mlx-4bit"
    assert m["ctx"] == 16384
    assert m["est_ram_gb"] == 14.0
    assert isinstance(m["notes"], str) and "Fits comfortably in 24 GB" in m["notes"]
    assert "tok/s" in m["est_tok_per_sec"]
