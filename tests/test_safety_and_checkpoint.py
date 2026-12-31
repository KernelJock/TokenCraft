import subprocess

from tokencraft.init_project import init_project
from tokencraft.routing_profiles import ROUTING_START_MARKER
from tokencraft.safety_hook import check_command_safety
from tokencraft.setup_env import create_git_checkpoint


def test_safety_hook_blocks_destructive_commands():
    assert check_command_safety("rm -rf ~") is not None
    assert check_command_safety("rm -rf /") is not None
    assert check_command_safety("rm -fr /*") is not None
    assert check_command_safety("git push --force origin main") is not None
    assert check_command_safety("git reset --hard HEAD~1") is not None
    assert check_command_safety("git clean -fd") is not None
    assert check_command_safety("DROP DATABASE prod;") is not None


def test_safety_hook_allows_safe_commands():
    assert check_command_safety("rm -rf dist/") is None
    assert check_command_safety("git push --force-with-lease origin feat") is None
    assert check_command_safety("git diff --stat") is None
    assert check_command_safety("git status -sb") is None
    assert check_command_safety("cargo check --message-format=short") is None


def test_create_git_checkpoint_dirty_and_clean(tmp_path):
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Test User"], check=True)

    f = tmp_path / "hello.txt"
    f.write_text("v1\n", encoding="utf-8")

    created = create_git_checkpoint(str(tmp_path))
    assert created["ok"] is True
    assert created["status"] == "created"
    assert created["commit"]

    clean = create_git_checkpoint(str(tmp_path))
    assert clean["ok"] is True
    assert clean["status"] == "clean"


def test_init_project_appends_claude_md_idempotently(tmp_path):
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("# Claude Rules\n\nKeep my custom rule.\n", encoding="utf-8")

    first = init_project(str(tmp_path), skip_graphify=True)
    second = init_project(str(tmp_path), skip_graphify=True)

    assert str(claude_md) in first["updated"]
    assert str(claude_md) in second["unchanged"]
    text = claude_md.read_text(encoding="utf-8")
    assert "Keep my custom rule." in text
    assert text.count(ROUTING_START_MARKER) == 1
    assert text.count("## Context Hygiene") == 1


def test_checkpoint_not_git_and_init_git_repo(tmp_path):
    from tokencraft.setup_env import init_git_repo

    missing = create_git_checkpoint(str(tmp_path))
    assert missing["ok"] is False
    assert missing["status"] == "not_git"

    first = init_git_repo(str(tmp_path))
    assert first["ok"] is True
    assert first["status"] == "initialized"
    assert (tmp_path / ".git").exists()

    second = init_git_repo(str(tmp_path))
    assert second["ok"] is True
    assert second["status"] == "exists"
