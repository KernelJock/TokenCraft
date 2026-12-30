import os
from tokencraft.doctor import check_hybrid_stack
from tokencraft.init_project import init_project


def test_check_hybrid_stack_keys():
    res = check_hybrid_stack()
    for key in ("ollama_env", "rtk", "graphify", "opencode", "zed", "telemetry_db", "summary"):
        assert key in res
    assert res["summary"]["status"] in ("READY", "DEGRADED", "NEEDS_SETUP")


def test_init_project_fresh_and_idempotent(tmp_path):
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")

    first = init_project(str(tmp_path), skip_graphify=True)
    assert len(first["created"]) == 5
    assert first["updated"] == []
    assert (tmp_path / ".gitignore").exists()
    assert (tmp_path / ".geminiignore").exists()
    assert (tmp_path / ".antigravityignore").exists()
    assert (tmp_path / "GEMINI.md").exists()
    assert (tmp_path / ".agents" / "agents" / "rust-fixer.md").exists()

    second = init_project(str(tmp_path), skip_graphify=True)
    assert second["created"] == []
    assert second["updated"] == []
    assert len(second["unchanged"]) == 5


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
    assert len(report["created"]) == 5
    assert os.listdir(tmp_path) == []
