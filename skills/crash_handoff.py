#!/usr/bin/python3
# {§boundary} {§crash-handoff}
"""Bridge Omarchy `coredumpctl` crash notifications into a dedicated Plurnk diagnosis session.

Mirrors `omarchy-agent-crash <pid> [comm] [exe] [signal]` while adding `--latest` lookup,
non-sensitive `coredumpctl info` metadata extraction, deterministic `crash-<comm>-<pid>` session
naming (`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`), proposal-gated (`202` `review`) headless or TUI
dispatch, and reproducible `plurnk share --format digest-tar` export guidance.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9_-]+")
MAX_INFO_LINES = 60
MAX_LINE_CHARS = 200


def sanitize_session_name(comm: str, pid: str) -> str:
    base = SAFE_SLUG_RE.sub("-", comm.strip()).strip("-_") or "proc"
    prefix = f"crash-{base[:40]}-{pid}"
    cleaned = re.sub(r"^[^A-Za-z0-9]+", "", prefix)[:63]
    return cleaned or f"crash-{pid}"[:63]


def parse_coredump_info_text(raw: str) -> dict[str, str]:
    facts: dict[str, str] = {}
    stack_lines: list[str] = []
    in_stack = False

    for line in raw.splitlines():
        if in_stack:
            if len(stack_lines) < 25 and line.strip():
                stack_lines.append(line[:MAX_LINE_CHARS])
            continue
        stripped = line.strip()
        if stripped.startswith("Stack trace of thread"):
            in_stack = True
            stack_lines.append(line[:MAX_LINE_CHARS])
            continue
        if ":" in line and not line.startswith("\t"):
            key, _, val = line.partition(":")
            k = key.strip().lower()
            v = val.strip()
            if k == "pid" and v:
                facts["pid"] = v.split()[0]
            elif k == "executable" and v:
                facts["exe"] = v
            elif k == "command line" and v:
                facts["cmdline"] = v[:MAX_LINE_CHARS]
            elif k == "signal" and v:
                facts["signal"] = v
            elif k == "timestamp" and v:
                facts["timestamp"] = v
            elif k == "unit" and v:
                facts["unit"] = v

    if stack_lines:
        facts["stackPreview"] = "\n".join(stack_lines)
    if "comm" not in facts and facts.get("exe"):
        facts["comm"] = Path(facts["exe"]).name
    return facts


def resolve_latest_crash() -> dict[str, str]:
    ctl = shutil.which("coredumpctl")
    if not ctl:
        raise RuntimeError("coredumpctl not found on PATH")
    proc = subprocess.run(
        [ctl, "--json=short", "list"],
        capture_output=True,
        text=True,
        timeout=5.0,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError("no core dumps returned by coredumpctl list")
    rows = json.loads(proc.stdout)
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("no recorded core dumps found")
    last = rows[-1]
    if not isinstance(last, dict) or not last.get("pid"):
        raise RuntimeError("malformed coredumpctl JSON entry")
    exe = str(last.get("exe") or "unknown")
    return {
        "pid": str(last["pid"]),
        "comm": Path(exe).name if exe != "unknown" else "unknown",
        "exe": exe,
        "signal": str(last.get("sig") or "unknown"),
        "timestamp": str(last.get("time") or "unknown"),
    }


def collect_crash_facts(
    pid: str | None,
    latest: bool,
    comm: str,
    exe: str,
    signal: str,
    coredump_file: Path | None,
) -> dict[str, Any]:
    facts: dict[str, str] = {}
    if coredump_file is not None:
        raw = coredump_file.read_text(encoding="utf-8", errors="replace")
        facts.update(parse_coredump_info_text(raw))
    elif latest:
        facts.update(resolve_latest_crash())
        pid = facts["pid"]

    resolved_pid = pid or facts.get("pid") or ""
    if not resolved_pid or not re.fullmatch(r"[0-9]+", resolved_pid):
        raise ValueError(f"Not a valid numeric PID: {resolved_pid!r} (pass <pid> or --latest)")

    if coredump_file is None:
        ctl = shutil.which("coredumpctl")
        if ctl:
            info_proc = subprocess.run(
                [ctl, "info", resolved_pid, "--no-pager"],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            if info_proc.returncode == 0 and info_proc.stdout.strip():
                bounded = "\n".join(info_proc.stdout.splitlines()[:MAX_INFO_LINES])
                facts.update(parse_coredump_info_text(bounded))

    final_exe = exe if exe != "unknown" else facts.get("exe", "unknown")
    final_comm = (
        comm
        if comm != "unknown"
        else facts.get("comm") or (Path(final_exe).name if final_exe != "unknown" else "unknown")
    )
    final_signal = signal if signal != "unknown" else facts.get("signal", "unknown")
    final_when = facts.get("timestamp", "unknown")

    session_name = sanitize_session_name(final_comm, resolved_pid)
    omarchy_path = os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy"
    fallback_skill = f"{omarchy_path}/default/agents/skills/omarchy-diagnose-crash/SKILL.md"
    share_cmd = f"plurnk share --session {session_name} --format digest-tar"

    prompt_lines = [
        "A process crashed on this Omarchy machine and I want an evidence-based root-cause diagnosis.",
        "",
        "What systemd-coredump recorded:",
        f"  process:  {final_comm}",
        f"  PID:      {resolved_pid}",
        f"  binary:   {final_exe}",
        f"  signal:   {final_signal}",
        f"  time:     {final_when}",
    ]
    if facts.get("unit"):
        prompt_lines.append(f"  unit:     {facts['unit']}")
    if facts.get("cmdline"):
        prompt_lines.append(f"  cmdline:  {facts['cmdline']}")
    if facts.get("stackPreview"):
        prompt_lines.extend(["", "Initial coredumpctl stack preview:", facts["stackPreview"]])

    prompt_lines.extend(
        [
            "",
            "Follow `skill://omarchy-diagnose-crash/SKILL.md` (fallback path: "
            f"`{fallback_skill}`).",
            "- Leave system configuration untouched during diagnosis; any requested follow-up change "
            "(such as `omarchy-crash-mute`) must stay gated as a `202` review proposal.",
            "- Extract any temporary core file only to a private `mktemp` path and delete it on exit.",
            f"- If this proves to be an upstream bug worth reporting, summarize reproducible evidence (`exec:///` + `log:///`); the operator can export a redacted bundle with `{share_cmd}`.",
        ]
    )

    return {
        "ok": True,
        "pid": resolved_pid,
        "comm": final_comm,
        "exe": final_exe,
        "signal": final_signal,
        "timestamp": final_when,
        "session": session_name,
        "skillUri": "skill://omarchy-diagnose-crash/SKILL.md",
        "proposalPolicy": "review",
        "shareCommand": share_cmd,
        "prompt": "\n".join(prompt_lines),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="plurnk-omarchy crash",
        description="Diagnose a systemd-coredump crash inside a dedicated Plurnk session",
    )
    parser.add_argument("pid", nargs="?", default=None, help="Numeric crashed process PID")
    parser.add_argument("comm", nargs="?", default="unknown", help="Optional process name")
    parser.add_argument("exe", nargs="?", default="unknown", help="Optional executable path")
    parser.add_argument("signal", nargs="?", default="unknown", help="Optional crash signal")
    parser.add_argument("--latest", action="store_true", help="Inspect the most recent coredumpctl entry")
    parser.add_argument("--coredump-file", default=None, help="Read coredumpctl info text from file")
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Dispatch over /acp in 202 review mode instead of opening an interactive TUI",
    )
    parser.add_argument("--url", default=None, help="Override Plurnk daemon URL for --headless")
    parser.add_argument("--inline", action="store_true", help="Launch Plurnk inline in current terminal")
    parser.add_argument("--dry-run", action="store_true", help="Prepare session & prompt without launching")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    try:
        handoff = collect_crash_facts(
            pid=args.pid,
            latest=args.latest,
            comm=args.comm,
            exe=args.exe,
            signal=args.signal,
            coredump_file=Path(args.coredump_file) if args.coredump_file else None,
        )
    except Exception as exc:  # noqa: BLE001
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}))
        else:
            print(f"plurnk-omarchy crash: {exc}", file=sys.stderr)
        return 1

    if args.dry_run:
        if args.json:
            print(json.dumps(handoff, indent=2))
        else:
            print(f"session: {handoff['session']}")
            print(f"share:   {handoff['shareCommand']}")
            print("")
            print(handoff["prompt"])
        return 0

    repo_root = Path(__file__).resolve().parent.parent
    if args.headless:
        bridge = repo_root / "quickshell" / "bridge.py"
        cmd = [sys.executable or "python3", "-B", str(bridge)]
        if args.url:
            cmd.extend(["--url", args.url])
        work_dir = Path.home() / "Work"
        cwd = str(work_dir if work_dir.is_dir() else Path.cwd())
        cmd.extend(
            [
                "ask",
                "--mode",
                "review",
                "--cwd",
                cwd,
                "--session",
                handoff["session"],
                handoff["prompt"],
            ]
        )
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if args.json:
            sys.stdout.write(proc.stdout or json.dumps({"ok": False, "error": proc.stderr.strip()}) + "\n")
        else:
            if proc.stdout:
                sys.stdout.write(proc.stdout)
            if proc.stderr:
                sys.stderr.write(proc.stderr)
        return proc.returncode

    cli = repo_root / "bin" / "plurnk-omarchy"
    launch_cmd = [str(cli), "launch", "--session", handoff["session"]]
    if args.inline:
        launch_cmd.append("--inline")
    launch_cmd.extend(["--", "--", handoff["prompt"]])
    os.execv(str(cli), launch_cmd)


if __name__ == "__main__":
    raise SystemExit(main())
