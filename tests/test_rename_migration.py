"""Unit tests for TokenCraft -> TokenWhack backwards-compatible migration and guardrails."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tokenwhack.db import TelemetryDB, resolve_workspace_label
from tokenwhack.doctor import check_craft_anything
from tokenwhack.init_project import (
    CRAFT_END_MARKER,
    CRAFT_START_MARKER,
    HYGIENE_END_MARKER,
    HYGIENE_START_MARKER,
    init_project,
)
from tokenwhack.migration import (
    check_legacy_state_dir,
    get_env_with_legacy,
    migrate_legacy_state_dir,
)
from tokenwhack.routing_profiles import ROUTING_END_MARKER, ROUTING_START_MARKER
from tokenwhack.setup_env import (
    create_git_checkpoint,
    inspect_setup_targets,
    list_git_checkpoints,
    restore_git_checkpoint,
)
from tokenwhack.workspace_profile import apply_workspace_profile, export_workspace_profile


class TestStateDirMigration(unittest.TestCase):
    def test_migrates_legacy_state_dir_with_telemetry_backups_and_config(self):
        with tempfile.TemporaryDirectory() as home:
            legacy = os.path.join(home, ".tokencraft")
            os.makedirs(os.path.join(legacy, "backups", "20260101T000000Z"), exist_ok=True)
            db = TelemetryDB(db_path=os.path.join(legacy, "telemetry.db"))
            db.log_event(source="local", event_type="token_usage", model_name="gemma4", prompt_tokens=12, completion_tokens=34)
            with open(os.path.join(legacy, "config.json"), "w", encoding="utf-8") as f:
                json.dump({"routing_profile": "aggressive"}, f)

            res = migrate_legacy_state_dir(home_dir=home, dry_run=False)
            self.assertEqual(res["status"], "migrated")
            self.assertTrue(res["migrated"])
            self.assertFalse(os.path.exists(legacy))

            new_dir = os.path.join(home, ".tokenwhack")
            self.assertTrue(os.path.isdir(new_dir))
            self.assertTrue(os.path.isfile(os.path.join(new_dir, "telemetry.db")))
            self.assertTrue(os.path.isdir(os.path.join(new_dir, "backups", "20260101T000000Z")))
            with open(os.path.join(new_dir, "config.json"), "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["routing_profile"], "aggressive")

            migrated_db = TelemetryDB(db_path=os.path.join(new_dir, "telemetry.db"))
            rows = migrated_db.get_latest_metrics(limit=5)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["prompt_tokens"], 12)

    def test_dry_run_does_not_mutate_filesystem(self):
        with tempfile.TemporaryDirectory() as home:
            legacy = os.path.join(home, ".tokencraft")
            os.makedirs(legacy, exist_ok=True)
            with open(os.path.join(legacy, "config.json"), "w", encoding="utf-8") as f:
                f.write("{}")

            res = migrate_legacy_state_dir(home_dir=home, dry_run=True)
            self.assertEqual(res["status"], "planned")
            self.assertFalse(res["migrated"])
            self.assertTrue(res["would_migrate"])
            self.assertTrue(os.path.isdir(legacy))
            self.assertFalse(os.path.exists(os.path.join(home, ".tokenwhack")))

    def test_both_exist_never_overwrites_tokenwhack_and_surfaces_notice(self):
        with tempfile.TemporaryDirectory() as home:
            legacy = os.path.join(home, ".tokencraft")
            new_dir = os.path.join(home, ".tokenwhack")
            os.makedirs(legacy, exist_ok=True)
            os.makedirs(new_dir, exist_ok=True)
            with open(os.path.join(legacy, "config.json"), "w", encoding="utf-8") as f:
                json.dump({"routing_profile": "conservative"}, f)
            with open(os.path.join(new_dir, "config.json"), "w", encoding="utf-8") as f:
                json.dump({"routing_profile": "aggressive"}, f)

            res = migrate_legacy_state_dir(home_dir=home, dry_run=False)
            self.assertEqual(res["status"], "both_exist")
            self.assertFalse(res["migrated"])
            self.assertIn("without overwriting", res["notice"])

            with open(os.path.join(new_dir, "config.json"), "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["routing_profile"], "aggressive")
            self.assertTrue(os.path.isdir(legacy))

            check = check_legacy_state_dir(home_dir=home)
            self.assertEqual(check["status"], "both_exist")
            self.assertIsNotNone(check["notice"])

    def test_env_var_fallback_from_legacy_tokencraft(self):
        with patch.dict(os.environ, {"TOKENCRAFT_EMBED_MODEL": "bge-m3"}, clear=True):
            self.assertEqual(
                get_env_with_legacy("TOKENWHACK_EMBED_MODEL", "TOKENCRAFT_EMBED_MODEL", "nomic-embed-text"),
                "bge-m3",
            )
        with patch.dict(
            os.environ,
            {"TOKENWHACK_EMBED_MODEL": "snowflake-arctic-embed2", "TOKENCRAFT_EMBED_MODEL": "bge-m3"},
            clear=True,
        ):
            self.assertEqual(
                get_env_with_legacy("TOKENWHACK_EMBED_MODEL", "TOKENCRAFT_EMBED_MODEL", "nomic-embed-text"),
                "snowflake-arctic-embed2",
            )


class TestLegacyRuleMarkersAndCursorCleanup(unittest.TestCase):
    def test_replaces_legacy_markers_in_place_without_duplicates(self):
        with tempfile.TemporaryDirectory() as repo:
            legacy_generic = (
                "# My Repo\n\n"
                "User custom note before.\n\n"
                "<!-- tokencraft:start -->\n"
                "## Local-First Routing (Legacy)\n"
                "- old rule\n"
                "<!-- tokencraft:end -->\n\n"
                "<!-- tokencraft:hygiene:start -->\n"
                "## Context Hygiene\n"
                "- old hygiene\n"
                "<!-- tokencraft:hygiene:end -->\n\n"
                "User custom note after.\n"
            )
            legacy_namespaced = (
                "# Agents\n\n"
                "<!-- tokencraft:routing:start -->\n"
                "## Local-First Routing (Antigravity) — Balanced (<=3 files)\n"
                "- old routing\n"
                "<!-- tokencraft:routing:end -->\n"
            )
            with open(os.path.join(repo, "GEMINI.md"), "w", encoding="utf-8") as f:
                f.write(legacy_generic)
            with open(os.path.join(repo, "AGENTS.md"), "w", encoding="utf-8") as f:
                f.write(legacy_namespaced)
            with open(os.path.join(repo, "CLAUDE.md"), "w", encoding="utf-8") as f:
                f.write(legacy_generic)
            with open(os.path.join(repo, ".windsurfrules"), "w", encoding="utf-8") as f:
                f.write(legacy_generic)

            real_isdir = os.path.isdir

            def fake_isdir(p):
                if p in ("/Applications/Windsurf.app", "/Applications/Cursor.app"):
                    return True
                return real_isdir(p)

            with patch("tokenwhack.init_project.os.path.isdir", side_effect=fake_isdir), \
                 patch("tokenwhack.init_project.snapshot_file"):
                init_project(repo, skip_graphify=True, dry_run=False)
                # Second pass must be completely idempotent (zero duplicates)
                init_project(repo, skip_graphify=True, dry_run=False)

            for fname in ("GEMINI.md", "AGENTS.md", "CLAUDE.md", ".windsurfrules"):
                with open(os.path.join(repo, fname), "r", encoding="utf-8") as fh:
                    content = fh.read()
                self.assertNotIn("<!-- tokencraft:", content, msg=f"Legacy marker left in {fname}")
                self.assertEqual(content.count(ROUTING_START_MARKER), 1, msg=f"Duplicate routing in {fname}")
                self.assertEqual(content.count(ROUTING_END_MARKER), 1)
                self.assertEqual(content.count(HYGIENE_START_MARKER), 1, msg=f"Duplicate hygiene in {fname}")
                self.assertEqual(content.count(HYGIENE_END_MARKER), 1)
                if fname != "AGENTS.md":
                    self.assertIn("User custom note before.", content)
                    self.assertIn("User custom note after.", content)

    def test_cursor_legacy_mdc_is_snapshotted_and_removed(self):
        with tempfile.TemporaryDirectory() as repo:
            rules_dir = os.path.join(repo, ".cursor", "rules")
            os.makedirs(rules_dir, exist_ok=True)
            legacy_mdc = os.path.join(rules_dir, "tokencraft.mdc")
            new_mdc = os.path.join(rules_dir, "tokenwhack.mdc")
            with open(legacy_mdc, "w", encoding="utf-8") as f:
                f.write("---\ndescription: legacy\n---\nold rules\n")

            # Dry-run must leave legacy file untouched
            dry_report = init_project(repo, skip_graphify=True, dry_run=True)
            self.assertTrue(os.path.exists(legacy_mdc))
            self.assertFalse(os.path.exists(new_mdc))
            self.assertIn(legacy_mdc, dry_report.get("removed", []))

            snapped = []
            with patch("tokenwhack.init_project.snapshot_file", side_effect=lambda p, **kw: snapped.append(p)):
                report = init_project(repo, skip_graphify=True, dry_run=False)

            self.assertFalse(os.path.exists(legacy_mdc))
            self.assertTrue(os.path.exists(new_mdc))
            self.assertIn(legacy_mdc, snapped)
            self.assertIn(legacy_mdc, report.get("removed", []))
            with open(new_mdc, "r", encoding="utf-8") as fh:
                mdc_txt = fh.read()
            self.assertIn(ROUTING_START_MARKER, mdc_txt)
            self.assertNotIn("tokencraft", mdc_txt.lower())

    def test_workspace_profile_defaults_to_tokenwhack_json_and_reads_legacy_fallback(self):
        with tempfile.TemporaryDirectory() as repo:
            exp = export_workspace_profile(repo)
            self.assertTrue(exp["ok"])
            self.assertTrue(exp["path"].endswith("tokenwhack.json"))
            os.remove(exp["path"])

            # Only legacy tokencraft.json exists -> apply reads cleanly with deprecation note
            legacy_profile = os.path.join(repo, "tokencraft.json")
            with open(legacy_profile, "w", encoding="utf-8") as f:
                json.dump({"schema_version": 1, "routing_profile": "conservative", "mcp_profile": "minimal"}, f)

            res = apply_workspace_profile(repo, dry_run=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["profile_path"], legacy_profile)
            self.assertIn("tokencraft.json", res["deprecation_note"])


class TestLegacyAndNewGitCheckpoints(unittest.TestCase):
    def test_reads_and_restores_legacy_and_new_checkpoint_refs(self):
        with tempfile.TemporaryDirectory() as repo:
            subprocess.run(["git", "init", repo], check=True, capture_output=True)
            subprocess.run(["git", "-C", repo, "config", "user.name", "Test User"], check=True)
            subprocess.run(["git", "-C", repo, "config", "user.email", "test@example.com"], check=True)
            f_path = os.path.join(repo, "app.py")
            with open(f_path, "w", encoding="utf-8") as f:
                f.write("v1\n")
            subprocess.run(["git", "-C", repo, "add", "app.py"], check=True)
            subprocess.run(["git", "-C", repo, "commit", "-m", "init"], check=True, capture_output=True)

            # Create a legacy refs/tokencraft/checkpoints/* ref pointing to a snapshot with v2_legacy
            with open(f_path, "w", encoding="utf-8") as f:
                f.write("v2_legacy\n")
            subprocess.run(["git", "-C", repo, "add", "app.py"], check=True)
            tree_sha = subprocess.check_output(["git", "-C", repo, "write-tree"], text=True).strip()
            head_sha = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
            legacy_commit = subprocess.check_output(
                ["git", "-C", repo, "commit-tree", tree_sha, "-p", head_sha, "-m", "legacy checkpoint"],
                text=True,
            ).strip()
            legacy_ref = "refs/tokencraft/checkpoints/20260101-120000-000001"
            subprocess.run(["git", "-C", repo, "update-ref", legacy_ref, legacy_commit], check=True)

            # Now create a new TokenWhack checkpoint with v3_new
            with open(f_path, "w", encoding="utf-8") as f:
                f.write("v3_new\n")
            created = create_git_checkpoint(repo, message="new checkpoint")
            self.assertTrue(created["ok"])
            self.assertTrue(created["ref"].startswith("refs/tokenwhack/checkpoints/"))

            cps = list_git_checkpoints(repo)
            refs = [c["ref"] for c in cps]
            self.assertIn(created["ref"], refs)
            self.assertIn(legacy_ref, refs)
            self.assertEqual(refs[0], created["ref"])

            # Overwrite working tree, then restore specifically from legacy ref
            with open(f_path, "w", encoding="utf-8") as f:
                f.write("v4_broken\n")
            restored = restore_git_checkpoint(repo, ref=legacy_ref)
            self.assertTrue(restored["ok"])
            self.assertEqual(restored["ref"], legacy_ref)
            with open(f_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "v2_legacy\n")


class TestCraftAnythingPreserved(unittest.TestCase):
    def test_craft_anything_doctor_setup_and_init_remain_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_ws = os.path.join(tmp, "craft-demo")
            os.makedirs(fake_ws, exist_ok=True)
            with open(os.path.join(fake_ws, "craft.json"), "w", encoding="utf-8") as f:
                json.dump({"name": "demo"}, f)

            self.assertEqual(resolve_workspace_label(fake_ws), "Craft Anything (craft-demo)")
            ca = check_craft_anything(workspace_dir=fake_ws, home_dir=tmp)
            self.assertTrue(ca["workspace_has_craft_json"])
            self.assertIn("craft-anything-cli", ca["note"])

            with patch("tokenwhack.init_project.snapshot_file"):
                init_project(fake_ws, skip_graphify=True, dry_run=False)
            with open(os.path.join(fake_ws, "AGENTS.md"), "r", encoding="utf-8") as fh:
                agents_txt = fh.read()
            self.assertIn(CRAFT_START_MARKER, agents_txt)
            self.assertIn(CRAFT_END_MARKER, agents_txt)
            self.assertIn("craft-anything-cli mcp --all-tools", agents_txt)

            fake_ca = {
                "detected": True,
                "app_installed": True,
                "app_path": "/Applications/ArtCraft.app",
                "bundled_cli_path": None,
                "cli_linked": False,
                "installed": False,
                "path": None,
                "config_dir_exists": False,
                "workspace_has_craft_json": True,
                "note": "ok",
            }
            with patch("tokenwhack.setup_env.check_craft_anything", return_value=fake_ca), \
                 patch("tokenwhack.setup_env.shutil.which", return_value="/opt/homebrew/bin/cargo"):
                inspected = inspect_setup_targets()
            ca_target = next((t for t in inspected["targets"] if t["id"] == "craft_anything"), None)
            self.assertIsNotNone(ca_target)
            self.assertIn("storytold/craft-anything", ca_target["manual_hint"])


if __name__ == "__main__":
    unittest.main()
