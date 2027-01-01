"""Declarative IDE registry loader with optional cached remote refresh."""
from __future__ import annotations


import json
import os
import time
import urllib.request
from typing import Any, Dict, List

IDE_REGISTRY_CACHE_PATH = os.path.expanduser("~/.tokencraft/ide_registry_cache.json")
IDE_REGISTRY_CACHE_TTL_SECONDS = 7 * 24 * 3600
BUNDLED_IDE_REGISTRY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ide_registry.json")
REMOTE_IDE_REGISTRY_URL = "https://raw.githubusercontent.com/TheronSmash/TokenCraft/master/tokencraft/ide_registry.json"


def load_ide_registry(allow_remote: bool = False) -> Dict[str, Any]:
    """Loads editor wiring metadata from fresh local cache, optional remote refresh, or bundled JSON."""
    if not allow_remote and os.path.exists(IDE_REGISTRY_CACHE_PATH):
        try:
            age = time.time() - os.path.getmtime(IDE_REGISTRY_CACHE_PATH)
            if age < IDE_REGISTRY_CACHE_TTL_SECONDS:
                with open(IDE_REGISTRY_CACHE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict) and data.get("editors"):
                        return data
        except Exception:
            pass

    if allow_remote:
        try:
            req = urllib.request.Request(
                REMOTE_IDE_REGISTRY_URL,
                headers={"User-Agent": "TokenCraft/ide-registry"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                if isinstance(data, dict) and data.get("editors"):
                    os.makedirs(os.path.dirname(IDE_REGISTRY_CACHE_PATH), exist_ok=True)
                    with open(IDE_REGISTRY_CACHE_PATH, "w", encoding="utf-8") as f:
                        f.write(raw)
                    return data
        except Exception:
            pass

    with open(BUNDLED_IDE_REGISTRY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def detect_installed_ides(allow_remote: bool = False) -> List[Dict[str, Any]]:
    """Returns installed editors discovered from the declarative IDE registry."""
    registry = load_ide_registry(allow_remote=allow_remote)
    found: List[Dict[str, Any]] = []
    for entry in registry.get("editors") or []:
        paths = entry.get("detect_paths") or []
        installed = any(os.path.exists(os.path.expanduser(p)) for p in paths)
        if installed:
            found.append(entry)
    return found
