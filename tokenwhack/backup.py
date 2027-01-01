"""Atomic rollback snapshots for TokenWhack config & repo file edits."""
from __future__ import annotations


import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

DEFAULT_BACKUP_ROOT = os.path.expanduser("~/.tokenwhack/backups")


def _new_snapshot_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def snapshot_file(
    path: str,
    backup_root: Optional[str] = None,
    session_tag: Optional[str] = None,
) -> Optional[str]:
    """Copies an existing file into a timestamped backup snapshot with manifest.json."""
    abs_path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(abs_path):
        return None

    root = os.path.abspath(os.path.expanduser(backup_root or DEFAULT_BACKUP_ROOT))
    snap_id = session_tag or _new_snapshot_id()
    snap_dir = os.path.join(root, snap_id)
    files_dir = os.path.join(snap_dir, "files")
    os.makedirs(files_dir, exist_ok=True)

    digest = hashlib.sha256(abs_path.encode("utf-8")).hexdigest()[:12]
    safe_name = f"{digest}_{os.path.basename(abs_path)}"
    backup_rel = os.path.join("files", safe_name)
    backup_abs = os.path.join(snap_dir, backup_rel)
    shutil.copy2(abs_path, backup_abs)

    manifest_path = os.path.join(snap_dir, "manifest.json")
    manifest: Dict[str, Any] = {
        "id": snap_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": [],
    }
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                existing = json.load(mf)
            if isinstance(existing, dict):
                manifest = existing
        except Exception:
            pass

    files_list: List[Dict[str, str]] = list(manifest.get("files") or [])
    if not any(item.get("original_path") == abs_path for item in files_list):
        files_list.append({
            "original_path": abs_path,
            "backup_rel": backup_rel,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    manifest["files"] = files_list

    with open(manifest_path, "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, indent=2)
        mf.write("\n")

    return snap_id


def list_backups(backup_root: Optional[str] = None) -> List[Dict[str, Any]]:
    """Lists available backup snapshots sorted newest-first."""
    root = os.path.abspath(os.path.expanduser(backup_root or DEFAULT_BACKUP_ROOT))
    if not os.path.isdir(root):
        return []
    snapshots: List[Dict[str, Any]] = []
    for name in sorted(os.listdir(root), reverse=True):
        manifest_path = os.path.join(root, name, "manifest.json")
        if not os.path.isfile(manifest_path):
            continue
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                data = json.load(mf)
            snapshots.append({
                "id": str(data.get("id") or name),
                "created_at": str(data.get("created_at") or ""),
                "file_count": len(data.get("files") or []),
                "files": [item.get("original_path") for item in (data.get("files") or [])],
            })
        except Exception:
            continue
    return snapshots


def _atomic_copy(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tokenwhack_restore_", dir=os.path.dirname(dst) or ".")
    os.close(fd)
    try:
        shutil.copy2(src, tmp_path)
        os.replace(tmp_path, dst)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def restore_backup(
    snapshot_id: str = "latest",
    backup_root: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Restores files from a backup snapshot (default: newest) atomically."""
    root = os.path.abspath(os.path.expanduser(backup_root or DEFAULT_BACKUP_ROOT))
    if snapshot_id == "latest":
        backups = list_backups(backup_root=root)
        if not backups:
            return {"ok": False, "error": "No TokenWhack backups found."}
        target_id = backups[0]["id"]
    else:
        target_id = snapshot_id

    snap_dir = os.path.join(root, target_id)
    manifest_path = os.path.join(snap_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        return {"ok": False, "error": f"Backup snapshot not found: {target_id}"}

    with open(manifest_path, "r", encoding="utf-8") as mf:
        manifest = json.load(mf)

    restored: List[str] = []
    missing: List[str] = []
    for item in manifest.get("files") or []:
        orig = item.get("original_path")
        rel = item.get("backup_rel")
        if not orig or not rel:
            continue
        src = os.path.join(snap_dir, rel)
        if not os.path.isfile(src):
            missing.append(orig)
            continue
        if not dry_run:
            _atomic_copy(src, orig)
        restored.append(orig)

    return {
        "ok": True,
        "snapshot_id": target_id,
        "dry_run": dry_run,
        "restored": restored,
        "missing": missing,
    }
