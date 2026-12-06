#!/usr/bin/env bash
# {§boundary} {§plugin-manifest} Repository verification gate (zero-symlink, hermetic).
set -euo pipefail

ROOT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT_DIR"

node scripts/spec-check.mjs "$ROOT_DIR"
node scripts/validate-plugin.mjs "$ROOT_DIR"

shell_files=(
    bin/plurnk-omarchy
    scripts/check.sh
    .githooks/commit-msg
    .githooks/pre-push
)
for f in hooks/*; do
    [[ -f $f && $f != *.md ]] && shell_files+=("$f")
done
shellcheck -x "${shell_files[@]}"

for py in quickshell/*.py; do
    [[ -f $py ]] || continue
    python3 -m py_compile "$py"
    rm -rf "$(dirname "$py")/__pycache__"
done

node --test 'test/**/*.test.mjs'
