"""TokenCraft MCP Server: Model Context Protocol Server with Native MCP App UI for Antigravity."""

import json
import os
import sys

real_bin_dir = os.path.dirname(os.path.realpath(__file__))
project_root = os.path.dirname(real_bin_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from tokencraft.doctor import check_hardware, check_ollama, check_agy_local
from tokencraft.audit import find_transcript, parse_transcript
from tokencraft.dashboard import generate_dashboard_html

APP_URI = "ui://tokencraft/app.html"

TOOLS = [
    {
        "name": "tokencraft_doctor",
        "description": "Diagnose Apple Silicon hardware, Metal GPU limits, Ollama status, and context calibration.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False
        }
    },
    {
        "name": "tokencraft_audit",
        "description": "Audit real-time AI token usage across Google Cloud and local Apple Silicon Ollama.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "Optional session ID to inspect. Defaults to active session."
                }
            },
            "additionalProperties": False
        }
    },
    {
        "name": "tokencraft_render_dashboard",
        "description": "Render the interactive TokenCraft SVG gauge dashboard in the side pane or inline.",
        "_meta": {
            "ui": {
                "resourceUri": APP_URI
            },
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {
                        "type": "aux_pane",
                        "title": "TokenCraft"
                    },
                    {
                        "type": "global",
                        "title": "TokenCraft"
                    }
                ]
            }
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "Optional session ID. Defaults to active session."
                }
            },
            "additionalProperties": False
        }
    }
]

RESOURCES = [
    {
        "uri": APP_URI,
        "name": "TokenCraft Dashboard",
        "description": "Interactive local vs cloud AI token telemetry cockpit with circular SVG gauges.",
        "mimeType": "text/html;profile=mcp-app",
        "_meta": {
            "ui": {
                "prefersBorder": False
            },
            "com.google.antigravity/ui": {
                "scrollable": True
            }
        }
    }
]

def get_dashboard_html_content(session_id=None):
    """Generates the latest HTML dashboard string."""
    tpath = find_transcript(session_id=session_id)
    if not tpath:
        return "<html><body><h3>No active Antigravity session transcript found.</h3></body></html>"
    data = parse_transcript(tpath)
    out_path = generate_dashboard_html(data)
    if out_path and os.path.exists(out_path):
        with open(out_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<html><body><h3>Unable to generate dashboard.</h3></body></html>"

def handle_request(req):
    method = req.get("method")
    msg_id = req.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "tools": {},
                    "resources": {}
                },
                "serverInfo": {
                    "name": "tokencraft-mcp",
                    "version": "0.1.0"
                }
            }
        }

    elif method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "tools": TOOLS
            }
        }

    elif method == "resources/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "resources": RESOURCES
            }
        }

    elif method == "resources/read":
        params = req.get("params", {})
        uri = params.get("uri")
        if uri == APP_URI:
            content = get_dashboard_html_content()
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "contents": [
                        {
                            "uri": APP_URI,
                            "mimeType": "text/html;profile=mcp-app",
                            "text": content
                        }
                    ]
                }
            }
        else:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "isError": True,
                "error": {
                    "code": -32602,
                    "message": f"Unknown resource URI: {uri}"
                }
            }

    elif method == "tools/call":
        params = req.get("params", {})
        tool_name = params.get("name")
        args = params.get("arguments", {})

        if tool_name == "tokencraft_doctor":
            hw = check_hardware()
            ol = check_ollama()
            agy = check_agy_local()
            report = {
                "hardware": hw,
                "ollama": ol,
                "runner": agy,
                "status": "OPTIMIZED" if agy["default_ctx"] and agy["default_ctx"] <= 32768 else "ATTENTION_REQUIRED"
            }
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(report, indent=2)
                        }
                    ]
                }
            }

        elif tool_name == "tokencraft_audit":
            session = args.get("session_id")
            tpath = find_transcript(session_id=session)
            if not tpath:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "isError": True,
                    "result": {
                        "content": [{"type": "text", "text": "No transcript located."}]
                    }
                }
            data = parse_transcript(tpath)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(data, indent=2)
                        }
                    ]
                }
            }

        elif tool_name == "tokencraft_render_dashboard":
            session = args.get("session_id")
            tpath = find_transcript(session_id=session)
            if not tpath:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "isError": True,
                    "result": {
                        "content": [{"type": "text", "text": "No transcript located."}]
                    }
                }
            data = parse_transcript(tpath)
            out_path = generate_dashboard_html(data)
            embed_tag = f'<agent-embed src="file://{out_path}"></agent-embed>'
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": f"TokenCraft Dashboard generated at: {out_path}\nEmbed Tag:\n{embed_tag}"
                        }
                    ],
                    "structuredContent": data
                }
            }

        else:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "isError": True,
                "result": {
                    "content": [{"type": "text", "text": f"Unknown tool: {tool_name}"}]
                }
            }

    elif method == "notifications/initialized":
        return None

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {
            "code": -32601,
            "message": f"Method {method} not found"
        }
    }

def main():
    """Stdio JSON-RPC loop."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            res = handle_request(req)
            if res:
                sys.stdout.write(json.dumps(res) + "\n")
                sys.stdout.flush()
        except Exception as e:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32700,
                    "message": f"Parse error: {e}"
                }
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()

if __name__ == "__main__":
    main()
