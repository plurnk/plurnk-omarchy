// {§skills-conformance} {§crash-handoff} {§usage-telemetry} Hermetic verification of Omarchy skills, crash handoff, and usage telemetry.
import assert from "node:assert/strict";
import { execFile, execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmod, mkdtemp, mkdir, readFile, rm, stat, symlink, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, test } from "node:test";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

const REPO_ROOT = new URL("..", import.meta.url).pathname;
const CLI_PATH = join(REPO_ROOT, "bin/plurnk-omarchy");
const COLLECTOR_PATH = join(REPO_ROOT, "skills/omarchy-agent-usage-plurnk");

const STOCK_SKILLS = [
    "omarchy",
    "omarchy-make-theme",
    "omarchy-make-plugin",
    "omarchy-make-app",
    "omarchy-make-game",
    "omarchy-contribute",
    "omarchy-diagnose-crash",
];

function wsAcceptKey(secKey) {
    return createHash("sha1")
        .update(`${secKey}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`, "ascii")
        .digest("base64");
}

function encodeWsText(obj) {
    const payload = Buffer.from(JSON.stringify(obj), "utf8");
    if (payload.length < 126) {
        return Buffer.concat([Buffer.from([0x81, payload.length]), payload]);
    }
    const header = Buffer.alloc(4);
    header[0] = 0x81;
    header[1] = 126;
    header.writeUInt16BE(payload.length, 2);
    return Buffer.concat([header, payload]);
}

function decodeWsFrames(buffer, onJson) {
    let offset = 0;
    while (offset + 2 <= buffer.length) {
        const b0 = buffer[offset];
        const b1 = buffer[offset + 1];
        const opcode = b0 & 0x0f;
        const masked = (b1 & 0x80) !== 0;
        let len = b1 & 0x7f;
        let hdr = 2;
        if (len === 126) {
            if (offset + 4 > buffer.length) break;
            len = buffer.readUInt16BE(offset + 2);
            hdr = 4;
        } else if (len === 127) {
            if (offset + 10 > buffer.length) break;
            len = Number(buffer.readBigUInt64BE(offset + 2));
            hdr = 10;
        }
        const total = hdr + (masked ? 4 : 0) + len;
        if (offset + total > buffer.length) break;
        const maskStart = offset + hdr;
        const dataStart = maskStart + (masked ? 4 : 0);
        const payload = Buffer.from(buffer.subarray(dataStart, dataStart + len));
        if (masked) {
            for (let i = 0; i < payload.length; i += 1) {
                payload[i] ^= buffer[maskStart + (i % 4)];
            }
        }
        offset += total;
        if (opcode === 0x8) {
            onJson({ __wsClose: true });
        } else if (opcode === 0x1) {
            onJson(JSON.parse(payload.toString("utf8")));
        }
    }
    return buffer.subarray(offset);
}

describe("Omarchy workflows: skills conformance, crash handoff, and usage telemetry ({§skills-conformance}, {§crash-handoff}, {§usage-telemetry})", () => {
    test("validates all 7 stock Omarchy skills across installer symlinks and rejects outward symlink escapes ({§skills-conformance})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-skills-"));
        try {
            const upstreamSkills = join(sandbox, "usr-share-omarchy/default/agents/skills");
            const linkedSkills = join(sandbox, "home/.agents/skills");
            const plurnkConfig = join(sandbox, "home/.config/plurnk");
            await mkdir(upstreamSkills, { recursive: true });
            await mkdir(linkedSkills, { recursive: true });
            await mkdir(join(plurnkConfig, "conf.d"), { recursive: true });

            await writeFile(
                join(plurnkConfig, "conf.d/10-omarchy-desktop.conf"),
                [
                    "# Managed by plurnk-omarchy",
                    "PLURNK_SERVICE_UPDATEABLE=0",
                    "PLURNK_SERVICE_EXEC_ENV_INCLUDE=OMARCHY_PATH,WAYLAND_DISPLAY,DISPLAY,DBUS_SESSION_BUS_ADDRESS,HYPRLAND_INSTANCE_SIGNATURE,XDG_CURRENT_DESKTOP,XDG_SESSION_TYPE",
                    "",
                ].join("\n"),
                { mode: 0o600 },
            );

            for (const name of STOCK_SKILLS) {
                const srcDir = join(upstreamSkills, name);
                await mkdir(srcDir, { recursive: true });
                await writeFile(
                    join(srcDir, "SKILL.md"),
                    [
                        "---",
                        `name: ${name}`,
                        "description: >",
                        `  Stock Omarchy workflow skill for ${name} verified over Plurnk skill:// discovery.`,
                        "---",
                        "",
                        `# ${name}`,
                        "",
                    ].join("\n"),
                );
                await writeFile(join(srcDir, "reference.md"), "# Supporting guide\n");
                await symlink(srcDir, join(linkedSkills, name));
            }

            const okRaw = execFileSync(
                CLI_PATH,
                [
                    "skills",
                    "check",
                    "--skills-dir",
                    linkedSkills,
                    "--plurnk-config-dir",
                    plurnkConfig,
                    "--require-desktop-conf",
                    "--json",
                ],
                { encoding: "utf8" },
            );
            const okReport = JSON.parse(okRaw);
            assert.equal(okReport.ok, true);
            assert.equal(okReport.checkedCount, 7);
            assert.equal(okReport.validCount, 7);
            assert.deepEqual(okReport.desktopConf.missingVars, []);

            // Inject outward symlink escape + frontmatter mismatch -> must fail
            const outsideSecret = join(sandbox, "outside.txt");
            await writeFile(outsideSecret, "outside");
            await symlink(outsideSecret, join(upstreamSkills, "omarchy-make-game/escape.txt"));
            await writeFile(
                join(upstreamSkills, "omarchy-make-app/SKILL.md"),
                "---\nname: wrong-name\ndescription: mismatch\n---\n",
            );

            let failedReport = null;
            try {
                execFileSync(
                    CLI_PATH,
                    ["skills", "check", "--skills-dir", linkedSkills, "--json"],
                    { encoding: "utf8" },
                );
                assert.fail("Expected skills check to fail on outward symlink and name mismatch");
            } catch (err) {
                failedReport = JSON.parse(err.stdout);
            }
            assert.equal(failedReport.ok, false);
            const gameSkill = failedReport.skills.find((s) => s.name === "omarchy-make-game");
            assert.equal(gameSkill.valid, false);
            assert.ok(gameSkill.errors.some((e) => e.includes("Outward file symlink escapes skill root")));
            const appSkill = failedReport.skills.find((s) => s.name === "omarchy-make-app");
            assert.equal(appSkill.valid, false);
            assert.ok(appSkill.errors.some((e) => e.includes("does not match directory")));
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });

    test("bridges coredumpctl crash metadata into a 202-gated Plurnk session with share instructions ({§crash-handoff})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-crash-"));
        let acpServer = null;
        const openSockets = new Set();
        try {
            const dumpFile = join(sandbox, "coredump.txt");
            await writeFile(
                dumpFile,
                [
                    "           PID: 1516893 (waybar)",
                    "           UID: 1000 (hyzen)",
                    "        Signal: 11 (SEGV)",
                    "     Timestamp: Sun 2026-12-06 21:14:02 EST",
                    "  Command Line: /usr/bin/waybar -c /home/hyzen/.config/waybar/config",
                    "    Executable: /usr/bin/waybar",
                    "          Unit: waybar.service",
                    "       Message: Process 1516893 (waybar) of user 1000 dumped core.",
                    "",
                    "                Stack trace of thread 1516893:",
                    "                #0  0x00007f9c12345678 n/a (libgtk-3.so.0 + 0x145678)",
                    "                #1  0x000055a198765432 main (/usr/bin/waybar + 0x25432)",
                    "",
                ].join("\n"),
            );

            const dryRaw = execFileSync(
                CLI_PATH,
                ["crash", "--coredump-file", dumpFile, "--dry-run", "--json"],
                { encoding: "utf8" },
            );
            const dry = JSON.parse(dryRaw);
            assert.equal(dry.ok, true);
            assert.equal(dry.pid, "1516893");
            assert.equal(dry.comm, "waybar");
            assert.equal(dry.exe, "/usr/bin/waybar");
            assert.equal(dry.session, "crash-waybar-1516893");
            assert.match(dry.session, /^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$/);
            assert.equal(dry.proposalPolicy, "review");
            assert.equal(dry.skillUri, "skill://omarchy-diagnose-crash/SKILL.md");
            assert.equal(dry.shareCommand, "plurnk share --session crash-waybar-1516893 --format digest-tar");
            assert.match(dry.prompt, /libgtk-3\.so\.0/);
            assert.match(dry.prompt, /skill:\/\/omarchy-diagnose-crash\/SKILL\.md/);

            // Verify --headless dispatches over /acp with proposalPolicy: "review"
            const receivedRequests = [];
            acpServer = createServer();
            acpServer.on("upgrade", (req, socket) => {
                openSockets.add(socket);
                socket.on("close", () => openSockets.delete(socket));
                const accept = wsAcceptKey(req.headers["sec-websocket-key"]);
                socket.write(
                    [
                        "HTTP/1.1 101 Switching Protocols",
                        "Upgrade: websocket",
                        "Connection: Upgrade",
                        `Sec-WebSocket-Accept: ${accept}`,
                        "\r\n",
                    ].join("\r\n"),
                );
                let buf = Buffer.alloc(0);
                socket.on("data", (chunk) => {
                    buf = Buffer.concat([buf, chunk]);
                    buf = decodeWsFrames(buf, (msg) => {
                        if (msg.__wsClose) {
                            socket.end();
                            return;
                        }
                        receivedRequests.push(msg);
                        if (msg.method === "initialize") {
                            socket.write(encodeWsText({ jsonrpc: "2.0", id: msg.id, result: { protocolVersion: 2 } }));
                        } else if (msg.method === "session/new") {
                            socket.write(
                                encodeWsText({
                                    jsonrpc: "2.0",
                                    id: msg.id,
                                    result: { sessionId: "1#crash-waybar-1516893" },
                                }),
                            );
                        } else if (msg.method === "session/prompt") {
                            socket.write(
                                encodeWsText({
                                    jsonrpc: "2.0",
                                    method: "session/update",
                                    params: {
                                        sessionId: "1#crash-waybar-1516893",
                                        update: { sessionUpdate: "state_update", state: "requires_action" },
                                    },
                                }),
                            );
                        }
                    });
                });
            });
            await new Promise((resolve) => acpServer.listen(0, "127.0.0.1", resolve));
            const { port } = acpServer.address();

            const { stdout: headlessRaw } = await execFileAsync(
                CLI_PATH,
                [
                    "crash",
                    "--coredump-file",
                    dumpFile,
                    "--headless",
                    "--url",
                    `http://127.0.0.1:${port}`,
                    "--json",
                ],
                { encoding: "utf8" },
            );
            const headless = JSON.parse(headlessRaw);
            assert.equal(headless.ok, true);
            assert.equal(headless.status, "requires_action");
            assert.equal(headless.mode, "review");
            const promptReq = receivedRequests.find((r) => r.method === "session/prompt");
            assert.equal(promptReq.params._meta.plurnk.proposalPolicy, "review");
        } finally {
            for (const sock of openSockets) sock.destroy();
            if (acpServer) await new Promise((resolve) => acpServer.close(resolve));
            await rm(sandbox, { recursive: true, force: true });
        }
    });

    test("projects ServiceUsageStatus into Omarchy schemaVersion 1 usage record with 30-day spend and cache reuse ({§usage-telemetry})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-usage-"));
        try {
            const usageDir = join(sandbox, "state/omarchy/agents/usage");
            const cacheDir = join(sandbox, "cache/omarchy/agent-usage");
            const plurnkDataDir = join(sandbox, "data/plurnk");
            const binDir = join(sandbox, "bin");
            const callsLog = join(sandbox, "calls.log");
            await mkdir(plurnkDataDir, { recursive: true });
            await mkdir(binDir, { recursive: true });

            const env = {
                ...process.env,
                XDG_STATE_HOME: join(sandbox, "state"),
                XDG_CACHE_HOME: join(sandbox, "cache"),
                XDG_DATA_HOME: join(sandbox, "data"),
                PATH: `${binDir}:${process.env.PATH}`,
            };

            // 1. Unused machine (no plurnk.db) -> ready: false, zeroed counters, no spend
            const unusedRaw = execFileSync(COLLECTOR_PATH, [], { env, encoding: "utf8" });
            const unusedRec = JSON.parse(unusedRaw);
            assert.equal(unusedRec.schemaVersion, 1);
            assert.equal(unusedRec.id, "plurnk");
            assert.equal(unusedRec.name, "Plurnk");
            assert.equal(unusedRec.ready, false);
            assert.equal(unusedRec.hasLocalStats, false);
            assert.equal(unusedRec.todayTotalTokens, 0);
            assert.equal(unusedRec.recentDays.length, 7);
            assert.equal(unusedRec.spend, undefined);

            // 2. Active Plurnk journal via offline plurnk-service usage --days=30 --json
            await writeFile(join(plurnkDataDir, "plurnk.db"), "sqlite-placeholder");
            const days = [];
            const baseDate = new Date("2026-12-06T00:00:00Z");
            for (let offset = 29; offset >= 0; offset -= 1) {
                const d = new Date(baseDate.getTime() - offset * 86_400_000).toISOString().slice(0, 10);
                const isToday = offset === 0;
                const isYesterday = offset === 1;
                days.push({
                    date: d,
                    requests: isToday ? 4 : isYesterday ? 2 : 0,
                    prompts: isToday ? 3 : isYesterday ? 1 : 0,
                    sessions: isToday ? 2 : isYesterday ? 1 : 0,
                    usage: null,
                    knownUsage: {
                        inputTokens: isToday ? 10_000 : isYesterday ? 4_000 : 0,
                        outputTokens: isToday ? 2_500 : isYesterday ? 1_000 : 0,
                        totalTokens: isToday ? 12_500 : isYesterday ? 5_000 : 0,
                    },
                    costUsd: null,
                    knownCostUsd: isToday ? "0.0825" : isYesterday ? "0.031" : "0",
                });
            }
            const fixturePath = join(sandbox, "service-usage.json");
            await writeFile(
                fixturePath,
                JSON.stringify({
                    workspace: null,
                    windowDays: 30,
                    timeZone: "America/New_York",
                    from: days[0].date,
                    through: "2026-12-06",
                    measuredAt: "2026-12-06T22:00:00.000Z",
                    lifetime: {
                        requests: 6,
                        prompts: 4,
                        sessions: 3,
                        activeDays: 2,
                        usage: null,
                        knownUsage: { inputTokens: 14_000, outputTokens: 3_500, totalTokens: 17_500 },
                        costUsd: null,
                        knownCostUsd: "0.1135",
                    },
                    window: {
                        requests: 6,
                        prompts: 4,
                        sessions: 3,
                        activeDays: 2,
                        usage: null,
                        knownUsage: { inputTokens: 14_000, outputTokens: 3_500, totalTokens: 17_500 },
                        costUsd: null,
                        knownCostUsd: "0.1135",
                    },
                    days,
                    models: [
                        {
                            provider: "anthropic",
                            model: "claude-sonnet-4-6",
                            requests: 4,
                            prompts: 3,
                            todayTokens: 12_500,
                            usage: {
                                inputTokens: 10_000,
                                outputTokens: 2_500,
                                totalTokens: 12_500,
                                inputTokenDetails: {
                                    noCacheTokens: 2_000,
                                    cacheReadTokens: 7_000,
                                    cacheWriteTokens: 1_000,
                                },
                                outputTokenDetails: { textTokens: 1_500, reasoningTokens: 1_000 },
                            },
                            knownUsage: { inputTokens: 10_000, outputTokens: 2_500, totalTokens: 12_500 },
                            costUsd: "0.0825",
                            knownCostUsd: "0.0825",
                        },
                        {
                            provider: "omarchy-local",
                            model: "inkling-2-mini-llamacpp",
                            requests: 2,
                            prompts: 1,
                            todayTokens: 0,
                            usage: null,
                            knownUsage: { inputTokens: 4_000, outputTokens: 1_000, totalTokens: 5_000 },
                            costUsd: null,
                            knownCostUsd: "0.031",
                        },
                    ],
                }),
            );

            const mockSvc = join(binDir, "plurnk-service");
            await writeFile(
                mockSvc,
                `#!/usr/bin/env bash\nprintf '%s\\n' "$*" >>"${callsLog}"\ncat "${fixturePath}"\n`,
            );
            await chmod(mockSvc, 0o755);

            const syncRaw = execFileSync(CLI_PATH, ["usage", "sync", "--json"], { env, encoding: "utf8" });
            const rec = JSON.parse(syncRaw);
            assert.equal(rec.schemaVersion, 1);
            assert.equal(rec.id, "plurnk");
            assert.equal(rec.name, "Plurnk");
            assert.equal(rec.ready, true);
            assert.equal(rec.hasLocalStats, true);
            assert.equal(rec.hasPromptStats, true);
            assert.equal(rec.todayPrompts, 3);
            assert.equal(rec.todaySessions, 2);
            assert.equal(rec.todayTotalTokens, 12_500);
            assert.deepEqual(rec.todayTokensByModel, { "anthropic/claude-sonnet-4-6": 12_500 });
            assert.equal(rec.totalPrompts, 4);
            assert.equal(rec.totalSessions, 3);
            assert.equal(rec.activeDays, 2);
            assert.deepEqual(rec.activeDates, ["2026-12-05", "2026-12-06"]);
            assert.equal(rec.recentDays.length, 7);
            assert.deepEqual(rec.recentDays.at(-1), { date: "2026-12-06", messageCount: 12_500 });

            // Verify uncached + cacheRead + cacheWrite + output == totalTokens
            const sonnetBucket = rec.modelUsage["anthropic/claude-sonnet-4-6"];
            assert.deepEqual(sonnetBucket, {
                inputTokens: 2_000,
                outputTokens: 2_500,
                cacheReadInputTokens: 7_000,
                cacheCreationInputTokens: 1_000,
            });
            assert.equal(
                sonnetBucket.inputTokens +
                    sonnetBucket.outputTokens +
                    sonnetBucket.cacheReadInputTokens +
                    sonnetBucket.cacheCreationInputTokens,
                12_500,
            );

            // Verify 30-day spend chart
            assert.equal(rec.spend.currency, "USD");
            assert.equal(rec.spend.days.length, 30);
            assert.equal(rec.spend.amount, 0.1135);
            assert.equal(rec.spend.estimated, true);
            assert.equal(rec.spend.through, "2026-12-06");

            const writtenPath = join(usageDir, "plurnk.json");
            const st = await stat(writtenPath);
            assert.equal(st.mode & 0o777, 0o644);

            // Second call within 20s reuses scan cache without invoking plurnk-service again; --force bypasses cache
            execFileSync(COLLECTOR_PATH, ["--limits-only"], { env, encoding: "utf8" });
            assert.equal((await readFile(callsLog, "utf8")).trim().split("\n").length, 1);

            execFileSync(COLLECTOR_PATH, ["--force"], { env, encoding: "utf8" });
            assert.equal((await readFile(callsLog, "utf8")).trim().split("\n").length, 2);
            assert.ok(await stat(join(cacheDir, "plurnk-scan.json")));
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });
});
