# TokenWhack for Visual Studio Code ⚡

Real-time local vs. cloud AI token telemetry, gauge dashboards, and Apple Silicon hardware optimization right inside your VS Code status bar.

---

## Features

- **Status Bar Token Tracker**: Displays live zero-quota local tokens computed on Apple Silicon (`💻 42.1k local`).
- **Interactive Webview Dashboard**: One-click popup opening the full SVG gauge telemetry cockpit (Context cache rate, Hardware offload %, Quota headroom).
- **Integrated Environment Doctor**: Run `TokenWhack: Run Hardware & Environment Doctor` to test your local Ollama and Metal GPU buffer ceilings.

---

## Installation & Development

To test locally in VS Code:
```bash
cd extensions/vscode
code --install-extension . # or launch via F5 Extension Development Host
```
