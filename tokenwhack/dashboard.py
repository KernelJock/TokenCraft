"""TokenWhack Dashboard Generator: Self-contained, theme-aware MCP App HTML cockpit."""
from __future__ import annotations


import html as html_lib
import json
import os
from .audit import find_transcript, parse_transcript
from .doctor import check_hardware, check_agy_local, check_hybrid_stack, check_ollama


def _render_model_rows(models, empty_label):
    if not models:
        return f'<div class="empty-row">{html_lib.escape(empty_label)}</div>'
    rows = []
    for name, tokens in sorted(models.items(), key=lambda x: -x[1]):
        rows.append(
            '<div class="model-row">'
            f'<span class="model-name" title="{html_lib.escape(str(name))}">{html_lib.escape(str(name))}</span>'
            f'<span class="model-val">{int(tokens):,}</span>'
            "</div>"
        )
    return "\n".join(rows)


def generate_dashboard_html(data=None, output_path=None):
    """Generates a self-contained HTML cockpit compatible with Antigravity MCP Apps CSP."""
    if not data:
        tpath = find_transcript()
        data = parse_transcript(tpath) if tpath else None

    if not data:
        data = {
            "session_id": "idle",
            "cache_hit_rate": 0.0,
            "input_tokens": 0,
            "cache_read_tokens": 0,
            "output_tokens": 0,
            "billed_tokens": 0,
            "total_cloud_tokens": 0,
            "total_turns": 0,
            "cloud_models": {},
            "local": {"runs": 0, "total_tokens": 0, "prompt_tokens": 0, "eval_tokens": 0, "models": {}, "source": "none"},
            "rtk": {"installed": False, "total_commands": 0, "total_input": 0, "total_output": 0, "total_saved": 0, "avg_savings_pct": 0.0},
            "offload_ratio": 0.0,
        }

    session_id = str(data.get("session_id", "unknown"))
    cache_rate = float(data.get("cache_hit_rate", 0.0) or 0.0)
    input_tokens = int(data.get("input_tokens", 0) or 0)
    cache_tokens = int(data.get("cache_read_tokens", 0) or 0)
    output_tokens = int(data.get("output_tokens", 0) or 0)
    billed_tokens = int(data.get("billed_tokens", 0) or 0)
    total_turns = int(data.get("total_turns", 0) or 0)
    cloud_models = data.get("cloud_models") or {}
    local = data.get("local") or {}
    local_tokens = int(local.get("total_tokens", 0) or 0)
    local_runs = int(local.get("runs", 0) or 0)
    local_models = local.get("models") or {}
    local_source = str(local.get("source", "none"))
    offload_rate = float(data.get("offload_ratio", 0.0) or 0.0)
    rtk = data.get("rtk") or {}
    rtk_installed = bool(rtk.get("installed"))
    rtk_cmds = int(rtk.get("total_commands", 0) or 0)
    rtk_saved = int(rtk.get("total_saved", 0) or 0)
    rtk_pct = float(rtk.get("avg_savings_pct", 0.0) or 0.0)
    rtk_badge_cls = "ok" if rtk_installed else "warn"
    rtk_badge_txt = "Active" if rtk_installed else "Not Installed"
    combined_saved = int(data.get("combined_saved_tokens", local_tokens + rtk_saved) or 0)
    combined_ratio = float(data.get("combined_savings_ratio", offload_rate) or 0.0)

    # r=38 -> circumference = 2 * pi * 38 = 238.76
    circumference = 238.76
    cache_offset = max(0.0, circumference - (circumference * (min(100.0, cache_rate) / 100.0)))
    local_offset = max(0.0, circumference - (circumference * (min(100.0, combined_ratio) / 100.0)))
    budget_cap = 1_000_000
    budget_usage = min(100.0, round((billed_tokens / budget_cap) * 100.0, 1)) if billed_tokens else 0.0
    budget_offset = max(0.0, circumference - (circumference * (budget_usage / 100.0)))

    cache_rate_disp = f"{cache_rate:.0f}%" if cache_rate == int(cache_rate) else f"{cache_rate:.1f}%"
    combined_ratio_disp = f"{combined_ratio:.0f}%" if combined_ratio == int(combined_ratio) else f"{combined_ratio:.1f}%"
    budget_disp = f"{budget_usage:.0f}%" if budget_usage == int(budget_usage) else f"{budget_usage:.1f}%"

    hw = check_hardware()
    agy = check_agy_local()
    try:
        ol = check_ollama()
        hybrid = check_hybrid_stack()
    except Exception:
        ol = {"running": False, "models": []}
        hybrid = {}
    mem = hybrid.get("memory_thrashing") or {}
    mem_status = str(mem.get("status", "UNKNOWN"))
    mem_badge_cls = "ok" if mem_status == "HEALTHY" else ("warn" if mem_status == "PRESSURE" else ("err" if mem_status == "THRASHING" else ""))
    mem_pressure = html_lib.escape(str(mem.get("pressure_level", "UNKNOWN")))
    mem_si = int(mem.get("swapin_per_sec", 0) or 0)
    mem_so = int(mem.get("swapout_per_sec", 0) or 0)
    mem_swap = mem.get("static_swap_gb")
    mem_meta_text = (
        f"Pressure: {mem_pressure} · Swap I/O: {mem_si}/{mem_so} pg/s"
        + (f" · Static swap: {mem_swap} GB" if mem_swap is not None else "")
        if mem.get("supported")
        else "Swap sensor unavailable"
    )
    mem_warnings = (hybrid.get("summary") or {}).get("warnings") or []
    mem_alert_text = html_lib.escape(mem_warnings[0]) if mem.get("thrashing") and mem_warnings else ""
    mem_alert_cls = "" if mem_alert_text else " hidden"
    initial_doctor = {
        "hardware": hw,
        "ollama": ol,
        "runner": agy,
        "hybrid": hybrid,
        "status": (hybrid.get("summary") or {}).get("status", "READY"),
    }
    initial_doctor_json = json.dumps(initial_doctor).replace("</", "<\\/")
    chip_name = html_lib.escape(str(hw.get("chip", "Apple Silicon")))
    ram_gb = hw.get("ram_gb", 24.0)
    gpu_budget_gb = hw.get("gpu_budget_gb", 18.7)
    model_name = html_lib.escape(str(agy.get("default_model", "gemma4:26b-a4b-it-qat")))
    calibrated_ctx = int(agy.get("default_ctx") or 16384)
    esc_session = html_lib.escape(session_id)
    esc_source = html_lib.escape(local_source)
    window_id = str(data.get("window", "session") or "session")
    window_label = html_lib.escape(str(data.get("window_label", "This Session") or "This Session"))
    esc_window = html_lib.escape(window_id)
    window_pills = "".join(
        f'<button type="button" class="win-btn{" active" if wid == window_id else ""}" '
        f'data-window="{wid}" onclick="setWindow(\'{wid}\')">{lbl}</button>'
        for wid, lbl in [("session", "Session"), ("today", "Today"), ("7d", "7d"), ("30d", "30d"), ("all", "All")]
    )

    cloud_rows_html = _render_model_rows(cloud_models, "No cloud turns recorded yet.")
    local_rows_html = _render_model_rows(local_models, "No local runs recorded yet.")

    initial_json = json.dumps(data).replace("</", "<\\/")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>TokenWhack Telemetry Cockpit</title>
  <style>
    :root {{
      color-scheme: dark light;
      --bg-primary: var(--color-background-primary, #111318);
      --bg-secondary: var(--color-background-secondary, #1a1d24);
      --bg-tertiary: var(--color-background-tertiary, #232732);
      --text-primary: var(--color-text-primary, #e6e8ec);
      --text-secondary: var(--color-text-secondary, #98a0ad);
      --border-primary: var(--color-border-primary, rgba(255, 255, 255, 0.1));
      --accent-green: #10b981;
      --accent-blue: #3b82f6;
      --accent-purple: #8b5cf6;
      --accent-amber: #f59e0b;
      --accent-red: #ef4444;
      --font-sans: var(--font-sans, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif);
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --radius: 10px;
    }}

    * {{ box-sizing: border-box; }}

    html, body {{
      margin: 0;
      padding: 0;
      background: var(--bg-primary);
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 13px;
      line-height: 1.4;
      -webkit-font-smoothing: antialiased;
    }}

    .shell {{
      max-width: 920px;
      margin: 0 auto;
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}

    .hidden {{ display: none !important; }}

    /* Header */
    .header {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding-bottom: 10px;
      border-bottom: 1px solid var(--border-primary);
    }}

    .brand {{
      display: flex;
      align-items: center;
      gap: 9px;
      min-width: 0;
    }}

    .dot {{
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: var(--accent-green);
      flex-shrink: 0;
      box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.18);
    }}

    .title {{
      margin: 0;
      font-size: 14px;
      font-weight: 600;
      letter-spacing: -0.01em;
      display: flex;
      align-items: center;
      gap: 6px;
    }}

    .badge {{
      font-family: var(--font-mono);
      font-size: 10px;
      font-weight: 600;
      padding: 1px 6px;
      border-radius: 999px;
      background: rgba(59, 130, 246, 0.14);
      color: var(--accent-blue);
      border: 1px solid rgba(59, 130, 246, 0.28);
    }}

    .badge.ok {{
      background: rgba(16, 185, 129, 0.14);
      color: var(--accent-green);
      border-color: rgba(16, 185, 129, 0.28);
    }}

    .badge.warn {{
      background: rgba(245, 158, 11, 0.14);
      color: var(--accent-amber);
      border-color: rgba(245, 158, 11, 0.3);
    }}

    .badge.err {{
      background: rgba(239, 68, 68, 0.14);
      color: var(--accent-red);
      border-color: rgba(239, 68, 68, 0.3);
    }}

    .subtitle {{
      margin: 1px 0 0;
      font-size: 11px;
      color: var(--text-secondary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 440px;
    }}

    .mono {{ font-family: var(--font-mono); }}

    .controls {{
      display: flex;
      align-items: center;
      gap: 6px;
    }}

    .btn {{
      appearance: none;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 5px 10px;
      font-size: 11px;
      font-weight: 500;
      font-family: var(--font-sans);
      color: var(--text-primary);
      background: var(--bg-secondary);
      border: 1px solid var(--border-primary);
      border-radius: 7px;
      cursor: pointer;
      transition: background 0.15s ease, border-color 0.15s ease;
    }}

    .btn:hover {{ background: var(--bg-tertiary); }}
    .btn.doctor-btn {{
      color: var(--accent-purple);
      border-color: rgba(139, 92, 246, 0.32);
      background: rgba(139, 92, 246, 0.08);
    }}
    .btn.doctor-btn:hover {{ background: rgba(139, 92, 246, 0.16); }}

    .toggle {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 4px 8px;
      font-size: 11px;
      color: var(--text-secondary);
      background: var(--bg-secondary);
      border: 1px solid var(--border-primary);
      border-radius: 7px;
      cursor: pointer;
      user-select: none;
    }}

    .toggle input {{ margin: 0; accent-color: var(--accent-blue); }}

    .win-bar {{
      display: inline-flex;
      align-items: center;
      background: var(--bg-secondary);
      border: 1px solid var(--border-primary);
      border-radius: 7px;
      padding: 2px;
      gap: 2px;
    }}

    .win-btn {{
      appearance: none;
      border: none;
      background: transparent;
      color: var(--text-secondary);
      font-family: var(--font-sans);
      font-size: 10.5px;
      font-weight: 500;
      padding: 3px 7px;
      border-radius: 5px;
      cursor: pointer;
    }}

    .win-btn:hover {{ color: var(--text-primary); }}
    .win-btn.active {{
      background: var(--bg-tertiary);
      color: var(--text-primary);
      font-weight: 600;
    }}

    /* Gauges Grid */
    .gauges {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
    }}

    @media (max-width: 520px) {{
      .gauges {{ grid-template-columns: 1fr; }}
    }}

    .card {{
      background: var(--bg-secondary);
      border: 1px solid var(--border-primary);
      border-radius: var(--radius);
      padding: 12px;
    }}

    .gauge-card {{
      display: flex;
      flex-direction: column;
      align-items: center;
      text-align: center;
    }}

    .gauge-wrap {{
      position: relative;
      width: 88px;
      height: 88px;
      margin-bottom: 8px;
    }}

    .gauge-svg {{
      width: 88px;
      height: 88px;
      display: block;
    }}

    .gauge-track {{
      stroke: var(--border-primary);
      opacity: 0.9;
    }}

    .gauge-fill {{
      transform: rotate(-90deg);
      transform-origin: 50% 50%;
      transition: stroke-dashoffset 0.55s cubic-bezier(0.4, 0, 0.2, 1);
    }}

    .gauge-center {{
      position: absolute;
      inset: 0;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
    }}

    .gauge-value {{
      font-family: var(--font-mono);
      font-size: 16px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }}

    .gauge-tag {{
      font-size: 9px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      margin-top: 1px;
    }}

    .gauge-title {{
      font-size: 12px;
      font-weight: 600;
    }}

    .gauge-sub {{
      font-size: 11px;
      color: var(--text-secondary);
      margin-top: 2px;
    }}

    /* Hardware banner */
    .hw-banner {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 10px 12px;
      background: var(--bg-secondary);
      border: 1px solid var(--border-primary);
      border-radius: var(--radius);
    }}

    .hw-left {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}

    .hw-chip {{
      width: 32px;
      height: 32px;
      border-radius: 8px;
      background: rgba(59, 130, 246, 0.14);
      border: 1px solid rgba(59, 130, 246, 0.25);
      color: var(--accent-blue);
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 700;
      font-size: 11px;
      font-family: var(--font-mono);
      flex-shrink: 0;
    }}

    .hw-title {{
      font-weight: 600;
      font-size: 12px;
      display: flex;
      align-items: center;
      gap: 6px;
    }}

    .hw-meta {{
      font-size: 11px;
      color: var(--text-secondary);
      margin-top: 1px;
    }}

    .hw-right {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      font-size: 11px;
      color: var(--text-secondary);
    }}

    .hw-right strong {{
      font-family: var(--font-mono);
      font-weight: 600;
      color: var(--text-primary);
      margin-left: 3px;
    }}

    /* KPI row */
    .stats {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 8px;
    }}

    @media (max-width: 580px) {{
      .stats {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    }}

    .stat-label {{
      font-size: 10.5px;
      color: var(--text-secondary);
      margin-bottom: 3px;
    }}

    .stat-val {{
      font-family: var(--font-mono);
      font-size: 16px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }}

    .stat-note {{
      font-size: 10px;
      margin-top: 2px;
      color: var(--text-secondary);
    }}

    .c-green {{ color: var(--accent-green); }}
    .c-blue {{ color: var(--accent-blue); }}
    .c-purple {{ color: var(--accent-purple); }}
    .c-amber {{ color: var(--accent-amber); }}
    .c-red {{ color: var(--accent-red); }}

    /* Models breakdown */
    .models-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }}

    @media (max-width: 560px) {{
      .models-grid {{ grid-template-columns: 1fr; }}
    }}

    .section-title {{
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-secondary);
      margin: 0 0 8px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}

    .model-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 5px 0;
      border-bottom: 1px solid var(--border-primary);
      font-size: 11.5px;
    }}

    .model-row:last-child {{ border-bottom: none; padding-bottom: 0; }}

    .model-name {{
      font-family: var(--font-mono);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}

    .model-val {{
      font-family: var(--font-mono);
      font-weight: 600;
      flex-shrink: 0;
    }}

    .empty-row {{
      font-size: 11px;
      color: var(--text-secondary);
      font-style: italic;
      padding: 4px 0;
    }}

    /* Doctor panel */
    .doctor-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 8px;
      margin-bottom: 8px;
      border-bottom: 1px solid var(--border-primary);
    }}

    .doctor-title {{
      font-size: 12px;
      font-weight: 600;
      display: flex;
      align-items: center;
      gap: 8px;
    }}

    .doctor-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px 14px;
      font-size: 11.5px;
    }}

    @media (max-width: 520px) {{
      .doctor-grid {{ grid-template-columns: 1fr; }}
    }}

    .check-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 4px 0;
      border-bottom: 1px solid var(--border-primary);
    }}

    .check-key {{ color: var(--text-secondary); }}
    .check-val {{ font-family: var(--font-mono); font-size: 11px; }}

    .doctor-notes {{
      margin-top: 8px;
      font-size: 11px;
      color: var(--accent-amber);
    }}

    .spin {{
      display: inline-block;
      animation: spin 0.9s linear infinite;
    }}

    @keyframes spin {{
      from {{ transform: rotate(0deg); }}
      to {{ transform: rotate(360deg); }}
    }}

    /* Footer */
    .footer {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 6px;
      font-size: 10.5px;
      color: var(--text-secondary);
      padding-top: 2px;
    }}
  </style>
</head>
<body>
  <div class="shell">
    <header class="header">
      <div class="brand">
        <span class="dot"></span>
        <div style="min-width:0">
          <h1 class="title">
            TokenWhack Cockpit
            <span class="badge">v0.1.0</span>
            <span id="window-badge" class="badge ok">{window_label}</span>
          </h1>
          <p class="subtitle">Local-First AI Telemetry &amp; Hardware Calibration · <span id="session-id" class="mono">{esc_session}</span></p>
        </div>
      </div>

      <div class="controls">
        <div class="win-bar" role="tablist" aria-label="Timeframe">{window_pills}</div>
        <button id="refresh-btn" class="btn" type="button" onclick="refreshAudit()">
          <span id="refresh-icon">↻</span>
          <span>Refresh</span>
        </button>
        <label class="toggle">
          <input type="checkbox" id="auto-sync" onchange="toggleAutoSync(this.checked)">
          <span>Auto (5s)</span>
        </label>
        <button class="btn doctor-btn" type="button" onclick="toggleDoctor()">
          <span>Doctor</span>
        </button>
      </div>
    </header>

    <section class="gauges">
      <div class="card gauge-card">
        <div class="gauge-wrap">
          <svg class="gauge-svg" width="88" height="88" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="38" stroke-width="8" fill="none" class="gauge-track" />
            <circle id="cache-circle" cx="50" cy="50" r="38" stroke="#10b981" stroke-width="8"
              stroke-linecap="round" fill="none" stroke-dasharray="{circumference:.2f}"
              stroke-dashoffset="{cache_offset:.2f}" class="gauge-fill" />
          </svg>
          <div class="gauge-center">
            <span id="cache-rate-text" class="gauge-value">{cache_rate_disp}</span>
            <span class="gauge-tag c-green">Cached</span>
          </div>
        </div>
        <div class="gauge-title">Context Cache Hit Rate</div>
        <div class="gauge-sub"><span id="cache-tokens-label">{cache_tokens:,}</span> reused</div>
      </div>

      <div class="card gauge-card">
        <div class="gauge-wrap">
          <svg class="gauge-svg" width="88" height="88" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="38" stroke-width="8" fill="none" class="gauge-track" />
            <circle id="local-circle" cx="50" cy="50" r="38" stroke="#3b82f6" stroke-width="8"
              stroke-linecap="round" fill="none" stroke-dasharray="{circumference:.2f}"
              stroke-dashoffset="{local_offset:.2f}" class="gauge-fill" />
          </svg>
          <div class="gauge-center">
            <span id="offload-rate-text" class="gauge-value">{combined_ratio_disp}</span>
            <span class="gauge-tag c-blue">Saved</span>
          </div>
        </div>
        <div class="gauge-title">Total Saved (Local + RTK)</div>
        <div class="gauge-sub"><span id="combined-saved-label">{combined_saved:,}</span> tok (<span id="local-tokens-label">{local_tokens:,}</span> local + <span id="rtk-saved-inline">{rtk_saved:,}</span> RTK · <span id="local-runs-label">{local_runs}</span> runs)</div>
      </div>

      <div class="card gauge-card">
        <div class="gauge-wrap">
          <svg class="gauge-svg" width="88" height="88" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="38" stroke-width="8" fill="none" class="gauge-track" />
            <circle id="budget-circle" cx="50" cy="50" r="38" stroke="#8b5cf6" stroke-width="8"
              stroke-linecap="round" fill="none" stroke-dasharray="{circumference:.2f}"
              stroke-dashoffset="{budget_offset:.2f}" class="gauge-fill" />
          </svg>
          <div class="gauge-center">
            <span id="budget-usage-text" class="gauge-value">{budget_disp}</span>
            <span class="gauge-tag c-purple">of 1M</span>
          </div>
        </div>
        <div class="gauge-title">Session Billed Tokens</div>
        <div class="gauge-sub"><span id="billed-label">{billed_tokens:,}</span> billed</div>
      </div>
    </section>

    <section class="hw-banner">
      <div class="hw-left">
        <div class="hw-chip">M</div>
        <div>
          <div class="hw-title">
            <span>{chip_name}</span>
            <span class="badge ok">Metal GPU</span>
            <span id="mem-badge" class="badge {mem_badge_cls}">{html_lib.escape(mem_status)}</span>
          </div>
          <div class="hw-meta">
            Unified RAM: <span class="mono">{ram_gb} GB</span> · Safe GPU Ceiling: <span class="mono">{gpu_budget_gb} GB</span> · <span id="mem-meta">{mem_meta_text}</span>
          </div>
          <div id="mem-alert" class="doctor-notes{mem_alert_cls}" style="margin-top:4px">{mem_alert_text}</div>
        </div>
      </div>
      <div class="hw-right">
        <span>Runner:<strong class="c-blue">{model_name}</strong></span>
        <span>Context:<strong class="c-green">{calibrated_ctx:,} tok</strong></span>
      </div>
    </section>

    <section class="stats">
      <div class="card">
        <div class="stat-label">Uncached Input</div>
        <div id="stat-input" class="stat-val">{input_tokens:,}</div>
        <div class="stat-note c-amber">Cold cloud prompt</div>
      </div>
      <div class="card">
        <div class="stat-label">Cache Read</div>
        <div id="stat-cache" class="stat-val c-green">{cache_tokens:,}</div>
        <div class="stat-note c-green">Prefix reused</div>
      </div>
      <div class="card">
        <div class="stat-label">Output Tokens</div>
        <div id="stat-output" class="stat-val">{output_tokens:,}</div>
        <div id="stat-turns" class="stat-note">{total_turns:,} turns</div>
      </div>
      <div class="card">
        <div class="stat-label">Local GPU Tokens</div>
        <div id="stat-local" class="stat-val c-blue">{local_tokens:,}</div>
        <div id="stat-local-src" class="stat-note c-blue">Source: {esc_source}</div>
      </div>
    </section>

    <section class="hw-banner">
      <div class="hw-left">
        <div class="hw-chip" style="color:var(--accent-green);background:rgba(16,185,129,0.14);border-color:rgba(16,185,129,0.28)">RTK</div>
        <div>
          <div class="hw-title">
            <span>CLI Output Compression</span>
            <span id="rtk-badge" class="badge {rtk_badge_cls}">{rtk_badge_txt}</span>
          </div>
          <div class="hw-meta">
            <span id="rtk-cmds" class="mono">{rtk_cmds:,}</span> commands filtered before entering model context
          </div>
        </div>
      </div>
      <div class="hw-right">
        <span>Saved:<strong id="rtk-saved" class="c-green">{rtk_saved:,} tok</strong></span>
        <span>Avg Savings:<strong id="rtk-pct" class="c-green">{rtk_pct:.1f}%</strong></span>
      </div>
    </section>

    <section class="models-grid">
      <div class="card">
        <h2 class="section-title">
          <span>Cloud Models (Billed)</span>
          <span class="c-purple mono">{billed_tokens:,}</span>
        </h2>
        <div id="cloud-models">{cloud_rows_html}</div>
      </div>
      <div class="card">
        <h2 class="section-title">
          <span>Local Models (Zero Quota)</span>
          <span class="c-blue mono">{local_tokens:,}</span>
        </h2>
        <div id="local-models">{local_rows_html}</div>
      </div>
    </section>

    <section id="doctor-panel" class="card hidden">
      <div class="doctor-header">
        <div class="doctor-title">
          <span>Hybrid Preflight Report</span>
          <span id="doctor-status" class="badge">CHECKING</span>
        </div>
        <button class="btn" type="button" onclick="toggleDoctor()">Close</button>
      </div>
      <div id="doctor-grid" class="doctor-grid"></div>
      <div id="doctor-notes" class="doctor-notes"></div>
    </section>

    <footer class="footer">
      <span>Session: <span id="footer-session" class="mono">{html_lib.escape(session_id[:8])}</span></span>
      <span id="bridge-status">Standalone view</span>
      <span id="last-updated">Updated just now</span>
    </footer>
  </div>

  <script>
    const CIRCUMFERENCE = {circumference:.2f};
    const BUDGET_CAP = {budget_cap};
    const INITIAL_DATA = {initial_json};
    const INITIAL_DOCTOR = {initial_doctor_json};

    let autoSyncTimer = null;
    let nextRpcId = 10;
    let bridgeConnected = false;
    let activeWindow = '{esc_window}';
    const pendingRpc = new Map();

    function setWindow(win) {{
      activeWindow = win;
      document.querySelectorAll('.win-btn').forEach(btn => {{
        btn.classList.toggle('active', btn.dataset.window === win);
      }});
      refreshAudit();
    }}

    function esc(str) {{
      return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }}

    function fmtPct(v) {{
      const n = Number(v) || 0;
      return (Number.isInteger(n) ? n.toFixed(0) : n.toFixed(1)) + '%';
    }}

    function applyHostStyles(ctx) {{
      if (!ctx || typeof ctx !== 'object') return;
      if (ctx.theme) {{
        document.documentElement.setAttribute('data-theme', ctx.theme);
      }}
      const vars = ctx.styles && ctx.styles.variables;
      if (vars && typeof vars === 'object') {{
        const root = document.documentElement.style;
        for (const [key, val] of Object.entries(vars)) {{
          if (typeof val === 'string') root.setProperty(key, val);
        }}
      }}
    }}

    function renderModelList(elId, models, emptyText) {{
      const el = document.getElementById(elId);
      if (!el) return;
      const entries = Object.entries(models || {{}}).sort((a, b) => (b[1] || 0) - (a[1] || 0));
      if (!entries.length) {{
        el.innerHTML = '<div class="empty-row">' + esc(emptyText) + '</div>';
        return;
      }}
      el.innerHTML = entries
        .map(([name, tok]) => (
          '<div class="model-row">' +
            '<span class="model-name" title="' + esc(name) + '">' + esc(name) + '</span>' +
            '<span class="model-val">' + Number(tok || 0).toLocaleString() + '</span>' +
          '</div>'
        ))
        .join('');
    }}

    function updateDashboard(data) {{
      if (!data || typeof data !== 'object') return;
      const cacheRate = Number(data.cache_hit_rate) || 0;
      const offloadRate = Number(data.offload_ratio) || 0;
      const inputTokens = Number(data.input_tokens) || 0;
      const cacheTokens = Number(data.cache_read_tokens) || 0;
      const outputTokens = Number(data.output_tokens) || 0;
      const billedTokens = Number(data.billed_tokens) || 0;
      const totalTurns = Number(data.total_turns) || 0;
      const local = data.local || {{}};
      const localRuns = Number(local.runs) || 0;
      const localTokens = Number(local.total_tokens) || 0;
      const rtk = data.rtk || {{}};
      const rtkSaved = Number(rtk.total_saved) || 0;
      const combinedSaved = Number(data.combined_saved_tokens != null ? data.combined_saved_tokens : (localTokens + rtkSaved)) || 0;
      const combinedRatio = Number(data.combined_savings_ratio != null ? data.combined_savings_ratio : offloadRate) || 0;
      const budgetUsage = Math.min(100, Math.round((billedTokens / BUDGET_CAP) * 1000) / 10);

      document.getElementById('cache-circle').style.strokeDashoffset =
        Math.max(0, CIRCUMFERENCE - (CIRCUMFERENCE * Math.min(100, cacheRate) / 100)).toFixed(2);
      document.getElementById('local-circle').style.strokeDashoffset =
        Math.max(0, CIRCUMFERENCE - (CIRCUMFERENCE * Math.min(100, combinedRatio) / 100)).toFixed(2);
      document.getElementById('budget-circle').style.strokeDashoffset =
        Math.max(0, CIRCUMFERENCE - (CIRCUMFERENCE * budgetUsage / 100)).toFixed(2);

      document.getElementById('cache-rate-text').textContent = fmtPct(cacheRate);
      document.getElementById('offload-rate-text').textContent = fmtPct(combinedRatio);
      document.getElementById('budget-usage-text').textContent = fmtPct(budgetUsage);

      document.getElementById('cache-tokens-label').textContent = cacheTokens.toLocaleString();
      document.getElementById('combined-saved-label').textContent = combinedSaved.toLocaleString();
      document.getElementById('rtk-saved-inline').textContent = rtkSaved.toLocaleString();
      document.getElementById('local-runs-label').textContent = localRuns.toLocaleString();
      document.getElementById('local-tokens-label').textContent = localTokens.toLocaleString();
      document.getElementById('billed-label').textContent = billedTokens.toLocaleString();

      document.getElementById('stat-input').textContent = inputTokens.toLocaleString();
      document.getElementById('stat-cache').textContent = cacheTokens.toLocaleString();
      document.getElementById('stat-output').textContent = outputTokens.toLocaleString();
      document.getElementById('stat-turns').textContent = totalTurns.toLocaleString() + ' turns';
      document.getElementById('stat-local').textContent = localTokens.toLocaleString();
      document.getElementById('stat-local-src').textContent = 'Source: ' + (local.source || 'none');

      const rtkBadge = document.getElementById('rtk-badge');
      if (rtkBadge) {{
        const installed = Boolean(rtk.installed);
        rtkBadge.textContent = installed ? 'Active' : 'Not Installed';
        rtkBadge.className = 'badge ' + (installed ? 'ok' : 'warn');
        document.getElementById('rtk-cmds').textContent = Number(rtk.total_commands || 0).toLocaleString();
        document.getElementById('rtk-saved').textContent = Number(rtk.total_saved || 0).toLocaleString() + ' tok';
        document.getElementById('rtk-pct').textContent = (Number(rtk.avg_savings_pct) || 0).toFixed(1) + '%';
      }}

      if (data.session_id) {{
        document.getElementById('session-id').textContent = data.session_id;
        document.getElementById('footer-session').textContent = String(data.session_id).slice(0, 8);
      }}
      if (data.window_label) {{
        document.getElementById('window-badge').textContent = data.window_label;
      }}
      if (data.window) {{
        activeWindow = data.window;
        document.querySelectorAll('.win-btn').forEach(btn => {{
          btn.classList.toggle('active', btn.dataset.window === activeWindow);
        }});
      }}

      renderModelList('cloud-models', data.cloud_models, 'No cloud turns recorded yet.');
      renderModelList('local-models', local.models, 'No local runs recorded yet.');
      document.getElementById('last-updated').textContent = 'Updated ' + new Date().toLocaleTimeString();
    }}

    function renderDoctor(doc) {{
      const badge = document.getElementById('doctor-status');
      const grid = document.getElementById('doctor-grid');
      const notes = document.getElementById('doctor-notes');
      const status = (doc && doc.status) || 'UNKNOWN';
      badge.textContent = status;
      badge.className = 'badge ' + (status === 'READY' ? 'ok' : (status === 'DEGRADED' ? 'warn' : 'err'));

      const hy = (doc && doc.hybrid) || {{}};
      const rows = [
        ['Ollama', doc && doc.ollama && doc.ollama.running ? 'Connected' : 'Offline'],
        ['Context Env', (hy.ollama_env && hy.ollama_env.OLLAMA_CONTEXT_LENGTH) || 'default'],
        ['KV Cache', (hy.ollama_env && hy.ollama_env.OLLAMA_KV_CACHE_TYPE) || 'default'],
        ['rtk', hy.rtk && hy.rtk.installed ? (hy.rtk.version || 'installed') : 'missing'],
        ['rtk Hooks', (hy.rtk && hy.rtk.antigravity_hook ? 'AGY OK' : 'AGY --') + ' · ' + (hy.rtk && hy.rtk.opencode_plugin ? 'OC OK' : 'OC --')],
        ['graphify MCP', (hy.graphify && hy.graphify.antigravity_mcp ? 'AGY OK' : 'AGY --') + ' · ' + (hy.graphify && hy.graphify.zed_mcp ? 'Zed OK' : 'Zed --')],
        ['OpenCode', hy.opencode && hy.opencode.installed ? (hy.opencode.default_model || 'installed') : 'missing'],
        ['Zed', hy.zed && hy.zed.config_exists ? (hy.zed.default_model || 'configured') : 'missing'],
        ['Telemetry DB', hy.telemetry_db && hy.telemetry_db.exists ? (hy.telemetry_db.event_count + ' events') : 'missing'],
        ['Memory Health', hy.memory_thrashing && hy.memory_thrashing.supported
          ? (hy.memory_thrashing.status + ' (' + hy.memory_thrashing.pressure_level + ', ' + ((hy.memory_thrashing.swapin_per_sec || 0) + (hy.memory_thrashing.swapout_per_sec || 0)) + ' pg/s)')
          : 'n/a'],
      ];
      grid.innerHTML = rows.map(([k, v]) => (
        '<div class="check-row"><span class="check-key">' + esc(k) + '</span><span class="check-val">' + esc(v) + '</span></div>'
      )).join('');

      const summary = hy.summary || {{}};
      const msgs = []
        .concat((summary.issues || []).map(x => 'Issue: ' + x))
        .concat((summary.warnings || []).map(x => 'Warning: ' + x));
      notes.textContent = msgs.join(' · ');

      const mem = hy.memory_thrashing || {{}};
      const memBadge = document.getElementById('mem-badge');
      const memMeta = document.getElementById('mem-meta');
      const memAlert = document.getElementById('mem-alert');
      if (memBadge && mem.supported) {{
        const ms = mem.status || 'UNKNOWN';
        memBadge.textContent = ms;
        memBadge.className = 'badge ' + (ms === 'HEALTHY' ? 'ok' : (ms === 'PRESSURE' ? 'warn' : (ms === 'THRASHING' ? 'err' : '')));
      }}
      if (memMeta && mem.supported) {{
        memMeta.textContent = 'Pressure: ' + (mem.pressure_level || 'UNKNOWN') +
          ' · Swap I/O: ' + (mem.swapin_per_sec || 0) + '/' + (mem.swapout_per_sec || 0) + ' pg/s' +
          (mem.static_swap_gb != null ? ' · Static swap: ' + mem.static_swap_gb + ' GB' : '');
      }}
      if (memAlert) {{
        const warnText = mem.thrashing && summary.warnings && summary.warnings[0] ? summary.warnings[0] : '';
        memAlert.textContent = warnText;
        memAlert.classList.toggle('hidden', !warnText);
      }}
    }}

    function callServerTool(name, args) {{
      if (!window.parent || window.parent === window || !bridgeConnected) {{
        return Promise.reject(new Error('MCP host bridge not connected'));
      }}
      const id = nextRpcId++;
      return new Promise((resolve, reject) => {{
        const timer = setTimeout(() => {{
          pendingRpc.delete(id);
          reject(new Error('Tool call timed out: ' + name));
        }}, 15000);
        pendingRpc.set(id, {{ resolve, reject, timer }});
        window.parent.postMessage({{
          jsonrpc: '2.0',
          id,
          method: 'tools/call',
          params: {{ name, arguments: args || {{}} }},
        }}, '*');
      }});
    }}

    async function refreshAudit() {{
      const icon = document.getElementById('refresh-icon');
      icon.classList.add('spin');
      try {{
        const res = await callServerTool('tokenwhack_audit', {{ window: activeWindow }});
        const text = res && res.content && res.content[0] && res.content[0].text;
        if (text) updateDashboard(JSON.parse(text));
      }} catch (_err) {{
        document.getElementById('bridge-status').textContent = bridgeConnected ? 'Refresh failed' : 'Standalone view';
      }} finally {{
        icon.classList.remove('spin');
      }}
    }}

    function toggleAutoSync(enabled) {{
      if (autoSyncTimer) {{
        clearInterval(autoSyncTimer);
        autoSyncTimer = null;
      }}
      if (enabled && bridgeConnected) {{
        autoSyncTimer = setInterval(refreshAudit, 5000);
      }}
    }}

    async function toggleDoctor() {{
      const panel = document.getElementById('doctor-panel');
      if (!panel.classList.contains('hidden')) {{
        panel.classList.add('hidden');
        return;
      }}
      panel.classList.remove('hidden');
      if (INITIAL_DOCTOR) renderDoctor(INITIAL_DOCTOR);
      try {{
        const res = await callServerTool('tokenwhack_doctor', {{}});
        const text = res && res.content && res.content[0] && res.content[0].text;
        if (text) renderDoctor(JSON.parse(text));
      }} catch (_err) {{
        if (!INITIAL_DOCTOR) {{
          document.getElementById('doctor-status').textContent = 'UNAVAILABLE';
          document.getElementById('doctor-grid').innerHTML =
            '<div class="empty-row">Open inside Antigravity to run live MCP doctor checks.</div>';
        }}
      }}
    }}

    // Register message listener BEFORE ui/initialize so no notification is missed.
    window.addEventListener('message', (event) => {{
      const msg = event.data;
      if (!msg || typeof msg !== 'object') return;

      if (msg.method === 'ping' && msg.id !== undefined) {{
        window.parent.postMessage({{ jsonrpc: '2.0', id: msg.id, result: {{}} }}, '*');
        return;
      }}

      if (msg.id === 1 && msg.result) {{
        bridgeConnected = true;
        document.getElementById('bridge-status').textContent = 'Live MCP connected';
        applyHostStyles(msg.result.hostContext);
        window.parent.postMessage({{
          jsonrpc: '2.0',
          method: 'ui/notifications/initialized',
          params: {{}},
        }}, '*');
        notifySize();
        refreshAudit();
        return;
      }}

      if (msg.id === 1 && msg.error) {{
        document.getElementById('bridge-status').textContent = 'Handshake error: ' + (msg.error.message || 'rejected');
        return;
      }}

      if (msg.id !== undefined && pendingRpc.has(msg.id)) {{
        const entry = pendingRpc.get(msg.id);
        pendingRpc.delete(msg.id);
        clearTimeout(entry.timer);
        if (msg.error) entry.reject(new Error(msg.error.message || 'RPC error'));
        else entry.resolve(msg.result);
        return;
      }}

      if (msg.method === 'ui/notifications/host-context-changed') {{
        applyHostStyles(msg.params);
      }} else if (msg.method === 'ui/notifications/tool-result') {{
        const sc = msg.params && msg.params.structuredContent;
        const alt = msg.params && msg.params.result && msg.params.result.structuredContent;
        if (sc || alt) updateDashboard(sc || alt);
      }}
    }});

    function notifySize() {{
      if (!window.parent || window.parent === window) return;
      const rect = document.body.getBoundingClientRect();
      window.parent.postMessage({{
        jsonrpc: '2.0',
        method: 'ui/notifications/size-changed',
        params: {{ width: Math.ceil(rect.width), height: Math.ceil(rect.height) }},
      }}, '*');
    }}

    if (typeof ResizeObserver !== 'undefined') {{
      new ResizeObserver(() => notifySize()).observe(document.body);
    }}

    // Start SEP-1865 handshake when framed inside Antigravity.
    if (window.parent && window.parent !== window) {{
      window.parent.postMessage({{
        jsonrpc: '2.0',
        id: 1,
        method: 'ui/initialize',
        params: {{
          appInfo: {{ name: 'TokenWhack', version: '0.1.0' }},
          protocolVersion: '2026-01-26',
          appCapabilities: {{}},
        }},
      }}, '*');
    }}
  </script>
</body>
</html>
"""

    if not output_path:
        output_path = os.path.expanduser(
            f"~/.gemini/antigravity/brain/{session_id}/tokenwhack_dashboard.html"
        )

    try:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
    except Exception as e:
        print(f"Error saving dashboard: {e}")

    return html
