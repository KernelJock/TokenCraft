"""TokenWhack Environment Setup & Local GitHub Repo Scanner."""
from __future__ import annotations


import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from tokenwhack.backup import snapshot_file

from tokenwhack.doctor import (
    check_agy_local,
    check_craft_anything,
    check_hardware,
    check_hybrid_stack,
    check_mlx_lm,
    check_ollama,
    check_search_tools,
)
from tokenwhack.migration import get_env_with_legacy
from tokenwhack.routing_profiles import (
    ROUTING_PROFILES,
    detect_llmfit,
    load_config,
    save_config,
    upsert_routing_section,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
TOOLS_CATALOG_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "tools_catalog.json")


def load_tools_catalog() -> Dict[str, Any]:
    """Loads the declarative end-user help catalog (tools_catalog.json)."""
    if not os.path.exists(TOOLS_CATALOG_PATH):
        return {"docs_base_url": "https://theronsmash.github.io/TokenWhack/docs/", "tools": {}}
    try:
        with open(TOOLS_CATALOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {"docs_base_url": "https://theronsmash.github.io/TokenWhack/docs/", "tools": {}}
    except Exception:
        return {"docs_base_url": "https://theronsmash.github.io/TokenWhack/docs/", "tools": {}}

DEFAULT_SCAN_ROOTS = [
    os.path.expanduser("~/Documents/Developer"),
    os.path.expanduser("~/Developer"),
    os.path.expanduser("~/Projects"),
    os.path.expanduser("~/GitHub"),
    os.path.expanduser("~/Code"),
    os.path.expanduser("~/src"),
]

SKIP_DIRS = {
    ".git",
    "node_modules",
    "target",
    ".venv",
    "venv",
    "dist",
    "build",
    ".build",
    "__pycache__",
    ".next",
    "Pods",
}

OLLAMA_ENV_BLOCK_START = "# >>> TokenWhack Ollama Metal Optimization >>>"
OLLAMA_ENV_BLOCK_END = "# <<< TokenWhack Ollama Metal Optimization <<<"
LEGACY_OLLAMA_ENV_BLOCK_START = "# >>> TokenCraft Ollama Metal Optimization >>>"
LEGACY_OLLAMA_ENV_BLOCK_END = "# <<< TokenCraft Ollama Metal Optimization <<<"

CHECKPOINT_REF_PREFIX = "refs/tokenwhack/checkpoints/"
LEGACY_CHECKPOINT_REF_PREFIX = "refs/tokencraft/checkpoints/"


_EMBEDDING_MODEL_PREFIXES = ("nomic-embed-text", "snowflake-arctic-embed", "bge-m3")

_MCP_EDITOR_TARGETS = {
    "antigravity": (".gemini/config/mcp_config.json", "mcpServers"),
    "claude_code": (".claude.json", "mcpServers"),
    "cursor": (".cursor/mcp.json", "mcpServers"),
    "windsurf": (".codeium/windsurf/mcp_config.json", "mcpServers"),
    "zed": (".config/zed/settings.json", "context_servers"),
}

MCP_PROFILES: Dict[str, List[str]] = {
    "minimal": ["tokenwhack", "graphify", "context-mode"],
    "dev": ["tokenwhack", "graphify", "context-mode", "github", "linear", "supabase", "cloudflare"],
    "debug": ["tokenwhack", "graphify", "context-mode", "chrome-devtools", "playwright", "sentry"],
    "browser": ["tokenwhack", "graphify", "context-mode", "chrome-devtools", "playwright", "figma"],
}


def apply_mcp_profile(
    profile_name: str,
    editor: Optional[str] = None,
    home_dir: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Enables/disables MCP server groups per task profile without deleting entries."""
    pid = profile_name.lower().strip()
    if pid not in MCP_PROFILES:
        return {
            "ok": False,
            "error": f"Unknown MCP profile '{profile_name}'. Choose one of: {', '.join(MCP_PROFILES)}",
        }
    allow_keywords = MCP_PROFILES[pid]
    home = home_dir or os.path.expanduser("~")
    targets = (
        {editor.lower().strip(): _MCP_EDITOR_TARGETS[editor.lower().strip()]}
        if editor and editor.lower().strip() in _MCP_EDITOR_TARGETS
        else _MCP_EDITOR_TARGETS
    )

    updated_configs: List[str] = []
    enabled: List[str] = []
    disabled: List[str] = []

    for ed_id, (rel_path, section_key) in targets.items():
        cfg_path = os.path.join(home, rel_path)
        if not os.path.exists(cfg_path):
            continue
        data = _load_json_dict(cfg_path)
        servers = data.get(section_key)
        if not isinstance(servers, dict):
            continue
        changed = False
        for srv_name, entry in servers.items():
            if not isinstance(entry, dict):
                continue
            low = str(srv_name).lower()
            should_enable = any(kw in low for kw in allow_keywords)
            desired_disabled = not should_enable
            if entry.get("disabled") is not desired_disabled:
                entry["disabled"] = desired_disabled
                changed = True
            label = f"{ed_id}:{srv_name}"
            if should_enable:
                enabled.append(label)
            else:
                disabled.append(label)
        if changed:
            if not dry_run:
                _write_json_dict(cfg_path, data)
            updated_configs.append(cfg_path)

    if not dry_run:
        cfg_path_override = os.path.join(home, ".tokenwhack", "config.json") if home_dir else None
        cfg = load_config(config_path=cfg_path_override)
        cfg["active_mcp_profile"] = pid
        save_config(cfg, config_path=cfg_path_override)

    return {
        "ok": True,
        "profile": pid,
        "dry_run": dry_run,
        "updated_configs": updated_configs,
        "enabled": enabled,
        "disabled": disabled,
    }


def _is_local_embeddings_configured(ollama_info: Dict[str, Any]) -> bool:
    for m in ollama_info.get("models", []) or []:
        name = str(m.get("name") or "").lower()
        if any(name.startswith(prefix) for prefix in _EMBEDDING_MODEL_PREFIXES):
            return True
    return False


def toggle_mcp_server(
    editor: str,
    server_name: str,
    disabled: bool,
    home_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Non-destructively sets disabled=True/False on a single MCP server entry for an editor."""
    key_tuple = _MCP_EDITOR_TARGETS.get(editor.lower().strip())
    if not key_tuple:
        return {
            "ok": False,
            "error": f"Unknown editor '{editor}'. Expected one of: {', '.join(sorted(_MCP_EDITOR_TARGETS))}",
        }
    rel_path, section_key = key_tuple
    home = home_dir or os.path.expanduser("~")
    path = os.path.join(home, rel_path)
    if not os.path.exists(path):
        return {"ok": False, "error": f"Config file not found: {path}"}

    data = _load_json_dict(path)
    servers = data.get(section_key)
    if not isinstance(servers, dict) or server_name not in servers:
        return {"ok": False, "error": f"MCP server '{server_name}' not found in {path}"}

    entry = servers[server_name]
    if not isinstance(entry, dict):
        return {"ok": False, "error": f"MCP server '{server_name}' has unexpected entry format."}

    entry["disabled"] = bool(disabled)
    _write_json_dict(path, data)
    return {
        "ok": True,
        "editor": editor.lower().strip(),
        "server": server_name,
        "disabled": bool(disabled),
        "config_path": path,
    }


def _recommended_profile(ram_gb: float) -> Dict[str, Any]:
    if ram_gb >= 48:
        return {"base_model": "gemma4:26b-a4b-it-qat", "model": "gemma4-26b-32k:latest", "ctx": 32768, "tier": "48GB+"}
    if ram_gb >= 24:
        return {"base_model": "gemma4:26b-a4b-it-qat", "model": "gemma4-26b-24k:latest", "ctx": 24576, "tier": "24GB"}
    return {"base_model": "gemma4:latest", "model": "gemma4-9b-16k:latest", "ctx": 16384, "tier": "16GB"}


def inspect_setup_targets() -> Dict[str, Any]:
    """Returns status of all selectable setup/deployment targets, flagging what isn't configured."""
    hw = check_hardware()
    ollama = check_ollama()
    agy = check_agy_local()
    hybrid = check_hybrid_stack(include_mem_sample=False)
    profile = _recommended_profile(hw.get("ram_gb", 24.0))

    # 1. Ollama Metal Env
    ollama_env = hybrid.get("ollama_env", {})
    env_ok = (
        ollama_env.get("OLLAMA_FLASH_ATTENTION") == "1"
        and ollama_env.get("OLLAMA_KV_CACHE_TYPE") == "q8_0"
    )

    # 2. agy-local + tokenwhack CLI
    cli_link = os.path.expanduser("~/.local/bin/tokenwhack")
    cli_ok = agy.get("exists") and agy.get("executable") and os.path.exists(cli_link)

    # 3. Antigravity plugin
    agy_plugin_dir = os.path.expanduser("~/.gemini/config/plugins/tokenwhack")
    agy_ok = (
        os.path.exists(os.path.join(agy_plugin_dir, "plugin.json"))
        and os.path.exists(os.path.join(agy_plugin_dir, "mcp_config.json"))
        and os.path.exists(os.path.join(agy_plugin_dir, "skills", "tokenwhack", "SKILL.md"))
    )

    # 4. OpenCode plugin + config
    oc = hybrid.get("opencode", {})
    oc_ok = bool(oc.get("config_exists") and oc.get("telemetry_plugin"))

    # 5. Zed config
    zed = hybrid.get("zed", {})
    zed_ok = bool(zed.get("config_exists") and zed.get("default_provider") == "ollama" and zed.get("graphify_mcp"))

    # 6. VS Code extension
    vscode_ext_dir = os.path.expanduser("~/.vscode/extensions")
    vscode_installed = False
    if os.path.isdir(vscode_ext_dir):
        vscode_installed = any("tokenwhack" in name.lower() for name in os.listdir(vscode_ext_dir))
    vscode_cli = shutil.which("code") is not None

    # 7. RTK
    rtk = hybrid.get("rtk", {})
    rtk_ok = bool(rtk.get("installed") and (rtk.get("antigravity_hook") or rtk.get("opencode_plugin")))

    # 8. Graphify across all IDEs
    graphify = hybrid.get("graphify", {})
    graphify_ok = bool(
        graphify.get("installed")
        and graphify.get("mcp_installed")
        and graphify.get("antigravity_mcp")
        and graphify.get("zed_mcp")
    )

    # 9. Calibrated Ollama Model Alias
    installed_names = {m.get("name", "") for m in ollama.get("models", [])}
    model_ok = profile["model"] in installed_names or profile["model"].split(":")[0] in {
        n.split(":")[0] for n in installed_names
    }

    # 10. Global User Rules (~/.gemini/GEMINI.md & ~/.claude/CLAUDE.md)
    global_gemini = os.path.expanduser("~/.gemini/GEMINI.md")
    global_rules_ok = False
    if os.path.exists(global_gemini):
        try:
            with open(global_gemini, "r", encoding="utf-8", errors="ignore") as f:
                global_rules_ok = "TokenWhack Local-First Routing" in f.read()
        except OSError:
            pass

    # 11. Claude Code MCP (~/.claude.json)
    claude_json = _load_json_dict(os.path.expanduser("~/.claude.json"))
    claude_mcp_ok = "tokenwhack" in (claude_json.get("mcpServers") or {})

    # 12. Cursor & Windsurf MCP
    cursor_mcp = _load_json_dict(os.path.expanduser("~/.cursor/mcp.json"))
    ws_mcp = _load_json_dict(os.path.expanduser("~/.codeium/windsurf/mcp_config.json"))
    has_cursor = os.path.isdir("/Applications/Cursor.app") or os.path.isdir(os.path.expanduser("~/.cursor"))
    has_windsurf = os.path.isdir("/Applications/Windsurf.app") or os.path.isdir(os.path.expanduser("~/.codeium/windsurf"))
    cursor_ws_ok = (not has_cursor or "tokenwhack" in (cursor_mcp.get("mcpServers") or {})) and (
        not has_windsurf or "tokenwhack" in (ws_mcp.get("mcpServers") or {})
    ) and (has_cursor or has_windsurf)

    # 13. Continue.dev (JetBrains & VS Code local Ollama)
    continue_yaml = os.path.expanduser("~/.continue/config.yaml")
    continue_ok = os.path.exists(continue_yaml) and "ollama" in open(continue_yaml, "r", encoding="utf-8", errors="ignore").read().lower() if os.path.exists(continue_yaml) else False

    targets = [
        {
            "id": "ollama_env",
            "title": "Ollama Metal & KV-Cache Env",
            "description": f"Sets launchctl + ~/.zshrc env (FlashAttention, q8_0 KV cache, {profile['ctx']} ctx)",
            "configured": env_ok,
            "recommended": True,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "ollama_model",
            "title": f"Calibrated Model ({profile['model']})",
            "description": f"Pulls {profile['base_model']} & creates {profile['ctx']} ctx alias for {profile['tier']} Mac",
            "configured": model_ok,
            "recommended": bool(ollama.get("running")),
            "can_auto_deploy": bool(shutil.which("ollama")),
            "manual_hint": None if shutil.which("ollama") else "brew install ollama",
        },
        {
            "id": "cli_tools",
            "title": "TokenWhack CLI & agy-local",
            "description": "Installs ~/.local/bin/agy-local runner & links ~/.local/bin/tokenwhack",
            "configured": bool(cli_ok),
            "recommended": True,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "antigravity",
            "title": "Antigravity Plugin & MCP",
            "description": "Deploys ~/.gemini/config/plugins/tokenwhack (plugin, MCP server, /tokenwhack skill)",
            "configured": agy_ok,
            "recommended": True,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "opencode",
            "title": "OpenCode Local + Telemetry",
            "description": "Links opencode-tokenwhack.js plugin & configures local Ollama in ~/.config/opencode/opencode.json",
            "configured": oc_ok,
            "recommended": bool(oc.get("installed")),
            "can_auto_deploy": True,
            "manual_hint": None if oc.get("installed") else "brew install anomalyco/tap/opencode-v2",
        },
        {
            "id": "zed",
            "title": "Zed Ollama & Graphify MCP",
            "description": "Configures Ollama provider & Graphify context server in ~/.config/zed/settings.json",
            "configured": zed_ok,
            "recommended": os.path.isdir(os.path.expanduser("~/.config/zed")) or os.path.isdir("/Applications/Zed.app"),
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "vscode",
            "title": "VS Code Extension",
            "description": "Symlinks/installs extensions/vscode into ~/.vscode/extensions/tokenwhack",
            "configured": vscode_installed,
            "recommended": vscode_cli or os.path.isdir(os.path.expanduser("~/.vscode")),
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "rtk",
            "title": "RTK CLI Compression",
            "description": "Compresses noisy CLI output (git/cargo/pytest) before it hits LLM context",
            "configured": rtk_ok,
            "recommended": True,
            "can_auto_deploy": bool(rtk.get("installed")),
            "manual_hint": None if rtk.get("installed") else "brew install rtk-ai/tap/rtk && rtk init -g",
        },
        {
            "id": "graphify",
            "title": "Graphify Code Graph MCP",
            "description": "Wires graphify-mcp across Antigravity, Zed, Claude Code, Cursor & Windsurf",
            "configured": graphify_ok,
            "recommended": True,
            "can_auto_deploy": bool(graphify.get("mcp_installed")),
            "manual_hint": None if graphify_ok else 'uv tool install "graphifyy[mcp]"',
        },
        {
            "id": "global_rules",
            "title": "Global User Routing Rules",
            "description": "Adds local-first routing & hygiene to ~/.gemini/GEMINI.md and ~/.claude/CLAUDE.md",
            "configured": global_rules_ok,
            "recommended": True,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "claude_code",
            "title": "Claude Code MCP Server",
            "description": "Registers tokenwhack MCP server in ~/.claude.json for Claude Code",
            "configured": claude_mcp_ok,
            "recommended": os.path.isdir(os.path.expanduser("~/.claude")) or shutil.which("claude") is not None,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "cursor_windsurf",
            "title": "Cursor & Windsurf MCP",
            "description": "Registers tokenwhack MCP in ~/.cursor/mcp.json & ~/.codeium/windsurf/mcp_config.json",
            "configured": cursor_ws_ok,
            "recommended": has_cursor or has_windsurf,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "continue_dev",
            "title": "Continue.dev (JetBrains / VS Code)",
            "description": "Configures local Ollama in ~/.continue/config.yaml for IntelliJ, RustRover & VS Code",
            "configured": continue_ok,
            "recommended": os.path.isdir(os.path.expanduser("~/.continue")),
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "llmfit",
            "title": "llmfit Coding Model Advisor",
            "description": "Recommends Apple Silicon coding LLMs & context ceilings for your Unified Memory",
            "configured": bool(detect_llmfit()["installed"]),
            "recommended": True,
            "can_auto_deploy": False,
            "manual_hint": None if detect_llmfit()["installed"] else "brew install llmfit",
        },
        {
            "id": "search_tools",
            "title": "Structural Search (ast-grep, rg, fd)",
            "description": "Fast AST & text search so agents locate symbols in 1 call instead of reading full files",
            "configured": bool(check_search_tools()["all_installed"]),
            "recommended": True,
            "can_auto_deploy": False,
            "manual_hint": None if check_search_tools()["all_installed"] else "brew install " + " ".join(check_search_tools()["missing"]),
        },
        {
            "id": "mlx_lm",
            "title": "Apple MLX Runtime (mlx-lm)",
            "description": "Native Apple Silicon inference server alongside Ollama & LM Studio",
            "configured": bool(check_mlx_lm()["installed"]),
            "recommended": bool(hw.get("is_apple_silicon")),
            "can_auto_deploy": False,
            "manual_hint": None if check_mlx_lm()["installed"] else ("uv tool install mlx-lm" if shutil.which("uv") else "pipx install mlx-lm"),
        },
        {
            "id": "safety_guard",
            "title": "Safety Guard Hook (PreToolUse)",
            "description": "Blocks rm -rf ~, git push --force, git reset --hard & DROP DATABASE",
            "configured": _is_safety_guard_configured(),
            "recommended": True,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
        {
            "id": "context_mode",
            "title": "Context Mode MCP (Tool Output Diet)",
            "description": "Sandboxes large MCP & web payloads in local SQLite so raw JSON/HTML never chokes context",
            "configured": _is_context_mode_configured(),
            "recommended": False,
            "can_auto_deploy": bool(shutil.which("npx")),
            "manual_hint": None if shutil.which("npx") else "brew install node",
        },
        {
            "id": "local_embeddings",
            "title": "Local Embeddings (nomic-embed-text)",
            "description": "Tiny local helper model (~275 MB) that indexes your code on your Mac for free without slowing down your main coding AI",
            "configured": _is_local_embeddings_configured(ollama),
            "recommended": bool(ollama.get("running")),
            "can_auto_deploy": bool(shutil.which("ollama")),
            "manual_hint": None if shutil.which("ollama") else "brew install ollama && ollama pull nomic-embed-text",
        },
        {
            "id": "otel_receiver",
            "title": "Live Usage Tracking (OpenTelemetry)",
            "description": "Captures Claude Code, Codex & subagent usage on your Mac — stays accurate after editor updates.",
            "configured": bool((hybrid.get("otel_receiver") or {}).get("enabled")),
            "recommended": True,
            "can_auto_deploy": True,
            "manual_hint": None,
        },
    ]

    ca = check_craft_anything()
    if ca.get("detected"):
        bundled = ca.get("bundled_cli_path")
        cli_linked = bool(ca.get("cli_linked"))
        if bundled and not cli_linked:
            ca_desc = "Links bundled craft-anything-cli from ArtCraft / Craft Anything into ~/.local/bin"
            ca_auto = True
            ca_hint = None
        else:
            ca_desc = "Headless Study → Build → Check workbench; uses --strict-mcp-config (isolates MCP unless bridged)"
            ca_auto = False
            ca_hint = (
                None
                if cli_linked
                else (
                    "cargo install --git https://github.com/storytold/craft-anything craft-anything-cli"
                    if shutil.which("cargo")
                    else "open https://github.com/storytold/craft-anything/releases/latest"
                )
            )
        targets.append({
            "id": "craft_anything",
            "title": "Craft Anything CLI",
            "description": ca_desc,
            "configured": cli_linked,
            "recommended": True,
            "can_auto_deploy": ca_auto,
            "manual_hint": ca_hint,
        })

    catalog = load_tools_catalog()
    docs_base = str(catalog.get("docs_base_url") or "https://theronsmash.github.io/TokenWhack/docs/")
    tools_meta = catalog.get("tools") if isinstance(catalog.get("tools"), dict) else {}
    for t in targets:
        meta = tools_meta.get(t["id"])
        if isinstance(meta, dict):
            slug = str(meta.get("slug") or t["id"])
            t["help"] = {
                "what_it_does": str(meta.get("what_it_does") or ""),
                "why_it_saves": str(meta.get("why_it_saves") or ""),
                "how_wired": str(meta.get("how_wired") or ""),
                "docs_url": f"{docs_base}#{slug}",
            }

    unconfigured_count = sum(1 for t in targets if not t["configured"])
    return {
        "hardware": hw,
        "recommended_profile": profile,
        "unconfigured_count": unconfigured_count,
        "targets": targets,
    }


def _backup_file(path: str):
    if os.path.exists(path):
        shutil.copy2(path, f"{path}.bak")
        try:
            snapshot_file(path)
        except Exception:
            pass


def _load_json_dict(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json_dict(path: str, data: Dict[str, Any]):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _backup_file(path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def apply_setup(targets: List[str], dry_run: bool = False) -> Dict[str, Any]:
    """Deploys selected TokenWhack integrations and environment settings."""
    hw = check_hardware()
    profile = _recommended_profile(hw.get("ram_gb", 24.0))
    applied: List[Dict[str, str]] = []
    skipped: List[Dict[str, str]] = []
    manual_commands: List[str] = []

    for target in targets:
        if target == "ollama_env":
            from tokenwhack.routing_profiles import recommended_ollama_concurrency, recommended_ollama_keep_alive
            ram_gb = float(hw.get("ram_gb") or 24.0)
            conc = recommended_ollama_concurrency(ram_gb)
            keep_alive = recommended_ollama_keep_alive(ram_gb)["keep_alive"]
            env_vars = {
                "OLLAMA_FLASH_ATTENTION": "1",
                "OLLAMA_KV_CACHE_TYPE": "q8_0",
                "OLLAMA_MAX_LOADED_MODELS": "1",
                "OLLAMA_KEEP_ALIVE": keep_alive,
                "OLLAMA_CONTEXT_LENGTH": str(profile["ctx"]),
                # Override Ollama 0.40.17+ MLX auto-slot scaling; max_queue bounds scheduling backlog
                "OLLAMA_NUM_PARALLEL": str(conc["num_parallel"]),
                "OLLAMA_MAX_QUEUE": str(conc["max_queue"]),
            }
            zshrc = os.path.expanduser("~/.zshrc")
            if not dry_run:
                if platform.system() == "Darwin":
                    for k, v in env_vars.items():
                        subprocess.run(["launchctl", "setenv", k, v], check=False)
                existing = ""
                if os.path.exists(zshrc):
                    with open(zshrc, "r", encoding="utf-8") as f:
                        existing = f.read()
                block_body = OLLAMA_ENV_BLOCK_START + "\n"
                for k, v in env_vars.items():
                    block_body += f'export {k}="{v}"\n'
                block_body += OLLAMA_ENV_BLOCK_END
                if LEGACY_OLLAMA_ENV_BLOCK_START in existing and LEGACY_OLLAMA_ENV_BLOCK_END in existing:
                    _backup_file(zshrc)
                    pat = re.compile(
                        re.escape(LEGACY_OLLAMA_ENV_BLOCK_START) + r".*?" + re.escape(LEGACY_OLLAMA_ENV_BLOCK_END),
                        re.DOTALL,
                    )
                    updated_zshrc = pat.sub(block_body, existing, count=1)
                    with open(zshrc, "w", encoding="utf-8") as f:
                        f.write(updated_zshrc)
                elif OLLAMA_ENV_BLOCK_START not in existing:
                    with open(zshrc, "a", encoding="utf-8") as f:
                        f.write("\n" + block_body + "\n")
            applied.append({
                "target": "ollama_env",
                "detail": (
                    f"Configured launchctl & ~/.zshrc ({profile['ctx']} ctx, q8_0 KV, FlashAttention, "
                    f"OLLAMA_KEEP_ALIVE={keep_alive}, OLLAMA_NUM_PARALLEL={conc['num_parallel']}, OLLAMA_MAX_QUEUE={conc['max_queue']})"
                ),
            })

        elif target == "ollama_model":
            ollama_bin = shutil.which("ollama")
            if not ollama_bin:
                skipped.append({"target": "ollama_model", "reason": "ollama binary not found"})
                manual_commands.append("brew install ollama")
            else:
                if not dry_run:
                    import tempfile
                    ollama_info = check_ollama()
                    installed = {m.get("name", "") for m in ollama_info.get("models", [])}
                    if profile["base_model"] not in installed:
                        subprocess.run([ollama_bin, "pull", profile["base_model"]], check=False)
                    with tempfile.NamedTemporaryFile("w", suffix=".Modelfile", delete=False) as mf:
                        mf.write(f"FROM {profile['base_model']}\nPARAMETER num_ctx {profile['ctx']}\n")
                        mf_path = mf.name
                    try:
                        subprocess.run([ollama_bin, "create", profile["model"], "-f", mf_path], check=False)
                    finally:
                        if os.path.exists(mf_path):
                            os.remove(mf_path)
                applied.append({
                    "target": "ollama_model",
                    "detail": f"Calibrated {profile['model']} ({profile['ctx']} ctx) from {profile['base_model']}",
                })

        elif target == "cli_tools":
            local_bin = os.path.expanduser("~/.local/bin")
            cli_src = os.path.join(REPO_ROOT, "bin", "tokenwhack")
            cli_dst = os.path.join(local_bin, "tokenwhack")
            agy_src = os.path.join(REPO_ROOT, "templates", "agy-local")
            agy_dst = os.path.join(local_bin, "agy-local")
            if not dry_run:
                os.makedirs(local_bin, exist_ok=True)
                if os.path.exists(cli_src):
                    if os.path.islink(cli_dst) or os.path.exists(cli_dst):
                        if os.path.realpath(cli_dst) != os.path.realpath(cli_src):
                            os.remove(cli_dst)
                            os.symlink(cli_src, cli_dst)
                    else:
                        os.symlink(cli_src, cli_dst)
                if os.path.exists(agy_src) and not os.path.exists(agy_dst):
                    shutil.copy2(agy_src, agy_dst)
                    os.chmod(agy_dst, 0o755)
            applied.append({"target": "cli_tools", "detail": f"Installed {agy_dst} & linked {cli_dst}"})

        elif target == "antigravity":
            plugin_dir = os.path.expanduser("~/.gemini/config/plugins/tokenwhack")
            skill_dir = os.path.join(plugin_dir, "skills", "tokenwhack")
            if not dry_run:
                os.makedirs(skill_dir, exist_ok=True)
                plugin_json = {
                    "name": "tokenwhack",
                    "displayName": "TokenWhack",
                    "version": "0.8.1",
                    "description": "Local-first AI token telemetry cockpit, gauge dashboard, and hardware calibration doctor.",
                    "author": "TokenWhack",
                    "skills": ["skills/tokenwhack"],
                    "mcpServers": ["tokenwhack"],
                }
                mcp_cfg = {
                    "mcpServers": {
                        "tokenwhack": {
                            "command": "python3",
                            "args": [os.path.join(REPO_ROOT, "tokenwhack", "mcp_server.py")],
                        }
                    }
                }
                with open(os.path.join(plugin_dir, "plugin.json"), "w", encoding="utf-8") as f:
                    json.dump(plugin_json, f, indent=2)
                with open(os.path.join(plugin_dir, "mcp_config.json"), "w", encoding="utf-8") as f:
                    json.dump(mcp_cfg, f, indent=2)
                hooks_cfg = {
                    "tokenwhack-local-routing": {
                        "enabled": True,
                        "PostToolUse": [
                            {
                                "matcher": "run_command",
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": f"python3 {os.path.join(REPO_ROOT, 'tokenwhack', 'routing_hook.py')}",
                                        "timeout": 5,
                                    }
                                ],
                            }
                        ],
                    }
                }
                with open(os.path.join(plugin_dir, "hooks.json"), "w", encoding="utf-8") as f:
                    json.dump(hooks_cfg, f, indent=2)
                skill_md_path = os.path.join(skill_dir, "SKILL.md")
                if not os.path.exists(skill_md_path):
                    with open(skill_md_path, "w", encoding="utf-8") as f:
                        f.write(
                            "---\nname: tokenwhack\n"
                            "description: Audit AI token usage, inspect context cache efficiency, render interactive SVG gauge dashboards, and diagnose local hardware limits with tokenwhack doctor.\n"
                            "---\n\nRun `tokenwhack audit` or call `tokenwhack_render_dashboard`.\n"
                        )
            applied.append({"target": "antigravity", "detail": f"Deployed Antigravity plugin to {plugin_dir}"})

        elif target == "opencode":
            oc_dir = os.path.expanduser("~/.config/opencode")
            plugins_dir = os.path.join(oc_dir, "plugins")
            src_plugin = os.path.join(REPO_ROOT, "integrations", "opencode-tokenwhack", "index.js")
            dst_plugin = os.path.join(plugins_dir, "opencode-tokenwhack.js")
            oc_json_path = os.path.join(oc_dir, "opencode.json")
            if not dry_run:
                os.makedirs(plugins_dir, exist_ok=True)
                if os.path.exists(src_plugin):
                    if os.path.islink(dst_plugin) or os.path.exists(dst_plugin):
                        os.remove(dst_plugin)
                    os.symlink(src_plugin, dst_plugin)
                cfg = _load_json_dict(oc_json_path)
                cfg.setdefault("provider", {})
                if isinstance(cfg["provider"], dict) and "ollama" not in cfg["provider"]:
                    cfg["provider"]["ollama"] = {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "http://127.0.0.1:11434/v1"},
                        "models": {profile["model"]: {"name": profile["model"]}},
                    }
                cfg.setdefault("model", f"ollama/{profile['model']}")
                _write_json_dict(oc_json_path, cfg)
            applied.append({"target": "opencode", "detail": "Wired opencode-tokenwhack.js and local Ollama in opencode.json"})

        elif target == "zed":
            zed_path = os.path.expanduser("~/.config/zed/settings.json")
            if not dry_run:
                cfg = _load_json_dict(zed_path)
                lm = cfg.setdefault("language_models", {})
                if isinstance(lm, dict):
                    ollama_cfg = lm.setdefault("ollama", {})
                    if isinstance(ollama_cfg, dict):
                        ollama_cfg.setdefault("api_url", "http://127.0.0.1:11434")
                ctx_srv = cfg.setdefault("context_servers", {})
                graphify_mcp = shutil.which("graphify-mcp") or os.path.expanduser("~/.local/bin/graphify-mcp")
                if isinstance(ctx_srv, dict) and os.path.exists(graphify_mcp) and "graphify" not in ctx_srv:
                    ctx_srv["graphify"] = {"command": graphify_mcp, "args": []}
                _write_json_dict(zed_path, cfg)
            applied.append({"target": "zed", "detail": "Updated ~/.config/zed/settings.json with Ollama & Graphify MCP"})

        elif target == "vscode":
            ext_src = os.path.join(REPO_ROOT, "extensions", "vscode")
            ext_dst = os.path.expanduser("~/.vscode/extensions/tokenwhack-vscode")
            if os.path.isdir(ext_src):
                if not dry_run:
                    os.makedirs(os.path.dirname(ext_dst), exist_ok=True)
                    if os.path.islink(ext_dst) or os.path.exists(ext_dst):
                        if os.path.islink(ext_dst):
                            os.remove(ext_dst)
                    if not os.path.exists(ext_dst):
                        os.symlink(ext_src, ext_dst)
                applied.append({"target": "vscode", "detail": f"Linked {ext_dst} -> {ext_src}"})
            else:
                skipped.append({"target": "vscode", "reason": "extensions/vscode directory not found"})

        elif target == "rtk":
            rtk_bin = shutil.which("rtk")
            if rtk_bin:
                if not dry_run:
                    subprocess.run([rtk_bin, "init", "-g"], check=False)
                applied.append({"target": "rtk", "detail": "Ran `rtk init -g`"})
            else:
                skipped.append({"target": "rtk", "reason": "rtk binary not installed"})
                manual_commands.append("brew install rtk-ai/tap/rtk && rtk init -g")

        elif target == "graphify":
            gf_mcp = shutil.which("graphify-mcp") or os.path.expanduser("~/.local/bin/graphify-mcp")
            if os.path.exists(gf_mcp):
                wired = []
                if not dry_run:
                    mcp_entry = {"command": gf_mcp, "args": []}
                    for label, p in [
                        ("Antigravity", os.path.expanduser("~/.gemini/config/mcp_config.json")),
                        ("Claude Code", os.path.expanduser("~/.claude.json")),
                        ("Cursor", os.path.expanduser("~/.cursor/mcp.json")),
                        ("Windsurf", os.path.expanduser("~/.codeium/windsurf/mcp_config.json")),
                    ]:
                        if os.path.isdir(os.path.dirname(p)) or label == "Antigravity":
                            cfg = _load_json_dict(p)
                            servers = cfg.setdefault("mcpServers", {})
                            if isinstance(servers, dict):
                                servers["graphify"] = mcp_entry
                            _write_json_dict(p, cfg)
                            wired.append(label)
                    zed_p = os.path.expanduser("~/.config/zed/settings.json")
                    if os.path.isdir(os.path.dirname(zed_p)):
                        zcfg = _load_json_dict(zed_p)
                        ctx = zcfg.setdefault("context_servers", {})
                        if isinstance(ctx, dict):
                            ctx["graphify"] = mcp_entry
                        _write_json_dict(zed_p, zcfg)
                        wired.append("Zed")
                applied.append({"target": "graphify", "detail": f"Wired graphify-mcp in {', '.join(wired) if wired else 'all IDEs'}"})
            else:
                skipped.append({"target": "graphify", "reason": "graphify-mcp not installed"})
                manual_commands.append('uv tool install "graphifyy[mcp]"')

        elif target == "global_rules":
            marker = "# >>> TokenWhack Local-First Routing >>>"
            end_marker = "# <<< TokenWhack Local-First Routing <<<"
            legacy_marker = "# >>> TokenCraft Local-First Routing >>>"
            legacy_end_marker = "# <<< TokenCraft Local-First Routing <<<"
            block_core = (
                f"{marker}\n"
                "## Local-First Routing (TokenWhack)\n"
                "- Delegate single-module edits, compiler/borrow-checker fixes, lint cleanup, and unit test loops (<=3 files with RTK + Graphify) to `~/.local/bin/agy-local --dir <target_dir> \"<scoped_task>\"`.\n"
                "- Never read `target/`, `node_modules/`, `Cargo.lock`, or `package-lock.json` in full; grep first and read narrow line ranges.\n"
                f"{end_marker}"
            )
            updated_files = []
            for path in (os.path.expanduser("~/.gemini/GEMINI.md"), os.path.expanduser("~/.claude/CLAUDE.md")):
                if not dry_run:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    existing = ""
                    if os.path.exists(path):
                        with open(path, "r", encoding="utf-8", errors="ignore") as f:
                            existing = f.read()
                    if legacy_marker in existing and legacy_end_marker in existing:
                        _backup_file(path)
                        pat = re.compile(re.escape(legacy_marker) + r".*?" + re.escape(legacy_end_marker), re.DOTALL)
                        new_txt = pat.sub(block_core, existing, count=1)
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(new_txt)
                        updated_files.append(os.path.basename(path))
                    elif marker not in existing:
                        with open(path, "a", encoding="utf-8") as f:
                            f.write("\n" + block_core + "\n")
                        updated_files.append(os.path.basename(path))
                else:
                    updated_files.append(os.path.basename(path))
            applied.append({
                "target": "global_rules",
                "detail": f"Configured global routing in {', '.join(updated_files) if updated_files else 'global files (already present)'}",
            })

        elif target == "claude_code":
            c_path = os.path.expanduser("~/.claude.json")
            if not dry_run:
                cfg = _load_json_dict(c_path)
                servers = cfg.setdefault("mcpServers", {})
                if isinstance(servers, dict):
                    servers["tokenwhack"] = {
                        "command": "python3",
                        "args": [os.path.join(REPO_ROOT, "tokenwhack", "mcp_server.py")],
                    }
                _write_json_dict(c_path, cfg)
            applied.append({"target": "claude_code", "detail": f"Registered tokenwhack MCP in {c_path}"})

        elif target == "cursor_windsurf":
            mcp_entry = {
                "command": "python3",
                "args": [os.path.join(REPO_ROOT, "tokenwhack", "mcp_server.py")],
            }
            paths = [
                os.path.expanduser("~/.cursor/mcp.json"),
                os.path.expanduser("~/.codeium/windsurf/mcp_config.json"),
            ]
            if not dry_run:
                for p in paths:
                    cfg = _load_json_dict(p)
                    servers = cfg.setdefault("mcpServers", {})
                    if isinstance(servers, dict):
                        servers["tokenwhack"] = mcp_entry
                    _write_json_dict(p, cfg)
            applied.append({"target": "cursor_windsurf", "detail": "Registered tokenwhack MCP for Cursor & Windsurf"})

        elif target == "continue_dev":
            cont_path = os.path.expanduser("~/.continue/config.yaml")
            if not dry_run:
                os.makedirs(os.path.dirname(cont_path), exist_ok=True)
                existing = ""
                if os.path.exists(cont_path):
                    with open(cont_path, "r", encoding="utf-8", errors="ignore") as f:
                        existing = f.read()
                if "ollama" not in existing.lower():
                    snippet = (
                        f"\nmodels:\n"
                        f"  - name: {profile['model']} (TokenWhack Local)\n"
                        f"    provider: ollama\n"
                        f"    model: {profile['model']}\n"
                        f"    apiBase: http://127.0.0.1:11434\n"
                    )
                    with open(cont_path, "a" if existing else "w", encoding="utf-8") as f:
                        if not existing:
                            f.write("name: TokenWhack Hybrid\nversion: 0.0.1\nschema: v1\n")
                        f.write(snippet)
            applied.append({"target": "continue_dev", "detail": f"Configured local Ollama in {cont_path}"})

        elif target == "safety_guard":
            hook_script = os.path.join(REPO_ROOT, "tokenwhack", "safety_hook.py")
            hook_cmd = f"python3 {hook_script}"
            wired_hosts: List[str] = []
            if not dry_run:
                # 1. Claude Code ~/.claude/settings.json
                claude_settings = os.path.expanduser("~/.claude/settings.json")
                cfg = _load_json_dict(claude_settings)
                hooks = cfg.setdefault("hooks", {})
                if isinstance(hooks, dict):
                    pre = hooks.setdefault("PreToolUse", [])
                    if isinstance(pre, list) and not any("safety_hook" in json.dumps(item) for item in pre):
                        pre.append({
                            "matcher": "Bash",
                            "hooks": [{"type": "command", "command": hook_cmd}],
                        })
                    _write_json_dict(claude_settings, cfg)
                    wired_hosts.append("Claude Code")
                # 2. Antigravity plugin hooks.json if plugin directory exists
                agy_hooks = os.path.expanduser("~/.gemini/config/plugins/tokenwhack/hooks/hooks.json")
                if os.path.isdir(os.path.dirname(os.path.dirname(agy_hooks))):
                    hcfg = _load_json_dict(agy_hooks)
                    ahooks = hcfg.setdefault("hooks", {})
                    if isinstance(ahooks, dict):
                        pre = ahooks.setdefault("PreToolUse", [])
                        if isinstance(pre, list) and not any("safety_hook" in json.dumps(item) for item in pre):
                            pre.append({
                                "matcher": "run_command",
                                "hooks": [{"type": "command", "command": hook_cmd}],
                            })
                        _write_json_dict(agy_hooks, hcfg)
                        wired_hosts.append("Antigravity")
            applied.append({
                "target": "safety_guard",
                "detail": f"Installed PreToolUse safety guard ({', '.join(wired_hosts) if wired_hosts else 'dry-run'})",
            })

        elif target == "context_mode":
            if not shutil.which("npx"):
                skipped.append({"target": "context_mode", "reason": "npx not installed (run `brew install node`)"})
                manual_commands.append("brew install node")
            else:
                mcp_entry = {"command": "npx", "args": ["-y", "context-mode"]}
                wired: List[str] = []
                if not dry_run:
                    for label, cfg_path, key in _CONTEXT_MODE_TARGETS:
                        expanded = os.path.expanduser(cfg_path)
                        if os.path.exists(expanded) or label == "Antigravity":
                            cfg = _load_json_dict(expanded)
                            servers = cfg.setdefault(key, {})
                            if isinstance(servers, dict) and "context-mode" not in servers:
                                servers["context-mode"] = mcp_entry
                                _write_json_dict(expanded, cfg)
                                wired.append(label)
                applied.append({
                    "target": "context_mode",
                    "detail": f"Registered context-mode MCP ({', '.join(wired) if wired else 'already configured / dry-run'})",
                })

        elif target == "local_embeddings":
            ollama_bin = shutil.which("ollama")
            allowed_embed = ("nomic-embed-text", "snowflake-arctic-embed2", "bge-m3")
            embed_model = (get_env_with_legacy("TOKENWHACK_EMBED_MODEL", "TOKENCRAFT_EMBED_MODEL", "nomic-embed-text") or "nomic-embed-text").strip()
            if embed_model not in allowed_embed:
                embed_model = "nomic-embed-text"
            if not ollama_bin:
                skipped.append({"target": "local_embeddings", "reason": "ollama binary not found"})
                manual_commands.append(f"brew install ollama && ollama pull {embed_model}")
            else:
                details = [f"{embed_model} (~275 MB)"]
                if not dry_run:
                    ollama_info = check_ollama()
                    if not _is_local_embeddings_configured(ollama_info):
                        subprocess.run([ollama_bin, "pull", embed_model], check=False)
                        details.append("pulled")
                    if platform.system() == "Darwin":
                        subprocess.run(["launchctl", "setenv", "OLLAMA_MAX_LOADED_MODELS", "2"], check=False)
                        details.append("pinned (OLLAMA_MAX_LOADED_MODELS=2)")
                    continue_yaml = os.path.expanduser("~/.continue/config.yaml")
                    if os.path.exists(continue_yaml):
                        with open(continue_yaml, "r", encoding="utf-8", errors="ignore") as cf:
                            ctext = cf.read()
                        if embed_model not in ctext:
                            _backup_file(continue_yaml)
                            embed_block = (
                                "\n# >>> TokenWhack Local Embeddings >>>\n"
                                "embeddingsProvider:\n"
                                "  provider: ollama\n"
                                f"  model: {embed_model}\n"
                                "# <<< TokenWhack Local Embeddings <<<\n"
                            )
                            with open(continue_yaml, "a", encoding="utf-8") as cf:
                                cf.write(embed_block)
                            details.append("wired Continue.dev")
                    oc_json_path = os.path.expanduser("~/.config/opencode/opencode.json")
                    if os.path.exists(oc_json_path):
                        oc_cfg = _load_json_dict(oc_json_path)
                        ollama_prov = oc_cfg.setdefault("provider", {}).setdefault("ollama", {})
                        models_map = ollama_prov.setdefault("models", {})
                        if isinstance(models_map, dict) and embed_model not in models_map:
                            models_map[embed_model] = {"name": f"{embed_model} (local embeddings)"}
                            _write_json_dict(oc_json_path, oc_cfg)
                            details.append("wired OpenCode")
                else:
                    details.append("dry-run")
                applied.append({
                    "target": "local_embeddings",
                    "detail": f"Local embedding offload: {', '.join(details)}",
                })

        elif target == "craft_anything":
            ca = check_craft_anything()
            bundled = ca.get("bundled_cli_path")
            dst_link = os.path.expanduser("~/.local/bin/craft-anything-cli")
            if not ca.get("detected"):
                skipped.append({"target": "craft_anything", "reason": "ArtCraft / Craft Anything not installed"})
            elif ca.get("cli_linked"):
                applied.append({"target": "craft_anything", "detail": f"Already linked ({ca.get('path')})"})
            elif bundled:
                if not dry_run:
                    os.makedirs(os.path.dirname(dst_link), exist_ok=True)
                    if os.path.lexists(dst_link):
                        os.unlink(dst_link)
                    os.symlink(bundled, dst_link)
                applied.append({
                    "target": "craft_anything",
                    "detail": (
                        f"Would symlink {bundled} -> {dst_link}"
                        if dry_run
                        else f"Symlinked {bundled} -> {dst_link}"
                    ),
                })
            else:
                hint = (
                    "cargo install --git https://github.com/storytold/craft-anything craft-anything-cli"
                    if shutil.which("cargo")
                    else "open https://github.com/storytold/craft-anything/releases/latest"
                )
                skipped.append({"target": "craft_anything", "reason": "No bundled craft-anything-cli found inside app"})
                manual_commands.append(hint)

        elif target == "otel_receiver":
            from tokenwhack.otel_receiver import enable_otel
            res = enable_otel(dry_run=dry_run)
            verb = "Would enable" if dry_run else "Enabled"
            detail = f"{verb} local OpenTelemetry listener on {res['endpoint']}"
            if res.get("fallback_used"):
                detail += " (fallback port)"
            if res.get("updated_files"):
                detail += f" ({len(res['updated_files'])} client config(s))"
            applied.append({"target": "otel_receiver", "detail": detail})

    return {
        "dry_run": dry_run,
        "applied": applied,
        "skipped": skipped,
        "manual_commands": manual_commands,
    }


def scan_local_repos(roots: Optional[List[str]] = None, max_depth: int = 3) -> Dict[str, Any]:
    """Scans local developer directories for Git repositories and checks TokenWhack routing status."""
    search_roots = [os.path.expanduser(r) for r in (roots or DEFAULT_SCAN_ROOTS)]
    seen = set()
    repos: List[Dict[str, Any]] = []
    permission_denied: List[str] = []

    def _walk(current: str, depth: int):
        if depth > max_depth or not os.path.isdir(current):
            return
        real = os.path.realpath(current)
        if real in seen:
            return
        seen.add(real)

        is_craft = os.path.exists(os.path.join(current, "craft.json"))
        is_git = os.path.isdir(os.path.join(current, ".git"))
        if depth > 0 and (is_git or is_craft):
            gemini_md = os.path.join(current, "GEMINI.md")
            has_rules = False
            if os.path.exists(gemini_md):
                try:
                    with open(gemini_md, "r", encoding="utf-8", errors="ignore") as f:
                        txt = f.read()
                        has_rules = "agy-local" in txt or "Local-First Routing" in txt
                except Exception:
                    pass

            has_ignores = (
                os.path.exists(os.path.join(current, ".geminiignore"))
                and os.path.exists(os.path.join(current, ".antigravityignore"))
            )
            graph_file = os.path.join(current, "graphify-out", "graph.json")
            has_graphify = os.path.exists(graph_file)
            graph_nodes = 0
            graph_stale = False
            if has_graphify:
                try:
                    with open(graph_file, "r", encoding="utf-8", errors="ignore") as gf:
                        gdata = json.load(gf)
                        graph_nodes = len(gdata.get("nodes") or [])
                except Exception:
                    pass
                try:
                    graph_mtime = os.path.getmtime(graph_file)
                    proc = subprocess.run(
                        ["git", "-C", current, "log", "-1", "--format=%ct"],
                        capture_output=True,
                        text=True,
                        timeout=1.5,
                    )
                    if proc.returncode == 0 and proc.stdout.strip():
                        latest_commit_ts = float(proc.stdout.strip())
                        graph_stale = latest_commit_ts > (graph_mtime + 5.0)
                except Exception:
                    graph_stale = False
            is_rust = os.path.exists(os.path.join(current, "Cargo.toml"))
            has_rust_fixer = os.path.exists(os.path.join(current, ".agents", "agents", "rust-fixer.md"))
            configured = has_rules and has_ignores and (not is_rust or has_rust_fixer)

            repos.append({
                "name": os.path.basename(current),
                "path": current,
                "configured": configured,
                "has_gemini_rules": has_rules,
                "has_ignores": has_ignores,
                "has_graphify": has_graphify,
                "graph_nodes": graph_nodes,
                "graph_stale": graph_stale,
                "is_rust": is_rust,
                "has_rust_fixer": has_rust_fixer,
                "is_craft_anything": is_craft,
            })
            if depth > 0:
                return  # Do not recurse inside project repos for nested submodules

        try:
            entries = sorted(os.listdir(current))
        except PermissionError:
            permission_denied.append(current)
            return
        except OSError:
            return

        for name in entries:
            if name in SKIP_DIRS or name.startswith("."):
                continue
            full = os.path.join(current, name)
            if os.path.isdir(full):
                _walk(full, depth + 1)

    for root in search_roots:
        if os.path.isdir(root):
            _walk(root, 0)

    repos.sort(key=lambda r: (r["configured"], r["name"].lower()))
    unconfigured = sum(1 for r in repos if not r["configured"])

    tcc_protected = [
        os.path.expanduser("~/Documents"),
        os.path.expanduser("~/Desktop"),
        os.path.expanduser("~/Downloads"),
    ]
    tcc_warnings: List[str] = []
    if any(any(r["path"].startswith(prefix + os.sep) or r["path"] == prefix for prefix in tcc_protected) for r in repos):
        tcc_warnings.append(
            "Some repos live inside macOS-protected folders (~/Documents, ~/Desktop, or ~/Downloads). "
            "Moving repos to ~/Developer or ~/code avoids repeated TCC permission popups."
        )

    return {
        "roots_scanned": [r for r in search_roots if os.path.isdir(r)],
        "permission_denied": permission_denied,
        "tcc_warnings": tcc_warnings,
        "total_repos": len(repos),
        "unconfigured_count": unconfigured,
        "repos": repos,
    }


def set_routing_profile(
    profile_id: str,
    config_path: Optional[str] = None,
    global_gemini_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persists the active routing profile and updates ~/.gemini/GEMINI.md if present."""
    pid = profile_id.strip().lower()
    if pid not in ROUTING_PROFILES:
        raise ValueError(f"Unknown routing profile: {profile_id!r}. Choose one of: {', '.join(ROUTING_PROFILES)}")

    cfg = load_config(config_path=config_path)
    cfg["routing_profile"] = pid
    saved_path = save_config(cfg, config_path=config_path)

    updated_files: List[str] = []
    gemini_path = global_gemini_path or os.path.expanduser("~/.gemini/GEMINI.md")
    if os.path.exists(gemini_path):
        with open(gemini_path, "r", encoding="utf-8") as f:
            old_text = f.read()
        new_text = upsert_routing_section(old_text, pid)
        if new_text != old_text:
            with open(gemini_path, "w", encoding="utf-8") as f:
                f.write(new_text)
            updated_files.append(gemini_path)

    return {
        "ok": True,
        "profile": pid,
        "max_files": ROUTING_PROFILES[pid]["max_files"],
        "config_path": saved_path,
        "updated_files": updated_files,
    }


_CONTEXT_MODE_TARGETS = [
    ("Antigravity", "~/.gemini/config/mcp_config.json", "mcpServers"),
    ("Claude Code", "~/.claude.json", "mcpServers"),
    ("Cursor", "~/.cursor/mcp.json", "mcpServers"),
    ("Windsurf", "~/.codeium/windsurf/mcp_config.json", "mcpServers"),
    ("Gemini CLI", "~/.gemini/settings.json", "mcpServers"),
    ("VS Code", "~/Library/Application Support/Code/User/mcp.json", "servers"),
    ("Zed", "~/.config/zed/settings.json", "context_servers"),
]


def _is_context_mode_configured() -> bool:
    if shutil.which("context-mode"):
        return True
    for _, cfg_path, _ in _CONTEXT_MODE_TARGETS:
        p = os.path.expanduser(cfg_path)
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    if "context-mode" in f.read():
                        return True
            except Exception:
                pass
    return False


def _is_safety_guard_configured() -> bool:
    for p in (
        os.path.expanduser("~/.claude/settings.json"),
        os.path.expanduser("~/.gemini/config/plugins/tokenwhack/hooks/hooks.json"),
    ):
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    if "safety_hook" in f.read():
                        return True
            except Exception:
                pass
    return False


def init_git_repo(repo_path: str) -> Dict[str, Any]:
    """Initializes a local Git repository (no remote/GitHub required)."""
    root = os.path.abspath(os.path.expanduser(repo_path))
    if not os.path.isdir(root):
        return {"ok": False, "status": "error", "error": f"Directory not found: {root}"}
    if os.path.exists(os.path.join(root, ".git")):
        return {"ok": True, "status": "exists", "path": root}
    try:
        proc = subprocess.run(
            ["git", "init", root],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0:
            return {"ok": False, "status": "error", "error": (proc.stderr or proc.stdout).strip()}
        return {"ok": True, "status": "initialized", "path": root}
    except Exception as exc:
        return {"ok": False, "status": "error", "error": str(exc)}


def create_git_checkpoint(repo_path: str, message: Optional[str] = None) -> Dict[str, Any]:
    """Creates a detached checkpoint under refs/tokenwhack/checkpoints/<ts> without touching HEAD, git log, stash, or hooks."""
    root = os.path.abspath(os.path.expanduser(repo_path))
    if not os.path.isdir(root):
        return {"ok": False, "status": "error", "error": f"Directory not found: {root}"}
    if not os.path.exists(os.path.join(root, ".git")):
        return {"ok": False, "status": "not_git", "error": "Not a Git repo yet — click 'Initialize Git' first."}
    try:
        st = subprocess.run(
            ["git", "-C", root, "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if st.returncode != 0:
            return {"ok": False, "status": "error", "error": (st.stderr or "Not a git repository").strip()}
        if not st.stdout.strip():
            return {"ok": True, "status": "clean", "commit": None, "ref": None, "message": None}

        commit_msg = message or "chore: tokenwhack checkpoint"
        env = os.environ.copy()
        # Provide fallback author/committer identity only when git user.name/email are unset
        for cfg_key, env_key, fallback in (
            ("user.name", "GIT_AUTHOR_NAME", "TokenWhack"),
            ("user.name", "GIT_COMMITTER_NAME", "TokenWhack"),
            ("user.email", "GIT_AUTHOR_EMAIL", "tokenwhack@local"),
            ("user.email", "GIT_COMMITTER_EMAIL", "tokenwhack@local"),
        ):
            if not env.get(env_key):
                chk = subprocess.run(["git", "-C", root, "config", "--get", cfg_key], capture_output=True, text=True)
                if chk.returncode != 0 or not chk.stdout.strip():
                    env[env_key] = fallback

        with tempfile.TemporaryDirectory(prefix="tokenwhack_idx_") as tmpdir:
            tmp_index = os.path.join(tmpdir, "index")
            git_index = os.path.join(root, ".git", "index")
            if os.path.exists(git_index):
                shutil.copy2(git_index, tmp_index)
            env["GIT_INDEX_FILE"] = tmp_index

            subprocess.run(["git", "-C", root, "add", "-A"], check=True, capture_output=True, timeout=15, env=env)
            tree_proc = subprocess.run(
                ["git", "-C", root, "write-tree"],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
                env=env,
            )
            tree_sha = tree_proc.stdout.strip()

        head_proc = subprocess.run(
            ["git", "-C", root, "rev-parse", "--verify", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        commit_cmd = ["git", "-C", root, "commit-tree", tree_sha]
        if head_proc.returncode == 0 and head_proc.stdout.strip():
            commit_cmd.extend(["-p", head_proc.stdout.strip()])
        commit_cmd.extend(["-m", commit_msg])

        cm_proc = subprocess.run(commit_cmd, check=True, capture_output=True, text=True, timeout=10, env=env)
        commit_sha = cm_proc.stdout.strip()

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        ref_name = f"{CHECKPOINT_REF_PREFIX}{stamp}"
        subprocess.run(
            ["git", "-C", root, "update-ref", ref_name, commit_sha],
            check=True,
            capture_output=True,
            timeout=5,
        )
        return {
            "ok": True,
            "status": "created",
            "commit": commit_sha[:7],
            "ref": ref_name,
            "message": commit_msg,
        }
    except Exception as exc:
        return {"ok": False, "status": "error", "error": str(exc)}


def list_git_checkpoints(repo_path: str) -> List[Dict[str, str]]:
    """Lists hidden detached TokenWhack checkpoints (and legacy TokenCraft checkpoints) newest-first."""
    root = os.path.abspath(os.path.expanduser(repo_path))
    if not os.path.exists(os.path.join(root, ".git")):
        return []
    proc = subprocess.run(
        [
            "git",
            "-C",
            root,
            "for-each-ref",
            "--sort=-refname",
            "--format=%(refname) %(objectname:short) %(subject)",
            CHECKPOINT_REF_PREFIX,
            LEGACY_CHECKPOINT_REF_PREFIX,
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if proc.returncode != 0:
        return []
    items: List[Dict[str, str]] = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split(" ", 2)
        if len(parts) >= 2:
            items.append({
                "ref": parts[0],
                "commit": parts[1],
                "message": parts[2] if len(parts) > 2 else "",
            })
    items.sort(key=lambda item: (item["ref"].rsplit("/", 1)[-1], item["ref"]), reverse=True)
    return items


def restore_git_checkpoint(repo_path: str, ref: Optional[str] = None) -> Dict[str, Any]:
    """Restores working tree files from the latest (or named) detached checkpoint without moving HEAD."""
    root = os.path.abspath(os.path.expanduser(repo_path))
    if not os.path.exists(os.path.join(root, ".git")):
        return {"ok": False, "error": "Not a Git repo."}
    checkpoints = list_git_checkpoints(root)
    if not checkpoints:
        return {"ok": False, "error": "No TokenWhack checkpoints found in this repo."}
    target_ref = ref or checkpoints[0]["ref"]
    proc = subprocess.run(
        ["git", "-C", root, "checkout", target_ref, "--", "."],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout).strip()}
    return {"ok": True, "ref": target_ref, "restored": True}


def update_tools(dry_run: bool = False) -> Dict[str, Any]:
    """Refreshes cached registries and upgrades installed TokenWhack-managed CLI tools."""
    from tokenwhack.ide_registry import load_ide_registry
    from tokenwhack.routing_profiles import get_model_recommendations

    refreshed_registries: List[str] = []
    try:
        hw = check_hardware()
        get_model_recommendations(float(hw.get("ram_gb") or 16.0), allow_remote=True)
        refreshed_registries.append("models_catalog.json")
    except Exception:
        pass
    try:
        load_ide_registry(allow_remote=True)
        refreshed_registries.append("ide_registry.json")
    except Exception:
        pass

    commands: List[str] = []
    brew_tools: List[str] = []
    if shutil.which("brew"):
        search = check_search_tools()
        if shutil.which("rtk"):
            brew_tools.append("rtk")
        if detect_llmfit()["installed"]:
            brew_tools.append("llmfit")
        if search.get("ast_grep"):
            brew_tools.append("ast-grep")
        if search.get("ripgrep"):
            brew_tools.append("ripgrep")
        if search.get("fd"):
            brew_tools.append("fd")
        if brew_tools:
            commands.append("brew upgrade " + " ".join(brew_tools))

    uv_tools: List[str] = []
    if shutil.which("uv"):
        if shutil.which("graphify") or shutil.which("graphify-mcp"):
            uv_tools.append("graphifyy")
        if check_mlx_lm()["installed"]:
            uv_tools.append("mlx-lm")
        if uv_tools:
            commands.append("uv tool upgrade " + " ".join(uv_tools))

    shell_command = " && ".join(commands)
    results: List[Dict[str, Any]] = []
    if not dry_run:
        for cmd in commands:
            proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=300)
            results.append({"command": cmd, "returncode": proc.returncode})

    return {
        "ok": all(r["returncode"] == 0 for r in results) if results else True,
        "dry_run": dry_run,
        "commands": commands,
        "shell_command": shell_command,
        "refreshed_registries": refreshed_registries,
        "results": results,
    }
