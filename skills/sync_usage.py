#!/usr/bin/python3
# {§boundary} {§usage-telemetry}
"""Project Plurnk `ServiceUsageStatus` into Omarchy's `~/.local/state/omarchy/agents/usage/plurnk.json`.

Queries offline hibernation-safe `plurnk-service usage --days=30 --json` (`plurnk-service#1683`,
opening zero sockets when `plurnk.socket` is hibernated), caches scans under `flock` in
`$XDG_CACHE_HOME/omarchy/agent-usage/plurnk-scan.json` (`SCAN_REUSE_SECONDS = 20`,
`LIMITS_ONLY_REUSE_SECONDS = 900`), and emits Omarchy's `schemaVersion: 1` `omarchy.agents`
display record (`id: "plurnk"`, `name: "Plurnk"`).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import math
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

AGENT_ID = "plurnk"
AGENT_NAME = "Plurnk"
SCAN_REUSE_SECONDS = 20.0
LIMITS_ONLY_REUSE_SECONDS = 900.0
SPEND_DAYS = 30


def default_usage_dir() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME") or os.path.join(Path.home(), ".local", "state")
    return Path(state_home) / "omarchy" / "agents" / "usage"


def default_cache_dir() -> Path:
    cache_home = os.environ.get("XDG_CACHE_HOME") or os.path.join(Path.home(), ".cache")
    return Path(cache_home) / "omarchy" / "agent-usage"


def default_plurnk_data_dir() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(Path.home(), ".local", "share")
    return Path(data_home) / "plurnk"


def augmented_env() -> dict[str, str]:
    home = str(Path.home())
    data_home = os.environ.get("XDG_DATA_HOME") or f"{home}/.local/share"
    parts = [
        os.environ.get("PATH", ""),
        f"{home}/.local/bin",
        f"{home}/.npm-global/bin",
        f"{data_home}/mise/shims",
        f"{data_home}/plurnk/node/bin",
    ]
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(p for p in parts if p)
    return env


def safe_int(val: Any) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        return 0
    return max(0, round(val))


def safe_usd(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    try:
        num = float(val)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(num) or num <= 0 or num >= 10**12:
        return 0.0
    return num


def recent_seven_dates(anchor: date | None = None) -> list[str]:
    end = anchor or datetime.now().date()
    return [(end - timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(6, -1, -1)]


def empty_omarchy_record(
    anchor: date | None = None,
    updated_at: str | None = None,
    status_text: str = "",
    help_text: str = "",
) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "id": AGENT_ID,
        "name": AGENT_NAME,
        "updatedAt": updated_at or datetime.now(timezone.utc).isoformat(),
        "ready": False,
        "hasLocalStats": False,
        "hasPromptStats": True,
        "tierLabel": "",
        "usageStatusText": status_text,
        "authHelpText": help_text,
        "limits": [],
        "limitsStale": False,
        "limitsFetchedAt": 0,
        "todayPrompts": 0,
        "todaySessions": 0,
        "todayTotalTokens": 0,
        "todayTokensByModel": {},
        "recentDays": [{"date": d, "messageCount": 0} for d in recent_seven_dates(anchor)],
        "totalPrompts": 0,
        "totalSessions": 0,
        "activeDays": 0,
        "activeDates": [],
        "modelUsage": {},
    }


def extract_usage_obj(entry: dict[str, Any]) -> dict[str, Any]:
    u = entry.get("usage")
    if isinstance(u, dict):
        return u
    ku = entry.get("knownUsage")
    return ku if isinstance(ku, dict) else {}


def convert_service_usage_to_omarchy_record(
    payload: dict[str, Any],
    include_spend: bool = True,
) -> dict[str, Any]:
    through_raw = str(payload.get("through") or "")
    try:
        through_date = date.fromisoformat(through_raw)
    except ValueError:
        through_date = datetime.now().date()
        through_raw = through_date.strftime("%Y-%m-%d")

    measured_at = str(payload.get("measuredAt") or datetime.now(timezone.utc).isoformat())
    lifetime = payload.get("lifetime") if isinstance(payload.get("lifetime"), dict) else {}

    total_requests = safe_int(lifetime.get("requests"))
    total_prompts = safe_int(lifetime.get("prompts"))
    total_sessions = safe_int(lifetime.get("sessions"))
    active_days = safe_int(lifetime.get("activeDays"))

    if total_requests <= 0 and total_prompts <= 0 and total_sessions <= 0:
        return empty_omarchy_record(anchor=through_date, updated_at=measured_at)

    raw_days = payload.get("days") if isinstance(payload.get("days"), list) else []
    days_by_date: dict[str, dict[str, Any]] = {}
    for row in raw_days:
        if isinstance(row, dict) and isinstance(row.get("date"), str):
            days_by_date[row["date"]] = row

    today_row = days_by_date.get(through_raw) or {}
    today_usage = extract_usage_obj(today_row)
    today_prompts = safe_int(today_row.get("prompts"))
    today_sessions = safe_int(today_row.get("sessions"))
    today_total_tokens = safe_int(today_usage.get("totalTokens"))

    recent_dates = recent_seven_dates(through_date)
    recent_days = []
    for d_str in recent_dates:
        d_row = days_by_date.get(d_str) or {}
        d_tokens = safe_int(extract_usage_obj(d_row).get("totalTokens"))
        recent_days.append({"date": d_str, "messageCount": d_tokens})

    active_dates = sorted(
        d_str
        for d_str, d_row in days_by_date.items()
        if safe_int(d_row.get("requests")) > 0
        or safe_int(d_row.get("prompts")) > 0
        or safe_int(extract_usage_obj(d_row).get("totalTokens")) > 0
    )

    today_tokens_by_model: dict[str, int] = {}
    model_usage: dict[str, dict[str, int]] = {}
    raw_models = payload.get("models") if isinstance(payload.get("models"), list) else []
    for m_row in raw_models:
        if not isinstance(m_row, dict):
            continue
        provider = str(m_row.get("provider") or "").strip()
        model = str(m_row.get("model") or "").strip()
        bucket_name = f"{provider}/{model}" if provider and model else (model or provider or AGENT_ID)

        t_today = safe_int(m_row.get("todayTokens"))
        if t_today > 0:
            today_tokens_by_model[bucket_name] = today_tokens_by_model.get(bucket_name, 0) + t_today

        m_u = extract_usage_obj(m_row)
        total_tok = safe_int(m_u.get("totalTokens"))
        in_tok = safe_int(m_u.get("inputTokens"))
        out_tok = safe_int(m_u.get("outputTokens"))
        in_details = m_u.get("inputTokenDetails") if isinstance(m_u.get("inputTokenDetails"), dict) else {}
        if in_details and any(k in in_details for k in ("noCacheTokens", "cacheReadTokens", "cacheWriteTokens")):
            uncached_in = safe_int(in_details.get("noCacheTokens"))
            cache_read = safe_int(in_details.get("cacheReadTokens"))
            cache_write = safe_int(in_details.get("cacheWriteTokens"))
        else:
            uncached_in = in_tok
            cache_read = 0
            cache_write = 0

        if total_tok > 0 or (uncached_in + out_tok + cache_read + cache_write) > 0:
            bucket = model_usage.setdefault(
                bucket_name,
                {
                    "inputTokens": 0,
                    "outputTokens": 0,
                    "cacheReadInputTokens": 0,
                    "cacheCreationInputTokens": 0,
                },
            )
            bucket["inputTokens"] += uncached_in
            bucket["outputTokens"] += out_tok
            bucket["cacheReadInputTokens"] += cache_read
            bucket["cacheCreationInputTokens"] += cache_write

    record = empty_omarchy_record(anchor=through_date, updated_at=measured_at)
    record.update(
        {
            "ready": True,
            "hasLocalStats": True,
            "hasPromptStats": True,
            "todayPrompts": today_prompts,
            "todaySessions": today_sessions,
            "todayTotalTokens": today_total_tokens,
            "todayTokensByModel": today_tokens_by_model,
            "recentDays": recent_days,
            "totalPrompts": total_prompts,
            "totalSessions": total_sessions,
            "activeDays": max(active_days, len(active_dates)),
            "activeDates": active_dates,
            "modelUsage": model_usage,
        }
    )

    if include_spend:
        spend_dates = [
            (through_date - timedelta(days=offset)).strftime("%Y-%m-%d")
            for offset in range(SPEND_DAYS - 1, -1, -1)
        ]
        day_costs: list[float] = []
        for d_str in spend_dates:
            d_row = days_by_date.get(d_str) or {}
            raw_cost = d_row.get("costUsd") if d_row.get("costUsd") is not None else d_row.get("knownCostUsd")
            day_costs.append(round(safe_usd(raw_cost), 4))
        if any(c > 0 for c in day_costs):
            record["spend"] = {
                "amount": round(sum(day_costs), 4),
                "cap": 0.0,
                "currency": "USD",
                "days": day_costs,
                "estimated": True,
                "through": through_raw,
            }

    return record


def db_fingerprint(plurnk_data_dir: Path) -> list[list[int | str]]:
    sig: list[list[int | str]] = []
    for name in ("plurnk.db", "plurnk.db-wal"):
        candidate = plurnk_data_dir / name
        try:
            st = os.lstat(candidate)
            sig.append([name, st.st_mtime_ns, st.st_size])
        except OSError:
            sig.append([name, -1, -1])
    return sig


@contextlib.contextmanager
def exclusive_lock(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd: int | None = None
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
        fd = os.open(lock_path, flags, 0o600)
        info = os.fstat(fd)
        if stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid():
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            os.close(fd)
            fd = None
    except OSError:
        if fd is not None:
            os.close(fd)
            fd = None
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)


def write_json_0644(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, separators=(",", ":"), allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        tmp_path.chmod(0o644)
        tmp_path.replace(path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def query_plurnk_service_usage(plurnk_data_dir: Path) -> dict[str, Any] | None:
    db_file = plurnk_data_dir / "plurnk.db"
    if not db_file.is_file():
        return None
    env = augmented_env()
    svc_bin = shutil.which("plurnk-service", path=env.get("PATH"))
    if not svc_bin:
        return None
    proc = subprocess.run(
        [svc_bin, "usage", f"--days={SPEND_DAYS}", "--json"],
        env=env,
        capture_output=True,
        text=True,
        timeout=15.0,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(proc.stderr.strip() or f"plurnk-service usage exited {proc.returncode}")
    parsed = json.loads(proc.stdout)
    if not isinstance(parsed, dict):
        raise RuntimeError("plurnk-service usage returned non-object JSON")
    return parsed


def collect_and_sync_usage(
    usage_dir: Path,
    cache_dir: Path,
    plurnk_data_dir: Path,
    from_file: Path | None = None,
    force: bool = False,
    limits_only: bool = False,
    include_spend: bool = True,
    write_state_file: bool = True,
) -> dict[str, Any]:
    max_age = 0.0 if force else (LIMITS_ONLY_REUSE_SECONDS if limits_only else SCAN_REUSE_SECONDS)
    cache_path = cache_dir / "plurnk-scan.json"
    lock_path = cache_dir / "plurnk-scan.lock"
    today_str = datetime.now().strftime("%Y-%m-%d")

    record: dict[str, Any] | None = None
    with exclusive_lock(lock_path):
        fp = db_fingerprint(plurnk_data_dir) if from_file is None else [["file", str(from_file)]]
        if max_age > 0 and from_file is None and cache_path.is_file():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                age = time.time() - (float(cached.get("fetchedAtMs") or 0) / 1000.0)
                if (
                    isinstance(cached, dict)
                    and cached.get("scanDate") == today_str
                    and cached.get("dbFingerprint") == fp
                    and cached.get("includeSpend") is include_spend
                    and 0 <= age < max_age
                    and isinstance(cached.get("record"), dict)
                ):
                    record = dict(cached["record"])
                    record["updatedAt"] = datetime.now(timezone.utc).isoformat()
            except (OSError, ValueError, TypeError):
                record = None

        if record is None:
            if from_file is not None:
                raw_payload = json.loads(from_file.read_text(encoding="utf-8"))
                if not isinstance(raw_payload, dict):
                    raise ValueError("--from-file must contain a ServiceUsageStatus JSON object")
                record = convert_service_usage_to_omarchy_record(raw_payload, include_spend=include_spend)
            else:
                try:
                    raw_payload = query_plurnk_service_usage(plurnk_data_dir)
                except Exception as exc:  # noqa: BLE001
                    print(f"omarchy-agent-usage-plurnk: {exc}", file=sys.stderr)
                    record = empty_omarchy_record(
                        status_text="Plurnk unavailable",
                        help_text="Run `plurnk-service usage --json` to inspect the local Plurnk journal.",
                    )
                else:
                    if raw_payload is None:
                        record = empty_omarchy_record()
                    else:
                        record = convert_service_usage_to_omarchy_record(
                            raw_payload, include_spend=include_spend
                        )
                        try:
                            write_json_0644(
                                cache_path,
                                {
                                    "version": 1,
                                    "scanDate": today_str,
                                    "fetchedAtMs": int(time.time() * 1000),
                                    "dbFingerprint": fp,
                                    "includeSpend": include_spend,
                                    "record": record,
                                },
                            )
                        except OSError:
                            pass

    if write_state_file:
        write_json_0644(usage_dir / f"{AGENT_ID}.json", record)
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="plurnk-omarchy usage sync",
        description="Project Plurnk usage & spend into Omarchy's ~/.local/state/omarchy/agents/usage/plurnk.json",
    )
    parser.add_argument("--force", action="store_true", help="Bypass scan reuse cache")
    parser.add_argument("--limits-only", action="store_true", help="Reuse local scan up to 15 minutes")
    parser.add_argument("--no-spend", action="store_true", help="Omit 30-day USD spend section")
    parser.add_argument("--stdout", action="store_true", help="Print collector JSON record without writing usage dir")
    parser.add_argument("--json", action="store_true", help="Print written record JSON to stdout")
    parser.add_argument("--from-file", default=None, help="Convert an explicit ServiceUsageStatus JSON file")
    parser.add_argument("--usage-dir", default=None, help="Override Omarchy usage output directory")
    parser.add_argument("--cache-dir", default=None, help="Override scan cache directory")
    parser.add_argument("--plurnk-data-dir", default=None, help="Override Plurnk XDG data directory")
    args = parser.parse_args(argv)

    usage_dir = Path(args.usage_dir) if args.usage_dir else default_usage_dir()
    cache_dir = Path(args.cache_dir) if args.cache_dir else default_cache_dir()
    plurnk_data_dir = Path(args.plurnk_data_dir) if args.plurnk_data_dir else default_plurnk_data_dir()

    record = collect_and_sync_usage(
        usage_dir=usage_dir,
        cache_dir=cache_dir,
        plurnk_data_dir=plurnk_data_dir,
        from_file=Path(args.from_file) if args.from_file else None,
        force=args.force,
        limits_only=args.limits_only,
        include_spend=not args.no_spend,
        write_state_file=not args.stdout,
    )
    if args.stdout or args.json:
        print(json.dumps(record, separators=(",", ":"), allow_nan=False))
    else:
        out_path = usage_dir / f"{AGENT_ID}.json"
        print(
            f"wrote {out_path} (ready={str(record['ready']).lower()}, "
            f"todayTokens={record['todayTotalTokens']}, totalPrompts={record['totalPrompts']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
