"""Unit tests for TokenWhack v0.5.0 features (no HTTP proxy)."""

import json
import os
import plistlib
from unittest.mock import MagicMock, patch

from tokenwhack.benchmark import (
    build_mlx_serve_command,
    preempt_competing_runtimes,
    write_mlx_launchd_plist,
)
from tokenwhack.doctor import check_startup_context_tax
from tokenwhack.routing_profiles import get_auto_preempt, set_auto_preempt
from tokenwhack.setup_env import apply_setup, inspect_setup_targets, toggle_mcp_server


def test_auto_preempt_config_roundtrip(tmp_path):
    cfg_path = str(tmp_path / "config.json")
    assert get_auto_preempt(config_path=cfg_path) is True
    res = set_auto_preempt(False, config_path=cfg_path)
    assert res["ok"] is True
    assert res["auto_preempt"] is False
    assert get_auto_preempt(config_path=cfg_path) is False
    set_auto_preempt(True, config_path=cfg_path)
    assert get_auto_preempt(config_path=cfg_path) is True


def test_preempt_competing_runtimes_dry_run():
    fake_ollama = {"running": True, "active_model": "gemma4-26b-24k:latest", "models": []}
    with patch("tokenwhack.benchmark.check_ollama", return_value=fake_ollama):
        res = preempt_competing_runtimes(target="mlx", dry_run=True)
    assert res["ok"] is True
    assert res["dry_run"] is True
    assert res["unloaded_ollama"] == ["gemma4-26b-24k:latest"]
    assert "Would unload Ollama" in res["message"]


def test_preempt_competing_runtimes_unloads_ollama_and_stops_mlx():
    fake_ollama = {"running": True, "active_model": "qwen2.5-coder:14b", "models": []}
    fake_resp = MagicMock()
    fake_resp.read.return_value = b"{}"
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.__exit__.return_value = False

    fake_pgrep = MagicMock(returncode=0, stdout="12345\n")

    with patch("tokenwhack.benchmark.check_ollama", return_value=fake_ollama), \
         patch("tokenwhack.benchmark._find_lms_cli", return_value=None), \
         patch("tokenwhack.benchmark.urllib.request.urlopen", return_value=fake_resp) as mock_open, \
         patch("tokenwhack.benchmark.subprocess.run", side_effect=[fake_pgrep, MagicMock(returncode=0), MagicMock(returncode=1, stdout="")]) as mock_run:
        res = preempt_competing_runtimes(target="all", dry_run=False)

    assert res["ok"] is True
    assert res["unloaded_ollama"] == ["qwen2.5-coder:14b"]
    assert res["stopped_mlx"] is True
    req_sent = mock_open.call_args[0][0]
    body = json.loads(req_sent.data.decode("utf-8"))
    assert body["keep_alive"] == 0
    assert body["model"] == "qwen2.5-coder:14b"
    assert mock_run.call_args_list[1][0][0][:2] == ["pkill", "-TERM"]


def test_build_mlx_serve_command_tiers():
    c16 = build_mlx_serve_command(ram_gb=16.0)
    assert "7B" in c16["model"]
    assert "--max-kv-size" in c16["argv"]
    assert "--kv-bits" in c16["argv"]
    assert c16["kv_bits"] == 8

    c24 = build_mlx_serve_command(ram_gb=24.0, num_ctx=24576, kv_bits=4)
    assert "14B" in c24["model"]
    assert c24["max_kv_size"] == 24576
    assert c24["kv_bits"] == 4

    c64 = build_mlx_serve_command(ram_gb=64.0, num_ctx=32768)
    assert "32B" in c64["model"]
    assert c64["max_kv_size"] == 32768


def test_write_mlx_launchd_plist(tmp_path):
    plist_file = tmp_path / "com.tokenwhack.mlx.plist"
    res = write_mlx_launchd_plist(
        model="mlx-community/Qwen2.5-Coder-14B-Instruct-4bit",
        num_ctx=24576,
        kv_bits=8,
        port=8080,
        plist_path=str(plist_file),
    )
    assert res["ok"] is True
    assert plist_file.exists()
    with open(plist_file, "rb") as f:
        data = plistlib.load(f)
    assert data["Label"] == "com.tokenwhack.mlx"
    assert "--max-kv-size" in data["ProgramArguments"]
    assert "24576" in data["ProgramArguments"]
    assert data["RunAtLoad"] is False


def test_local_embeddings_target_and_dry_run():
    inspected = inspect_setup_targets()
    ids = [t["id"] for t in inspected["targets"]]
    assert "local_embeddings" in ids

    with patch("tokenwhack.setup_env.shutil.which", return_value="/opt/homebrew/bin/ollama"):
        res = apply_setup(["local_embeddings"], dry_run=True)
    assert res["dry_run"] is True
    assert any(item["target"] == "local_embeddings" for item in res["applied"])


def test_startup_context_tax_servers_and_toggle_mcp(tmp_path):
    cursor_dir = tmp_path / ".cursor"
    cursor_dir.mkdir()
    mcp_path = cursor_dir / "mcp.json"
    mcp_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "heavy-docs": {"command": "npx", "args": ["-y", "heavy-docs"]},
                    "quiet-tool": {"command": "npx", "args": ["-y", "quiet-tool"], "disabled": True},
                }
            }
        ),
        encoding="utf-8",
    )

    tax = check_startup_context_tax(home_dir=str(tmp_path))
    assert tax["mcp_server_count"] == 1
    assert len(tax["servers"]) == 2
    assert tax["servers"][0]["name"] == "heavy-docs"
    assert tax["servers"][0]["editor"] == "cursor"
    assert tax["servers"][0]["disabled"] is False
    assert tax["servers"][1]["name"] == "quiet-tool"
    assert tax["servers"][1]["disabled"] is True

    # Toggle heavy-docs off non-destructively (creates .bak)
    res_off = toggle_mcp_server("cursor", "heavy-docs", disabled=True, home_dir=str(tmp_path))
    assert res_off["ok"] is True
    assert os.path.exists(f"{mcp_path}.bak")
    updated = json.loads(mcp_path.read_text(encoding="utf-8"))
    assert updated["mcpServers"]["heavy-docs"]["disabled"] is True
    assert updated["mcpServers"]["heavy-docs"]["command"] == "npx"

    tax_after = check_startup_context_tax(home_dir=str(tmp_path))
    assert tax_after["mcp_server_count"] == 0

    # Re-enable
    res_on = toggle_mcp_server("cursor", "heavy-docs", disabled=False, home_dir=str(tmp_path))
    assert res_on["ok"] is True
    re_enabled = json.loads(mcp_path.read_text(encoding="utf-8"))
    assert re_enabled["mcpServers"]["heavy-docs"]["disabled"] is False
