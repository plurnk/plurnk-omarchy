// {§boundary} {§plugin-manifest} Specification and plugin manifest validation matrix.
import assert from "node:assert/strict";
import { mkdtemp, mkdir, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, test } from "node:test";
import { checkRepositorySpecs } from "../scripts/spec-check.mjs";
import { validatePluginFolder } from "../scripts/validate-plugin.mjs";

const REPO_ROOT = new URL("..", import.meta.url).pathname;

describe("SPEC.md and plugin manifest validation ({§boundary}, {§plugin-manifest})", () => {
    test("repository SPEC.md declarations and witnesses all resolve ({§boundary})", async () => {
        const result = await checkRepositorySpecs(REPO_ROOT);
        assert.deepEqual(result.errors, []);
        assert.ok(result.declared.includes("§boundary"));
        assert.ok(result.declared.includes("§plugin-manifest"));
        assert.ok(result.declared.includes("§packaging-lifecycle"));
        assert.ok(result.declared.includes("§agent-launcher"));
    });

    test("root repository passes Omarchy plugin manifest and QML validation ({§plugin-manifest})", async () => {
        const errors = await validatePluginFolder(REPO_ROOT);
        assert.deepEqual(errors, []);
    });

    test("rejects reserved omarchy.* id, missing entryPoints, symlinks, ShellRoot, bare Color.*, readonly host props, and invalid Style.font tokens ({§plugin-manifest})", async () => {
        const sandbox = await mkdtemp(join(tmpdir(), "plurnk-omarchy-manifest-"));
        try {
            await mkdir(join(sandbox, "quickshell"), { recursive: true });
            await writeFile(
                join(sandbox, "quickshell/Widget.qml"),
                [
                    "import QtQuick",
                    "ShellRoot {",
                    "  readonly property var service: null",
                    "  property color c1: Commons.Color.accent",
                    "  property color c2: Color.background",
                    "  property int sz: Style.font.sm",
                    "  Text { text: 'unsafe' }",
                    "}",
                    "",
                ].join("\n"),
            );
            await symlink(join(sandbox, "quickshell/Widget.qml"), join(sandbox, "bad-link.qml"));
            await writeFile(
                join(sandbox, "manifest.json"),
                JSON.stringify({
                    schemaVersion: "1",
                    id: "omarchy.plurnk",
                    name: "Bad",
                    version: "0.1.0",
                    kinds: ["bar-widget", "service"],
                    entryPoints: { barWidget: "quickshell/Widget.qml" },
                }),
            );
            const errors = await validatePluginFolder(sandbox);
            assert.ok(errors.some((e) => e.includes("schemaVersion")));
            assert.ok(errors.some((e) => e.includes("reserved omarchy.* namespace")));
            assert.ok(errors.some((e) => e.includes("entryPoints.service")));
            assert.ok(errors.some((e) => e.includes("ShellRoot")));
            assert.ok(errors.some((e) => e.includes("unqualified Color.*")));
            assert.ok(errors.some((e) => e.includes("host-injected property readonly")));
            assert.ok(errors.some((e) => e.includes("Style.font.")));
            assert.ok(errors.some((e) => e.includes("Text.PlainText")));
            assert.ok(errors.some((e) => e.includes("symlinks are not allowed")));
        } finally {
            await rm(sandbox, { recursive: true, force: true });
        }
    });
});
