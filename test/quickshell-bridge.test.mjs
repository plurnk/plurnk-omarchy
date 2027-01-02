// {§watch-bridge} {§bar-widget} {§proposal-panel} {§headless-service}
// End-to-end deterministic tests for quickshell/bridge.py, QML contracts, and headless CLI seams.
import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { describe, test } from "node:test";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

const REPO_ROOT = new URL("..", import.meta.url).pathname;
const BRIDGE = join(REPO_ROOT, "quickshell/bridge.py");
const CLI = join(REPO_ROOT, "bin/plurnk-omarchy");
const WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

const encodeWsText = (obj) => {
    const payload = Buffer.from(JSON.stringify(obj), "utf8");
    if (payload.length < 126) {
        return Buffer.concat([Buffer.from([0x81, payload.length]), payload]);
    }
    const header = Buffer.alloc(4);
    header[0] = 0x81;
    header[1] = 126;
    header.writeUInt16BE(payload.length, 2);
    return Buffer.concat([header, payload]);
};

const createWsReader = (socket, onJson) => {
    let buf = Buffer.alloc(0);
    socket.on("data", (chunk) => {
        buf = Buffer.concat([buf, chunk]);
        while (buf.length >= 2) {
            const opcode = buf[0] & 0x0f;
            const masked = (buf[1] & 0x80) !== 0;
            let len = buf[1] & 0x7f;
            let offset = 2;
            if (len === 126) {
                if (buf.length < 4) return;
                len = buf.readUInt16BE(2);
                offset = 4;
            } else if (len === 127) {
                if (buf.length < 10) return;
                len = Number(buf.readBigUInt64BE(2));
                offset = 10;
            }
            const total = offset + (masked ? 4 : 0) + len;
            if (buf.length < total) return;
            const mask = masked ? buf.subarray(offset, offset + 4) : null;
            const data = Buffer.from(buf.subarray(offset + (masked ? 4 : 0), total));
            buf = buf.subarray(total);
            if (mask) {
                for (let i = 0; i < data.length; i += 1) data[i] ^= mask[i % 4];
            }
            if (opcode === 0x8) {
                socket.end();
                return;
            }
            if (opcode === 0x1) {
                onJson(JSON.parse(data.toString("utf8")));
            }
        }
    });
};

describe("quickshell Watch SSE bridge, 202 proposal settlement, and headless service ({§watch-bridge}, {§bar-widget}, {§proposal-panel}, {§headless-service})", () => {
    test("preserves plurnk.socket hibernation when lockfile is absent and syncs Watch SSE + Last-Event-ID when live ({§watch-bridge})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-watch-"));
        const lockFile = join(sandbox, "plurnk.db.lock");
        let sseConnections = 0;
        const seenLastEventIds = [];
        const activeStreams = new Set();

        const server = createServer((req, res) => {
            if (req.url === "/notifications?passive=1") {
                sseConnections += 1;
                seenLastEventIds.push(req.headers["last-event-id"] ?? "");
                res.writeHead(200, {
                    "content-type": "text/event-stream; charset=utf-8",
                    "cache-control": "no-cache",
                    connection: "keep-alive",
                });
                activeStreams.add(res);
                req.on("close", () => activeStreams.delete(res));

                if (sseConnections === 1) {
                    res.write(
                        `id: ep1:1\nevent: xyz.plurnk.notifications.snapshot\ndata: ${JSON.stringify({
                            specversion: "1.0",
                            id: "ep1:1",
                            source: "plurnk:///",
                            type: "xyz.plurnk.notifications.snapshot",
                            time: "2026-01-01T00:00:00.001Z",
                            datacontenttype: "application/json",
                            data: {
                                reason: "initial",
                                workspaces: [{ id: 1, name: "demo", projectRoot: "/tmp/demo" }],
                                sessions: [
                                    { workspaceId: 1, id: 10, name: "main", kind: "root", lifecycle: "running", title: "Root task" },
                                    { workspaceId: 1, id: 11, name: "worker-1", kind: "work", parentSessionId: 10, lifecycle: "running" },
                                ],
                                proposals: [],
                                interactions: [],
                            },
                        })}\n\n`,
                    );
                    res.write(
                        `id: ep1:2\nevent: xyz.plurnk.loop.proposal\ndata: ${JSON.stringify({
                            specversion: "1.0",
                            id: "ep1:2",
                            source: "plurnk:///workspaces/1/sessions/10",
                            type: "xyz.plurnk.loop.proposal",
                            time: "2026-01-01T00:00:00.002Z",
                            datacontenttype: "application/json",
                            workspaceid: 1,
                            sessionid: 10,
                            data: {
                                proposal: {
                                    logEntryId: 99,
                                    sessionId: 10,
                                    session: "main",
                                    loopId: 1,
                                    turnId: 2,
                                    coordinate: "1/2/3",
                                    op: "edit",
                                    disposition: { decision: "review" },
                                    subject: {
                                        type: "tool_call",
                                        kind: "edit",
                                        title: "edit hyprland.conf",
                                        diff: { path: "hyprland.conf", patch: "--- a/hyprland.conf\n+++ b/hyprland.conf\n@@ -1 +1 @@\n-rounding = 0\n+rounding = 8" },
                                    },
                                },
                            },
                        })}\n\n`,
                    );
                    // Hold SSE connection quiet > 1.2s to verify SocketIO does not self-poison into offline.
                    setTimeout(() => res.end(), 1300);
                } else {
                    res.write(
                        `id: ep1:3\nevent: xyz.plurnk.loop.gate-settled\ndata: ${JSON.stringify({
                            specversion: "1.0",
                            id: "ep1:3",
                            source: "plurnk:///workspaces/1/sessions/10",
                            type: "xyz.plurnk.loop.gate-settled",
                            time: "2026-01-01T00:00:00.003Z",
                            datacontenttype: "application/json",
                            workspaceid: 1,
                            sessionid: 10,
                            data: { coordinate: "1/2/3", logEntryId: 99 },
                        })}\n\n`,
                    );
                    rm(lockFile, { force: true }).catch(() => {});
                    res.write(
                        `id: ep1:4\nevent: xyz.plurnk.service.hibernating\ndata: ${JSON.stringify({
                            specversion: "1.0",
                            id: "ep1:4",
                            source: "plurnk:///",
                            type: "xyz.plurnk.service.hibernating",
                            time: "2026-01-01T00:00:00.004Z",
                            datacontenttype: "application/json",
                            data: {},
                        })}\n\n`,
                    );
                    setTimeout(() => res.end(), 60);
                }
                return;
            }
            res.writeHead(404).end();
        });

        await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
        const port = server.address().port;

        const child = spawn("python3", [BRIDGE, "--url", `http://127.0.0.1:${port}`, "watch", "--lock-file", lockFile], {
            stdio: ["pipe", "pipe", "pipe"],
        });

        const messages = [];
        const waiters = [];
        const rl = createInterface({ input: child.stdout });
        rl.on("line", (line) => {
            const parsed = JSON.parse(line);
            messages.push(parsed);
            for (const w of [...waiters]) w();
        });

        const waitFor = (pred, timeoutMs = 6000) =>
            new Promise((resolve, reject) => {
                const latestHit = () => [...messages].reverse().find(pred);
                if (latestHit()) {
                    resolve(latestHit());
                    return;
                }
                const timer = setTimeout(() => reject(new Error(`timed out waiting for state; got ${JSON.stringify(messages)}`)), timeoutMs);
                const check = () => {
                    const hit = latestHit();
                    if (hit) {
                        clearTimeout(timer);
                        const idx = waiters.indexOf(check);
                        if (idx >= 0) waiters.splice(idx, 1);
                        resolve(hit);
                    }
                };
                waiters.push(check);
            });

        try {
            // 1. With no lockfile on disk, bridge emits hibernated and makes ZERO TCP connections.
            const initial = await waitFor((m) => m.type === "state" && m.daemonState === "hibernated");
            assert.equal(initial.attentionCount, 0);
            await new Promise((r) => setTimeout(r, 250));
            assert.equal(sseConnections, 0);

            // 2. Write live PID lockfile -> bridge connects, hydrates snapshot + 202 proposal diff.
            await writeFile(lockFile, JSON.stringify({ pid: process.pid }));
            const withProposal = await waitFor((m) => m.type === "state" && m.proposalCount === 1);
            assert.equal(withProposal.daemonState, "running");
            assert.equal(withProposal.activeSessionsCount, 2);
            assert.equal(withProposal.runningChildrenCount, 1);
            assert.equal(withProposal.attentionCount, 1);
            assert.match(withProposal.proposals[0].diff, /\+rounding = 8/);

            // Verify > 1.1s of SSE silence keeps daemonState === "running" without spurious offline transitions.
            await new Promise((r) => setTimeout(r, 1150));
            assert.equal(messages.some((m) => m.type === "state" && m.daemonState === "offline"), false);
            assert.equal(sseConnections, 1);

            const countBefore2nd = messages.length;
            // 3. Wait for 2nd SSE connection (Last-Event-ID: ep1:2), gate settlement, and xyz.plurnk.service.hibernating.
            const hibernatedAgain = await waitFor(
                (m) => messages.indexOf(m) >= countBefore2nd && m.type === "state" && m.daemonState === "hibernated" && sseConnections >= 2,
            );
            assert.equal(hibernatedAgain.daemonState, "hibernated");
            assert.equal(hibernatedAgain.proposalCount, 0);
            assert.equal(hibernatedAgain.activeSessionsCount, 0);
            assert.equal(seenLastEventIds[0], "");
            assert.equal(seenLastEventIds[1], "ep1:2");

            await new Promise((r) => setTimeout(r, 300));
            assert.equal(sseConnections, 2);
        } finally {
            child.stdin.write(`${JSON.stringify({ op: "stop" })}\n`);
            child.kill("SIGTERM");
            for (const s of activeStreams) s.destroy();
            await new Promise((resolve) => server.close(resolve));
            await rm(sandbox, { recursive: true, force: true });
        }
    });

    test("settles 202 proposals, cancels loops, and enforces read-only vs review headless ask over /acp ({§proposal-panel}, {§headless-service})", async () => {
        const recordedOutcomes = [];
        const cancelledSessions = [];

        const server = createServer((_req, res) => res.writeHead(404).end());
        server.on("upgrade", (req, socket) => {
            if (!req.url?.startsWith("/acp")) {
                socket.destroy();
                return;
            }
            socket.on("error", () => {});
            const key = req.headers["sec-websocket-key"];
            const accept = createHash("sha1").update(`${key}${WS_GUID}`).digest("base64");
            socket.write(
                "HTTP/1.1 101 Switching Protocols\r\n" +
                    "Upgrade: websocket\r\n" +
                    "Connection: Upgrade\r\n" +
                    `Sec-WebSocket-Accept: ${accept}\r\n\r\n`,
            );

            createWsReader(socket, (msg) => {
                if (msg.method === "initialize") {
                    if (!msg.params?.info || typeof msg.params.info.name !== "string") {
                        socket.write(encodeWsText({ jsonrpc: "2.0", id: msg.id, error: { code: -32602, message: "missing params.info" } }));
                        return;
                    }
                    socket.write(encodeWsText({ jsonrpc: "2.0", id: msg.id, result: { protocolVersion: 2 } }));
                    return;
                }
                if (msg.method === "session/resume") {
                    if (typeof msg.params?.cwd !== "string" || !msg.params.cwd.startsWith("/")) {
                        socket.write(encodeWsText({ jsonrpc: "2.0", id: msg.id, error: { code: -32602, message: "missing params.cwd" } }));
                        return;
                    }
                    const sid = msg.params.sessionId;
                    if (msg.params._meta?.plurnk?.control) {
                        // Dispatch two gates before resume-1 returns to verify exact coordinate selection.
                        socket.write(
                            encodeWsText({
                                jsonrpc: "2.0",
                                id: "perm-other",
                                method: "session/request_permission",
                                params: {
                                    sessionId: sid,
                                    options: [
                                        { optionId: "accept", kind: "allow_once", name: "Accept" },
                                        { optionId: "reject", kind: "reject_once", name: "Reject" },
                                    ],
                                    _meta: { plurnk: { proposal: { coordinate: "1/1/9" } } },
                                },
                            }),
                        );
                        socket.write(
                            encodeWsText({
                                jsonrpc: "2.0",
                                id: "perm-99",
                                method: "session/request_permission",
                                params: {
                                    sessionId: sid,
                                    options: [
                                        { optionId: "accept", kind: "allow_once", name: "Accept" },
                                        { optionId: "reject", kind: "reject_once", name: "Reject" },
                                    ],
                                    _meta: { plurnk: { proposal: { coordinate: "4/1/2" } } },
                                },
                            }),
                        );
                    }
                    // ACPv2 ResumeSessionResponse intentionally omits top-level sessionId.
                    socket.write(encodeWsText({ jsonrpc: "2.0", id: msg.id, result: { configOptions: [], availableCommands: [] } }));
                    return;
                }
                if (msg.method === "session/cancel") {
                    assert.equal(msg.id, undefined, "ACPv2 session/cancel must be a JSON-RPC notification");
                    cancelledSessions.push(msg.params.sessionId);
                    return;
                }
                if (msg.method === "session/new") {
                    if (typeof msg.params?.cwd !== "string" || !msg.params.cwd.startsWith("/")) {
                        socket.write(encodeWsText({ jsonrpc: "2.0", id: msg.id, error: { code: -32602, message: "missing params.cwd" } }));
                        return;
                    }
                    const pmeta = msg.params._meta?.plurnk ?? {};
                    assert.equal(pmeta.create, true);
                    const wsPart = pmeta.workspaceId ?? pmeta.workspace ?? "1";
                    const sessPart = pmeta.sessionName ?? "headless1";
                    socket.write(encodeWsText({ jsonrpc: "2.0", id: msg.id, result: { sessionId: `${wsPart}#${sessPart}` } }));
                    return;
                }
                if (msg.method === "session/prompt") {
                    const sid = msg.params.sessionId;
                    assert.ok(typeof sid === "string" && sid.includes("#"), "session/prompt requires non-empty canonical sessionId");
                    // Real ACPv2 admits prompt-1 with { messageId } immediately while loop runs asynchronously.
                    socket.write(
                        encodeWsText({
                            jsonrpc: "2.0",
                            method: "session/update",
                            params: {
                                sessionId: sid,
                                update: { sessionUpdate: "state_update", state: "running" },
                            },
                        }),
                    );
                    socket.write(
                        encodeWsText({
                            jsonrpc: "2.0",
                            id: msg.id,
                            result: { messageId: "msg-admitted-1" },
                        }),
                    );
                    if (msg.params.prompt[0]?.text === "park-for-review") {
                        setTimeout(() => {
                            socket.write(
                                encodeWsText({
                                    jsonrpc: "2.0",
                                    method: "session/update",
                                    params: {
                                        sessionId: sid,
                                        update: {
                                            sessionUpdate: "agent_message_chunk",
                                            content: { type: "text", text: "Staging Hyprland binding diff." },
                                        },
                                    },
                                }),
                            );
                            socket.write(
                                encodeWsText({
                                    jsonrpc: "2.0",
                                    method: "session/update",
                                    params: {
                                        sessionId: sid,
                                        update: { sessionUpdate: "state_update", state: "requires_action", background: [] },
                                    },
                                }),
                            );
                        }, 20);
                        return;
                    }
                    // Simulate model attempting a gated edit during a read-only plugin query.
                    setTimeout(() => {
                        socket.write(
                            encodeWsText({
                                jsonrpc: "2.0",
                                id: "perm-ro",
                                method: "session/request_permission",
                                params: {
                                    sessionId: sid,
                                    options: [
                                        { optionId: "accept", kind: "allow_once", name: "Accept" },
                                        { optionId: "reject", kind: "reject_once", name: "Reject" },
                                    ],
                                    _meta: { plurnk: { proposal: { coordinate: "1/1/1" } } },
                                },
                            }),
                        );
                    }, 20);
                    return;
                }
                if (msg.id === "perm-other") {
                    recordedOutcomes.push({ wrongGate: true, outcome: msg.result.outcome });
                    return;
                }
                if (msg.id === "perm-99") {
                    recordedOutcomes.push(msg.result.outcome);
                    return;
                }
                if (msg.id === "perm-ro") {
                    recordedOutcomes.push(msg.result.outcome);
                    socket.write(
                        encodeWsText({
                            jsonrpc: "2.0",
                            method: "session/update",
                            params: {
                                sessionId: "Work#ro-check",
                                update: {
                                    sessionUpdate: "agent_message_chunk",
                                    content: { type: "text", text: "Read-only summary after rejecting mutation." },
                                },
                            },
                        }),
                    );
                    socket.write(
                        encodeWsText({
                            jsonrpc: "2.0",
                            method: "session/update",
                            params: {
                                sessionId: "Work#ro-check",
                                update: {
                                    sessionUpdate: "state_update",
                                    state: "idle",
                                    stopReason: "end_turn",
                                },
                            },
                        }),
                    );
                }
            });
        });

        await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
        const url = `http://127.0.0.1:${server.address().port}`;

        try {
            const settleOut = JSON.parse(
                (
                    await execFileAsync(CLI, [
                        "settle",
                        "--url",
                        url,
                        "--workspace",
                        "1",
                        "--session",
                        "main",
                        "--decision",
                        "accept",
                        "--coordinate",
                        "4/1/2",
                    ])
                ).stdout,
            );
            assert.equal(settleOut.ok, true);
            assert.deepEqual(recordedOutcomes[0], { outcome: "selected", optionId: "accept" });

            const cancelOut = JSON.parse(
                (await execFileAsync(CLI, ["cancel", "--url", url, "--workspace", "1", "--session", "main"])).stdout,
            );
            assert.equal(cancelOut.ok, true);
            assert.deepEqual(cancelledSessions, ["1#main"]);

            const askRo = JSON.parse(
                (
                    await execFileAsync(CLI, [
                        "ask",
                        "--url",
                        url,
                        "--mode",
                        "read-only",
                        "--workspace",
                        "Work",
                        "--session",
                        "ro-check",
                        "Inspect active layout",
                    ])
                ).stdout,
            );
            assert.equal(askRo.ok, true);
            assert.equal(askRo.sessionId, "Work#ro-check");
            assert.equal(askRo.reply, "Read-only summary after rejecting mutation.");
            assert.deepEqual(askRo.rejectedProposals, ["1/1/1"]);
            assert.deepEqual(recordedOutcomes[1], { outcome: "selected", optionId: "reject" });

            const askReview = JSON.parse(
                (
                    await execFileAsync(CLI, [
                        "ask",
                        "--url",
                        url,
                        "--mode",
                        "review",
                        "--workspace",
                        "Work",
                        "--session",
                        "omarchy-setup",
                        "park-for-review",
                    ])
                ).stdout,
            );
            assert.equal(askReview.ok, true);
            assert.equal(askReview.sessionId, "Work#omarchy-setup");
            assert.equal(askReview.status, "requires_action");
            assert.equal(askReview.reply, "Staging Hyprland binding diff.");
        } finally {
            await new Promise((resolve) => server.close(resolve));
        }
    });

    test("QML components bind singleton service, expose open/close, and register ShellIpc ({§bar-widget}, {§proposal-panel}, {§headless-service})", async () => {
        const barQml = await readFile(join(REPO_ROOT, "quickshell/BarWidget.qml"), "utf8");
        const panelQml = await readFile(join(REPO_ROOT, "quickshell/Panel.qml"), "utf8");
        const serviceQml = await readFile(join(REPO_ROOT, "quickshell/Service.qml"), "utf8");

        assert.match(barQml, /serviceFor\("plurnk\.omarchy"\)/);
        assert.doesNotMatch(barQml, /\bProcess\s*\{/);
        assert.match(panelQml, /function open\(payloadJson\)/);
        assert.match(panelQml, /function close\(\)/);
        assert.match(serviceQml, /ShellIpc\s*\{\s*target:\s*"plurnk\.omarchy"/);
    });
});
