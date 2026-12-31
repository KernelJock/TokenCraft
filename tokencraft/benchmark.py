"""TokenCraft Benchmark & GPU Control: live tok/s, GPU offload %, unload, and context presets."""

import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import urllib.request
from typing import Any, Dict, List, Optional

from tokencraft.doctor import check_agy_local, check_local_backends, check_ollama
from tokencraft.routing_profiles import load_config, save_config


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
    """Switches calibrated context preset (16k / 24k / 32k) in agy-local, launchctl, and MLX config/plist."""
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

    # Keep MLX max-kv-size calibrated with the selected context preset
    try:
        cfg = load_config()
        cfg["mlx_max_kv_size"] = ctx_val
        save_config(cfg)
    except Exception:
        pass

    plist_path = os.path.expanduser("~/Library/LaunchAgents/com.tokencraft.mlx.plist")
    if os.path.exists(plist_path):
        try:
            with open(plist_path, "rb") as pf:
                plist_data = plistlib.load(pf)
            prog_args = list(plist_data.get("ProgramArguments") or [])
            if "--max-kv-size" in prog_args:
                idx = prog_args.index("--max-kv-size")
                if idx + 1 < len(prog_args):
                    prog_args[idx + 1] = str(ctx_val)
                    plist_data["ProgramArguments"] = prog_args
                    with open(plist_path, "wb") as pf:
                        plistlib.dump(plist_data, pf)
        except Exception:
            pass

    return {
        "ok": True,
        "preset": key,
        "num_ctx": ctx_val,
        "mlx_max_kv_size": ctx_val,
        "model": model_alias,
    }


def preempt_competing_runtimes(target: str = "mlx", dry_run: bool = False) -> Dict[str, Any]:
    """Unloads competing local runtimes so the active GPU engine gets 100% of safe Metal memory."""
    tgt = target.lower().strip()
    if tgt not in ("mlx", "ollama", "all"):
        return {"ok": False, "error": f"Unknown target: {target} (expected mlx, ollama, or all)"}

    unloaded_ollama: List[str] = []
    stopped_mlx = False
    errors: List[str] = []

    if tgt in ("mlx", "all"):
        ollama = check_ollama()
        if ollama.get("running"):
            active = ollama.get("active_model")
            if active:
                if not dry_run:
                    try:
                        req = urllib.request.Request(
                            "http://127.0.0.1:11434/api/generate",
                            data=json.dumps({"model": active, "keep_alive": 0}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                        )
                        with urllib.request.urlopen(req, timeout=10) as resp:
                            resp.read()
                        unloaded_ollama.append(active)
                    except Exception as exc:
                        errors.append(f"Ollama unload failed: {exc}")
                else:
                    unloaded_ollama.append(active)

    if tgt in ("ollama", "all"):
        try:
            proc = subprocess.run(
                ["pgrep", "-f", "mlx_lm.server"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                if not dry_run:
                    subprocess.run(["pkill", "-TERM", "-f", "mlx_lm.server"], check=False, timeout=5)
                stopped_mlx = True
        except Exception as exc:
            errors.append(f"MLX stop check failed: {exc}")

    parts: List[str] = []
    if unloaded_ollama:
        verb = "Would unload" if dry_run else "Unloaded"
        parts.append(f"{verb} Ollama ({', '.join(unloaded_ollama)})")
    if stopped_mlx:
        verb = "Would stop" if dry_run else "Stopped"
        parts.append(f"{verb} mlx_lm.server")
    if not parts:
        message = "No competing local runtimes loaded."
    else:
        message = " · ".join(parts)

    return {
        "ok": len(errors) == 0,
        "target": tgt,
        "dry_run": dry_run,
        "unloaded_ollama": unloaded_ollama,
        "stopped_mlx": stopped_mlx,
        "errors": errors,
        "message": message,
    }


def recommended_mlx_model(ram_gb: float) -> Dict[str, Any]:
    """Returns calibrated 4-bit mlx-community coding model & KV-cache preset for Apple Silicon RAM."""
    if ram_gb >= 48:
        return {
            "model": "mlx-community/Qwen2.5-Coder-32B-Instruct-4bit",
            "ctx": 32768,
            "kv_bits": 8,
        }
    if ram_gb >= 24:
        return {
            "model": "mlx-community/Qwen2.5-Coder-14B-Instruct-4bit",
            "ctx": 24576,
            "kv_bits": 8,
        }
    return {
        "model": "mlx-community/Qwen2.5-Coder-7B-Instruct-4bit",
        "ctx": 16384,
        "kv_bits": 8,
    }


def build_mlx_serve_command(
    ram_gb: float = 24.0,
    model: Optional[str] = None,
    num_ctx: Optional[int] = None,
    kv_bits: int = 8,
    port: int = 8080,
) -> Dict[str, Any]:
    """Builds a calibrated mlx_lm.server command with --max-kv-size and --kv-bits."""
    rec = recommended_mlx_model(ram_gb)
    cfg = load_config()
    selected_model = model or rec["model"]
    selected_ctx = int(num_ctx or cfg.get("mlx_max_kv_size") or rec["ctx"])
    selected_kv_bits = 4 if int(kv_bits) == 4 else 8
    selected_port = int(port)

    argv = [
        "mlx_lm.server",
        "--model",
        selected_model,
        "--port",
        str(selected_port),
        "--max-kv-size",
        str(selected_ctx),
        "--kv-bits",
        str(selected_kv_bits),
    ]
    cmd_str = " ".join(shlex.quote(a) for a in argv)
    return {
        "ok": True,
        "model": selected_model,
        "port": selected_port,
        "max_kv_size": selected_ctx,
        "kv_bits": selected_kv_bits,
        "argv": argv,
        "command": cmd_str,
    }


def write_mlx_launchd_plist(
    model: str,
    num_ctx: int,
    kv_bits: int = 8,
    port: int = 8080,
    plist_path: Optional[str] = None,
    log_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Writes a LaunchAgent plist for calibrated mlx_lm.server without auto-starting it."""
    dst = plist_path or os.path.expanduser("~/Library/LaunchAgents/com.tokencraft.mlx.plist")
    mlx_bin = (
        shutil.which("mlx_lm.server")
        or os.path.expanduser("~/.local/bin/mlx_lm.server")
    )
    resolved_log_dir = log_dir or (
        os.path.join(os.path.dirname(dst), "logs")
        if plist_path
        else os.path.expanduser("~/.tokencraft/logs")
    )
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.makedirs(resolved_log_dir, exist_ok=True)

    selected_kv_bits = 4 if int(kv_bits) == 4 else 8
    plist_data = {
        "Label": "com.tokencraft.mlx",
        "ProgramArguments": [
            mlx_bin,
            "--model",
            model,
            "--port",
            str(int(port)),
            "--max-kv-size",
            str(int(num_ctx)),
            "--kv-bits",
            str(selected_kv_bits),
        ],
        "RunAtLoad": False,
        "KeepAlive": False,
        "StandardOutPath": os.path.join(resolved_log_dir, "mlx_lm.out.log"),
        "StandardErrorPath": os.path.join(resolved_log_dir, "mlx_lm.err.log"),
    }
    with open(dst, "wb") as f:
        plistlib.dump(plist_data, f)

    return {
        "ok": True,
        "plist_path": dst,
        "model": model,
        "port": int(port),
        "max_kv_size": int(num_ctx),
        "kv_bits": selected_kv_bits,
    }
