"""Routing aggressiveness profiles, hardware+model heuristics, and llmfit integration."""
from __future__ import annotations


import json
import os
import re
import shutil
import subprocess
import time
import urllib.request
from typing import Any, Dict, List, Optional

CONFIG_PATH = os.path.expanduser("~/.tokenwhack/config.json")
CATALOG_CACHE_PATH = os.path.expanduser("~/.tokenwhack/models_catalog_cache.json")
CATALOG_CACHE_TTL_SECONDS = 7 * 24 * 3600
BUNDLED_CATALOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models_catalog.json")
REMOTE_CATALOG_URL = "https://raw.githubusercontent.com/TheronSmash/TokenWhack/master/tokenwhack/models_catalog.json"

ROUTING_START_MARKER = "<!-- tokenwhack:routing:start -->"
ROUTING_END_MARKER = "<!-- tokenwhack:routing:end -->"

ROUTING_PROFILES: Dict[str, Dict[str, Any]] = {
    "conservative": {
        "id": "conservative",
        "label": "Conservative",
        "max_files": 2,
        "summary": "Lint, typos, single-file tests, and borrow-checker fixes (<=2 files).",
        "local_rule": "Delegate scoped single-file or small edits (<=2 files), compiler/borrow-checker fixes, lint cleanup, and unit test loops to `~/.local/bin/agy-local --dir <target_dir> \"<scoped_task>\"`.",
        "cloud_rule": "Keep multi-file feature work, cross-repo architecture, schema migrations, unfamiliar crate discovery, or edits spanning more than 2 files directly in the cloud session.",
    },
    "balanced": {
        "id": "balanced",
        "label": "Balanced",
        "max_files": 3,
        "summary": "Scoped edits with RTK + Graphify, compiler fixes, and tests (<=3 files).",
        "local_rule": "Delegate scoped edits (<=3 files with RTK + Graphify), Rust compiler/borrow-checker fixes, lint cleanup, and unit test loops to `~/.local/bin/agy-local --dir <target_dir> \"<scoped_task>\"`.",
        "cloud_rule": "Keep cross-repo architecture, schema migrations, unfamiliar crate discovery, or edits spanning more than 3 files directly in the cloud session.",
    },
    "aggressive": {
        "id": "aggressive",
        "label": "Aggressive",
        "max_files": 6,
        "summary": "Multi-module edits and feature scaffolding locally (<=6 files).",
        "local_rule": "Delegate multi-module edits and feature scaffolding (<=6 files with RTK + Graphify), compiler/borrow-checker fixes, lint cleanup, and unit test loops to `~/.local/bin/agy-local --dir <target_dir> \"<scoped_task>\"`.",
        "cloud_rule": "Reserve the cloud session for cross-repo architecture, schema migrations, security-critical reviews, edits spanning more than 6 files, or escalations after 2 failed local attempts.",
    },
}

_TIER_ORDER = ["conservative", "balanced", "aggressive"]
_PARAMS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[bB]\b")
_CODER_HINTS = ("coder", "devstral", "codestral", "starcoder", "deepseek-coder", "codegemma", "codellama")


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    path = config_path or CONFIG_PATH
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(data: Dict[str, Any], config_path: Optional[str] = None) -> str:
    path = config_path or CONFIG_PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    return path


def get_active_routing_profile(config_path: Optional[str] = None) -> str:
    cfg = load_config(config_path=config_path)
    profile = str(cfg.get("routing_profile", "balanced")).lower()
    return profile if profile in ROUTING_PROFILES else "balanced"


def get_auto_preempt(config_path: Optional[str] = None) -> bool:
    cfg = load_config(config_path=config_path)
    val = cfg.get("auto_preempt")
    if isinstance(val, bool):
        return val
    return True


def get_concise_output_enabled(config_path: Optional[str] = None) -> bool:
    cfg = load_config(config_path=config_path)
    val = cfg.get("concise_output")
    if isinstance(val, bool):
        return val
    return True


def set_concise_output_enabled(enabled: bool, config_path: Optional[str] = None) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    cfg["concise_output"] = bool(enabled)
    path = save_config(cfg, config_path=config_path)
    return {"ok": True, "concise_output": cfg["concise_output"], "config_path": path}


def set_auto_preempt(enabled: bool, config_path: Optional[str] = None) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    cfg["auto_preempt"] = bool(enabled)
    path = save_config(cfg, config_path=config_path)
    return {"ok": True, "auto_preempt": bool(enabled), "config_path": path}


def recommended_ollama_concurrency(ram_gb: float) -> Dict[str, int]:
    """Selects OLLAMA_NUM_PARALLEL and OLLAMA_MAX_QUEUE by Apple Silicon Unified Memory.

    Explicitly setting OLLAMA_NUM_PARALLEL overrides Ollama 0.40.17+ MLX auto-slot scaling.
    Lowering OLLAMA_MAX_QUEUE (from default 512) bounds Ollama's scheduling backlog
    rather than per-runner semaphore waits.
    """
    if ram_gb >= 60:
        return {"num_parallel": 4, "max_queue": 8}
    if ram_gb >= 32:
        return {"num_parallel": 2, "max_queue": 6}
    return {"num_parallel": 1, "max_queue": 4}


def recommended_ollama_keep_alive(ram_gb: float) -> Dict[str, str]:
    """Balances RAM reclamation against cold-reload latency by Apple Silicon memory tier."""
    if ram_gb >= 60:
        return {
            "keep_alive": "30m",
            "reason": "64 GB+ unified memory has ample headroom to keep models warm and avoid reload tax.",
        }
    if ram_gb >= 32:
        return {
            "keep_alive": "15m",
            "reason": "36–48 GB unified memory balances warm reuse against occasional multitasking reclaim.",
        }
    return {
        "keep_alive": "5m",
        "reason": "16–24 GB unified memory should reclaim RAM quickly between coding bursts to avoid swap.",
    }


DEFAULT_SAFE_OVERFLOW_MODEL = "qwen/qwen3-coder"
OPENROUTER_FANOUT_TOOLS = ("advisor", "fusion", "subagent")


def get_cloud_overflow(config_path: Optional[str] = None) -> bool:
    """Opt-in cheap cloud overflow during local queue congestion (default strictly False)."""
    cfg = load_config(config_path=config_path)
    val = cfg.get("cloud_overflow_enabled")
    return bool(val) if isinstance(val, bool) else False


def get_cloud_overflow_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """Returns full overflow config including optional single-model pinning for OpenRouter."""
    cfg = load_config(config_path=config_path)
    enabled = bool(cfg.get("cloud_overflow_enabled")) if isinstance(cfg.get("cloud_overflow_enabled"), bool) else False
    provider = cfg.get("cloud_overflow_provider")
    model = cfg.get("cloud_overflow_model")
    pin_single = bool(cfg.get("cloud_overflow_pin_single_model", False))
    warning = None
    if enabled and (provider == "openrouter" or (isinstance(model, str) and "/" in model)):
        warning = (
            "OpenRouter overflow is pinned to a single low-cost model. "
            "Do NOT enable server-side fan-out tools (Advisor, Fusion, Subagent) on overflow routes "
            "to prevent hidden multi-model spend."
        )
    return {
        "cloud_overflow_enabled": enabled,
        "provider": provider,
        "model": model,
        "pin_single_model": pin_single,
        "warning": warning,
    }


def set_cloud_overflow(
    enabled: bool,
    overflow_model: Optional[str] = None,
    provider: Optional[str] = None,
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    cfg["cloud_overflow_enabled"] = bool(enabled)
    prov = provider.lower().strip() if isinstance(provider, str) and provider.strip() else None
    is_openrouter = (prov == "openrouter") or (isinstance(overflow_model, str) and "/" in overflow_model)
    warning = None
    if prov:
        cfg["cloud_overflow_provider"] = prov
    if bool(enabled) and is_openrouter:
        pinned_model = (overflow_model or "").strip() or DEFAULT_SAFE_OVERFLOW_MODEL
        cfg["cloud_overflow_provider"] = prov or "openrouter"
        cfg["cloud_overflow_model"] = pinned_model
        cfg["cloud_overflow_pin_single_model"] = True
        warning = (
            f"Pinned OpenRouter overflow to single low-cost model '{pinned_model}'. "
            "Keep server-side fan-out tools (Advisor, Fusion, Subagent) OFF on overflow routes "
            "to avoid hidden multi-model spend."
        )
    elif overflow_model:
        cfg["cloud_overflow_model"] = overflow_model.strip()
    path = save_config(cfg, config_path=config_path)
    return {
        "ok": True,
        "cloud_overflow_enabled": bool(enabled),
        "provider": cfg.get("cloud_overflow_provider"),
        "model": cfg.get("cloud_overflow_model"),
        "pin_single_model": bool(cfg.get("cloud_overflow_pin_single_model", False)),
        "warning": warning,
        "config_path": path,
    }


def step_down_routing_profile(profile: str) -> str:
    """Steps local routing aggressiveness down by one tier (e.g., for low battery / Low Power Mode)."""
    pid = (profile or "balanced").lower().strip()
    if pid not in _TIER_ORDER:
        pid = "balanced"
    idx = _TIER_ORDER.index(pid)
    return _TIER_ORDER[max(0, idx - 1)]


def get_battery_step_down(config_path: Optional[str] = None) -> bool:
    """Whether to automatically step down local routing by one tier on battery <30% or Low Power Mode."""
    cfg = load_config(config_path=config_path)
    val = cfg.get("battery_step_down_enabled")
    return bool(val) if isinstance(val, bool) else False


def set_battery_step_down(enabled: bool, config_path: Optional[str] = None) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    cfg["battery_step_down_enabled"] = bool(enabled)
    path = save_config(cfg, config_path=config_path)
    return {"ok": True, "battery_step_down_enabled": bool(enabled), "config_path": path}


def estimate_model_tok_per_sec(bandwidth_gbs: float, active_ram_gb: float) -> Optional[str]:
    """Estimates decode throughput range (~60–78% effective bandwidth / active parameter GB)."""
    if bandwidth_gbs <= 0 or active_ram_gb <= 0:
        return None
    low = max(1, int(round((bandwidth_gbs * 0.60) / active_ram_gb)))
    high = max(low + 1, int(round((bandwidth_gbs * 0.78) / active_ram_gb)))
    return f"~{low}–{high} tok/s"


def parse_model_params_b(model_name: Optional[str]) -> Optional[float]:
    if not model_name:
        return None
    m = _PARAMS_RE.search(model_name)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def is_coding_model(model_name: Optional[str]) -> bool:
    if not model_name:
        return False
    lowered = model_name.lower()
    return any(hint in lowered for hint in _CODER_HINTS)


def recommend_routing_profile(
    ram_gb: float,
    model_name: Optional[str] = None,
    num_ctx: Optional[int] = None,
    memory_thrashing: bool = False,
    gpu_offload_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """Computes a future-proof routing profile recommendation from hardware + active model signals."""
    params_b = parse_model_params_b(model_name)
    is_coder = is_coding_model(model_name)
    ctx = int(num_ctx) if num_ctx is not None else 0

    if params_b is not None:
        if ((params_b >= 70.0) or (is_coder and params_b >= 30.0)) and ctx >= 32768 and ram_gb >= 32:
            profile = "aggressive"
            kind = "coding" if is_coder else "large"
            reason = f"{model_name} ({kind} {params_b:g}B, {ctx // 1024}K ctx) with {ram_gb:g} GB RAM"
        elif (params_b >= 14.0 and ctx >= 24576 and ram_gb >= 24) or (
            is_coder and params_b >= 14.0 and ctx >= 16384 and ram_gb >= 24
        ):
            profile = "balanced"
            kind = "coding" if is_coder else "model"
            reason = f"{model_name} ({kind} {params_b:g}B, {ctx // 1024}K ctx) with {ram_gb:g} GB RAM"
        else:
            profile = "conservative"
            if model_name:
                ctx_label = f"{ctx // 1024}K ctx" if ctx else "default ctx"
                reason = f"{model_name} ({params_b:g}B, {ctx_label}) suits smaller scoped edits"
            else:
                reason = f"{ram_gb:g} GB RAM suits smaller scoped edits"
    else:
        if ram_gb >= 64:
            profile = "aggressive"
            reason = f"{ram_gb:g} GB unified memory headroom (no model size detected)"
        elif ram_gb >= 24:
            profile = "balanced"
            reason = f"{ram_gb:g} GB unified memory (no model size detected)"
        else:
            profile = "conservative"
            reason = f"{ram_gb:g} GB unified memory (no model size detected)"

    downgrade_reasons = []
    if memory_thrashing:
        downgrade_reasons.append("memory thrashing detected")
    if gpu_offload_pct is not None and gpu_offload_pct < 90.0:
        downgrade_reasons.append(f"GPU offload {gpu_offload_pct:.0f}% (<90%)")

    if downgrade_reasons:
        idx = _TIER_ORDER.index(profile)
        if idx > 0:
            profile = _TIER_ORDER[idx - 1]
        reason = f"{reason}; downgraded due to {', '.join(downgrade_reasons)}"

    return {
        "profile": profile,
        "max_files": ROUTING_PROFILES[profile]["max_files"],
        "reason": reason,
        "model": model_name,
        "params_b": params_b,
        "is_coder": is_coder,
        "ctx": ctx or None,
    }


def render_routing_section(profile_id: str, ram_gb: Optional[float] = None) -> str:
    pid = profile_id if profile_id in ROUTING_PROFILES else "balanced"
    meta = ROUTING_PROFILES[pid]
    slot_cap = recommended_ollama_concurrency(ram_gb if ram_gb is not None else 24.0)["num_parallel"]
    return "\n".join(
        [
            ROUTING_START_MARKER,
            f"## Local-First Routing (Antigravity) — {meta['label']} (<={meta['max_files']} files)",
            "",
            "- Keep the lead orchestrator/planner on cloud; delegate bounded implementation/fix loops locally.",
            f"- {meta['local_rule']}",
            f"- {meta['cloud_rule']}",
            f"- Cap concurrent local subagents to <={slot_cap} (matches this Mac's `OLLAMA_NUM_PARALLEL` Metal slot budget) to avoid swap thrashing.",
            "- 2-attempt circuit breaker: if `agy-local` fails twice on the same issue, inspect `git diff` and escalate to cloud immediately.",
            ROUTING_END_MARKER,
        ]
    )


def upsert_routing_section(existing_text: str, profile_id: str) -> str:
    """Replaces TokenWhack's marker-wrapped routing block (or unmarked heading) without touching user rules."""
    new_block = render_routing_section(profile_id)

    if ROUTING_START_MARKER in existing_text and ROUTING_END_MARKER in existing_text:
        pattern = re.compile(
            re.escape(ROUTING_START_MARKER) + r".*?" + re.escape(ROUTING_END_MARKER),
            re.DOTALL,
        )
        return pattern.sub(new_block, existing_text, count=1)

    legacy_pattern = re.compile(
        r"(?m)^## Local-First Routing.*?(?=^## |\Z)",
        re.DOTALL,
    )
    if legacy_pattern.search(existing_text):
        replaced = legacy_pattern.sub(new_block + "\n\n", existing_text, count=1)
        return replaced.rstrip() + "\n"

    if not existing_text.strip():
        return new_block + "\n"

    return existing_text.rstrip() + "\n\n" + new_block + "\n"


def detect_llmfit() -> Dict[str, Any]:
    candidates = [
        shutil.which("llmfit"),
        os.path.expanduser("~/.local/bin/llmfit"),
        "/opt/homebrew/bin/llmfit",
        "/usr/local/bin/llmfit",
    ]
    for path in candidates:
        if path and os.path.exists(path) and os.access(path, os.X_OK):
            return {"installed": True, "path": path}
    return {"installed": False, "path": None}


def _load_catalog(allow_remote: bool = False) -> Dict[str, Any]:
    # Try cached catalog if fresh
    if not allow_remote and os.path.exists(CATALOG_CACHE_PATH):
        try:
            age = time.time() - os.path.getmtime(CATALOG_CACHE_PATH)
            if age < CATALOG_CACHE_TTL_SECONDS:
                with open(CATALOG_CACHE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict) and data.get("tiers"):
                        return data
        except Exception:
            pass

    if allow_remote:
        try:
            req = urllib.request.Request(
                REMOTE_CATALOG_URL,
                headers={"User-Agent": "TokenWhack/models-catalog"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                if isinstance(data, dict) and data.get("tiers"):
                    os.makedirs(os.path.dirname(CATALOG_CACHE_PATH), exist_ok=True)
                    with open(CATALOG_CACHE_PATH, "w", encoding="utf-8") as f:
                        f.write(raw)
                    return data
        except Exception:
            pass

    with open(BUNDLED_CATALOG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _catalog_models_for_ram(catalog: Dict[str, Any], ram_gb: float) -> List[Dict[str, Any]]:
    tiers = catalog.get("tiers") or []
    for tier in tiers:
        if float(tier.get("min_ram_gb", 0)) <= ram_gb <= float(tier.get("max_ram_gb", 99999)):
            return list(tier.get("models") or [])
    return list(tiers[-1].get("models") or []) if tiers else []


def _attach_bandwidth_estimates(models: List[Dict[str, Any]], bandwidth_gbs: Optional[float]) -> List[Dict[str, Any]]:
    if not bandwidth_gbs or bandwidth_gbs <= 0:
        return models
    out: List[Dict[str, Any]] = []
    for m in models:
        item = dict(m)
        active_gb = item.get("active_ram_gb") or item.get("est_ram_gb") or item.get("estimated_memory_gb")
        if active_gb:
            try:
                est = estimate_model_tok_per_sec(float(bandwidth_gbs), float(active_gb))
                if est:
                    item["est_tok_per_sec"] = est
            except (TypeError, ValueError):
                pass
        out.append(item)
    return out


def _normalize_llmfit_models(models: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalizes llmfit recommend --json fields to TokenWhack's RecommendedModel schema."""
    out: List[Dict[str, Any]] = []
    for m in models:
        if not isinstance(m, dict) or not m.get("name"):
            continue
        item = dict(m)
        if not item.get("quant"):
            q = item.get("quantization") or item.get("best_quant")
            if q:
                item["quant"] = str(q)
        if not item.get("ctx"):
            c = item.get("context") or item.get("effective_context_length") or item.get("context_length")
            if c:
                item["ctx"] = int(c)
        if not item.get("est_ram_gb"):
            ram = item.get("estimated_memory_gb") or item.get("memory_required_gb")
            if ram is not None:
                item["est_ram_gb"] = round(float(ram), 1)
        if not item.get("est_tok_per_sec") and item.get("estimated_tps") is not None:
            try:
                item["est_tok_per_sec"] = f"~{float(item['estimated_tps']):.1f} tok/s"
            except (TypeError, ValueError):
                pass
        if isinstance(item.get("notes"), list):
            item["notes"] = " · ".join(str(x).strip() for x in item["notes"] if str(x).strip()) or None
        fmt = str(item.get("format") or "").lower()
        q_low = str(item.get("quant") or "").lower()
        n_low = str(item["name"]).lower()
        if fmt == "mlx" or "mlx" in q_low or "mlx" in n_low:
            item["format"] = "mlx"
            item["pull_command"] = f"python3 -m mlx_lm server --model {item['name']} --port 8080"
        else:
            item["pull_command"] = f"ollama pull {item['name']}"
        out.append(item)
    return out


def get_model_recommendations(
    ram_gb: float,
    allow_remote: bool = False,
    bandwidth_gbs: Optional[float] = None,
) -> Dict[str, Any]:
    """Queries `llmfit` if installed; otherwise falls back to cached/bundled models_catalog.json."""
    llmfit = detect_llmfit()
    if llmfit["installed"]:
        try:
            proc = subprocess.run(
                [llmfit["path"], "recommend", "--json", "--use-case", "coding", "--limit", "5"],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                payload = json.loads(proc.stdout)
                models = payload.get("models") if isinstance(payload, dict) else payload
                if isinstance(models, list) and models:
                    normalized = _normalize_llmfit_models(models[:5])
                    return {
                        "source": "llmfit",
                        "ram_gb": ram_gb,
                        "memory_bandwidth_gbs": bandwidth_gbs,
                        "models": _attach_bandwidth_estimates(normalized, bandwidth_gbs),
                    }
        except Exception:
            pass

    catalog = _load_catalog(allow_remote=allow_remote)
    return {
        "source": "catalog",
        "ram_gb": ram_gb,
        "memory_bandwidth_gbs": bandwidth_gbs,
        "updated_at": catalog.get("updated_at"),
        "models": _attach_bandwidth_estimates(_catalog_models_for_ram(catalog, ram_gb), bandwidth_gbs),
    }
