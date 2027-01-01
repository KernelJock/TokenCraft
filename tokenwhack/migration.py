"""Backwards-compatible state directory migration (~/.tokencraft -> ~/.tokenwhack) and env var fallback."""
from __future__ import annotations

import errno
import os
import shutil
import tempfile
from typing import Any, Dict, Optional

LEGACY_STATE_DIR_NAME = ".tokencraft"
STATE_DIR_NAME = ".tokenwhack"


def get_env_with_legacy(
    new_name: str,
    legacy_name: str,
    default: Optional[str] = None,
) -> Optional[str]:
    """Reads TOKENWHACK_* env var, falling back to legacy TOKENCRAFT_* if unset."""
    val = os.environ.get(new_name)
    if val is not None and val != "":
        return val
    legacy_val = os.environ.get(legacy_name)
    if legacy_val is not None and legacy_val != "":
        return legacy_val
    return default


def _resolve_state_dirs(home_dir: Optional[str] = None) -> tuple[str, str]:
    home = os.path.abspath(os.path.expanduser(home_dir)) if home_dir else os.path.expanduser("~")
    return (
        os.path.join(home, LEGACY_STATE_DIR_NAME),
        os.path.join(home, STATE_DIR_NAME),
    )


def check_legacy_state_dir(home_dir: Optional[str] = None) -> Dict[str, Any]:
    """Read-only inspection of legacy ~/.tokencraft vs ~/.tokenwhack state directories."""
    legacy_dir, new_dir = _resolve_state_dirs(home_dir)
    legacy_exists = os.path.exists(legacy_dir)
    new_exists = os.path.exists(new_dir)

    if legacy_exists and new_exists:
        return {
            "status": "both_exist",
            "legacy_exists": True,
            "new_exists": True,
            "legacy_dir": legacy_dir,
            "new_dir": new_dir,
            "notice": (
                f"Both legacy {legacy_dir} and {new_dir} exist; "
                f"using {new_dir} without overwriting. You can archive or remove {legacy_dir} once verified."
            ),
        }
    if legacy_exists and not new_exists:
        return {
            "status": "needs_migration",
            "legacy_exists": True,
            "new_exists": False,
            "legacy_dir": legacy_dir,
            "new_dir": new_dir,
            "notice": f"Legacy state directory {legacy_dir} pending one-time migration to {new_dir}.",
        }
    return {
        "status": "ready" if new_exists else "fresh",
        "legacy_exists": False,
        "new_exists": new_exists,
        "legacy_dir": legacy_dir,
        "new_dir": new_dir,
        "notice": None,
    }


def _verify_copied_tree(src: str, dst: str) -> bool:
    """Verifies that all top-level entries from src exist in dst with matching file sizes."""
    if not os.path.isdir(dst):
        return False
    for name in os.listdir(src):
        src_item = os.path.join(src, name)
        dst_item = os.path.join(dst, name)
        if not os.path.exists(dst_item):
            return False
        if os.path.isfile(src_item) and not os.path.islink(src_item):
            if os.path.getsize(src_item) != os.path.getsize(dst_item):
                return False
    return True


def migrate_legacy_state_dir(
    home_dir: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """One-time migration of ~/.tokencraft -> ~/.tokenwhack without overwriting existing state.

    Respects dry_run by reporting the planned migration without mutating the filesystem.
    """
    legacy_dir, new_dir = _resolve_state_dirs(home_dir)
    legacy_exists = os.path.exists(legacy_dir)
    new_exists = os.path.exists(new_dir)

    if not legacy_exists:
        return {
            "status": "noop",
            "migrated": False,
            "would_migrate": False,
            "legacy_exists": False,
            "new_exists": new_exists,
            "legacy_dir": legacy_dir,
            "new_dir": new_dir,
            "dry_run": dry_run,
            "notice": None,
        }

    if new_exists:
        return {
            "status": "both_exist",
            "migrated": False,
            "would_migrate": False,
            "legacy_exists": True,
            "new_exists": True,
            "legacy_dir": legacy_dir,
            "new_dir": new_dir,
            "dry_run": dry_run,
            "notice": (
                f"Both legacy {legacy_dir} and {new_dir} exist; "
                f"using {new_dir} without overwriting. You can archive or remove {legacy_dir} once verified."
            ),
        }

    if dry_run:
        return {
            "status": "planned",
            "migrated": False,
            "would_migrate": True,
            "legacy_exists": True,
            "new_exists": False,
            "legacy_dir": legacy_dir,
            "new_dir": new_dir,
            "dry_run": True,
            "notice": f"Would migrate legacy state directory {legacy_dir} -> {new_dir}.",
        }

    try:
        os.rename(legacy_dir, new_dir)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            return {
                "status": "error",
                "migrated": False,
                "would_migrate": False,
                "legacy_exists": os.path.exists(legacy_dir),
                "new_exists": os.path.exists(new_dir),
                "legacy_dir": legacy_dir,
                "new_dir": new_dir,
                "dry_run": False,
                "error": str(exc),
                "notice": f"Could not migrate {legacy_dir} -> {new_dir}: {exc}",
            }
        # Cross-device fallback: copy -> verify -> rename -> remove legacy
        parent_dir = os.path.dirname(new_dir) or "."
        tmp_dir = tempfile.mkdtemp(prefix=".tokenwhack_migrate_", dir=parent_dir)
        tmp_target = os.path.join(tmp_dir, STATE_DIR_NAME)
        try:
            shutil.copytree(legacy_dir, tmp_target, symlinks=True)
            if not _verify_copied_tree(legacy_dir, tmp_target):
                raise RuntimeError("Copied state directory failed verification.")
            os.rename(tmp_target, new_dir)
            shutil.rmtree(legacy_dir)
        except Exception as copy_exc:
            return {
                "status": "error",
                "migrated": False,
                "would_migrate": False,
                "legacy_exists": os.path.exists(legacy_dir),
                "new_exists": os.path.exists(new_dir),
                "legacy_dir": legacy_dir,
                "new_dir": new_dir,
                "dry_run": False,
                "error": str(copy_exc),
                "notice": f"Could not copy-migrate {legacy_dir} -> {new_dir}: {copy_exc}",
            }
        finally:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir, ignore_errors=True)

    return {
        "status": "migrated",
        "migrated": True,
        "would_migrate": False,
        "legacy_exists": False,
        "new_exists": os.path.isdir(new_dir),
        "legacy_dir": legacy_dir,
        "new_dir": new_dir,
        "dry_run": False,
        "notice": f"Migrated legacy state directory {legacy_dir} -> {new_dir}.",
    }
