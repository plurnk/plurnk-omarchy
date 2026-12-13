# plurnk-omarchy

[Omarchy](https://omarchy.org/) Linux desktop and shell integration for [Plurnk](https://github.com/plurnk/plurnk): Quickshell top-bar widget and proposal panel, live theme and local/tailnet model sync, crash-dump handoff, usage telemetry, and `plurnk.socket` scale-to-zero supervision.

## Get started

1. Install on Omarchy:

```sh
omarchy install ai cli plurnk
```

   *(Or build from `packaging/aur/{plurnk-bin,plurnk-omarchy}` with `makepkg -si`; user-space fallback without `pacman`: `npm install -g --ignore-scripts @plurnk/plurnk`.)*

2. Store a provider API key in the encrypted daemon store (or use synced local Omarchy models via `plurnk --model omarchy`):

```sh
plurnk daemon config set DEEPSEEK_API_KEY
```

3. Enable socket activation, theme/model sync, and the Quickshell plugin *(run automatically by `omarchy install ai cli plurnk`)*:

```sh
plurnk-omarchy install
```

## Quickshell IPC (`plurnk.omarchy`)

```sh
omarchy-shell shell toggle plurnk.omarchy '{}'
omarchy-shell plurnk.omarchy status
omarchy-shell plurnk.omarchy proposals
omarchy-shell plurnk.omarchy ask '{"prompt":"Summarize git status","mode":"read-only"}'
```

## Layout

| Path | Role |
| --- | --- |
| `manifest.json`, `quickshell/` | `omarchy-shell` Quickshell bar widget, proposal panel, and IPC service |
| `bin/plurnk-omarchy` | Lifecycle, theme, model, skill, crash, and usage CLI |
| `models/`, `themed/`, `hooks/`, `skills/` | Local/tailnet [model sync](models/README.md), [theme templates](themed/README.md), [hooks](hooks/README.md), and [OS workflows](skills/README.md) |
| `packaging/` | AUR & `omarchy-pkgs` PKGBUILDs, `.desktop` launcher, `plurnk.socket`, and Hyprland rules |
| `SPEC.md`, `scripts/`, `test/` | Specification and `./scripts/check.sh` verification suite |

## License

[MIT](LICENSE).
