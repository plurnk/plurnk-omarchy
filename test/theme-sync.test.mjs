// {§theme-sync} {§papercraft-icon} WCAG 2.1 AA contrast, Hyprland rounding, template safety, and live reload tests.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { chmod, mkdtemp, mkdir, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, test } from "node:test";
import { parseEnv } from "node:util";

const REPO_ROOT = new URL("..", import.meta.url).pathname;
const CLI = join(REPO_ROOT, "bin/plurnk-omarchy");

const OMARCHY_THEMES = {
    "tokyo-night": `
mode = "dark"
accent = "#7aa2f7"
selection = "#292e42"
muted = "#414868"
background = "#1a1b26"
dark_background = "#13141c"
darker_background = "#0e0e14"
lighter_background = "#24283b"
foreground = "#a9b1d6"
dark_foreground = "#565f89"
light_foreground = "#b4bee6"
bright_foreground = "#c0caf5"
red = "#f7768e"
yellow = "#e0af68"
orange = "#eb927b"
green = "#9ece6a"
cyan = "#449dab"
blue = "#7aa2f7"
magenta = "#ad8ee6"
bright_red = "#ff7a93"
bright_yellow = "#ff9e64"
bright_green = "#b9f27c"
bright_cyan = "#0db9d7"
bright_blue = "#7da6ff"
bright_magenta = "#bb9af7"
`,
    gruvbox: `
mode = "dark"
accent = "#7daea3"
selection = "#504945"
muted = "#665c54"
background = "#282828"
dark_background = "#1e1e1e"
darker_background = "#161616"
lighter_background = "#3c3836"
foreground = "#d4be98"
dark_foreground = "#7c6f64"
light_foreground = "#bdae93"
bright_foreground = "#d4be98"
red = "#ea6962"
yellow = "#d8a657"
orange = "#e1875c"
green = "#a9b665"
cyan = "#89b482"
blue = "#7daea3"
magenta = "#d3869b"
`,
    nord: `
mode = "dark"
accent = "#81a1c1"
selection = "#434c5e"
muted = "#4c566a"
background = "#2e3440"
dark_background = "#222730"
darker_background = "#191c23"
lighter_background = "#3b4252"
foreground = "#d8dee9"
dark_foreground = "#667080"
light_foreground = "#adb5c4"
bright_foreground = "#d8dee9"
red = "#bf616a"
yellow = "#ebcb8b"
orange = "#d5967a"
green = "#a3be8c"
cyan = "#88c0d0"
blue = "#81a1c1"
magenta = "#b48ead"
`,
    "catppuccin-latte": `
mode = "light"
accent = "#1e66f5"
selection = "#ccd0da"
muted = "#acb0be"
background = "#eff1f5"
dark_background = "#e3e4e8"
darker_background = "#d7d8dc"
lighter_background = "#dce0e8"
foreground = "#4c4f69"
dark_foreground = "#9ca0b0"
light_foreground = "#5c5f77"
bright_foreground = "#4c4f69"
red = "#d20f39"
yellow = "#df8e1d"
orange = "#d84e2b"
green = "#40a02b"
cyan = "#179299"
blue = "#1e66f5"
magenta = "#ea76cb"
icon_mark = "#8839ef"
`,
    "flexoki-light": `
mode = "light"
accent = "#205EA6"
selection = "#CECDC3"
muted = "#B7B5AC"
background = "#FFFCF0"
dark_background = "#f2efe4"
darker_background = "#e5e2d8"
lighter_background = "#E6E4D9"
foreground = "#100F0F"
dark_foreground = "#878580"
light_foreground = "#403E3C"
bright_foreground = "#100F0F"
red = "#D14D41"
yellow = "#D0A215"
orange = "#d0772b"
green = "#879A39"
cyan = "#3AA99F"
blue = "#205EA6"
magenta = "#CE5D97"
`,
};

const REQUIRED_OTM_TOKENS = [
    "--otm-primary",
    "--otm-primary-background",
    "--otm-primary-inverse",
    "--otm-background-color",
    "--otm-color",
    "--otm-heading-color",
    "--otm-muted-color",
    "--otm-muted-border-color",
    "--otm-card-background-color",
    "--otm-card-sectioning-background-color",
    "--otm-code-background-color",
    "--otm-mark-background-color",
    "--otm-mark-color",
    "--otm-ins-color",
    "--otm-del-color",
    "--otm-danger-inverse",
    "--otm-invalid-color",
    "--otm-valid-color",
    "--otm-form-element-background-color",
    "--otm-form-element-active-background-color",
    "--otm-form-element-border-color",
    "--otm-form-element-color",
    "--otm-switch-background-color",
];

describe("Omarchy theme synchronization, WCAG 2.1 AA contrast, and Papercraft icon templates ({§theme-sync}, {§papercraft-icon})", () => {
    test("meets >= 4.5:1 WCAG AA contrast across dark and light Omarchy palettes and scales rounding without !important ({§theme-sync})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-themes-"));
        try {
            for (const [name, toml] of Object.entries(OMARCHY_THEMES)) {
                const file = join(sandbox, `${name}.toml`);
                await writeFile(file, toml);
                const radius = name === "nord" ? "0" : "10";
                const raw = execFileSync(
                    CLI,
                    ["theme", "sync", "--colors-file", file, "--radius", radius, "--audit-json"],
                    { encoding: "utf8" },
                );
                const audit = JSON.parse(raw);
                const expectedMode = name.includes("latte") || name.includes("light") ? "light" : "dark";
                assert.equal(audit.mode, expectedMode, `${name} mode`);
                assert.equal(audit.radiusPx, Number(radius));
                assert.match(audit.css, /@layer schema, scheme, structure, style, state;/);
                assert.match(audit.css, new RegExp(`color-scheme: ${expectedMode};`));
                assert.match(audit.css, new RegExp(`--omarchy-radius: ${radius}px;`));
                assert.doesNotMatch(audit.css, /!important/i, `${name} must never emit !important`);

                for (const key of REQUIRED_OTM_TOKENS) {
                    assert.ok(audit.css.includes(`${key}:`), `${name} missing ${key}`);
                }
                for (const [pair, ratio] of Object.entries(audit.contrasts)) {
                    assert.ok(
                        ratio >= 4.5,
                        `${name} contrast ${pair} = ${ratio} (< 4.5:1)`,
                    );
                }
            }
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });

    test("templates obey INSTALLED_THEME_DENIED safety and Papercraft SVG renders cleanly ({§theme-sync}, {§papercraft-icon})", async () => {
        const deniedNames = new Set([
            "alacritty.toml",
            "foot.ini",
            "ghostty.conf",
            "kitty.conf",
            "vscode.json",
        ]);
        const tplPaths = [
            "themed/plurnk-web.css.tpl",
            "themed/plurnk-term.conf.tpl",
            "themed/plurnk.svg.tpl",
            "themed/icons/papercraft/omarchy-agent-plurnk.svg.tpl",
            "themed/icons/papercraft/omarchy-agent-plurnk-logo.svg.tpl",
            "themed/icons/arcade/plurnk.svg.tpl",
            "themed/icons/arcade/omarchy-agent-plurnk.svg.tpl",
            "themed/icons/arcade/omarchy-agent-plurnk-logo.svg.tpl",
        ];
        for (const relPath of tplPaths) {
            const renderedName = relPath.split("/").pop().replace(/\.tpl$/, "");
            assert.equal(deniedNames.has(renderedName), false);
            assert.equal(renderedName.endsWith(".lua"), false);
            const content = await readFile(join(REPO_ROOT, relPath), "utf8");
            assert.doesNotMatch(content, /<script|javascript:|!important/i);
        }

        const iconRoles = {
            icon_main: "#7aa2f7",
            icon_main_end: "#9ab8f9",
            icon_mark: "#bb9af7",
            icon_paper: "#c0caf5",
            icon_body: "#1a1b26",
            icon_edge: "#414868",
            icon_ink: "#16161e",
            icon_shadow: "#0e0e14",
        };
        const svgFiles = [
            "themed/plurnk.svg.tpl",
            "themed/icons/papercraft/omarchy-agent-plurnk.svg.tpl",
            "themed/icons/papercraft/omarchy-agent-plurnk-logo.svg.tpl",
            "themed/icons/arcade/plurnk.svg.tpl",
            "themed/icons/arcade/omarchy-agent-plurnk.svg.tpl",
            "themed/icons/arcade/omarchy-agent-plurnk-logo.svg.tpl",
            "packaging/icons/hicolor/scalable/apps/plurnk.svg",
            "packaging/icons/hicolor/scalable/apps/omarchy-agent-plurnk.svg",
            "packaging/icons/hicolor/scalable/apps/omarchy-agent-plurnk-logo.svg",
        ];
        for (const relSvg of svgFiles) {
            let renderedSvg = await readFile(join(REPO_ROOT, relSvg), "utf8");
            for (const [k, v] of Object.entries(iconRoles)) {
                renderedSvg = renderedSvg.replaceAll(`{{ ${k} }}`, v);
            }
            assert.doesNotMatch(renderedSvg, /\{\{/, `${relSvg} left unexpanded tokens`);
            assert.match(renderedSvg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="512" height="512"/);
            assert.match(renderedSvg, /<\/svg>\s*$/);
        }
    });

    test("publishes XDG theme.css + conf.d/20-omarchy-theme.conf atomically and reloads only when daemon is running ({§theme-sync})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-theme-pub-"));
        try {
            const home = join(sandbox, "home");
            const configHome = join(home, ".config");
            const dataHome = join(home, ".local/share");
            const stateHome = join(home, ".local/state");
            const binDir = join(sandbox, "bin");
            const reloadLog = join(sandbox, "reloads.log");
            await mkdir(join(stateHome, "omarchy/current/theme"), { recursive: true });
            await mkdir(binDir, { recursive: true });

            await writeFile(
                join(stateHome, "omarchy/current/theme/colors.toml"),
                OMARCHY_THEMES["tokyo-night"],
            );
            const fakeSvc = join(binDir, "plurnk-service");
            await writeFile(fakeSvc, `#!/usr/bin/env bash\nprintf '%s\\n' "$*" >> "${reloadLog}"\n`);
            await chmod(fakeSvc, 0o755);

            const env = {
                ...process.env,
                HOME: home,
                XDG_CONFIG_HOME: configHome,
                XDG_DATA_HOME: dataHome,
                XDG_STATE_HOME: stateHome,
                PATH: `${binDir}:${process.env.PATH ?? ""}`,
            };

            // 1. Hibernated daemon (no plurnk.db.lock): writes theme.css + conf.d, zero reload wakeups!
            execFileSync(CLI, ["theme", "sync", "--radius", "8"], { env });
            const themeCssPath = join(configHome, "plurnk/theme.css");
            const themeConfPath = join(configHome, "plurnk/conf.d/20-omarchy-theme.conf");
            assert.equal(existsSync(themeCssPath), true);
            assert.equal(existsSync(themeConfPath), true);
            assert.equal((await stat(themeConfPath)).mode & 0o777, 0o600);
            const parsedConf = parseEnv(await readFile(themeConfPath, "utf8"));
            assert.match(parsedConf.PLURNK_WEB_THEME_COLOR ?? "", /^#[0-9a-f]{6}$/);
            assert.equal(existsSync(reloadLog), false, "must not wake hibernated daemon");

            // 2. Running daemon (live PID in plurnk.db.lock): triggers plurnk-service reload on theme switch!
            await mkdir(join(dataHome, "plurnk"), { recursive: true });
            await writeFile(join(dataHome, "plurnk/plurnk.db.lock"), JSON.stringify({ pid: process.pid }));
            await writeFile(
                join(stateHome, "omarchy/current/theme/colors.toml"),
                OMARCHY_THEMES["catppuccin-latte"],
            );
            execFileSync(CLI, ["theme", "sync", "--radius", "0"], { env });
            assert.match(await readFile(themeCssPath, "utf8"), /color-scheme: light;/);
            assert.match(await readFile(themeCssPath, "utf8"), /--omarchy-radius: 0px;/);
            assert.equal((await readFile(reloadLog, "utf8")).trim(), "reload");
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });
});
