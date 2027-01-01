"""Local KV/prompt cache discovery and privacy cleanup for oMLX, mlx_lm, and llama-server."""
from __future__ import annotations

import os
import shutil
from typing import Any, Dict, List, Optional, Tuple

_LLAMA_CACHE_SUBDIRS = ("kv_cache", "prompt_cache", "slot_cache")
_LLAMA_CACHE_PREFIXES = ("prompt_cache", "slot_save")
_LLAMA_CACHE_EXTS = (".kv", ".bin")


def _is_llama_cache_file(filename: str) -> bool:
    lowered = filename.lower()
    if lowered.endswith(".gguf"):
        return False
    if lowered.startswith(_LLAMA_CACHE_PREFIXES):
        return True
    if lowered.endswith(_LLAMA_CACHE_EXTS):
        return True
    return False


def _measure_llama_dir(root: str) -> Tuple[int, int, List[str]]:
    """Returns (total_bytes, file_count, target_paths) for safe cache artifacts only (never .gguf)."""
    total_bytes = 0
    file_count = 0
    targets: List[str] = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return 0, 0, []

    for entry in entries:
        try:
            if entry.is_dir(follow_symlinks=False):
                if entry.name.lower() in _LLAMA_CACHE_SUBDIRS:
                    d_bytes, d_count = _measure_full_dir(entry.path)
                    total_bytes += d_bytes
                    file_count += d_count
                    targets.append(entry.path)
            elif entry.is_file(follow_symlinks=False) and _is_llama_cache_file(entry.name):
                total_bytes += entry.stat(follow_symlinks=False).st_size
                file_count += 1
                targets.append(entry.path)
        except OSError:
            continue
    return total_bytes, file_count, targets


def _measure_full_dir(root: str) -> Tuple[int, int]:
    total_bytes = 0
    file_count = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for fname in filenames:
            fpath = os.path.join(dirpath, fname)
            try:
                if not os.path.islink(fpath):
                    total_bytes += os.path.getsize(fpath)
                    file_count += 1
            except OSError:
                continue
    return total_bytes, file_count


def _candidate_cache_specs(home: str, extra_dirs: Optional[List[str]] = None) -> List[Tuple[str, str, bool]]:
    """Returns (runtime_label, path, selective_llama_mode)."""
    specs: List[Tuple[str, str, bool]] = [
        ("oMLX", os.path.join(home, ".omlx", "cache"), False),
        ("oMLX", os.path.join(home, ".omlx", "kv_cache"), False),
        ("oMLX", os.path.join(home, ".cache", "omlx"), False),
        ("oMLX", os.path.join(home, "Library", "Caches", "omlx"), False),
        ("oMLX", os.path.join(home, "Library", "Application Support", "oMLX", "cache"), False),
        ("mlx_lm", os.path.join(home, ".cache", "mlx_lm"), False),
        ("mlx_lm", os.path.join(home, ".cache", "mlx-lm"), False),
        ("mlx_lm", os.path.join(home, ".cache", "mlx_kv_cache"), False),
        ("mlx_lm", os.path.join(home, "Library", "Caches", "mlx_lm"), False),
        ("llama-server", os.path.join(home, ".cache", "llama.cpp"), True),
        ("llama-server", os.path.join(home, "Library", "Caches", "llama.cpp"), True),
    ]
    for extra in extra_dirs or []:
        if extra:
            specs.append(("custom", extra, False))
    return specs


def discover_kv_cache_dirs(
    home_dir: Optional[str] = None,
    extra_dirs: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Detects on-disk KV/prompt cache directories across oMLX, mlx_lm, and llama-server."""
    home = home_dir or os.path.expanduser("~")
    entries: List[Dict[str, Any]] = []
    seen = set()
    total_bytes = 0
    total_files = 0

    for runtime, path, selective in _candidate_cache_specs(home, extra_dirs=extra_dirs):
        norm = os.path.abspath(path)
        if norm in seen or not os.path.isdir(norm):
            continue
        seen.add(norm)
        if selective:
            size_bytes, fcount, _ = _measure_llama_dir(norm)
        else:
            size_bytes, fcount = _measure_full_dir(norm)
        if fcount == 0 and size_bytes == 0 and selective:
            continue
        total_bytes += size_bytes
        total_files += fcount
        entries.append(
            {
                "runtime": runtime,
                "path": norm,
                "bytes": size_bytes,
                "mb": round(size_bytes / (1024 ** 2), 2),
                "file_count": fcount,
                "selective": selective,
            }
        )

    total_mb = round(total_bytes / (1024 ** 2), 2)
    total_gb = round(total_bytes / (1024 ** 3), 3)
    return {
        "entries": entries,
        "total_bytes": total_bytes,
        "total_mb": total_mb,
        "total_gb": total_gb,
        "file_count": total_files,
        "has_cache": total_bytes > 0 or total_files > 0,
        "privacy_note": "On-disk KV/prompt caches can retain serialized repo code and secrets from prior sessions.",
    }


def clean_kv_caches(
    dry_run: bool = False,
    home_dir: Optional[str] = None,
    extra_dirs: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Clears on-disk KV/prompt caches while strictly preserving .gguf model weights."""
    info = discover_kv_cache_dirs(home_dir=home_dir, extra_dirs=extra_dirs)
    removed_paths: List[str] = []
    errors: List[str] = []
    freed_bytes = 0

    for entry in info["entries"]:
        root = entry["path"]
        selective = bool(entry.get("selective"))
        if selective:
            size_bytes, _, targets = _measure_llama_dir(root)
            for tgt in targets:
                if dry_run:
                    removed_paths.append(tgt)
                else:
                    try:
                        if os.path.isdir(tgt) and not os.path.islink(tgt):
                            shutil.rmtree(tgt)
                        elif os.path.exists(tgt) or os.path.islink(tgt):
                            os.unlink(tgt)
                        removed_paths.append(tgt)
                    except OSError as exc:
                        errors.append(f"{tgt}: {exc}")
            freed_bytes += size_bytes
        else:
            try:
                children = list(os.scandir(root))
            except OSError as exc:
                errors.append(f"{root}: {exc}")
                continue
            for child in children:
                try:
                    if child.is_dir(follow_symlinks=False):
                        c_bytes, _ = _measure_full_dir(child.path)
                        if not dry_run:
                            shutil.rmtree(child.path)
                        freed_bytes += c_bytes
                        removed_paths.append(child.path)
                    else:
                        c_bytes = child.stat(follow_symlinks=False).st_size if not child.is_symlink() else 0
                        if not dry_run:
                            os.unlink(child.path)
                        freed_bytes += c_bytes
                        removed_paths.append(child.path)
                except OSError as exc:
                    errors.append(f"{child.path}: {exc}")

    freed_mb = round(freed_bytes / (1024 ** 2), 2)
    if not removed_paths:
        message = "No on-disk KV/prompt cache files found."
    elif dry_run:
        message = f"Would clear {len(removed_paths)} cache item(s) ({freed_mb:.2f} MB) while preserving .gguf weights."
    else:
        message = f"Cleared {len(removed_paths)} cache item(s) ({freed_mb:.2f} MB)."

    return {
        "ok": len(errors) == 0,
        "dry_run": dry_run,
        "freed_bytes": freed_bytes,
        "freed_mb": freed_mb,
        "removed_paths": removed_paths,
        "errors": errors,
        "message": message,
    }
