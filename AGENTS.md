# plurnk-omarchy

Standalone Omarchy Linux integration for Plurnk. Keep Omarchy-specific paths,
theme templates, Quickshell surfaces, and `omarchy` CLI glue isolated in this
repository while consuming only public Plurnk contracts and general POSIX,
Freedesktop, and XDG seams (`plurnk/plurnk-service#1679`); never introduce
distro-specific assumptions into core Plurnk packages.

Never commit credentials, tokens, downloaded vendor binaries, or generated
build artifacts.
