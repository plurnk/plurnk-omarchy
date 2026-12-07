// {§local-models} Hermetic verification of Omarchy local & tailnet model synchronization.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { chmod, mkdtemp, mkdir, readFile, rm, stat, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, test } from "node:test";
import { parseEnv } from "node:util";

const REPO_ROOT = new URL("..", import.meta.url).pathname;
const CLI_PATH = join(REPO_ROOT, "bin/plurnk-omarchy");
const SYNC_SCRIPT = join(REPO_ROOT, "models/sync_models.py");

describe("Omarchy local & tailnet models integration ({§local-models})", () => {
    test("synchronizes multi-port local recipes, paired tailnet peers, and hardware profiles without leaking secrets ({§local-models})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-models-"));
        const secretLocal = "SECRET_CANARY_LOCAL_9f8a7b6c5d";
        const secretPeer = "SECRET_CANARY_PEER_1a2b3c4d5e";
        try {
            const stateDir = join(sandbox, "state/omarchy/agent-local");
            const configDir = join(sandbox, "config/omarchy/agent-local");
            const plurnkConfigDir = join(sandbox, "config/plurnk");
            const plurnkDataDir = join(sandbox, "data/plurnk");

            await mkdir(join(stateDir, "models"), { recursive: true });
            await mkdir(join(configDir, "remotes"), { recursive: true });
            await mkdir(plurnkConfigDir, { recursive: true });
            await mkdir(plurnkDataDir, { recursive: true });

            await writeFile(join(configDir, "key"), `${secretLocal}\n`, { mode: 0o600 });
            await writeFile(
                join(stateDir, "status.json"),
                JSON.stringify({
                    last: "inkling-2-mini-llamacpp",
                    best: "qwen4-35b-a3b-gufo",
                    models: {
                        "inkling-2-mini-llamacpp": {
                            recipe: "inkling-2-mini-llamacpp",
                            name: "Inkling 2 Mini",
                            vendor: "thinkingmachines",
                            kind: "text",
                            runtime: "llamacpp-inkling2",
                            ctx: 131072,
                            unit: "active",
                            port: 11435,
                            endpoint: "http://127.0.0.1:11435/v1",
                        },
                        "qwen4-35b-a3b-gufo": {
                            recipe: "qwen4-35b-a3b-gufo",
                            name: "Qwen4 35B-A3B",
                            vendor: "qwen",
                            kind: "text",
                            runtime: "gufo",
                            ctx: 262144,
                            unit: "inactive",
                            port: 11436,
                            endpoint: "http://127.0.0.1:11436/v1",
                        },
                        "flux2-klein-4b-sdcpp": {
                            recipe: "flux2-klein-4b-sdcpp",
                            name: "FLUX.2 klein",
                            kind: "image",
                            runtime: "sdcpp",
                            ctx: null,
                            unit: "active",
                            port: 11437,
                            endpoint: "http://127.0.0.1:11437/v1",
                        },
                        "qwen3.8-flash-next-tensorfold": {
                            recipe: "qwen3.8-flash-next-tensorfold",
                            name: "Qwen3.8 Flash Next",
                            kind: "text",
                            runtime: "tensorfold",
                            ctx: 262144,
                            unit: "installing",
                            port: 11438,
                            endpoint: "http://127.0.0.1:11438/v1",
                        },
                    },
                }),
            );

            await writeFile(
                join(configDir, "remotes/spark.json"),
                JSON.stringify({
                    host: "spark",
                    dns: "spark.tailnet.ts.net",
                    disconnected: ["retired-model-gufo"],
                }),
                { mode: 0o600 },
            );
            await writeFile(join(configDir, "remotes/spark.key"), `${secretPeer}\n`, { mode: 0o600 });

            // Incomplete peer with missing .key must be suppressed from 50-omarchy-models.conf
            await writeFile(
                join(configDir, "remotes/unkeyed.json"),
                JSON.stringify({
                    host: "unkeyed",
                    dns: "unkeyed.tailnet.ts.net",
                }),
                { mode: 0o600 },
            );

            await writeFile(
                join(stateDir, "network.json"),
                JSON.stringify({
                    hosts: { spark: { online: true }, unkeyed: { online: true } },
                    models: {
                        "spark/deepseek-v4.1-flash-tensorfold-pair": {
                            id: "spark/deepseek-v4.1-flash-tensorfold-pair",
                            host: "spark",
                            dns: "spark.tailnet.ts.net",
                            recipe: "deepseek-v4.1-flash-tensorfold-pair",
                            name: "DeepSeek V4.1 Flash",
                            kind: "text",
                            runtime: "tensorfold-dsv41-pair",
                            ctx: 262144,
                            unit: "active",
                            paired: true,
                            endpoint: "https://spark.tailnet.ts.net/local-ai/deepseek-v4.1-flash-tensorfold-pair/v1",
                            offline: "",
                        },
                        "spark/retired-model-gufo": {
                            id: "spark/retired-model-gufo",
                            host: "spark",
                            dns: "spark.tailnet.ts.net",
                            recipe: "retired-model-gufo",
                            kind: "text",
                            runtime: "gufo",
                            ctx: 131072,
                            unit: "active",
                            paired: true,
                            endpoint: "https://spark.tailnet.ts.net/local-ai/retired-model-gufo/v1",
                            offline: "",
                        },
                        "unkeyed/inkling-2-mini-gufo": {
                            id: "unkeyed/inkling-2-mini-gufo",
                            host: "unkeyed",
                            dns: "unkeyed.tailnet.ts.net",
                            recipe: "inkling-2-mini-gufo",
                            kind: "text",
                            runtime: "gufo",
                            ctx: 131072,
                            unit: "active",
                            paired: true,
                            endpoint: "https://unkeyed.tailnet.ts.net/local-ai/inkling-2-mini-gufo/v1",
                            offline: "",
                        },
                    },
                }),
            );

            const syncOut = execFileSync(
                "python3",
                [
                    "-B",
                    SYNC_SCRIPT,
                    "sync",
                    "--state-dir",
                    stateDir,
                    "--config-dir",
                    configDir,
                    "--plurnk-config-dir",
                    plurnkConfigDir,
                    "--plurnk-data-dir",
                    plurnkDataDir,
                    "--json",
                ],
                { encoding: "utf8" },
            );
            const syncRes = JSON.parse(syncOut);
            assert.equal(syncRes.ok, true);
            assert.equal(syncRes.changed, true);
            assert.equal(syncRes.reloaded, false);
            assert.equal(syncRes.localCount, 2);
            assert.equal(syncRes.remoteCount, 1);

            const confPath = join(plurnkConfigDir, "conf.d/50-omarchy-models.conf");
            const confStat = await stat(confPath);
            assert.equal(confStat.mode & 0o777, 0o600);

            const confRaw = await readFile(confPath, "utf8");
            assert.ok(!confRaw.includes(secretLocal));
            assert.ok(!confRaw.includes(secretPeer));
            assert.ok(!syncOut.includes(secretLocal));
            assert.ok(!syncOut.includes(secretPeer));

            const env = parseEnv(confRaw);
            for (const key of Object.keys(env)) {
                assert.match(key, /^[A-Za-z_][A-Za-z0-9_]*$/);
            }
            // Never clobber global PLURNK_MODEL
            assert.equal(env.PLURNK_MODEL, undefined);

            // Local provider + multi-port endpoints + tuning profiles
            assert.equal(env.PLURNK_PROVIDERS_PROVIDER_OMARCHY_LOCAL_ADAPTER, "openai-compatible");
            assert.equal(env.PLURNK_PROVIDERS_PROVIDER_OMARCHY_LOCAL_BASE_URL, "http://127.0.0.1:11435/v1");
            assert.equal(env.PLURNK_PROVIDERS_PROVIDER_OMARCHY_LOCAL_API_KEY_FILE, join(configDir, "key"));

            const inklingAlias = "local_inkling_2_mini_llamacpp";
            assert.equal(env[`PLURNK_MODEL_${inklingAlias}`], "omarchy-local/inkling-2-mini-llamacpp");
            assert.equal(env[`PLURNK_BASEURL_${inklingAlias}`], "http://127.0.0.1:11435/v1");
            assert.equal(env[`PLURNK_PROVIDERS_LLAMA_SERVER_${inklingAlias}`], "1");
            assert.equal(env[`PLURNK_PROVIDERS_MAX_CONCURRENCY_${inklingAlias}`], "1");
            assert.equal(env[`PLURNK_PROVIDERS_CONTEXT_WINDOW_${inklingAlias}`], "131072");

            const qwenAlias = "local_qwen4_35b_a3b_gufo";
            assert.equal(env[`PLURNK_MODEL_${qwenAlias}`], "omarchy-local/qwen4-35b-a3b-gufo");
            assert.equal(env[`PLURNK_BASEURL_${qwenAlias}`], "http://127.0.0.1:11436/v1");
            assert.equal(env[`PLURNK_PROVIDERS_LLAMA_SERVER_${qwenAlias}`], undefined);
            assert.equal(env[`PLURNK_PROVIDERS_MAX_CONCURRENCY_${qwenAlias}`], "1");
            assert.equal(env[`PLURNK_PROVIDERS_CONTEXT_WINDOW_${qwenAlias}`], "262144");
            assert.equal(env[`PLURNK_PROVIDERS_REASONING_EFFORTS_${qwenAlias}`], "low,high,xhigh");

            // Excluded non-text and installing models
            assert.ok(!Object.values(env).some((v) => String(v).includes("flux2-klein")));
            assert.ok(!Object.values(env).some((v) => String(v).includes("qwen3.8-flash-next")));

            // Convenience aliases reference leaf aliases cleanly
            assert.equal(env.PLURNK_MODEL_local, inklingAlias);
            assert.equal(env.PLURNK_MODEL_omarchy, inklingAlias);

            // Paired tailnet spark provider (4-lane tensorfold-pair, disconnected filtered, unkeyed suppressed)
            assert.equal(env.PLURNK_PROVIDERS_PROVIDER_OMARCHY_PEER_SPARK_ADAPTER, "openai-compatible");
            assert.equal(env.PLURNK_PROVIDERS_PROVIDER_OMARCHY_PEER_SPARK_API_KEY_FILE, join(configDir, "remotes/spark.key"));
            const dsAlias = "peer_spark_deepseek_v4_1_flash_tensorfold_pair";
            assert.equal(env[`PLURNK_MODEL_${dsAlias}`], "omarchy-peer-spark/deepseek-v4.1-flash-tensorfold-pair");
            assert.equal(
                env[`PLURNK_BASEURL_${dsAlias}`],
                "https://spark.tailnet.ts.net/local-ai/deepseek-v4.1-flash-tensorfold-pair/v1",
            );
            assert.equal(env[`PLURNK_PROVIDERS_MAX_CONCURRENCY_${dsAlias}`], "4");
            assert.equal(env.PLURNK_MODEL_peer_spark, dsAlias);
            assert.ok(!Object.values(env).some((v) => String(v).includes("retired-model")));
            assert.equal(env.PLURNK_PROVIDERS_PROVIDER_OMARCHY_PEER_UNKEYED_ADAPTER, undefined);

            // Status JSON + human output surface paused/stopped & unkeyed diagnostics without secrets
            const statusJsonRaw = execFileSync(
                CLI_PATH,
                [
                    "models",
                    "status",
                    "--state-dir",
                    stateDir,
                    "--config-dir",
                    configDir,
                    "--plurnk-config-dir",
                    plurnkConfigDir,
                    "--json",
                ],
                { encoding: "utf8" },
            );
            assert.ok(!statusJsonRaw.includes(secretLocal));
            assert.ok(!statusJsonRaw.includes(secretPeer));
            const statusObj = JSON.parse(statusJsonRaw);
            const qwenStatus = statusObj.localModels.find((m) => m.recipe === "qwen4-35b-a3b-gufo");
            assert.equal(qwenStatus.state, "stopped");
            assert.match(qwenStatus.diagnostic, /Paused in Omarchy Models/);
            const installingStatus = statusObj.localModels.find((m) => m.recipe === "qwen3.8-flash-next-tensorfold");
            assert.equal(installingStatus.state, "installing");
            assert.equal(installingStatus.configured, false);
            const unkeyedStatus = statusObj.remoteModels.find((m) => m.host === "unkeyed");
            assert.equal(unkeyedStatus.credentialReady, false);
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });

    test("promotes active peer when local models are paused, preserves hibernation, and cleans up when empty ({§local-models})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-models-reload-"));
        try {
            const stateDir = join(sandbox, "state");
            const configDir = join(sandbox, "config");
            const plurnkConfigDir = join(sandbox, "plurnk-config");
            const plurnkDataDir = join(sandbox, "plurnk-data");
            const binDir = join(sandbox, "bin");
            const reloadLog = join(sandbox, "reload.log");

            await mkdir(stateDir, { recursive: true });
            await mkdir(join(configDir, "remotes"), { recursive: true });
            await mkdir(plurnkConfigDir, { recursive: true });
            await mkdir(plurnkDataDir, { recursive: true });
            await mkdir(binDir, { recursive: true });

            const mockService = join(binDir, "plurnk-service");
            await writeFile(
                mockService,
                `#!/usr/bin/env bash\nprintf '%s\\n' "$*" >>"${reloadLog}"\n`,
            );
            await chmod(mockService, 0o755);

            await writeFile(join(configDir, "key"), "local-token\n", { mode: 0o600 });
            await writeFile(
                join(configDir, "remotes/spark.json"),
                JSON.stringify({ host: "spark", dns: "spark.tailnet.ts.net", keyless: true, models: ["qwen3.8-flash-next-tensorfold"] }),
                { mode: 0o600 },
            );
            await writeFile(
                join(stateDir, "network.json"),
                JSON.stringify({
                    hosts: { spark: { online: true } },
                    models: {
                        "spark/qwen3.8-flash-next-tensorfold": {
                            host: "spark",
                            dns: "spark.tailnet.ts.net",
                            recipe: "qwen3.8-flash-next-tensorfold",
                            kind: "text",
                            runtime: "tensorfold",
                            ctx: 262144,
                            unit: "active",
                            endpoint: "https://spark.tailnet.ts.net/local-ai/qwen3.8-flash-next-tensorfold/v1",
                        },
                    },
                }),
            );
            await writeFile(
                join(stateDir, "status.json"),
                JSON.stringify({
                    last: "inkling-2-mini-llamacpp",
                    models: {
                        "inkling-2-mini-llamacpp": {
                            recipe: "inkling-2-mini-llamacpp",
                            kind: "text",
                            runtime: "llamacpp-inkling2",
                            ctx: 131072,
                            unit: "inactive",
                            port: 11435,
                            endpoint: "http://127.0.0.1:11435/v1",
                        },
                    },
                }),
            );

            const envWithBin = { ...process.env, PATH: `${binDir}:${process.env.PATH}` };

            // 1. Hibernated (no lockfile): must NOT reload
            execFileSync(
                CLI_PATH,
                [
                    "models",
                    "sync",
                    "--state-dir",
                    stateDir,
                    "--config-dir",
                    configDir,
                    "--plurnk-config-dir",
                    plurnkConfigDir,
                    "--plurnk-data-dir",
                    plurnkDataDir,
                ],
                { env: envWithBin },
            );
            await assert.rejects(() => stat(reloadLog));

            const confPath = join(plurnkConfigDir, "conf.d/50-omarchy-models.conf");
            const parsed = parseEnv(await readFile(confPath, "utf8"));
            // Local model is paused -> PLURNK_MODEL_omarchy promotes active tailnet peer!
            assert.equal(parsed.PLURNK_MODEL_local, "local_inkling_2_mini_llamacpp");
            assert.equal(parsed.PLURNK_MODEL_omarchy, "peer_spark_qwen3_8_flash_next_tensorfold");

            // 2. Rejects symlinked local key file safely
            await rm(join(configDir, "key"));
            await symlink(join(stateDir, "status.json"), join(configDir, "key"));
            execFileSync(
                CLI_PATH,
                [
                    "models",
                    "sync",
                    "--state-dir",
                    stateDir,
                    "--config-dir",
                    configDir,
                    "--plurnk-config-dir",
                    plurnkConfigDir,
                    "--plurnk-data-dir",
                    plurnkDataDir,
                ],
                { env: envWithBin },
            );
            const afterBadKey = parseEnv(await readFile(confPath, "utf8"));
            assert.equal(afterBadKey.PLURNK_PROVIDERS_PROVIDER_OMARCHY_LOCAL_ADAPTER, undefined);
            assert.equal(afterBadKey.PLURNK_PROVIDERS_PROVIDER_OMARCHY_PEER_SPARK_ADAPTER, "openai-compatible");

            // 3. Live daemon lock: triggers reload ONLY when conf changes
            await writeFile(join(plurnkDataDir, "plurnk.db.lock"), JSON.stringify({ pid: process.pid }));
            // Unchanged run -> no reload
            execFileSync(
                CLI_PATH,
                [
                    "models",
                    "sync",
                    "--state-dir",
                    stateDir,
                    "--config-dir",
                    configDir,
                    "--plurnk-config-dir",
                    plurnkConfigDir,
                    "--plurnk-data-dir",
                    plurnkDataDir,
                ],
                { env: envWithBin },
            );
            await assert.rejects(() => stat(reloadLog));

            // Remove all models -> removes 50-omarchy-models.conf and reloads once
            await rm(join(configDir, "remotes/spark.json"));
            execFileSync(
                CLI_PATH,
                [
                    "models",
                    "sync",
                    "--state-dir",
                    stateDir,
                    "--config-dir",
                    configDir,
                    "--plurnk-config-dir",
                    plurnkConfigDir,
                    "--plurnk-data-dir",
                    plurnkDataDir,
                ],
                { env: envWithBin },
            );
            await assert.rejects(() => stat(confPath));
            const reloads = (await readFile(reloadLog, "utf8")).trim().split("\n");
            assert.deepEqual(reloads, ["reload"]);
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });
});
