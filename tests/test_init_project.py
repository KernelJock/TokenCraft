from unittest.mock import patch

from tokenwhack.init_project import init_project


def test_init_project_appends_and_is_idempotent(tmp_path):
    gitignore = tmp_path / ".gitignore"
    gemini = tmp_path / "GEMINI.md"
    windsurf = tmp_path / ".windsurfrules"

    gitignore.write_text("*.custom\n", encoding="utf-8")
    gemini.write_text("# My Repo\n\nCustom rule stays here.\n", encoding="utf-8")
    windsurf.write_text("# Custom Windsurf Rules\n\nKeep me.\n", encoding="utf-8")

    # Pretend Windsurf is installed (and Cursor is not) so .windsurfrules is exercised on any host.
    def fake_isdir(path):
        s = str(path)
        if "Windsurf" in s or "windsurf" in s:
            return True
        if "Cursor" in s or "cursor" in s:
            return False
        return s == str(tmp_path)

    with patch("tokenwhack.init_project.os.path.isdir", side_effect=fake_isdir):
        first = init_project(str(tmp_path), skip_graphify=True)
        second = init_project(str(tmp_path), skip_graphify=True)

    assert str(gitignore) in first["updated"]
    assert str(gemini) in first["updated"]
    assert str(windsurf) in first["updated"]

    assert str(gitignore) in second["unchanged"]
    assert str(gemini) in second["unchanged"]
    assert str(windsurf) in second["unchanged"]

    gi_text = gitignore.read_text(encoding="utf-8")
    assert "*.custom" in gi_text
    assert gi_text.count("graphify-out/") == 1

    gem_text = gemini.read_text(encoding="utf-8")
    assert "Custom rule stays here." in gem_text
    assert gem_text.count("## Local-First Routing") == 1
    assert gem_text.count("## Context Hygiene") == 1

    ws_text = windsurf.read_text(encoding="utf-8")
    assert "Keep me." in ws_text
    assert ws_text.count("## Local-First Routing") == 1
    assert ws_text.count("## Context Hygiene") == 1


def test_init_project_installs_non_blocking_git_hooks_idempotently(tmp_path):
    import os
    from tokenwhack.init_project import GRAPHIFY_HOOK_START

    hooks_dir = tmp_path / ".git" / "hooks"
    hooks_dir.mkdir(parents=True)
    post_commit = hooks_dir / "post-commit"
    post_commit.write_text("#!/usr/bin/env bash\necho custom-hook\n", encoding="utf-8")

    with patch("tokenwhack.init_project.shutil.which", return_value=None):
        first = init_project(str(tmp_path), skip_graphify=False)
        second = init_project(str(tmp_path), skip_graphify=False)

    post_checkout = hooks_dir / "post-checkout"
    assert str(post_commit) in first["updated"]
    assert str(post_checkout) in first["created"]
    assert str(post_commit) in second["unchanged"]
    assert str(post_checkout) in second["unchanged"]

    pc_text = post_commit.read_text(encoding="utf-8")
    assert "echo custom-hook" in pc_text
    assert pc_text.count(GRAPHIFY_HOOK_START) == 1
    assert os.access(post_commit, os.X_OK)
    assert os.access(post_checkout, os.X_OK)


def test_scan_local_repos_detects_stale_graphify(tmp_path):
    import json
    import os
    import time
    from unittest.mock import MagicMock
    from tokenwhack.setup_env import scan_local_repos

    repo = tmp_path / "demo-repo"
    (repo / ".git").mkdir(parents=True)
    graph_dir = repo / "graphify-out"
    graph_dir.mkdir()
    graph_file = graph_dir / "graph.json"
    graph_file.write_text(json.dumps({"nodes": [{"id": "a"}]}), encoding="utf-8")

    now = time.time()
    os.utime(graph_file, (now - 600, now - 600))

    mock_stale = MagicMock(returncode=0, stdout=f"{int(now)}\n")
    with patch("tokenwhack.setup_env.subprocess.run", return_value=mock_stale):
        res_stale = scan_local_repos(roots=[str(tmp_path)])
    assert res_stale["repos"][0]["graph_stale"] is True

    mock_fresh = MagicMock(returncode=0, stdout=f"{int(now - 1200)}\n")
    with patch("tokenwhack.setup_env.subprocess.run", return_value=mock_fresh):
        res_fresh = scan_local_repos(roots=[str(tmp_path)])
    assert res_fresh["repos"][0]["graph_stale"] is False
