import os
from unittest.mock import patch

from tokencraft.setup_env import apply_setup, inspect_setup_targets, scan_local_repos


def test_scan_local_repos_detects_configured_and_missing(tmp_path):
    # Configured repo
    ok_repo = tmp_path / "good-repo"
    (ok_repo / ".git").mkdir(parents=True)
    (ok_repo / "GEMINI.md").write_text("## Local-First Routing\nUse agy-local\n", encoding="utf-8")
    (ok_repo / ".geminiignore").write_text("target/\n", encoding="utf-8")
    (ok_repo / ".antigravityignore").write_text("target/\n", encoding="utf-8")

    # Unconfigured Rust repo
    rust_repo = tmp_path / "rust-repo"
    (rust_repo / ".git").mkdir(parents=True)
    (rust_repo / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")

    res = scan_local_repos(roots=[str(tmp_path)], max_depth=2)
    assert res["total_repos"] == 2
    assert res["unconfigured_count"] == 1

    by_name = {r["name"]: r for r in res["repos"]}
    assert by_name["good-repo"]["configured"] is True
    assert by_name["rust-repo"]["configured"] is False
    assert by_name["rust-repo"]["is_rust"] is True
    assert by_name["rust-repo"]["has_rust_fixer"] is False


def test_apply_setup_dry_run_makes_no_changes():
    res = apply_setup(["ollama_env", "antigravity", "opencode", "zed", "vscode"], dry_run=True)
    assert res["dry_run"] is True
    applied_ids = {item["target"] for item in res["applied"]}
    assert "ollama_env" in applied_ids
    assert "antigravity" in applied_ids


def test_inspect_setup_targets_returns_flag_counts():
    with patch("tokencraft.setup_env.check_hardware", return_value={"ram_gb": 24.0, "chip": "Apple M5"}), \
         patch("tokencraft.setup_env.check_ollama", return_value={"running": True, "models": []}), \
         patch("tokencraft.setup_env.check_agy_local", return_value={"exists": False, "executable": False}), \
         patch("tokencraft.setup_env.check_hybrid_stack", return_value={}):
        res = inspect_setup_targets()
        assert "targets" in res
        assert res["recommended_profile"]["ctx"] == 24576
        assert res["unconfigured_count"] >= 1


def test_init_project_adds_python_node_swift_ignores(tmp_path):
    from tokencraft.init_project import init_project

    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    (tmp_path / "package.json").write_text('{"name": "demo"}\n', encoding="utf-8")
    (tmp_path / "Package.swift").write_text('// swift-tools-version: 5.9\n', encoding="utf-8")

    init_project(str(tmp_path), skip_graphify=True)
    ignore_txt = (tmp_path / ".geminiignore").read_text(encoding="utf-8")
    assert ".venv/" in ignore_txt
    assert ".next/" in ignore_txt
    assert ".build/" in ignore_txt
