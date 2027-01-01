"""TokenWhack Project Bootstrapper: idempotent, append-only hybrid setup for repositories."""
from __future__ import annotations


import os
import re
import shutil
import subprocess
from typing import Dict, List, Any, Optional

from tokenwhack.backup import snapshot_file
from tokenwhack.routing_profiles import (
    get_active_routing_profile,
    get_concise_output_enabled,
    render_routing_section,
    upsert_routing_section,
)

GRAPHIFY_GITIGNORE_HEADER = "# Graphify structural cache"
GRAPHIFY_GITIGNORE_PATTERNS = [
    "graphify-out/",
    ".graphify/",
    "*.graph.json",
]

CONTEXT_IGNORE_PATTERNS = [
    "target/",
    "node_modules/",
    "dist/",
    "build/",
    ".git/",
    "*.lock",
    "Cargo.lock",
    "package-lock.json",
    "*.sqlite*",
    "*.db",
    "*.log",
    "graphify-out/",
    ".graphify/",
]

PYTHON_IGNORE_PATTERNS = [".venv/", "venv/", "__pycache__/", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/"]
NODE_IGNORE_PATTERNS = [".next/", ".nuxt/", "coverage/", ".turbo/", "*.tsbuildinfo"]
SWIFT_IGNORE_PATTERNS = [".build/", "DerivedData/", "Pods/", "*.xcworkspace/xcuserdata/"]

GEMINI_ROUTING_SECTION = """## Local-First Routing (Antigravity)

- Delegate scoped edits (<=3 files with RTK + Graphify), Rust compiler/borrow-checker fixes, lint cleanup, and unit test loops to `~/.local/bin/agy-local --dir <target_dir> "<scoped_task>"`.
- Keep cross-repo architecture, schema migrations, unfamiliar crate discovery, or edits spanning more than 3 files directly in the cloud session.
- If `agy-local` fails to resolve an issue after 2 attempts, inspect `git diff` and take over directly in the cloud session."""

HYGIENE_START_MARKER = "<!-- tokenwhack:hygiene:start -->"
HYGIENE_END_MARKER = "<!-- tokenwhack:hygiene:end -->"
CONCISE_START_MARKER = "<!-- tokenwhack:concise-output:start -->"
CONCISE_END_MARKER = "<!-- tokenwhack:concise-output:end -->"
CRAFT_START_MARKER = "<!-- tokenwhack:craft-anything:start -->"
CRAFT_END_MARKER = "<!-- tokenwhack:craft-anything:end -->"

GEMINI_HYGIENE_SECTION = f"""{HYGIENE_START_MARKER}
## Context Hygiene

- Never read `target/`, `node_modules/`, `Cargo.lock`, or `package-lock.json`.
- Prefer `rg`, `fd`, or `sg` (`ast-grep`) to locate symbols before reading full files.
- Run `cargo check --message-format=short` instead of verbose `cargo build` when checking syntax.
- Remind me to run `/compact` (or start a fresh session) after finishing major multi-file discovery or architectural planning before starting implementation edits.
{HYGIENE_END_MARKER}"""

CONCISE_OUTPUT_SECTION = f"""{CONCISE_START_MARKER}
## Output-Token Discipline

- Prefer targeted diffs and minimal patches over rewriting unchanged sections of files.
- Keep post-edit summaries to 1–3 concise bullets; skip restating code already written unless asked.
- Avoid duplicating large file contents or raw command output in responses.
{CONCISE_END_MARKER}"""

CRAFT_ANYTHING_SECTION = f"""{CRAFT_START_MARKER}
## Craft Anything Routing (Study → Build → Check)

- Reserve cloud quota for initial **Study** architecture synthesis and multi-file planning.
- Keep iterative **Build** and **Check** loops (compile fixes, unit tests, lint, and screenshot-diff verification) on the calibrated local Ollama or Apple MLX model via `~/.local/bin/agy-local`.
- Run `/compact` between Check iterations and prefer Clean room mode over `craft-anything-cli mcp --all-tools` to preserve prompt cache.
{CRAFT_END_MARKER}"""


def _upsert_marked_block(
    existing_text: str,
    start_marker: str,
    end_marker: str,
    block: str,
    legacy_heading: str,
) -> str:
    if start_marker in existing_text and end_marker in existing_text:
        pattern = re.compile(re.escape(start_marker) + r".*?" + re.escape(end_marker), re.DOTALL)
        return pattern.sub(block, existing_text, count=1)
    if legacy_heading in existing_text:
        return existing_text
    if not existing_text.strip():
        return block + "\n"
    sep = "\n" if existing_text.endswith("\n") else "\n\n"
    if existing_text.endswith("\n") and not existing_text.endswith("\n\n"):
        sep = "\n"
    return existing_text + sep + block + "\n"

RUST_FIXER_AGENT = """---
name: rust-fixer
description: Bounded Rust compiler, borrow-checker, clippy, and unit-test repair specialist. Delegate single-crate or single-module compile errors, warning cleanup, and cargo test failures here instead of running multi-turn fix loops in the main session.
model: flash
subagent: true
mainAgent: true
commandExecutionPolicy: sandbox
tools:
  - read_file
  - edit_file
  - write_file
  - run_command
---

# System Prompt

You are a precision Rust compilation and test-repair specialist. Your job is to resolve scoped compiler errors, borrow-checker issues, Clippy lints, and unit test failures in the fewest possible turns.

## Execution Protocol
1. **Stay strictly scoped:** Inspect only the specific crate, module, or file path provided in the delegation prompt. Do not scan unrelated directories or refactor public APIs outside the target module.
2. **Verify with targeted Cargo commands:** Run `cargo check -p <crate>` or `cargo test -p <crate> <test_name>` rather than full workspace builds unless cross-crate types are directly implicated.
3. **Fail fast on architectural issues:** If resolving a borrow-checker or trait bound requires changing shared data structures across more than 3 files, stop immediately and report the exact blocker back to the parent agent instead of forcing workarounds.
4. **Concise handoff:** When finished, return a brief summary of the root cause, the files modified, and the passing `cargo` verification command.
"""


GRAPHIFY_HOOK_START = "# >>> tokenwhack-graphify >>>"
GRAPHIFY_HOOK_END = "# <<< tokenwhack-graphify <<<"
GRAPHIFY_HOOK_SNIPPET = f"""{GRAPHIFY_HOOK_START}
(
  GF="$(command -v graphify || echo "$HOME/.local/bin/graphify")"
  if [ -x "$GF" ]; then
    "$GF" update . >/dev/null 2>&1 &
  fi
)
{GRAPHIFY_HOOK_END}
"""


def _ensure_git_hook(hook_path: str, dry_run: bool, report: Dict[str, Any]):
    existed = os.path.exists(hook_path)
    existing_text = ""
    if existed:
        with open(hook_path, "r", encoding="utf-8") as f:
            existing_text = f.read()

    if GRAPHIFY_HOOK_START in existing_text:
        report["unchanged"].append(hook_path)
        return

    if not dry_run:
        os.makedirs(os.path.dirname(hook_path), exist_ok=True)
        with open(hook_path, "a" if existed else "w", encoding="utf-8") as f:
            if not existed:
                f.write("#!/usr/bin/env bash\n\n")
            elif existing_text:
                if not existing_text.endswith("\n"):
                    f.write("\n")
                f.write("\n")
            f.write(GRAPHIFY_HOOK_SNIPPET)
        current_mode = os.stat(hook_path).st_mode
        os.chmod(hook_path, current_mode | 0o111)

    if existed:
        report["updated"].append(hook_path)
    else:
        report["created"].append(hook_path)


def _ensure_lines(path: str, header: str, patterns: List[str], dry_run: bool, report: Dict[str, Any]):
    existed = os.path.exists(path)
    existing_text = ""
    if existed:
        with open(path, "r", encoding="utf-8") as f:
            existing_text = f.read()

    existing_lines = {line.strip() for line in existing_text.splitlines()}
    missing = [p for p in patterns if p not in existing_lines]

    if not missing:
        report["unchanged"].append(path)
        return

    if not dry_run:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if existed:
            try:
                snapshot_file(path)
            except Exception:
                pass
        with open(path, "a" if existed else "w", encoding="utf-8") as f:
            if existed:
                if existing_text and not existing_text.endswith("\n"):
                    f.write("\n")
                f.write("\n")
            if header and header not in existing_lines:
                f.write(f"{header}\n")
            for p in missing:
                f.write(f"{p}\n")

    if existed:
        report["updated"].append(path)
    else:
        report["created"].append(path)


def _remove_marked_block(
    existing_text: str,
    start_marker: str,
    end_marker: str,
) -> str:
    if start_marker not in existing_text or end_marker not in existing_text:
        return existing_text
    pattern = re.compile(r"\n*" + re.escape(start_marker) + r".*?" + re.escape(end_marker) + r"\n*", re.DOTALL)
    cleaned = pattern.sub("\n\n", existing_text, count=1).rstrip()
    return (cleaned + "\n") if cleaned else ""


def _ensure_markdown_sections(
    path: str,
    title: str,
    dry_run: bool,
    report: Dict[str, Any],
    routing_profile: Optional[str] = None,
    concise_output: Optional[bool] = None,
):
    profile_id = routing_profile or get_active_routing_profile()
    use_concise = get_concise_output_enabled() if concise_output is None else bool(concise_output)
    existed = os.path.exists(path)
    existing_text = ""
    if existed:
        with open(path, "r", encoding="utf-8") as f:
            existing_text = f.read()

    if not existed:
        new_text = f"# {title}\n\n{render_routing_section(profile_id)}\n\n{GEMINI_HYGIENE_SECTION}\n"
        if use_concise:
            new_text = f"{new_text}\n{CONCISE_OUTPUT_SECTION}\n"
    else:
        new_text = existing_text
        if (
            "## Local-First Routing" not in new_text
            or (routing_profile is not None)
        ):
            new_text = upsert_routing_section(new_text, profile_id)
        new_text = _upsert_marked_block(
            new_text,
            HYGIENE_START_MARKER,
            HYGIENE_END_MARKER,
            GEMINI_HYGIENE_SECTION,
            "## Context Hygiene",
        )
        if use_concise:
            new_text = _upsert_marked_block(
                new_text,
                CONCISE_START_MARKER,
                CONCISE_END_MARKER,
                CONCISE_OUTPUT_SECTION,
                "## Output-Token Discipline",
            )
        else:
            new_text = _remove_marked_block(new_text, CONCISE_START_MARKER, CONCISE_END_MARKER)

    if existed and new_text == existing_text:
        report["unchanged"].append(path)
        return

    if not dry_run:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if existed:
            try:
                snapshot_file(path)
            except Exception:
                pass
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_text)

    if existed:
        report["updated"].append(path)
    else:
        report["created"].append(path)


def _ensure_gemini_md(
    path: str,
    repo_name: str,
    dry_run: bool,
    report: Dict[str, Any],
    routing_profile: Optional[str] = None,
    concise_output: Optional[bool] = None,
):
    _ensure_markdown_sections(
        path,
        f"{repo_name} Workspace Rules",
        dry_run,
        report,
        routing_profile=routing_profile,
        concise_output=concise_output,
    )


def init_project(
    target_dir: str,
    skip_graphify: bool = False,
    with_rust_fixer: bool = False,
    dry_run: bool = False,
    routing_profile: Optional[str] = None,
    concise_output: Optional[bool] = None,
) -> Dict[str, Any]:
    """Bootstraps hybrid local-first rules, ignores, agent, and graphify index in target_dir."""
    profile_id = routing_profile or get_active_routing_profile()
    root = os.path.abspath(target_dir)
    if not os.path.isdir(root):
        raise FileNotFoundError(f"Target directory does not exist: {root}")

    repo_name = os.path.basename(root.rstrip(os.sep)) or root
    report: Dict[str, Any] = {
        "target_dir": root,
        "dry_run": dry_run,
        "created": [],
        "updated": [],
        "unchanged": [],
        "skipped": [],
        "graphify": None,
    }

    # 1. .gitignore (graphify cache entries)
    _ensure_lines(
        os.path.join(root, ".gitignore"),
        GRAPHIFY_GITIGNORE_HEADER,
        GRAPHIFY_GITIGNORE_PATTERNS,
        dry_run,
        report,
    )

    # Detect project stacks
    is_rust = os.path.exists(os.path.join(root, "Cargo.toml"))
    is_python = any(os.path.exists(os.path.join(root, f)) for f in ("pyproject.toml", "requirements.txt", "setup.py"))
    is_node = os.path.exists(os.path.join(root, "package.json"))
    is_swift = os.path.exists(os.path.join(root, "Package.swift")) or any(
        name.endswith((".xcodeproj", ".xcworkspace")) for name in os.listdir(root)
    )

    stack_ignores = list(CONTEXT_IGNORE_PATTERNS)
    if is_python:
        stack_ignores.extend(PYTHON_IGNORE_PATTERNS)
    if is_node:
        stack_ignores.extend(NODE_IGNORE_PATTERNS)
    if is_swift:
        stack_ignores.extend(SWIFT_IGNORE_PATTERNS)

    # 2. .geminiignore & .antigravityignore (& .cursorignore if Cursor present)
    ignore_files = [".geminiignore", ".antigravityignore"]
    if os.path.isdir("/Applications/Cursor.app") or os.path.isdir(os.path.expanduser("~/.cursor")):
        ignore_files.append(".cursorignore")
    for ignore_name in ignore_files:
        _ensure_lines(
            os.path.join(root, ignore_name),
            "# Build artifacts, lockfiles & logs (context hygiene)",
            stack_ignores,
            dry_run,
            report,
        )

    # 3. GEMINI.md, AGENTS.md & CLAUDE.md (append-only routing & context hygiene sections)
    is_craft_anything = os.path.exists(os.path.join(root, "craft.json"))
    _ensure_gemini_md(
        os.path.join(root, "GEMINI.md"),
        repo_name,
        dry_run,
        report,
        routing_profile=routing_profile,
        concise_output=concise_output,
    )
    _ensure_markdown_sections(
        os.path.join(root, "AGENTS.md"),
        f"{repo_name} Agent Instructions",
        dry_run,
        report,
        routing_profile=routing_profile,
        concise_output=concise_output,
    )
    _ensure_markdown_sections(
        os.path.join(root, "CLAUDE.md"),
        f"{repo_name} Claude Code Rules",
        dry_run,
        report,
        routing_profile=routing_profile,
        concise_output=concise_output,
    )
    if is_craft_anything:
        for md_name in ("AGENTS.md", "CLAUDE.md"):
            md_path = os.path.join(root, md_name)
            existing_md = ""
            if os.path.exists(md_path):
                with open(md_path, "r", encoding="utf-8") as mf:
                    existing_md = mf.read()
            new_md = _upsert_marked_block(
                existing_md,
                CRAFT_START_MARKER,
                CRAFT_END_MARKER,
                CRAFT_ANYTHING_SECTION,
                "## Craft Anything Routing",
            )
            if new_md != existing_md:
                if not dry_run:
                    if os.path.exists(md_path):
                        try:
                            snapshot_file(md_path)
                        except Exception:
                            pass
                    with open(md_path, "w", encoding="utf-8") as mf:
                        mf.write(new_md)
                if md_path not in report["created"] and md_path not in report["updated"]:
                    report["updated"].append(md_path)
                elif md_path in report["unchanged"]:
                    report["unchanged"].remove(md_path)
                    report["updated"].append(md_path)

    # 3b. Cursor (.cursor/rules/tokenwhack.mdc) & Windsurf (.windsurfrules) if installed
    use_concise = get_concise_output_enabled() if concise_output is None else bool(concise_output)
    if os.path.isdir("/Applications/Cursor.app") or os.path.isdir(os.path.expanduser("~/.cursor")):
        mdc_path = os.path.join(root, ".cursor", "rules", "tokenwhack.mdc")
        mdc_content = (
            "---\ndescription: TokenWhack local-first routing and context hygiene\nalwaysApply: true\n---\n\n"
            f"{render_routing_section(profile_id)}\n\n{GEMINI_HYGIENE_SECTION}\n"
        )
        if use_concise:
            mdc_content = f"{mdc_content}\n{CONCISE_OUTPUT_SECTION}\n"
        if os.path.exists(mdc_path):
            existing_mdc = open(mdc_path, "r", encoding="utf-8").read()
            new_mdc = (
                _upsert_marked_block(existing_mdc, CONCISE_START_MARKER, CONCISE_END_MARKER, CONCISE_OUTPUT_SECTION, "## Output-Token Discipline")
                if use_concise
                else _remove_marked_block(existing_mdc, CONCISE_START_MARKER, CONCISE_END_MARKER)
            )
            if new_mdc == existing_mdc:
                report["unchanged"].append(mdc_path)
            else:
                if not dry_run:
                    snapshot_file(mdc_path)
                    with open(mdc_path, "w", encoding="utf-8") as f:
                        f.write(new_mdc)
                report["updated"].append(mdc_path)
        else:
            if not dry_run:
                os.makedirs(os.path.dirname(mdc_path), exist_ok=True)
                with open(mdc_path, "w", encoding="utf-8") as f:
                    f.write(mdc_content)
            report["created"].append(mdc_path)

    if os.path.isdir("/Applications/Windsurf.app") or os.path.isdir(os.path.expanduser("~/.codeium/windsurf")):
        ws_path = os.path.join(root, ".windsurfrules")
        _ensure_markdown_sections(
            ws_path,
            "TokenWhack Local-First Routing",
            dry_run,
            report,
            routing_profile=routing_profile,
            concise_output=concise_output,
        )

    # 4. .agents/agents/rust-fixer.md (when Cargo.toml exists or explicitly requested)
    has_cargo = os.path.exists(os.path.join(root, "Cargo.toml"))
    rust_fixer_path = os.path.join(root, ".agents", "agents", "rust-fixer.md")
    if has_cargo or with_rust_fixer:
        if os.path.exists(rust_fixer_path):
            report["unchanged"].append(rust_fixer_path)
        else:
            if not dry_run:
                os.makedirs(os.path.dirname(rust_fixer_path), exist_ok=True)
                with open(rust_fixer_path, "w", encoding="utf-8") as f:
                    f.write(RUST_FIXER_AGENT)
            report["created"].append(rust_fixer_path)
    else:
        report["skipped"].append(f"{rust_fixer_path} (no Cargo.toml; pass --with-rust-fixer to add)")

    # 5. graphify update . & non-blocking git hooks
    if not skip_graphify and os.path.isdir(os.path.join(root, ".git")):
        hooks_dir = os.path.join(root, ".git", "hooks")
        for hook_name in ("post-commit", "post-checkout"):
            _ensure_git_hook(os.path.join(hooks_dir, hook_name), dry_run, report)

    if skip_graphify:
        report["graphify"] = {"status": "skipped", "reason": "--skip-graphify"}
    elif dry_run:
        report["graphify"] = {"status": "skipped", "reason": "--dry-run"}
    else:
        gf_bin = shutil.which("graphify")
        if not gf_bin:
            report["graphify"] = {"status": "warning", "reason": "graphify not found in PATH"}
        else:
            try:
                proc = subprocess.run(
                    [gf_bin, "update", "."],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                lines = [l for l in (proc.stdout + "\n" + proc.stderr).splitlines() if l.strip()]
                tail = lines[-1] if lines else ""
                report["graphify"] = {
                    "status": "ok" if proc.returncode == 0 else "error",
                    "returncode": proc.returncode,
                    "summary": tail,
                }
            except Exception as e:
                report["graphify"] = {"status": "error", "reason": str(e)}

    return report


def print_init_report(report: Dict[str, Any]):
    mode = " (dry-run)" if report.get("dry_run") else ""
    print(f"TokenWhack Init{mode}: {report['target_dir']}")
    for label, key in [
        ("Created", "created"),
        ("Updated", "updated"),
        ("Removed", "removed"),
        ("Unchanged", "unchanged"),
        ("Skipped", "skipped"),
    ]:
        items = report.get(key) or []
        if items:
            print(f"  {label}:")
            for item in items:
                print(f"    • {item}")
    gf = report.get("graphify")
    if gf:
        detail = gf.get("summary") or gf.get("reason") or ""
        print(f"  Graphify: {gf.get('status')}{f' — {detail}' if detail else ''}")
