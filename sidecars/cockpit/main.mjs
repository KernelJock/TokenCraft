/**
 * TokenWhack Sidecar Service
 *
 * Hosts local Web UI for Antigravity's auxiliary side pane (sidecar://tokenwhack/cockpit/).
 * Interfaces with TokenWhack audit and doctor engines.
 */
import { execFileSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { SidecarApp, Response } from 'sidecar_sdk';

const __dirname = dirname(fileURLToPath(import.meta.url));
const projectRoot = join(__dirname, '..', '..');

const app = new SidecarApp();

function getTelemetryJson() {
  try {
    const stdout = execFileSync('python3', ['-m', 'tokenwhack.audit', '--json'], {
      cwd: projectRoot,
      encoding: 'utf-8',
      timeout: 5000,
    });
    return JSON.parse(stdout);
  } catch (err) {
    return { error: String(err) };
  }
}

function getDoctorJson() {
  try {
    const stdout = execFileSync('python3', ['-m', 'tokenwhack.doctor', '--json'], {
      cwd: projectRoot,
      encoding: 'utf-8',
      timeout: 5000,
    });
    return JSON.parse(stdout);
  } catch (err) {
    return { error: String(err) };
  }
}

function getDashboardHtml() {
  try {
    const stdout = execFileSync('python3', ['-c', `
from tokenwhack.audit import find_transcript, parse_transcript
from tokenwhack.dashboard import generate_dashboard_html
import os
tpath = find_transcript()
data = parse_transcript(tpath) if tpath else {}
out = generate_dashboard_html(data)
if out and os.path.exists(out):
    with open(out, 'r', encoding='utf-8') as f:
        print(f.read())
`], {
      cwd: projectRoot,
      encoding: 'utf-8',
      timeout: 5000,
    });
    return stdout;
  } catch (err) {
    return `<html><body><h3>Error loading TokenWhack dashboard: ${err}</h3></body></html>`;
  }
}

// Serve main cockpit page
app.page('/', () => {
  return new Response(getDashboardHtml(), {
    contentType: 'text/html; charset=utf-8'
  });
});

// Serve live telemetry API for real-time dashboard polling
app.page('/api/telemetry', () => {
  return new Response(JSON.stringify(getTelemetryJson()), {
    contentType: 'application/json'
  });
});

// Serve doctor diagnosis API
app.page('/api/doctor', () => {
  return new Response(JSON.stringify(getDoctorJson()), {
    contentType: 'application/json'
  });
});

app.run();
