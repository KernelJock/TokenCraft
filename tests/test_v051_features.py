"""Unit tests for TokenWhack v0.5.1 features (LM Studio/oMLX preempt, port guard, weighted MCP & cache linter)."""

import json
import os
from unittest.mock import MagicMock, patch

from tokenwhack.benchmark import (
    build_mlx_serve_command,
    control_mlx_service,
    pick_free_port,
    preempt_competing_runtimes,
)
from tokenwhack.doctor import check_startup_context_tax
from tokenwhack.setup_env import apply_setup


def test_pick_free_port_handles_collision():
    def fake_conn(addr, timeout=0.15):
        host, port = addr
        if port == 8080:
            cm = MagicMock()
            cm.__enter__.return_value = cm
            cm.__exit__.return_value = False
            return cm
        raise OSError("refused")

    with patch("tokenwhack.benchmark.socket.create_connection", side_effect=fake_conn):
        res = pick_free_port(8080)
    assert res["port"] == 8081
    assert res["collision"] is True
    assert "8080" in res["note"] and "8081" in res["note"]


def test_preempt_unloads_lmstudio_and_stops_omlx():
    fake_ollama = {"running": False, "active_model": None, "models": []}
    fake_pgrep_mlx = MagicMock(returncode=1, stdout="")
    fake_pgrep_omlx = MagicMock(returncode=0, stdout="999\n")

    def fake_run(cmd, **kwargs):
        if cmd[0] == "/usr/local/bin/lms":
            return MagicMock(returncode=0, stdout="ok")
        if cmd[:2] == ["pgrep", "-f"] and cmd[2] == "mlx_lm.server":
            return fake_pgrep_mlx
        if cmd[:2] == ["pgrep", "-f"] and cmd[2] == "omlx":
            return fake_pgrep_omlx
        return MagicMock(returncode=0, stdout="")

    with patch("tokenwhack.benchmark.check_ollama", return_value=fake_ollama), \
         patch("tokenwhack.benchmark._find_lms_cli", return_value="/usr/local/bin/lms"), \
         patch("tokenwhack.benchmark._is_lmstudio_reachable", return_value=True), \
         patch("tokenwhack.benchmark.subprocess.run", side_effect=fake_run):
        res = preempt_competing_runtimes(target="all", dry_run=False)

    assert res["ok"] is True
    assert res["unloaded_lmstudio"] is True
    assert res["stopped_omlx"] is True
    assert "LM Studio" in res["message"]
    assert "oMLX" in res["message"]


def test_build_mlx_serve_omlx_and_prompt_cache_bytes():
    mlx_cmd = build_mlx_serve_command(ram_gb=36.0, profile="mlx_lm", check_port=False)
    assert mlx_cmd["profile"] == "mlx_lm"
    assert "--prompt-cache-bytes" in mlx_cmd["argv"]
    # 36 * 0.78 - 9.0 = 19.08 GB free -> 28% = 5.3 GB
    assert mlx_cmd["prompt_cache_gb"] == 5.3
    assert mlx_cmd["prompt_cache_bytes"] == int(5.3 * (1024 ** 3))
    assert "disabling request batching" in mlx_cmd["cache_note"]
    assert "--profile omlx" in mlx_cmd["cache_note"]

    omlx_cmd = build_mlx_serve_command(ram_gb=36.0, profile="omlx", port=8080, check_port=False)
    assert omlx_cmd["profile"] == "omlx"
    assert omlx_cmd["argv"][:2] == ["omlx", "serve"]
    assert "--max-kv-size" in omlx_cmd["argv"]
    assert "oMLX handles dynamic prompt caching" in omlx_cmd["cache_note"]


def test_models_catalog_24gb_prefers_qwen3_moe():
    catalog_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "tokenwhack", "models_catalog.json")
    with open(catalog_path, "r", encoding="utf-8") as f:
        catalog = json.load(f)
    tier_24 = next(t for t in catalog["tiers"] if t["min_ram_gb"] == 24)
    names = [m["name"] for m in tier_24["models"]]
    assert "qwen3-coder:30b" in names
    assert names.index("qwen3-coder:30b") < names.index("qwen2.5-coder:32b")


def test_control_mlx_service_status_and_stop_missing_plist(tmp_path):
    plist_file = tmp_path / "com.tokenwhack.mlx.plist"
    with patch("tokenwhack.benchmark.subprocess.run", return_value=MagicMock(returncode=1)):
        st = control_mlx_service("status", plist_path=str(plist_file))
    assert st["ok"] is True
    assert st["running"] is False

    sp = control_mlx_service("stop", plist_path=str(plist_file))
    assert sp["ok"] is True
    assert sp["running"] is False


def test_weighted_mcp_sizing_and_cache_breakers(tmp_path):
    cursor_dir = tmp_path / ".cursor"
    cursor_dir.mkdir()
    (cursor_dir / "mcp.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "tokenwhack": {"command": "python3", "args": ["mcp.py"]},
                    "github": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"]},
                    "playwright": {"command": "npx", "args": ["-y", "@playwright/mcp"]},
                }
            }
        ),
        encoding="utf-8",
    )
    gem_dir = tmp_path / ".gemini"
    gem_dir.mkdir()
    (gem_dir / "GEMINI.md").write_text("Today is {{date}}.\n", encoding="utf-8")

    tax = check_startup_context_tax(home_dir=str(tmp_path))
    assert tax["status"] == "heavy"
    assert tax["servers"][0]["name"] == "github"
    assert tax["servers"][0]["heavy"] is True
    assert tax["servers"][-1]["name"] == "tokenwhack"
    assert tax["servers"][-1]["heavy"] is False
    kinds = {b["kind"] for b in tax["cache_breakers"]}
    assert "heavy_mcp" in kinds
    assert "volatile_rule" in kinds
    assert "extra tokens" in tax["plain_summary"]


def test_local_embeddings_wires_opencode_when_present(tmp_path):
    oc_dir = tmp_path / ".config" / "opencode"
    oc_dir.mkdir(parents=True)
    oc_path = oc_dir / "opencode.json"
    oc_path.write_text(json.dumps({"provider": {"ollama": {"models": {}}}}), encoding="utf-8")

    real_expanduser = os.path.expanduser

    def fake_expand(p):
        if p.startswith("~/"):
            return str(tmp_path / p[2:])
        return real_expanduser(p)

    with patch("tokenwhack.setup_env.os.path.expanduser", side_effect=fake_expand), \
         patch("tokenwhack.setup_env.shutil.which", return_value="/opt/homebrew/bin/ollama"), \
         patch("tokenwhack.setup_env.check_ollama", return_value={"running": True, "models": [{"name": "nomic-embed-text:latest"}]}), \
         patch("tokenwhack.setup_env.subprocess.run", return_value=MagicMock(returncode=0)):
        res = apply_setup(["local_embeddings"], dry_run=False)

    assert any("wired OpenCode" in item["detail"] for item in res["applied"])
    saved = json.loads(oc_path.read_text(encoding="utf-8"))
    assert "nomic-embed-text" in saved["provider"]["ollama"]["models"]
