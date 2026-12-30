"""TokenCraft Dashboard Generator: Dynamic SVG Gauge & Metric Cockpit HTML View."""

import os
from .audit import find_transcript, parse_transcript
from .doctor import check_hardware, check_ollama, check_agy_local

def generate_dashboard_html(data=None, output_path=None):
    """Generates an interactive, auto-refreshing HTML cockpit with live SVG gauges."""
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
            "local": {"runs": 0, "total_tokens": 0, "prompt_tokens": 0, "eval_tokens": 0},
            "offload_ratio": 0.0
        }

    session_id = data.get("session_id", "unknown")
    cache_rate = data.get("cache_hit_rate", 0.0)
    input_tokens = data.get("input_tokens", 0)
    cache_tokens = data.get("cache_read_tokens", 0)
    output_tokens = data.get("output_tokens", 0)
    billed_tokens = data.get("billed_tokens", 0)
    total_turns = data.get("total_turns", 0)
    local = data.get("local", {})
    local_tokens = local.get("total_tokens", 0)
    local_runs = local.get("runs", 0)
    offload_rate = data.get("offload_ratio", 0.0)

    # Circumference of r=40 is ~251.32
    circumference = 251.32
    cache_offset = max(0, circumference - (circumference * (cache_rate / 100.0)))
    local_offset = max(0, circumference - (circumference * (min(100.0, offload_rate) / 100.0)))

    # Session budget estimation
    budget_usage = min(100.0, round((billed_tokens / 1_000_000) * 100, 1)) if billed_tokens else 0.0
    budget_offset = max(0, circumference - (circumference * (budget_usage / 100.0)))

    # System specs
    hw = check_hardware()
    agy = check_agy_local()
    chip_name = hw.get("chip", "Apple Silicon")
    ram_gb = hw.get("ram_gb", 24.0)
    gpu_budget_gb = hw.get("gpu_budget_gb", 18.7)
    model_name = agy.get("default_model", "gemma4:26b-a4b-it-qat")
    calibrated_ctx = agy.get("default_ctx", 32768)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>TokenCraft Telemetry Cockpit</title>
  <script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>
  <style>
    :root {{
      --bg: var(--color-background-primary, #0f172a);
      --card-bg: var(--color-background-secondary, #1e293b);
      --border-col: var(--color-border-primary, rgba(255, 255, 255, 0.1));
      --text-main: var(--color-text-primary, #f8fafc);
      --text-muted: var(--color-text-secondary, #94a3b8);
    }}
    body {{
      background-color: var(--bg);
      color: var(--text-main);
      font-family: var(--font-sans, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif);
    }}
    .gauge-circle {{
      transition: stroke-dashoffset 0.8s cubic-bezier(0.4, 0, 0.2, 1);
      transform: rotate(-90deg);
      transform-origin: 50% 50%;
    }}
    .spinning {{
      animation: spin 1s linear infinite;
    }}
    @keyframes spin {{
      from {{ transform: rotate(0deg); }}
      to {{ transform: rotate(360deg); }}
    }}
  </style>
</head>
<body class="antialiased p-3 m-0 min-h-screen">
  <div class="max-w-4xl mx-auto space-y-4">
    
    <!-- Header -->
    <header class="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border-col)]">
      <div class="flex items-center gap-2.5">
        <div class="w-3 h-3 rounded-full bg-emerald-500 animate-pulse"></div>
        <div>
          <h1 class="text-base font-bold tracking-tight text-[var(--text-main)] flex items-center gap-2">
            TokenCraft Cockpit
            <span class="text-[10px] font-mono px-2 py-0.5 rounded-full bg-blue-500/20 text-blue-400 border border-blue-500/30">v0.1.0</span>
          </h1>
          <p class="text-[11px] text-[var(--text-muted)]">Local-First AI Telemetry & Hardware Calibration · Session <span id="session-id" class="font-mono">{session_id}</span></p>
        </div>
      </div>

      <!-- Action Buttons & Badges -->
      <div class="flex items-center gap-2 text-xs">
        <button id="refresh-btn" onclick="manualRefresh()" 
          class="flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[var(--card-bg)] hover:bg-slate-700 border border-[var(--border-col)] text-[var(--text-main)] transition shadow-sm cursor-pointer">
          <svg id="refresh-icon" class="w-3.5 h-3.5 text-blue-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
          <span id="refresh-text">Refresh</span>
        </button>

        <label class="flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[var(--card-bg)] border border-[var(--border-col)] cursor-pointer text-[11px]">
          <input type="checkbox" id="auto-sync" checked onchange="toggleAutoSync(this.checked)" class="rounded text-blue-500 focus:ring-0">
          <span class="text-[var(--text-muted)]">Auto (3s)</span>
        </label>

        <button onclick="toggleDoctorModal()" 
          class="flex items-center gap-1 px-2.5 py-1 rounded-md bg-purple-500/10 hover:bg-purple-500/20 text-purple-400 border border-purple-500/30 transition shadow-sm cursor-pointer">
          <span>🩺 Doctor</span>
        </button>
      </div>
    </header>

    <!-- Gauges Row -->
    <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
      <!-- Gauge 1: Context Cache Hit Rate -->
      <div class="bg-[var(--card-bg)] border border-[var(--border-col)] rounded-xl p-3 flex flex-col items-center text-center shadow-sm">
        <div class="relative w-24 h-24 mb-1.5">
          <svg class="w-24 h-24" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="40" stroke="currentColor" stroke-width="8" class="text-slate-700/40" fill="transparent" />
            <circle id="cache-circle" cx="50" cy="50" r="40" stroke="#10b981" stroke-width="8" stroke-linecap="round" fill="transparent"
              stroke-dasharray="251.32" stroke-dashoffset="{cache_offset:.2f}" class="gauge-circle" />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span id="cache-rate-text" class="text-xl font-bold font-mono tracking-tight text-[var(--text-main)]">{cache_rate}%</span>
            <span class="text-[9px] text-emerald-400 uppercase tracking-wider font-semibold">Cached</span>
          </div>
        </div>
        <div class="text-xs font-semibold text-[var(--text-main)]">Context Cache Hit Rate</div>
        <div class="text-[11px] text-[var(--text-muted)] mt-0.5">
          <span id="cache-tokens-label">{cache_tokens:,}</span> tokens reused zero-cost
        </div>
      </div>

      <!-- Gauge 2: Local Hardware Offload -->
      <div class="bg-[var(--card-bg)] border border-[var(--border-col)] rounded-xl p-3 flex flex-col items-center text-center shadow-sm">
        <div class="relative w-24 h-24 mb-1.5">
          <svg class="w-24 h-24" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="40" stroke="currentColor" stroke-width="8" class="text-slate-700/40" fill="transparent" />
            <circle id="local-circle" cx="50" cy="50" r="40" stroke="#3b82f6" stroke-width="8" stroke-linecap="round" fill="transparent"
              stroke-dasharray="251.32" stroke-dashoffset="{local_offset:.2f}" class="gauge-circle" />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span id="offload-rate-text" class="text-xl font-bold font-mono tracking-tight text-[var(--text-main)]">{offload_rate}%</span>
            <span class="text-[9px] text-blue-400 uppercase tracking-wider font-semibold">Local</span>
          </div>
        </div>
        <div class="text-xs font-semibold text-[var(--text-main)]">Hardware Offload Share</div>
        <div class="text-[11px] text-[var(--text-muted)] mt-0.5">
          <span id="local-runs-label">{local_runs}</span> local runs (<span id="local-tokens-label">{local_tokens:,}</span> tok)
        </div>
      </div>

      <!-- Gauge 3: Cloud Quota Headroom -->
      <div class="bg-[var(--card-bg)] border border-[var(--border-col)] rounded-xl p-3 flex flex-col items-center text-center shadow-sm">
        <div class="relative w-24 h-24 mb-1.5">
          <svg class="w-24 h-24" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="40" stroke="currentColor" stroke-width="8" class="text-slate-700/40" fill="transparent" />
            <circle id="budget-circle" cx="50" cy="50" r="40" stroke="#8b5cf6" stroke-width="8" stroke-linecap="round" fill="transparent"
              stroke-dasharray="251.32" stroke-dashoffset="{budget_offset:.2f}" class="gauge-circle" />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span id="budget-usage-text" class="text-xl font-bold font-mono tracking-tight text-[var(--text-main)]">{budget_usage}%</span>
            <span class="text-[9px] text-purple-400 uppercase tracking-wider font-semibold">Budget</span>
          </div>
        </div>
        <div class="text-xs font-semibold text-[var(--text-main)]">Session Quota Budget</div>
        <div class="text-[11px] text-[var(--text-muted)] mt-0.5">
          <span id="budget-remain-label">{100 - budget_usage:.1f}%</span> headroom remaining
        </div>
      </div>
    </div>

    <!-- Apple Silicon Calibration Banner -->
    <div class="p-3 rounded-xl bg-gradient-to-r from-blue-900/20 via-slate-800/40 to-purple-900/20 border border-[var(--border-col)] flex flex-wrap items-center justify-between gap-3 text-xs">
      <div class="flex items-center gap-2.5">
        <div class="w-8 h-8 rounded-lg bg-blue-500/20 text-blue-400 flex items-center justify-center font-bold text-sm">
          
        </div>
        <div>
          <div class="font-semibold text-[var(--text-main)] flex items-center gap-1.5">
            <span>{chip_name}</span>
            <span class="text-[10px] px-1.5 py-0.2 rounded bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 font-medium">100% Metal GPU</span>
          </div>
          <div class="text-[11px] text-[var(--text-muted)]">
            Unified RAM: <span class="text-[var(--text-main)] font-mono">{ram_gb} GB</span> | Safe GPU Limit: <span class="text-[var(--text-main)] font-mono">{gpu_budget_gb} GB</span>
          </div>
        </div>
      </div>

      <div class="flex items-center gap-4 text-[11px]">
        <div>
          <span class="text-[var(--text-muted)]">Model:</span>
          <span class="font-mono text-blue-300 font-medium ml-1">{model_name}</span>
        </div>
        <div>
          <span class="text-[var(--text-muted)]">Context:</span>
          <span class="font-mono text-emerald-400 font-medium ml-1">{calibrated_ctx:,} tok</span>
        </div>
      </div>
    </div>

    <!-- Detailed Telemetry Breakdown Cards -->
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
      <div class="p-2.5 rounded-lg bg-[var(--card-bg)] border border-[var(--border-col)] shadow-sm">
        <div class="text-[11px] text-[var(--text-muted)] mb-0.5">Input Fresh Tokens</div>
        <div id="stat-input" class="text-base font-bold font-mono text-[var(--text-main)]">{input_tokens:,}</div>
        <div class="text-[10px] text-amber-400 font-medium mt-0.5">Cold input</div>
      </div>

      <div class="p-2.5 rounded-lg bg-[var(--card-bg)] border border-[var(--border-col)] shadow-sm">
        <div class="text-[11px] text-[var(--text-muted)] mb-0.5">Context Cache Read</div>
        <div id="stat-cache" class="text-base font-bold font-mono text-emerald-400">{cache_tokens:,}</div>
        <div class="text-[10px] text-emerald-400 font-medium mt-0.5">Reused from cache</div>
      </div>

      <div class="p-2.5 rounded-lg bg-[var(--card-bg)] border border-[var(--border-col)] shadow-sm">
        <div class="text-[11px] text-[var(--text-muted)] mb-0.5">Output Tokens</div>
        <div id="stat-output" class="text-base font-bold font-mono text-[var(--text-main)]">{output_tokens:,}</div>
        <div id="stat-turns" class="text-[10px] text-[var(--text-muted)] mt-0.5">{total_turns} turns</div>
      </div>

      <div class="p-2.5 rounded-lg bg-[var(--card-bg)] border border-[var(--border-col)] shadow-sm">
        <div class="text-[11px] text-[var(--text-muted)] mb-0.5">Local M5 GPU Tokens</div>
        <div id="stat-local" class="text-base font-bold font-mono text-blue-400">{local_tokens:,}</div>
        <div class="text-[10px] text-blue-400 font-medium mt-0.5">Zero cloud quota</div>
      </div>
    </div>

    <!-- Doctor Diagnostics Modal (Collapsible) -->
    <div id="doctor-modal" class="hidden p-4 rounded-xl bg-[var(--card-bg)] border border-[var(--border-col)] space-y-3">
      <div class="flex items-center justify-between pb-2 border-b border-[var(--border-col)]">
        <div class="font-bold text-sm text-[var(--text-main)] flex items-center gap-2">
          <span>🩺 Hardware & Model Calibration Report</span>
          <span id="doc-status" class="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">CHECKING...</span>
        </div>
        <button onclick="toggleDoctorModal()" class="text-[var(--text-muted)] hover:text-[var(--text-main)] text-sm">✕</button>
      </div>
      <div id="doctor-content" class="text-xs font-mono text-[var(--text-muted)] space-y-2 whitespace-pre-wrap">Loading diagnostics...</div>
    </div>

    <!-- Footer -->
    <footer class="pt-2 text-center text-[10px] text-[var(--text-muted)] flex items-center justify-between">
      <span>Session: <span class="font-mono">{session_id[:8]}</span></span>
      <span>TokenCraft Cockpit • Powered by Apple Silicon & Antigravity</span>
      <span id="last-updated">Updated just now</span>
    </footer>
  </div>

  <script>
    let autoSyncTimer = null;
    const CIRCUMFERENCE = 251.32;

    function updateGauges(data) {{
      if (!data) return;
      const cacheRate = data.cache_hit_rate || 0;
      const offloadRate = data.offload_ratio || 0;
      const billed = data.billed_tokens || 0;
      const budgetUsage = Math.min(100.0, Math.round((billed / 1000000) * 1000) / 10);

      // Circles
      const cacheOffset = Math.max(0, CIRCUMFERENCE - (CIRCUMFERENCE * (cacheRate / 100)));
      const localOffset = Math.max(0, CIRCUMFERENCE - (CIRCUMFERENCE * (Math.min(100, offloadRate) / 100)));
      const budgetOffset = Math.max(0, CIRCUMFERENCE - (CIRCUMFERENCE * (budgetUsage / 100)));

      document.getElementById('cache-circle').style.strokeDashoffset = cacheOffset.toFixed(2);
      document.getElementById('local-circle').style.strokeDashoffset = localOffset.toFixed(2);
      document.getElementById('budget-circle').style.strokeDashoffset = budgetOffset.toFixed(2);

      // Labels
      document.getElementById('cache-rate-text').textContent = cacheRate + '%';
      document.getElementById('offload-rate-text').textContent = offloadRate + '%';
      document.getElementById('budget-usage-text').textContent = budgetUsage + '%';

      if (data.cache_read_tokens) {{
        document.getElementById('cache-tokens-label').textContent = data.cache_read_tokens.toLocaleString();
        document.getElementById('stat-cache').textContent = data.cache_read_tokens.toLocaleString();
      }}
      if (data.input_tokens) {{
        document.getElementById('stat-input').textContent = data.input_tokens.toLocaleString();
      }}
      if (data.output_tokens) {{
        document.getElementById('stat-output').textContent = data.output_tokens.toLocaleString();
      }}
      if (data.total_turns) {{
        document.getElementById('stat-turns').textContent = data.total_turns + ' turns';
      }}
      if (data.local) {{
        const runs = data.local.runs || 0;
        const tok = data.local.total_tokens || 0;
        document.getElementById('local-runs-label').textContent = runs;
        document.getElementById('local-tokens-label').textContent = tok.toLocaleString();
        document.getElementById('stat-local').textContent = tok.toLocaleString();
      }}

      document.getElementById('budget-remain-label').textContent = (100 - budgetUsage).toFixed(1) + '%';
      document.getElementById('last-updated').textContent = 'Updated ' + new Date().toLocaleTimeString();
    }}

    async function fetchTelemetry() {{
      const icon = document.getElementById('refresh-icon');
      icon.classList.add('spinning');
      try {{
        const resp = await fetch('/api/telemetry');
        if (resp.ok) {{
          const data = await resp.json();
          updateGauges(data);
        }}
      }} catch (err) {{
        // Running statically or outside sidecar
      }} finally {{
        icon.classList.remove('spinning');
      }}
    }}

    function manualRefresh() {{
      fetchTelemetry();
    }}

    function toggleAutoSync(enabled) {{
      if (autoSyncTimer) clearInterval(autoSyncTimer);
      if (enabled) {{
        autoSyncTimer = setInterval(fetchTelemetry, 3000);
      }}
    }}

    async function toggleDoctorModal() {{
      const modal = document.getElementById('doctor-modal');
      if (modal.classList.contains('hidden')) {{
        modal.classList.remove('hidden');
        try {{
          const resp = await fetch('/api/doctor');
          if (resp.ok) {{
            const doc = await resp.json();
            document.getElementById('doc-status').textContent = doc.status || 'READY';
            document.getElementById('doctor-content').textContent = JSON.stringify(doc, null, 2);
          }}
        }} catch (err) {{
          document.getElementById('doctor-content').textContent = 'Failed to fetch doctor diagnostics.';
        }}
      }} else {{
        modal.classList.add('hidden');
      }}
    }}

    // MCP App postMessage Protocol (SEP-1865) Support
    window.addEventListener('message', (event) => {{
      const msg = event.data;
      if (!msg || typeof msg !== 'object') return;

      if (msg.method === 'ui/notifications/tool-result') {{
        const structured = msg.params?.result?.structuredContent;
        if (structured) updateGauges(structured);
      }}
    }});

    // MCP App Handshake
    if (window.parent && window.parent !== window) {{
      window.parent.postMessage({{
        jsonrpc: '2.0',
        id: 1,
        method: 'ui/initialize',
        params: {{
          appInfo: {{ name: 'TokenCraft', version: '0.1.0' }},
          protocolVersion: '2024-11-05'
        }}
      }}, '*');
    }}

    // Start auto-sync
    toggleAutoSync(true);
  </script>
</body>
</html>
"""

    if not output_path:
        output_path = os.path.expanduser(f"~/.gemini/antigravity/brain/{session_id}/tokencraft_dashboard.html")

    try:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
    except Exception as e:
        print(f"Error saving dashboard: {e}")

    return html
