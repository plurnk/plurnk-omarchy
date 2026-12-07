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
python_files=()
for f in hooks/* hooks/*.d/* skills/*; do
    [[ -f $f && $f != *.md ]] || continue
    first_line=$(head -n 1 "$f" 2>/dev/null || true)
    if [[ $f == *.py || $first_line == *python* ]]; then
        python_files+=("$f")
    else
        shell_files+=("$f")
    fi
done
shellcheck -x "${shell_files[@]}"
pkg_shell_files=()
for pf in packaging/PKGBUILD packaging/*.install packaging/omarchy-pkgs/pkgbuilds/*/PKGBUILD packaging/omarchy-pkgs/pkgbuilds/*/*.install packaging/aur/*/PKGBUILD packaging/aur/*/*.install; do
    [[ -f $pf ]] && pkg_shell_files+=("$pf")
done
if (( ${#pkg_shell_files[@]} > 0 )); then
    shellcheck -s bash -e SC2034,SC2154 "${pkg_shell_files[@]}"
fi

for py in quickshell/*.py themed/*.py models/*.py "${python_files[@]}"; do
    [[ -f $py ]] || continue
    python3 -B -m py_compile "$py"
    rm -rf "$(dirname "$py")/__pycache__"
done

node --test 'test/**/*.test.mjs'
