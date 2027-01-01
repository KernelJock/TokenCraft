// OpenCode -> TokenWhack SQLite telemetry plugin (supports OpenCode v2 and v1)
// Logs completed assistant turn token counts, duration, and tok/s to
// ~/.tokenwhack/telemetry.db (override with TOKENWHACK_DB_PATH, falling back to legacy TOKENCRAFT_DB_PATH).

import { execFile } from "node:child_process"
import { homedir } from "node:os"
import { join } from "node:path"

const DEFAULT_DB_PATH = join(homedir(), ".tokenwhack", "telemetry.db")
const DB_PATH = process.env.TOKENWHACK_DB_PATH || process.env.TOKENCRAFT_DB_PATH || DEFAULT_DB_PATH

// Parameterized Python sqlite3 writer avoids shell interpolation and works under
// Node, Electron, and Bun without native addon dependencies.
const WRITER_PY = `
import json, os, sqlite3, sys
data = json.loads(sys.stdin.read())
db_path = data["db_path"]
os.makedirs(os.path.dirname(db_path), exist_ok=True)
conn = sqlite3.connect(db_path, timeout=5.0)
conn.execute("PRAGMA journal_mode=WAL;")
conn.execute("PRAGMA synchronous=NORMAL;")
conn.execute("""
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    source TEXT NOT NULL,
    session_id TEXT,
    model_name TEXT,
    event_type TEXT NOT NULL,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    cache_read_tokens INTEGER DEFAULT 0,
    billed_tokens INTEGER DEFAULT 0,
    vram_gb REAL,
    cpu_usage REAL,
    metadata TEXT
)
""")
conn.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);")
conn.execute("CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);")
conn.execute("CREATE INDEX IF NOT EXISTS idx_events_source ON events(source);")
prompt_t = int(data.get("prompt_tokens") or 0)
comp_t = int(data.get("completion_tokens") or 0)
cache_t = int(data.get("cache_read_tokens") or 0)
billed = prompt_t + comp_t + cache_t
conn.execute("""
INSERT INTO events (
    source, event_type, model_name, session_id,
    prompt_tokens, completion_tokens, cache_read_tokens,
    billed_tokens, metadata
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
""", (
    data.get("source") or "opencode",
    data.get("event_type") or "token_usage",
    data.get("model_name"),
    data.get("session_id"),
    prompt_t,
    comp_t,
    cache_t,
    billed,
    json.dumps(data.get("metadata") or {}),
))
conn.commit()
conn.close()
`

const seenIds = new Set()
const turnStarts = new Map()
const sessionModels = new Map()

function num(v) {
  const n = Number(v)
  return Number.isFinite(n) && n >= 0 ? n : 0
}

export function extractTelemetry(event) {
  if (!event || typeof event !== "object") return null
  const type = String(event.type || "")
  const payload = event.properties || event.data || event.payload || event
  if (!payload || typeof payload !== "object") return null

  const info = payload.info || payload.message || payload

  const sessionId =
    info.sessionID || info.sessionId || payload.sessionID || payload.sessionId || null

  const rawModelId =
    info.modelID ||
    info.model?.id ||
    info.model?.modelID ||
    payload.model?.id ||
    payload.model?.modelID ||
    (typeof info.model === "string" ? info.model : null) ||
    (typeof payload.model === "string" ? payload.model : null) ||
    null
  const rawProviderId =
    info.providerID ||
    info.model?.providerID ||
    payload.model?.providerID ||
    null

  if (sessionId && rawModelId) {
    const qualified =
      rawProviderId && !String(rawModelId).includes("/")
        ? `${rawProviderId}/${rawModelId}`
        : String(rawModelId)
    sessionModels.set(sessionId, qualified)
    if (sessionModels.size > 500) {
      const first = sessionModels.keys().next().value
      sessionModels.delete(first)
    }
  }

  // Track turn start times for OpenCode v2 execution events.
  if (type === "session.execution.started" || type === "session.step.started" || type === "session.status") {
    if (sessionId && type !== "session.step.started") turnStarts.set(sessionId, Date.now())
    return null
  }

  // Only record assistant messages / execution completions with token counts.
  const isV1Msg = type === "message.updated" && info.role === "assistant"
  const isV2Turn =
    type.startsWith("session.execution.") ||
    type.startsWith("session.step.") ||
    type === "session.idle" ||
    type === "message.completed" ||
    type === "assistant.completed"
  if (!isV1Msg && !isV2Turn) return null

  const tokens = info.tokens || payload.tokens || info.usage || payload.usage
  if (!tokens || typeof tokens !== "object") return null

  const promptTokens = num(tokens.input ?? tokens.prompt_tokens ?? tokens.promptTokens)
  const completionTokens = num(
    tokens.output ?? tokens.completion_tokens ?? tokens.completionTokens
  )
  const cacheReadTokens = num(
    tokens.cache?.read ?? tokens.cache_read_tokens ?? tokens.cacheReadTokens
  )
  if (promptTokens === 0 && completionTokens === 0) return null

  // Deduplicate repeated updates for the same turn/message ID.
  const dedupeKey =
    info.id || payload.messageID || payload.stepID || `${info.sessionID || ""}:${promptTokens}:${completionTokens}`
  if (isV1Msg && !info.time?.completed) return null
  if (dedupeKey && seenIds.has(dedupeKey)) return null
  if (dedupeKey) {
    seenIds.add(dedupeKey)
    if (seenIds.size > 5000) {
      const first = seenIds.values().next().value
      seenIds.delete(first)
    }
  }

  const fullModelName =
    (rawModelId
      ? (rawProviderId && !String(rawModelId).includes("/") ? `${rawProviderId}/${rawModelId}` : String(rawModelId))
      : (sessionId && sessionModels.get(sessionId)) || null)
  const providerId = rawProviderId || (fullModelName && fullModelName.includes("/") ? fullModelName.split("/")[0] : null)
  const modelName = fullModelName

  let durationS = 0
  if (info.time?.completed && info.time?.created) {
    durationS = Math.max(0, (Number(info.time.completed) - Number(info.time.created)) / 1000)
  } else if (payload.duration_ms || info.duration_ms) {
    durationS = Math.max(0, Number(payload.duration_ms ?? info.duration_ms) / 1000)
  } else if (sessionId && turnStarts.has(sessionId)) {
    durationS = Math.max(0, (Date.now() - turnStarts.get(sessionId)) / 1000)
    turnStarts.delete(sessionId)
  }
  const tokS = durationS > 0 ? Number((completionTokens / durationS).toFixed(2)) : 0

  const isLocal =
    !providerId || providerId === "ollama" || (modelName && modelName.includes("gemma4"))

  return {
    db_path: DB_PATH,
    source: isLocal ? "local" : "cloud",
    event_type: "token_usage",
    session_id: sessionId,
    model_name: modelName,
    prompt_tokens: Math.round(promptTokens),
    completion_tokens: Math.round(completionTokens),
    cache_read_tokens: Math.round(cacheReadTokens),
    metadata: {
      client: "opencode",
      event_type: type,
      duration_s: Number(durationS.toFixed(3)),
      tok_s: tokS,
      reasoning_tokens: Math.round(num(tokens.reasoning)),
      cache_write_tokens: Math.round(num(tokens.cache?.write)),
    },
  }
}

export function writeTelemetry(record) {
  return new Promise((resolve) => {
    const child = execFile(
      "/usr/bin/python3",
      ["-c", WRITER_PY],
      { timeout: 5000 },
      (err) => resolve(!err)
    )
    if (child.stdin) {
      child.stdin.on("error", () => {})
      child.stdin.end(JSON.stringify(record))
    }
  })
}

async function handleEvent(event) {
  try {
    const record = extractTelemetry(event)
    if (record) await writeTelemetry(record)
  } catch {
    // Telemetry must never interrupt coding sessions.
  }
}

const TokenWhackOpenCodePlugin = {
  id: "opencode-tokenwhack",

  // OpenCode 2.x entrypoint
  async setup(ctx) {
    const controller = new AbortController()
    const sub = ctx?.event?.subscribe
    if (typeof sub === "function") {
      ;(async () => {
        try {
          for await (const event of sub.call(ctx.event, { signal: controller.signal })) {
            await handleEvent(event)
          }
        } catch {
          // Stream closed or aborted on shutdown.
        }
      })()
    }
    return () => controller.abort()
  },

  // OpenCode 1.x fallback entrypoint
  async server() {
    return {
      event: ({ event }) => handleEvent(event),
    }
  },
}

export default TokenWhackOpenCodePlugin
export { TokenWhackOpenCodePlugin }
