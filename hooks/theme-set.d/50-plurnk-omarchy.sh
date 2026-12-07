#!/usr/bin/env bash
# Managed by plurnk-omarchy ({§theme-sync}) — live theme-set hook for Plurnk Web & Term.
set -euo pipefail

LOCK_FILE="${XDG_RUNTIME_DIR:-/tmp}/omarchy-theme-set.lock"
exec {theme_lock}>"$LOCK_FILE"
flock "$theme_lock"

if command -v plurnk-omarchy >/dev/null 2>&1; then
    exec plurnk-omarchy theme sync
fi

SOURCE_PATH=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null || printf '%s' "${BASH_SOURCE[0]}")
SCRIPT_DIR=$(cd -- "$(dirname -- "$SOURCE_PATH")" && pwd)
for candidate in \
    "$SCRIPT_DIR/../../bin/plurnk-omarchy" \
    "${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/plugins/plurnk.omarchy/bin/plurnk-omarchy" \
    "/usr/share/plurnk-omarchy/bin/plurnk-omarchy"; do
    if [[ -x $candidate ]]; then
        exec "$candidate" theme sync
    fi
done
