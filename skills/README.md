# Omarchy Workflows: Stock Skills, Crash Diagnosis, and Usage Telemetry (`skills/`)

`skills/` connects Plurnk's durable `skill://`, `exec:///`, `log:///`, `202` proposal review, and `ServiceUsageStatus` contracts with Omarchy's OS workflows.

## 1. Stock Omarchy Skills (`~/.agents/skills/omarchy*`)

Omarchy links all 7 stock skills from `${OMARCHY_PATH:-/usr/share/omarchy}/default/agents/skills/` into `~/.agents/skills/`:

- `omarchy` (`skill://omarchy/SKILL.md`)
- `omarchy-make-theme` (`skill://omarchy-make-theme/SKILL.md`)
- `omarchy-make-plugin` (`skill://omarchy-make-plugin/SKILL.md`)
- `omarchy-make-app` (`skill://omarchy-make-app/SKILL.md`)
- `omarchy-make-game` (`skill://omarchy-make-game/SKILL.md`)
- `omarchy-contribute` (`skill://omarchy-contribute/SKILL.md`)
- `omarchy-diagnose-crash` (`skill://omarchy-diagnose-crash/SKILL.md`)

Verify conformance and desktop IPC environment propagation (`PLURNK_SERVICE_EXEC_ENV_INCLUDE` in `$XDG_CONFIG_HOME/plurnk/conf.d/10-omarchy-desktop.conf`):

```bash
plurnk-omarchy skills check
```

### Proposal-Gated (`202`) Desktop Tailoring

When customizing `~/.config/hypr/*`, `~/.config/omarchy/*`, or Wayland shell configs headless or from scripts, dispatch under `review` mode so every file edit or shell mutation parks as a `202` proposal in the `plurnk.omarchy` top-bar review panel before touching live dotfiles:

```bash
plurnk-omarchy ask --mode review "Use skill://omarchy/SKILL.md to bind SUPER+SHIFT+P to plurnk-omarchy launch"
```

## 2. Crash Diagnosis Handoff (`plurnk-omarchy crash`)

Bridge `systemd-coredump` (`coredumpctl`) crashes into a dedicated `crash-<comm>-<pid>` session referencing `skill://omarchy-diagnose-crash/SKILL.md` under `202` review gating, with one-command `plurnk share --format digest-tar` export for upstream bug reports:

```bash
# Latest recorded core dump (interactive TUI in ~/Work):
plurnk-omarchy crash --latest

# Specific PID (or headless 202-gated session):
plurnk-omarchy crash 1516893
plurnk-omarchy crash --headless --latest
```

## 3. `omarchy.agents` Usage & Spend Telemetry (`plurnk-omarchy usage sync`)

Omarchy's built-in `omarchy.agents` panel (`shell/plugins/agents/Main.qml`) watches `~/.local/state/omarchy/agents/usage/*.json` and displays any `schemaVersion: 1` record (`ready: true`) automatically in both the Hero token/session summary and the 30-day spend chart (`spend`).

`skills/sync_usage.py` queries `plurnk-service usage --days=30 --json` (`plurnk-service#1683`, offline hibernation-safe read-only SQLite rollup that never wakes `plurnk.socket`) and writes `~/.local/state/omarchy/agents/usage/plurnk.json`:

```bash
plurnk-omarchy usage sync
```

`quickshell/bridge.py` also refreshes `plurnk.json` automatically whenever `$XDG_DATA_HOME/plurnk/plurnk.db` or `plurnk.db-wal` advances (throttled to `SCAN_REUSE_SECONDS = 20`), and `skills/omarchy-agent-usage-plurnk` provides a drop-in collector matching Omarchy's `bin/omarchy-agent-usage-<id>` CLI contract.
