#!/usr/bin/python3
# {§boundary} {§watch-bridge} {§proposal-panel} {§headless-service} {§local-models} {§usage-telemetry}
"""Public Watch SSE and ACPv2 WebSocket bridge for the plurnk.omarchy Quickshell plugin.

Consumes exclusively public Plurnk contracts (`GET /notifications?passive=1` and
`ws(s)://<host>:<port>/acp`) plus read-only `$XDG_DATA_HOME/plurnk/plurnk.db.lock`
PID liveness checks so passive desktop observation never wakes a hibernated
`plurnk.socket` unit.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import random
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

RECONNECT_INITIAL_SEC = 1.5
RECONNECT_MAX_SEC = 30.0
RECONNECT_JITTER_SEC = 0.5
ACTIVE_LIFECYCLES = {"running", "parked", "queued"}


def is_loopback_host(hostname: str | None) -> bool:
    return (hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}


def default_lock_path() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(Path.home(), ".local", "share")
    return Path(data_home) / "plurnk" / "plurnk.db.lock"


def read_live_lock(lock_path: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    pid = raw.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    return raw


def format_proposal_target(prop: dict[str, Any]) -> str:
    subject = prop.get("subject")
    if isinstance(subject, dict):
        if subject.get("type") == "command" and isinstance(subject.get("command"), str):
            return subject["command"]
        diff = subject.get("diff")
        if isinstance(diff, dict) and isinstance(diff.get("path"), str) and diff["path"]:
            return diff["path"]
        locs = subject.get("locations")
        if isinstance(locs, list) and locs and isinstance(locs[0], dict) and isinstance(locs[0].get("path"), str):
            return locs[0]["path"]
        if isinstance(subject.get("title"), str) and subject["title"]:
            return subject["title"]
    target = prop.get("target")
    if isinstance(target, dict):
        scheme = target.get("scheme") or ""
        authority = target.get("authority") or ""
        pathname = target.get("pathname") or ""
        if scheme and authority:
            return f"{scheme}://{authority}{pathname}"
        if scheme:
            return f"{scheme}:{pathname}"
        if pathname:
            return str(pathname)
    return str(prop.get("op") or "proposal")


def extract_proposal_diff(prop: dict[str, Any]) -> str:
    subject = prop.get("subject")
    if isinstance(subject, dict):
        diff = subject.get("diff")
        if isinstance(diff, dict) and isinstance(diff.get("patch"), str) and diff["patch"]:
            return diff["patch"]
        if subject.get("type") == "command" and isinstance(subject.get("command"), str):
            cwd = subject.get("cwd") or ""
            prefix = f"# cwd: {cwd}\n" if cwd else ""
            return f"{prefix}$ {subject['command']}"
    body = prop.get("body")
    return body if isinstance(body, str) else ""


class WatchState:
    """In-memory reducer mirroring Plurnk's public Watch stream."""

    def __init__(self) -> None:
        self.daemon_state: str = "hibernated"
        self.last_error: str = ""
        self.workspaces: dict[int, dict[str, Any]] = {}
        self.sessions: dict[tuple[int, int], dict[str, Any]] = {}
        self.proposals: dict[tuple[int, str], dict[str, Any]] = {}
        self.interactions: dict[tuple[int, int], dict[str, Any]] = {}

    def reset_collections(self) -> None:
        self.workspaces.clear()
        self.sessions.clear()
        self.proposals.clear()
        self.interactions.clear()

    def mark_hibernated(self) -> None:
        self.daemon_state = "hibernated"
        self.last_error = ""
        self.proposals.clear()
        self.interactions.clear()
        for srec in self.sessions.values():
            if srec.get("lifecycle") in ACTIVE_LIFECYCLES:
                srec["lifecycle"] = "idle"

    def _workspace_name(self, workspace_id: int) -> str:
        ws = self.workspaces.get(workspace_id)
        return str(ws["name"]) if ws and ws.get("name") else str(workspace_id)

    def _normalize_proposal(self, workspace_id: int, raw: dict[str, Any]) -> dict[str, Any] | None:
        disposition = raw.get("disposition")
        if isinstance(disposition, dict) and disposition.get("decision") not in {None, "review"}:
            return None
        coordinate = str(raw.get("coordinate") or raw.get("logEntryId") or "")
        session_id = raw.get("sessionId")
        if not coordinate or not isinstance(session_id, int):
            return None
        session_rec = self.sessions.get((workspace_id, session_id))
        session_name = str(raw.get("session") or (session_rec or {}).get("name") or session_id)
        subject = raw.get("subject") if isinstance(raw.get("subject"), dict) else {}
        title = str(subject.get("title") or f"{raw.get('op', 'op')} {format_proposal_target(raw)}")
        return {
            "key": f"{workspace_id}:{coordinate}",
            "workspaceId": workspace_id,
            "workspaceName": self._workspace_name(workspace_id),
            "sessionId": session_id,
            "sessionName": session_name,
            "loopId": raw.get("loopId"),
            "turnId": raw.get("turnId"),
            "logEntryId": raw.get("logEntryId"),
            "coordinate": coordinate,
            "op": str(raw.get("op") or ""),
            "title": title,
            "target": format_proposal_target(raw),
            "diff": extract_proposal_diff(raw),
            "expiresAt": str(raw.get("expiresAt") or ""),
        }

    def _normalize_interaction(self, workspace_id: int, raw: dict[str, Any]) -> dict[str, Any] | None:
        interaction_id = raw.get("interactionId")
        session_id = raw.get("sessionId")
        if not isinstance(interaction_id, int) or not isinstance(session_id, int):
            return None
        session_rec = self.sessions.get((workspace_id, session_id))
        session_name = str((session_rec or {}).get("name") or session_id)
        req = raw.get("request") if isinstance(raw.get("request"), dict) else {}
        message = str(req.get("message") or req.get("title") or "Question awaiting input")
        return {
            "key": f"{workspace_id}:interaction:{interaction_id}",
            "interactionId": interaction_id,
            "workspaceId": workspace_id,
            "workspaceName": self._workspace_name(workspace_id),
            "sessionId": session_id,
            "sessionName": session_name,
            "message": message,
        }

    def apply_envelope(self, envelope: dict[str, Any]) -> str | None:
        event = str(envelope.get("type") or "")
        data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
        env_ws = envelope.get("workspaceid")
        ws_id = env_ws if isinstance(env_ws, int) else data.get("workspaceId")

        if event == "xyz.plurnk.notifications.resync":
            return "resync"

        if event == "xyz.plurnk.service.hibernating":
            self.mark_hibernated()
            return "hibernating"

        if event == "xyz.plurnk.notifications.snapshot":
            self.reset_collections()
            self.daemon_state = "running"
            self.last_error = ""
            for ws in data.get("workspaces") or []:
                if isinstance(ws, dict) and isinstance(ws.get("id"), int):
                    self.workspaces[ws["id"]] = {
                        "id": ws["id"],
                        "name": str(ws.get("name") or ws["id"]),
                        "projectRoot": ws.get("projectRoot"),
                    }
            session_ws_lookup: dict[int, int] = {}
            for s in data.get("sessions") or []:
                if isinstance(s, dict) and isinstance(s.get("id"), int) and isinstance(s.get("workspaceId"), int):
                    sw = s["workspaceId"]
                    sid = s["id"]
                    session_ws_lookup[sid] = sw
                    reply = s.get("reply") if isinstance(s.get("reply"), dict) else None
                    self.sessions[(sw, sid)] = {
                        "workspaceId": sw,
                        "workspaceName": self._workspace_name(sw),
                        "id": sid,
                        "name": str(s.get("name") or sid),
                        "kind": str(s.get("kind") or ("root" if s.get("parentSessionId") is None else "work")),
                        "parentSessionId": s.get("parentSessionId"),
                        "parentName": s.get("parentName"),
                        "lifecycle": str(s.get("lifecycle") or "idle"),
                        "title": str(s.get("title") or s.get("opening") or ""),
                        "replyExcerpt": str((reply or {}).get("excerpt") or ""),
                        "replyAt": (reply or {}).get("at") or 0,
                    }
            for prop in data.get("proposals") or []:
                if isinstance(prop, dict):
                    pw = prop.get("workspaceId")
                    if not isinstance(pw, int):
                        pw = session_ws_lookup.get(prop.get("sessionId"), 0)
                    norm = self._normalize_proposal(pw, prop)
                    if norm:
                        self.proposals[(pw, norm["coordinate"])] = norm
            for inter in data.get("interactions") or []:
                if isinstance(inter, dict):
                    iw = inter.get("workspaceId")
                    if not isinstance(iw, int):
                        iw = session_ws_lookup.get(inter.get("sessionId"), 0)
                    norm_i = self._normalize_interaction(iw, inter)
                    if norm_i:
                        self.interactions[(iw, norm_i["interactionId"])] = norm_i
            return None

        if event == "xyz.plurnk.workspace.created" and isinstance(data.get("id"), int):
            self.workspaces[data["id"]] = {
                "id": data["id"],
                "name": str(data.get("name") or data["id"]),
                "projectRoot": data.get("projectRoot"),
            }
        elif event == "xyz.plurnk.workspace.renamed" and isinstance(data.get("id"), int):
            wid = data["id"]
            if wid in self.workspaces:
                self.workspaces[wid]["name"] = str(data.get("name") or wid)
                for (sw, _), srec in self.sessions.items():
                    if sw == wid:
                        srec["workspaceName"] = self.workspaces[wid]["name"]
        elif event in {"xyz.plurnk.workspace.archived", "xyz.plurnk.workspace.deleted"}:
            wid = data.get("id") if isinstance(data.get("id"), int) else ws_id
            if isinstance(wid, int):
                self.workspaces.pop(wid, None)
                for key in [k for k in self.sessions if k[0] == wid]:
                    self.sessions.pop(key, None)
                for key in [k for k in self.proposals if k[0] == wid]:
                    self.proposals.pop(key, None)
                for key in [k for k in self.interactions if k[0] == wid]:
                    self.interactions.pop(key, None)
        elif event == "xyz.plurnk.session.created" and isinstance(ws_id, int) and isinstance(data.get("id"), int):
            sid = data["id"]
            self.sessions[(ws_id, sid)] = {
                "workspaceId": ws_id,
                "workspaceName": str(data.get("workspaceName") or self._workspace_name(ws_id)),
                "id": sid,
                "name": str(data.get("name") or sid),
                "kind": str(data.get("kind") or ("root" if data.get("parentSessionId") is None else "work")),
                "parentSessionId": data.get("parentSessionId"),
                "parentName": data.get("parentName"),
                "lifecycle": "idle",
                "title": str(data.get("title") or ""),
                "replyExcerpt": "",
                "replyAt": 0,
            }
        elif event in {"xyz.plurnk.session.archived", "xyz.plurnk.session.deleted"} and isinstance(ws_id, int):
            sid = data.get("id") if isinstance(data.get("id"), int) else envelope.get("sessionid")
            if isinstance(sid, int):
                self.sessions.pop((ws_id, sid), None)
                for key in [k for k, v in self.proposals.items() if k[0] == ws_id and v.get("sessionId") == sid]:
                    self.proposals.pop(key, None)
                for key in [k for k, v in self.interactions.items() if k[0] == ws_id and v.get("sessionId") == sid]:
                    self.interactions.pop(key, None)
        elif event == "xyz.plurnk.session.titled" and isinstance(ws_id, int):
            sid = data.get("id") if isinstance(data.get("id"), int) else envelope.get("sessionid")
            if isinstance(sid, int) and (ws_id, sid) in self.sessions:
                self.sessions[(ws_id, sid)]["title"] = str(data.get("title") or "")
        elif event == "xyz.plurnk.session.replied" and isinstance(ws_id, int):
            sid = data.get("sessionId") if isinstance(data.get("sessionId"), int) else envelope.get("sessionid")
            if isinstance(sid, int) and (ws_id, sid) in self.sessions:
                reply = data.get("reply") if isinstance(data.get("reply"), dict) else data
                self.sessions[(ws_id, sid)]["replyExcerpt"] = str(reply.get("excerpt") or "")
                self.sessions[(ws_id, sid)]["replyAt"] = reply.get("at") or int(time.time() * 1000)
        elif event == "xyz.plurnk.loop.started" and isinstance(ws_id, int):
            sid = data.get("sessionId") if isinstance(data.get("sessionId"), int) else envelope.get("sessionid")
            if isinstance(sid, int) and (ws_id, sid) in self.sessions:
                self.sessions[(ws_id, sid)]["lifecycle"] = "running"
        elif event == "xyz.plurnk.loop.parked" and isinstance(ws_id, int):
            sid = data.get("sessionId") if isinstance(data.get("sessionId"), int) else envelope.get("sessionid")
            if isinstance(sid, int) and (ws_id, sid) in self.sessions:
                self.sessions[(ws_id, sid)]["lifecycle"] = "parked"
        elif event == "xyz.plurnk.loop.terminated" and isinstance(ws_id, int):
            sid = data.get("sessionId") if isinstance(data.get("sessionId"), int) else envelope.get("sessionid")
            if isinstance(sid, int):
                if (ws_id, sid) in self.sessions:
                    self.sessions[(ws_id, sid)]["lifecycle"] = "idle"
                for key in [k for k, v in self.proposals.items() if k[0] == ws_id and v.get("sessionId") == sid]:
                    self.proposals.pop(key, None)
                for key in [k for k, v in self.interactions.items() if k[0] == ws_id and v.get("sessionId") == sid]:
                    self.interactions.pop(key, None)
        elif event == "xyz.plurnk.loop.proposal" and isinstance(ws_id, int):
            prop_raw = data.get("proposal") if isinstance(data.get("proposal"), dict) else data
            norm = self._normalize_proposal(ws_id, prop_raw)
            if norm:
                self.proposals[(ws_id, norm["coordinate"])] = norm
                sid = norm["sessionId"]
                if (ws_id, sid) in self.sessions:
                    self.sessions[(ws_id, sid)]["lifecycle"] = "parked"
        elif event == "xyz.plurnk.loop.interaction" and isinstance(ws_id, int):
            inter_raw = data.get("interaction") if isinstance(data.get("interaction"), dict) else data
            norm_i = self._normalize_interaction(ws_id, inter_raw)
            if norm_i:
                self.interactions[(ws_id, norm_i["interactionId"])] = norm_i
                sid = norm_i["sessionId"]
                if (ws_id, sid) in self.sessions:
                    self.sessions[(ws_id, sid)]["lifecycle"] = "parked"
        elif event == "xyz.plurnk.loop.gate-settled" and isinstance(ws_id, int):
            coord = data.get("coordinate")
            if isinstance(coord, str) and coord:
                self.proposals.pop((ws_id, coord), None)
            log_entry_id = data.get("logEntryId")
            if isinstance(log_entry_id, int):
                for key in [k for k, v in self.proposals.items() if k[0] == ws_id and v.get("logEntryId") == log_entry_id]:
                    self.proposals.pop(key, None)
            inter_id = data.get("interactionId")
            if isinstance(inter_id, int):
                self.interactions.pop((ws_id, inter_id), None)
        return None

    def snapshot(self) -> dict[str, Any]:
        sessions_list = sorted(
            self.sessions.values(),
            key=lambda s: (
                0 if s["lifecycle"] in ACTIVE_LIFECYCLES else 1,
                -(s.get("replyAt") or 0),
                -s["id"],
            ),
        )
        proposals_list = list(self.proposals.values())
        interactions_list = list(self.interactions.values())
        active_sessions = [s for s in sessions_list if s["lifecycle"] in ACTIVE_LIFECYCLES]
        running_children = [
            s for s in active_sessions if s["kind"] in {"work", "fork"} and s["lifecycle"] == "running"
        ]
        streaming_count = sum(1 for s in active_sessions if s["lifecycle"] == "running")
        return {
            "type": "state",
            "daemonState": self.daemon_state,
            "lastError": self.last_error,
            "workspaceCount": len(self.workspaces),
            "sessionCount": len(sessions_list),
            "activeSessionsCount": len(active_sessions),
            "runningChildrenCount": len(running_children),
            "streamingCount": streaming_count,
            "proposalCount": len(proposals_list),
            "interactionCount": len(interactions_list),
            "attentionCount": len(proposals_list) + len(interactions_list),
            "workspaces": list(self.workspaces.values()),
            "sessions": sessions_list[:30],
            "proposals": proposals_list,
            "interactions": interactions_list,
        }


class MinimalWebSocket:
    """Minimal RFC 6455 text-frame client over stdlib socket/ssl for `/acp`."""

    GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    def __init__(self, url: str, headers: dict[str, str] | None = None, timeout: float = 15.0) -> None:
        parsed = urllib.parse.urlsplit(url)
        use_tls = parsed.scheme in {"wss", "https"}
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if use_tls else 80)
        path = parsed.path or "/acp"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        raw_sock = socket.create_connection((host, port), timeout=timeout)
        if use_tls:
            ctx = ssl.create_default_context()
            self.sock: socket.socket = ctx.wrap_socket(raw_sock, server_hostname=host)
        else:
            self.sock = raw_sock

        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        req_lines = [
            f"GET {path} HTTP/1.1",
            f"Host: {host}:{port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {ws_key}",
            "Sec-WebSocket-Version: 13",
        ]
        for k, v in (headers or {}).items():
            req_lines.append(f"{k}: {v}")
        self.sock.sendall(("\r\n".join(req_lines) + "\r\n\r\n").encode("utf-8"))

        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket handshake EOF")
            buf += chunk
        header_bytes, self._extra = buf.split(b"\r\n\r\n", 1)
        status_line = header_bytes.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        if " 101 " not in status_line:
            raise ConnectionError(f"WebSocket upgrade rejected: {status_line}")
        expected_accept = base64.b64encode(hashlib.sha1((ws_key + self.GUID).encode("ascii")).digest()).decode("ascii")
        if expected_accept.lower().encode("ascii") not in header_bytes.lower():
            raise ConnectionError("WebSocket Sec-WebSocket-Accept mismatch")

    def _recv_exact(self, count: int) -> bytes:
        out = bytearray()
        if self._extra:
            take = min(count, len(self._extra))
            out.extend(self._extra[:take])
            self._extra = self._extra[take:]
        while len(out) < count:
            chunk = self.sock.recv(count - len(out))
            if not chunk:
                raise EOFError("WebSocket closed")
            out.extend(chunk)
        return bytes(out)

    def send_json(self, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        mask_key = os.urandom(4)
        header = bytearray([0x81])
        length = len(data)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask_key)
        masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def recv_json(self) -> dict[str, Any]:
        fragments = bytearray()
        while True:
            b0, b1 = self._recv_exact(2)
            fin = (b0 & 0x80) != 0
            opcode = b0 & 0x0F
            masked = (b1 & 0x80) != 0
            length = b1 & 0x7F
            if length == 126:
                (length,) = struct.unpack("!H", self._recv_exact(2))
            elif length == 127:
                (length,) = struct.unpack("!Q", self._recv_exact(8))
            mask_key = self._recv_exact(4) if masked else b""
            payload = self._recv_exact(length)
            if masked:
                payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

            if opcode == 0x8:  # close
                raise EOFError("WebSocket peer sent close frame")
            if opcode == 0x9:  # ping -> pong
                pong = bytearray([0x8A, 0x80 | min(len(payload), 125)])
                mkey = os.urandom(4)
                pong.extend(mkey)
                pong.extend(bytes(b ^ mkey[i % 4] for i, b in enumerate(payload[:125])))
                self.sock.sendall(bytes(pong))
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode in {0x1, 0x0}:
                fragments.extend(payload)
                if fin:
                    return json.loads(fragments.decode("utf-8"))

    def close(self) -> None:
        try:
            mask_key = os.urandom(4)
            self.sock.sendall(bytes([0x88, 0x80]) + mask_key)
            self.sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def acp_ws_url(daemon_url: str) -> str:
    parsed = urllib.parse.urlsplit(daemon_url)
    scheme = "wss" if parsed.scheme in {"https", "wss"} else "ws"
    netloc = parsed.netloc or "127.0.0.1:1066"
    base_path = parsed.path.rstrip("/")
    acp_path = base_path if base_path.endswith("/acp") else f"{base_path}/acp"
    return urllib.parse.urlunsplit((scheme, netloc, acp_path, "", ""))


def auth_headers() -> dict[str, str]:
    token = os.environ.get("PLURNK_TOKEN") or os.environ.get("PLURNK_BEARER_TOKEN") or ""
    return {"Authorization": f"Bearer {token.strip()}"} if token.strip() else {}


def acp_initialize(ws: MinimalWebSocket) -> dict[str, Any]:
    ws.send_json(
        {
            "jsonrpc": "2.0",
            "id": "init-1",
            "method": "initialize",
            "params": {
                "protocolVersion": 2,
                "info": {
                    "name": "plurnk.omarchy",
                    "title": "Plurnk Omarchy Shell Bridge",
                    "version": "0.1.0",
                },
                "capabilities": {},
            },
        }
    )
    while True:
        msg = ws.recv_json()
        if msg.get("id") == "init-1":
            if "error" in msg:
                raise RuntimeError(str(msg["error"]))
            return msg.get("result") or {}


def select_permission_option(options: list[dict[str, Any]], decision: str) -> dict[str, Any]:
    if decision == "cancel":
        return {"outcome": "cancelled"}
    wanted_prefix = "allow" if decision == "accept" else "reject"
    for opt in options:
        if not isinstance(opt, dict):
            continue
        kind = str(opt.get("kind") or "")
        opt_id = str(opt.get("optionId") or "")
        if kind.startswith(wanted_prefix) or opt_id == decision or opt_id.startswith(wanted_prefix):
            return {"outcome": "selected", "optionId": opt_id}
    if options and isinstance(options[0], dict) and options[0].get("optionId"):
        if decision == "accept":
            return {"outcome": "selected", "optionId": str(options[0]["optionId"])}
    return {"outcome": "cancelled"}


def settle_proposal(
    daemon_url: str,
    workspace: str | int,
    session_name: str,
    decision: str,
    coordinate: str = "",
    cwd: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    if decision not in {"accept", "reject", "cancel"}:
        raise ValueError(f"invalid decision: {decision}")
    resolved_cwd = str(Path(cwd or os.getcwd()).resolve())
    ws = MinimalWebSocket(acp_ws_url(daemon_url), headers=auth_headers(), timeout=timeout)
    try:
        acp_initialize(ws)
        qualified = f"{workspace}#{session_name}"
        ws.send_json(
            {
                "jsonrpc": "2.0",
                "id": "resume-1",
                "method": "session/resume",
                "params": {
                    "sessionId": qualified,
                    "cwd": resolved_cwd,
                    "_meta": {"plurnk": {"interactive": True, "control": True}},
                },
            }
        )
        deadline = time.monotonic() + timeout
        pending_gates: list[dict[str, Any]] = []
        resume_done = False

        while time.monotonic() < deadline:
            ws.sock.settimeout(max(0.2, deadline - time.monotonic()))
            msg = ws.recv_json()
            if msg.get("method") == "session/request_permission" and "id" in msg:
                pending_gates.append(msg)
            elif msg.get("id") == "resume-1":
                if "error" in msg:
                    return {"ok": False, "error": msg["error"]}
                resume_done = True

            matched_gate: dict[str, Any] | None = None
            for gate in pending_gates:
                params = gate.get("params") if isinstance(gate.get("params"), dict) else {}
                meta_prop = (((params.get("_meta") or {}).get("plurnk") or {}).get("proposal")) or {}
                gate_coord = str(meta_prop.get("coordinate") or "")
                if not coordinate or gate_coord == coordinate:
                    matched_gate = gate
                    break
            if matched_gate is not None:
                params = matched_gate.get("params") if isinstance(matched_gate.get("params"), dict) else {}
                meta_prop = (((params.get("_meta") or {}).get("plurnk") or {}).get("proposal")) or {}
                gate_coord = str(meta_prop.get("coordinate") or "")
                options = params.get("options") if isinstance(params.get("options"), list) else []
                outcome = select_permission_option(options, decision)
                ws.send_json({"jsonrpc": "2.0", "id": matched_gate["id"], "result": {"outcome": outcome}})
                time.sleep(0.05)
                return {
                    "ok": True,
                    "sessionId": qualified,
                    "coordinate": gate_coord or coordinate,
                    "decision": decision,
                    "outcome": outcome,
                }
            if resume_done:
                break
        return {"ok": False, "error": "no matching pending proposal gate on session"}
    finally:
        ws.close()


def cancel_session(
    daemon_url: str,
    workspace: str | int,
    session_name: str,
    cwd: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    resolved_cwd = str(Path(cwd or os.getcwd()).resolve())
    ws = MinimalWebSocket(acp_ws_url(daemon_url), headers=auth_headers(), timeout=timeout)
    try:
        acp_initialize(ws)
        qualified = f"{workspace}#{session_name}"
        ws.send_json(
            {
                "jsonrpc": "2.0",
                "id": "resume-cancel",
                "method": "session/resume",
                "params": {
                    "sessionId": qualified,
                    "cwd": resolved_cwd,
                    "_meta": {"plurnk": {"interactive": False, "control": False}},
                },
            }
        )
        bound_id = qualified
        while True:
            msg = ws.recv_json()
            if msg.get("id") == "resume-cancel":
                if "error" in msg:
                    return {"ok": False, "error": msg["error"]}
                res = msg.get("result") or {}
                if isinstance(res.get("sessionId"), str) and res["sessionId"]:
                    bound_id = res["sessionId"]
                break

        # ACPv2 session/cancel is a JSON-RPC notification (no id, no response frame).
        ws.send_json(
            {
                "jsonrpc": "2.0",
                "method": "session/cancel",
                "params": {"sessionId": bound_id},
            }
        )
        time.sleep(0.05)
        return {"ok": True, "sessionId": bound_id}
    finally:
        ws.close()


def headless_ask(
    daemon_url: str,
    prompt_text: str,
    mode: str = "read-only",
    cwd: str | None = None,
    workspace: str | None = None,
    session_name: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    if mode not in {"read-only", "review"}:
        raise ValueError("mode must be 'read-only' or 'review'")
    resolved_cwd = str(Path(cwd or os.getcwd()).resolve())
    ws = MinimalWebSocket(acp_ws_url(daemon_url), headers=auth_headers(), timeout=timeout)
    try:
        acp_initialize(ws)
        plurnk_meta: dict[str, Any] = {
            "create": True,
            "interactive": mode == "read-only",
            "control": mode == "read-only",
        }
        if workspace:
            ws_str = str(workspace).strip()
            if ws_str.isdigit() and int(ws_str) > 0:
                plurnk_meta["workspaceId"] = int(ws_str)
            elif ws_str:
                plurnk_meta["workspace"] = ws_str
        if session_name:
            plurnk_meta["sessionName"] = session_name

        ws.send_json(
            {
                "jsonrpc": "2.0",
                "id": "sess-1",
                "method": "session/new",
                "params": {
                    "cwd": resolved_cwd,
                    "_meta": {"plurnk": plurnk_meta},
                },
            }
        )

        bound_session_id = f"{workspace}#{session_name}" if (workspace and session_name) else ""
        while True:
            msg = ws.recv_json()
            if msg.get("id") == "sess-1":
                if "error" in msg:
                    return {"ok": False, "error": msg["error"]}
                result = msg.get("result") or {}
                if isinstance(result.get("sessionId"), str) and result["sessionId"]:
                    bound_session_id = result["sessionId"]
                break

        ws.send_json(
            {
                "jsonrpc": "2.0",
                "id": "prompt-1",
                "method": "session/prompt",
                "params": {
                    "sessionId": bound_session_id,
                    "prompt": [{"type": "text", "text": prompt_text}],
                    "_meta": {"plurnk": {"proposalPolicy": "review"}},
                },
            }
        )

        prompt_admitted = False
        idle_stop_reason: str | None = None

        if mode == "review":
            # In ACPv2, session/prompt returns { messageId } immediately upon loop admission
            # while chunks and state_update (requires_action / idle) stream over session/update.
            deadline = time.monotonic() + timeout
            chunks: list[str] = []
            while time.monotonic() < deadline:
                ws.sock.settimeout(max(0.2, deadline - time.monotonic()))
                msg = ws.recv_json()
                if msg.get("method") == "session/update":
                    upd = (msg.get("params") or {}).get("update") or {}
                    if upd.get("sessionUpdate") == "agent_message_chunk":
                        content = upd.get("content") or {}
                        if content.get("type") == "text":
                            chunks.append(str(content.get("text") or ""))
                    elif upd.get("sessionUpdate") == "state_update":
                        state = upd.get("state")
                        if state == "requires_action":
                            return {
                                "ok": True,
                                "status": "requires_action",
                                "mode": mode,
                                "sessionId": bound_session_id,
                                "reply": "".join(chunks),
                            }
                        if state == "idle":
                            idle_stop_reason = str(upd.get("stopReason") or "end_turn")
                            if prompt_admitted:
                                return {
                                    "ok": True,
                                    "status": "completed",
                                    "mode": mode,
                                    "sessionId": bound_session_id,
                                    "reply": "".join(chunks),
                                    "stopReason": idle_stop_reason,
                                }
                elif msg.get("id") == "prompt-1":
                    if "error" in msg:
                        return {"ok": False, "sessionId": bound_session_id, "error": msg["error"]}
                    prompt_admitted = True
                    res = msg.get("result") or {}
                    if idle_stop_reason is not None or (isinstance(res, dict) and "stopReason" in res):
                        return {
                            "ok": True,
                            "status": "completed",
                            "mode": mode,
                            "sessionId": bound_session_id,
                            "reply": "".join(chunks),
                            "stopReason": str(res.get("stopReason") or idle_stop_reason or "end_turn"),
                        }
            return {"ok": True, "status": "running", "mode": mode, "sessionId": bound_session_id}

        # read-only mode: automatically reject any permission/elicitation gates and collect final reply.
        rejected_proposals: list[str] = []
        reply_chunks: list[str] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ws.sock.settimeout(max(0.2, deadline - time.monotonic()))
            msg = ws.recv_json()
            method = msg.get("method")
            if method == "session/request_permission" and "id" in msg:
                params = msg.get("params") or {}
                options = params.get("options") if isinstance(params.get("options"), list) else []
                meta_prop = (((params.get("_meta") or {}).get("plurnk") or {}).get("proposal")) or {}
                rejected_proposals.append(str(meta_prop.get("coordinate") or params.get("toolCall", {}).get("title") or "proposal"))
                outcome = select_permission_option(options, "reject")
                ws.send_json({"jsonrpc": "2.0", "id": msg["id"], "result": {"outcome": outcome}})
            elif method == "elicitation/create" and "id" in msg:
                ws.send_json({"jsonrpc": "2.0", "id": msg["id"], "result": {"action": "decline"}})
            elif method == "session/update":
                upd = (msg.get("params") or {}).get("update") or {}
                if upd.get("sessionUpdate") == "agent_message_chunk":
                    content = upd.get("content") or {}
                    if content.get("type") == "text":
                        reply_chunks.append(str(content.get("text") or ""))
                elif upd.get("sessionUpdate") == "state_update" and upd.get("state") == "idle":
                    idle_stop_reason = str(upd.get("stopReason") or "end_turn")
                    if prompt_admitted:
                        return {
                            "ok": True,
                            "status": "completed",
                            "mode": mode,
                            "sessionId": bound_session_id,
                            "reply": "".join(reply_chunks),
                            "rejectedProposals": rejected_proposals,
                            "stopReason": idle_stop_reason,
                        }
            elif msg.get("id") == "prompt-1":
                if "error" in msg:
                    return {"ok": False, "sessionId": bound_session_id, "error": msg["error"]}
                prompt_admitted = True
                res = msg.get("result") or {}
                if idle_stop_reason is not None or (isinstance(res, dict) and "stopReason" in res):
                    return {
                        "ok": True,
                        "status": "completed",
                        "mode": mode,
                        "sessionId": bound_session_id,
                        "reply": "".join(reply_chunks),
                        "rejectedProposals": rejected_proposals,
                        "stopReason": str(res.get("stopReason") or idle_stop_reason or "end_turn"),
                    }
        return {"ok": False, "sessionId": bound_session_id, "error": "read-only query timed out"}
    finally:
        ws.close()


def emit_json(payload: dict[str, Any], lock: threading.Lock) -> None:
    line = json.dumps(payload, separators=(",", ":"))
    with lock:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def _stat_sig(path: Path) -> tuple[int, int] | None:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def omarchy_models_fingerprint() -> tuple[Any, ...] | None:
    state_home = os.environ.get("XDG_STATE_HOME") or os.path.join(Path.home(), ".local", "state")
    config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    state_dir = Path(state_home) / "omarchy" / "agent-local"
    config_dir = Path(config_home) / "omarchy" / "agent-local"

    items: list[tuple[str, tuple[int, int] | None]] = []
    any_present = False
    for label, candidate in (
        ("status", state_dir / "status.json"),
        ("network", state_dir / "network.json"),
        ("key", config_dir / "key"),
    ):
        sig = _stat_sig(candidate)
        if sig is not None:
            any_present = True
        items.append((label, sig))

    remotes_dir = config_dir / "remotes"
    if remotes_dir.is_dir():
        try:
            for name in sorted(os.listdir(remotes_dir)):
                if name.endswith(".json") or name.endswith(".key"):
                    sig = _stat_sig(remotes_dir / name)
                    if sig is not None:
                        any_present = True
                    items.append((f"remote:{name}", sig))
        except OSError:
            pass

    return tuple(items) if any_present else None


def run_models_sync_once() -> None:
    sibling_script = Path(__file__).resolve().parent.parent / "models" / "sync_models.py"
    cmd: list[str] | None = None
    if sibling_script.is_file():
        cmd = [sys.executable or "python3", "-B", str(sibling_script), "sync"]
    else:
        cli = shutil.which("plurnk-omarchy")
        if cli:
            cmd = [cli, "models", "sync"]
    if cmd is None:
        return
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=10.0, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def plurnk_db_fingerprint() -> tuple[Any, ...] | None:
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(Path.home(), ".local", "share")
    data_dir = Path(data_home) / "plurnk"
    db_sig = _stat_sig(data_dir / "plurnk.db")
    if db_sig is None:
        return None
    wal_sig = _stat_sig(data_dir / "plurnk.db-wal")
    return (db_sig, wal_sig)


def run_usage_sync_once() -> None:
    sibling_script = Path(__file__).resolve().parent.parent / "skills" / "sync_usage.py"
    cmd: list[str] | None = None
    if sibling_script.is_file():
        cmd = [sys.executable or "python3", "-B", str(sibling_script)]
    else:
        cli = shutil.which("plurnk-omarchy")
        if cli:
            cmd = [cli, "usage", "sync"]
    if cmd is None:
        return
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=15.0, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def run_watch(daemon_url: str, lock_path: Path, always_connect: bool) -> int:
    state = WatchState()
    out_lock = threading.Lock()
    sock_lock = threading.Lock()
    active_sock: list[socket.socket | None] = [None]
    wake_event = threading.Event()
    force_connect_once = threading.Event()
    stop_event = threading.Event()

    def watch_sideband_sync() -> None:
        last_models_fp: tuple[Any, ...] | None = None
        last_db_fp: tuple[Any, ...] | None = None
        last_usage_sync_mono = -60.0
        while not stop_event.is_set():
            models_fp = omarchy_models_fingerprint()
            if models_fp != last_models_fp:
                if models_fp is not None or last_models_fp is not None:
                    run_models_sync_once()
                last_models_fp = models_fp

            db_fp = plurnk_db_fingerprint()
            now_mono = time.monotonic()
            if db_fp is not None and db_fp != last_db_fp and (now_mono - last_usage_sync_mono) >= 20.0:
                run_usage_sync_once()
                last_db_fp = db_fp
                last_usage_sync_mono = now_mono

            stop_event.wait(timeout=2.5)

    sideband_thread = threading.Thread(target=watch_sideband_sync, daemon=True)
    sideband_thread.start()

    def handle_stdin() -> None:
        for raw_line in sys.stdin:
            text = raw_line.strip()
            if not text:
                continue
            try:
                cmd = json.loads(text)
            except ValueError:
                continue
            if not isinstance(cmd, dict):
                continue
            op = cmd.get("op")
            req_id = str(cmd.get("requestId") or "")
            if op == "wake":
                force_connect_once.set()
                wake_event.set()
            elif op == "refresh":
                wake_event.set()
            elif op == "stop":
                stop_event.set()
                wake_event.set()
                with sock_lock:
                    cur_sock = active_sock[0]
                if cur_sock is not None:
                    try:
                        cur_sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                return
            elif op == "settle":
                try:
                    res = settle_proposal(
                        daemon_url=daemon_url,
                        workspace=cmd["workspaceId"],
                        session_name=str(cmd["sessionName"]),
                        decision=str(cmd["decision"]),
                        coordinate=str(cmd.get("coordinate") or ""),
                    )
                except Exception as exc:  # noqa: BLE001
                    res = {"ok": False, "error": str(exc)}
                emit_json({"type": "command_result", "op": "settle", "requestId": req_id, **res}, out_lock)
                wake_event.set()
            elif op == "cancel":
                try:
                    res = cancel_session(
                        daemon_url=daemon_url,
                        workspace=cmd["workspaceId"],
                        session_name=str(cmd["sessionName"]),
                    )
                except Exception as exc:  # noqa: BLE001
                    res = {"ok": False, "error": str(exc)}
                emit_json({"type": "command_result", "op": "cancel", "requestId": req_id, **res}, out_lock)
                wake_event.set()
            elif op == "ask":
                try:
                    res = headless_ask(
                        daemon_url=daemon_url,
                        prompt_text=str(cmd.get("prompt") or ""),
                        mode=str(cmd.get("mode") or "read-only"),
                        cwd=cmd.get("cwd"),
                        workspace=cmd.get("workspace"),
                        session_name=cmd.get("sessionName"),
                    )
                except Exception as exc:  # noqa: BLE001
                    res = {"ok": False, "error": str(exc)}
                emit_json({"type": "command_result", "op": "ask", "requestId": req_id, **res}, out_lock)
                force_connect_once.set()
                wake_event.set()

    stdin_thread = threading.Thread(target=handle_stdin, daemon=True)
    stdin_thread.start()

    parsed_base = urllib.parse.urlsplit(daemon_url)
    check_lock_first = is_loopback_host(parsed_base.hostname) and not always_connect
    last_event_id = ""
    attempts = 0

    emit_json(state.snapshot(), out_lock)

    while not stop_event.is_set():
        if check_lock_first and not force_connect_once.is_set():
            live_lock = read_live_lock(lock_path)
            if live_lock is None:
                if state.daemon_state != "hibernated":
                    state.mark_hibernated()
                    emit_json(state.snapshot(), out_lock)
                wake_event.wait(timeout=0.4)
                wake_event.clear()
                continue

        force_connect_once.clear()
        use_tls = parsed_base.scheme == "https"
        host = parsed_base.hostname or "127.0.0.1"
        port = parsed_base.port or (443 if use_tls else 1066)
        base_path = parsed_base.path.rstrip("/")
        path = f"{base_path}/notifications?passive=1"
        headers = {"Accept": "text/event-stream", "Cache-Control": "no-cache", **auth_headers()}
        if last_event_id:
            headers["Last-Event-ID"] = last_event_id

        conn: http.client.HTTPConnection | None = None
        hibernated_cleanly = False
        resync_requested = False
        try:
            conn_cls = http.client.HTTPSConnection if use_tls else http.client.HTTPConnection
            conn = conn_cls(host, port, timeout=35.0)
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            if resp.status != 200:
                body = resp.read(2048).decode("utf-8", errors="replace")
                state.daemon_state = "offline"
                state.last_error = f"HTTP {resp.status}: {body.strip()[:160]}"
                emit_json(state.snapshot(), out_lock)
                if 400 <= resp.status < 500 and resp.status not in {408, 429}:
                    wake_event.wait(timeout=RECONNECT_MAX_SEC)
                    wake_event.clear()
                    continue
                raise ConnectionError(state.last_error)

            attempts = 0
            if state.daemon_state != "running" or state.last_error:
                state.daemon_state = "running"
                state.last_error = ""
                emit_json(state.snapshot(), out_lock)

            event_id = ""
            event_name = ""
            data_lines: list[str] = []

            # Keep socket timeout above Plurnk's SSE keepalive cadence (avoiding Python's
            # irreversible SocketIO._timeout_occurred latch on 1s timeouts); op=stop wakes
            # readline() immediately via socket.shutdown(SHUT_RDWR).
            if conn.sock is not None:
                conn.sock.settimeout(45.0)
                with sock_lock:
                    active_sock[0] = conn.sock
            while not stop_event.is_set():
                raw_bytes = resp.readline()
                if not raw_bytes:
                    break
                line = raw_bytes.decode("utf-8", errors="replace").rstrip("\r\n")
                if line == "":
                    if data_lines:
                        raw_data = "\n".join(data_lines)
                        if event_id:
                            last_event_id = event_id
                        try:
                            envelope = json.loads(raw_data)
                        except ValueError:
                            envelope = None
                        if isinstance(envelope, dict):
                            if not envelope.get("event") and event_name:
                                envelope["event"] = event_name
                            signal_out = state.apply_envelope(envelope)
                            emit_json(state.snapshot(), out_lock)
                            if signal_out == "resync":
                                last_event_id = ""
                                resync_requested = True
                                break
                            if signal_out == "hibernating":
                                hibernated_cleanly = True
                                break
                    event_id = ""
                    event_name = ""
                    data_lines = []
                elif line.startswith(":"):
                    continue
                elif line.startswith("id:"):
                    event_id = line[3:].lstrip(" ")
                elif line.startswith("event:"):
                    event_name = line[6:].lstrip(" ")
                elif line.startswith("data:"):
                    data_lines.append(line[5:].lstrip(" "))
        except (OSError, http.client.HTTPException) as exc:
            if stop_event.is_set():
                break
            if check_lock_first and read_live_lock(lock_path) is None:
                state.mark_hibernated()
                emit_json(state.snapshot(), out_lock)
                continue
            state.daemon_state = "offline"
            state.last_error = str(exc)
            emit_json(state.snapshot(), out_lock)
        finally:
            with sock_lock:
                active_sock[0] = None
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass

        if stop_event.is_set():
            break
        if resync_requested:
            continue
        if hibernated_cleanly:
            wake_event.wait(timeout=1.0)
            wake_event.clear()
            continue

        delay = min(RECONNECT_MAX_SEC, RECONNECT_INITIAL_SEC * (2**attempts)) + random.uniform(
            0, RECONNECT_JITTER_SEC
        )
        attempts += 1
        wake_event.wait(timeout=delay)
        wake_event.clear()

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Plurnk Watch & ACPv2 bridge for Omarchy")
    parser.add_argument(
        "--url",
        default=os.environ.get("PLURNK_URL", "http://127.0.0.1:1066"),
        help="Plurnk daemon base URL (default: http://127.0.0.1:1066)",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    watch_p = sub.add_parser("watch", help="Stream passive Watch snapshots and accept stdin commands")
    watch_p.add_argument("--lock-file", default=str(default_lock_path()))
    watch_p.add_argument("--always-connect", action="store_true")

    settle_p = sub.add_parser("settle", help="Settle a pending 202 proposal over /acp")
    settle_p.add_argument("--workspace", required=True)
    settle_p.add_argument("--session", required=True)
    settle_p.add_argument("--decision", choices=["accept", "reject", "cancel"], required=True)
    settle_p.add_argument("--coordinate", default="")

    cancel_p = sub.add_parser("cancel", help="Cancel an active session loop over /acp")
    cancel_p.add_argument("--workspace", required=True)
    cancel_p.add_argument("--session", required=True)

    ask_p = sub.add_parser("ask", help="Dispatch a headless read-only or proposal-gated query over /acp")
    ask_p.add_argument("--mode", choices=["read-only", "review"], default="read-only")
    ask_p.add_argument("--cwd", default=None)
    ask_p.add_argument("--workspace", default=None)
    ask_p.add_argument("--session", default=None)
    ask_p.add_argument("prompt")

    args = parser.parse_args()
    if args.subcommand == "watch":
        return run_watch(args.url, Path(args.lock_file), args.always_connect)
    if args.subcommand == "settle":
        res = settle_proposal(args.url, args.workspace, args.session, args.decision, args.coordinate)
        print(json.dumps(res))
        return 0 if res.get("ok") else 1
    if args.subcommand == "cancel":
        res = cancel_session(args.url, args.workspace, args.session)
        print(json.dumps(res))
        return 0 if res.get("ok") else 1
    if args.subcommand == "ask":
        res = headless_ask(
            args.url,
            args.prompt,
            mode=args.mode,
            cwd=args.cwd,
            workspace=args.workspace,
            session_name=args.session,
        )
        print(json.dumps(res))
        return 0 if res.get("ok") else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
