import json
from unittest.mock import MagicMock, patch

from tokencraft.routing_profiles import (
    ROUTING_END_MARKER,
    ROUTING_START_MARKER,
    get_active_routing_profile,
    get_model_recommendations,
    recommend_routing_profile,
    upsert_routing_section,
)
from tokencraft.setup_env import set_routing_profile


def test_recommend_routing_profile_tiers():
    r16 = recommend_routing_profile(ram_gb=16, model_name="gemma4:9b", num_ctx=16384)
    assert r16["profile"] == "conservative"
    assert r16["max_files"] == 2

    r24 = recommend_routing_profile(ram_gb=24, model_name="gemma4-26b-24k:latest", num_ctx=24576)
    assert r24["profile"] == "balanced"
    assert r24["max_files"] == 3

    r36_coder = recommend_routing_profile(ram_gb=36, model_name="qwen2.5-coder:32b", num_ctx=32768)
    assert r36_coder["profile"] == "aggressive"
    assert r36_coder["max_files"] == 6
    assert r36_coder["is_coder"] is True

    r64_70b = recommend_routing_profile(ram_gb=64, model_name="llama3.3:70b", num_ctx=32768)
    assert r64_70b["profile"] == "aggressive"


def test_recommend_routing_profile_downgrades_on_thrashing():
    r = recommend_routing_profile(
        ram_gb=64,
        model_name="qwen2.5-coder:32b",
        num_ctx=32768,
        memory_thrashing=True,
    )
    assert r["profile"] == "balanced"
    assert "thrashing" in r["reason"]

    r_gpu = recommend_routing_profile(
        ram_gb=36,
        model_name="gemma4-26b-24k:latest",
        num_ctx=24576,
        gpu_offload_pct=72.0,
    )
    assert r_gpu["profile"] == "conservative"
    assert "GPU offload" in r_gpu["reason"]


def test_upsert_routing_section_preserves_user_rules():
    original = "# Global Rules\n\nKeep this top rule.\n\n## Custom Footer\n\nKeep this bottom rule.\n"
    added = upsert_routing_section(original, "conservative")
    assert "Keep this top rule." in added
    assert "Keep this bottom rule." in added
    assert ROUTING_START_MARKER in added
    assert ROUTING_END_MARKER in added
    assert "<=2 files" in added

    switched = upsert_routing_section(added, "aggressive")
    assert "Keep this top rule." in switched
    assert "Keep this bottom rule." in switched
    assert switched.count(ROUTING_START_MARKER) == 1
    assert switched.count(ROUTING_END_MARKER) == 1
    assert "<=6 files" in switched
    assert "<=2 files" not in switched


def test_get_model_recommendations_llmfit_and_fallback():
    mock_proc = MagicMock(
        returncode=0,
        stdout=json.dumps({"models": [{"name": "qwen3-coder:30b", "context": 32768}]}),
    )
    with patch("tokencraft.routing_profiles.detect_llmfit", return_value={"installed": True, "path": "/opt/homebrew/bin/llmfit"}), \
         patch("tokencraft.routing_profiles.subprocess.run", return_value=mock_proc):
        res = get_model_recommendations(ram_gb=36)
        assert res["source"] == "llmfit"
        assert res["models"][0]["name"] == "qwen3-coder:30b"

    with patch("tokencraft.routing_profiles.detect_llmfit", return_value={"installed": False, "path": None}), \
         patch("tokencraft.routing_profiles.CATALOG_CACHE_PATH", "/nonexistent/cache.json"):
        fallback = get_model_recommendations(ram_gb=24, allow_remote=False)
        assert fallback["source"] == "catalog"
        assert len(fallback["models"]) >= 1


def test_set_routing_profile_persists_and_updates_gemini_md(tmp_path):
    cfg_path = tmp_path / "config.json"
    gemini_path = tmp_path / "GEMINI.md"
    gemini_path.write_text("# My Global Rules\n\nAlways be concise.\n", encoding="utf-8")

    res = set_routing_profile("aggressive", config_path=str(cfg_path), global_gemini_path=str(gemini_path))
    assert res["ok"] is True
    assert res["profile"] == "aggressive"
    assert res["max_files"] == 6
    assert str(gemini_path) in res["updated_files"]

    assert get_active_routing_profile(config_path=str(cfg_path)) == "aggressive"
    updated = gemini_path.read_text(encoding="utf-8")
    assert "Always be concise." in updated
    assert "<=6 files" in updated
    assert ROUTING_START_MARKER in updated


def test_check_search_tools_reports_exact_missing():
    from tokencraft.doctor import check_search_tools

    def fake_which(name):
        return f"/opt/homebrew/bin/{name}" if name in ("rg", "fd") else None

    with patch("tokencraft.doctor.shutil.which", side_effect=fake_which), \
         patch("tokencraft.doctor.os.path.exists", return_value=False):
        res = check_search_tools()
        assert res["ast_grep"] is False
        assert res["ripgrep"] is True
        assert res["fd"] is True
        assert res["all_installed"] is False
        assert res["missing"] == ["ast-grep"]


def test_inspect_setup_targets_includes_new_local_tools():
    from tokencraft.setup_env import inspect_setup_targets

    with patch("tokencraft.setup_env.detect_llmfit", return_value={"installed": False, "path": None}), \
         patch("tokencraft.setup_env.check_search_tools", return_value={"ast_grep": False, "ripgrep": True, "fd": True, "all_installed": False, "missing": ["ast-grep"]}), \
         patch("tokencraft.setup_env.check_mlx_lm", return_value={"installed": False, "path": None}):
        report = inspect_setup_targets()
        by_id = {t["id"]: t for t in report["targets"]}
        assert by_id["llmfit"]["manual_hint"] == "brew install llmfit"
        assert by_id["search_tools"]["manual_hint"] == "brew install ast-grep"
        assert by_id["mlx_lm"]["manual_hint"] in ("uv tool install mlx-lm", "pipx install mlx-lm")


def test_load_ide_registry_schema():
    from tokencraft.ide_registry import load_ide_registry

    with patch("tokencraft.ide_registry.IDE_REGISTRY_CACHE_PATH", "/nonexistent/ide_cache.json"):
        reg = load_ide_registry(allow_remote=False)
    editors = reg.get("editors") or []
    assert len(editors) == 12
    ids = {e["id"] for e in editors}
    assert {"xcode", "codex", "vscode_mcp", "claude_desktop", "gemini_cli"}.issubset(ids)
    required = {"id", "name", "detect_paths", "mcp_config_path", "mcp_key", "repo_rules_file", "repo_ignore_file"}
    for entry in editors:
        assert required.issubset(entry.keys())


def test_init_project_appends_agents_md_idempotently(tmp_path):
    from tokencraft.init_project import init_project

    agents = tmp_path / "AGENTS.md"
    agents.write_text("# Team Agent Rules\n\nPreserve this rule.\n", encoding="utf-8")

    first = init_project(str(tmp_path), skip_graphify=True)
    second = init_project(str(tmp_path), skip_graphify=True)

    assert str(agents) in first["updated"]
    assert str(agents) in second["unchanged"]
    text = agents.read_text(encoding="utf-8")
    assert "Preserve this rule." in text
    assert text.count(ROUTING_START_MARKER) == 1
    assert text.count("## Context Hygiene") == 1


def test_check_local_backends_detects_docker_model_runner():
    from tokencraft.doctor import check_local_backends

    def fake_urlopen(req, timeout=0.6):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "12434" in url:
            resp = MagicMock()
            resp.read.return_value = json.dumps({"data": [{"id": "ai/qwen2.5-coder"}]}).encode("utf-8")
            resp.__enter__.return_value = resp
            return resp
        raise OSError("connection refused")

    with patch("tokencraft.doctor.urllib.request.urlopen", side_effect=fake_urlopen):
        backends = check_local_backends()
        by_name = {b["name"]: b for b in backends}
        assert "Docker Model Runner" in by_name
        assert by_name["Docker Model Runner"]["running"] is True
        assert by_name["Docker Model Runner"]["models"] == ["ai/qwen2.5-coder"]


def test_run_benchmark_falls_back_to_docker_model_runner():
    from tokencraft.benchmark import run_benchmark

    fake_backends = [
        {"name": "Ollama", "url": "http://127.0.0.1:11434/api/tags", "running": False, "models": []},
        {"name": "LM Studio", "url": "http://127.0.0.1:1234/v1/models", "running": False, "models": []},
        {"name": "MLX / llama-server", "url": "http://127.0.0.1:8080/v1/models", "running": False, "models": []},
        {"name": "Docker Model Runner", "url": "http://127.0.0.1:12434/engines/llama.cpp/v1/models", "running": True, "models": ["ai/qwen2.5-coder"]},
    ]
    with patch("tokencraft.benchmark.check_ollama", return_value={"running": False}), \
         patch("tokencraft.benchmark.check_local_backends", return_value=fake_backends), \
         patch("tokencraft.benchmark._benchmark_openai_compat", return_value={"ok": True, "status": "Docker Model Runner Active"}) as mock_bench:
        res = run_benchmark()
        assert res["ok"] is True
        mock_bench.assert_called_once_with(
            "Docker Model Runner",
            "http://127.0.0.1:12434/engines/llama.cpp",
            ["ai/qwen2.5-coder"],
        )


def test_update_tools_dry_run_targets_installed_only():
    from tokencraft.setup_env import update_tools

    def fake_which(name):
        return f"/opt/homebrew/bin/{name}" if name in ("brew", "uv", "rtk", "graphify") else None

    with patch("tokencraft.setup_env.shutil.which", side_effect=fake_which), \
         patch("tokencraft.setup_env.check_search_tools", return_value={"ast_grep": False, "ripgrep": True, "fd": False}), \
         patch("tokencraft.setup_env.detect_llmfit", return_value={"installed": False, "path": None}), \
         patch("tokencraft.setup_env.check_mlx_lm", return_value={"installed": False, "path": None}), \
         patch("tokencraft.routing_profiles.get_model_recommendations", return_value={}), \
         patch("tokencraft.ide_registry.load_ide_registry", return_value={}):
        plan = update_tools(dry_run=True)
        assert plan["ok"] is True
        assert plan["dry_run"] is True
        assert "brew upgrade rtk ripgrep" in plan["commands"]
        assert "uv tool upgrade graphifyy" in plan["commands"]
        assert "llmfit" not in plan["shell_command"]
        assert "mlx-lm" not in plan["shell_command"]

