from unittest.mock import patch

from tokencraft.init_project import init_project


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

    with patch("tokencraft.init_project.os.path.isdir", side_effect=fake_isdir):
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
