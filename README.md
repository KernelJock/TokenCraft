# TokenCraft ⚡

> **Precision AI token telemetry, gauge dashboards, and local-first hardware calibration for Apple Silicon & Cloud models.**

Part of the *Craft* developer tools suite (VeilCraft, ContactsCraft, PhotoCraft...).

---

## What is TokenCraft?

TokenCraft bridges local Apple Silicon / GPU inference with cloud frontier models:
- **Zero-Quota Local Offloading**: Safely routes compiler loops, borrow-checker repairs, and unit tests to local models (`gemma4:26b-a4b-it-qat` or `qwen3.5:9b` via Ollama) with zero cloud tokens consumed.
- **Real-Time Telemetry Audit**: Analyzes cloud session transcripts to measure exact token consumption, cached prefix tokens, and cache hit efficiency (>90%).
- **Hardware Doctor**: Calibrates unified memory, Metal GPU ceilings, and context windows (`num_ctx`) so models never spill into CPU swap.
- **Interactive Gauge Dashboard**: Generates rich Generative UI dashboards with circular SVG gauges.

---

## Quickstart

### 1. Installation
TokenCraft links directly into your PATH:
```bash
ln -sf /Users/therondekok/Documents/Developer/TokenCraft/bin/tokencraft ~/.local/bin/tokencraft
```

### 2. Environment Diagnostics (`tokencraft doctor`)
Run the doctor to audit your hardware, Metal GPU ceilings, and Ollama models:
```bash
tokencraft doctor
```
```text
============================================================
🩺 TokenCraft Doctor: Hybrid Environment Health Check
============================================================
[1] Hardware & Memory Architecture
  ✅ Chip: Apple M5 (arm64)
  ✅ Unified Memory: 24.0 GB
  📊 Safe Metal GPU VRAM Ceiling: ~18.7 GB

[2] Local Ollama Engine
  ✅ Ollama daemon: Connected (http://127.0.0.1:11434)
  📦 Installed models: 3
     • gemma4:26b-a4b-it-qat      14.6 GB (Q4_0, 25.2B) -> ⭐ Recommended Tier 1
     • hermes3:latest              4.3 GB (Q4_0, 8.0B)  -> ✅ Safe

[3] Active Inference & Context Calibration
  🟢 In-Memory: gemma4:26b-a4b-it-qat (14.0 GB)
     Context: 32768 tokens

[4] Local Runner (~/.local/bin/agy-local)
  ✅ Script: Installed (~/.local/bin/agy-local)
  ✅ In PATH: Yes
  🎯 Default Model: gemma4:26b-a4b-it-qat
  📐 Calibrated Context: 32768 tokens
  ✅ Context Calibration: 100% GPU offload verified (zero CPU thrashing).
============================================================
```

### 3. Session Telemetry Audit (`tokencraft audit`)
Audit token consumption, cache reuse, and zero-quota local savings for the active session:
```bash
tokencraft audit
```

### 4. Interactive Dashboard (`tokencraft dashboard`)
Generate a live HTML dashboard with SVG gauges:
```bash
tokencraft dashboard
```

---

## Antigravity Plugin

TokenCraft is installed as an Antigravity plugin at:
`~/.gemini/config/plugins/tokencraft/`

Enabling Antigravity to:
- Automatically check hardware limits before model execution.
- Display live token telemetry and cache efficiency on demand.
- Render interactive SVG gauge widgets directly inline in chat conversations.

---

## License
MIT
