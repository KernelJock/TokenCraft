import os
from unittest.mock import patch
from tokenwhack.doctor import check_hybrid_stack, check_memory_thrashing
from tokenwhack.init_project import init_project


def test_check_hybrid_stack_keys():
    res = check_hybrid_stack()
    for key in ("ollama_env", "rtk", "graphify", "opencode", "zed", "telemetry_db", "memory_thrashing", "summary"):
        assert key in res
    assert res["summary"]["status"] in ("READY", "DEGRADED", "NEEDS_SETUP")


def test_check_memory_thrashing_healthy():
    with patch("platform.system", return_value="Darwin"), \
         patch("subprocess.check_output", side_effect=[
             "1\n",
             "total = 16384.00M  used = 12288.00M  free = 4096.00M\n",
             "Swapins: 1000.\nSwapouts: 2000.\n",
             "Swapins: 1004.\nSwapouts: 2002.\n",
         ]), \
         patch("urllib.request.urlopen", side_effect=Exception("offline")):
        res = check_memory_thrashing(sample_seconds=0)
        assert res["supported"] is True
        assert res["status"] == "HEALTHY"
        assert res["thrashing"] is False
        assert res["pressure_level"] == "OK"
        assert res["static_swap_gb"] == 12.0
        assert res["swapin_per_sec"] == 4
        assert res["swapout_per_sec"] == 2


def test_check_memory_thrashing_active():
    with patch("platform.system", return_value="Darwin"), \
         patch("subprocess.check_output", side_effect=[
             "2\n",
             "total = 16384.00M  used = 14336.00M  free = 2048.00M\n",
             "Swapins: 1000.\nSwapouts: 2000.\n",
             "Swapins: 1120.\nSwapouts: 2250.\n",
         ]), \
         patch("urllib.request.urlopen", side_effect=Exception("offline")):
        res = check_memory_thrashing(sample_seconds=0)
        assert res["supported"] is True
        assert res["status"] == "THRASHING"
        assert res["thrashing"] is True
        assert res["pressure_level"] == "WARN"
        assert res["swapin_per_sec"] + res["swapout_per_sec"] == 370


def test_init_project_fresh_and_idempotent(tmp_path):
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")

    first = init_project(str(tmp_path), skip_graphify=True)
    assert len(first["created"]) == 7
    assert first["updated"] == []
    assert (tmp_path / ".gitignore").exists()
    assert (tmp_path / ".geminiignore").exists()
    assert (tmp_path / ".antigravityignore").exists()
    assert (tmp_path / "GEMINI.md").exists()
    assert (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "CLAUDE.md").exists()
    assert (tmp_path / ".agents" / "agents" / "rust-fixer.md").exists()

    second = init_project(str(tmp_path), skip_graphify=True)
    assert second["created"] == []
    assert second["updated"] == []
    assert len(second["unchanged"]) == 7


def test_init_project_preserves_existing_files_append_only(tmp_path):
    gitignore = tmp_path / ".gitignore"
    gemini = tmp_path / "GEMINI.md"
    gitignore.write_text("custom_out/\n", encoding="utf-8")
    gemini.write_text("# My Repo\n\nKeep this safety rule.\n", encoding="utf-8")

    report = init_project(str(tmp_path), skip_graphify=True)
    assert str(gitignore) in report["updated"]
    assert str(gemini) in report["updated"]
    assert not (tmp_path / ".agents" / "agents" / "rust-fixer.md").exists()

    gi_text = gitignore.read_text(encoding="utf-8")
    gm_text = gemini.read_text(encoding="utf-8")
    assert "custom_out/" in gi_text
    assert "graphify-out/" in gi_text
    assert "Keep this safety rule." in gm_text
    assert "## Local-First Routing (Antigravity)" in gm_text
    assert "## Context Hygiene" in gm_text


def test_init_project_dry_run_writes_nothing(tmp_path):
    report = init_project(str(tmp_path), skip_graphify=True, with_rust_fixer=True, dry_run=True)
    assert report["dry_run"] is True
    assert len(report["created"]) == 7
    assert os.listdir(tmp_path) == []
