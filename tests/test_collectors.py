import json
from tokenwhack.collectors import collect_claude_code, collect_codex_cli


def test_collect_claude_code_parses_jsonl(tmp_path):
    proj = tmp_path / "-Users-dev-DemoApp"
    proj.mkdir()
    log = proj / "session.jsonl"
    repo_dir = tmp_path / "DemoApp"
    repo_dir.mkdir()

    entries = [
        {
            "timestamp": "2026-12-30T10:00:00Z",
            "cwd": str(repo_dir),
            "message": {
                "model": "claude-sonnet-4-5",
                "usage": {
                    "input_tokens": 1200,
                    "cache_read_input_tokens": 8000,
                    "cache_creation_input_tokens": 300,
                    "output_tokens": 500,
                },
            },
        }
    ]
    log.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")

    res = collect_claude_code(base_dir=str(tmp_path))
    assert res["turns"] == 1
    assert res["input_tokens"] == 1500
    assert res["cache_read_tokens"] == 8000
    assert res["output_tokens"] == 500
    assert res["billed_tokens"] == 2000
    assert res["models"]["claude-sonnet-4-5"] == 2000
    assert "DemoApp" in res["repos"]


def test_collect_codex_cli_parses_jsonl(tmp_path):
    sess_dir = tmp_path / "2026" / "12"
    sess_dir.mkdir(parents=True)
    log = sess_dir / "rollout.jsonl"
    repo_dir = tmp_path / "MyRepo"
    repo_dir.mkdir()

    entries = [
        {
            "timestamp": "2026-12-30T11:00:00Z",
            "type": "session_meta",
            "payload": {"model": "gpt-5-codex", "cwd": str(repo_dir)},
        },
        {
            "timestamp": "2026-12-30T11:01:00Z",
            "type": "event_msg",
            "payload": {
                "type": "token_count",
                "info": {
                    "last_token_usage": {
                        "input_tokens": 5000,
                        "cached_input_tokens": 4000,
                        "output_tokens": 600,
                    }
                },
            },
        },
    ]
    log.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")

    res = collect_codex_cli(base_dir=str(tmp_path))
    assert res["turns"] == 1
    assert res["input_tokens"] == 1000
    assert res["cache_read_tokens"] == 4000
    assert res["output_tokens"] == 600
    assert res["billed_tokens"] == 1600
    assert res["models"]["gpt-5-codex"] == 1600
    assert "MyRepo" in res["repos"]
