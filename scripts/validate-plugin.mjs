// {§plugin-manifest} Mirrors Omarchy's bin/omarchy-plugin-validate + PluginRegistry.qml + Qt 6.12 QML rules.
import { lstat, readdir, readFile, stat } from "node:fs/promises";
import { join, relative } from "node:path";

const ALLOWED_SECTIONS = new Set(["left", "centerBegin", "center", "centerEnd", "tray", "right"]);
const KIND_ENTRY_POINTS = new Map([
    ["bar", "bar"],
    ["bar-widget", "barWidget"],
    ["menu", "menu"],
    ["overlay", "overlay"],
    ["panel", "panel"],
    ["service", "service"],
]);
const REQUIRED_FIELDS = ["id", "name", "version", "kinds", "entryPoints"];
const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/u;
const FORBIDDEN_IDS = new Set([".", "__proto__", "constructor", "prototype"]);

const isPlainObject = (value) =>
    typeof value === "object" && value !== null && !Array.isArray(value);

const validateQmlSource = (qml, label, errors) => {
    if (/\bShellRoot\s*\{/u.test(qml)) {
        errors.push(`${label} must not declare ShellRoot`);
    }
    const uncommented = qml
        .replace(/\/\*[\s\S]*?\*\//gu, "")
        .replace(/\/\/[^\n]*/gu, "");
    if (/(?<![\w.])Color\./u.test(uncommented)) {
        errors.push(`${label} uses unqualified Color.* (Qt 6.12 requires Commons.Color.*)`);
    }
    if (
        /\breadonly\s+property\s+\S+\s+(?:service|shell|manifest|omarchyPath|pluginRegistry|barWidgetRegistry)\b/u.test(
            uncommented,
        )
    ) {
        errors.push(
            `${label} marks a host-injected property readonly (omarchy-shell assigns service/shell/manifest/omarchyPath on load)`,
        );
    }
    if (/\bStyle\.font\.(?:xs|sm|md|lg|xl)\b/u.test(uncommented)) {
        errors.push(
            `${label} uses undefined Style.font.(xs|sm|md|lg|xl) token (use caption/bodySmall/body/subtitle/title/heading/display*)`,
        );
    }
    const textBlocks = [...uncommented.matchAll(/\bText\s*\{/gu)];
    const plainFormats = [...uncommented.matchAll(/\btextFormat\s*:\s*Text\.PlainText\b/gu)];
    if (textBlocks.length > plainFormats.length) {
        errors.push(
            `${label} declares Text { ... } without textFormat: Text.PlainText (${plainFormats.length}/${textBlocks.length})`,
        );
    }
};

const findSymlinks = async (rootDir, current = rootDir, found = []) => {
    const entries = await readdir(current);
    for (const name of entries) {
        if (name === ".git") continue;
        const full = join(current, name);
        const info = await lstat(full);
        if (info.isSymbolicLink()) {
            found.push(relative(rootDir, full).replaceAll("\\", "/"));
        } else if (info.isDirectory()) {
            await findSymlinks(rootDir, full, found);
        }
    }
    return found;
};

export const validatePluginFolder = async (pluginDir) => {
    const errors = [];
    let dirStat;
    try {
        dirStat = await stat(pluginDir);
    } catch {
        return [`plugin folder not found: ${pluginDir}`];
    }
    if (!dirStat.isDirectory()) {
        return [`plugin folder is not a directory: ${pluginDir}`];
    }

    const manifestPath = join(pluginDir, "manifest.json");
    let rawManifest;
    try {
        rawManifest = await readFile(manifestPath, "utf8");
    } catch {
        return [`missing manifest.json in ${pluginDir}`];
    }

    let manifest;
    try {
        manifest = JSON.parse(rawManifest);
    } catch {
        return [`manifest.json is not valid JSON: ${manifestPath}`];
    }

    if (!isPlainObject(manifest)) {
        return [`manifest is not an object: ${manifestPath}`];
    }
    if (manifest.schemaVersion !== 1) {
        errors.push(`unsupported or missing schemaVersion (expected 1) in ${manifestPath}`);
    }
    for (const field of REQUIRED_FIELDS) {
        if (!Object.hasOwn(manifest, field)) {
            errors.push(`manifest missing required field '${field}'`);
        }
    }

    const id = typeof manifest.id === "string" ? manifest.id : "";
    if (id.length === 0) {
        errors.push("manifest 'id' is empty");
    } else if (
        FORBIDDEN_IDS.has(id) ||
        !ID_PATTERN.test(id) ||
        id.includes("..") ||
        id.includes("/") ||
        /[\x00-\x1f]/u.test(id)
    ) {
        errors.push(`invalid plugin id '${id}'`);
    } else if (id.startsWith("omarchy.")) {
        errors.push(`plugin id '${id}' uses the reserved omarchy.* namespace`);
    }

    if (!Array.isArray(manifest.kinds) || manifest.kinds.length === 0) {
        errors.push("'kinds' must be a non-empty array");
    }
    if (!isPlainObject(manifest.entryPoints)) {
        errors.push("'entryPoints' must be an object");
    }

    if (isPlainObject(manifest.barWidget) && Object.hasOwn(manifest.barWidget, "defaultSection")) {
        if (
            typeof manifest.barWidget.defaultSection !== "string" ||
            !ALLOWED_SECTIONS.has(manifest.barWidget.defaultSection)
        ) {
            errors.push(
                "'barWidget.defaultSection' must be left, centerBegin, center, centerEnd, tray, or right",
            );
        }
    }

    if (isPlainObject(manifest.entryPoints)) {
        for (const [key, ep] of Object.entries(manifest.entryPoints)) {
            if (typeof ep !== "string" || ep.length === 0) {
                errors.push(`entry point '${key}' path is empty`);
                continue;
            }
            if (ep.includes("\n") || /[\x00-\x1f]/u.test(ep)) {
                errors.push(`entry point '${key}' may not contain control characters`);
                continue;
            }
            if (ep.startsWith("/")) {
                errors.push(`entry point must be a relative path: '${ep}'`);
                continue;
            }
            if (ep.includes("..") || ep.includes("\\")) {
                errors.push(`entry point may not contain '..' or '\\': '${ep}'`);
                continue;
            }
            const resolved = join(pluginDir, ep);
            let epStat;
            try {
                epStat = await stat(resolved);
            } catch {
                errors.push(`entry point file not found: '${ep}'`);
                continue;
            }
            if (!epStat.isFile()) {
                errors.push(`entry point is not a regular file: '${ep}'`);
                continue;
            }
            if (ep.endsWith(".qml")) {
                const qml = await readFile(resolved, "utf8");
                validateQmlSource(qml, `QML entry point '${ep}'`, errors);
            }
        }
    }

    if (Array.isArray(manifest.kinds) && isPlainObject(manifest.entryPoints)) {
        for (const [kind, entryKey] of KIND_ENTRY_POINTS.entries()) {
            if (manifest.kinds.includes(kind) && !Object.hasOwn(manifest.entryPoints, entryKey)) {
                errors.push(`kind '${kind}' requires an 'entryPoints.${entryKey}' to load`);
            }
        }
    }

    const symlinks = await findSymlinks(pluginDir);
    if (symlinks.length > 0) {
        errors.push(`symlinks are not allowed inside a plugin folder: ${symlinks[0]}`);
    }

    const qsDir = join(pluginDir, "quickshell");
    try {
        const qsEntries = await readdir(qsDir, { withFileTypes: true });
        for (const ent of qsEntries) {
            if (!ent.isFile() || !ent.name.endsWith(".qml")) continue;
            const relQml = `quickshell/${ent.name}`;
            const qml = await readFile(join(qsDir, ent.name), "utf8");
            validateQmlSource(qml, `QML file '${relQml}'`, errors);
        }
    } catch {
        // Entry point validation above reports missing quickshell files.
    }

    return errors;
};

if (import.meta.main) {
    const target = process.argv[2] ?? process.cwd();
    const errors = await validatePluginFolder(target);
    if (errors.length > 0) {
        for (const err of errors) console.error(`omarchy-plugin-validate: ${err}`);
        process.exit(1);
    }
    console.log(`omarchy-plugin-validate: ok (${target})`);
}
