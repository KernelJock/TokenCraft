"""Runaway loop, zero-Git-progress stall, and compaction-fatigue watchdog (stdlib only)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from typing import Any, Dict, List, Optional

from tokencraft.routing_profiles import load_config, save_config

WATCHDOG_STATE_PATH = os.path.expanduser("~/.tokencraft/watchdog_state.json")

DEFAULT_WATCHDOG_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "window_minutes": 5,
    "uncached_threshold": 150_000,
    "non_git_uncached_threshold": 250_000,
    "turn_threshold": 12,
    "cooldown_minutes": 10,
    "compaction_nudge_threshold": 3,
}


def get_watchdog_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    raw = cfg.get("watchdog") if isinstance(cfg.get("watchdog"), dict) else {}
    merged = dict(DEFAULT_WATCHDOG_CONFIG)
    for k in DEFAULT_WATCHDOG_CONFIG:
        if k in raw and raw[k] is not None:
            merged[k] = raw[k]
    return merged


def configure_watchdog(
    enabled: Optional[bool] = None,
    uncached_threshold: Optional[int] = None,
    window_minutes: Optional[int] = None,
    turn_threshold: Optional[int] = None,
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    cfg = load_config(config_path=config_path)
    wd = get_watchdog_config(config_path=config_path)
    if enabled is not None:
        wd["enabled"] = bool(enabled)
    if uncached_threshold is not None:
        wd["uncached_threshold"] = max(10_000, int(uncached_threshold))
    if window_minutes is not None:
        wd["window_minutes"] = max(1, int(window_minutes))
    if turn_threshold is not None:
        wd["turn_threshold"] = max(3, int(turn_threshold))
    cfg["watchdog"] = wd
    save_config(cfg, config_path=config_path)
    return {"ok": True, "config": wd}


def _load_state(state_path: Optional[str] = None) -> Dict[str, Any]:
    path = state_path or WATCHDOG_STATE_PATH
    if not os.path.exists(path):
        return {"snooze_until": 0, "cooldowns": {}, "dismissed": [], "active_alerts": []}
    try:
        data = json.loads(open(path, "r", encoding="utf-8").read() or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {"snooze_until": 0, "cooldowns": {}, "dismissed": [], "active_alerts": []}


def _save_state(state: Dict[str, Any], state_path: Optional[str] = None) -> None:
    path = state_path or WATCHDOG_STATE_PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
        f.write("\n")


def get_git_workspace_signature(workspace_dir: str) -> Dict[str, Any]:
    """Returns HEAD commit hash + SHA-256 of status/diff stat, or is_git=False gracefully."""
    if not workspace_dir or not os.path.isdir(workspace_dir):
        return {"is_git": False, "head": None, "diff_hash": None}
    try:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=workspace_dir,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        ).strip()
        status = subprocess.check_output(
            ["git", "status", "--porcelain"],
            cwd=workspace_dir,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        diff_stat = subprocess.check_output(
            ["git", "diff", "--stat"],
            cwd=workspace_dir,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        digest = hashlib.sha256((status + "\n" + diff_stat).encode("utf-8")).hexdigest()[:16]
        return {"is_git": True, "head": head, "diff_hash": digest}
    except Exception:
        return {"is_git": False, "head": None, "diff_hash": None}


def evaluate_session_watchdog(
    session_id: str,
    workspace_dir: str,
    uncached_tokens_in_window: int,
    turns_in_window: int,
    git_sig_start: Dict[str, Any],
    git_sig_now: Dict[str, Any],
    compaction_count: int = 0,
    config: Optional[Dict[str, Any]] = None,
    state: Optional[Dict[str, Any]] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Evaluates a single active session for runaway loops or compaction fatigue."""
    cfg = dict(DEFAULT_WATCHDOG_CONFIG)
    if config:
        cfg.update(config)
    if not cfg.get("enabled", True):
        return {"triggered": False, "alerts": [], "suppressed_reason": "disabled"}

    st = state if state is not None else {"snooze_until": 0, "cooldowns": {}, "dismissed": []}
    now = float(now_ts if now_ts is not None else time.time())
    if float(st.get("snooze_until") or 0) > now:
        return {"triggered": False, "alerts": [], "suppressed_reason": "snoozed"}

    cooldown_sec = int(cfg.get("cooldown_minutes", 10)) * 60
    cooldowns = st.setdefault("cooldowns", {})
    dismissed = set(st.get("dismissed") or [])
    alerts: List[Dict[str, Any]] = []
    ws_name = os.path.basename(workspace_dir.rstrip("/")) if workspace_dir else session_id

    is_git = bool(git_sig_start.get("is_git") and git_sig_now.get("is_git"))
    zero_progress = (
        is_git
        and git_sig_start.get("head") == git_sig_now.get("head")
        and git_sig_start.get("diff_hash") == git_sig_now.get("diff_hash")
    )

    runaway_hit = False
    if is_git:
        if zero_progress and (
            uncached_tokens_in_window >= int(cfg["uncached_threshold"])
            or turns_in_window >= int(cfg["turn_threshold"])
        ):
            runaway_hit = True
    else:
        if uncached_tokens_in_window >= int(cfg["non_git_uncached_threshold"]):
            runaway_hit = True

    if runaway_hit:
        alert_id = f"runaway:{session_id}"
        last_sent = float(cooldowns.get(alert_id) or 0)
        if alert_id not in dismissed and (now - last_sent) >= cooldown_sec:
            alerts.append({
                "id": alert_id,
                "kind": "runaway_loop",
                "severity": "high" if uncached_tokens_in_window >= int(cfg["uncached_threshold"]) * 1.5 else "medium",
                "session_id": session_id,
                "workspace": ws_name,
                "workspace_path": workspace_dir,
                "uncached_tokens_5m": int(uncached_tokens_in_window),
                "turns_5m": int(turns_in_window),
                "message": (
                    f"{ws_name}: {int(uncached_tokens_in_window):,} uncached tokens in "
                    f"{cfg['window_minutes']}m with no Git progress."
                ),
            })
            cooldowns[alert_id] = now

    comp_thresh = int(cfg.get("compaction_nudge_threshold", 3))
    if compaction_count >= comp_thresh:
        cid = f"compact:{session_id}:{compaction_count}"
        last_sent = float(cooldowns.get(cid) or 0)
        if cid not in dismissed and (now - last_sent) >= cooldown_sec:
            alerts.append({
                "id": cid,
                "kind": "compaction_fatigue",
                "severity": "medium",
                "session_id": session_id,
                "workspace": ws_name,
                "workspace_path": workspace_dir,
                "uncached_tokens_5m": int(uncached_tokens_in_window),
                "turns_5m": int(turns_in_window),
                "message": f"Session compacted {compaction_count}× — start a fresh task to avoid context-degradation overhead",
            })
            cooldowns[cid] = now

    return {"triggered": len(alerts) > 0, "alerts": alerts, "suppressed_reason": None}


def snooze_watchdog(minutes: int = 15, state_path: Optional[str] = None) -> Dict[str, Any]:
    st = _load_state(state_path=state_path)
    until = time.time() + max(1, int(minutes)) * 60
    st["snooze_until"] = until
    _save_state(st, state_path=state_path)
    return {"ok": True, "snoozed_minutes": int(minutes), "snooze_until": until}


def dismiss_watchdog_alert(alert_id: Optional[str] = None, state_path: Optional[str] = None) -> Dict[str, Any]:
    st = _load_state(state_path=state_path)
    dismissed = list(st.get("dismissed") or [])
    active = list(st.get("active_alerts") or [])
    if alert_id:
        if alert_id not in dismissed:
            dismissed.append(alert_id)
        active = [a for a in active if a.get("id") != alert_id]
    else:
        for a in active:
            if a.get("id") and a["id"] not in dismissed:
                dismissed.append(a["id"])
        active = []
    st["dismissed"] = dismissed[-50:]
    st["active_alerts"] = active
    _save_state(st, state_path=state_path)
    return {"ok": True, "active_alerts": active}


def simulate_watchdog_alert(workspace: str = "demo-repo", uncached_tokens: int = 185_000) -> Dict[str, Any]:
    """Dry-run simulated watchdog alert for `tokencraft watchdog test`."""
    return {
        "ok": True,
        "dry_run": True,
        "alert": {
            "id": "runaway:simulated-test",
            "kind": "runaway_loop",
            "severity": "medium",
            "session_id": "simulated-test",
            "workspace": workspace,
            "workspace_path": os.getcwd(),
            "uncached_tokens_5m": int(uncached_tokens),
            "turns_5m": 14,
            "message": f"{workspace}: {int(uncached_tokens):,} uncached tokens in 5m with no Git progress (simulated).",
        },
    }


def get_watchdog_status(config_path: Optional[str] = None, state_path: Optional[str] = None) -> Dict[str, Any]:
    cfg = get_watchdog_config(config_path=config_path)
    st = _load_state(state_path=state_path)
    now = time.time()
    snoozed = float(st.get("snooze_until") or 0) > now
    active = [] if snoozed else list(st.get("active_alerts") or [])
    return {
        "enabled": bool(cfg.get("enabled", True)),
        "window_minutes": int(cfg.get("window_minutes", 5)),
        "uncached_threshold": int(cfg.get("uncached_threshold", 150_000)),
        "turn_threshold": int(cfg.get("turn_threshold", 12)),
        "compaction_nudge_threshold": int(cfg.get("compaction_nudge_threshold", 3)),
        "snoozed": snoozed,
        "active_alerts": active,
    }
