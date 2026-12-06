// {§boundary} Unit tests for Conventional Commit and branch naming policy.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { validateBranchName, validateCommitMessage } from "../scripts/conventional.mjs";

describe("conventional policy ({§boundary})", () => {
    test("accepts main and typed kebab-case branches ({§boundary})", () => {
        assert.deepEqual(validateBranchName("main"), []);
        assert.deepEqual(validateBranchName("chore/foundation-lifecycle-1"), []);
        assert.deepEqual(validateBranchName("feat/quickshell-plugin-2"), []);
        assert.equal(validateBranchName("feature/bad").length, 1);
        assert.equal(validateBranchName("feat/UPPER").length, 1);
    });

    test("enforces one-line conventional commits, <= 100 chars, no direct main commits ({§boundary})", () => {
        assert.deepEqual(
            validateCommitMessage("chore: establish repository architecture (#1)\n", {
                branch: "chore/foundation-lifecycle-1",
            }),
            [],
        );
        assert.deepEqual(
            validateCommitMessage("Merge branch 'chore/foundation-lifecycle-1' (#1)\n", {
                branch: "main",
                merging: true,
            }),
            [],
        );
        assert.match(
            validateCommitMessage("chore: direct commit (#1)\n", { branch: "main", merging: false })[0],
            /direct commits on 'main' are forbidden/,
        );
        assert.match(
            validateCommitMessage("chore: has body (#1)\n\nextra line\n", {
                branch: "chore/foundation-lifecycle-1",
            })[0],
            /one-liner doctrine/,
        );
        assert.match(
            validateCommitMessage(`chore: ${"x".repeat(96)} (#1)\n`, {
                branch: "chore/foundation-lifecycle-1",
            })[0],
            /exceeds 100 characters/,
        );
    });
});
