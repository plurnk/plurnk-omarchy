#!/usr/bin/python3
# {§boundary} {§local-models}
"""Synchronize Omarchy local and paired tailnet text models into Plurnk XDG conf.d.

Discovers local Podman/Quadlet recipes from `$XDG_STATE_HOME/omarchy/agent-local/status.json`
(and `$XDG_STATE_HOME/omarchy/agent-local/models/<rid>.json`) plus paired Tailscale peers from
`$XDG_CONFIG_HOME/omarchy/agent-local/remotes/*.json` and `$XDG_STATE_HOME/omarchy/agent-local/network.json`.

Writes `$XDG_CONFIG_HOME/plurnk/conf.d/50-omarchy-models.conf` (`0600`) referencing credential
paths via `PLURNK_PROVIDERS_PROVIDER_<ID>_API_KEY_FILE` without ever reading, copying, or logging
secret key bytes, and triggers `plurnk-service reload` (`SIGHUP`) only when the drop-in changed
and `$XDG_DATA_HOME/plurnk/plurnk.db.lock` holds a live daemon PID.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any

MANAGED_HEADER = "# Managed by plurnk-omarchy — do not edit by hand unless removing this header."
API_KEY_FILE_MAX_BYTES = 65_536
SHARE_ROOT = "/local-ai"

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,95}$")
HOST_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
DNS_RE = re.compile(
    r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)

MODEL_EFFORT_VALUES = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
FALLBACK_EFFORT_ORDER = ("high", "xhigh", "max", "medium", "low")

KNOWN_RECIPE_REASONING_EFFORTS: tuple[tuple[str, list[str]], ...] = (
    ("qwen4-35b-a3b", ["low", "high", "xhigh"]),
)


def default_omarchy_state_dir() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME") or os.path.join(Path.home(), ".local", "state")
    return Path(state_home) / "omarchy" / "agent-local"


def default_omarchy_config_dir() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(config_home) / "omarchy" / "agent-local"


def default_plurnk_config_dir() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(config_home) / "plurnk"


def default_plurnk_data_dir() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(Path.home(), ".local", "share")
    return Path(data_home) / "plurnk"


def provider_env_prefix(provider: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", provider).upper()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return slug or "model"


def unique_alias(desired: str, used: set[str]) -> str:
    candidate = desired
    idx = 2
    while candidate in used:
        candidate = f"{desired}_{idx}"
        idx += 1
    used.add(candidate)
    return candidate


def is_safe_env_value(value: str) -> bool:
    return bool(value) and not any(ord(ch) < 32 or ord(ch) == 127 or ch in {'"', "'", "$", "`"} for ch in value)


def is_valid_http_url(url: str) -> bool:
    if not is_safe_env_value(url) or any(ch.isspace() for ch in url):
        return False
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def inspect_key_file(path: Path) -> tuple[bool, bool, str]:
    """Return `(exists, valid, reason)` using `lstat`/`access` without reading secret contents."""
    path_str = str(path)
    if any(ch in path_str for ch in ("\n", "\r", "\0")):
        return True, False, "Key path contains control characters"
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False, False, "Key file not present"
    except OSError as exc:
        return True, False, f"Key file stat failed ({exc.strerror or 'EIO'})"

    if stat.S_ISLNK(st.st_mode):
        return True, False, "Key file must be a regular file, not a symlink"
    if not stat.S_ISREG(st.st_mode):
        return True, False, "Key path is not a regular file"
    if st.st_size <= 0:
        return True, False, "Key file is empty"
    if st.st_size > API_KEY_FILE_MAX_BYTES:
        return True, False, f"Key file exceeds {API_KEY_FILE_MAX_BYTES} bytes"
    if not os.access(path, os.R_OK):
        return True, False, "Key file is not readable"
    return True, True, ""


def read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_status_record(state_dir: Path, allow_cli_fallback: bool) -> dict[str, Any]:
    status_path = state_dir / "status.json"
    record = read_json_dict(status_path)
    if record is not None:
        return record
    if allow_cli_fallback:
        cli = shutil.which("omarchy-models")
        if cli:
            try:
                proc = subprocess.run(
                    [cli, "status", "--json"],
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    parsed = json.loads(proc.stdout)
                    if isinstance(parsed, dict):
                        return parsed
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
    return {"models": {}, "last": None, "best": None}


def resolve_reasoning_efforts(rid: str, row: dict[str, Any], state_dir: Path) -> list[str]:
    raw_efforts: Any = row.get("reasoning_efforts")
    if not isinstance(raw_efforts, list):
        manifest = read_json_dict(state_dir / "models" / f"{rid}.json")
        if isinstance(manifest, dict) and isinstance(manifest.get("recipe"), dict):
            raw_efforts = manifest["recipe"].get("reasoning_efforts")
    if not isinstance(raw_efforts, list):
        for prefix, defaults in KNOWN_RECIPE_REASONING_EFFORTS:
            if rid.startswith(prefix):
                raw_efforts = defaults
                break
    if not isinstance(raw_efforts, list):
        return []
    seen: list[str] = []
    for item in raw_efforts:
        if isinstance(item, str) and item in MODEL_EFFORT_VALUES and item not in seen:
            seen.append(item)
    return seen


def classify_runtime_state(
    unit: str,
    rid: str,
    error_text: str = "",
    offline_reason: str = "",
    host: str | None = None,
) -> tuple[str, str]:
    if offline_reason:
        return "offline", f"Peer {host or 'host'} unreachable: {offline_reason}"
    if unit == "active":
        return "running", ""
    if unit == "activating":
        return "loading", "Model container is warming up"
    if unit in {"inactive", "deactivating", ""}:
        if host:
            return "stopped", f"Paused on paired host {host}; start via Omarchy Models on {host}"
        return (
            "stopped",
            f"Paused in Omarchy Models (RAM/VRAM freed); start via 'omarchy models start {rid}'",
        )
    if unit == "failed":
        return "failed", error_text or "Model container failed to start"
    if unit in {"installing", "removing"}:
        return unit, f"Model is currently {unit}"
    return "unknown", ""


def runtime_tuning_profile(runtime: str, ctx: int, reasoning_efforts: list[str]) -> dict[str, str]:
    rt = (runtime or "").lower()
    knobs: dict[str, str] = {}
    if rt.startswith("llamacpp"):
        knobs["LLAMA_SERVER"] = "1"
        knobs["MAX_CONCURRENCY"] = "1"
        knobs["OUTPUT_BUDGET"] = "25%"
        knobs["OUTPUT_FLOOR"] = "8%"
    elif rt.endswith("-pair"):
        knobs["MAX_CONCURRENCY"] = "4"
        knobs["OUTPUT_BUDGET"] = "25%"
        knobs["OUTPUT_FLOOR"] = "8%"
    else:
        knobs["MAX_CONCURRENCY"] = "1"
        knobs["OUTPUT_BUDGET"] = "25%"
        knobs["OUTPUT_FLOOR"] = "8%"

    if ctx > 0:
        knobs["CONTEXT_WINDOW"] = str(ctx)

    if reasoning_efforts:
        knobs["REASONING_EFFORTS"] = ",".join(reasoning_efforts)
        if "high" not in reasoning_efforts:
            for candidate in FALLBACK_EFFORT_ORDER:
                if candidate in reasoning_efforts:
                    knobs["EFFORT_FALLBACK"] = candidate
                    break
    return knobs


def is_remote_model_connected(remote: dict[str, Any], rid: str) -> bool:
    if isinstance(remote.get("models"), list):
        return rid in remote["models"]
    disconnected = remote.get("disconnected")
    if isinstance(disconnected, list):
        return rid not in disconnected
    return True


def discover_omarchy_models(
    state_dir: Path,
    config_dir: Path,
    allow_cli_fallback: bool = True,
) -> dict[str, Any]:
    status_rec = load_status_record(state_dir, allow_cli_fallback=allow_cli_fallback)
    raw_local_models = status_rec.get("models") if isinstance(status_rec.get("models"), dict) else {}
    last_rid = status_rec.get("last") if isinstance(status_rec.get("last"), str) else ""
    best_rid = status_rec.get("best") if isinstance(status_rec.get("best"), str) else ""

    local_key_path = (config_dir / "key").absolute()
    key_exists, key_valid, key_reason = inspect_key_file(local_key_path)
    # Local containers require agent-local/key when present; if absent (e.g. keyless local fixture),
    # omit API_KEY_FILE while keeping routes valid, but block malformed/empty/symlink key files.
    local_cred_ready = key_valid or not key_exists

    used_aliases: set[str] = {"local", "omarchy"}
    local_entries: list[dict[str, Any]] = []

    for rid in sorted(raw_local_models.keys()):
        row = raw_local_models.get(rid)
        if not isinstance(row, dict) or not ID_RE.match(str(rid)):
            continue
        kind = str(row.get("kind") or "text")
        if kind != "text":
            continue
        port = row.get("port") if isinstance(row.get("port"), int) and not isinstance(row.get("port"), bool) else 11435
        endpoint = str(row.get("endpoint") or f"http://127.0.0.1:{port}/v1")
        if not is_valid_http_url(endpoint):
            continue
        unit = str(row.get("unit") or "inactive")
        runtime = str(row.get("runtime") or "")
        raw_ctx = row.get("ctx")
        ctx = int(raw_ctx) if isinstance(raw_ctx, (int, float)) and not isinstance(raw_ctx, bool) and raw_ctx > 0 else 0
        efforts = resolve_reasoning_efforts(rid, row, state_dir)
        state, diagnostic = classify_runtime_state(
            unit=unit,
            rid=rid,
            error_text=str(row.get("error") or row.get("result") or ""),
        )
        if not local_cred_ready:
            diagnostic = f"Local credential file invalid: {key_reason}"

        alias = unique_alias(f"local_{slugify(rid)}", used_aliases)
        configured = unit not in {"installing", "removing"} and local_cred_ready
        tuning = runtime_tuning_profile(runtime, ctx, efforts)

        local_entries.append(
            {
                "scope": "local",
                "host": None,
                "provider": "omarchy-local",
                "recipe": rid,
                "name": str(row.get("name") or rid),
                "vendor": str(row.get("vendor") or ""),
                "runtime": runtime,
                "selector": f"omarchy-local/{rid}",
                "alias": alias,
                "endpoint": endpoint,
                "contextWindow": ctx or None,
                "reasoningEfforts": efforts,
                "unit": unit,
                "state": state,
                "configured": configured,
                "credentialReady": local_cred_ready,
                "hasKeyFile": key_valid,
                "diagnostic": diagnostic,
                "tuning": tuning,
            }
        )

    # Paired tailnet remotes
    network_rec = read_json_dict(state_dir / "network.json") or {}
    raw_net_models = network_rec.get("models") if isinstance(network_rec.get("models"), dict) else {}
    remotes_dir = config_dir / "remotes"
    remote_hosts: list[dict[str, Any]] = []
    remote_entries: list[dict[str, Any]] = []

    if remotes_dir.is_dir():
        for entry_name in sorted(os.listdir(remotes_dir)):
            if not entry_name.endswith(".json"):
                continue
            host = entry_name[:-5]
            if not HOST_RE.match(host):
                continue
            remote = read_json_dict(remotes_dir / entry_name)
            if not isinstance(remote, dict) or remote.get("host") != host:
                continue
            dns = str(remote.get("dns") or "")
            if not DNS_RE.match(dns):
                continue
            keyless = remote.get("keyless") is True
            rkey_path = (remotes_dir / f"{host}.key").absolute()
            _, rkey_valid, rkey_reason = inspect_key_file(rkey_path)
            cred_ready = keyless or rkey_valid

            host_slug = slugify(host)
            host_conv_alias = unique_alias(f"peer_{host_slug}", used_aliases)
            provider_id = f"omarchy-peer-{host}"

            seen_rids: set[str] = set()
            host_models_raw: list[tuple[str, dict[str, Any]]] = []
            for _, m_row in sorted(raw_net_models.items()):
                if not isinstance(m_row, dict) or m_row.get("host") != host:
                    continue
                rid = str(m_row.get("recipe") or "")
                if not ID_RE.match(rid):
                    continue
                if str(m_row.get("kind") or "text") != "text":
                    continue
                if not is_remote_model_connected(remote, rid):
                    continue
                seen_rids.add(rid)
                host_models_raw.append((rid, m_row))

            if isinstance(remote.get("models"), list):
                for rid_candidate in remote["models"]:
                    rid = str(rid_candidate or "")
                    if ID_RE.match(rid) and rid not in seen_rids:
                        seen_rids.add(rid)
                        host_models_raw.append(
                            (
                                rid,
                                {
                                    "recipe": rid,
                                    "name": rid,
                                    "kind": "text",
                                    "unit": "unknown",
                                    "endpoint": f"https://{dns}{SHARE_ROOT}/{rid}/v1",
                                },
                            )
                        )

            host_configured_entries: list[dict[str, Any]] = []
            for rid, m_row in host_models_raw:
                endpoint = str(m_row.get("endpoint") or f"https://{dns}{SHARE_ROOT}/{rid}/v1")
                if not is_valid_http_url(endpoint):
                    continue
                unit = str(m_row.get("unit") or "inactive")
                runtime = str(m_row.get("runtime") or "")
                raw_ctx = m_row.get("ctx")
                ctx = (
                    int(raw_ctx)
                    if isinstance(raw_ctx, (int, float)) and not isinstance(raw_ctx, bool) and raw_ctx > 0
                    else 0
                )
                efforts = resolve_reasoning_efforts(rid, m_row, state_dir)
                offline_reason = str(m_row.get("offline") or "")
                state, diagnostic = classify_runtime_state(
                    unit=unit,
                    rid=rid,
                    error_text=str(m_row.get("error") or ""),
                    offline_reason=offline_reason,
                    host=host,
                )
                if not cred_ready:
                    diagnostic = f"Paired host {host} key invalid or missing: {rkey_reason}"

                leaf_alias = unique_alias(f"peer_{host_slug}_{slugify(rid)}", used_aliases)
                configured = unit not in {"installing", "removing"} and cred_ready
                tuning = runtime_tuning_profile(runtime, ctx, efforts)

                rec = {
                    "scope": "tailnet",
                    "host": host,
                    "dns": dns,
                    "provider": provider_id,
                    "recipe": rid,
                    "name": str(m_row.get("name") or rid),
                    "vendor": str(m_row.get("vendor") or ""),
                    "runtime": runtime,
                    "selector": f"{provider_id}/{rid}",
                    "alias": leaf_alias,
                    "endpoint": endpoint,
                    "contextWindow": ctx or None,
                    "reasoningEfforts": efforts,
                    "unit": unit,
                    "state": state,
                    "configured": configured,
                    "credentialReady": cred_ready,
                    "hasKeyFile": rkey_valid,
                    "keyless": keyless,
                    "diagnostic": diagnostic,
                    "tuning": tuning,
                }
                remote_entries.append(rec)
                if configured:
                    host_configured_entries.append(rec)

            if host_models_raw:
                primary_peer = next(
                    (
                        e
                        for e in host_configured_entries
                        if e["state"] in {"running", "loading"}
                    ),
                    host_configured_entries[0] if host_configured_entries else None,
                )
                remote_hosts.append(
                    {
                        "host": host,
                        "dns": dns,
                        "provider": provider_id,
                        "convenienceAlias": host_conv_alias if primary_peer else None,
                        "primaryAlias": primary_peer["alias"] if primary_peer else None,
                        "primaryEndpoint": primary_peer["endpoint"] if primary_peer else None,
                        "keyless": keyless,
                        "credentialReady": cred_ready,
                        "keyFile": None if keyless or not rkey_valid else str(rkey_path),
                    }
                )

    configured_local = [e for e in local_entries if e["configured"]]
    primary_local: dict[str, Any] | None = None
    if configured_local:
        by_rid = {e["recipe"]: e for e in configured_local}
        if last_rid in by_rid and by_rid[last_rid]["state"] in {"running", "loading"}:
            primary_local = by_rid[last_rid]
        else:
            primary_local = next(
                (e for e in configured_local if e["state"] in {"running", "loading"}),
                by_rid.get(last_rid) or by_rid.get(best_rid) or configured_local[0],
            )

    configured_remotes = [e for e in remote_entries if e["configured"]]
    primary_omarchy: dict[str, Any] | None = None
    if primary_local and primary_local["state"] in {"running", "loading"}:
        primary_omarchy = primary_local
    else:
        active_remote = next((e for e in configured_remotes if e["state"] in {"running", "loading"}), None)
        primary_omarchy = active_remote or primary_local or (configured_remotes[0] if configured_remotes else None)

    return {
        "localKeyFile": str(local_key_path) if key_valid else None,
        "localKeyExists": key_exists,
        "localCredentialReady": local_cred_ready,
        "localCredentialReason": key_reason,
        "last": last_rid or None,
        "best": best_rid or None,
        "primaryLocalAlias": primary_local["alias"] if primary_local else None,
        "primaryLocalSelector": primary_local["selector"] if primary_local else None,
        "primaryLocalEndpoint": primary_local["endpoint"] if primary_local else None,
        "primaryOmarchyAlias": primary_omarchy["alias"] if primary_omarchy else None,
        "primaryOmarchySelector": primary_omarchy["selector"] if primary_omarchy else None,
        "localModels": local_entries,
        "remoteHosts": remote_hosts,
        "remoteModels": remote_entries,
    }


def render_models_conf(discovery: dict[str, Any]) -> str:
    configured_local = [m for m in discovery["localModels"] if m["configured"]]
    configured_hosts = [h for h in discovery["remoteHosts"] if h["primaryAlias"] and h["credentialReady"]]
    if not configured_local and not configured_hosts:
        return ""

    lines = [
        MANAGED_HEADER,
        "# Synchronized from Omarchy local & paired tailnet models (conf.d/50-omarchy-models.conf).",
    ]

    if configured_local:
        lines.append("")
        lines.append("# --- Local Omarchy Podman/Quadlet provider (omarchy-local) ---")
        lines.append("PLURNK_PROVIDERS_PROVIDER_OMARCHY_LOCAL_ADAPTER=openai-compatible")
        lines.append(f"PLURNK_PROVIDERS_PROVIDER_OMARCHY_LOCAL_BASE_URL={discovery['primaryLocalEndpoint']}")
        if discovery["localKeyFile"]:
            lines.append(f"PLURNK_PROVIDERS_PROVIDER_OMARCHY_LOCAL_API_KEY_FILE={discovery['localKeyFile']}")

        for model in configured_local:
            alias = model["alias"]
            lines.append(f"PLURNK_MODEL_{alias}={model['selector']}")
            lines.append(f"PLURNK_BASEURL_{alias}={model['endpoint']}")
            for knob, val in model["tuning"].items():
                lines.append(f"PLURNK_PROVIDERS_{knob}_{alias}={val}")

        if discovery["primaryLocalAlias"]:
            lines.append(f"PLURNK_MODEL_local={discovery['primaryLocalAlias']}")

    for host_info in configured_hosts:
        host = host_info["host"]
        prefix = provider_env_prefix(host_info["provider"])
        lines.append("")
        lines.append(f"# --- Paired Tailnet Omarchy peer ({host} -> {host_info['dns']}) ---")
        lines.append(f"PLURNK_PROVIDERS_PROVIDER_{prefix}_ADAPTER=openai-compatible")
        lines.append(f"PLURNK_PROVIDERS_PROVIDER_{prefix}_BASE_URL={host_info['primaryEndpoint']}")
        if host_info["keyFile"]:
            lines.append(f"PLURNK_PROVIDERS_PROVIDER_{prefix}_API_KEY_FILE={host_info['keyFile']}")

        host_models = [
            m for m in discovery["remoteModels"] if m["host"] == host and m["configured"]
        ]
        for model in host_models:
            alias = model["alias"]
            lines.append(f"PLURNK_MODEL_{alias}={model['selector']}")
            lines.append(f"PLURNK_BASEURL_{alias}={model['endpoint']}")
            for knob, val in model["tuning"].items():
                lines.append(f"PLURNK_PROVIDERS_{knob}_{alias}={val}")

        if host_info["convenienceAlias"] and host_info["primaryAlias"]:
            lines.append(f"PLURNK_MODEL_{host_info['convenienceAlias']}={host_info['primaryAlias']}")

    if discovery["primaryOmarchyAlias"]:
        lines.append("")
        lines.append(f"PLURNK_MODEL_omarchy={discovery['primaryOmarchyAlias']}")

    return "\n".join(lines) + "\n"


def is_managed_file(path: Path) -> bool:
    if not path.exists() and not path.is_symlink():
        return True
    if path.is_symlink() or not path.is_file():
        return False
    try:
        head_lines = path.read_text(encoding="utf-8").splitlines()[:3]
    except OSError:
        return False
    return any("Managed by plurnk-omarchy" in line for line in head_lines)


def write_atomic_0600(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def is_daemon_live(plurnk_data_dir: Path) -> bool:
    lock_path = plurnk_data_dir / "plurnk.db.lock"
    raw = read_json_dict(lock_path)
    if not isinstance(raw, dict):
        return False
    pid = raw.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def trigger_hibernation_safe_reload(plurnk_data_dir: Path) -> bool:
    if not is_daemon_live(plurnk_data_dir):
        return False
    svc_bin = shutil.which("plurnk-service")
    if not svc_bin:
        return False
    proc = subprocess.run(
        [svc_bin, "reload"],
        capture_output=True,
        text=True,
        timeout=10.0,
        check=False,
    )
    return proc.returncode == 0


def sync_models(
    state_dir: Path,
    config_dir: Path,
    plurnk_config_dir: Path,
    plurnk_data_dir: Path,
    allow_cli_fallback: bool = True,
    reload_daemon: bool = True,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    discovery = discover_omarchy_models(
        state_dir=state_dir,
        config_dir=config_dir,
        allow_cli_fallback=allow_cli_fallback,
    )
    rendered = render_models_conf(discovery)
    target = plurnk_config_dir / "conf.d" / "50-omarchy-models.conf"

    changed = False
    reloaded = False
    skipped_unmanaged = False
    action = "unchanged"

    if (target.exists() or target.is_symlink()) and not force and not is_managed_file(target):
        skipped_unmanaged = True
        action = "skipped_unmanaged"
    elif not rendered:
        if target.exists() or target.is_symlink():
            changed = True
            action = "removed"
            if not dry_run:
                target.unlink()
    else:
        existing = ""
        if target.is_file() and not target.is_symlink():
            try:
                existing = target.read_text(encoding="utf-8")
            except OSError:
                existing = ""
        if existing != rendered or not target.exists():
            changed = True
            action = "written"
            if not dry_run:
                write_atomic_0600(target, rendered)

    if changed and reload_daemon and not dry_run:
        reloaded = trigger_hibernation_safe_reload(plurnk_data_dir)

    return {
        "ok": not skipped_unmanaged,
        "action": action,
        "changed": changed,
        "reloaded": reloaded,
        "confFile": str(target),
        "primaryLocalAlias": discovery["primaryLocalAlias"],
        "primaryLocalSelector": discovery["primaryLocalSelector"],
        "primaryOmarchyAlias": discovery["primaryOmarchyAlias"],
        "primaryOmarchySelector": discovery["primaryOmarchySelector"],
        "localCount": sum(1 for m in discovery["localModels"] if m["configured"]),
        "remoteCount": sum(1 for m in discovery["remoteModels"] if m["configured"]),
        "rendered": rendered if dry_run else None,
        "discovery": discovery,
    }


def format_human_status(discovery: dict[str, Any], conf_path: Path) -> str:
    lines: list[str] = []
    lines.append(f"conf.d drop-in:    {conf_path} ({'present' if conf_path.is_file() else 'not written'})")
    lines.append(
        f"primary selector:  {discovery['primaryOmarchySelector'] or 'none'}"
        + (f" (alias: omarchy, {discovery['primaryLocalAlias'] and 'local'})" if discovery["primaryLocalAlias"] else "")
    )
    if discovery["localModels"]:
        lines.append("")
        lines.append("Local models (omarchy-local):")
        for m in discovery["localModels"]:
            ctx_txt = f"{m['contextWindow']} ctx" if m["contextWindow"] else "probe ctx"
            lines.append(
                f"  - {m['selector']} [alias: {m['alias']}] · {m['state']} · {m['runtime'] or 'compatible'} · {ctx_txt} · {m['endpoint']}"
            )
            if m["diagnostic"]:
                lines.append(f"      note: {m['diagnostic']}")
    else:
        lines.append("")
        lines.append("Local models:      none configured (run: omarchy models use best text)")

    if discovery["remoteModels"]:
        lines.append("")
        lines.append("Paired tailnet models:")
        for m in discovery["remoteModels"]:
            ctx_txt = f"{m['contextWindow']} ctx" if m["contextWindow"] else "probe ctx"
            lines.append(
                f"  - {m['selector']} [alias: {m['alias']}] · {m['state']} · {ctx_txt} · {m['endpoint']}"
            )
            if m["diagnostic"]:
                lines.append(f"      note: {m['diagnostic']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--state-dir", default=None, help="Override Omarchy agent-local state directory")
    common.add_argument("--config-dir", default=None, help="Override Omarchy agent-local config directory")
    common.add_argument("--plurnk-config-dir", default=None, help="Override Plurnk XDG config directory")
    common.add_argument("--plurnk-data-dir", default=None, help="Override Plurnk XDG data directory")
    common.add_argument("--json", action="store_true", help="Emit structured JSON output")

    parser = argparse.ArgumentParser(
        prog="plurnk-omarchy models",
        description="Synchronize and inspect Omarchy local and paired tailnet models for Plurnk",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    sync_p = sub.add_parser("sync", parents=[common], help="Write conf.d/50-omarchy-models.conf and reload if live")
    sync_p.add_argument("--no-reload", action="store_true", help="Do not signal plurnk-service reload")
    sync_p.add_argument("--dry-run", action="store_true", help="Preview rendered drop-in without touching disk")
    sync_p.add_argument("--force", action="store_true", help="Overwrite an existing unmanaged 50-omarchy-models.conf")

    sub.add_parser("status", parents=[common], help="Inspect discovered local and paired tailnet models")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if not raw_argv or (raw_argv[0].startswith("-") and raw_argv[0] not in {"-h", "--help"}):
        raw_argv = ["sync", *raw_argv]

    args = build_parser().parse_args(raw_argv)
    explicit_state = args.state_dir is not None
    state_dir = Path(args.state_dir) if explicit_state else default_omarchy_state_dir()
    config_dir = Path(args.config_dir) if args.config_dir is not None else default_omarchy_config_dir()
    plurnk_config_dir = (
        Path(args.plurnk_config_dir) if args.plurnk_config_dir is not None else default_plurnk_config_dir()
    )
    plurnk_data_dir = (
        Path(args.plurnk_data_dir) if args.plurnk_data_dir is not None else default_plurnk_data_dir()
    )

    if args.subcommand == "status":
        discovery = discover_omarchy_models(
            state_dir=state_dir,
            config_dir=config_dir,
            allow_cli_fallback=not explicit_state,
        )
        conf_path = plurnk_config_dir / "conf.d" / "50-omarchy-models.conf"
        payload = {
            "confFile": str(conf_path),
            "confPresent": conf_path.is_file(),
            **discovery,
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(format_human_status(discovery, conf_path))
        return 0

    res = sync_models(
        state_dir=state_dir,
        config_dir=config_dir,
        plurnk_config_dir=plurnk_config_dir,
        plurnk_data_dir=plurnk_data_dir,
        allow_cli_fallback=not explicit_state,
        reload_daemon=not args.no_reload,
        dry_run=args.dry_run,
        force=args.force,
    )
    if args.json:
        out = {k: v for k, v in res.items() if k != "discovery"}
        print(json.dumps(out, indent=2))
    elif args.dry_run:
        if res["rendered"]:
            sys.stdout.write(res["rendered"])
        else:
            print("# No Omarchy text models configured; 50-omarchy-models.conf would be absent.")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
