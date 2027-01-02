"""Unit tests for TokenWhack Release A (Yield, Statusline, Cold-Cache Guard, Minimal-Diff)."""
from __future__ import annotations

import json
import subprocess
import sys
import time

from tokenwhack.cache_guard import (
    detect_competing_cache_guard,
    disable_cache_guard,
    enable_cache_guard,
    evaluate_cache_submit,
    get_cache_guard_status,
    record_cache_stop,
)
from tokenwhack.db import TelemetryDB
from tokenwhack.doctor import check_hybrid_stack
from tokenwhack.init_project import CONCISE_END_MARKER, CONCISE_START_MARKER, init_project
from tokenwhack.statusline import install_statusline, remove_statusline, render_statusline
from tokenwhack.yield_metrics import compute_yield_metrics


def test_release_a_minimal_diff_idempotency(tmp_path):
    init_project(str(tmp_path), skip_graphify=True, concise_output=True)
    txt = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert CONCISE_START_MARKER in txt and CONCISE_END_MARKER in txt
    res = init_project(str(tmp_path), skip_graphify=True, concise_output=True)
    assert str(tmp_path / "CLAUDE.md") in res["unchanged"]
    init_project(str(tmp_path), skip_graphify=True, concise_output=False)
    assert CONCISE_START_MARKER not in (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")


def test_tokens_per_commit_and_non_git_zero_commit(tmp_path):
    # Non-Git workspace -> 0 commits, N/A per commit, zero_commit_burn > 0
    non_git = tmp_path / "plain_dir"
    non_git.mkdir()
    db_path = str(tmp_path / "telemetry.db")
    db = TelemetryDB(db_path=db_path)
    db.log_event(
        source="claude_code",
        event_type="token_usage",
        session_id="s-plain",
        prompt_tokens=15_000,
        completion_tokens=3_000,
        metadata={"cwd": str(non_git)},
        ingest_source="otel",
    )
    ym_plain = compute_yield_metrics(
        repo_paths=[str(non_git)],
        uncached_tokens=15_000,
        output_tokens=3_000,
        db_path=db_path,
    )
    assert ym_plain["commits"] == 0
    assert ym_plain["uncached_tokens_per_commit"] is None
    assert ym_plain["output_tokens_per_commit"] is None
    assert ym_plain["zero_commit_burn_tokens"] == 18_000

    # Git repo with 2 commits -> divides cleanly
    git_repo = tmp_path / "git_repo"
    git_repo.mkdir()
    subprocess.run(["git", "-C", str(git_repo), "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(git_repo), "config", "user.email", "t@example.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(git_repo), "config", "user.name", "Tester"], check=True, capture_output=True)
    (git_repo / "a.txt").write_text("1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(git_repo), "add", "a.txt"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(git_repo), "commit", "-m", "c1"], check=True, capture_output=True)
    (git_repo / "a.txt").write_text("2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(git_repo), "commit", "-am", "c2"], check=True, capture_output=True)

    ym_git = compute_yield_metrics(
        repo_paths=[str(git_repo)],
        uncached_tokens=20_000,
        output_tokens=4_000,
        db_path=db_path,
    )
    assert ym_git["commits"] == 2
    assert ym_git["uncached_tokens_per_commit"] == 10_000
    assert ym_git["output_tokens_per_commit"] == 2_000


def test_statusline_render_speed_and_install_remove(tmp_path):
    state_path = str(tmp_path / "cg.json")
    cfg_path = str(tmp_path / "cfg.json")
    settings_path = str(tmp_path / "settings.json")
    backup_root = str(tmp_path / "backups")

    rw_cache_path = str(tmp_path / "rw_cache.json")

    t0 = time.perf_counter()
    line = render_statusline(
        stdin_text=json.dumps({"context_window": {"used_percentage": 42}}),
        cache_state_path=state_path,
        config_path=cfg_path,
        runway_cache_path=rw_cache_path,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert "TW · ctx 42%" in line
    assert "cache warm" in line
    assert elapsed_ms < 50.0

    # Empty stdin works gracefully
    empty_line = render_statusline(stdin_text="", cache_state_path=state_path, config_path=cfg_path, runway_cache_path=rw_cache_path)
    assert empty_line.startswith("TW · ctx --")

    # Install + dry-run + remove
    dry = install_statusline(dry_run=True, settings_path=settings_path, backup_root=backup_root)
    assert dry["dry_run"] is True and not (tmp_path / "settings.json").exists()

    inst = install_statusline(dry_run=False, settings_path=settings_path, backup_root=backup_root)
    assert inst["skipped"] is False
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["statusLine"]["command"] == "tokenwhack statusline"

    rem = remove_statusline(dry_run=False, settings_path=settings_path, backup_root=backup_root)
    assert rem["removed"] is True
    assert "statusLine" not in json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))


def test_cold_cache_guard_state_machine_and_coexistence(tmp_path):
    state_path = str(tmp_path / "cg_state.json")
    cfg_path = str(tmp_path / "config.json")
    settings_path = str(tmp_path / "settings.json")
    backup_root = str(tmp_path / "backups")
    t_stop = 1_000_000.0

    # 1. Under 100K passes
    record_cache_stop(
        stdin_text=json.dumps({"session_id": "s1", "context_tokens": 50_000}),
        state_path=state_path,
        now_ts=t_stop,
    )
    assert evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "s1", "prompt": "hello"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 4000,
        env={},
    )["allow"] is True

    # 2. >=100K + cold (65m idle) -> /compact passes immediately
    record_cache_stop(
        stdin_text=json.dumps({"session_id": "s2", "context_tokens": 142_000}),
        state_path=state_path,
        now_ts=t_stop,
    )
    assert evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "s2", "prompt": "/compact"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 3900,
        env={},
    )["allow"] is True

    # 3. Env bypass passes
    assert evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "s2", "prompt": "edit file"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 3900,
        env={"TOKENWHACK_CACHE_GUARD": "0"},
    )["allow"] is True

    # 4. Cold >=100K blocks once, then allows on retry within 120s
    first = evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "s2", "prompt": "refactor module"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 3900,
        env={},
    )
    assert first["allow"] is False
    assert "142K" in first["message"]

    second = evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "s2", "prompt": "refactor module"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 3920,
        env={},
    )
    assert second["allow"] is True
    assert second["reason"] == "confirmed"

    # 5. Coexistence detection steps aside if cold-cache-guard is already present
    (tmp_path / "settings.json").write_text(
        json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "cold-cache-guard"}]}]}}),
        encoding="utf-8",
    )
    assert detect_competing_cache_guard(settings_path=settings_path) == "cold-cache-guard"
    en_step = enable_cache_guard(settings_path=settings_path, backup_root=backup_root)
    assert en_step["skipped"] is True

    # 6. Clean enable/disable when no competing hook exists
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")
    en = enable_cache_guard(settings_path=settings_path, backup_root=backup_root)
    assert en["enabled"] is True
    dis = disable_cache_guard(settings_path=settings_path, backup_root=backup_root)
    assert dis["updated"] is True

    # 7. Doctor includes cache_guard key with claude & codex clients
    hybrid = check_hybrid_stack(include_mem_sample=False)
    assert "cache_guard" in hybrid
    assert "claude" in hybrid["cache_guard"]["clients"]
    assert "codex" in hybrid["cache_guard"]["clients"]


def test_codex_cache_guard_namespace_ttl_hooks_and_fail_open(tmp_path):
    state_path = str(tmp_path / "cg_state.json")
    cfg_path = str(tmp_path / "config.json")
    claude_settings = str(tmp_path / "claude_settings.json")
    codex_hooks = str(tmp_path / "codex_hooks.json")
    backup_root = str(tmp_path / "backups")
    empty_sessions = str(tmp_path / "no_sessions")
    t_stop = 2_000_000.0

    # 1. Namespaced state: claude:shared vs codex:shared never collide; Codex uses 30m TTL
    record_cache_stop(
        stdin_text=json.dumps({"session_id": "shared", "context_tokens": 120_000}),
        state_path=state_path,
        now_ts=t_stop,
        client="claude",
    )
    record_cache_stop(
        stdin_text=json.dumps({"session_id": "shared", "context_tokens": 120_000}),
        state_path=state_path,
        now_ts=t_stop,
        client="codex",
    )
    state_obj = json.loads((tmp_path / "cg_state.json").read_text(encoding="utf-8"))
    assert "claude:shared" in state_obj["sessions"]
    assert "codex:shared" in state_obj["sessions"]

    # At +35m: Claude (60m TTL) is still warm, Codex (30m TTL) is cold -> blocks once
    claude_res = evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "shared", "prompt": "go"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 35 * 60,
        env={},
        client="claude",
    )
    assert claude_res["allow"] is True

    codex_res = evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "shared", "prompt": "go"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 35 * 60,
        env={},
        client="codex",
        codex_sessions_dir=empty_sessions,
    )
    assert codex_res["allow"] is False
    assert codex_res["client"] == "codex"

    # 2. Fail-open when Codex stdin JSON omits token counts and no local JSONL exists
    record_cache_stop(
        stdin_text=json.dumps({"session_id": "codex-no-tok"}),
        state_path=state_path,
        now_ts=t_stop,
        client="codex",
        codex_sessions_dir=empty_sessions,
    )
    fail_open = evaluate_cache_submit(
        stdin_text=json.dumps({"session_id": "codex-no-tok", "prompt": "hi"}),
        state_path=state_path,
        config_path=cfg_path,
        now_ts=t_stop + 35 * 60,
        env={},
        client="codex",
        codex_sessions_dir=empty_sessions,
    )
    assert fail_open["allow"] is True

    # 3. ~/.codex/hooks.json enable/disable with dry-run, backup, and preserving unrelated hooks
    (tmp_path / "codex_hooks.json").write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo user-hook"}]}]}}),
        encoding="utf-8",
    )
    dry = enable_cache_guard(dry_run=True, client="codex", codex_hooks_path=codex_hooks, backup_root=backup_root)
    assert dry["dry_run"] is True
    assert "cache-stop" not in (tmp_path / "codex_hooks.json").read_text(encoding="utf-8")

    en = enable_cache_guard(dry_run=False, client="codex", codex_hooks_path=codex_hooks, backup_root=backup_root)
    assert en["enabled"] is True
    assert en["codex_note"]
    wired = json.loads((tmp_path / "codex_hooks.json").read_text(encoding="utf-8"))
    assert len(wired["hooks"]["Stop"]) == 2
    assert "statusMessage" not in json.dumps(wired)
    assert "tokenwhack hook cache-stop --client codex" in json.dumps(wired["hooks"]["Stop"])
    assert "tokenwhack hook cache-submit --client codex" in json.dumps(wired["hooks"]["UserPromptSubmit"])

    st = get_cache_guard_status(settings_path=claude_settings, codex_hooks_path=codex_hooks)
    assert st["clients"]["codex"]["enabled"] is True

    dis = disable_cache_guard(dry_run=False, client="codex", codex_hooks_path=codex_hooks, backup_root=backup_root)
    assert dis["updated"] is True
    after = json.loads((tmp_path / "codex_hooks.json").read_text(encoding="utf-8"))
    assert len(after["hooks"]["Stop"]) == 1
    assert "echo user-hook" in json.dumps(after["hooks"]["Stop"])
    assert "UserPromptSubmit" not in after["hooks"]
