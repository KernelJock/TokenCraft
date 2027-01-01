"""Unit tests for TokenWhack v0.8.1 (local OTLP receiver, dedup, auto-wiring, watchdog)."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest

from tokenwhack.db import TelemetryDB
from tokenwhack.otel_receiver import (
    OTEL_HOST,
    disable_otel,
    enable_otel,
    normalize_otlp_logs,
    normalize_otlp_metrics,
    normalize_otlp_traces,
    select_otel_port,
    start_otel_server,
)
from tokenwhack.watchdog import evaluate_session_watchdog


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

    with patch("tokenwhack.otel_receiver._is_port_busy", side_effect=fake_busy):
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
    from tokenwhack.setup_env import apply_setup, inspect_setup_targets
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


def test_openinference_and_openllmetry_traces_and_privacy_hard_stop(tmp_path):
    traces_payload = {
        "resourceSpans": [{
            "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "crewai"}}]},
            "scopeSpans": [{
                "spans": [
                    {
                        "traceId": "oi-trace-1",
                        "parentSpanId": "",
                        "name": "CrewAgent",
                        "attributes": [
                            {"key": "openinference.span.kind", "value": {"stringValue": "AGENT"}},
                            {"key": "session.id", "value": {"stringValue": "crew-sess-1"}},
                            {"key": "llm.model_name", "value": {"stringValue": "gpt-4.1"}},
                            {"key": "llm.provider", "value": {"stringValue": "openai"}},
                            {"key": "llm.token_count.prompt", "value": {"intValue": 1200}},
                            {"key": "llm.token_count.prompt_details.cache_write", "value": {"intValue": 100}},
                            {"key": "llm.token_count.prompt_details.cache_read", "value": {"intValue": 800}},
                            {"key": "llm.token_count.completion", "value": {"intValue": 300}},
                            {"key": "input.value", "value": {"stringValue": "SECRET_INPUT_VALUE"}},
                            {"key": "output.value", "value": {"stringValue": "SECRET_OUTPUT_VALUE"}},
                            {"key": "llm.input_messages.0.message.content", "value": {"stringValue": "SECRET_MSG_CONTENT"}},
                            {"key": "llm.output_messages.0.message.content", "value": {"stringValue": "SECRET_OUT_MSG"}},
                        ],
                    },
                    {
                        "traceId": "oi-trace-1",
                        "parentSpanId": "span-root-1",
                        "name": "SearchTool",
                        "attributes": [
                            {"key": "openinference.span.kind", "value": {"stringValue": "TOOL"}},
                            {"key": "tool.name", "value": {"stringValue": "web_search"}},
                            {"key": "llm.model_name", "value": {"stringValue": "gpt-4.1-mini"}},
                            {"key": "llm.system", "value": {"stringValue": "openai"}},
                            {"key": "llm.usage.prompt_tokens", "value": {"intValue": 400}},
                            {"key": "llm.usage.completion_tokens", "value": {"intValue": 50}},
                        ],
                    },
                ]
            }],
        }]
    }
    events = normalize_otlp_traces(traces_payload)
    assert len(events) == 2

    root_ev = events[0]
    assert root_ev["source"] == "crewai"
    assert root_ev["model_name"] == "gpt-4.1"
    assert root_ev["session_id"] == "crew-sess-1"
    assert root_ev["agent_role"] == "orchestrator"
    assert root_ev["prompt_tokens"] == 1300  # 1200 + 100 cache_write
    assert root_ev["cache_read_tokens"] == 800
    assert root_ev["completion_tokens"] == 300
    assert root_ev["metadata"]["provider"] == "openai"
    assert root_ev["metadata"]["span_kind"] == "AGENT"
    for forbidden in ("input.value", "output.value", "llm.input_messages.0.message.content", "llm.output_messages.0.message.content"):
        assert forbidden not in root_ev["metadata"]

    sub_ev = events[1]
    assert sub_ev["source"] == "crewai"
    assert sub_ev["agent_role"] == "subagent"
    assert sub_ev["prompt_tokens"] == 400
    assert sub_ev["completion_tokens"] == 50
    assert sub_ev["metadata"]["tool_name"] == "web_search"
    assert sub_ev["metadata"]["span_kind"] == "TOOL"
    assert sub_ev["metadata"]["provider"] == "openai"

    # Verify DB persistence never stores OpenInference prompt/message fields
    db = TelemetryDB(db_path=str(tmp_path / "telemetry.db"))
    db.log_event(
        source=root_ev["source"],
        event_type="token_usage",
        model_name=root_ev["model_name"],
        session_id=root_ev["session_id"],
        prompt_tokens=root_ev["prompt_tokens"],
        completion_tokens=root_ev["completion_tokens"],
        cache_read_tokens=root_ev["cache_read_tokens"],
        metadata={
            **root_ev["metadata"],
            "input.value": "SECRET_INPUT_VALUE",
            "output.value": "SECRET_OUTPUT_VALUE",
            "llm.input_messages.0.message.content": "SECRET_MSG_CONTENT",
        },
        ingest_source="otel",
        trace_id=root_ev["trace_id"],
        parent_span_id=root_ev["parent_span_id"],
        agent_role=root_ev["agent_role"],
    )
    row = dict(db.get_latest_metrics(1)[0])
    meta_raw = row["metadata"] or ""
    assert "SECRET_" not in meta_raw
    assert "input.value" not in meta_raw
    assert "output.value" not in meta_raw
    assert "llm.input_messages" not in meta_raw
    assert db.active_otel_clients(within_minutes=10) == ["crewai"]


def test_otel_env_snippet_default_and_fallback_ports(tmp_path):
    from tokenwhack.otel_receiver import get_otel_env_snippet
    import subprocess
    import sys

    st_path = tmp_path / "otel_state.json"
    cfg_path = tmp_path / "config.json"

    # Default port 4318 when no state/config exists
    default_env = get_otel_env_snippet(state_path=str(st_path), config_path=str(cfg_path))
    assert default_env["port"] == 4318
    assert 'export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4318"' in default_env["snippet"]
    assert 'export OTEL_EXPORTER_OTLP_PROTOCOL="http/json"' in default_env["snippet"]
    assert 'export OTEL_LOG_USER_PROMPTS="0"' in default_env["snippet"]

    # Fallback port 14318 from state_path
    st_path.write_text(json.dumps({"host": "127.0.0.1", "port": 14318, "fallback_used": True}), encoding="utf-8")
    fallback_env = get_otel_env_snippet(state_path=str(st_path), config_path=str(cfg_path))
    assert fallback_env["port"] == 14318
    assert 'export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:14318"' in fallback_env["snippet"]

    # CLI `tokenwhack otel env --port 14318`
    cli_out = subprocess.check_output(
        [sys.executable, "bin/tokenwhack", "otel", "env", "--port", "14318"],
        text=True,
    )
    assert 'export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:14318"' in cli_out
    assert 'export OTEL_EXPORTER_OTLP_PROTOCOL="http/json"' in cli_out
    assert 'export OTEL_LOG_USER_PROMPTS="0"' in cli_out
