"""Unit tests for TokenCraft v0.8.1 (local OTLP receiver, dedup, auto-wiring, watchdog)."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest

from tokencraft.db import TelemetryDB
from tokencraft.otel_receiver import (
    OTEL_HOST,
    disable_otel,
    enable_otel,
    normalize_otlp_logs,
    normalize_otlp_metrics,
    normalize_otlp_traces,
    select_otel_port,
    start_otel_server,
)
from tokencraft.watchdog import evaluate_session_watchdog


def test_otlp_normalizers_and_privacy_hard_stop(tmp_path):
    traces_payload = {
        "resourceSpans": [{
            "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude_code"}}]},
            "scopeSpans": [{
                "spans": [
                    {
                        "traceId": "t1",
                        "parentSpanId": "",
                        "name": "llm_call",
                        "attributes": [
                            {"key": "gen_ai.request.model", "value": {"stringValue": "claude-sonnet-4"}},
                            {"key": "gen_ai.usage.input_tokens", "value": {"intValue": 1000}},
                            {"key": "gen_ai.usage.output_tokens", "value": {"intValue": 200}},
                            {"key": "gen_ai.usage.cache_read.input_tokens", "value": {"intValue": 5000}},
                            {"key": "gen_ai.prompt", "value": {"stringValue": "SECRET PROMPT"}},
                            {"key": "gen_ai.completion", "value": {"stringValue": "SECRET OUTPUT"}},
                        ],
                    },
                    {
                        "traceId": "t1",
                        "parentSpanId": "parent123",
                        "name": "subagent_call",
                        "attributes": [
                            {"key": "gen_ai.request.model", "value": {"stringValue": "claude-haiku-4"}},
                            {"key": "gen_ai.usage.input_tokens", "value": {"intValue": 300}},
                            {"key": "gen_ai.usage.output_tokens", "value": {"intValue": 100}},
                        ],
                    },
                ]
            }],
        }]
    }
    tr = normalize_otlp_traces(traces_payload)
    assert len(tr) == 2
    assert tr[0]["agent_role"] == "orchestrator"
    assert tr[1]["agent_role"] == "subagent"
    assert tr[0]["source"] == "claude_code"
    assert "gen_ai.prompt" not in tr[0]["metadata"]

    metrics_payload = {
        "resourceMetrics": [{
            "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-code"}}]},
            "scopeMetrics": [{
                "metrics": [{
                    "name": "claude_code.token.usage",
                    "sum": {"dataPoints": [
                        {"asInt": 420, "attributes": [{"key": "type", "value": {"stringValue": "output"}}, {"key": "model", "value": {"stringValue": "claude-sonnet-4"}}]},
                    ]},
                }]
            }],
        }]
    }
    mt = normalize_otlp_metrics(metrics_payload)
    assert len(mt) == 1 and mt[0]["completion_tokens"] == 420

    logs_payload = {
        "resourceLogs": [{
            "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-code"}}]},
            "scopeLogs": [{
                "logRecords": [{
                    "body": {"stringValue": "DO NOT STORE THIS PROMPT"},
                    "attributes": [
                        {"key": "event.name", "value": {"stringValue": "claude_code.api_request"}},
                        {"key": "input_tokens", "value": {"intValue": 700}},
                        {"key": "output_tokens", "value": {"intValue": 150}},
                        {"key": "model", "value": {"stringValue": "claude-sonnet-4"}},
                    ],
                }]
            }],
        }]
    }
    lg = normalize_otlp_logs(logs_payload)
    assert len(lg) == 1 and lg[0]["prompt_tokens"] == 700
    assert "body" not in lg[0]["metadata"]

    # DB privacy hard-stop
    db = TelemetryDB(db_path=str(tmp_path / "telemetry.db"))
    db.log_event(
        source="claude_code",
        event_type="token_usage",
        prompt_tokens=100,
        completion_tokens=50,
        ingest_source="otel",
        agent_role="subagent",
        metadata={"prompt": "SECRET", "completion": "SECRET2", "tool_name": "rg"},
    )
    row = dict(db.get_latest_metrics(1)[0])
    assert "SECRET" not in (row["metadata"] or "")
    assert "rg" in (row["metadata"] or "")
    assert db.active_otel_clients(within_minutes=10) == ["claude_code"]
    tel = db.get_otel_telemetry()
    assert tel["subagent_tokens"] == 150
    assert db.get_ingest_counts(within_hours=24)["otel"] == 1


def test_otel_http_server_localhost_and_415_protobuf(tmp_path):
    db_path = str(tmp_path / "otel.db")
    st_path = str(tmp_path / "otel_state.json")
    server, port = start_otel_server(port=0, db_path=db_path, state_path=st_path, blocking=False)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        assert server.server_address[0] == OTEL_HOST == "127.0.0.1"
        health = json.loads(opener.open(f"http://127.0.0.1:{port}/health", timeout=2).read().decode("utf-8"))
        assert health["ok"] is True

        # Protobuf -> 415
        pb_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/traces",
            data=b"\x0a\x02hi",
            headers={"Content-Type": "application/x-protobuf"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            opener.open(pb_req, timeout=2)
        assert exc.value.code == 415

        # JSON trace -> 200 {}
        payload = json.dumps({
            "resourceSpans": [{
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "codex"}}]},
                "scopeSpans": [{"spans": [{"traceId": "tx", "attributes": [
                    {"key": "gen_ai.usage.input_tokens", "value": {"intValue": 250}},
                    {"key": "gen_ai.usage.output_tokens", "value": {"intValue": 50}},
                ]}]}],
            }]
        }).encode("utf-8")
        js_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/traces",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        resp = opener.open(js_req, timeout=2)
        assert resp.status == 200
        assert json.loads(resp.read().decode("utf-8")) == {}
        assert TelemetryDB(db_path=db_path).active_otel_clients(within_minutes=10) == ["codex"]
    finally:
        server.shutdown()
        server.server_close()


def test_select_otel_port_fallback_and_strict_localhost():
    with pytest.raises(ValueError):
        select_otel_port(host="0.0.0.0")

    def fake_busy(port, host="127.0.0.1"):
        return port == 4318

    with patch("tokencraft.otel_receiver._is_port_busy", side_effect=fake_busy):
        res = select_otel_port(preferred=4318, fallback=14318)
    assert res["port"] == 14318
    assert res["fallback_used"] is True


def test_enable_disable_otel_dry_run_backup_and_preserve_custom(tmp_path):
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    settings_path = claude_dir / "settings.json"
    settings_path.write_text(json.dumps({"theme": "dark"}), encoding="utf-8")
    backup_root = str(tmp_path / "backups")

    dry = enable_otel(dry_run=True, home_dir=str(tmp_path), backup_root=backup_root, start_service=False)
    assert dry["ok"] is True and dry["dry_run"] is True
    assert "env" not in json.loads(settings_path.read_text(encoding="utf-8"))

    en = enable_otel(dry_run=False, home_dir=str(tmp_path), backup_root=backup_root, start_service=False)
    assert en["ok"] is True
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    assert data["env"]["OTEL_EXPORTER_OTLP_PROTOCOL"] == "http/json"
    assert data["env"]["OTEL_LOG_USER_PROMPTS"] == "0"
    assert data["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"].startswith("http://127.0.0.1:")

    dis = disable_otel(dry_run=False, home_dir=str(tmp_path), backup_root=backup_root)
    assert dis["ok"] is True
    after = json.loads(settings_path.read_text(encoding="utf-8"))
    assert "env" not in after and after["theme"] == "dark"

    # Preserve non-localhost endpoint unless force=True
    settings_path.write_text(
        json.dumps({"env": {"OTEL_EXPORTER_OTLP_ENDPOINT": "https://otlp.datadoghq.com"}}),
        encoding="utf-8",
    )
    pres = enable_otel(dry_run=False, force=False, home_dir=str(tmp_path), backup_root=backup_root, start_service=False)
    assert any("preserving existing" in s for s in pres["skipped"])
    assert json.loads(settings_path.read_text(encoding="utf-8"))["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == "https://otlp.datadoghq.com"


def test_watchdog_runaway_progress_cooldown_and_compaction_fatigue():
    same_sig = {"is_git": True, "head": "abc123", "diff_hash": "deadbeef"}
    moved_sig = {"is_git": True, "head": "abc123", "diff_hash": "cafebabe"}
    state: dict = {"snooze_until": 0, "cooldowns": {}, "dismissed": []}

    # High uncached + zero progress -> alert
    r1 = evaluate_session_watchdog("s1", "/repo/app", 180_000, 6, same_sig, same_sig, state=state, now_ts=1000.0)
    assert r1["triggered"] is True and r1["alerts"][0]["kind"] == "runaway_loop"

    # Cooldown suppression
    r2 = evaluate_session_watchdog("s1", "/repo/app", 180_000, 6, same_sig, same_sig, state=state, now_ts=1060.0)
    assert r2["triggered"] is False

    # High uncached + active Git progress -> no alert
    r3 = evaluate_session_watchdog("s2", "/repo/app", 200_000, 15, same_sig, moved_sig, state=state, now_ts=1000.0)
    assert r3["triggered"] is False

    # Non-Git fallback threshold
    ng = {"is_git": False, "head": None, "diff_hash": None}
    assert evaluate_session_watchdog("s3", "/tmp/scratch", 180_000, 5, ng, ng, state=state, now_ts=1000.0)["triggered"] is False
    assert evaluate_session_watchdog("s3", "/tmp/scratch", 260_000, 5, ng, ng, state=state, now_ts=1000.0)["triggered"] is True

    # 3x compaction-fatigue nudge
    cf = evaluate_session_watchdog("s4", "/repo/app", 10_000, 2, same_sig, moved_sig, compaction_count=3, state=state, now_ts=1000.0)
    assert cf["triggered"] is True and cf["alerts"][0]["kind"] == "compaction_fatigue"
    assert "3×" in cf["alerts"][0]["message"]


def test_otel_setup_checklist_target_and_dry_run():
    from tokencraft.setup_env import apply_setup, inspect_setup_targets
    inspected = inspect_setup_targets()
    by_id = {t["id"]: t for t in inspected["targets"]}
    assert "otel_receiver" in by_id
    item = by_id["otel_receiver"]
    assert item["title"] == "Live Usage Tracking (OpenTelemetry)"
    assert item["recommended"] is True
    assert item["can_auto_deploy"] is True
    assert item["manual_hint"] is None

    res = apply_setup(["otel_receiver"], dry_run=True)
    assert res["dry_run"] is True
    assert res["applied"][0]["target"] == "otel_receiver"
    assert "Would enable" in res["applied"][0]["detail"]
