# Security Policy & Threat Model

## Local-First Architecture

TokenWhack is a strictly local-first macOS menu bar cockpit and CLI. It operates **zero** hosted backend servers, cloud relays, analytics, or telemetry endpoints.

- **Local Telemetry Database:** Usage summaries, cache hit rates, RTK savings, and benchmark results stay strictly on your Mac in `~/.tokenwhack/telemetry.db` (SQLite).
- **Read-Only Transcript Parsing:** TokenWhack reads local AI coding session transcripts and logs only to compute token statistics; it never uploads, modifies, or transmits prompt or code contents.
- **Local-Only AI Inference:** Hardware calibration, benchmarking, context switching, and model unloading communicate exclusively with local runtimes (**Ollama**, **LM Studio**, or **Apple MLX** on loopback interfaces).
- **Signed Distribution:** Release builds of `TokenWhack.app` and `.dmg` installers are signed with an Apple Developer ID certificate and configured for Apple notarization. The bundled CLI disables Python bytecode writes (`sys.dont_write_bytecode = True` and `PYTHONDONTWRITEBYTECODE=1`) so the signed `.app` bundle seal remains intact.

---

## Threat Model Summary

### Assets Protected
1. **Local Coding Transcripts & Repo Metadata:** Session logs, workspace paths, and git repository layouts.
2. **Local Runtime Control:** Preventing unintended remote exposure or unsafe modification of editor configs and global rules.
3. **Distribution Integrity:** Ensuring downloaded `.app` / `.dmg` bundles remain unmodified and properly signed.

### Outbound Network Endpoints
- **Optional Update Check:** `https://api.github.com/repos/TheronSmash/TokenWhack/releases/latest` (fetches only the latest release version and URL; no telemetry or user data is sent).
- **No Other Outbound Traffic:** All telemetry collection, auditing, dashboard generation, and benchmarking execute strictly locally on your Mac.

---

## Reporting a Vulnerability

If you discover a security vulnerability in TokenWhack (such as unsafe command/shell handling, unexpected file modification, path traversal, or signature/packaging issues), **please do not report it in a public GitHub issue**.

Instead, report it privately using **GitHub Security Advisories** (**Security → Advisories → Report a vulnerability** on this repository).

Please include:
1. A clear description of the vulnerability and its potential impact.
2. Minimal steps to reproduce the issue (using synthetic or redacted data only).
3. Affected files, scripts, or commit SHA (if known).
4. Any suggested remediation or mitigation, if you have one.

Reports will be acknowledged and triaged promptly. Once a fix is verified, details will be disclosed responsibly alongside the patched release.
