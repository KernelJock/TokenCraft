"""TokenCraft Dashboard Generator: Dynamic SVG Gauge & Metric HTML View."""

import os
from .audit import find_transcript, parse_transcript

def generate_dashboard_html(data, output_path=None):
    """Generates an interactive HTML dashboard with live SVG gauges."""
    if not data:
        return None

    session_id = data["session_id"]
    cache_rate = data["cache_hit_rate"]
    input_tokens = data["input_tokens"]
    cache_tokens = data["cache_read_tokens"]
    output_tokens = data["output_tokens"]
    total_turns = data["total_turns"]
    local = data.get("local", {})
    local_tokens = local.get("total_tokens", 0)
    local_runs = local.get("runs", 0)
    offload_rate = data.get("offload_ratio", 0.0)

    # Calculate gauge stroke dash offsets (circumference of r=40 is ~251.32)
    circumference = 251.32
    cache_offset = max(0, circumference - (circumference * (cache_rate / 100.0)))
    local_offset = max(0, circumference - (circumference * (min(100.0, offload_rate) / 100.0)))

    # Cloud budget usage estimate (based on active session footprint vs nominal 1M session limit)
    budget_usage = min(100.0, round((data["billed_tokens"] / 1_000_000) * 100, 1))
    budget_offset = max(0, circumference - (circumference * (budget_usage / 100.0)))

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>TokenCraft Telemetry Cockpit</title>
  <script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>
  <style>
    .gauge-circle {{
      transition: stroke-dashoffset 1s ease-in-out, stroke 0.3s ease;
      transform: rotate(-90deg);
      transform-origin: 50% 50%;
    }}
  </style>
</head>
<body class="bg-transparent text-[var(--foreground)] antialiased p-0 m-0 font-sans">
  <div class="py-2 px-1 max-w-full space-y-4">
    <!-- Header with Live Pill -->
    <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--card-border)]">
      <div class="flex items-center gap-2">
        <div class="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse"></div>
        <span class="text-sm font-semibold tracking-wide">TokenCraft Telemetry Cockpit</span>
      </div>
      <div class="flex items-center gap-2 text-xs text-[var(--muted-foreground)]">
        <span class="px-2 py-0.5 rounded-full bg-[var(--card)] border border-[var(--border)] font-mono">Session: {session_id[:8]}</span>
        <span class="px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-500 font-medium border border-emerald-500/20">Live Sync</span>
      </div>
    </div>

    <!-- Circular SVG Gauges -->
    <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
      <!-- Gauge 1: Context Cache Hit Rate -->
      <div class="bg-[var(--card)] border border-[var(--card-border)] rounded-xl p-3 flex flex-col items-center text-center shadow-sm">
        <div class="relative w-24 h-24 mb-1">
          <svg class="w-24 h-24" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="40" stroke="currentColor" stroke-width="8" class="text-[var(--border)] opacity-30" fill="transparent" />
            <circle cx="50" cy="50" r="40" stroke="#10b981" stroke-width="8" stroke-linecap="round" fill="transparent"
              stroke-dasharray="251.32" stroke-dashoffset="{cache_offset:.2f}" class="gauge-circle" />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span class="text-lg font-bold font-mono tracking-tight text-[var(--foreground)]">{cache_rate}%</span>
            <span class="text-[10px] text-[var(--muted-foreground)] uppercase tracking-wider font-semibold">Cached</span>
          </div>
        </div>
        <div class="text-xs font-semibold text-[var(--foreground)]">Cache Hit Efficiency</div>
        <div class="text-[11px] text-[var(--muted-foreground)]">Prefix tokens reused</div>
      </div>

      <!-- Gauge 2: Local Hardware Offload -->
      <div class="bg-[var(--card)] border border-[var(--card-border)] rounded-xl p-3 flex flex-col items-center text-center shadow-sm">
        <div class="relative w-24 h-24 mb-1">
          <svg class="w-24 h-24" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="40" stroke="currentColor" stroke-width="8" class="text-[var(--border)] opacity-30" fill="transparent" />
            <circle cx="50" cy="50" r="40" stroke="#3b82f6" stroke-width="8" stroke-linecap="round" fill="transparent"
              stroke-dasharray="251.32" stroke-dashoffset="{local_offset:.2f}" class="gauge-circle" />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span class="text-lg font-bold font-mono tracking-tight text-[var(--foreground)]">{offload_rate}%</span>
            <span class="text-[10px] text-[var(--muted-foreground)] uppercase tracking-wider font-semibold">Local</span>
          </div>
        </div>
        <div class="text-xs font-semibold text-[var(--foreground)]">Hardware Offload</div>
        <div class="text-[11px] text-[var(--muted-foreground)]">{local_runs} local runs ({local_tokens:,} tok)</div>
      </div>

      <!-- Gauge 3: Cloud Quota Headroom -->
      <div class="bg-[var(--card)] border border-[var(--card-border)] rounded-xl p-3 flex flex-col items-center text-center shadow-sm">
        <div class="relative w-24 h-24 mb-1">
          <svg class="w-24 h-24" viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="40" stroke="currentColor" stroke-width="8" class="text-[var(--border)] opacity-30" fill="transparent" />
            <circle cx="50" cy="50" r="40" stroke="#8b5cf6" stroke-width="8" stroke-linecap="round" fill="transparent"
              stroke-dasharray="251.32" stroke-dashoffset="{budget_offset:.2f}" class="gauge-circle" />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span class="text-lg font-bold font-mono tracking-tight text-[var(--foreground)]">{budget_usage}%</span>
            <span class="text-[10px] text-[var(--muted-foreground)] uppercase tracking-wider font-semibold">Used</span>
          </div>
        </div>
        <div class="text-xs font-semibold text-[var(--foreground)]">Session Quota Budget</div>
        <div class="text-[11px] text-[var(--muted-foreground)]">{100 - budget_usage:.1f}% headroom remaining</div>
      </div>
    </div>

    <!-- Telemetry Metric Cards -->
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
      <div class="p-2.5 rounded-lg bg-[var(--card)] border border-[var(--border)]">
        <div class="text-[11px] text-[var(--muted-foreground)] mb-0.5">Input Fresh Tokens</div>
        <div class="text-base font-bold font-mono text-[var(--foreground)]">{input_tokens:,}</div>
        <div class="text-[10px] text-amber-500 font-medium mt-0.5">Processed cold</div>
      </div>
      <div class="p-2.5 rounded-lg bg-[var(--card)] border border-[var(--border)]">
        <div class="text-[11px] text-[var(--muted-foreground)] mb-0.5">Context Cache Read</div>
        <div class="text-base font-bold font-mono text-emerald-500">{cache_tokens:,}</div>
        <div class="text-[10px] text-emerald-500 font-medium mt-0.5">Zero-fee cached</div>
      </div>
      <div class="p-2.5 rounded-lg bg-[var(--card)] border border-[var(--border)]">
        <div class="text-[11px] text-[var(--muted-foreground)] mb-0.5">Output Tokens</div>
        <div class="text-base font-bold font-mono text-[var(--foreground)]">{output_tokens:,}</div>
        <div class="text-[10px] text-[var(--muted-foreground)] mt-0.5">{total_turns} turns</div>
      </div>
      <div class="p-2.5 rounded-lg bg-[var(--card)] border border-[var(--border)]">
        <div class="text-[11px] text-[var(--muted-foreground)] mb-0.5">Local Apple M5 GPU</div>
        <div class="text-base font-bold font-mono text-blue-400">{local_tokens:,}</div>
        <div class="text-[10px] text-blue-400 font-medium mt-0.5">{local_runs} runs via agy-local</div>
      </div>
    </div>
  </div>
</body>
</html>
"""

    if not output_path:
        output_path = os.path.expanduser(f"~/.gemini/antigravity/brain/{session_id}/tokencraft_dashboard.html")

    try:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
        return output_path
    except Exception as e:
        print(f"Error saving dashboard: {e}")
        return None
