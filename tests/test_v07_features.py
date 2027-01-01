"""Unit tests for TokenWhack v0.7.0 features."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from tokenwhack.audit import evaluate_compact_breakeven, get_rtk_telemetry
from tokenwhack.doctor import (
    check_competing_proxies,
    check_startup_context_tax,
    check_swarm_concurrency,
    estimate_chip_bandwidth_gbs,
)
from tokenwhack.routing_profiles import (
    estimate_model_tok_per_sec,
    get_cloud_overflow,
    recommended_ollama_concurrency,
    render_routing_section,
    set_cloud_overflow,
)
from tokenwhack.setup_env import apply_mcp_profile
from tokenwhack.workspace_profile import apply_workspace_profile, export_workspace_profile


def test_ollama_concurrency_tiers_and_cloud_overflow_default_off(tmp_path):
    assert recommended_ollama_concurrency(16.0) == {"num_parallel": 1, "max_queue": 4}
    assert recommended_ollama_concurrency(24.0) == {"num_parallel": 1, "max_queue": 4}
    assert recommended_ollama_concurrency(36.0) == {"num_parallel": 2, "max_queue": 6}
    assert recommended_ollama_concurrency(48.0) == {"num_parallel": 2, "max_queue": 6}
    assert recommended_ollama_concurrency(64.0) == {"num_parallel": 4, "max_queue": 8}

    cfg = str(tmp_path / "config.json")
    assert get_cloud_overflow(config_path=cfg) is False
    set_cloud_overflow(True, config_path=cfg)
    assert get_cloud_overflow(config_path=cfg) is True

    sc = check_swarm_concurrency(ram_gb=24.0, ollama_env={"OLLAMA_NUM_PARALLEL": "1"}, active_agents_override=3)
    assert sc["queued_agents"] == 2
    assert sc["congested"] is True
    assert "oMLX" in sc["batching_recommendation"]

    sec = render_routing_section("balanced", ram_gb=24.0)
    assert "<=1" in sec
    assert "2-attempt circuit breaker" in sec


def test_claude_tool_search_deferral_vs_always_load_and_eager(tmp_path):
    # 1. Default Claude Code (ENABLE_TOOL_SEARCH unset) defers github MCP
    (tmp_path / ".claude.json").write_text(
        json.dumps({"mcpServers": {"github": {"command": "npx", "args": ["-y", "server-github"]}}}),
        encoding="utf-8",
    )
    tax_def = check_startup_context_tax(home_dir=str(tmp_path), env={})
    assert tax_def["claude_tool_search_deferred"] is True
    assert tax_def["servers"][0]["loading_mode"] == "deferred"
    assert tax_def["servers"][0]["heavy"] is False
    assert tax_def["servers"][0]["estimated_tokens"] == 80

    # 2. alwaysLoad: true overrides deferral
    (tmp_path / ".claude.json").write_text(
        json.dumps({"mcpServers": {"github": {"command": "npx", "alwaysLoad": True}}}),
        encoding="utf-8",
    )
    tax_always = check_startup_context_tax(home_dir=str(tmp_path), env={})
    assert tax_always["servers"][0]["loading_mode"] == "eager_always_load"
    assert tax_always["servers"][0]["heavy"] is True
    assert tax_always["servers"][0]["estimated_tokens"] >= 4200

    # 3. ENABLE_TOOL_SEARCH=false disables deferral
    (tmp_path / ".claude.json").write_text(
        json.dumps({"mcpServers": {"github": {"command": "npx"}}}),
        encoding="utf-8",
    )
    tax_off = check_startup_context_tax(home_dir=str(tmp_path), env={"ENABLE_TOOL_SEARCH": "false"})
    assert tax_off["claude_tool_search_deferred"] is False
    assert tax_off["servers"][0]["heavy"] is True


def test_apply_mcp_profile_minimal_and_browser_dry_run(tmp_path):
    cursor_dir = tmp_path / ".cursor"
    cursor_dir.mkdir()
    mcp_path = cursor_dir / "mcp.json"
    mcp_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "tokenwhack": {"command": "python3"},
                    "github": {"command": "npx"},
                    "playwright": {"command": "npx"},
                }
            }
        ),
        encoding="utf-8",
    )

    dry = apply_mcp_profile("minimal", editor="cursor", home_dir=str(tmp_path), dry_run=True)
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert "cursor:tokenwhack" in dry["enabled"]
    assert "cursor:github" in dry["disabled"]
    # File unchanged in dry-run
    assert "disabled" not in json.loads(mcp_path.read_text(encoding="utf-8"))["mcpServers"]["github"]

    applied = apply_mcp_profile("browser", editor="cursor", home_dir=str(tmp_path), dry_run=False)
    assert applied["ok"] is True
    data = json.loads(mcp_path.read_text(encoding="utf-8"))["mcpServers"]
    assert data["playwright"]["disabled"] is False
    assert data["github"]["disabled"] is True


def test_bandwidth_tok_per_sec_and_compact_breakeven():
    assert estimate_chip_bandwidth_gbs("Apple M4 Pro") == 273.0
    assert estimate_chip_bandwidth_gbs("Apple M5") == 153.0
    moe_tps = estimate_model_tok_per_sec(153.0, 2.2)
    dense_tps = estimate_model_tok_per_sec(153.0, 20.0)
    assert moe_tps and dense_tps
    moe_low = int(moe_tps.split("–")[0].lstrip("~"))
    dense_low = int(dense_tps.split("–")[0].lstrip("~"))
    assert moe_low > dense_low * 5

    be = evaluate_compact_breakeven(latest_ctx=120_000, cache_hit_rate=70.0, turns=25)
    assert be["recommend"] is True
    assert be["cache_miss_multiplier"] == 8
    assert be["projected_net_savings"] > 0

    be_small = evaluate_compact_breakeven(latest_ctx=25_000, cache_hit_rate=96.0, turns=20)
    assert be_small["recommend"] is False


def test_rtk_proxy_detection_and_gain_env(tmp_path):
    def fake_run(cmd, **kwargs):
        if "llm-proxy" in cmd:
            assert kwargs.get("env", {}).get("RTK_PRO_HINT") == "0"
            return MagicMock(returncode=0, stdout="rtk llm-proxy: running on :9090\n", stderr="")
        return MagicMock(returncode=1, stdout="", stderr="")

    with patch("tokenwhack.doctor.shutil.which", return_value="/opt/homebrew/bin/rtk"), \
         patch("tokenwhack.doctor.subprocess.run", side_effect=fake_run):
        res = check_competing_proxies(home_dir=str(tmp_path), env={})
    assert res["rtk_proxy_active"] is True
    assert "rtk_proxy" in res["detected"]

    fake_json = json.dumps(
        {"summary": {"total_commands": 10, "total_input": 5000, "total_output": 1000, "total_saved": 4000, "avg_savings_pct": 80.0, "proxy_local_tokens": 500}}
    )
    with patch("tokenwhack.audit.shutil.which", return_value="/opt/homebrew/bin/rtk"), \
         patch("tokenwhack.audit.subprocess.check_output", return_value=fake_json) as mock_out:
        rtk = get_rtk_telemetry(since_utc=None)
    assert rtk["total_saved"] == 4000
    assert rtk["proxy_local_tokens"] == 500
    called_args = mock_out.call_args[0][0]
    assert "--all" in called_args and "--format" in called_args and "json" in called_args
    assert mock_out.call_args[1]["env"]["RTK_PRO_HINT"] == "0"


def test_tokenwhack_json_export_apply_dry_run_and_validation(tmp_path):
    exp = export_workspace_profile(str(tmp_path), ram_gb=24.0)
    assert exp["ok"] is True
    profile_file = tmp_path / "tokenwhack.json"
    assert profile_file.exists()
    content = json.loads(profile_file.read_text(encoding="utf-8"))
    assert content["swarm_max_local_agents"] == 1
    assert "rtk_hooks" in content

    applied = apply_workspace_profile(str(tmp_path), dry_run=True)
    assert applied["ok"] is True
    assert applied["dry_run"] is True

    # Reject secret keys and absolute paths
    bad_file = tmp_path / "bad.json"
    bad_file.write_text(
        json.dumps({"api_key": "sk-12345678901234567890", "repo_path": "/Users/alice/code"}),
        encoding="utf-8",
    )
    rejected = apply_workspace_profile(str(tmp_path), profile_path=str(bad_file), dry_run=True)
    assert rejected["ok"] is False
    assert len(rejected["validation_errors"]) >= 2
