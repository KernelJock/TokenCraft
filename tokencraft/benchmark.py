"""TokenCraft Benchmark & GPU Control: live tok/s, GPU offload %, unload, and context presets."""

import json
import os
import re
import subprocess
import urllib.request
from typing import Any, Dict, Optional

from tokencraft.doctor import check_agy_local, check_local_backends, check_ollama


def _benchmark_openai_compat(name: str, base_url: str, models: list) -> Dict[str, Any]:
    import time
    target_model = models[0] if models else "default"
    payload = {
        "model": target_model,
        "messages": [{"role": "user", "content": "Reply with exactly: TokenCraft benchmark OK."}],
        "max_tokens": 32,
        "temperature": 0.0,
    }
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(
            f"{base_url}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        dt = max(time.monotonic() - t0, 0.01)
        out_tok = int((res.get("usage") or {}).get("completion_tokens", 16) or 16)
        tok_per_sec = round(out_tok / dt, 1)
        return {
            "ok": True,
            "model": f"{name}: {target_model}",
            "num_ctx": 0,
            "tok_per_sec": tok_per_sec,
            "gpu_offload_pct": None,
            "vram_gb": None,
            "status": f"{name} Active",
        }
    except Exception as exc:
        return {"ok": False, "model": target_model, "error": str(exc)}


def run_benchmark(model: Optional[str] = None, num_ctx: Optional[int] = None) -> Dict[str, Any]:
    """Runs a short local generation and checks tok/s + Metal GPU offload % across Ollama, LM Studio, or MLX."""
    ollama = check_ollama()
    if not ollama.get("running"):
        for b in check_local_backends():
            if b["running"] and b["name"] == "LM Studio":
                return _benchmark_openai_compat("LM Studio", "http://127.0.0.1:1234", b["models"])
            if b["running"] and b["name"] == "MLX / llama-server":
                return _benchmark_openai_compat("MLX / llama-server", "http://127.0.0.1:8080", b["models"])
            if b["running"] and b["name"] == "Docker Model Runner":
                return _benchmark_openai_compat("Docker Model Runner", "http://127.0.0.1:12434/engines/llama.cpp", b["models"])
        return {"ok": False, "error": "No local LLM runtime running (Ollama :11434, LM Studio :1234, MLX/llama-server :8080, Docker Model Runner :12434)."}

    agy = check_agy_local()
    target_model = model or agy.get("default_model") or "gemma4-26b-24k:latest"
    target_ctx = num_ctx or agy.get("default_ctx") or 24576

    installed = [m.get("name") for m in ollama.get("models", []) if m.get("name")]
    if target_model not in installed and installed:
        target_model = installed[0]

    payload = {
        "model": target_model,
        "prompt": "Reply with exactly: TokenCraft Metal GPU benchmark OK.",
        "stream": False,
        "options": {"num_ctx": int(target_ctx), "num_predict": 32},
    }

    try:
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            res = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "model": target_model, "error": str(exc)}

    eval_count = int(res.get("eval_count", 0) or 0)
    eval_ns = int(res.get("eval_duration", 0) or 0)
    tok_per_sec = round(eval_count / (eval_ns / 1e9), 1) if eval_ns > 0 else 0.0

    # Check /api/ps for VRAM vs total size
    gpu_pct = None
    vram_gb = None
    try:
        ps_req = urllib.request.Request("http://127.0.0.1:11434/api/ps")
        with urllib.request.urlopen(ps_req, timeout=3) as resp:
            ps_data = json.loads(resp.read().decode("utf-8"))
            for m in ps_data.get("models", []):
                size = float(m.get("size", 0) or 0)
                vram = float(m.get("size_vram", 0) or 0)
                if size > 0:
                    gpu_pct = round((vram / size) * 100.0, 1)
                    vram_gb = round(vram / (1024 ** 3), 1)
                    break
    except Exception:
        pass

    status = "100% Metal GPU" if (gpu_pct is None or gpu_pct >= 99.0) else f"CPU Spill ({gpu_pct}% GPU)"
    return {
        "ok": True,
        "model": target_model,
        "num_ctx": int(target_ctx),
        "tok_per_sec": tok_per_sec,
        "gpu_offload_pct": gpu_pct,
        "vram_gb": vram_gb,
        "status": status,
    }


def unload_active_model() -> Dict[str, Any]:
    """Unloads any resident Ollama model to reclaim Unified Memory immediately."""
    ollama = check_ollama()
    if not ollama.get("running"):
        return {"ok": False, "error": "Ollama is not running."}
    active = ollama.get("active_model")
    if not active:
        return {"ok": True, "unloaded": None, "message": "No model currently loaded."}

    try:
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=json.dumps({"model": active, "keep_alive": 0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
        return {"ok": True, "unloaded": active, "message": f"Unloaded {active}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def set_context_preset(preset: str) -> Dict[str, Any]:
    """Switches calibrated context preset (16k / 24k / 32k) in agy-local and launchctl."""
    presets = {
        "16k": (16384, "gemma4-26b-16k:latest"),
        "24k": (24576, "gemma4-26b-24k:latest"),
        "32k": (32768, "gemma4-26b-32k:latest"),
    }
    key = preset.lower().strip()
    if key not in presets:
        return {"ok": False, "error": f"Unknown preset: {preset}"}

    ctx_val, model_alias = presets[key]
    agy_path = os.path.expanduser("~/.local/bin/agy-local")
    if os.path.exists(agy_path):
        with open(agy_path, "r", encoding="utf-8") as f:
            txt = f.read()
        txt = re.sub(r'DEFAULT_NUM_CTX\s*=\s*\d+', f'DEFAULT_NUM_CTX = {ctx_val}', txt)
        txt = re.sub(r'DEFAULT_OLLAMA_MODEL\s*=\s*["\'][^"\']+["\']', f'DEFAULT_OLLAMA_MODEL = "{model_alias}"', txt)
        with open(agy_path, "w", encoding="utf-8") as f:
            f.write(txt)

    subprocess.run(["launchctl", "setenv", "OLLAMA_CONTEXT_LENGTH", str(ctx_val)], check=False)
    return {"ok": True, "preset": key, "num_ctx": ctx_val, "model": model_alias}
