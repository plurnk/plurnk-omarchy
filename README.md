# plurnk-omarchy

Standalone [Omarchy](https://omarchy.org/) Linux integration for
[Plurnk](https://github.com/plurnk/plurnk), built strictly over public Plurnk
daemon (`:1066` `/acp`, `/notifications?passive=1`, `/health`), CLI (`plurnk`,
`plurnk-service`), and POSIX/XDG seams.

## Layout

| Path | Purpose |
|---|---|
| `manifest.json`, `quickshell/` | First-class `omarchy-shell` Quickshell plugin (`plurnk.omarchy`: bar widget, `202` proposal review panel, and headless OS agent service) |
| `bin/plurnk-omarchy` | Non-destructive lifecycle CLI (`install`, `uninstall`, `status`, `validate`, `launch`, `prompt`, `web`, `theme sync`, `models sync`, `models status`, `skills check`, `crash`, `usage sync`, `ask`, `settle`, `cancel`) |
| `themed/`, `hooks/` | Omarchy `colors.toml` / `.svg.tpl` templates and `theme-set.d` live-reload hooks |
| `models/` | Zero-copy `omarchy models` local & tailnet provider synchronization (`conf.d/50-omarchy-models.conf`) |
| `skills/` | Omarchy `SKILL.md` `skill://` conformance (`check_skills.py`), `coredumpctl` crash handoff (`crash_handoff.py`), and `omarchy.agents` usage/spend telemetry (`sync_usage.py`, `omarchy-agent-usage-plurnk`) |
| `packaging/` | AUR (`packaging/aur/{plurnk-bin,plurnk-omarchy}`) & `omarchy-pkgs` (`packaging/omarchy-pkgs/pkgbuilds/{plurnk,plurnk-omarchy}`) recipes, `Plurnk Term` `.desktop` launcher & `hicolor` icons, `plurnk.socket` scale-to-zero drop-in, `uwsm` `environment.d` template, Hyprland Lua/conf window rules (`plurnk-windowrules.lua`), `omarchy-menu.jsonc` extension, and upstream `omacom/omarchy` patch |
| `SPEC.md`, `scripts/`, `test/` | Authoritative tagged contract, zero-symlink validators, and hermetic `node:test` verification suite |

## Quick Start on Omarchy

1. **Install via `pacman`** (prebuilt packages for `x86_64`, `aarch64`, `riscv64`, and `loong64`, or build locally with `makepkg -si` from `packaging/aur/{plurnk-bin,plurnk-omarchy}`):
   ```bash
   (
     tmp=$(mktemp -d) && trap 'rm -rf "$tmp"' EXIT && cd "$tmp" &&
     curl -fsSLO "https://github.com/plurnk/plurnk-omarchy/releases/download/v0.1.3/plurnk-bin-12.0.0-1-$(uname -m).pkg.tar.zst" \
          -fsSLO "https://github.com/plurnk/plurnk-omarchy/releases/download/v0.1.3/plurnk-omarchy-0.1.3-1-any.pkg.tar.zst" &&
     sudo pacman -U "./plurnk-bin-12.0.0-1-$(uname -m).pkg.tar.zst" "./plurnk-omarchy-0.1.3-1-any.pkg.tar.zst"
   )

   # Or once curated in [omarchy]:
   omarchy install ai cli plurnk
   ```
   *(Standalone user-space alternative without `pacman`: `npm install -g --ignore-scripts @plurnk/plurnk @plurnk/plurnk-service`)*
2. **Configure desktop-wide provider credentials** (`mode 0600` for `uwsm` and `systemd --user`):
   ```bash
   install -d -m 0700 ~/.config/environment.d
   install -m 0600 /usr/share/plurnk-omarchy/packaging/environment.d/50-plurnk.conf.example ~/.config/environment.d/50-plurnk.conf
   # Edit ~/.config/environment.d/50-plurnk.conf with your provider key(s), or configure *_API_KEY_FILE
   ```
3. **Enable `plurnk.socket` scale-to-zero hibernation, theme/model sync & Quickshell plugin** *(run automatically by `omarchy install ai cli plurnk`)*:
   ```bash
   plurnk-omarchy install
   # Or add the Quickshell plugin directly from git:
   omarchy plugin add https://github.com/plurnk/plurnk-omarchy.git --section right --yes
   ```

## Quickshell `omarchy-shell` IPC (`plurnk.omarchy`)

```bash
omarchy-shell shell toggle plurnk.omarchy '{}'
omarchy-shell plurnk.omarchy status
omarchy-shell plurnk.omarchy proposals
omarchy-shell plurnk.omarchy ask '{"prompt":"Summarize git status","mode":"read-only"}'
```

## Verification

```bash
./scripts/check.sh
```
