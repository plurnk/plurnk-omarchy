# plurnk-omarchy

Standalone Omarchy Linux integration for Plurnk. Keep Omarchy-specific paths,
theme templates, Quickshell surfaces, and `omarchy` CLI glue isolated in this
repository while consuming only public Plurnk contracts and general POSIX,
Freedesktop, and XDG seams (`https://repo.possumtech.com/plurnk/plurnk-service/issues/1679`);
never introduce distro-specific assumptions into core Plurnk packages.

Never commit credentials, tokens, downloaded vendor binaries, symlinks, or
generated build artifacts.

## Contracts and Verification

- `SPEC.md` owns current behavior using unique `§lowercase-kebab` heading declarations and `{§lowercase-kebab}` citations across code and tests.
- Root `manifest.json` makes the repository directly installable via `omarchy plugin add` ({§plugin-manifest}). Never introduce `node_modules` or symlinks anywhere in the working tree (`omarchy plugin validate` rejects all symlinks).
- Run `./scripts/check.sh` before committing or pushing (`spec-check`, `validate-plugin`, `shellcheck`, Python syntax compilation, and `node --test`).
- Work on a `<type>/<kebab-slug>` branch, commit signed one-line Conventional Commits (`<= 100` chars citing `(#N)`, author `agy <wikitopian+agy@pm.me>`, no body or trailers), merge into `main` with `--no-ff` (`Merge branch '<branch>' (#N)`), push to `origin` (`repo.possumtech.com`), and mirror to `github` (`git push --no-verify github origin/main:refs/heads/main`).
