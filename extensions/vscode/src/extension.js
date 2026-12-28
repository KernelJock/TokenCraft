const vscode = require('vscode');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { exec } = require('child_process');

let statusBarItem;
let pollTimer;

function activate(context) {
    // 1. Create Status Bar Item
    statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
    statusBarItem.command = 'tokencraft.showDashboard';
    context.subscriptions.push(statusBarItem);

    // 2. Register Dashboard Command
    const dashboardCmd = vscode.commands.registerCommand('tokencraft.showDashboard', () => {
        showWebviewDashboard(context);
    });
    context.subscriptions.push(dashboardCmd);

    // 3. Register Doctor Command
    const doctorCmd = vscode.commands.registerCommand('tokencraft.runDoctor', () => {
        const terminal = vscode.window.createTerminal('TokenCraft Doctor');
        terminal.show();
        terminal.sendText('tokencraft doctor');
    });
    context.subscriptions.push(doctorCmd);

    // 4. Start Telemetry Polling
    updateStatusBar();
    pollTimer = setInterval(updateStatusBar, 10000);
}

function updateStatusBar() {
    const ledgerPath = path.join(os.homedir(), '.tokencraft', 'local_telemetry.jsonl');
    let localTokens = 0;

    if (fs.existsSync(ledgerPath)) {
        try {
            const lines = fs.readFileSync(ledgerPath, 'utf-8').trim().split('\n');
            for (const line of lines) {
                if (line) {
                    const data = JSON.parse(line);
                    localTokens += (data.total_tokens || 0);
                }
            }
        } catch (e) {
            // ignore partial read
        }
    }

    const localFormatted = localTokens > 1000 ? (localTokens / 1000).toFixed(1) + 'k' : localTokens;
    statusBarItem.text = `$(pulse) TokenCraft: 💻 ${localFormatted} local`;
    statusBarItem.tooltip = `TokenCraft: ${localTokens.toLocaleString()} tokens computed locally (0 quota consumed). Click for dashboard.`;
    statusBarItem.show();
}

function showWebviewDashboard(context) {
    const panel = vscode.window.createWebviewPanel(
        'tokencraftDashboard',
        'TokenCraft Cockpit',
        vscode.ViewColumn.Beside,
        { enableScripts: true }
    );

    // Call CLI to get fresh dashboard HTML
    exec('tokencraft dashboard', (err, stdout) => {
        const match = stdout.match(/Dashboard generated at:\s*(\S+)/);
        if (match && fs.existsSync(match[1])) {
            panel.webview.html = fs.readFileSync(match[1], 'utf-8');
        } else {
            panel.webview.html = `<h3>Generating live telemetry...</h3><p>Ensure <code>tokencraft</code> CLI is in your PATH.</p>`;
        }
    });
}

function deactivate() {
    if (pollTimer) {
        clearInterval(pollTimer);
    }
}

module.exports = {
    activate,
    deactivate
};
