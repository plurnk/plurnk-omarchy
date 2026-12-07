# `hooks/`

Omarchy desktop event hooks installed under `$XDG_CONFIG_HOME/omarchy/hooks/`:

- `theme-set.d/50-plurnk-omarchy.sh` (`{§theme-sync}`) — serializes under `${XDG_RUNTIME_DIR:-/tmp}/omarchy-theme-set.lock` and runs `plurnk-omarchy theme sync` on every `omarchy theme set <name>`, updating `$XDG_CONFIG_HOME/plurnk/theme.css` and `PLURNK_WEB_THEME_COLOR` and sending `plurnk-service reload` only when `plurnk.service` is actively running.
