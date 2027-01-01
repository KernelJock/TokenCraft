"""Unit tests for TokenWhack v0.6.2 (atomic backups, detached git checkpoints, marker fences)."""

import subprocess

from tokenwhack.backup import list_backups, restore_backup, snapshot_file
from tokenwhack.init_project import (
    CRAFT_END_MARKER,
    CRAFT_START_MARKER,
    HYGIENE_END_MARKER,
    HYGIENE_START_MARKER,
    init_project,
)
from tokenwhack.setup_env import (
    create_git_checkpoint,
    list_git_checkpoints,
    restore_git_checkpoint,
)


def test_atomic_backup_snapshot_and_restore(tmp_path):
    backup_root = str(tmp_path / "backups")
    target = tmp_path / "config.json"
    target.write_text('{"mode": "original"}\n', encoding="utf-8")

    snap_id = snapshot_file(str(target), backup_root=backup_root)
    assert snap_id is not None

    backups = list_backups(backup_root=backup_root)
    assert len(backups) == 1
    assert backups[0]["id"] == snap_id
    assert backups[0]["file_count"] == 1

    # Simulate edit
    target.write_text('{"mode": "broken"}\n', encoding="utf-8")

    dry = restore_backup("latest", backup_root=backup_root, dry_run=True)
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert target.read_text(encoding="utf-8") == '{"mode": "broken"}\n'

    restored = restore_backup("latest", backup_root=backup_root, dry_run=False)
    assert restored["ok"] is True
    assert target.read_text(encoding="utf-8") == '{"mode": "original"}\n'


def test_detached_git_checkpoint_list_and_restore(tmp_path):
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Test User"], check=True)

    f = tmp_path / "app.py"
    f.write_text("print('v1')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "app.py"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "base"], check=True, capture_output=True)

    base_head = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    # Dirty change saved into detached ref
    f.write_text("print('v2-checkpoint')\n", encoding="utf-8")
    cp = create_git_checkpoint(str(tmp_path), message="before big prompt")
    assert cp["ok"] is True
    assert cp["ref"].startswith("refs/tokenwhack/checkpoints/")

    # HEAD & stash remain untouched
    head_after = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert head_after == base_head
    stash_after = subprocess.run(
        ["git", "-C", str(tmp_path), "stash", "list"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert stash_after == ""

    cps = list_git_checkpoints(str(tmp_path))
    assert len(cps) == 1
    assert cps[0]["ref"] == cp["ref"]

    # Overwrite working tree, then restore from detached checkpoint
    f.write_text("print('broken')\n", encoding="utf-8")
    res = restore_git_checkpoint(str(tmp_path))
    assert res["ok"] is True
    assert f.read_text(encoding="utf-8") == "print('v2-checkpoint')\n"


def test_init_project_uses_marker_fences_idempotently(tmp_path):
    (tmp_path / "craft.json").write_text("{}", encoding="utf-8")
    init_project(str(tmp_path), skip_graphify=True)
    init_project(str(tmp_path), skip_graphify=True)

    agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert agents.count(HYGIENE_START_MARKER) == 1
    assert agents.count(HYGIENE_END_MARKER) == 1
    assert agents.count(CRAFT_START_MARKER) == 1
    assert agents.count(CRAFT_END_MARKER) == 1
