#!/usr/bin/python3
# {§boundary} {§skills-conformance}
"""Validate stock Omarchy skills (`omarchy*`) against Plurnk's `skill://` directory contract.

Verifies all 7 shipped Omarchy skills (`omarchy`, `omarchy-make-theme`, `omarchy-make-plugin`,
`omarchy-make-app`, `omarchy-make-game`, `omarchy-contribute`, `omarchy-diagnose-crash`):
1. Skill root resolves cleanly (allowing installer-created directory symlinks in `~/.agents/skills`).
2. `SKILL.md` frontmatter declares `name` matching the directory name (`^[a-z0-9]+(?:-[a-z0-9]+)*$`,
   `<= 64` chars) and non-blank `description` (`<= 1024` Unicode code points).
3. All supporting files inside the skill tree stay strictly contained within the canonical skill root
   (no outward symlinks or symlink cycles).
4. Optional desktop environment readiness check on `$XDG_CONFIG_HOME/plurnk/conf.d/10-omarchy-desktop.conf`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

STOCK_OMARCHY_SKILLS: tuple[str, ...] = (
    "omarchy",
    "omarchy-make-theme",
    "omarchy-make-plugin",
    "omarchy-make-app",
    "omarchy-make-game",
    "omarchy-contribute",
    "omarchy-diagnose-crash",
)

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
REQUIRED_EXEC_ENV_VARS: tuple[str, ...] = (
    "OMARCHY_PATH",
    "WAYLAND_DISPLAY",
    "DBUS_SESSION_BUS_ADDRESS",
    "HYPRLAND_INSTANCE_SIGNATURE",
)


def resolve_default_skills_dir() -> Path:
    user_skills = Path.home() / ".agents" / "skills"
    if (user_skills / "omarchy" / "SKILL.md").exists():
        return user_skills
    omarchy_path = Path(os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy")
    stock_skills = omarchy_path / "default" / "agents" / "skills"
    if stock_skills.is_dir():
        return stock_skills
    return user_skills


def default_plurnk_config_dir() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(config_home) / "plurnk"


def parse_skill_frontmatter(markdown: str) -> tuple[dict[str, str] | None, str]:
    """Parse standard YAML frontmatter (`name`, scalar or block `description`) using stdlib only."""
    lines = markdown.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "Missing opening YAML frontmatter fence ('---')"

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in {"---", "..."}:
            end_idx = idx
            break
    if end_idx is None:
        return None, "Missing closing YAML frontmatter fence ('---')"

    fields: dict[str, str] = {}
    i = 1
    while i < end_idx:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if raw[0].isspace() or ":" not in raw:
            i += 1
            continue
        key, _, rest = raw.partition(":")
        key = key.strip()
        val = rest.strip()
        if val in {">", ">-", ">+", "|", "|-", "|+"}:
            fold = val.startswith(">")
            block_lines: list[str] = []
            i += 1
            base_indent: int | None = None
            while i < end_idx:
                bline = lines[i]
                if not bline.strip():
                    block_lines.append("")
                    i += 1
                    continue
                indent = len(bline) - len(bline.lstrip(" "))
                if indent == 0:
                    break
                if base_indent is None:
                    base_indent = indent
                block_lines.append(bline[min(indent, base_indent) :])
                i += 1
            if fold:
                paragraphs: list[str] = []
                cur: list[str] = []
                for bl in block_lines:
                    if bl == "":
                        if cur:
                            paragraphs.append(" ".join(cur))
                            cur = []
                        paragraphs.append("")
                    else:
                        cur.append(bl.strip())
                if cur:
                    paragraphs.append(" ".join(cur))
                joined = "\n".join(paragraphs).strip()
            else:
                joined = "\n".join(block_lines).strip()
            fields[key] = joined
            continue

        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        fields[key] = val
        i += 1

    return fields, ""


def is_within_root(candidate: Path, canonical_root: Path) -> bool:
    try:
        candidate.relative_to(canonical_root)
        return True
    except ValueError:
        return False


def validate_single_skill(skills_dir: Path, skill_name: str) -> dict[str, Any]:
    entry_path = skills_dir / skill_name
    errors: list[str] = []
    resources: list[str] = []

    if not entry_path.exists() and not entry_path.is_symlink():
        return {
            "name": skill_name,
            "uri": f"skill://{skill_name}/SKILL.md",
            "path": str(entry_path),
            "canonicalRoot": None,
            "valid": False,
            "resources": [],
            "errors": [f"Skill directory does not exist: {entry_path}"],
        }

    try:
        canonical_root = Path(os.path.realpath(entry_path))
    except OSError as exc:
        return {
            "name": skill_name,
            "uri": f"skill://{skill_name}/SKILL.md",
            "path": str(entry_path),
            "canonicalRoot": None,
            "valid": False,
            "resources": [],
            "errors": [f"Failed to resolve skill root: {exc}"],
        }

    if not canonical_root.is_dir():
        errors.append(f"Resolved skill root is not a directory: {canonical_root}")
        return {
            "name": skill_name,
            "uri": f"skill://{skill_name}/SKILL.md",
            "path": str(entry_path),
            "canonicalRoot": str(canonical_root),
            "valid": False,
            "resources": [],
            "errors": errors,
        }

    skill_md = canonical_root / "SKILL.md"
    if skill_md.is_symlink():
        resolved_md = Path(os.path.realpath(skill_md))
        if not is_within_root(resolved_md, canonical_root):
            errors.append(f"SKILL.md symlink escapes skill root: {resolved_md}")
    if not skill_md.is_file():
        errors.append("Missing required SKILL.md")
    else:
        try:
            text = skill_md.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"Unreadable UTF-8 SKILL.md: {exc}")
            text = ""
        if text:
            fm, fm_err = parse_skill_frontmatter(text)
            if fm is None:
                errors.append(fm_err)
            else:
                declared_name = fm.get("name", "")
                description = fm.get("description", "")
                if declared_name != skill_name:
                    errors.append(
                        f"Frontmatter name {declared_name!r} does not match directory {skill_name!r}"
                    )
                if not (1 <= len(declared_name) <= 64) or not SKILL_NAME_RE.match(declared_name):
                    errors.append(f"Invalid Agent Skills name grammar: {declared_name!r}")
                if not description.strip():
                    errors.append("Frontmatter description must be non-blank")
                elif len(description) > 1024:
                    errors.append(
                        f"Frontmatter description length ({len(description)}) exceeds 1024 code points"
                    )

    # Walk supporting tree without following symlinks; verify every symlink resolves strictly inside canonical_root.
    visited_dirs: set[tuple[int, int]] = set()
    for cur_root, dirnames, filenames in os.walk(canonical_root, followlinks=False):
        cur_path = Path(cur_root)
        try:
            st = os.stat(cur_path)
            visited_dirs.add((st.st_dev, st.st_ino))
        except OSError:
            pass

        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            dpath = cur_path / dname
            if dpath.is_symlink():
                resolved = Path(os.path.realpath(dpath))
                if not resolved.exists():
                    errors.append(f"Broken directory symlink inside skill: {dpath.relative_to(canonical_root)}")
                    continue
                if not is_within_root(resolved, canonical_root):
                    errors.append(
                        f"Outward directory symlink escapes skill root: {dpath.relative_to(canonical_root)} -> {resolved}"
                    )
                    continue
                try:
                    rst = os.stat(resolved)
                    if (rst.st_dev, rst.st_ino) in visited_dirs:
                        errors.append(f"Symlink cycle detected at: {dpath.relative_to(canonical_root)}")
                        continue
                except OSError:
                    continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = cur_path / fname
            rel_str = str(fpath.relative_to(canonical_root)).replace("\\", "/")
            if fpath.is_symlink():
                resolved_f = Path(os.path.realpath(fpath))
                if not resolved_f.exists():
                    errors.append(f"Broken file symlink inside skill: {rel_str}")
                    continue
                if not is_within_root(resolved_f, canonical_root):
                    errors.append(f"Outward file symlink escapes skill root: {rel_str} -> {resolved_f}")
                    continue
            resources.append(rel_str)

    return {
        "name": skill_name,
        "uri": f"skill://{skill_name}/SKILL.md",
        "path": str(entry_path),
        "canonicalRoot": str(canonical_root),
        "valid": len(errors) == 0,
        "resources": resources,
        "errors": errors,
    }


def check_desktop_conf(plurnk_config_dir: Path) -> dict[str, Any]:
    conf_path = plurnk_config_dir / "conf.d" / "10-omarchy-desktop.conf"
    if not conf_path.is_file():
        return {
            "present": False,
            "path": str(conf_path),
            "missingVars": list(REQUIRED_EXEC_ENV_VARS),
        }
    include_vars: set[str] = set()
    try:
        for line in conf_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("PLURNK_SERVICE_EXEC_ENV_INCLUDE="):
                raw_val = stripped.partition("=")[2].strip().strip("\"'")
                include_vars.update(v.strip() for v in raw_val.split(",") if v.strip())
    except OSError:
        pass
    missing = [v for v in REQUIRED_EXEC_ENV_VARS if v not in include_vars]
    return {
        "present": True,
        "path": str(conf_path),
        "missingVars": missing,
    }


def check_omarchy_skills(
    skills_dir: Path,
    plurnk_config_dir: Path,
    require_desktop_conf: bool = False,
) -> dict[str, Any]:
    target_names = list(STOCK_OMARCHY_SKILLS)
    if skills_dir.is_dir():
        for extra in sorted(os.listdir(skills_dir)):
            if extra.startswith("omarchy") and extra not in target_names:
                candidate = skills_dir / extra
                if candidate.is_dir():
                    target_names.append(extra)

    results = [validate_single_skill(skills_dir, name) for name in target_names]
    desktop_conf = check_desktop_conf(plurnk_config_dir)

    skills_ok = all(r["valid"] for r in results)
    conf_ok = (not require_desktop_conf) or (desktop_conf["present"] and not desktop_conf["missingVars"])

    return {
        "ok": skills_ok and conf_ok,
        "skillsDir": str(skills_dir),
        "checkedCount": len(results),
        "validCount": sum(1 for r in results if r["valid"]),
        "proposalProtectedPaths": [
            "~/.config/hypr/*",
            "~/.config/omarchy/*",
            "~/.config/waybar/*",
            "~/.config/uwsm/*",
        ],
        "desktopConf": desktop_conf,
        "skills": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="plurnk-omarchy skills check",
        description="Verify stock Omarchy skills conform to Plurnk's skill:// directory contract",
    )
    parser.add_argument("--skills-dir", default=None, help="Directory containing Omarchy skill folders")
    parser.add_argument("--plurnk-config-dir", default=None, help="Override Plurnk XDG config directory")
    parser.add_argument(
        "--require-desktop-conf",
        action="store_true",
        help="Also require conf.d/10-omarchy-desktop.conf IPC env forwarding to be installed",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report")
    args = parser.parse_args(argv)

    skills_dir = Path(args.skills_dir) if args.skills_dir else resolve_default_skills_dir()
    plurnk_config_dir = (
        Path(args.plurnk_config_dir) if args.plurnk_config_dir else default_plurnk_config_dir()
    )

    report = check_omarchy_skills(
        skills_dir=skills_dir,
        plurnk_config_dir=plurnk_config_dir,
        require_desktop_conf=args.require_desktop_conf,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"skills root:      {report['skillsDir']} ({report['validCount']}/{report['checkedCount']} valid)")
        for item in report["skills"]:
            mark = "ok" if item["valid"] else "FAIL"
            print(f"  [{mark}] {item['uri']} ({len(item['resources'])} file(s))")
            for err in item["errors"]:
                print(f"         error: {err}")
        dc = report["desktopConf"]
        if dc["present"] and not dc["missingVars"]:
            print(f"desktop conf.d:   ready ({dc['path']})")
        elif dc["present"]:
            print(f"desktop conf.d:   missing vars {','.join(dc['missingVars'])} ({dc['path']})")
        else:
            print(f"desktop conf.d:   not installed yet (run: plurnk-omarchy install)")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
