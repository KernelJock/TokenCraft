"""TokenWhack Benchmark & GPU Control: live tok/s, GPU offload %, unload, and context presets."""
from __future__ import annotations


import json
import os
import plistlib
import re
import shlex
import shutil
import socket
import subprocess
import urllib.request
from typing import Any, Dict, List, Optional

from tokenwhack.doctor import check_agy_local, check_local_backends, check_ollama
from tokenwhack.routing_profiles import load_config, save_config


def _benchmark_openai_compat(name: str, base_url: str, models: list) -> Dict[str, Any]:
    import time
    target_model = models[0] if models else "default"
    payload = {
        "model": target_model,
        "messages": [{"role": "user", "content": "Reply with exactly: TokenWhack benchmark OK."}],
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
            "cold_reload_sec": None,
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
        "prompt": "Reply with exactly: TokenWhack Metal GPU benchmark OK.",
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
    load_ns = int(res.get("load_duration", 0) or 0)
    tok_per_sec = round(eval_count / (eval_ns / 1e9), 1) if eval_ns > 0 else 0.0
    cold_reload_sec = round(load_ns / 1e9, 2) if load_ns > 0 else 0.0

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
        "cold_reload_sec": cold_reload_sec,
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

    plist_path = os.path.expanduser("~/Library/LaunchAgents/com.tokenwhack.mlx.plist")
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


def pick_free_port(preferred: int = 8080, host: str = "127.0.0.1") -> Dict[str, Any]:
    """Checks whether preferred port is already busy and picks the next free port (plain-English note)."""
    def _is_busy(p: int) -> bool:
        try:
            with socket.create_connection((host, p), timeout=0.15):
                return True
        except OSError:
            return False

    chosen = int(preferred)
    if _is_busy(chosen):
        for candidate in range(chosen + 1, chosen + 11):
            if not _is_busy(candidate):
                chosen = candidate
                break

    collision = chosen != int(preferred)
    return {
        "port": chosen,
        "requested_port": int(preferred),
        "collision": collision,
        "note": (
            f"Port {preferred} was already busy; switched to {chosen} automatically."
            if collision
            else None
        ),
    }


def _find_lms_cli() -> Optional[str]:
    candidates = [
        shutil.which("lms"),
        os.path.expanduser("~/.lmstudio/bin/lms"),
        os.path.expanduser("~/.cache/lm-studio/bin/lms"),
    ]
    for path in candidates:
        if path and os.path.exists(path) and os.access(path, os.X_OK):
            return path
    return None


def _is_lmstudio_reachable() -> bool:
    try:
        req = urllib.request.Request("http://127.0.0.1:1234/v1/models")
        with urllib.request.urlopen(req, timeout=0.5):
            return True
    except Exception:
        return False


def preempt_competing_runtimes(
    target: str = "mlx",
    dry_run: bool = False,
    ram_gb: Optional[float] = None,
) -> Dict[str, Any]:
    """Unloads competing local AI apps (Ollama, LM Studio, mlx_lm.server, oMLX) so one gets full GPU memory."""
    from tokenwhack.doctor import check_hardware
    from tokenwhack.routing_profiles import recommended_ollama_keep_alive

    tgt = target.lower().strip()
    if tgt not in ("mlx", "ollama", "all"):
        return {"ok": False, "error": f"Unknown target: {target} (expected mlx, ollama, or all)"}

    if ram_gb is not None:
        resolved_ram = float(ram_gb)
    else:
        try:
            resolved_ram = round(
                (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) / (1024 ** 3),
                1,
            )
        except Exception:
            resolved_ram = float(check_hardware().get("ram_gb") or 24.0)
    keep_alive_rec = recommended_ollama_keep_alive(resolved_ram)

    unloaded_ollama: List[str] = []
    unloaded_lmstudio = False
    stopped_mlx = False
    stopped_omlx = False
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

    # LM Studio unload (when competing with either Ollama or MLX)
    if tgt in ("mlx", "ollama", "all"):
        lms_bin = _find_lms_cli()
        if lms_bin and _is_lmstudio_reachable():
            if not dry_run:
                try:
                    proc = subprocess.run([lms_bin, "unload", "--all"], capture_output=True, text=True, timeout=10)
                    if proc.returncode == 0:
                        unloaded_lmstudio = True
                except Exception as exc:
                    errors.append(f"LM Studio unload failed: {exc}")
            else:
                unloaded_lmstudio = True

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

        try:
            proc = subprocess.run(
                ["pgrep", "-f", "omlx"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                if not dry_run:
                    subprocess.run(["pkill", "-TERM", "-f", "omlx"], check=False, timeout=5)
                stopped_omlx = True
        except Exception as exc:
            errors.append(f"oMLX stop check failed: {exc}")

    parts: List[str] = []
    verb = "Would unload" if dry_run else "unloaded"
    stop_verb = "Would stop" if dry_run else "stopped"
    if unloaded_ollama:
        parts.append(f"{verb} Ollama ({', '.join(unloaded_ollama)})")
    if unloaded_lmstudio:
        parts.append(f"{verb} LM Studio")
    if stopped_mlx:
        parts.append(f"{stop_verb} MLX server")
    if stopped_omlx:
        parts.append(f"{stop_verb} oMLX")

    if not parts:
        message = "GPU memory is already clear — no competing local AI apps running."
    elif dry_run:
        message = " · ".join(parts)
    else:
        message = "Freed GPU memory: " + ", ".join(parts)

    return {
        "ok": len(errors) == 0,
        "target": tgt,
        "dry_run": dry_run,
        "unloaded_ollama": unloaded_ollama,
        "unloaded_lmstudio": unloaded_lmstudio,
        "stopped_mlx": stopped_mlx,
        "stopped_omlx": stopped_omlx,
        "recommended_keep_alive": keep_alive_rec,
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
            "est_weights_gb": 18.5,
        }
    if ram_gb >= 24:
        return {
            "model": "mlx-community/Qwen2.5-Coder-14B-Instruct-4bit",
            "ctx": 24576,
            "kv_bits": 8,
            "est_weights_gb": 9.0,
        }
    return {
        "model": "mlx-community/Qwen2.5-Coder-7B-Instruct-4bit",
        "ctx": 16384,
        "kv_bits": 8,
        "est_weights_gb": 4.8,
    }


def recommended_disk_cache_gb(ram_gb: float) -> float:
    """Recommends an NVMe disk cache cap (GB) for oMLX / local prefix caching."""
    if ram_gb >= 60:
        return 16.0
    if ram_gb >= 32:
        return 8.0
    return 4.0


def build_mlx_serve_command(
    ram_gb: float = 24.0,
    model: Optional[str] = None,
    num_ctx: Optional[int] = None,
    kv_bits: int = 8,
    port: int = 8080,
    profile: str = "mlx_lm",
    prompt_cache_gb: Optional[float] = None,
    disk_cache_gb: Optional[float] = None,
    check_port: bool = True,
) -> Dict[str, Any]:
    """Builds a calibrated mlx_lm.server or oMLX command with KV size, prompt cache, NVMe cap, and port guard."""
    rec = recommended_mlx_model(ram_gb)
    cfg = load_config()
    selected_profile = "omlx" if str(profile).lower().strip() == "omlx" else "mlx_lm"
    selected_model = model or rec["model"]
    selected_ctx = int(num_ctx or cfg.get("mlx_max_kv_size") or rec["ctx"])
    selected_kv_bits = 4 if int(kv_bits) == 4 else 8

    if prompt_cache_gb is None:
        metal_ceiling = float(ram_gb) * 0.78
        remaining = max(metal_ceiling - float(rec["est_weights_gb"]), 2.0)
        selected_cache_gb = round(max(1.0, min(remaining * 0.28, 12.0)), 1)
    else:
        selected_cache_gb = float(prompt_cache_gb)
    prompt_cache_bytes = int(selected_cache_gb * (1024 ** 3))

    raw_disk_gb = disk_cache_gb if disk_cache_gb is not None else cfg.get("mlx_disk_cache_gb")
    selected_disk_cache_gb = max(0.5, float(raw_disk_gb if raw_disk_gb is not None else recommended_disk_cache_gb(ram_gb)))
    disk_cache_bytes = int(selected_disk_cache_gb * (1024 ** 3))

    port_info = pick_free_port(port) if check_port else {"port": int(port), "collision": False, "note": None}
    selected_port = port_info["port"]

    if selected_profile == "omlx":
        disk_cap_arg = str(int(selected_disk_cache_gb) if selected_disk_cache_gb.is_integer() else round(selected_disk_cache_gb, 1))
        argv = [
            "omlx",
            "serve",
            "--port",
            str(selected_port),
            "--max-kv-size",
            str(selected_ctx),
            "--disk-cache-max-gb",
            disk_cap_arg,
        ]
        cache_note = (
            f"oMLX handles dynamic prompt caching and multi-model routing automatically; "
            f"NVMe disk cache capped at {selected_disk_cache_gb:g} GB."
        )
    else:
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
            "--prompt-cache-bytes",
            str(prompt_cache_bytes),
        ]
        cache_note = (
            f"Auto-capped --prompt-cache-bytes to {selected_cache_gb:g} GB (~28% of free Metal RAM after weights) "
            "to prevent swap. Note: --kv-bits saves RAM by disabling request batching; use --profile omlx for multi-request caching."
        )

    cmd_str = " ".join(shlex.quote(a) for a in argv)
    return {
        "ok": True,
        "profile": selected_profile,
        "model": selected_model,
        "port": selected_port,
        "port_collision": port_info["collision"],
        "port_note": port_info["note"],
        "max_kv_size": selected_ctx,
        "kv_bits": selected_kv_bits,
        "prompt_cache_gb": selected_cache_gb,
        "prompt_cache_bytes": prompt_cache_bytes,
        "disk_cache_gb": selected_disk_cache_gb,
        "disk_cache_bytes": disk_cache_bytes,
        "cache_note": cache_note,
        "argv": argv,
        "command": cmd_str,
    }


def control_mlx_service(
    action: str,
    plist_path: Optional[str] = None,
    ram_gb: float = 24.0,
) -> Dict[str, Any]:
    """Starts, stops, or checks the TokenWhack MLX LaunchAgent with plain-English status."""
    act = action.lower().strip()
    if act not in ("start", "stop", "status"):
        return {"ok": False, "error": f"Unknown action: {action} (expected start, stop, or status)"}

    dst = plist_path or os.path.expanduser("~/Library/LaunchAgents/com.tokenwhack.mlx.plist")
    if act == "status":
        try:
            proc = subprocess.run(["launchctl", "list", "com.tokenwhack.mlx"], capture_output=True, text=True, timeout=3)
            running = proc.returncode == 0
        except Exception:
            running = False
        return {
            "ok": True,
            "action": "status",
            "running": running,
            "plist_path": dst,
            "message": "Background MLX server is running." if running else "Background MLX server is stopped.",
        }

    if act == "start":
        if not os.path.exists(dst):
            rec = recommended_mlx_model(ram_gb)
            write_mlx_launchd_plist(
                model=rec["model"],
                num_ctx=rec["ctx"],
                kv_bits=rec["kv_bits"],
                port=pick_free_port(8080)["port"],
                plist_path=dst,
            )
        proc = subprocess.run(["launchctl", "load", dst], capture_output=True, text=True, timeout=5)
        ok = proc.returncode == 0
        return {
            "ok": ok,
            "action": "start",
            "running": ok,
            "plist_path": dst,
            "message": "Started background MLX server." if ok else (proc.stderr.strip() or "Could not start MLX server."),
        }

    if not os.path.exists(dst):
        return {"ok": True, "action": "stop", "running": False, "plist_path": dst, "message": "Background MLX server is already stopped."}
    proc = subprocess.run(["launchctl", "unload", dst], capture_output=True, text=True, timeout=5)
    ok = proc.returncode == 0
    return {
        "ok": ok,
        "action": "stop",
        "running": False,
        "plist_path": dst,
        "message": "Stopped background MLX server." if ok else (proc.stderr.strip() or "Could not stop MLX server."),
    }


def write_mlx_launchd_plist(
    model: str,
    num_ctx: int,
    kv_bits: int = 8,
    port: int = 8080,
    disk_cache_gb: Optional[float] = None,
    plist_path: Optional[str] = None,
    log_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Writes a LaunchAgent plist for calibrated mlx_lm.server without auto-starting it."""
    dst = plist_path or os.path.expanduser("~/Library/LaunchAgents/com.tokenwhack.mlx.plist")
    mlx_bin = (
        shutil.which("mlx_lm.server")
        or os.path.expanduser("~/.local/bin/mlx_lm.server")
    )
    resolved_log_dir = log_dir or (
        os.path.join(os.path.dirname(dst), "logs")
        if plist_path
        else os.path.expanduser("~/.tokenwhack/logs")
    )
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.makedirs(resolved_log_dir, exist_ok=True)

    selected_kv_bits = 4 if int(kv_bits) == 4 else 8
    plist_data: Dict[str, Any] = {
        "Label": "com.tokenwhack.mlx",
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
    disk_cache_bytes: Optional[int] = None
    if disk_cache_gb is not None:
        disk_cache_bytes = int(max(0.5, float(disk_cache_gb)) * (1024 ** 3))
        plist_data["EnvironmentVariables"] = {
            "TOKENWHACK_DISK_CACHE_MAX_BYTES": str(disk_cache_bytes),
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
        "disk_cache_bytes": disk_cache_bytes,
    }
