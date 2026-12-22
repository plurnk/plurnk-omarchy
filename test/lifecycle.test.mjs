// {§packaging-lifecycle} {§agent-launcher} Hermetic tests for bin/plurnk-omarchy install/uninstall/status/launch/web.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { chmod, cp, lstat, mkdtemp, mkdir, readFile, readlink, rm, stat, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, test } from "node:test";
import { createHash } from "node:crypto";
import { renderAurPlurnkBinSrcinfo, updatePkgbuildSource, verifyTarballIntegrity } from "../scripts/update-pkgbuilds.mjs";
import { validatePluginFolder } from "../scripts/validate-plugin.mjs";

const REPO_ROOT = new URL("..", import.meta.url).pathname;
const CLI = join(REPO_ROOT, "bin/plurnk-omarchy");

const makeFakeBin = async (dir, name, body) => {
    const file = join(dir, name);
    await writeFile(file, `#!/usr/bin/env bash\nset -euo pipefail\n${body}\n`);
    await chmod(file, 0o755);
};

describe("plurnk-omarchy lifecycle and launcher CLI ({§packaging-lifecycle}, {§agent-launcher})", () => {
    test("installs and uninstalls socket units, 0600 env.d, window rules, and plugin without clobbering user files ({§packaging-lifecycle})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-cli-"));
        try {
            const home = join(sandbox, "home");
            const configHome = join(home, ".config");
            const dataHome = join(home, ".local/share");
            const stateHome = join(home, ".local/state");
            const binDir = join(sandbox, "bin");
            const unitDir = join(sandbox, "units");
            await mkdir(binDir, { recursive: true });
            await mkdir(unitDir, { recursive: true });
            await mkdir(configHome, { recursive: true });
            await mkdir(dataHome, { recursive: true });
            await mkdir(stateHome, { recursive: true });

            // Pre-existing active theme icon symlink in hicolor must NOT be overwritten by fallback seeding.
            const currentIconsDir = join(stateHome, "omarchy/current/icons");
            const hicolorAppsDir = join(dataHome, "icons/hicolor/scalable/apps");
            await mkdir(currentIconsDir, { recursive: true });
            await mkdir(hicolorAppsDir, { recursive: true });
            await writeFile(join(currentIconsDir, "plurnk.svg"), "<svg>active-theme</svg>\n");
            await symlink(join(currentIconsDir, "plurnk.svg"), join(hicolorAppsDir, "plurnk.svg"));

            await makeFakeBin(binDir, "plurnk", 'printf "plurnk %s\\n" "$*"');
            await makeFakeBin(binDir, "plurnk-service", 'printf "plurnk-service %s\\n" "$*"');
            await writeFile(join(unitDir, "plurnk.service"), "[Unit]\nDescription=Plurnk\n[Service]\nExecStart=/usr/bin/env plurnk-service start\n");
            await writeFile(join(unitDir, "plurnk.socket"), "[Socket]\nListenStream=127.0.0.1:1066\n");

            // Pre-existing user-owned menu extension must NOT be overwritten without --force.
            const menuPath = join(configHome, "omarchy/extensions/omarchy-menu.jsonc");
            await mkdir(join(configHome, "omarchy/extensions"), { recursive: true });
            await writeFile(menuPath, '// Custom user menu\n{"custom": {"label": "KeepMe"}}\n');

            const env = {
                ...process.env,
                HOME: home,
                XDG_CONFIG_HOME: configHome,
                XDG_DATA_HOME: dataHome,
                XDG_STATE_HOME: stateHome,
                PLURNK_SERVICE_UNIT_DIR: unitDir,
                PATH: `${binDir}:${process.env.PATH ?? ""}`,
            };

            const linkedCli = join(home, ".local/bin/plurnk-omarchy");
            await mkdir(join(home, ".local/bin"), { recursive: true });
            await symlink(CLI, linkedCli);

            execFileSync(linkedCli, ["install", "--no-systemctl", "--with-menu", "--idle-sec", "180"], {
                env,
                encoding: "utf8",
            });

            // Verify user menu was preserved.
            assert.match(await readFile(menuPath, "utf8"), /KeepMe/);

            // Verify drop-in pins absolute node + plurnk-service, PLURNK_SERVICE_UPDATEABLE=0, and idle exit.
            const dropin = await readFile(join(configHome, "systemd/user/plurnk.service.d/omarchy.conf"), "utf8");
            assert.match(dropin, /Environment=PLURNK_SERVICE_UPDATEABLE=0/);
            assert.match(dropin, /Environment=PLURNK_SERVICE_IDLE_EXIT_SEC=180/);
            assert.match(dropin, new RegExp(`ExecStart=.*${join(binDir, "plurnk-service")} start`));

            // Verify environment.d and plurnk/conf.d file permissions are strictly 0600.
            const envdPath = join(configHome, "environment.d/50-plurnk-omarchy.conf");
            const envdStat = await stat(envdPath);
            assert.equal(envdStat.mode & 0o777, 0o600);
            assert.match(await readFile(envdPath, "utf8"), /PLURNK_CLIENT_NOTIFY=1/);

            const confdPath = join(configHome, "plurnk/conf.d/10-omarchy-desktop.conf");
            const confdStat = await stat(confdPath);
            assert.equal(confdStat.mode & 0o777, 0o600);
            const confdText = await readFile(confdPath, "utf8");
            assert.match(confdText, /PLURNK_SERVICE_HOST_EFFECT_BURST_MAX=25/);
            assert.match(confdText, /PLURNK_SERVICE_EXEC_ENV_INCLUDE=OMARCHY_PATH,WAYLAND_DISPLAY/);

            // Verify Hyprland Lua and legacy .conf window rules are installed cleanly.
            const hyprLuaPath = join(configHome, "hypr/plurnk-windowrules.lua");
            assert.match(await readFile(hyprLuaPath, "utf8"), /o\.window\("org\\\\\.omarchy\\\\\.plurnk"/);
            const hyprConfPath = join(configHome, "hypr/plurnk-windowrules.conf");
            assert.match(await readFile(hyprConfPath, "utf8"), /tag \+plurnk-agent/);

            // Verify Plurnk Term desktop entry and Papercraft + Arcade + Original fallback icons ({§papercraft-icon}).
            const desktopEntryPath = join(dataHome, "applications/omarchy-agent-plurnk.desktop");
            const desktopEntry = await readFile(desktopEntryPath, "utf8");
            assert.match(desktopEntry, /^Name=Plurnk Term$/m);
            assert.match(desktopEntry, /^Comment=Start Plurnk Term$/m);
            assert.match(desktopEntry, /^Exec=plurnk-omarchy launch --app-id=org\.omarchy\.plurnk$/m);
            assert.match(desktopEntry, /^Icon=omarchy-agent-plurnk$/m);
            assert.match(desktopEntry, /^X-Omarchy-Titlebar-Icon=omarchy-agent-plurnk-logo$/m);
            assert.match(desktopEntry, /^StartupWMClass=org\.omarchy\.plurnk$/m);
            assert.match(desktopEntry, /^X-Omarchy-Dock-Click=new$/m);

            for (const setName of ["papercraft", "arcade"]) {
                for (const iconTpl of ["plurnk.svg.tpl", "omarchy-agent-plurnk.svg.tpl", "omarchy-agent-plurnk-logo.svg.tpl"]) {
                    assert.equal(existsSync(join(configHome, "omarchy/icons", setName, iconTpl)), true, `${setName}/${iconTpl}`);
                }
            }
            // Active theme link for plurnk.svg was preserved, while omarchy-agent-plurnk*.svg linked to fallback tiles.
            assert.equal(await readlink(join(hicolorAppsDir, "plurnk.svg")), join(currentIconsDir, "plurnk.svg"));
            assert.equal(
                await readlink(join(hicolorAppsDir, "omarchy-agent-plurnk.svg")),
                join(stateHome, "omarchy/agent-local/icons/omarchy-agent-plurnk.svg"),
            );
            assert.equal(
                await readlink(join(hicolorAppsDir, "omarchy-agent-plurnk-logo.svg")),
                join(stateHome, "omarchy/agent-local/icons/omarchy-agent-plurnk-logo.svg"),
            );

            // Verify installed plugin copy passes full plugin validation with zero symlinks.
            const pluginDir = join(configHome, "omarchy/plugins/plurnk.omarchy");
            assert.deepEqual(await validatePluginFolder(pluginDir), []);

            // Verify status --json reports hibernated when lockfile is absent, and running when live PID holds lock.
            const statusIdle = JSON.parse(execFileSync(CLI, ["status", "--json"], { env, encoding: "utf8" }));
            assert.equal(statusIdle.daemonState, "hibernated");
            assert.equal(statusIdle.pluginInstalled, true);

            await mkdir(join(dataHome, "plurnk"), { recursive: true });
            await writeFile(join(dataHome, "plurnk/plurnk.db.lock"), JSON.stringify({ pid: process.pid }));
            const statusLive = JSON.parse(execFileSync(CLI, ["status", "--json"], { env, encoding: "utf8" }));
            assert.equal(statusLive.daemonState, "running");
            assert.equal(statusLive.daemonPid, process.pid);

            // Uninstall removes managed files while leaving user-owned menu intact.
            execFileSync(CLI, ["uninstall", "--no-systemctl"], { env, encoding: "utf8" });
            assert.equal(existsSync(pluginDir), false);
            assert.equal(existsSync(envdPath), false);
            assert.equal(existsSync(confdPath), false);
            assert.equal(existsSync(hyprLuaPath), false);
            assert.equal(existsSync(hyprConfPath), false);
            assert.equal(existsSync(desktopEntryPath), false);
            assert.equal((await lstat(join(hicolorAppsDir, "omarchy-agent-plurnk.svg")).catch(() => null)), null);
            assert.equal(existsSync(join(stateHome, "omarchy/agent-local/icons/omarchy-agent-plurnk.svg")), false);
            assert.match(await readFile(menuPath, "utf8"), /KeepMe/);
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });

    test("launch, prompt, and web honor ~/Work fallback and app-id forwarding ({§agent-launcher})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-launch-"));
        try {
            const home = join(sandbox, "home");
            const workDir = join(home, "Work");
            const binDir = join(sandbox, "bin");
            await mkdir(workDir, { recursive: true });
            await mkdir(binDir, { recursive: true });

            await makeFakeBin(binDir, "plurnk", 'printf "cwd=%s args=%s\\n" "$PWD" "$*"');
            await makeFakeBin(binDir, "omarchy-launch-tui", 'printf "tui cwd=%s args=%s\\n" "$PWD" "$*"');

            const env = {
                ...process.env,
                HOME: home,
                PATH: `${binDir}:${process.env.PATH ?? ""}`,
            };

            const tuiOut = execFileSync(CLI, ["launch", "--session", "dev1"], {
                cwd: home,
                env,
                encoding: "utf8",
            });
            assert.match(tuiOut, new RegExp(`tui cwd=${workDir}`));
            assert.match(tuiOut, /--app-id=org\.omarchy\.plurnk .*plurnk --session dev1/);

            const continueOut = execFileSync(CLI, ["launch", "--continue"], {
                cwd: home,
                env,
                encoding: "utf8",
            });
            assert.match(continueOut, /--app-id=org\.omarchy\.plurnk .*plurnk --session session1/);

            const inlineOut = execFileSync(CLI, ["launch", "--inline", "--", "--workspace", "demo"], {
                cwd: home,
                env,
                encoding: "utf8",
            });
            assert.match(inlineOut, new RegExp(`^cwd=${workDir} args=--workspace demo`));

            const webOut = execFileSync(CLI, ["web", "--app-id", "plurnk", "--workspace", "demo", "--session", "s1"], {
                cwd: home,
                env,
                encoding: "utf8",
            });
            assert.match(webOut, /args=web --app --app-id plurnk --workspace demo --session s1/);
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });

    test("upstream omacom-omarchy-agent.patch guards pi overlay, uses --model/--yolo, and ships Plurnk Term assets ({§agent-launcher})", async () => {
        const patch = await readFile(join(REPO_ROOT, "packaging/upstream/omacom-omarchy-agent.patch"), "utf8");
        assert.match(patch, /\+elif \[\[ \$use_local == "true" && \$agent != "plurnk" \]\]; then/);
        assert.match(patch, /\+if \[\[ \$use_local == "true" && \$agent == "pi" \]\]; then/);
        assert.match(patch, /\+  plurnk_args=\(--yolo\)/);
        assert.match(patch, /\+      plurnk_args\+=\(--model "omarchy-local\/\$local_model"\)/);
        assert.match(patch, /\+      plurnk_args\+=\(--model "omarchy-peer-\$\{local_model%%\/\*}\/\$\{local_model#\*\/}"\)/);
        assert.doesNotMatch(patch, /command\+=\(-m /);
        assert.match(patch, /\+    elif \[\[ \$continue_last == "true" \]\]; then\n\+      command\+=\(--session session1\)/);
        assert.match(patch, /\+\+\+ b\/bin\/omarchy-agent-resume/);
        assert.match(patch, /\+\+\+ b\/bin\/omarchy-install-ai-cli-plurnk/);
        assert.match(patch, /\+Name=Plurnk Term/);
        assert.match(patch, /\+\+\+ b\/icons\/papercraft\/omarchy-agent-plurnk\.svg\.tpl/);
        assert.match(patch, /\+\+\+ b\/icons\/arcade\/omarchy-agent-plurnk\.svg\.tpl/);
    });

    test("omarchy-pkgs plurnk recipe pins verified SHA-256, nodejs>=26, PLURNK_SERVICE_UPDATEABLE=0, and systemd units ({§packaging-lifecycle})", async () => {
        const pkgbuild = await readFile(join(REPO_ROOT, "packaging/omarchy-pkgs/pkgbuilds/plurnk/PKGBUILD"), "utf8");
        assert.match(pkgbuild, /^pkgname=plurnk$/m);
        const verMatch = /^pkgver=(\d+\.\d+\.\d+)$/m.exec(pkgbuild);
        assert.ok(verMatch, "omarchy-pkgs plurnk PKGBUILD declares semver pkgver");
        const shaMatch = /^sha256sums=\('([0-9a-f]{64})'\)$/m.exec(pkgbuild);
        assert.ok(shaMatch, "omarchy-pkgs plurnk PKGBUILD declares 64-hex sha256sums");
        const version = verMatch[1];
        const sha256 = shaMatch[1];
        assert.match(pkgbuild, /^arch=\('x86_64' 'aarch64'\)$/m);
        assert.match(pkgbuild, /depends=\('nodejs>=26' 'glibc' 'gcc-libs' 'libxcb'\)/);
        assert.match(pkgbuild, /provides=\('plurnk-service'\)/);
        assert.match(pkgbuild, /conflicts=\('plurnk-bin' 'plurnk-git'\)/);
        assert.doesNotMatch(pkgbuild, /'SKIP'/);
        assert.match(pkgbuild, /--os=linux --cpu="\$\{_arch}" --libc=glibc/);
        assert.match(pkgbuild, /PLURNK_SERVICE_UPDATEABLE=/);
        assert.match(pkgbuild, /\/usr\/share\/icons\/hicolor\/symbolic\/apps\/plurnk-symbolic\.svg/);
        assert.match(pkgbuild, /\/usr\/lib\/systemd\/user\/plurnk\.socket/);
        assert.match(pkgbuild, /find "\$\{pkgdir}\/usr" ! -type l -exec chmod go-w \{} \+/);
        assert.match(pkgbuild, /chown -R root:root "\$\{pkgdir}\/usr"/);

        const aurBin = await readFile(join(REPO_ROOT, "packaging/aur/plurnk-bin/PKGBUILD"), "utf8");
        const aurBinSrcinfo = await readFile(join(REPO_ROOT, "packaging/aur/plurnk-bin/.SRCINFO"), "utf8");
        assert.match(aurBin, /^# Maintainer: Matt Parrott <wikitopian@pm\.me>$/m);
        assert.match(aurBin, /^pkgname=plurnk-bin$/m);
        assert.match(aurBin, /^arch=\('x86_64' 'aarch64' 'riscv64' 'loong64'\)$/m);
        assert.match(aurBin, /--os=linux --cpu="\$\{_arch}" --libc=glibc/);
        assert.match(aurBin, new RegExp(`^pkgver=${version.replaceAll(".", "\\.")}$`, "m"));
        assert.match(aurBin, new RegExp(`^sha256sums=\\('${sha256}'\\)$`, "m"));
        assert.match(aurBin, /provides=\("plurnk=\$\{pkgver}" 'plurnk-service'\)/);
        assert.match(aurBin, /conflicts=\('plurnk' 'plurnk-git'\)/);
        assert.equal(aurBinSrcinfo, renderAurPlurnkBinSrcinfo({ version, sha256 }));

        const payload = Buffer.from("synthetic-plurnk-tarball", "utf8");
        const sha1 = createHash("sha1").update(payload).digest("hex");
        const sha512 = `sha512-${createHash("sha512").update(payload).digest("base64")}`;
        const expected256 = createHash("sha256").update(payload).digest("hex");
        assert.equal(verifyTarballIntegrity(payload, { shasum: sha1, integrity: sha512 }), expected256);
        assert.equal(updatePkgbuildSource(pkgbuild, { version, sha256 }), pkgbuild);

        const meta = JSON.parse(
            await readFile(join(REPO_ROOT, "packaging/omarchy-pkgs/pkgbuilds/plurnk/.omarchy/package.json"), "utf8"),
        );
        assert.equal(meta.source, "local");
        assert.equal(meta.auto_merge, true);
        assert.equal(meta.release_ring, "fast");
        assert.equal(meta.upstream?.watch?.npm, "@plurnk/plurnk");
    });

    test("plurnk-omarchy PKGBUILD includes scripts/, preserves root ownership, pins commit, and validates packaged tree ({§packaging-lifecycle})", async () => {
        const pkgA = await readFile(join(REPO_ROOT, "packaging/PKGBUILD"), "utf8");
        const pkgB = await readFile(
            join(REPO_ROOT, "packaging/omarchy-pkgs/pkgbuilds/plurnk-omarchy/PKGBUILD"),
            "utf8",
        );
        assert.equal(pkgA, pkgB, "packaging/PKGBUILD and omarchy-pkgs plurnk-omarchy/PKGBUILD must stay identical");
        assert.match(pkgA, /^_commit=[0-9a-f]{40}$/m);
        assert.match(pkgA, /depends=\('plurnk' 'bash' 'jq' 'python' 'systemd'\)/);
        assert.match(pkgA, /checkdepends=\('nodejs>=26' 'shellcheck'\)/);
        assert.doesNotMatch(pkgA, /if command -v node/);
        assert.match(pkgA, /source=\("git\+https:\/\/github\.com\/plurnk\/plurnk-omarchy\.git#commit=\$\{_commit}"\)/);
        assert.match(pkgA, /cp -a --no-preserve=ownership/);
        assert.match(pkgA, /LICENSE manifest\.json SPEC\.md README\.md bin quickshell themed models hooks skills packaging scripts/);
        assert.match(pkgA, /find "\$\{pkgdir}\/usr" ! -type l -exec chmod go-w \{} \+/);
        assert.match(pkgA, /\/usr\/share\/applications\/omarchy-agent-plurnk\.desktop/);
        assert.match(pkgA, /\/usr\/lib\/systemd\/user\/plurnk\.service\.d\/10-plurnk-omarchy\.conf/);
        assert.match(pkgA, /\/usr\/lib\/environment\.d\/50-plurnk-omarchy\.conf/);

        const aurOmarchy = await readFile(join(REPO_ROOT, "packaging/aur/plurnk-omarchy/PKGBUILD"), "utf8");
        const aurOmarchySrcinfo = await readFile(join(REPO_ROOT, "packaging/aur/plurnk-omarchy/.SRCINFO"), "utf8");
        assert.match(aurOmarchy, /^# Maintainer: Matt Parrott <wikitopian@pm\.me>$/m);
        assert.match(aurOmarchy, /^pkgname=plurnk-omarchy$/m);
        assert.match(aurOmarchy, /^pkgver=0\.1\.3$/m);
        assert.match(aurOmarchy, /checkdepends=\('nodejs>=26' 'shellcheck'\)/);
        assert.match(aurOmarchy, /source=\("git\+https:\/\/github\.com\/plurnk\/plurnk-omarchy\.git#tag=v\$\{pkgver}"\)/);
        assert.match(aurOmarchySrcinfo, /pkgbase = plurnk-omarchy/);
        assert.match(aurOmarchySrcinfo, /pkgver = 0\.1\.3/);

        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-pkg-validate-"));
        try {
            const pkgShare = join(sandbox, "usr/share/plurnk-omarchy");
            const home = join(sandbox, "home");
            const binDir = join(sandbox, "bin");
            const unitDir = join(sandbox, "units");
            await mkdir(pkgShare, { recursive: true });
            await mkdir(binDir, { recursive: true });
            await mkdir(unitDir, { recursive: true });
            await makeFakeBin(binDir, "plurnk", "exit 0");
            await makeFakeBin(binDir, "plurnk-service", "exit 0");
            await writeFile(join(unitDir, "plurnk.service"), "[Unit]\n[Service]\nExecStart=/usr/bin/plurnk-service start\n");
            await writeFile(join(unitDir, "plurnk.socket"), "[Socket]\nListenStream=127.0.0.1:1066\n");
            const items = [
                "LICENSE",
                "manifest.json",
                "SPEC.md",
                "README.md",
                "bin",
                "quickshell",
                "themed",
                "models",
                "hooks",
                "skills",
                "packaging",
                "scripts",
            ];
            for (const item of items) {
                await cp(join(REPO_ROOT, item), join(pkgShare, item), { recursive: true });
            }
            const out = execFileSync(join(pkgShare, "bin/plurnk-omarchy"), ["validate"], { encoding: "utf8" });
            assert.match(out, /omarchy-plugin-validate: ok/);
            execFileSync(join(pkgShare, "bin/plurnk-omarchy"), ["install", "--no-systemctl"], {
                env: {
                    ...process.env,
                    HOME: home,
                    XDG_CONFIG_HOME: join(home, ".config"),
                    XDG_DATA_HOME: join(home, ".local/share"),
                    XDG_STATE_HOME: join(home, ".local/state"),
                    PLURNK_SERVICE_UNIT_DIR: unitDir,
                    PATH: `${binDir}:${process.env.PATH ?? ""}`,
                },
                encoding: "utf8",
            });
            assert.equal(existsSync(join(home, ".config/omarchy/plugins/plurnk.omarchy/LICENSE")), true);
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });
});
