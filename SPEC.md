# `plurnk-omarchy` Specification

Standalone Omarchy Linux integration for Plurnk (`@plurnk/plurnk-service`, `@plurnk/plurnk`, and `@plurnk/plurnk-web`).

## §boundary 1. Architectural Boundary and Public Seams

`plurnk-omarchy` isolates Omarchy-specific paths, Quickshell QML plugins, theme templates, hooks, and launcher glue while consuming exclusively public Plurnk contracts and standard POSIX, XDG, and Freedesktop interfaces (https://repo.possumtech.com/plurnk/plurnk-service/issues/1679).

| Boundary | Contract |
|---|---|
| Public daemon HTTP / ACPv2 | Communicates with `plurnk-service` only over `/acp` (ACPv2 JSON-RPC 2.0 and `_plurnk/action`), `GET /notifications?passive=1` (SSE Watch with `Last-Event-ID`), and `GET /health`. Never imports private `@plurnk/*` source files or opens `plurnk.db` directly; daemon lock inspection reads only the public `$XDG_DATA_HOME/plurnk/plurnk.db.lock` metadata file to avoid waking hibernated sockets. |
| Public CLI surfaces | Invokes `plurnk` (`plurnk`, `plurnk web`, `plurnk web --app`, `plurnk share`, `plurnk --json`) and `plurnk-service` (`start`, `reload`, `config`, `config check`). |
| Zero upstream workarounds | General POSIX, XDG, ANSI, Wayland, or provider mechanisms belong in their owning repositories (`plurnk-service`, `plurnk`, `plurnk-web`, `on_the_money.js`). `plurnk-omarchy` never forks daemon logic or copies secret values into `.env` files. |
| Directory ownership | Root `manifest.json` + `quickshell/` (Quickshell `omarchy-shell` plugin), `bin/plurnk-omarchy` (idempotent lifecycle CLI), `themed/` (pure color/CSS/SVG `.tpl` assets), `hooks/` (`~/.config/omarchy/hooks/*.d` scripts), `skills/` (`SKILL.md` conformance and helpers), `packaging/` (`PKGBUILD`, `systemd`, `uwsm`/`environment.d`, Hyprland, menu, and upstream Omarchy patches), `scripts/` (validators), and `test/` (hermetic `node:test` suites). |

## §plugin-manifest 2. Root Quickshell Plugin Manifest and Symlink Law

`omarchy plugin add <git-url>` clones the target repository directly into `$XDG_CONFIG_HOME/omarchy/plugins/<id>/` and validates its root with `omarchy plugin validate`.

| Invariant | Contract |
|---|---|
| Root manifest | `manifest.json` resides at the repository root with `schemaVersion: 1`, `id: "plurnk.omarchy"` (satisfying Omarchy's `^[A-Za-z0-9][A-Za-z0-9._-]*$` grammar while avoiding the reserved `omarchy.*` namespace), `keepLoaded: true`, `kinds: ["bar-widget", "panel", "service"]`, and `entryPoints` mapping `barWidget` (`quickshell/BarWidget.qml`), `panel` (`quickshell/Panel.qml`), and `service` (`quickshell/Service.qml`). |
| Safe relative entry points | Every `entryPoints` path is relative, free of `..`, leading `/`, backslashes, and control characters, and resolves to a regular file inside the repository. |
| Zero symlinks | No symlink may exist anywhere in the repository outside `.git` (`find . -name .git -prune -o -type l`). Development verification uses Node >= 26's built-in `node:test`, Python 3 stdlib, `jq`, and `shellcheck` with zero `node_modules` directory, keeping the working tree directly valid under `omarchy plugin validate .` at all times. |
| Qt 6.12 & `omarchy-shell` QML | Entry points extend `Item` (`BarWidget` or `Item`), never `ShellRoot`, qualify `Commons.Color` via `import qs.Commons as Commons`, expose `open(payloadJson)` and `close()` on `Panel.qml`, and centralize background daemon observation inside singleton `Service.qml` rather than per-monitor `BarWidget.qml` instances. |

## §packaging-lifecycle 3. Packaging, `systemd` Hibernation, and Credential Hygiene

`plurnk-omarchy` cooperates with Omarchy's `pacman` / `yay` / `omarchy update` and `mise` runtime model without background self-updaters or destructive dotfile mutations.

| Surface | Contract |
|---|---|
| Arch / AUR `PKGBUILD` & `mise` | `packaging/PKGBUILD` installs `plurnk-omarchy` into `/usr/share/plurnk-omarchy` and `/usr/bin/plurnk-omarchy`, reusing system `nodejs` (>= 26) or `omarchy-mise` Node >= 26 shims (`$XDG_DATA_HOME/mise/shims`) and stamping `PLURNK_SERVICE_UPDATEABLE=0` so `plurnk update` refreshes only model catalogs and never instructs package-managed users to run `npm install -g`. |
| Scale-to-zero `plurnk.socket` | `bin/plurnk-omarchy install` installs user-scope `$XDG_CONFIG_HOME/systemd/user/plurnk.socket` (`ListenStream=127.0.0.1:1066`) and `plurnk.service` alongside a drop-in `$XDG_CONFIG_HOME/systemd/user/plurnk.service.d/omarchy.conf` that pins resolved absolute `node` and `plurnk-service` binaries (surviving `mise` / `~/.local/bin` `PATH` isolation under `systemd --user`), sets `PLURNK_SERVICE_UPDATEABLE=0` and `PLURNK_SERVICE_IDLE_EXIT_SEC=300`, disables `plurnk.service` direct autostart, enables `plurnk.socket`, and configures `PLURNK_CLIENT_AUTOSTART=0` so CLI calls wake the supervised socket rather than spawning an unsupervised daemon. |
| `uwsm` / `environment.d` credentials | Provider API keys live in `$XDG_CONFIG_HOME/environment.d/50-plurnk.conf` (`mode 0600`) or file-backed credential paths (`*_API_KEY_FILE`), never in `~/.config/plurnk/.env` or committed files. |
| Consent-gated dotfile installation | `bin/plurnk-omarchy install` and `uninstall` touch only `plurnk-omarchy`-owned files (`systemd/user/plurnk.service.d/omarchy.conf`, `hypr/plurnk-windowrules.conf`, `~/.config/omarchy/plugins/plurnk.omarchy`) without clobbering existing user files unless `--force` is passed, support `--dry-run`, and leave optional `omarchy-menu.jsonc` snippets opt-in (`--with-menu`). |

## §agent-launcher 4. `omarchy-agent`, `~/Work`, and Desktop Window Alignment

| Surface | Contract |
|---|---|
| `~/Work` directory fallback | Matching `bin/omarchy-agent`, `bin/plurnk-omarchy launch` (TUI) and `bin/plurnk-omarchy prompt` switch from `$HOME` into `$HOME/Work` when `$PWD == "$HOME"` and `$HOME/Work` exists, avoiding workspace-root trust friction on `$HOME`. |
| TUI & Web app identity | TUI launches via `omarchy-launch-tui --app-id=org.omarchy.plurnk` when inside an Omarchy session (falling back to inline `exec plurnk` when `--inline` is passed or `omarchy-launch-tui` is absent). `bin/plurnk-omarchy web` invokes `plurnk web --app` (falling back to `plurnk web`). `packaging/hypr/plurnk-windowrules.conf` provides matching Hyprland window rules for `org.omarchy.plurnk`, `org.plurnk.Plurnk`, and `plurnk`. |
| Upstream `omacom/omarchy` integration | Because upstream `bin/omarchy-default-agent`, `bin/omarchy-agent`, and `bin/omarchy-install-ai-cli` dispatch from a closed `case "$agent"` table under `/usr/share/omarchy/bin`, `plurnk-omarchy` never monkey-patches pacman-owned `/usr/share/omarchy/bin/*` files; instead, it ships `packaging/upstream/omacom-omarchy-agent.patch` (`resume_supported=true`, `--session`, `--continue`, prompt forwarding) for upstream inclusion alongside standalone menu (`packaging/extensions/omarchy-menu.jsonc.example`) and keybinding integration. |
