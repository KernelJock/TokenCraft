"""TokenCraft MCP Server: Model Context Protocol Server for Antigravity."""

import json
import os
import sys

# Ensure package is importable across symlinks
real_bin_dir = os.path.dirname(os.path.realpath(__file__))
project_root = os.path.dirname(real_bin_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from tokencraft.doctor import check_hardware, check_ollama, check_agy_local
from tokencraft.audit import find_transcript, parse_transcript
from tokencraft.dashboard import generate_dashboard_html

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
        "description": "Generate an interactive SVG gauge telemetry dashboard and return the embed tag.",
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
                    "tools": {}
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
                            "text": f"Dashboard generated at: {out_path}\nEmbed Tag:\n{embed_tag}"
                        }
                    ]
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
