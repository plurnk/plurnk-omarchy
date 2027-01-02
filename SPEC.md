# `plurnk-omarchy` Specification

Standalone Omarchy Linux integration for Plurnk (`@plurnk/plurnk-service`, `@plurnk/plurnk`, and `@plurnk/plurnk-web`).

## §boundary 1. Architectural Boundary and Public Seams

`plurnk-omarchy` isolates Omarchy-specific paths, Quickshell QML plugins, theme templates, hooks, and launcher glue while consuming exclusively public Plurnk contracts and standard POSIX, XDG, and Freedesktop interfaces (https://repo.possumtech.com/plurnk/plurnk-service/issues/1679).

| Boundary | Contract |
|---|---|
| Public daemon HTTP / ACPv2 | Communicates with `plurnk-service` only over `/acp` (ACPv2 JSON-RPC 2.0 and `_plurnk/action`), `GET /notifications?passive=1` (SSE Watch with `Last-Event-ID`), and `GET /health`. Never imports private `@plurnk/*` source files or opens `plurnk.db` directly; daemon lock inspection reads only the public `$XDG_DATA_HOME/plurnk/plurnk.db.lock` metadata file to avoid waking hibernated sockets. |
| Public CLI surfaces | Invokes `plurnk` (`plurnk`, `plurnk web`, `plurnk web --app`, `plurnk share`, `plurnk --json`) and `plurnk-service` (`start`, `reload`, `usage`, `config`, `config check`). |
| Zero upstream workarounds | General POSIX, XDG, ANSI, Wayland, or provider mechanisms belong in their owning repositories (`plurnk-service`, `plurnk`, `plurnk-web`, `on_the_money.js`). `plurnk-omarchy` never forks daemon logic or copies secret values into `.env` files. |
| Directory ownership | Root `manifest.json` + `quickshell/` (Quickshell `omarchy-shell` plugin), `bin/plurnk-omarchy` (idempotent lifecycle CLI), `themed/` (pure color/CSS/SVG `.tpl` assets), `models/` (`omarchy models` local & tailnet provider synchronization), `hooks/` (`~/.config/omarchy/hooks/*.d` scripts), `skills/` (`SKILL.md` conformance and helpers), `packaging/` (`PKGBUILD`, `systemd`, `uwsm`/`environment.d`, Hyprland, menu, and upstream Omarchy patches), `scripts/` (validators), and `test/` (hermetic `node:test` suites). |

## §plugin-manifest 2. Root Quickshell Plugin Manifest and Symlink Law

`omarchy plugin add <git-url>` clones the target repository directly into `$XDG_CONFIG_HOME/omarchy/plugins/<id>/` and validates its root with `omarchy plugin validate`.

| Invariant | Contract |
|---|---|
| Root manifest | `manifest.json` resides at the repository root with `schemaVersion: 1`, `id: "plurnk.omarchy"` (satisfying Omarchy's `^[A-Za-z0-9][A-Za-z0-9._-]*$` grammar while avoiding the reserved `omarchy.*` namespace), `keepLoaded: true`, `kinds: ["bar-widget", "panel", "service"]`, and `entryPoints` mapping `barWidget` (`quickshell/BarWidget.qml`), `panel` (`quickshell/Panel.qml`), and `service` (`quickshell/Service.qml`). |
| Safe relative entry points | Every `entryPoints` path is relative, free of `..`, leading `/`, backslashes, and control characters, and resolves to a regular file inside the repository. |
| Zero symlinks | No symlink may exist anywhere in the repository outside `.git` (`find . -name .git -prune -o -type l`). Development verification uses Node >= 26's built-in `node:test`, Python 3 stdlib, `jq`, and `shellcheck` with zero `node_modules` directory, keeping the working tree directly valid under `omarchy plugin validate .` at all times. |
| Qt 6.12 & `omarchy-shell` QML | Entry points extend `Item` (`BarWidget` or `Item`), never `ShellRoot`, qualify `Commons.Color` via `import qs.Commons as Commons`, keep host-injected properties (`service`, `shell`, `manifest`, `omarchyPath`, `pluginRegistry`, `barWidgetRegistry`) writable, declare `textFormat: Text.PlainText` on every `Text` element (preventing `Text.AutoText` rich-text parsing of untrusted diffs/prompts), use valid `Style.font` tokens (`caption`, `bodySmall`, `body`, `subtitle`, `title`, `heading`, `display`, `displayLarge`, `icon*`), expose `open(payloadJson)`, `close()`, and `opened` on `Panel.qml`, and centralize background daemon observation inside singleton `Service.qml` rather than per-monitor `BarWidget.qml` instances. |

## §packaging-lifecycle 3. Packaging, `systemd` Hibernation, and Credential Hygiene

`plurnk-omarchy` cooperates with Omarchy's `pacman` / `yay` / `omarchy update` and `mise` runtime model without background self-updaters or destructive dotfile mutations.

| Surface | Contract |
|---|---|
| Arch AUR & `omarchy-pkgs` recipes | `scripts/update-pkgbuilds.mjs` synchronizes `packaging/aur/plurnk-bin/{PKGBUILD,.SRCINFO}` and `packaging/omarchy-pkgs/pkgbuilds/plurnk/PKGBUILD` against SHA-1/SHA-512-verified `@plurnk/plurnk` npm releases. `packaging/aur/plurnk-bin/{PKGBUILD,.SRCINFO}` (`pkgname=plurnk-bin`, `arch=('x86_64' 'aarch64' 'riscv64' 'loong64')`, `provides=("plurnk=${pkgver}" 'plurnk-service')`, `conflicts=('plurnk' 'plurnk-git')`) and `packaging/aur/plurnk-omarchy/{PKGBUILD,plurnk-omarchy.install,.SRCINFO}` (`arch=('any')`, `#tag=v${pkgver}`) provide multi-architecture Arch User Repository and GitHub Release `pacman -U` recipes (`npm install --os=linux --cpu="${_arch}" --libc=glibc`). `packaging/omarchy-pkgs/pkgbuilds/plurnk/{PKGBUILD,.omarchy/package.json}` (`pkgname=plurnk`, `arch=('x86_64' 'aarch64')`, `conflicts=('plurnk-bin' 'plurnk-git')` for clean AUR/Release-to-curated upgrades) packages `@plurnk/plurnk` and `@plurnk/plurnk-service` under `/usr/lib/plurnk` on `omarchy-pkgs`'s `fast` release ring against Arch's `nodejs>=26` (pruning foreign OS/arch/musl prebuilds, installing `/usr/bin/{plurnk,plurnk-service}` wrappers with `PLURNK_SERVICE_UPDATEABLE=0` so `service.update` is disabled by operator policy rather than instructing package-managed users to run `npm install -g`, plus `plurnk.desktop`, `hicolor` scalable/symbolic/raster icons including `plurnk-symbolic.svg`, manpages, shell completions, `/usr/lib/systemd/user/plurnk.{service,socket}`, and `90-plurnk.preset`). `packaging/PKGBUILD` and `packaging/omarchy-pkgs/pkgbuilds/plurnk-omarchy/{PKGBUILD,plurnk-omarchy.install,.omarchy/package.json}` depend on `plurnk`, declare `checkdepends=('nodejs>=26' 'shellcheck')` with an unconditional `./scripts/check.sh` `check()`, pin an immutable upstream commit (`#commit=${_commit}`), copy the full adapter tree including `LICENSE` and `scripts/` via `cp -a --no-preserve=ownership` into `/usr/share/plurnk-omarchy` (keeping `/usr/bin/plurnk-omarchy validate` and `install` self-contained), strip `go-w` permission bits across `${pkgdir}/usr` for `check_package_owners`, install system-wide `omarchy-agent-plurnk.desktop`, `hicolor` icons, `/usr/lib/systemd/user/plurnk.service.d/10-plurnk-omarchy.conf`, and `/usr/lib/environment.d/50-plurnk-omarchy.conf`, and enable `plurnk.socket` globally in `plurnk-omarchy.install`. |
| Scale-to-zero `plurnk.socket` & XDG `conf.d` | `bin/plurnk-omarchy install` installs user-scope `$XDG_CONFIG_HOME/systemd/user/plurnk.socket` (`ListenStream=127.0.0.1:1066`) and `plurnk.service` alongside `$XDG_CONFIG_HOME/systemd/user/plurnk.service.d/omarchy.conf` (pinning resolved absolute `node` and `plurnk-service` binaries under `systemd --user` and setting `PLURNK_SERVICE_UPDATEABLE=0` + `PLURNK_SERVICE_IDLE_EXIT_SEC=300`), writes `$XDG_CONFIG_HOME/plurnk/conf.d/10-omarchy-desktop.conf` (`0600`, setting `PLURNK_SERVICE_UPDATEABLE=0`, `PLURNK_SERVICE_HOST_EFFECT_BURST_MAX=25`, and `PLURNK_SERVICE_EXEC_ENV_INCLUDE=OMARCHY_PATH,WAYLAND_DISPLAY,DISPLAY,DBUS_SESSION_BUS_ADDRESS,HYPRLAND_INSTANCE_SIGNATURE,XDG_CURRENT_DESKTOP,XDG_SESSION_TYPE` so both the daemon and offline `plurnk-service config check` share one Stage 1 cascade), registers `50-plurnk-omarchy.sh` via `omarchy-hook-install theme-set` when available, disables `plurnk.service` direct autostart, enables `plurnk.socket`, and configures `PLURNK_CLIENT_AUTOSTART=0` + `PLURNK_CLIENT_NOTIFY=1` in `$XDG_CONFIG_HOME/environment.d/50-plurnk-omarchy.conf`. |
| Encrypted & file-backed credentials | Provider API keys live in the encrypted daemon secret store (`plurnk daemon config set <KEY>`) or file-backed credential paths (`*_API_KEY_FILE`), never as plaintext keys in `environment.d`, `~/.config/plurnk/.env`, or committed files (`packaging/environment.d/50-plurnk.conf.example` holds non-secret desktop overrides only). |
| Consent-gated dotfile installation | `bin/plurnk-omarchy install` and `uninstall` touch only `plurnk-omarchy`-owned files (`systemd/user/plurnk.service.d/omarchy.conf`, `plurnk/conf.d/10-omarchy-desktop.conf`, `environment.d/50-plurnk-omarchy.conf`, `hypr/plurnk-windowrules.{lua,conf}`, `~/.config/omarchy/plugins/plurnk.omarchy`) without clobbering existing user files unless `--force` is passed, support `--dry-run`, and leave optional `omarchy-menu.jsonc` snippets opt-in (`--with-menu`). |

## §agent-launcher 4. `omarchy-agent`, `~/Work`, and Desktop Window Alignment

| Surface | Contract |
|---|---|
| `~/Work` directory fallback | Matching `bin/omarchy-agent`, `bin/plurnk-omarchy launch` (TUI) and `bin/plurnk-omarchy prompt` switch from `$HOME` into `$HOME/Work` when `$PWD == "$HOME"` and `$HOME/Work` exists, avoiding workspace-root trust friction on `$HOME`. |
| TUI & Web app identity | `packaging/applications/omarchy-agent-plurnk.desktop` registers `Name=Plurnk Term` (`Comment=Start Plurnk Term`, `Exec=plurnk-omarchy launch --app-id=org.omarchy.plurnk`, `Icon=omarchy-agent-plurnk`, `X-Omarchy-Titlebar-Icon=omarchy-agent-plurnk-logo`, `StartupWMClass=org.omarchy.plurnk`, `X-Omarchy-Dock-Click=new`) alongside `@plurnk/plurnk`'s `plurnk.desktop` (`Name=Plurnk`, `Exec=plurnk web --app`, `Icon=plurnk`). TUI launches via `omarchy-launch-tui --app-id=org.omarchy.plurnk` when inside an Omarchy session (falling back to inline `exec plurnk` when `--inline` is passed or `omarchy-launch-tui` is absent). `bin/plurnk-omarchy web` invokes `plurnk web --app [--app-id <id>]` (or `plurnk web` when `--browser` is passed). `packaging/hypr/plurnk-windowrules.lua` (`o.window(...)` for Omarchy's Lua `hyprland.lua`) and `packaging/hypr/plurnk-windowrules.conf` provide matching Hyprland window rules for `org.omarchy.plurnk`, `org.plurnk.Plurnk`, and `plurnk`. |
| Upstream `omacom/omarchy` integration & `--yolo` burst breaker | Because upstream `bin/omarchy-default-agent`, `bin/omarchy-agent`, `bin/omarchy-agent-resume`, and `bin/omarchy-install-ai-cli` dispatch from closed `case "$agent"` tables under `/usr/share/omarchy/bin`, `plurnk-omarchy` never monkey-patches pacman-owned `/usr/share/omarchy/bin/*` files; instead, it ships `packaging/upstream/omacom-omarchy-agent.patch` (`omarchy-default-agent`, `omarchy-agent` with `plurnk --yolo` paired with `PLURNK_SERVICE_HOST_EFFECT_BURST_MAX=25` so runaway bursts trip back to `202` review in `plurnk.omarchy`, `--model` routing for `omarchy-local/<recipe>` and `omarchy-peer-<host>/<recipe>`, `agent == "pi"` overlay guard, `--session`/`--continue` -> `session1`, interactive prompt retention in `Plurnk Term`, `omarchy-agent-resume`, `omarchy-agent-instructions`, `omarchy-install-ai-cli-plurnk`, `default/applications/omarchy-agent-plurnk.desktop`, and `icons/{papercraft,arcade}/omarchy-agent-plurnk{,-logo}.svg.tpl`) alongside standalone menu (`packaging/extensions/omarchy-menu.jsonc.example`) and keybinding integration. |

## §watch-bridge 5. Passive Watch SSE Bridge and Socket Hibernation Preservation

`quickshell/bridge.py` mediates between `Service.qml` and Plurnk's `:1066` HTTP/WebSocket endpoints using Python 3 standard-library transports only.

| Invariant | Contract |
|---|---|
| Hibernation-safe local probing | On local loopback targets (`127.0.0.1` / `localhost` / `[::1]`) unless `--always-connect` is passed, `bridge.py watch` inspects `$XDG_DATA_HOME/plurnk/plurnk.db.lock` (`pid` liveness via `kill(pid, 0)`) before opening a TCP socket. When no live daemon owns the lock or after `xyz.plurnk.service.hibernating` arrives on the Watch stream, the bridge emits `daemonState: "hibernated"` and monitors the lockfile path without connecting to `:1066`, ensuring passive bar observation never wakes `plurnk.socket` out of `0 MB` RSS hibernation. |
| Passive SSE & `Last-Event-ID` | Connects to `GET /notifications?passive=1` (`Accept: text/event-stream`), forwarding `Last-Event-ID` across transient disconnects (`1.5s` exponential backoff capped at `30s`) and clearing `Last-Event-ID` upon `xyz.plurnk.notifications.resync` to hydrate a fresh `xyz.plurnk.notifications.snapshot`. |
| Watch state reduction | Reduces `xyz.plurnk.notifications.snapshot`, `workspace/*`, `session/*`, `loop/started`, `loop/parked`, `loop/proposal`, `loop/interaction`, `loop/gate-settled`, `loop/terminated`, and `xyz.plurnk.service.hibernating` into single-line JSON snapshots on `stdout` (`workspaces`, `sessions`, `activeSessionsCount`, `runningChildrenCount`, `streamingCount`, `proposals`, `interactions`, `attentionCount`). |

## §bar-widget 6. `plurnk.omarchy` Bar Widget (`quickshell/BarWidget.qml`)

| Surface | Contract |
|---|---|
| Singleton service binding | `BarWidget.qml` extends `qs.Ui.BarWidget` (`moduleName: "plurnk.omarchy"`) and reads state solely from `bar.shell.serviceFor("plurnk.omarchy")`, opening zero per-monitor timers or processes. |
| Status & attention chrome | Renders `PlurnkIcon.qml` using `Commons.Color` and `Style` tokens: muted while `hibernated`, active indicator when sessions are `running`, and an urgent/warning badge + count whenever `attentionCount > 0` (`loop/proposal` or `loop/interaction` awaiting operator action). |
| Pointer actions | Left-click toggles `Panel.qml` via `bar.shell.toggle("plurnk.omarchy", "{}")`; middle-click opens `plurnk-omarchy web`; right-click launches `plurnk-omarchy launch`. |

## §proposal-panel 7. Interactive Proposal Review & Session Panel (`quickshell/Panel.qml`)

| Surface | Contract |
|---|---|
| Lifecycle & layer-shell overlay | `Panel.qml` renders inside a Wayland `PanelWindow` (`WlrLayershell.layer: WlrLayer.Overlay`, `namespace: "plurnk-omarchy-panel"`), exposes `open(payloadJson)` and `close()`, calls `shell.hide("plurnk.omarchy")` on user dismissal (`Esc` or outside scrim click) without disturbing tiled Hyprland windows, and follows `Commons.Color.popups.*`, `Style.duration()`, and `Style.cornerRadius` (including `0px` square-corner themes). |
| `202` proposal inspection & settlement | Lists pending `review` proposals and `elicitation` questions with workspace/session provenance, operation/command or target file path, unified diff preview (`subject.diff.patch` / `body`), and **Accept**, **Reject**, **Cancel Loop**, and **Open in Plurnk** controls settled over `/acp` (`initialize` -> `session/resume` `<workspaceId>#<sessionName>` -> `session/request_permission` outcome or `session/cancel`). |
| Session & launcher controls | Displays active and recent sessions (distinguishing root sessions from `work`/`fork` child sessions, lifecycle state, and latest reply excerpt) plus quick actions for **Terminal**, **Web App**, and **New Session in Focused Folder**. |

## §headless-service 8. Headless OS Agent Service & IPC (`quickshell/Service.qml`)

| Surface | Contract |
|---|---|
| Quickshell `ShellIpc` & CLI seam | `Service.qml` registers `ShellIpc { target: "plurnk.omarchy" }` exposing `status()`, `proposals()`, `settle(payloadJson)`, `cancel(payloadJson)`, `ask(payloadJson)`, `wake()`, and `refresh()`, mirrored on the command line via `plurnk-omarchy ask`, `plurnk-omarchy settle`, and `plurnk-omarchy cancel`. |
| Consent-preserving `ask` modes | Headless queries attach or create their target workspace/session via ACPv2 `session/new` (`_meta.plurnk.create: true`) without exposing provider API keys to callers, then await `session/update` `state_update` transitions after `session/prompt` admission: `mode: "read-only"` (default) auto-rejects any `session/request_permission` gate until `state: "idle"` and returns `{ ok, sessionId, reply, rejectedProposals }`; `mode: "review"` admits the prompt under `_meta.plurnk.proposalPolicy: "review"` (`control: false`, `interactive: false`) and returns on `state: "requires_action"` or `state: "idle"` so proposed edits queue safely in the `plurnk.omarchy` proposal panel for human confirmation. |

## §theme-sync 9. Live Theme, Hyprland Rounding, and Terminal Palette Synchronization

`plurnk-omarchy` synchronizes Omarchy's active `colors.toml` and live Hyprland rounding across Plurnk Web and Plurnk Term without executable theme payloads or daemon restarts.

| Surface | Contract |
|---|---|
| `INSTALLED_THEME_DENIED`-safe templates | `themed/plurnk-web.css.tpl` and `themed/plurnk-term.conf.tpl` contain pure CSS / color tokens only (zero Lua, scripts, terminal command overrides, or `!important`), installed by `bin/plurnk-omarchy install` into `$XDG_CONFIG_HOME/omarchy/themed/`. Plurnk Term (`@plurnk/plurnk` 16-color ANSI SGR + `OSC 11` ground detection) retints live automatically when Omarchy updates terminal `OSC 4` / `10` / `11` slots. |
| OTM 5-S cascade, WCAG AA & Hyprland rounding | `themed/sync_theme.py` (`plurnk-omarchy theme sync`) parses `$XDG_STATE_HOME/omarchy/current/theme/colors.toml` (or `--colors-file`), queries `hyprctl -j getoption decoration:rounding` (`--radius` override, `8px` default), locks single-polarity `:root, [data-theme="light"], [data-theme="dark"] { color-scheme: <mode>; }` (preventing `<html>`/`<body>` split-brain), sets `--omarchy-radius` and `--otm-border-radius` (collapsing stadium pills cleanly at `0px` via `calc(var(--otm-border-radius) * 999)` without `!important`), and tunes OKLCH lightness (`L`) across the 23 irreducible `--otm-*` and `--plurnk-*` tokens so every foreground/muted/heading/button/diff/semantic contrast pair achieves WCAG 2.1 AA (`>= 4.5:1`) in both dark and light themes. |
| Atomic XDG publication & hibernation-safe reload | `hooks/theme-set.d/50-plurnk-omarchy.sh` serializes on `${XDG_RUNTIME_DIR:-/tmp}/omarchy-theme-set.lock`, atomically publishes `$XDG_CONFIG_HOME/plurnk/theme.css` (`0644`) and `$XDG_CONFIG_HOME/plurnk/conf.d/20-omarchy-theme.conf` (`0600`, `PLURNK_WEB_THEME_COLOR`), and triggers `plurnk-service reload` (`SIGHUP` -> Watch `config/changed` live `<link>` swap) **only** when `$XDG_DATA_HOME/plurnk/plurnk.db.lock` holds a live PID, leaving hibernated `plurnk.socket` daemons asleep. |

## §papercraft-icon 10. Multi-Set Launcher & Titlebar Icons (`themed/`, `packaging/icons/`)

| Surface | Contract |
|---|---|
| *Papercraft* & *Arcade* user-set overlays | `bin/plurnk-omarchy install` installs themed `.svg.tpl` overlays for both built-in Omarchy themed icon sets — *Papercraft* (`themed/plurnk.svg.tpl`, `themed/icons/papercraft/omarchy-agent-plurnk{,-logo}.svg.tpl`) and *Arcade* (`themed/icons/arcade/{plurnk,omarchy-agent-plurnk,omarchy-agent-plurnk-logo}.svg.tpl`, drawn on Omarchy's 16x16 grid of `28`-unit `crispEdges` pixels) — into `$XDG_CONFIG_HOME/omarchy/icons/{papercraft,arcade}/`. `omarchy-theme-set-icons` renders `{{ icon_main }}`, `{{ icon_main_end }}`, `{{ icon_mark }}`, `{{ icon_paper }}`, `{{ icon_body }}`, `{{ icon_edge }}`, `{{ icon_ink }}`, and `{{ icon_shadow }}` from `omarchy-theme-icon-palette` into `$XDG_STATE_HOME/omarchy/current/icons/*.svg` and links `$XDG_DATA_HOME/icons/hicolor/scalable/apps/*.svg` on every theme or icon-set switch. |
| *Original* / Freedesktop `hicolor` fallbacks | `packaging/icons/hicolor/scalable/apps/{plurnk,omarchy-agent-plurnk,omarchy-agent-plurnk-logo}.svg` provide static Freedesktop `hicolor` SVGs for `omarchy icons set original` and non-themed desktops. Packaged installs place them under `/usr/share/icons/hicolor/scalable/apps/`, while standalone user installs seed `$XDG_STATE_HOME/omarchy/agent-local/icons/*.svg` and link `$XDG_DATA_HOME/icons/hicolor/scalable/apps/*.svg` without overwriting active `$XDG_STATE_HOME/omarchy/current/icons/*` theme links (matching `omarchy-models-launchers` and `omarchy-theme-set-icons`). |

## §local-models 11. Omarchy Local & Tailnet Models Integration (`models/`)

`models/sync_models.py` (`plurnk-omarchy models sync` / `status`) bridges Omarchy's local Podman/Quadlet inference units (`omarchy models`) and paired Tailscale peers (`omarchy models network`) into Plurnk's Stage 1 `$XDG_CONFIG_HOME/plurnk/conf.d/50-omarchy-models.conf` drop-in (`0600`) without reading or copying secret bearer keys.

| Surface | Contract |
|---|---|
| Multi-port local & paired tailnet discovery | Reads `$XDG_STATE_HOME/omarchy/agent-local/status.json` (plus `$XDG_STATE_HOME/omarchy/agent-local/models/<rid>.json`), `$XDG_CONFIG_HOME/omarchy/agent-local/remotes/<host>.json`, and `$XDG_STATE_HOME/omarchy/agent-local/network.json` (honoring per-peer `models` allowlists and `disconnected` exclusions). Declares `omarchy-local` (`PLURNK_MODEL_local_<slug>=omarchy-local/<rid>`, `PLURNK_BASEURL_local_<slug>=<endpoint>`) and `omarchy-peer-<host>` (`PLURNK_MODEL_peer_<host>_<slug>=omarchy-peer-<host>/<rid>`, `PLURNK_BASEURL_...=<endpoint>`), plus convenience aliases `local`, `peer_<host>`, and `omarchy` without clobbering user `PLURNK_MODEL`. |
| Zero-leakage `*_API_KEY_FILE` credentials | Inspects `$XDG_CONFIG_HOME/omarchy/agent-local/key` and `remotes/<host>.key` strictly via `lstat` (`S_ISREG`, non-symlink, `1..65536` bytes, readable) without opening or logging secret bytes, emitting `PLURNK_PROVIDERS_PROVIDER_<ID>_API_KEY_FILE=<abs-path>`. Malformed, symlinked, or missing non-keyless credential files suppress broken provider declarations and surface actionable diagnostics in `plurnk-omarchy models status`. |
| Hardware-tuned runtime profiles & live reload | Emits per-alias `PLURNK_PROVIDERS_*_<alias>` knobs tuned to Omarchy's runtimes (`LLAMA_SERVER=1` + `MAX_CONCURRENCY=1` on `llamacpp*`; `MAX_CONCURRENCY=4` on `*-pair`; `MAX_CONCURRENCY=1` on single-node `gufo*`/`basalt*`/`tensorfold*` to preserve prompt-cache RAM; `OUTPUT_BUDGET=25%`, `OUTPUT_FLOOR=8%`, `CONTEXT_WINDOW=<ctx>`, and `REASONING_EFFORTS=low,high,xhigh` on `qwen4-35b-a3b*`). `quickshell/bridge.py` watches Omarchy's model state files and runs `sync_models.py` on transitions, signaling `plurnk-service reload` only when `50-omarchy-models.conf` changed and `plurnk.db.lock` holds a live PID. |

## §skills-conformance 12. Stock Omarchy Skills Conformance (`skills/check_skills.py`)

| Surface | Contract |
|---|---|
| `skill://` conformance gate | `skills/check_skills.py` (`plurnk-omarchy skills check`) validates all 7 shipped Omarchy skills (`omarchy`, `omarchy-make-theme`, `omarchy-make-plugin`, `omarchy-make-app`, `omarchy-make-game`, `omarchy-contribute`, `omarchy-diagnose-crash`) across `~/.agents/skills` or `${OMARCHY_PATH:-/usr/share/omarchy}/default/agents/skills`: installer-created root directory symlinks resolve cleanly, `SKILL.md` frontmatter `name` matches directory name (`^[a-z0-9]+(?:-[a-z0-9]+)*$`, `<= 64` chars), `description` is non-blank (`<= 1024` code points), and every supporting resource stays strictly contained inside the canonical skill root without outward symlinks or cycles. |
| Desktop IPC & `202` proposal gating | `conf.d/10-omarchy-desktop.conf` forwards `OMARCHY_PATH`, `WAYLAND_DISPLAY`, `DISPLAY`, `DBUS_SESSION_BUS_ADDRESS`, and `HYPRLAND_INSTANCE_SIGNATURE` into Plurnk's `sh` executor without synthetic MCP wrappers, while headless desktop-tailoring queries (`~/.config/hypr/*`, `~/.config/omarchy/*`) run under `mode: "review"` (`proposalPolicy: "review"`) so file edits and commands require operator approval in `Panel.qml`. |

## §crash-handoff 13. `systemd-coredump` Crash Diagnosis Handoff (`skills/crash_handoff.py`)

| Surface | Contract |
|---|---|
| `coredumpctl` to Plurnk session bridge | `skills/crash_handoff.py` (`plurnk-omarchy crash [<pid>\|--latest] [comm] [exe] [signal]`) extracts bounded `coredumpctl info` metadata (without dumping raw process memory to shared paths), mints a deterministic `crash-<comm>-<pid>` session name (`^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$`), references `skill://omarchy-diagnose-crash/SKILL.md` under `202` `review` policy, and includes `plurnk share --session <session> --format digest-tar` instructions for reproducible upstream bug reports (`--headless` over `/acp` or interactive TUI in `~/Work`). |

## §usage-telemetry 14. `omarchy.agents` Usage & Spend Telemetry (`skills/sync_usage.py`)

| Surface | Contract |
|---|---|
| Hibernation-safe `ServiceUsageStatus` projection | `skills/sync_usage.py` (`plurnk-omarchy usage sync` and `skills/omarchy-agent-usage-plurnk`) invokes offline `plurnk-service usage --days=30 --json` (https://repo.possumtech.com/plurnk/plurnk-service/issues/1683, read-only SQLite inspection that never wakes a hibernated `plurnk.socket`), caches scans under `flock` in `$XDG_CACHE_HOME/omarchy/agent-usage/plurnk-scan.json` (`20s` normal, `900s` `--limits-only`, `0s` `--force`, invalidated on `plurnk.db` / `plurnk.db-wal` change), and atomically writes Omarchy's `schemaVersion: 1` display record (`id: "plurnk"`, `name: "Plurnk"`, `modelUsage`, `recentDays`, `activeDates`, `todayTokensByModel`, and 30-day `spend`) into `$XDG_STATE_HOME/omarchy/agents/usage/plurnk.json` (`0644`). Unused installations emit `ready: false` with zeroed counters so `omarchy.agents` hides them cleanly. |



