import subprocess

from tokenwhack.init_project import init_project
from tokenwhack.routing_profiles import ROUTING_START_MARKER
from tokenwhack.safety_hook import check_command_safety
from tokenwhack.setup_env import create_git_checkpoint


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
    assert created["ref"].startswith("refs/tokenwhack/checkpoints/")

    # Detached checkpoint must not pollute git log or stash stack
    log = subprocess.run(["git", "-C", str(tmp_path), "log", "--oneline"], capture_output=True, text=True)
    assert log.stdout.strip() == ""
    stash = subprocess.run(["git", "-C", str(tmp_path), "stash", "list"], capture_output=True, text=True)
    assert stash.stdout.strip() == ""

    # Commit v1 so working tree becomes clean
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "init"], check=True, capture_output=True)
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
    from tokenwhack.setup_env import init_git_repo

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


def test_check_startup_context_tax_lean_and_heavy(tmp_path):
    import json
    from tokenwhack.doctor import check_startup_context_tax

    lean = check_startup_context_tax(home_dir=str(tmp_path))
    assert lean["status"] == "lean"
    assert lean["mcp_server_count"] == 0

    claude_cfg = tmp_path / ".claude.json"
    claude_cfg.write_text(
        json.dumps({"mcpServers": {f"srv-{i}": {"command": "echo"} for i in range(10)}}),
        encoding="utf-8",
    )
    rules_dir = tmp_path / ".claude"
    rules_dir.mkdir()
    (rules_dir / "CLAUDE.md").write_text("x" * 12000, encoding="utf-8")

    heavy = check_startup_context_tax(home_dir=str(tmp_path), env={"ENABLE_TOOL_SEARCH": "false"})
    assert heavy["status"] == "heavy"
    assert heavy["mcp_server_count"] == 10
    assert heavy["total_estimated_tokens"] >= 8000


def test_inspect_setup_targets_includes_safety_guard_and_context_mode():
    from tokenwhack.setup_env import inspect_setup_targets

    report = inspect_setup_targets()
    by_id = {t["id"]: t for t in report["targets"]}
    assert "safety_guard" in by_id
    assert "context_mode" in by_id


def test_apply_setup_context_mode_preserves_existing_servers(tmp_path):
    import json
    from unittest.mock import patch
    from tokenwhack.setup_env import apply_setup

    zed_cfg = tmp_path / "settings.json"
    zed_cfg.write_text(json.dumps({"context_servers": {"graphify": {"command": "graphify-mcp"}}}), encoding="utf-8")
    vscode_cfg = tmp_path / "mcp.json"
    vscode_cfg.write_text(json.dumps({"servers": {"existing": {"command": "echo"}}}), encoding="utf-8")

    fake_targets = [
        ("Zed", str(zed_cfg), "context_servers"),
        ("VS Code", str(vscode_cfg), "servers"),
    ]
    with patch("tokenwhack.setup_env._CONTEXT_MODE_TARGETS", fake_targets), \
         patch("tokenwhack.setup_env.shutil.which", return_value="/opt/homebrew/bin/npx"):
        res = apply_setup(["context_mode"], dry_run=False)

    assert len(res["applied"]) == 1
    zed_data = json.loads(zed_cfg.read_text(encoding="utf-8"))
    assert "graphify" in zed_data["context_servers"]
    assert zed_data["context_servers"]["context-mode"] == {"command": "npx", "args": ["-y", "context-mode"]}

    vscode_data = json.loads(vscode_cfg.read_text(encoding="utf-8"))
    assert "existing" in vscode_data["servers"]
    assert vscode_data["servers"]["context-mode"] == {"command": "npx", "args": ["-y", "context-mode"]}
