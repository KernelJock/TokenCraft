"""Shareable, zero-secret workspace profile export/apply (`tokenwhack.json`)."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from tokenwhack.init_project import init_project
from tokenwhack.routing_profiles import (
    ROUTING_PROFILES,
    get_active_routing_profile,
    get_concise_output_enabled,
    load_config,
    recommended_ollama_concurrency,
    set_concise_output_enabled,
)
from tokenwhack.setup_env import MCP_PROFILES, apply_mcp_profile, set_routing_profile

DEFAULT_PROFILE_FILENAME = "tokenwhack.json"

_SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|secret|token|password|passwd|credential|bearer|private[_-]?key|auth)",
    re.I,
)
_ABS_PATH_RE = re.compile(r"(^/Users/|^/home/|^[A-Za-z]:\\)")
_SECRET_VALUE_RE = re.compile(r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})")


def _validate_shareable_profile(data: Any, path_prefix: str = "") -> List[str]:
    """Rejects secrets and machine-specific absolute paths in shareable tokenwhack.json."""
    errors: List[str] = []
    if isinstance(data, dict):
        for k, v in data.items():
            key_path = f"{path_prefix}.{k}" if path_prefix else str(k)
            if _SECRET_KEY_RE.search(str(k)):
                errors.append(f"Disallowed secret-like key: {key_path}")
            errors.extend(_validate_shareable_profile(v, key_path))
    elif isinstance(data, list):
        for i, item in enumerate(data):
            errors.extend(_validate_shareable_profile(item, f"{path_prefix}[{i}]"))
    elif isinstance(data, str):
        if _ABS_PATH_RE.search(data):
            errors.append(f"Disallowed machine-specific absolute path at {path_prefix}: {data}")
        if _SECRET_VALUE_RE.search(data):
            errors.append(f"Disallowed credential-like value at {path_prefix}")
    return errors


def export_workspace_profile(
    repo_dir: str = ".",
    out_path: Optional[str] = None,
    ram_gb: float = 24.0,
) -> Dict[str, Any]:
    """Exports a clean, repo-committable tokenwhack.json (zero secrets or absolute paths)."""
    root = os.path.abspath(os.path.expanduser(repo_dir))
    if not os.path.isdir(root):
        return {"ok": False, "error": f"Directory not found: {root}"}

    cfg = load_config()
    routing = get_active_routing_profile()
    mcp_profile = str(cfg.get("active_mcp_profile") or "dev").lower()
    if mcp_profile not in MCP_PROFILES:
        mcp_profile = "dev"

    conc = recommended_ollama_concurrency(ram_gb)
    has_craft_json = os.path.exists(os.path.join(root, "craft.json"))

    profile: Dict[str, Any] = {
        "schema_version": 1,
        "routing_profile": routing,
        "min_routing_tier": "conservative",
        "mcp_profile": mcp_profile,
        "rtk_hooks": True,
        "graphify_ignores": [
            "graphify-out/",
            ".graphify/",
            "*.graph.json",
        ],
        "swarm_max_local_agents": conc["num_parallel"],
        "craft_anything": has_craft_json,
        "concise_output": get_concise_output_enabled(),
    }

    dst = os.path.abspath(os.path.expanduser(out_path)) if out_path else os.path.join(root, DEFAULT_PROFILE_FILENAME)
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(profile, f, indent=2)
        f.write("\n")

    return {"ok": True, "path": dst, "profile": profile}


def apply_workspace_profile(
    repo_dir: str = ".",
    profile_path: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Validates and applies a shareable tokenwhack.json workspace profile."""
    root = os.path.abspath(os.path.expanduser(repo_dir))
    if not os.path.isdir(root):
        return {"ok": False, "error": f"Directory not found: {root}"}

    src = os.path.abspath(os.path.expanduser(profile_path)) if profile_path else os.path.join(root, DEFAULT_PROFILE_FILENAME)
    if not os.path.isfile(src):
        return {"ok": False, "error": f"Workspace profile not found: {src}"}

    try:
        with open(src, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        return {"ok": False, "error": f"Invalid JSON in {src}: {exc}"}

    if not isinstance(data, dict):
        return {"ok": False, "error": "tokenwhack.json must be a JSON object."}

    validation_errors = _validate_shareable_profile(data)
    if validation_errors:
        return {
            "ok": False,
            "error": "Rejected unsafe tokenwhack.json profile.",
            "validation_errors": validation_errors,
        }

    routing_profile = str(data.get("routing_profile") or "balanced").lower()
    if routing_profile not in ROUTING_PROFILES:
        routing_profile = "balanced"

    mcp_profile = str(data.get("mcp_profile") or "dev").lower()
    if mcp_profile not in MCP_PROFILES:
        return {"ok": False, "error": f"Unknown mcp_profile '{mcp_profile}' in {src}"}

    actions: List[str] = []
    if not dry_run:
        set_routing_profile(routing_profile)
    actions.append(f"{'Would set' if dry_run else 'Set'} routing profile: {routing_profile}")

    concise_val = data.get("concise_output") if isinstance(data.get("concise_output"), bool) else None
    if concise_val is not None and not dry_run:
        set_concise_output_enabled(concise_val)

    init_report = init_project(
        root,
        skip_graphify=True,
        dry_run=dry_run,
        routing_profile=routing_profile,
        concise_output=concise_val,
    )
    actions.append(
        f"{'Would update' if dry_run else 'Updated'} repo rules/ignores "
        f"(created={len(init_report['created'])}, updated={len(init_report['updated'])})"
    )

    mcp_res = apply_mcp_profile(mcp_profile, dry_run=dry_run)
    actions.append(
        f"{'Would apply' if dry_run else 'Applied'} MCP profile '{mcp_profile}' "
        f"(configs={len(mcp_res.get('updated_configs') or [])})"
    )

    return {
        "ok": True,
        "dry_run": dry_run,
        "profile_path": src,
        "routing_profile": routing_profile,
        "mcp_profile": mcp_profile,
        "actions": actions,
        "init_report": init_report,
        "mcp_result": mcp_res,
    }
