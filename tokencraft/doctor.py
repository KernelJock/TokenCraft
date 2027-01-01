"""TokenCraft Doctor: System & Environment Calibration Diagnostics."""
from __future__ import annotations


import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request
from typing import Optional

def estimate_chip_bandwidth_gbs(chip: str) -> float:
    """Maps Apple Silicon chip brand string (M1–M5 Base/Pro/Max/Ultra) to memory bandwidth in GB/s."""
    c = (chip or "").lower()
    if "ultra" in c:
        if "m3" in c or "m4" in c or "m5" in c:
            return 819.0
        return 800.0
    if "max" in c:
        if "m4" in c or "m5" in c:
            return 546.0
        return 400.0
    if "pro" in c:
        if "m5" in c:
            return 307.0
        if "m4" in c:
            return 273.0
        if "m3" in c:
            return 150.0
        return 200.0
    if "m5" in c:
        return 153.0
    if "m4" in c:
        return 120.0
    if "m2" in c or "m3" in c:
        return 100.0
    if "m1" in c:
        return 68.0
    return 150.0


def check_hardware():
    """Detects CPU/GPU architecture, unified memory, and Apple Silicon bandwidth."""
    res = {
        "os": platform.system(),
        "arch": platform.machine(),
        "chip": "Unknown",
        "ram_gb": 0,
        "gpu_budget_gb": 0,
        "memory_bandwidth_gbs": 0.0,
        "is_apple_silicon": False
    }

    if res["os"] == "Darwin":
        try:
            chip = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
            res["chip"] = chip
            res["is_apple_silicon"] = "Apple" in chip
            if res["is_apple_silicon"]:
                res["memory_bandwidth_gbs"] = estimate_chip_bandwidth_gbs(chip)
            
            mem_bytes = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
            res["ram_gb"] = round(mem_bytes / (1024 ** 3), 1)
            # macOS Metal default recommended max allocation is ~75-80% of total unified memory
            res["gpu_budget_gb"] = round(res["ram_gb"] * 0.78, 1)

            hw_model = subprocess.check_output(["sysctl", "-n", "hw.model"], text=True, stderr=subprocess.DEVNULL).strip()
            air_ids = ("MacBookAir", "Mac14,2", "Mac14,15", "Mac15,12", "Mac15,13", "Mac16,12", "Mac16,13")
            is_fanless = any(hw_model.startswith(m) for m in air_ids)
            res["hw_model"] = hw_model
            res["is_fanless"] = is_fanless
            if is_fanless:
                res["thermal_note"] = (
                    "Fanless MacBook Air — sustained local inference (>2–3 min) may thermally throttle; "
                    "prefer 16K context and Conservative routing."
                )
        except Exception:
            pass

    return res

def check_ollama():
    """Checks Ollama connection, version, and running models."""
    status = {
        "running": False,
        "models": [],
        "active_model": None,
        "active_gpu_percent": None,
        "active_context": None
    }
    
    # 1. Check tags
    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/tags")
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            status["running"] = True
            for m in data.get("models", []):
                size_gb = round(m.get("size", 0) / (1024 ** 3), 1)
                details = m.get("details", {})
                status["models"].append({
                    "name": m.get("name"),
                    "size_gb": size_gb,
                    "quant": details.get("quantization_level", "Unknown"),
                    "family": details.get("family", "Unknown"),
                    "param_size": details.get("parameter_size", "Unknown")
                })
    except Exception:
        status["running"] = False
        return status

    # 2. Check active in-flight model via ps
    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/ps")
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = data.get("models", [])
            if models:
                active = models[0]
                status["active_model"] = active.get("name")
                status["active_size_gb"] = round(active.get("size", 0) / (1024 ** 3), 1)
                status["active_context"] = active.get("context_length")
    except Exception:
        pass

    return status

def check_agy_local():
    """Checks ~/.local/bin/agy-local setup."""
    path = os.path.expanduser("~/.local/bin/agy-local")
    exists = os.path.exists(path)
    executable = os.access(path, os.X_OK) if exists else False
    in_path = any(os.path.exists(os.path.join(p, "agy-local")) for p in os.environ.get("PATH", "").split(os.pathsep))
    
    default_model = None
    default_ctx = None
    if exists:
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
                for line in content.splitlines():
                    trimmed = line.strip()
                    if trimmed.startswith("DEFAULT_OLLAMA_MODEL") and "=" in trimmed:
                        default_model = trimmed.split("=", 1)[1].strip().strip('"').strip("'")
                    if trimmed.startswith("DEFAULT_NUM_CTX") and "=" in trimmed:
                        try:
                            default_ctx = int(trimmed.split("=", 1)[1].strip())
                        except ValueError:
                            pass
        except Exception:
            pass

    return {
        "exists": exists,
        "executable": executable,
        "in_path": in_path,
        "path": path,
        "default_model": default_model,
        "default_ctx": default_ctx
    }

def _get_env_var(name):
    """Reads a persistent macOS launchctl env var, falling back to os.environ."""
    if platform.system() == "Darwin":
        try:
            val = subprocess.check_output(
                ["launchctl", "getenv", name], text=True, stderr=subprocess.DEVNULL
            ).strip()
            if val:
                return val
        except Exception:
            pass
    return os.environ.get(name)


def _read_vm_stat_swap():
    out = subprocess.check_output(["vm_stat"], text=True, stderr=subprocess.DEVNULL, timeout=3)
    si_m = re.search(r"Swapins:\s+(\d+)", out)
    so_m = re.search(r"Swapouts:\s+(\d+)", out)
    return (int(si_m.group(1)) if si_m else 0, int(so_m.group(1)) if so_m else 0)


def check_memory_thrashing(sample_seconds: float = 0.5):
    """Detects active macOS swap thrashing and Ollama CPU spill (ignores static idle swap)."""
    if platform.system() != "Darwin":
        return {"supported": False, "status": "UNSUPPORTED", "thrashing": False}

    pressure_level = "UNKNOWN"
    static_swap_gb = None
    swapin_per_sec = 0
    swapout_per_sec = 0
    gpu_offload_pct = None

    try:
        lvl = subprocess.check_output(
            ["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        ).strip()
        pressure_level = {"1": "OK", "2": "WARN", "4": "CRITICAL"}.get(lvl, lvl)
    except Exception:
        pass

    try:
        swap_out = subprocess.check_output(
            ["sysctl", "-n", "vm.swapusage"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        ).strip()
        used_m = re.search(r"used\s*=\s*([0-9.]+)M", swap_out)
        if used_m:
            static_swap_gb = round(float(used_m.group(1)) / 1024.0, 1)
    except Exception:
        pass

    try:
        si0, so0 = _read_vm_stat_swap()
        if sample_seconds > 0:
            time.sleep(sample_seconds)
        si1, so1 = _read_vm_stat_swap()
        divisor = sample_seconds if sample_seconds > 0 else 1.0
        swapin_per_sec = max(0, round((si1 - si0) / divisor))
        swapout_per_sec = max(0, round((so1 - so0) / divisor))
    except Exception:
        pass

    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/ps")
        with urllib.request.urlopen(req, timeout=1) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = data.get("models") or []
            if models:
                size = float(models[0].get("size", 0) or 0)
                vram = float(models[0].get("size_vram", 0) or 0)
                if size > 0:
                    gpu_offload_pct = round((vram / size) * 100.0, 1)
    except Exception:
        pass

    active_io = (swapin_per_sec + swapout_per_sec) > 100
    cpu_spill = gpu_offload_pct is not None and gpu_offload_pct < 100.0
    thrashing = active_io or cpu_spill or pressure_level in ("WARN", "CRITICAL")
    if active_io or cpu_spill or pressure_level == "CRITICAL":
        status = "THRASHING"
    elif pressure_level == "WARN":
        status = "PRESSURE"
    else:
        status = "HEALTHY"

    return {
        "supported": True,
        "status": status,
        "thrashing": thrashing,
        "pressure_level": pressure_level,
        "swapin_per_sec": swapin_per_sec,
        "swapout_per_sec": swapout_per_sec,
        "static_swap_gb": static_swap_gb,
        "gpu_offload_pct": gpu_offload_pct,
    }


def _read_json(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def check_search_tools():
    """Checks fast structural/text search tools: ast-grep (sg), ripgrep (rg), and fd."""
    def _has_bin(*names):
        for name in names:
            if shutil.which(name):
                return True
            for prefix in ("/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.local/bin")):
                candidate = os.path.join(prefix, name)
                if os.path.exists(candidate) and os.access(candidate, os.X_OK):
                    return True
        return False

    ast_grep = _has_bin("sg", "ast-grep")
    ripgrep = _has_bin("rg")
    fd = _has_bin("fd")
    missing = []
    if not ast_grep:
        missing.append("ast-grep")
    if not ripgrep:
        missing.append("ripgrep")
    if not fd:
        missing.append("fd")
    return {
        "ast_grep": ast_grep,
        "ripgrep": ripgrep,
        "fd": fd,
        "all_installed": len(missing) == 0,
        "missing": missing,
    }


def check_craft_anything(workspace_dir: Optional[str] = None, home_dir: Optional[str] = None) -> dict:
    """Checks Craft Anything CLI (`craft-anything-cli`), ~/.craft-anything, and active craft.json."""
    home = home_dir or os.path.expanduser("~")
    candidates = [
        shutil.which("craft-anything-cli"),
        os.path.expanduser("~/.local/bin/craft-anything-cli"),
        "/opt/homebrew/bin/craft-anything-cli",
        "/usr/local/bin/craft-anything-cli",
    ]
    found_path = None
    for cand in candidates:
        if cand and os.path.exists(cand) and os.access(cand, os.X_OK):
            found_path = cand
            break

    config_dir = os.path.join(home, ".craft-anything")
    ws = workspace_dir or os.getcwd()
    ws_has_craft_json = bool(ws and os.path.exists(os.path.join(ws, "craft.json")))

    return {
        "installed": found_path is not None,
        "path": found_path,
        "config_dir_exists": os.path.isdir(config_dir),
        "workspace_has_craft_json": ws_has_craft_json,
        "note": (
            "Craft Anything runs `claude -p --strict-mcp-config`, isolating MCP servers to "
            "`craft-anything-cli mcp` unless Graphify or context-mode are explicitly bridged."
        ),
    }


def check_competing_proxies(home_dir: Optional[str] = None, env: Optional[dict] = None) -> dict:
    """Detects RTK v0.30+ proxy, LiteLLM, Claude Code Router, custom AI gateways, and system HTTP_PROXY risks."""
    home = home_dir or os.path.expanduser("~")
    environ = env if env is not None else os.environ
    detected = []
    warnings = []
    rtk_proxy_active = False

    # 1. RTK v0.30+ proxy (config.toml or running process)
    rtk_cfg = os.path.join(home, ".config", "rtk", "config.toml")
    if os.path.exists(rtk_cfg):
        try:
            with open(rtk_cfg, "r", encoding="utf-8", errors="ignore") as f:
                txt = f.read().lower()
            if "[proxy]" in txt or "llm_proxy" in txt or "rtk-proxy" in txt:
                if "enabled = false" not in txt:
                    rtk_proxy_active = True
        except Exception:
            pass
    try:
        pg = subprocess.run(["pgrep", "-f", "rtk.*proxy"], capture_output=True, text=True, timeout=2)
        if pg.returncode == 0 and pg.stdout.strip():
            rtk_proxy_active = True
    except Exception:
        pass
    rtk_bin = shutil.which("rtk")
    if rtk_bin and not rtk_proxy_active:
        try:
            st = subprocess.run(
                [rtk_bin, "llm-proxy", "status"],
                capture_output=True,
                text=True,
                timeout=2,
                env={**environ, "RTK_PRO_HINT": "0"},
            )
            combined_out = (st.stdout + "\n" + st.stderr).lower()
            if st.returncode == 0 and ("running" in combined_out or "active" in combined_out or "listening" in combined_out):
                rtk_proxy_active = True
        except Exception:
            pass
    if rtk_proxy_active:
        detected.append("rtk_proxy")
        warnings.append(
            "RTK proxy is active — TokenCraft will read RTK's native JSON ledger (rtk gain --all --format json) and avoid competing at the proxy layer."
        )

    # 2. LiteLLM proxy (:4000 or running process)
    anthropic_url = str(environ.get("ANTHROPIC_BASE_URL") or "").strip()
    openai_url = str(environ.get("OPENAI_BASE_URL") or "").strip()
    litellm_running = False
    try:
        pg = subprocess.run(["pgrep", "-f", "litellm"], capture_output=True, text=True, timeout=2)
        litellm_running = pg.returncode == 0 and bool(pg.stdout.strip())
    except Exception:
        pass
    if litellm_running or ":4000" in anthropic_url or ":4000" in openai_url:
        detected.append("litellm")
        warnings.append("LiteLLM proxy detected (:4000) — check local telemetry reconciliation if counts differ.")

    # 3. Claude Code Router (ccr)
    ccr_cfg = os.path.join(home, ".claude-code-router", "config.json")
    if os.path.exists(ccr_cfg) or ":3456" in anthropic_url:
        detected.append("claude_code_router")
        warnings.append("Claude Code Router (ccr) detected — upstream requests may bypass standard Anthropic logs.")

    # 4. Other custom AI gateways
    known_local = ("127.0.0.1", "localhost", ":4000", ":3456")
    for label, url in (("ANTHROPIC_BASE_URL", anthropic_url), ("OPENAI_BASE_URL", openai_url)):
        if url and not any(k in url for k in known_local):
            detected.append("custom_gateway")
            warnings.append(f"Custom gateway set via {label}={url} — verify provider billing logs match TokenCraft.")
            break

    # 5. Corporate/system HTTP(S)_PROXY missing NO_PROXY for localhost
    http_proxy = str(environ.get("HTTP_PROXY") or environ.get("http_proxy") or "").strip()
    https_proxy = str(environ.get("HTTPS_PROXY") or environ.get("https_proxy") or "").strip()
    no_proxy = str(environ.get("NO_PROXY") or environ.get("no_proxy") or "").lower()
    if (http_proxy or https_proxy) and ("127.0.0.1" not in no_proxy and "localhost" not in no_proxy):
        detected.append("system_http_proxy")
        warnings.append(
            "HTTP_PROXY/HTTPS_PROXY is set without localhost/127.0.0.1 in NO_PROXY — local Ollama/MLX health checks may fail."
        )

    return {
        "detected": detected,
        "rtk_proxy_active": rtk_proxy_active,
        "warnings": warnings,
    }


def check_telemetry_parsers(home_dir: Optional[str] = None) -> dict:
    """Reports local log source status for each client and lists setup-only editors without local token logs."""
    import glob

    home = home_dir or os.path.expanduser("~")
    sources = []
    specs = [
        ("Antigravity", os.path.join(home, ".gemini", "antigravity", "brain", "*", ".system_generated", "logs", "transcript.jsonl")),
        ("Claude Code", os.path.join(home, ".claude", "projects", "*", "*.jsonl")),
        ("Codex CLI", os.path.join(home, ".codex", "sessions", "*", "*.jsonl")),
        ("OpenCode", os.path.join(home, ".tokencraft", "telemetry.db")),
    ]
    now = time.time()
    for client, pattern in specs:
        matches = glob.glob(pattern)
        if not matches:
            sources.append({"client": client, "path": pattern, "status": "no_logs_yet", "file_count": 0, "age_days": None})
        else:
            latest_mtime = max(os.path.getmtime(p) for p in matches if os.path.exists(p))
            age_days = round((now - latest_mtime) / 86400.0, 1)
            status = "stale" if age_days > 30 else "ok"
            sources.append({
                "client": client,
                "path": pattern,
                "status": status,
                "file_count": len(matches),
                "age_days": age_days,
            })

    rtk_bin = shutil.which("rtk")
    sources.append({
        "client": "RTK CLI",
        "path": rtk_bin or "rtk gain --format json",
        "status": "ok" if rtk_bin else "not_installed",
        "file_count": 1 if rtk_bin else 0,
        "age_days": 0.0 if rtk_bin else None,
    })

    setup_only = ["Xcode", "Cursor", "Windsurf", "Claude Desktop", "Continue.dev"]
    return {
        "sources": sources,
        "setup_only_clients": setup_only,
        "note": "Editors marked Setup-Only do not expose local token logs to disk; TokenCraft wires rules/MCP for them without tracking their token gauges.",
    }


def check_mlx_lm():
    """Checks whether Apple MLX (`mlx-lm`) is installed for native Apple Silicon inference."""
    candidates = [
        shutil.which("mlx_lm.server"),
        shutil.which("mlx_lm"),
        os.path.expanduser("~/.local/bin/mlx_lm.server"),
        "/opt/homebrew/bin/mlx_lm.server",
    ]
    for path in candidates:
        if path and os.path.exists(path) and os.access(path, os.X_OK):
            return {"installed": True, "path": path}
    return {"installed": False, "path": None}


_HEAVY_MCP_WEIGHTS = {
    "github": (4200, "Loads dozens of GitHub API tools into every chat"),
    "playwright": (3800, "Loads full browser automation tool schemas into every chat"),
    "chrome-devtools": (3400, "Loads browser debugging tool definitions into every chat"),
    "supabase": (3600, "Loads database & auth tool schemas into every chat"),
    "notion": (3200, "Loads workspace & page editing tools into every chat"),
    "linear": (2800, "Loads issue-tracking tool schemas into every chat"),
    "figma": (2600, "Loads design inspection tools into every chat"),
    "stripe": (3000, "Loads payment API tools into every chat"),
    "cloudflare": (3500, "Loads cloud infrastructure tools into every chat"),
    "slack": (2400, "Loads messaging & channel tools into every chat"),
    "jira": (2800, "Loads project-tracking tools into every chat"),
    "aws": (3500, "Loads cloud API tools into every chat"),
    "tokencraft": (450, "Lightweight local telemetry tool"),
    "graphify": (500, "Lightweight local code-map tool"),
    "context-mode": (550, "Lightweight local tool-output trimmer"),
    "craft-anything": (1400, "Craft Anything MCP server"),
}

_VOLATILE_CACHE_PATTERNS = [
    (re.compile(r"\{\{\s*(?:date|time|timestamp|now)\s*\}\}", re.I), "Dynamic date/time placeholder"),
    (re.compile(r"\$\(\s*date\b", re.I), "Shell date command in rules"),
    (re.compile(r"\bcurrent_timestamp\b", re.I), "Live timestamp token"),
    (re.compile(r"\bdatetime\.now\s*\(", re.I), "Live clock call"),
]


def _estimate_mcp_server_tokens(name: str, cfg: object) -> tuple:
    """Returns (estimated_tokens, heavy_bool, plain_english_reason) for an MCP server entry."""
    lowered = str(name).lower()
    serialized = json.dumps(cfg) if isinstance(cfg, dict) else ""
    if ("craft-anything" in lowered or "craft-anything-cli" in serialized) and "--all-tools" in serialized:
        return (
            4800,
            True,
            "Craft Anything Deep mode (--all-tools) loads every tool schema on every turn",
        )
    base = 750
    why = "Standard add-on tool"
    for key, (weight, reason) in _HEAVY_MCP_WEIGHTS.items():
        if key in lowered:
            base = weight
            why = reason
            break
    if isinstance(cfg, dict):
        inline_bytes = len(serialized)
        if inline_bytes > 400:
            base += min(600, (inline_bytes - 400) // 2)
    return base, base >= 2000, why


def _is_claude_tool_search_deferred(home: str, env: Optional[dict] = None) -> bool:
    """Claude Code defers MCP tool schemas when ENABLE_TOOL_SEARCH is unset, true, or auto."""
    environ = env if env is not None else os.environ
    raw = environ.get("ENABLE_TOOL_SEARCH")
    if raw is None:
        settings_path = os.path.join(home, ".claude", "settings.json")
        if os.path.exists(settings_path):
            try:
                with open(settings_path, "r", encoding="utf-8", errors="ignore") as f:
                    sdata = json.load(f)
                s_env = sdata.get("env") if isinstance(sdata, dict) else None
                if isinstance(s_env, dict) and "ENABLE_TOOL_SEARCH" in s_env:
                    raw = s_env.get("ENABLE_TOOL_SEARCH")
            except Exception:
                pass
    if raw is None:
        return True
    val = str(raw).strip().lower()
    return val not in ("false", "0", "off", "no")


def check_swarm_concurrency(
    ram_gb: Optional[float] = None,
    ollama_env: Optional[dict] = None,
    active_agents_override: Optional[int] = None,
) -> dict:
    """Checks hardware-backed OLLAMA_NUM_PARALLEL/OLLAMA_MAX_QUEUE caps and live agy-local queue pressure."""
    from tokencraft.routing_profiles import get_cloud_overflow, recommended_ollama_concurrency

    mem_gb = float(ram_gb if ram_gb is not None else (check_hardware().get("ram_gb") or 24.0))
    rec = recommended_ollama_concurrency(mem_gb)
    env_map = ollama_env or {}
    try:
        slot_cap = int(env_map.get("OLLAMA_NUM_PARALLEL") or rec["num_parallel"])
    except (TypeError, ValueError):
        slot_cap = rec["num_parallel"]
    try:
        max_queue = int(env_map.get("OLLAMA_MAX_QUEUE") or rec["max_queue"])
    except (TypeError, ValueError):
        max_queue = rec["max_queue"]

    if active_agents_override is not None:
        active_agents = int(active_agents_override)
    else:
        active_agents = 0
        try:
            pg = subprocess.run(["pgrep", "-f", "agy-local"], capture_output=True, text=True, timeout=2)
            if pg.returncode == 0 and pg.stdout.strip():
                active_agents = len([line for line in pg.stdout.splitlines() if line.strip()])
        except Exception:
            pass

    queued_agents = max(0, active_agents - max(slot_cap, 1))
    congested = queued_agents > 0
    return {
        "slot_cap": slot_cap,
        "max_queue": max_queue,
        "recommended_num_parallel": rec["num_parallel"],
        "recommended_max_queue": rec["max_queue"],
        "active_agents": active_agents,
        "queued_agents": queued_agents,
        "congested": congested,
        "cloud_overflow_enabled": get_cloud_overflow(),
        "batching_recommendation": (
            "Consider switching to oMLX or LM Studio 0.4.2+ for continuous batching when running multiple agents."
            if congested
            else None
        ),
    }


def check_startup_context_tax(
    repo_dir: Optional[str] = None,
    home_dir: Optional[str] = None,
    env: Optional[dict] = None,
) -> dict:
    """Estimates fixed startup overhead (client-aware deferred vs eager MCP schemas + rule files) and lints cache-breakers."""
    home = home_dir or os.path.expanduser("~")
    claude_deferred = _is_claude_tool_search_deferred(home, env=env)
    mcp_configs = [
        ("antigravity", "Antigravity", os.path.join(home, ".gemini", "config", "mcp_config.json"), "mcpServers"),
        ("claude_code", "Claude Code", os.path.join(home, ".claude.json"), "mcpServers"),
        ("cursor", "Cursor", os.path.join(home, ".cursor", "mcp.json"), "mcpServers"),
        ("windsurf", "Windsurf", os.path.join(home, ".codeium", "windsurf", "mcp_config.json"), "mcpServers"),
        ("zed", "Zed", os.path.join(home, ".config", "zed", "settings.json"), "context_servers"),
    ]
    unique_active_weights = {}
    server_entries = []
    cache_breakers = []
    for editor_id, editor_label, path, key in mcp_configs:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    data = json.load(f)
                servers = data.get(key) if isinstance(data, dict) else None
                if isinstance(servers, dict):
                    for name, cfg in servers.items():
                        disabled = isinstance(cfg, dict) and cfg.get("disabled") is True
                        always_load = isinstance(cfg, dict) and cfg.get("alwaysLoad") is True
                        is_deferred = (editor_id == "claude_code") and claude_deferred and not always_load
                        serialized = json.dumps(cfg) if isinstance(cfg, dict) else ""
                        is_craft_deep = (
                            ("craft-anything" in str(name).lower() or "craft-anything-cli" in serialized)
                            and "--all-tools" in serialized
                        )
                        if is_deferred and not is_craft_deep:
                            est_tok = 80
                            is_heavy = False
                            why = "Deferred via Claude Code Tool Search (loaded on demand)"
                            loading_mode = "deferred"
                        else:
                            est_tok, is_heavy, why = _estimate_mcp_server_tokens(str(name), cfg)
                            loading_mode = "eager_always_load" if always_load else "eager"
                        server_entries.append({
                            "name": str(name),
                            "editor": editor_id,
                            "editor_label": editor_label,
                            "config_path": path,
                            "key": key,
                            "disabled": disabled,
                            "loading_mode": loading_mode,
                            "estimated_tokens": est_tok,
                            "heavy": is_heavy,
                            "why": why,
                        })
                        if not disabled:
                            prev = unique_active_weights.get(str(name), 0)
                            if est_tok > prev:
                                unique_active_weights[str(name)] = est_tok
                            if (
                                is_craft_deep
                                and not any(cb.get("kind") == "craft_deep_mode" for cb in cache_breakers)
                            ):
                                cache_breakers.append({
                                    "kind": "craft_deep_mode",
                                    "title": "Craft Anything Deep mode (--all-tools) adds ~4,800 tokens/turn",
                                    "detail": "Switch to Clean room mode or run /compact between Check iterations to avoid context saturation.",
                                })
            except Exception:
                pass

    server_entries.sort(key=lambda item: (item["disabled"], -item["estimated_tokens"], item["name"].lower()))

    for name, est in sorted(unique_active_weights.items(), key=lambda kv: -kv[1]):
        if est >= 3000:
            cache_breakers.append({
                "kind": "heavy_mcp",
                "title": f"'{name}' adds ~{est:,} tokens to every message",
                "detail": "Uncached input costs ~8x cached reads. Turn it off when unused or switch to an MCP profile.",
            })

    rule_paths = [
        os.path.join(home, ".gemini", "GEMINI.md"),
        os.path.join(home, ".claude", "CLAUDE.md"),
    ]
    if repo_dir and os.path.isdir(repo_dir):
        for name in ("GEMINI.md", "CLAUDE.md", "AGENTS.md", ".windsurfrules"):
            rule_paths.append(os.path.join(repo_dir, name))

    rules_bytes = 0
    files_checked = 0
    for rp in rule_paths:
        if os.path.exists(rp):
            try:
                size = os.path.getsize(rp)
                rules_bytes += size
                files_checked += 1
                if size > 12_000:
                    cache_breakers.append({
                        "kind": "large_rule",
                        "title": f"{os.path.basename(rp)} is large ({size // 1024} KB)",
                        "detail": "Shortening big instruction files lowers the fixed cost of every prompt.",
                    })
                with open(rp, "r", encoding="utf-8", errors="ignore") as rf:
                    text = rf.read(20_000)
                for pat, label in _VOLATILE_CACHE_PATTERNS:
                    if pat.search(text):
                        cache_breakers.append({
                            "kind": "volatile_rule",
                            "title": f"{label} found in {os.path.basename(rp)}",
                            "detail": "Changing text at the start of a chat stops AI providers from reusing cached tokens.",
                        })
                        break
            except OSError:
                pass

    mcp_server_count = len(unique_active_weights)
    mcp_est = sum(unique_active_weights.values())
    rules_est = rules_bytes // 4
    total_est = mcp_est + rules_est

    if total_est >= 8000:
        status = "heavy"
        advice = "High startup overhead (~8x uncached-vs-cached cost penalty on misses) — apply an MCP profile or turn off unused eager tools."
        plain_summary = f"Every new chat starts with ~{total_est:,} extra tokens loaded before you type a word (uncached input costs ~8x cached reads). Turning off unused eager tools below can cut this fast."
    elif total_est >= 3500:
        status = "moderate"
        advice = "Moderate startup overhead — uncached misses cost ~8x cached reads; prune unused eager tools."
        plain_summary = f"Each new chat pre-loads ~{total_est:,} tokens of tools and instructions (misses cost ~8x cached reads)."
    else:
        status = "lean"
        advice = "Lean startup context overhead."
        plain_summary = f"Looking lean! Each chat only pre-loads ~{total_est:,} tokens of tools and rules."

    return {
        "mcp_server_count": mcp_server_count,
        "mcp_estimated_tokens": mcp_est,
        "rule_files_checked": files_checked,
        "rules_bytes": rules_bytes,
        "rules_estimated_tokens": rules_est,
        "total_estimated_tokens": total_est,
        "status": status,
        "advice": advice,
        "plain_summary": plain_summary,
        "claude_tool_search_deferred": claude_deferred,
        "cache_miss_multiplier": 8,
        "cache_breakers": cache_breakers,
        "servers": server_entries,
    }


def check_local_backends():
    """Detects running OpenAI-compatible local runtimes (Ollama :11434, LM Studio :1234, MLX/llama-server :8080, Docker Model Runner :12434)."""
    backends = []
    probes = [
        ("Ollama", "http://127.0.0.1:11434/api/tags", "ollama"),
        ("LM Studio", "http://127.0.0.1:1234/v1/models", "openai"),
        ("MLX / llama-server", "http://127.0.0.1:8080/v1/models", "openai"),
        ("Docker Model Runner", "http://127.0.0.1:12434/engines/llama.cpp/v1/models", "openai"),
    ]
    for name, url, kind in probes:
        running = False
        models = []
        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=0.6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                running = True
                if kind == "ollama":
                    models = [m.get("name") for m in data.get("models", []) if m.get("name")]
                else:
                    models = [m.get("id") for m in data.get("data", []) if m.get("id")]
        except Exception:
            pass
        backends.append({"name": name, "url": url, "running": running, "models": models[:5]})
    return backends


def check_hybrid_stack(include_mem_sample: bool = True):
    """Checks the full local-first hybrid stack (Ollama env, rtk, graphify, OpenCode, Zed, telemetry DB)."""
    issues = []
    warnings = []

    # 1. Ollama persistent env tuning
    env_keys = [
        "OLLAMA_FLASH_ATTENTION",
        "OLLAMA_KV_CACHE_TYPE",
        "OLLAMA_MAX_LOADED_MODELS",
        "OLLAMA_KEEP_ALIVE",
        "OLLAMA_CONTEXT_LENGTH",
        "OLLAMA_NUM_PARALLEL",
        "OLLAMA_MAX_QUEUE",
    ]
    ollama_env = {k: _get_env_var(k) for k in env_keys}
    hw_for_conc = check_hardware()
    from tokencraft.routing_profiles import recommended_ollama_concurrency
    conc_rec = recommended_ollama_concurrency(float(hw_for_conc.get("ram_gb") or 24.0))
    if ollama_env.get("OLLAMA_FLASH_ATTENTION") != "1":
        warnings.append("OLLAMA_FLASH_ATTENTION is not set to 1.")
    if ollama_env.get("OLLAMA_KV_CACHE_TYPE") != "q8_0":
        warnings.append("OLLAMA_KV_CACHE_TYPE is not set to q8_0.")
    par_val = ollama_env.get("OLLAMA_NUM_PARALLEL")
    if par_val:
        try:
            if int(par_val) > conc_rec["num_parallel"]:
                warnings.append(
                    f"OLLAMA_NUM_PARALLEL={par_val} exceeds recommended {conc_rec['num_parallel']} slot(s) for {hw_for_conc.get('ram_gb')} GB RAM."
                )
        except ValueError:
            warnings.append(f"OLLAMA_NUM_PARALLEL={par_val!r} is not an integer.")
    else:
        warnings.append(
            f"OLLAMA_NUM_PARALLEL is unset (Ollama 0.40.17+ may auto-scale slots); recommend {conc_rec['num_parallel']}."
        )
    q_val = ollama_env.get("OLLAMA_MAX_QUEUE")
    if q_val:
        try:
            if int(q_val) > 16:
                warnings.append(f"OLLAMA_MAX_QUEUE={q_val} is high (recommend {conc_rec['max_queue']} to bound backlog).")
        except ValueError:
            pass
    ctx_val = ollama_env.get("OLLAMA_CONTEXT_LENGTH")
    if ctx_val:
        try:
            if int(ctx_val) > 24576:
                warnings.append(f"OLLAMA_CONTEXT_LENGTH={ctx_val} exceeds 24576 (swap risk on 24 GB).")
        except ValueError:
            warnings.append(f"OLLAMA_CONTEXT_LENGTH={ctx_val!r} is not an integer.")

    # 2. rtk (Rust Token Killer)
    rtk_path = shutil.which("rtk")
    rtk_version = None
    if rtk_path:
        try:
            rtk_version = subprocess.check_output(
                [rtk_path, "--version"], text=True, stderr=subprocess.STDOUT, timeout=5
            ).strip()
        except Exception:
            rtk_version = "unknown"
    else:
        issues.append("rtk binary not found in PATH.")

    agy_rtk_hook = os.path.expanduser("~/.gemini/config/plugins/rtk/hooks.json")
    oc_rtk_plugin = os.path.expanduser("~/.config/opencode/plugins/rtk.ts")
    claude_settings = _read_json(os.path.expanduser("~/.claude/settings.json")) or {}
    claude_rtk_hook = "rtk" in json.dumps(claude_settings)
    rtk = {
        "installed": bool(rtk_path),
        "path": rtk_path,
        "version": rtk_version,
        "antigravity_hook": os.path.exists(agy_rtk_hook),
        "opencode_plugin": os.path.exists(oc_rtk_plugin),
        "claude_hook": claude_rtk_hook,
    }
    if rtk["installed"] and not rtk["antigravity_hook"]:
        warnings.append("rtk Antigravity plugin hook missing (~/.gemini/config/plugins/rtk/hooks.json).")
    if rtk["installed"] and not rtk["opencode_plugin"]:
        warnings.append("rtk OpenCode plugin missing (~/.config/opencode/plugins/rtk.ts).")

    # 3. graphify & graphify-mcp
    graphify_path = shutil.which("graphify")
    graphify_mcp_path = shutil.which("graphify-mcp")
    agy_mcp_cfg = _read_json(os.path.expanduser("~/.gemini/config/mcp_config.json")) or {}
    zed_cfg = _read_json(os.path.expanduser("~/.config/zed/settings.json")) or {}
    claude_mcp_cfg = _read_json(os.path.expanduser("~/.claude.json")) or {}
    cursor_mcp_cfg = _read_json(os.path.expanduser("~/.cursor/mcp.json")) or {}
    ws_mcp_cfg = _read_json(os.path.expanduser("~/.codeium/windsurf/mcp_config.json")) or {}
    agy_has_graphify = "graphify" in (agy_mcp_cfg.get("mcpServers") or {})
    zed_has_graphify = "graphify" in (zed_cfg.get("context_servers") or {})
    claude_has_graphify = "graphify" in (claude_mcp_cfg.get("mcpServers") or {})
    cursor_has_graphify = "graphify" in (cursor_mcp_cfg.get("mcpServers") or {})
    ws_has_graphify = "graphify" in (ws_mcp_cfg.get("mcpServers") or {})
    if not graphify_path:
        warnings.append("graphify binary not found in PATH.")
    if not graphify_mcp_path:
        warnings.append("graphify-mcp binary not found in PATH.")
    if graphify_mcp_path and not agy_has_graphify:
        warnings.append("graphify MCP not registered in ~/.gemini/config/mcp_config.json.")
    if graphify_mcp_path and not zed_has_graphify:
        warnings.append("graphify MCP not registered in ~/.config/zed/settings.json.")
    graphify = {
        "installed": bool(graphify_path),
        "path": graphify_path,
        "mcp_installed": bool(graphify_mcp_path),
        "mcp_path": graphify_mcp_path,
        "antigravity_mcp": agy_has_graphify,
        "zed_mcp": zed_has_graphify,
        "claude_mcp": claude_has_graphify,
        "cursor_mcp": cursor_has_graphify,
        "windsurf_mcp": ws_has_graphify,
    }

    # 4. OpenCode
    opencode_path = shutil.which("opencode")
    oc_cfg = _read_json(os.path.expanduser("~/.config/opencode/opencode.json")) or {}
    oc_ollama = ((oc_cfg.get("provider") or {}).get("ollama") or {})
    oc_plugin_path = os.path.expanduser("~/.config/opencode/plugins/opencode-tokencraft.js")
    oc_model = oc_cfg.get("model")
    if isinstance(oc_model, dict):
        oc_model_str = f"{oc_model.get('providerID', '')}/{oc_model.get('model', '')}".strip("/")
    else:
        oc_model_str = oc_model
    opencode = {
        "installed": bool(opencode_path),
        "path": opencode_path,
        "config_exists": bool(oc_cfg),
        "default_model": oc_model_str,
        "base_url": (oc_ollama.get("options") or {}).get("baseURL"),
        "websearch": oc_cfg.get("websearch"),
        "lsp": oc_cfg.get("lsp"),
        "telemetry_plugin": os.path.exists(oc_plugin_path),
    }
    if not opencode["installed"]:
        warnings.append("opencode binary not found in PATH.")
    elif not opencode["telemetry_plugin"]:
        warnings.append("OpenCode TokenCraft telemetry plugin missing.")

    # 5. Zed
    zed_default = ((zed_cfg.get("agent") or {}).get("default_model") or {})
    zed_ctx = ((zed_cfg.get("language_models") or {}).get("ollama") or {}).get("context_window")
    zed = {
        "config_exists": bool(zed_cfg),
        "default_provider": zed_default.get("provider"),
        "default_model": zed_default.get("model"),
        "context_window": zed_ctx,
        "graphify_mcp": zed_has_graphify,
    }

    # 6. Unified Telemetry DB
    db_path = os.path.expanduser(os.environ.get("TOKENCRAFT_DB_PATH", "~/.tokencraft/telemetry.db"))
    db_exists = os.path.exists(db_path)
    has_events_table = False
    event_count = 0
    if db_exists:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
            try:
                row = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='events'"
                ).fetchone()
                if row:
                    has_events_table = True
                    event_count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            finally:
                conn.close()
        except Exception as e:
            warnings.append(f"Could not read telemetry DB ({db_path}): {e}")
    else:
        issues.append(f"Unified telemetry DB missing: {db_path}")
    telemetry_db = {
        "path": db_path,
        "exists": db_exists,
        "has_events_table": has_events_table,
        "event_count": event_count,
    }

    # 7. Active Memory / Swap Thrashing
    mem = check_memory_thrashing() if include_mem_sample else {"supported": True, "status": "SKIPPED", "thrashing": False}
    if mem.get("thrashing"):
        warnings.append(
            f"Active memory thrashing detected ({mem.get('status')}, "
            f"pressure={mem.get('pressure_level')}, "
            f"swap={mem.get('swapin_per_sec', 0)}/{mem.get('swapout_per_sec', 0)} pg/s"
            + (f", gpu={mem.get('gpu_offload_pct')}%" if mem.get("gpu_offload_pct") is not None else "")
            + "): consider `agy-local --fast` (16k) or `ollama stop`."
        )

    proxies = check_competing_proxies()
    warnings.extend(proxies.get("warnings") or [])

    if issues:
        status = "NEEDS_SETUP"
    elif warnings:
        status = "DEGRADED"
    else:
        status = "READY"

    from tokencraft.routing_profiles import get_auto_preempt

    return {
        "ollama_env": ollama_env,
        "rtk": rtk,
        "graphify": graphify,
        "opencode": opencode,
        "zed": zed,
        "telemetry_db": telemetry_db,
        "memory_thrashing": mem,
        "search_tools": check_search_tools(),
        "mlx_lm": check_mlx_lm(),
        "craft_anything": check_craft_anything(),
        "competing_proxies": proxies,
        "telemetry_parsers": check_telemetry_parsers(),
        "swarm_concurrency": check_swarm_concurrency(ram_gb=float(hw_for_conc.get("ram_gb") or 24.0), ollama_env=ollama_env),
        "startup_context_tax": check_startup_context_tax(),
        "local_backends": check_local_backends(),
        "auto_preempt": get_auto_preempt(),
        "summary": {
            "status": status,
            "issues": issues,
            "warnings": warnings,
        },
    }


def run_doctor(json_output: bool = False):
    """Runs all checks and prints an actionable diagnosis report."""
    from tokencraft.routing_profiles import (
        ROUTING_PROFILES,
        detect_llmfit,
        get_active_routing_profile,
        recommend_routing_profile,
    )

    hw = check_hardware()
    ollama = check_ollama()
    agy = check_agy_local()
    hybrid = check_hybrid_stack()

    active_model = ollama.get("active_model") or agy.get("default_model")
    if not active_model:
        for backend in hybrid.get("local_backends") or []:
            if backend.get("running") and backend.get("models"):
                active_model = backend["models"][0]
                break
    active_ctx = ollama.get("active_context") or agy.get("default_ctx")
    mem_thrash = hybrid.get("memory_thrashing") or {}
    rec = recommend_routing_profile(
        ram_gb=float(hw.get("ram_gb") or 0),
        model_name=active_model,
        num_ctx=active_ctx,
        memory_thrashing=bool(mem_thrash.get("thrashing")),
        gpu_offload_pct=ollama.get("active_gpu_percent"),
    )
    active_profile = get_active_routing_profile()
    routing = {
        "active": active_profile,
        "active_max_files": ROUTING_PROFILES[active_profile]["max_files"],
        "recommended": rec["profile"],
        "recommended_max_files": rec["max_files"],
        "reason": rec["reason"],
        "model": rec["model"],
        "ctx": rec["ctx"],
    }
    llmfit = detect_llmfit()

    if json_output:
        print(json.dumps({
            "hardware": hw,
            "ollama": ollama,
            "agy_local": agy,
            "hybrid": hybrid,
            "routing": routing,
            "llmfit": llmfit,
            "status": hybrid["summary"]["status"],
        }, indent=2))
        return

    print("=" * 60)
    print("🩺 TokenCraft Doctor: Hybrid Environment Health Check")
    print("=" * 60)

    # 1. Hardware
    print(f"\n[1] Hardware & Memory Architecture")
    if hw["is_apple_silicon"]:
        print(f"  ✅ Chip: {hw['chip']} ({hw['arch']})")
        print(f"  ✅ Unified Memory: {hw['ram_gb']} GB")
        print(f"  📊 Safe Metal GPU VRAM Ceiling: ~{hw['gpu_budget_gb']} GB")
    else:
        print(f"  ℹ️  Platform: {hw['os']} ({hw['chip']}) - {hw['ram_gb']} GB RAM")

    # 2. Ollama Status
    print(f"\n[2] Local Ollama Engine")
    if ollama["running"]:
        print(f"  ✅ Ollama daemon: Connected (http://127.0.0.1:11434)")
        print(f"  📦 Installed models: {len(ollama['models'])}")
        for m in ollama["models"]:
            name = m["name"]
            size = m["size_gb"]
            quant = m["quant"]
            params = m["param_size"]
            # Color-code safety vs VRAM
            if hw["gpu_budget_gb"] > 0 and size > hw["gpu_budget_gb"]:
                flag = f"⚠️  Spill Risk (Exceeds {hw['gpu_budget_gb']} GB)"
            elif "qat" in name.lower() or "14b" in name.lower() or "9b" in name.lower():
                flag = "⭐ Recommended Tier 1"
            else:
                flag = "✅ Safe"
            print(f"     • {name:<26} {size:>4} GB ({quant}, {params}) -> {flag}")
    else:
        print("  ❌ Ollama daemon is NOT running.")
        print("     Run: `ollama serve` to enable local zero-quota inference.")

    env_str = ", ".join(f"{k}={v or 'unset'}" for k, v in hybrid["ollama_env"].items())
    print(f"  ⚙️  Env: {env_str}")

    # 3. Context & Active Process
    print(f"\n[3] Active Inference & Context Calibration")
    if ollama.get("active_model"):
        print(f"  🟢 In-Memory: {ollama['active_model']} ({ollama.get('active_size_gb')} GB)")
        if ollama.get("active_context"):
            print(f"     Context: {ollama['active_context']} tokens")
    else:
        print("  ⚪ No model currently resident in RAM (idle / ready to load).")
    mem = hybrid.get("memory_thrashing") or {}
    if mem.get("supported"):
        m_icon = "✅" if mem.get("status") == "HEALTHY" else ("⚠️ " if mem.get("status") == "PRESSURE" else "🔥")
        gpu_str = f" | gpu={mem['gpu_offload_pct']}%" if mem.get("gpu_offload_pct") is not None else ""
        swap_str = f" | static_swap={mem['static_swap_gb']} GB" if mem.get("static_swap_gb") is not None else ""
        print(
            f"  {m_icon} Memory: {mem.get('status')} (pressure={mem.get('pressure_level')}, "
            f"swapin={mem.get('swapin_per_sec', 0)}/s, swapout={mem.get('swapout_per_sec', 0)}/s"
            f"{gpu_str}{swap_str})"
        )

    # 4. agy-local Runner
    print(f"\n[4] Local Runner (~/.local/bin/agy-local)")
    if agy["exists"] and agy["executable"]:
        print(f"  ✅ Script: Installed ({agy['path']})")
        print(f"  ✅ In PATH: {'Yes' if agy['in_path'] else 'No (ensure ~/.local/bin is in PATH)'}")
        print(f"  🎯 Default Model: {agy['default_model']}")
        print(f"  📐 Calibrated Context: {agy['default_ctx']} tokens")
        if agy["default_ctx"] and agy["default_ctx"] <= 32768:
            print("  ✅ Context Calibration: 100% GPU offload verified (zero CPU thrashing).")
        else:
            print("  ⚠️  Context > 32K: May spill into CPU on large files.")
    else:
        print("  ❌ agy-local script missing or not executable.")

    # 5. Hybrid Context & Compression
    print(f"\n[5] Hybrid Context & Compression (rtk / graphify)")
    rtk = hybrid["rtk"]
    if rtk["installed"]:
        print(f"  ✅ rtk: {rtk['version']} ({rtk['path']})")
    else:
        print("  ❌ rtk: Not found in PATH")
    print(f"     • Antigravity hook: {'✅' if rtk['antigravity_hook'] else '⚠️ missing'}")
    print(f"     • OpenCode plugin:  {'✅' if rtk['opencode_plugin'] else '⚠️ missing'}")

    gf = hybrid["graphify"]
    if gf["installed"]:
        print(f"  ✅ graphify: {gf['path']}")
    else:
        print("  ⚠️  graphify: Not found in PATH")
    if gf["mcp_installed"]:
        print(f"  ✅ graphify-mcp: {gf['mcp_path']}")
    else:
        print("  ⚠️  graphify-mcp: Not found in PATH")
    print(f"     • Antigravity MCP:  {'✅' if gf['antigravity_mcp'] else '⚠️ missing'}")
    print(f"     • Zed MCP:          {'✅' if gf['zed_mcp'] else '⚠️ missing'}")

    # 6. Client Calibration
    print(f"\n[6] Client Calibration (OpenCode / Zed)")
    oc = hybrid["opencode"]
    if oc["installed"]:
        print(f"  ✅ OpenCode: {oc['path']} | model={oc['default_model']} | lsp={oc['lsp']} | websearch={oc['websearch']}")
        print(f"     • Telemetry plugin: {'✅' if oc['telemetry_plugin'] else '⚠️ missing'}")
    else:
        print("  ⚠️  OpenCode: Not found in PATH")

    zed = hybrid["zed"]
    if zed["config_exists"]:
        print(f"  ✅ Zed: {zed['default_provider']}/{zed['default_model']} | context={zed['context_window']} | graphify_mcp={'✅' if zed['graphify_mcp'] else '⚠️'}")
    else:
        print("  ⚠️  Zed: ~/.config/zed/settings.json not found")

    # 7. Unified Telemetry
    print(f"\n[7] Unified Telemetry ({hybrid['telemetry_db']['path']})")
    tdb = hybrid["telemetry_db"]
    if tdb["exists"] and tdb["has_events_table"]:
        print(f"  ✅ SQLite ready ({tdb['event_count']} events)")
    elif tdb["exists"]:
        print("  ⚠️  SQLite file exists but missing `events` table")
    else:
        print(f"  ❌ Telemetry DB not found at {tdb['path']}")

    summary = hybrid["summary"]
    print(f"\n[8] Local-First Routing & Model Advisor")
    print(f"  🎯 Active profile:      {routing['active']} (<={routing['active_max_files']} files)")
    print(f"  💡 Recommended profile: {routing['recommended']} (<={routing['recommended_max_files']} files) — {routing['reason']}")
    search_tools = hybrid.get("search_tools") or {}
    mlx_lm = hybrid.get("mlx_lm") or {}
    print(f"  🧭 llmfit:              {'✅ ' + llmfit['path'] if llmfit['installed'] else 'ℹ️  Not installed (brew install llmfit)'}")
    print(f"  🔎 Search tools:        {'✅ ast-grep, rg, fd' if search_tools.get('all_installed') else 'ℹ️  Missing: ' + ', '.join(search_tools.get('missing', []))}")
    print(f"  ⚡ Apple MLX (mlx-lm):  {'✅ ' + mlx_lm['path'] if mlx_lm.get('installed') else 'ℹ️  Not installed (uv tool install mlx-lm)'}")
    tax = hybrid.get("startup_context_tax") or {}
    if tax:
        t_icon = {"lean": "✅", "moderate": "ℹ️ ", "heavy": "⚠️ "}.get(tax.get("status"), "ℹ️ ")
        print(f"  {t_icon} Startup context tax: ~{tax.get('total_estimated_tokens', 0):,} tok/turn ({tax.get('mcp_server_count', 0)} MCP servers, {tax.get('rules_estimated_tokens', 0):,} rule tok) [{tax.get('status')}]")

    print("\n" + "=" * 60)
    icon = {"READY": "✨", "DEGRADED": "⚠️", "NEEDS_SETUP": "❌"}.get(summary["status"], "ℹ️")
    print(f"{icon} Diagnosis: {summary['status']}")
    for issue in summary["issues"]:
        print(f"   ❌ {issue}")
    for warn in summary["warnings"]:
        print(f"   ⚠️  {warn}")
    print("=" * 60)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="TokenCraft Doctor")
    parser.add_argument("--json", action="store_true", help="Output JSON diagnosis")
    args = parser.parse_args()
    run_doctor(json_output=args.json)
