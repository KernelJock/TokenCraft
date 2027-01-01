"""Unit tests for TokenCraft v0.6.0 (Craft Anything integration + tools_catalog.json help)."""

import json
import os
from unittest.mock import patch

from tokencraft.db import resolve_workspace_label
from tokencraft.doctor import check_craft_anything, check_startup_context_tax
from tokencraft.init_project import init_project
from tokencraft.setup_env import apply_setup, inspect_setup_targets, scan_local_repos


def test_check_craft_anything_note_and_detection(tmp_path):
    (tmp_path / ".craft-anything").mkdir()
    ws = tmp_path / "my-app"
    ws.mkdir()
    (ws / "craft.json").write_text("{}", encoding="utf-8")
    fake_cli = tmp_path / "craft-anything-cli"
    fake_cli.write_text("#!/bin/sh\n", encoding="utf-8")
    os.chmod(fake_cli, 0o755)

    with patch("tokencraft.doctor.shutil.which", return_value=str(fake_cli)):
        res = check_craft_anything(workspace_dir=str(ws), home_dir=str(tmp_path))

    assert res["installed"] is True
    assert res["config_dir_exists"] is True
    assert res["workspace_has_craft_json"] is True
    assert "--strict-mcp-config" in res["note"]


def test_startup_tax_flags_craft_anything_deep_mode(tmp_path):
    claude_cfg = tmp_path / ".claude.json"
    claude_cfg.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "craft-anything": {
                        "command": "craft-anything-cli",
                        "args": ["mcp", "--all-tools"],
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    tax = check_startup_context_tax(home_dir=str(tmp_path))
    assert tax["servers"][0]["name"] == "craft-anything"
    assert tax["servers"][0]["heavy"] is True
    assert tax["servers"][0]["estimated_tokens"] >= 4800
    kinds = {b["kind"] for b in tax["cache_breakers"]}
    assert "craft_deep_mode" in kinds


def test_init_project_adds_craft_anything_routing_idempotently(tmp_path):
    (tmp_path / "craft.json").write_text('{"name": "demo"}', encoding="utf-8")
    init_project(str(tmp_path), skip_graphify=True)

    for md in ("AGENTS.md", "CLAUDE.md"):
        text = (tmp_path / md).read_text(encoding="utf-8")
        assert "## Craft Anything Routing (Study → Build → Check)" in text
        assert "Clean room mode" in text

    # Running again must not duplicate the section
    init_project(str(tmp_path), skip_graphify=True)
    for md in ("AGENTS.md", "CLAUDE.md"):
        text = (tmp_path / md).read_text(encoding="utf-8")
        assert text.count("## Craft Anything Routing") == 1


def test_scan_local_repos_detects_craft_json_and_workspace_label(tmp_path):
    ca_dir = tmp_path / "replica-app"
    ca_dir.mkdir()
    (ca_dir / "craft.json").write_text("{}", encoding="utf-8")

    scan = scan_local_repos(roots=[str(tmp_path)])
    names = {r["name"]: r for r in scan["repos"]}
    assert "replica-app" in names
    assert names["replica-app"]["is_craft_anything"] is True

    label = resolve_workspace_label(str(ca_dir))
    assert label == "Craft Anything (replica-app)"


def test_inspect_setup_targets_attaches_tools_catalog_help():
    with patch(
        "tokencraft.setup_env.check_craft_anything",
        return_value={"detected": True, "bundled_cli_path": "/Applications/Craft Anything.app/Contents/MacOS/craft-anything-cli", "cli_linked": False},
    ):
        inspected = inspect_setup_targets()
    by_id = {t["id"]: t for t in inspected["targets"]}
    assert "craft_anything" in by_id
    for tid in ("rtk", "graphify", "llmfit", "context_mode", "craft_anything", "local_embeddings"):
        assert "help" in by_id[tid], f"Missing help metadata for {tid}"
        h = by_id[tid]["help"]
        assert h["what_it_does"]
        assert h["why_it_saves"]
        assert h["how_wired"]
        assert h["docs_url"].startswith("https://theronsmash.github.io/TokenCraft/docs/#")


def test_craft_anything_gated_on_artcraft_install_and_auto_links():
    # Hidden when ArtCraft / Craft Anything is not installed
    with patch(
        "tokencraft.setup_env.check_craft_anything",
        return_value={"detected": False, "app_installed": False, "bundled_cli_path": None, "cli_linked": False, "installed": False, "config_dir_exists": False},
    ):
        hidden = inspect_setup_targets()
    assert "craft_anything" not in {t["id"] for t in hidden["targets"]}

    # Auto-links bundled CLI when app is installed without symlink
    with patch(
        "tokencraft.setup_env.check_craft_anything",
        return_value={"detected": True, "app_installed": True, "bundled_cli_path": "/Applications/Craft Anything.app/Contents/MacOS/craft-anything-cli", "cli_linked": False, "installed": True, "config_dir_exists": False},
    ):
        linked_view = inspect_setup_targets()
        dry_res = apply_setup(["craft_anything"], dry_run=True)
    ca_item = {t["id"]: t for t in linked_view["targets"]}["craft_anything"]
    assert ca_item["can_auto_deploy"] is True
    assert ca_item["manual_hint"] is None
    assert dry_res["applied"][0]["target"] == "craft_anything"
    assert "Would symlink" in dry_res["applied"][0]["detail"]

    # Fallback hint only when detected without bundled CLI
    with patch(
        "tokencraft.setup_env.check_craft_anything",
        return_value={"detected": True, "app_installed": False, "bundled_cli_path": None, "cli_linked": False, "installed": False, "config_dir_exists": True},
    ), patch("tokencraft.setup_env.shutil.which", return_value="/opt/homebrew/bin/cargo"):
        cargo_view = inspect_setup_targets()
    assert {t["id"] for t in cargo_view["targets"]} >= {"craft_anything"}
    assert {t["id"]: t for t in cargo_view["targets"]}["craft_anything"]["manual_hint"] == "cargo install --git https://github.com/storytold/craft-anything craft-anything-cli"

    with patch(
        "tokencraft.setup_env.check_craft_anything",
        return_value={"detected": True, "app_installed": False, "bundled_cli_path": None, "cli_linked": False, "installed": False, "config_dir_exists": True},
    ), patch("tokencraft.setup_env.shutil.which", return_value=None):
        no_cargo_view = inspect_setup_targets()
    assert {t["id"]: t for t in no_cargo_view["targets"]}["craft_anything"]["manual_hint"] == "open https://github.com/storytold/craft-anything/releases/latest"

    setup_src = open(os.path.join(os.path.dirname(__file__), "..", "tokencraft", "setup_env.py"), encoding="utf-8").read()
    assert "npm install -g craft-anything-cli" not in setup_src
    assert "npm install -g github:storytold/craft-anything" not in setup_src
