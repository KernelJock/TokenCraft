"""TokenCraft Audit Engine: Cloud & Local Token Aggregator."""

import glob
import json
import os
import sys

LEDGER_PATH = os.path.expanduser("~/.tokencraft/local_telemetry.jsonl")

def get_local_telemetry():
    """Reads local Ollama runs recorded by agy-local."""
    if not os.path.exists(LEDGER_PATH):
        return {"runs": 0, "prompt_tokens": 0, "eval_tokens": 0, "total_tokens": 0, "models": {}}

    runs = 0
    prompt_tokens = 0
    eval_tokens = 0
    models = {}

    with open(LEDGER_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                runs += 1
                p_in = entry.get("prompt_eval_count", 0)
                e_out = entry.get("eval_count", 0)
                prompt_tokens += p_in
                eval_tokens += e_out
                m = entry.get("model", "unknown")
                models.setdefault(m, 0)
                models[m] += (p_in + e_out)
            except json.JSONDecodeError:
                continue

    return {
        "runs": runs,
        "prompt_tokens": prompt_tokens,
        "eval_tokens": eval_tokens,
        "total_tokens": prompt_tokens + eval_tokens,
        "models": models
    }

def find_transcript(session_id=None, explicit_path=None):
    """Finds the target transcript.jsonl file."""
    if explicit_path and os.path.exists(explicit_path):
        return explicit_path

    brain_base = os.path.expanduser("~/.gemini/antigravity/brain")
    if session_id:
        direct = os.path.join(brain_base, session_id, ".system_generated", "logs", "transcript.jsonl")
        if os.path.exists(direct):
            return direct

    candidates = glob.glob(os.path.join(brain_base, "*", ".system_generated", "logs", "transcript.jsonl"))
    if candidates:
        return max(candidates, key=os.path.getmtime)

    return None

def parse_transcript(transcript_path):
    """Parses Antigravity transcript and combines with local compute telemetry."""
    if not transcript_path or not os.path.exists(transcript_path):
        return None

    cloud_models = {}
    total_turns = 0

    with open(transcript_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                model = entry.get("model")
                if not model:
                    continue

                if model not in cloud_models:
                    cloud_models[model] = {
                        "turns": 0,
                        "input_tokens": 0,
                        "cache_read_tokens": 0,
                        "output_tokens": 0,
                    }

                cloud_models[model]["turns"] += 1
                cloud_models[model]["input_tokens"] += entry.get("input_tokens", 0)
                cloud_models[model]["cache_read_tokens"] += entry.get("cache_read_tokens", 0)
                cloud_models[model]["output_tokens"] += entry.get("output_tokens", 0)
                total_turns += 1
            except json.JSONDecodeError:
                continue

    session_id = "unknown"
    parts = transcript_path.split(os.sep)
    for i, p in enumerate(parts):
        if p == "brain" and i + 1 < len(parts):
            session_id = parts[i + 1]
            break

    total_input = sum(m["input_tokens"] for m in cloud_models.values())
    total_cache = sum(m["cache_read_tokens"] for m in cloud_models.values())
    total_output = sum(m["output_tokens"] for m in cloud_models.values())
    total_billed = total_input + total_output
    total_cloud_tokens = total_input + total_cache + total_output

    cache_hit_rate = 0.0
    if total_input + total_cache > 0:
        cache_hit_rate = round((total_cache / (total_input + total_cache)) * 100, 1)

    local_data = get_local_telemetry()
    total_compute = total_billed + local_data["total_tokens"]
    offload_ratio = 0.0
    if total_compute > 0:
        offload_ratio = round((local_data["total_tokens"] / total_compute) * 100, 1)

    return {
        "session_id": session_id,
        "transcript_path": transcript_path,
        "models": cloud_models,
        "total_turns": total_turns,
        "input_tokens": total_input,
        "cache_read_tokens": total_cache,
        "output_tokens": total_output,
        "billed_tokens": total_billed,
        "total_cloud_tokens": total_cloud_tokens,
        "cache_hit_rate": cache_hit_rate,
        "local": local_data,
        "offload_ratio": offload_ratio
    }

def print_audit_report(data):
    """Prints a formatted ASCII telemetry report."""
    if not data:
        print("❌ No Antigravity transcript found.")
        return

    print("=" * 90)
    print(f"📊 TokenCraft Telemetry Audit | Session: {data['session_id']}")
    print("=" * 90)

    header = f"| {'Model / Engine':<30} | {'Turns':>6} | {'Input Fresh':>12} | {'Cache Read':>14} | {'Output':>10} | {'Total':>12} |"
    sep = f"|{'-'*32}|{'-'*8}|{'-'*14}|{'-'*16}|{'-'*12}|{'-'*14}|"
    print(header)
    print(sep)

    for model, stats in sorted(data["models"].items()):
        turns = stats["turns"]
        inp = stats["input_tokens"]
        cache = stats["cache_read_tokens"]
        out = stats["output_tokens"]
        tot = inp + out
        print(f"| {model:<30} | {turns:>6} | {inp:>12,d} | {cache:>14,d} | {out:>10,d} | {tot:>12,d} |")

    print(sep)
    print(f"| {'TOTAL CLOUD FOOTPRINT':<30} | {data['total_turns']:>6} | {data['input_tokens']:>12,d} | {data['cache_read_tokens']:>14,d} | {data['output_tokens']:>10,d} | {data['billed_tokens']:>12,d} |")
    print(sep)
    
    local = data["local"]
    print(f"| {'LOCAL OFFLOAD (OLLAMA)':<30} | {local['runs']:>6} | {local['prompt_tokens']:>12,d} | {'--':>14} | {local['eval_tokens']:>10,d} | {local['total_tokens']:>12,d} |")
    print("=" * 90)
    print(f"⚡ Context Cache Efficiency: {data['cache_hit_rate']}% of prompt context served from cache.")
    print(f"💻 Hardware Offload Share : {data['offload_ratio']}% of non-cached compute executed locally on Apple Silicon.")
    print(f"💰 Cloud Token Savings   : ~{local['total_tokens']:,} tokens preserved from quota via local runs.")
    print("=" * 90)

if __name__ == "__main__":
    session = sys.argv[1] if len(sys.argv) > 1 else None
    tpath = find_transcript(session_id=session)
    if tpath:
        data = parse_transcript(tpath)
        print_audit_report(data)
    else:
        print("No transcript located.")
