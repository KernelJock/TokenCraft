"""Zero-dependency localhost-only (127.0.0.1) OTLP/HTTP JSON receiver and auto-wiring."""
from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple
import urllib.request

from tokenwhack.backup import snapshot_file
from tokenwhack.db import DB_PATH, TelemetryDB
from tokenwhack.routing_profiles import load_config, save_config

OTEL_HOST = "127.0.0.1"
DEFAULT_OTEL_PORT = 4318
FALLBACK_OTEL_PORT = 14318
OTEL_STATE_PATH = os.path.expanduser("~/.tokenwhack/otel_state.json")
OTEL_PLIST_PATH = os.path.expanduser("~/Library/LaunchAgents/com.tokenwhack.otel.plist")
TOML_OTEL_START = "# >>> tokenwhack:otel:start >>>"
TOML_OTEL_END = "# <<< tokenwhack:otel:end <<<"
REMOTE_SCOPE_NOTE = (
    "Remote cloud-sandboxed agents (e.g., Codex Cloud, Claude Code Cloud) run off-device "
    "and are outside local telemetry scope."
)

_MANAGED_CLAUDE_ENV_KEYS = (
    "CLAUDE_CODE_ENABLE_TELEMETRY",
    "OTEL_METRICS_EXPORTER",
    "OTEL_LOGS_EXPORTER",
    "OTEL_EXPORTER_OTLP_PROTOCOL",
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "OTEL_LOG_USER_PROMPTS",
)


def _is_port_busy(port: int, host: str = OTEL_HOST) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=0.15):
            return True
    except OSError:
        return False


def select_otel_port(
    preferred: int = DEFAULT_OTEL_PORT,
    fallback: int = FALLBACK_OTEL_PORT,
    host: str = OTEL_HOST,
) -> Dict[str, Any]:
    """Selects 127.0.0.1:preferred or falls back cleanly if busy (e.g., Datadog/Langfuse/Phoenix)."""
    if host != OTEL_HOST:
        raise ValueError("TokenWhack OTLP receiver only binds to 127.0.0.1")
    if not _is_port_busy(preferred, host=host):
        return {
            "host": OTEL_HOST,
            "port": int(preferred),
            "preferred_port": int(preferred),
            "fallback_used": False,
            "note": None,
        }
    for cand in range(int(fallback), int(fallback) + 11):
        if not _is_port_busy(cand, host=host):
            return {
                "host": OTEL_HOST,
                "port": cand,
                "preferred_port": int(preferred),
                "fallback_used": True,
                "note": f"Port {preferred} is in use; falling back to {OTEL_HOST}:{cand}.",
            }
    return {
        "host": OTEL_HOST,
        "port": int(fallback),
        "preferred_port": int(preferred),
        "fallback_used": True,
        "note": f"Ports {preferred} and {fallback}–{fallback + 10} checked; using {OTEL_HOST}:{fallback}.",
    }


def _attr_value(val: Any) -> Any:
    if not isinstance(val, dict):
        return val
    for k in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if k in val:
            return val[k]
    return None


def _attrs_to_dict(attrs: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not isinstance(attrs, list):
        return out
    for item in attrs:
        if not isinstance(item, dict):
            continue
        k = item.get("key")
        if k:
            out[str(k)] = _attr_value(item.get("value"))
    return out


def _int_attr(attrs: Dict[str, Any], *keys: str) -> int:
    for k in keys:
        if k in attrs and attrs[k] is not None:
            try:
                return int(float(attrs[k]))
            except (TypeError, ValueError):
                continue
    return 0


_FORBIDDEN_OTEL_ATTR_PREFIXES = (
    "gen_ai.prompt",
    "gen_ai.completion",
    "llm.input_messages",
    "llm.output_messages",
    "input.value",
    "output.value",
)


def _strip_forbidden_attrs(attrs: Dict[str, Any]) -> Dict[str, Any]:
    """Drops prompt/completion/message content attributes at ingest time."""
    if not attrs:
        return {}
    return {
        k: v
        for k, v in attrs.items()
        if not any(
            str(k).lower().strip() == p or str(k).lower().strip().startswith(p + ".")
            for p in _FORBIDDEN_OTEL_ATTR_PREFIXES
        )
    }


def _infer_client_source(resource_attrs: Dict[str, Any], attrs: Dict[str, Any], event_name: str = "") -> str:
    svc = str(
        resource_attrs.get("service.name")
        or attrs.get("gen_ai.system")
        or attrs.get("gen_ai.provider.name")
        or attrs.get("llm.provider")
        or attrs.get("llm.system")
        or ""
    ).lower()
    ev = str(event_name or "").lower()
    if "claude" in svc or ev.startswith("claude_code"):
        return "claude_code"
    if "codex" in svc or "codex" in ev:
        return "codex"
    if "opencode" in svc or "opencode" in ev:
        return "opencode"
    if "antigravity" in svc:
        return "antigravity"
    if svc:
        return svc
    return "otel"


def _iso_from_nanos(nanos: Any) -> Optional[str]:
    try:
        ns = int(nanos)
        if ns <= 0:
            return None
        return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def normalize_otlp_traces(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Normalizes OTLP/HTTP JSON /v1/traces payloads (never persisting prompt/completion text)."""
    events: List[Dict[str, Any]] = []
    for rs in payload.get("resourceSpans") or []:
        r_attrs = _strip_forbidden_attrs(_attrs_to_dict(((rs or {}).get("resource") or {}).get("attributes")))
        for ss in (rs or {}).get("scopeSpans") or []:
            for span in (ss or {}).get("spans") or []:
                attrs = _strip_forbidden_attrs(_attrs_to_dict(span.get("attributes")))
                in_tok = _int_attr(
                    attrs,
                    "gen_ai.usage.input_tokens",
                    "llm.token_count.prompt",
                    "llm.usage.prompt_tokens",
                    "input_tokens",
                )
                cache_create = _int_attr(
                    attrs,
                    "gen_ai.usage.cache_creation.input_tokens",
                    "llm.token_count.prompt_details.cache_write",
                    "cache_creation_tokens",
                )
                cache_read = _int_attr(
                    attrs,
                    "gen_ai.usage.cache_read.input_tokens",
                    "llm.token_count.prompt_details.cache_read",
                    "cache_read_tokens",
                )
                out_tok = _int_attr(
                    attrs,
                    "gen_ai.usage.output_tokens",
                    "llm.token_count.completion",
                    "llm.usage.completion_tokens",
                    "output_tokens",
                )
                prompt_tok = in_tok + cache_create
                if prompt_tok == 0 and out_tok == 0 and cache_read == 0:
                    continue
                parent_span_id = str(span.get("parentSpanId") or "").strip() or None
                span_kind = str(attrs.get("openinference.span.kind") or "").upper().strip()
                role_attr = str(attrs.get("gen_ai.agent.role") or attrs.get("agent.role") or "").lower()
                is_sub = (
                    bool(parent_span_id)
                    or role_attr == "subagent"
                    or bool(attrs.get("subagent"))
                    or (span_kind in ("TOOL", "LLM") and bool(parent_span_id))
                )
                start_ns = int(span.get("startTimeUnixNano") or 0) if str(span.get("startTimeUnixNano") or "").isdigit() else 0
                end_ns = int(span.get("endTimeUnixNano") or 0) if str(span.get("endTimeUnixNano") or "").isdigit() else 0
                duration_ms = round((end_ns - start_ns) / 1e6, 1) if end_ns > start_ns > 0 else None
                meta: Dict[str, Any] = {}
                tool_name = attrs.get("gen_ai.tool.name") or attrs.get("tool.name")
                if tool_name:
                    meta["tool_name"] = str(tool_name)
                if span_kind:
                    meta["span_kind"] = span_kind
                provider = (
                    attrs.get("gen_ai.provider.name")
                    or attrs.get("gen_ai.system")
                    or attrs.get("llm.provider")
                    or attrs.get("llm.system")
                )
                if provider:
                    meta["provider"] = str(provider)
                if duration_ms is not None:
                    meta["duration_ms"] = duration_ms
                if attrs.get("cwd") or attrs.get("workspace_dir"):
                    meta["cwd"] = str(attrs.get("cwd") or attrs.get("workspace_dir"))
                events.append({
                    "source": _infer_client_source(r_attrs, attrs, str(span.get("name") or "")),
                    "event_type": "token_usage",
                    "model_name": str(
                        attrs.get("gen_ai.request.model")
                        or attrs.get("gen_ai.response.model")
                        or attrs.get("llm.model_name")
                        or attrs.get("model")
                        or "unknown"
                    ),
                    "session_id": str(attrs.get("session.id") or attrs.get("gen_ai.conversation.id") or span.get("traceId") or "") or None,
                    "trace_id": str(span.get("traceId") or "") or None,
                    "parent_span_id": parent_span_id,
                    "agent_role": "subagent" if is_sub else "orchestrator",
                    "prompt_tokens": prompt_tok,
                    "completion_tokens": out_tok,
                    "cache_read_tokens": cache_read,
                    "timestamp_utc": _iso_from_nanos(end_ns or start_ns),
                    "metadata": meta,
                })
    return events


def normalize_otlp_metrics(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Normalizes OTLP/HTTP JSON /v1/metrics (claude_code.token.usage & gen_ai.client.token.usage)."""
    events: List[Dict[str, Any]] = []
    for rm in payload.get("resourceMetrics") or []:
        r_attrs = _strip_forbidden_attrs(_attrs_to_dict(((rm or {}).get("resource") or {}).get("attributes")))
        for sm in (rm or {}).get("scopeMetrics") or []:
            for metric in (sm or {}).get("metrics") or []:
                m_name = str(metric.get("name") or "").lower()
                if m_name not in ("claude_code.token.usage", "gen_ai.client.token.usage"):
                    continue
                data_points = ((metric.get("sum") or {}).get("dataPoints")) or ((metric.get("gauge") or {}).get("dataPoints")) or []
                for dp in data_points:
                    attrs = _strip_forbidden_attrs(_attrs_to_dict(dp.get("attributes")))
                    val = int(float(dp.get("asInt") if dp.get("asInt") is not None else (dp.get("asDouble") or 0)))
                    if val <= 0:
                        continue
                    tok_type = str(attrs.get("type") or attrs.get("gen_ai.token.type") or "input").lower()
                    p_tok, c_tok, cr_tok = 0, 0, 0
                    if tok_type in ("input", "cachecreation", "cache_creation"):
                        p_tok = val
                    elif tok_type in ("output", "completion"):
                        c_tok = val
                    elif tok_type in ("cacheread", "cache_read"):
                        cr_tok = val
                    else:
                        p_tok = val
                    is_sub = str(attrs.get("agent.role") or "").lower() == "subagent" or bool(attrs.get("parent_span_id"))
                    events.append({
                        "source": _infer_client_source(r_attrs, attrs, m_name),
                        "event_type": "token_usage",
                        "model_name": str(attrs.get("gen_ai.request.model") or attrs.get("llm.model_name") or attrs.get("model") or "unknown"),
                        "session_id": str(attrs.get("session.id") or "") or None,
                        "trace_id": str(attrs.get("trace_id") or "") or None,
                        "parent_span_id": str(attrs.get("parent_span_id") or "") or None,
                        "agent_role": "subagent" if is_sub else "orchestrator",
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "cache_read_tokens": cr_tok,
                        "timestamp_utc": _iso_from_nanos(dp.get("timeUnixNano")),
                        "metadata": {"metric": m_name, "token_type": tok_type},
                    })
    return events


def normalize_otlp_logs(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Normalizes OTLP/HTTP JSON /v1/logs (claude_code.api_request, never storing log body/prompts)."""
    events: List[Dict[str, Any]] = []
    for rl in payload.get("resourceLogs") or []:
        r_attrs = _strip_forbidden_attrs(_attrs_to_dict(((rl or {}).get("resource") or {}).get("attributes")))
        for sl in (rl or {}).get("scopeLogs") or []:
            for rec in (sl or {}).get("logRecords") or []:
                attrs = _strip_forbidden_attrs(_attrs_to_dict(rec.get("attributes")))
                ev_name = str(attrs.get("event.name") or "")
                in_tok = _int_attr(
                    attrs,
                    "gen_ai.usage.input_tokens",
                    "llm.token_count.prompt",
                    "llm.usage.prompt_tokens",
                    "input_tokens",
                )
                cache_create = _int_attr(
                    attrs,
                    "gen_ai.usage.cache_creation.input_tokens",
                    "llm.token_count.prompt_details.cache_write",
                    "cache_creation_tokens",
                )
                cache_read = _int_attr(
                    attrs,
                    "gen_ai.usage.cache_read.input_tokens",
                    "llm.token_count.prompt_details.cache_read",
                    "cache_read_tokens",
                )
                out_tok = _int_attr(
                    attrs,
                    "gen_ai.usage.output_tokens",
                    "llm.token_count.completion",
                    "llm.usage.completion_tokens",
                    "output_tokens",
                )
                if (in_tok + cache_create + cache_read + out_tok) == 0:
                    continue
                parent_span = str(attrs.get("parent_span_id") or "") or None
                is_sub = bool(parent_span) or str(attrs.get("agent.role") or "").lower() == "subagent"
                meta: Dict[str, Any] = {"event_name": ev_name} if ev_name else {}
                if attrs.get("duration_ms") is not None:
                    meta["duration_ms"] = attrs["duration_ms"]
                if attrs.get("tool_name") or attrs.get("gen_ai.tool.name") or attrs.get("tool.name"):
                    meta["tool_name"] = str(attrs.get("tool_name") or attrs.get("gen_ai.tool.name") or attrs.get("tool.name"))
                if attrs.get("cwd"):
                    meta["cwd"] = str(attrs["cwd"])
                events.append({
                    "source": _infer_client_source(r_attrs, attrs, ev_name),
                    "event_type": "token_usage",
                    "model_name": str(
                        attrs.get("gen_ai.request.model")
                        or attrs.get("llm.model_name")
                        or attrs.get("model")
                        or "unknown"
                    ),
                    "session_id": str(attrs.get("session.id") or rec.get("traceId") or "") or None,
                    "trace_id": str(rec.get("traceId") or "") or None,
                    "parent_span_id": parent_span,
                    "agent_role": "subagent" if is_sub else "orchestrator",
                    "prompt_tokens": in_tok + cache_create,
                    "completion_tokens": out_tok,
                    "cache_read_tokens": cache_read,
                    "timestamp_utc": _iso_from_nanos(rec.get("timeUnixNano")),
                    "metadata": meta,
                })
    return events


def _make_handler(db: TelemetryDB, active_port: int):
    class OtelHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, code: int, obj: Dict[str, Any]) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.split("?", 1)[0] == "/health":
                self._send_json(200, {"ok": True, "service": "tokenwhack-otel", "host": OTEL_HOST, "port": active_port})
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            route = self.path.split("?", 1)[0]
            if route not in ("/v1/traces", "/v1/metrics", "/v1/logs"):
                self._send_json(404, {"error": "unknown endpoint"})
                return
            ctype = str(self.headers.get("Content-Type") or "").lower()
            if "protobuf" in ctype or "application/x-protobuf" in ctype:
                self._send_json(415, {"error": "protobuf not supported; set OTEL_EXPORTER_OTLP_PROTOCOL=http/json"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw_body.decode("utf-8") or "{}")
            except Exception:
                self._send_json(400, {"error": "invalid json"})
                return

            if route == "/v1/traces":
                events = normalize_otlp_traces(payload)
            elif route == "/v1/metrics":
                events = normalize_otlp_metrics(payload)
            else:
                events = normalize_otlp_logs(payload)

            for ev in events:
                db.log_event(
                    source=ev["source"],
                    event_type=ev["event_type"],
                    model_name=ev["model_name"],
                    session_id=ev["session_id"],
                    prompt_tokens=ev["prompt_tokens"],
                    completion_tokens=ev["completion_tokens"],
                    cache_read_tokens=ev["cache_read_tokens"],
                    metadata=ev.get("metadata"),
                    ingest_source="otel",
                    trace_id=ev.get("trace_id"),
                    parent_span_id=ev.get("parent_span_id"),
                    agent_role=ev.get("agent_role"),
                    timestamp_utc=ev.get("timestamp_utc"),
                )
            self._send_json(200, {})

    return OtelHandler


def start_otel_server(
    port: Optional[int] = None,
    db_path: str = DB_PATH,
    state_path: str = OTEL_STATE_PATH,
    blocking: bool = False,
) -> Tuple[ThreadingHTTPServer, int]:
    """Starts the OTLP/HTTP JSON receiver strictly bound to 127.0.0.1."""
    chosen = select_otel_port(preferred=port or DEFAULT_OTEL_PORT) if port != 0 else {
        "port": 0,
        "fallback_used": False,
        "note": None,
    }
    db = TelemetryDB(db_path=db_path)
    server = ThreadingHTTPServer((OTEL_HOST, int(chosen["port"])), _make_handler(db, int(chosen["port"])))
    bound_port = int(server.server_address[1])

    if state_path:
        try:
            os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
            with open(state_path, "w", encoding="utf-8") as sf:
                json.dump(
                    {
                        "host": OTEL_HOST,
                        "port": bound_port,
                        "fallback_used": bool(chosen.get("fallback_used")),
                        "note": chosen.get("note"),
                    },
                    sf,
                    indent=2,
                )
        except OSError:
            pass

    if blocking:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    else:
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
    return server, bound_port


def _is_localhost_endpoint(url: str) -> bool:
    u = str(url or "").lower().strip()
    if not u:
        return True
    return u.startswith("http://127.0.0.1") or u.startswith("http://localhost")


def _write_otel_plist(port: int, plist_path: str) -> None:
    exe = shutil.which("tokenwhack") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "tokenwhack"))
    os.makedirs(os.path.dirname(plist_path), exist_ok=True)
    data = {
        "Label": "com.tokenwhack.otel",
        "ProgramArguments": [sys.executable, exe, "otel", "serve", "--port", str(int(port))],
        "RunAtLoad": True,
        "KeepAlive": False,
    }
    with open(plist_path, "wb") as f:
        plistlib.dump(data, f)


def enable_otel(
    dry_run: bool = False,
    force: bool = False,
    port: int = DEFAULT_OTEL_PORT,
    start_service: bool = True,
    home_dir: Optional[str] = None,
    backup_root: Optional[str] = None,
    config_path: Optional[str] = None,
    state_path: Optional[str] = None,
    plist_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Wires detected clients to localhost OTLP/HTTP JSON with atomic backups and privacy guardrails."""
    home = home_dir or os.path.expanduser("~")
    st_path = state_path or (os.path.join(home, ".tokenwhack", "otel_state.json") if home_dir else OTEL_STATE_PATH)
    pl_path = plist_path or (os.path.join(home, "Library", "LaunchAgents", "com.tokenwhack.otel.plist") if home_dir else OTEL_PLIST_PATH)
    cfg_path = config_path or (os.path.join(home, ".tokenwhack", "config.json") if home_dir else None)

    port_info = select_otel_port(preferred=port)
    active_port = port_info["port"]
    endpoint = f"http://{OTEL_HOST}:{active_port}"
    updated: List[str] = []
    skipped: List[str] = []

    # 1. Claude Code (~/.claude/settings.json)
    claude_dir = os.path.join(home, ".claude")
    claude_settings = os.path.join(claude_dir, "settings.json")
    if os.path.isdir(claude_dir) or os.path.exists(claude_settings):
        data: Dict[str, Any] = {}
        if os.path.exists(claude_settings):
            try:
                data = json.loads(open(claude_settings, "r", encoding="utf-8").read() or "{}")
            except Exception:
                data = {}
        env_block = dict(data.get("env") or {})
        existing_ep = str(env_block.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "")
        if existing_ep and not _is_localhost_endpoint(existing_ep) and not force:
            skipped.append(f"claude_code: preserving existing OTel endpoint ({existing_ep})")
        else:
            env_block.update({
                "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
                "OTEL_METRICS_EXPORTER": "otlp",
                "OTEL_LOGS_EXPORTER": "otlp",
                "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
                "OTEL_EXPORTER_OTLP_ENDPOINT": endpoint,
                "OTEL_LOG_USER_PROMPTS": "0",
            })
            data["env"] = env_block
            if not dry_run:
                os.makedirs(claude_dir, exist_ok=True)
                snapshot_file(claude_settings, backup_root=backup_root)
                with open(claude_settings, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                    f.write("\n")
            updated.append(claude_settings)

    # 2. Codex CLI (~/.codex/config.toml)
    codex_dir = os.path.join(home, ".codex")
    codex_toml = os.path.join(codex_dir, "config.toml")
    if os.path.isdir(codex_dir) or os.path.exists(codex_toml):
        existing_txt = open(codex_toml, "r", encoding="utf-8").read() if os.path.exists(codex_toml) else ""
        has_custom = (
            "otel" in existing_txt.lower()
            and TOML_OTEL_START not in existing_txt
            and "127.0.0.1" not in existing_txt
        )
        if has_custom and not force:
            skipped.append("codex: preserving existing custom OTel configuration")
        else:
            block = "\n".join([
                TOML_OTEL_START,
                "[otel]",
                'exporter = "otlp-http"',
                f'endpoint = "{endpoint}"',
                'protocol = "http/json"',
                "log_user_prompt = false",
                TOML_OTEL_END,
            ])
            if TOML_OTEL_START in existing_txt and TOML_OTEL_END in existing_txt:
                pat = re.compile(re.escape(TOML_OTEL_START) + r".*?" + re.escape(TOML_OTEL_END), re.DOTALL)
                new_txt = pat.sub(block, existing_txt, count=1)
            elif existing_txt.strip():
                new_txt = existing_txt.rstrip() + "\n\n" + block + "\n"
            else:
                new_txt = block + "\n"
            if not dry_run:
                os.makedirs(codex_dir, exist_ok=True)
                snapshot_file(codex_toml, backup_root=backup_root)
                with open(codex_toml, "w", encoding="utf-8") as f:
                    f.write(new_txt)
            updated.append(codex_toml)

    # 3. OpenCode (~/.config/opencode/opencode.json)
    oc_dir = os.path.join(home, ".config", "opencode")
    oc_cfg = os.path.join(oc_dir, "opencode.json")
    if os.path.isdir(oc_dir) or os.path.exists(oc_cfg):
        oc_data: Dict[str, Any] = {}
        if os.path.exists(oc_cfg):
            try:
                oc_data = json.loads(open(oc_cfg, "r", encoding="utf-8").read() or "{}")
            except Exception:
                oc_data = {}
        existing_otel = oc_data.get("otel")
        existing_oc_ep = str(existing_otel.get("endpoint") or "") if isinstance(existing_otel, dict) else ""
        if existing_oc_ep and not _is_localhost_endpoint(existing_oc_ep) and not force:
            skipped.append(f"opencode: preserving existing OTel endpoint ({existing_oc_ep})")
        else:
            oc_data["otel"] = {
                "_managed_by": "tokenwhack",
                "enabled": True,
                "protocol": "http/json",
                "endpoint": endpoint,
                "log_user_prompts": False,
            }
            if not dry_run:
                os.makedirs(oc_dir, exist_ok=True)
                snapshot_file(oc_cfg, backup_root=backup_root)
                with open(oc_cfg, "w", encoding="utf-8") as f:
                    json.dump(oc_data, f, indent=2)
                    f.write("\n")
            updated.append(oc_cfg)

    if not dry_run:
        cfg = load_config(config_path=cfg_path)
        cfg["otel_enabled"] = True
        cfg["otel_port"] = active_port
        save_config(cfg, config_path=cfg_path)
        os.makedirs(os.path.dirname(st_path) or ".", exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as sf:
            json.dump(
                {
                    "host": OTEL_HOST,
                    "port": active_port,
                    "fallback_used": port_info["fallback_used"],
                    "note": port_info["note"],
                },
                sf,
                indent=2,
            )
        _write_otel_plist(active_port, pl_path)
        if start_service and os.path.exists(pl_path):
            try:
                subprocess.run(["launchctl", "load", pl_path], capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass

    return {
        "ok": True,
        "dry_run": dry_run,
        "enabled": True,
        "host": OTEL_HOST,
        "port": active_port,
        "endpoint": endpoint,
        "fallback_used": port_info["fallback_used"],
        "port_note": port_info["note"],
        "updated_files": updated,
        "skipped": skipped,
    }


def disable_otel(
    dry_run: bool = False,
    home_dir: Optional[str] = None,
    backup_root: Optional[str] = None,
    config_path: Optional[str] = None,
    plist_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Removes only TokenWhack-managed OTel keys/blocks and stops the local receiver LaunchAgent."""
    home = home_dir or os.path.expanduser("~")
    pl_path = plist_path or (os.path.join(home, "Library", "LaunchAgents", "com.tokenwhack.otel.plist") if home_dir else OTEL_PLIST_PATH)
    cfg_path = config_path or (os.path.join(home, ".tokenwhack", "config.json") if home_dir else None)
    updated: List[str] = []

    claude_settings = os.path.join(home, ".claude", "settings.json")
    if os.path.exists(claude_settings):
        try:
            data = json.loads(open(claude_settings, "r", encoding="utf-8").read() or "{}")
            env_block = data.get("env")
            if isinstance(env_block, dict):
                ep = str(env_block.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "")
                if _is_localhost_endpoint(ep):
                    changed = False
                    for k in _MANAGED_CLAUDE_ENV_KEYS:
                        if k in env_block:
                            env_block.pop(k, None)
                            changed = True
                    if changed:
                        if not env_block:
                            data.pop("env", None)
                        if not dry_run:
                            snapshot_file(claude_settings, backup_root=backup_root)
                            with open(claude_settings, "w", encoding="utf-8") as f:
                                json.dump(data, f, indent=2)
                                f.write("\n")
                        updated.append(claude_settings)
        except Exception:
            pass

    codex_toml = os.path.join(home, ".codex", "config.toml")
    if os.path.exists(codex_toml):
        try:
            txt = open(codex_toml, "r", encoding="utf-8").read()
            if TOML_OTEL_START in txt and TOML_OTEL_END in txt:
                pat = re.compile(r"\n?" + re.escape(TOML_OTEL_START) + r".*?" + re.escape(TOML_OTEL_END) + r"\n?", re.DOTALL)
                new_txt = pat.sub("\n", txt).strip()
                new_txt = (new_txt + "\n") if new_txt else ""
                if not dry_run:
                    snapshot_file(codex_toml, backup_root=backup_root)
                    with open(codex_toml, "w", encoding="utf-8") as f:
                        f.write(new_txt)
                updated.append(codex_toml)
        except Exception:
            pass

    oc_cfg = os.path.join(home, ".config", "opencode", "opencode.json")
    if os.path.exists(oc_cfg):
        try:
            oc_data = json.loads(open(oc_cfg, "r", encoding="utf-8").read() or "{}")
            otel_block = oc_data.get("otel")
            if isinstance(otel_block, dict) and otel_block.get("_managed_by") == "tokenwhack":
                oc_data.pop("otel", None)
                if not dry_run:
                    snapshot_file(oc_cfg, backup_root=backup_root)
                    with open(oc_cfg, "w", encoding="utf-8") as f:
                        json.dump(oc_data, f, indent=2)
                        f.write("\n")
                updated.append(oc_cfg)
        except Exception:
            pass

    if not dry_run:
        if os.path.exists(pl_path):
            try:
                subprocess.run(["launchctl", "unload", pl_path], capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        cfg = load_config(config_path=cfg_path)
        cfg["otel_enabled"] = False
        save_config(cfg, config_path=cfg_path)

    return {"ok": True, "dry_run": dry_run, "enabled": False, "updated_files": updated}


def get_otel_status(
    db_path: str = DB_PATH,
    state_path: Optional[str] = None,
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Returns live OTLP receiver status, port info, active clients, and ingest event counts."""
    cfg = load_config(config_path=config_path)
    enabled = bool(cfg.get("otel_enabled", False))
    st_path = state_path or OTEL_STATE_PATH
    state: Dict[str, Any] = {}
    if os.path.exists(st_path):
        try:
            state = json.loads(open(st_path, "r", encoding="utf-8").read() or "{}")
        except Exception:
            state = {}
    port = int(state.get("port") or cfg.get("otel_port") or DEFAULT_OTEL_PORT)
    fallback_used = bool(state.get("fallback_used", False))
    listening = False
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://{OTEL_HOST}:{port}/health")
        with opener.open(req, timeout=0.3) as resp:
            if resp.status == 200:
                listening = True
    except Exception:
        listening = False

    db = TelemetryDB(db_path=db_path) if os.path.exists(db_path) else None
    active_24h = db.active_otel_clients(within_minutes=24 * 60) if db else []
    active_10m = db.active_otel_clients(within_minutes=10) if db else []
    counts = db.get_ingest_counts(within_hours=24) if db else {"otel": 0, "fallback": 0}

    return {
        "enabled": enabled,
        "listening": listening,
        "host": OTEL_HOST,
        "port": port,
        "fallback_used": fallback_used,
        "port_note": state.get("note"),
        "active_clients_24h": active_24h,
        "active_clients_10m": active_10m,
        "otel_events_24h": counts["otel"],
        "fallback_events_24h": counts["fallback"],
        "remote_scope_note": REMOTE_SCOPE_NOTE,
    }


def get_otel_env_snippet(
    port: Optional[int] = None,
    state_path: Optional[str] = None,
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Returns ready-to-paste OTLP/HTTP JSON shell exports using the active receiver port."""
    if port is not None:
        active_port = int(port)
    else:
        cfg = load_config(config_path=config_path)
        st_path = state_path or OTEL_STATE_PATH
        state: Dict[str, Any] = {}
        if os.path.exists(st_path):
            try:
                state = json.loads(open(st_path, "r", encoding="utf-8").read() or "{}")
            except Exception:
                state = {}
        active_port = int(state.get("port") or cfg.get("otel_port") or DEFAULT_OTEL_PORT)

    endpoint = f"http://{OTEL_HOST}:{active_port}"
    env_vars = {
        "OTEL_EXPORTER_OTLP_ENDPOINT": endpoint,
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
        "OTEL_LOG_USER_PROMPTS": "0",
    }
    snippet = "\n".join([
        f'export OTEL_EXPORTER_OTLP_ENDPOINT="{endpoint}"',
        'export OTEL_EXPORTER_OTLP_PROTOCOL="http/json"',
        'export OTEL_LOG_USER_PROMPTS="0"',
    ])
    return {
        "host": OTEL_HOST,
        "port": active_port,
        "endpoint": endpoint,
        "env": env_vars,
        "snippet": snippet,
    }
