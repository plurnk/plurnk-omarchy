# `themed/`

Pure color, CSS, and *Papercraft* SVG templates (`INSTALLED_THEME_DENIED`-safe) plus the OKLCH WCAG 2.1 AA theme synthesizer (`{§theme-sync}`, `{§papercraft-icon}`):

- `plurnk-web.css.tpl` — Omarchy `colors.toml` template installed into `$XDG_CONFIG_HOME/omarchy/themed/`.
- `plurnk-term.conf.tpl` — 16-slot ANSI role map for `@plurnk/plurnk` Term (`OSC 4` / `10` / `11` live retinting).
- `plurnk.svg.tpl` — *Papercraft* launcher icon overlay (`$XDG_CONFIG_HOME/omarchy/icons/papercraft/plurnk.svg.tpl`).
- `sync_theme.py` — Atomic publisher (`plurnk-omarchy theme sync`) generating `$XDG_CONFIG_HOME/plurnk/theme.css` (`>= 4.5:1` contrast + Hyprland `decoration:rounding`) and `conf.d/20-omarchy-theme.conf`.
