#!/usr/bin/env bash
# Managed by plurnk-omarchy ({§theme-sync}) — live theme-set hook for Plurnk Web & Term.
set -euo pipefail

LOCK_FILE="${XDG_RUNTIME_DIR:-/tmp}/omarchy-theme-set.lock"
exec {theme_lock}>"$LOCK_FILE"
flock "$theme_lock"

if command -v plurnk-omarchy >/dev/null 2>&1; then
    exec plurnk-omarchy theme sync
fi

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ -x "$SCRIPT_DIR/../../bin/plurnk-omarchy" ]]; then
    exec "$SCRIPT_DIR/../../bin/plurnk-omarchy" theme sync
fi
