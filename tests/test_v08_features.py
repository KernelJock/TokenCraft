"""Unit tests for TokenCraft v0.8.0 features."""
from __future__ import annotations

import json
import plistlib
from unittest.mock import MagicMock, patch

from tokencraft.audit import CACHE_WRITE_MULTIPLIER, evaluate_compact_breakeven
from tokencraft.benchmark import (
    build_mlx_serve_command,
    preempt_competing_runtimes,
    recommended_disk_cache_gb,
    run_benchmark,
    write_mlx_launchd_plist,
)
from tokencraft.doctor import (
    check_battery_guard,
    check_editor_config_drift,
    check_startup_context_tax,
    parse_pmset_battery,
    run_doctor,
)
from tokencraft.kv_cache import clean_kv_caches, discover_kv_cache_dirs
from tokencraft.routing_profiles import (
    DEFAULT_SAFE_OVERFLOW_MODEL,
    get_battery_step_down,
    recommended_ollama_keep_alive,
    set_battery_step_down,
    set_cloud_overflow,
    step_down_routing_profile,
)


def test_kv_cache_discovery_dry_run_and_gguf_preservation(tmp_path):
    omlx_dir = tmp_path / ".omlx" / "cache"
    omlx_dir.mkdir(parents=True)
    (omlx_dir / "repo_a.safetensors").write_bytes(b"a" * 2048)

    mlx_dir = tmp_path / ".cache" / "mlx_lm"
    mlx_dir.mkdir(parents=True)
    (mlx_dir / "prompt.bin").write_bytes(b"b" * 1024)

    llama_dir = tmp_path / ".cache" / "llama.cpp"
    llama_dir.mkdir(parents=True)
    gguf_file = llama_dir / "model.gguf"
    gguf_file.write_bytes(b"g" * 4096)
    kv_file = llama_dir / "prompt_cache_1.kv"
    kv_file.write_bytes(b"k" * 512)

    info = discover_kv_cache_dirs(home_dir=str(tmp_path))
    assert info["has_cache"] is True
    assert info["total_bytes"] == 2048 + 1024 + 512
    assert info["file_count"] == 3

    dry = clean_kv_caches(dry_run=True, home_dir=str(tmp_path))
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert dry["freed_bytes"] == 2048 + 1024 + 512
    assert kv_file.exists()
    assert gguf_file.exists()

    real = clean_kv_caches(dry_run=False, home_dir=str(tmp_path))
    assert real["ok"] is True
    assert not kv_file.exists()
    assert not (omlx_dir / "repo_a.safetensors").exists()
    assert not (mlx_dir / "prompt.bin").exists()
    assert gguf_file.exists()


def test_disk_cache_cap_keep_alive_and_cold_reload(tmp_path):
    assert recommended_disk_cache_gb(24.0) == 4.0
    assert recommended_disk_cache_gb(36.0) == 8.0
    assert recommended_disk_cache_gb(64.0) == 16.0

    plan_default = build_mlx_serve_command(ram_gb=36.0, profile="omlx", check_port=False)
    assert "--disk-cache-max-gb" in plan_default["argv"]
    assert plan_default["disk_cache_gb"] == 8.0

    plan_custom = build_mlx_serve_command(ram_gb=24.0, profile="omlx", disk_cache_gb=6.0, check_port=False)
    assert plan_custom["disk_cache_gb"] == 6.0
    assert "6" in plan_custom["argv"]

    plist_dst = tmp_path / "com.tokencraft.mlx.plist"
    res = write_mlx_launchd_plist(
        model="mlx-community/test",
        num_ctx=16384,
        disk_cache_gb=5.0,
        plist_path=str(plist_dst),
    )
    assert res["ok"] is True
    pdata = plistlib.loads(plist_dst.read_bytes())
    assert pdata["EnvironmentVariables"]["TOKENCRAFT_DISK_CACHE_MAX_BYTES"] == str(5 * 1024 ** 3)

    assert recommended_ollama_keep_alive(16.0)["keep_alive"] == "5m"
    assert recommended_ollama_keep_alive(24.0)["keep_alive"] == "5m"
    assert recommended_ollama_keep_alive(36.0)["keep_alive"] == "15m"
    assert recommended_ollama_keep_alive(64.0)["keep_alive"] == "30m"

    with patch("tokencraft.benchmark._is_lmstudio_reachable", return_value=False), \
         patch("tokencraft.benchmark.check_ollama", return_value={"running": False}):
        pre = preempt_competing_runtimes(target="mlx", dry_run=True, ram_gb=24.0)
    assert pre["recommended_keep_alive"]["keep_alive"] == "5m"

    fake_gen = MagicMock()
    fake_gen.read.return_value = json.dumps(
        {"eval_count": 32, "eval_duration": 1_000_000_000, "load_duration": 4_250_000_000}
    ).encode("utf-8")
    fake_gen.__enter__ = lambda s: s
    fake_gen.__exit__ = lambda s, *a: False

    fake_ps = MagicMock()
    fake_ps.read.return_value = json.dumps({"models": [{"size": 1000, "size_vram": 1000}]}).encode("utf-8")
    fake_ps.__enter__ = lambda s: s
    fake_ps.__exit__ = lambda s, *a: False

    with patch("tokencraft.benchmark.check_ollama", return_value={"running": True, "models": [{"name": "test:latest"}]}), \
         patch("tokencraft.benchmark.check_agy_local", return_value={"default_model": "test:latest", "default_ctx": 16384}), \
         patch("tokencraft.benchmark.urllib.request.urlopen", side_effect=[fake_gen, fake_ps]):
        bench = run_benchmark(model="test:latest", num_ctx=16384)
    assert bench["ok"] is True
    assert bench["tok_per_sec"] == 32.0
    assert bench["cold_reload_sec"] == 4.25


def test_openrouter_tool_search_deferral_overflow_pin_and_cache_write_math(tmp_path):
    cursor_dir = tmp_path / ".cursor"
    cursor_dir.mkdir()
    (cursor_dir / "mcp.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "github": {"command": "npx", "args": ["server-github"]},
                    "stripe": {"command": "npx", "alwaysLoad": True},
                }
            }
        ),
        encoding="utf-8",
    )

    tax_or = check_startup_context_tax(
        home_dir=str(tmp_path),
        env={"OPENAI_BASE_URL": "https://openrouter.ai/api/v1", "OPENROUTER_TOOL_SEARCH": "true"},
    )
    assert tax_or["openrouter"]["configured"] is True
    assert tax_or["openrouter_tool_search_deferred"] is True
    by_name = {s["name"]: s for s in tax_or["servers"]}
    assert by_name["github"]["loading_mode"] == "deferred_openrouter"
    assert by_name["github"]["heavy"] is False
    assert by_name["github"]["estimated_tokens"] == 80
    assert by_name["stripe"]["loading_mode"] == "eager_always_load"
    assert by_name["stripe"]["heavy"] is True

    cfg_path = str(tmp_path / "config.json")
    ov = set_cloud_overflow(True, provider="openrouter", config_path=cfg_path)
    assert ov["pin_single_model"] is True
    assert ov["model"] == DEFAULT_SAFE_OVERFLOW_MODEL
    assert "Advisor" in ov["warning"] and "Fusion" in ov["warning"] and "Subagent" in ov["warning"]

    be = evaluate_compact_breakeven(latest_ctx=120_000, cache_hit_rate=70.0, turns=25)
    assert be["cache_write_multiplier"] == CACHE_WRITE_MULTIPLIER == 1.25
    assert be["rewrite_cost"] == int(120_000 * 0.30 * 8.0 * 1.25)
    assert "1.25x cache-write" in be["reason"]


def test_battery_guard_pmset_parsing_and_doctor_json_schema(tmp_path, capsys):
    ac = parse_pmset_battery("Now drawing from 'AC Power'\n -InternalBattery-0\t88%; charged;", low_power_mode=False)
    assert ac["on_battery"] is False and ac["battery_pct"] == 88 and ac["low_power_mode"] is False

    low = parse_pmset_battery("Now drawing from 'Battery Power'\n -InternalBattery-0\t22%; discharging;", low_power_mode=False)
    assert low["on_battery"] is True and low["battery_pct"] == 22

    assert step_down_routing_profile("aggressive") == "balanced"
    assert step_down_routing_profile("balanced") == "conservative"
    assert step_down_routing_profile("conservative") == "conservative"

    cfg_path = str(tmp_path / "config.json")
    assert get_battery_step_down(config_path=cfg_path) is False
    set_battery_step_down(True, config_path=cfg_path)
    assert get_battery_step_down(config_path=cfg_path) is True

    with patch("tokencraft.doctor.platform.system", return_value="Darwin"), \
         patch(
             "tokencraft.doctor.subprocess.check_output",
             side_effect=[
                 "Now drawing from 'Battery Power'\n -InternalBattery-0\t19%; discharging;",
                 "System-wide power settings:\n lowpowermode         1\n",
             ],
         ), \
         patch("tokencraft.routing_profiles.get_active_routing_profile", return_value="balanced"):
        bg = check_battery_guard(config_path=cfg_path)
    assert bg["guard_triggered"] is True
    assert bg["low_power_mode"] is True
    assert bg["effective_routing_profile"] == "conservative"

    drift = check_editor_config_drift(home_dir=str(tmp_path), ollama_env={}, ram_gb=24.0)
    assert drift["drifted"] is True
    assert drift["drift_count"] >= 3

    fake_hybrid = {
        "ollama_env": {},
        "recommended_keep_alive": {"keep_alive": "5m", "reason": "test"},
        "rtk": {"installed": True, "hosted_tools_note": "note"},
        "competing_proxies": {"rtk_proxy_active": False, "detected": [], "warnings": []},
        "startup_context_tax": {"openrouter_tool_search_deferred": False},
        "kv_cache": {"total_mb": 0.0, "has_cache": False},
        "battery_guard": bg,
        "editor_drift": drift,
        "memory_thrashing": {"thrashing": False},
        "local_backends": [],
        "summary": {"status": "READY", "issues": [], "warnings": []},
    }
    with patch("tokencraft.doctor.check_hardware", return_value={"ram_gb": 24.0, "is_apple_silicon": True, "chip": "Apple M5", "arch": "arm64", "gpu_budget_gb": 18.7}), \
         patch("tokencraft.doctor.check_ollama", return_value={"running": False, "models": []}), \
         patch("tokencraft.doctor.check_agy_local", return_value={"exists": False, "executable": False}), \
         patch("tokencraft.doctor.check_hybrid_stack", return_value=fake_hybrid):
        run_doctor(json_output=True)
    out = json.loads(capsys.readouterr().out)
    assert out["schema_version"] == "0.8.1"
    for key in ("hardware", "ollama", "hybrid", "routing", "llmfit", "status"):
        assert key in out
    for hkey in ("kv_cache", "battery_guard", "editor_drift", "competing_proxies", "startup_context_tax"):
        assert hkey in out["hybrid"]
