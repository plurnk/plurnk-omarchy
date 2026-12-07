#!/usr/bin/env python3
# {§theme-sync} {§papercraft-icon}
"""Synthesize WCAG 2.1 AA (--otm-* & --plurnk-*) CSS from Omarchy colors.toml and publish atomically."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

MANAGED_CSS_HEADER = "/* Managed by plurnk-omarchy ({§theme-sync}) — generated from Omarchy colors.toml. */"
MANAGED_CONF_HEADER = "# Managed by plurnk-omarchy — do not edit by hand unless removing this header."
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def normalize_hex(raw: str, fallback: str = "#000000") -> str:
    s = raw.strip()
    if HEX_RE.match(s):
        return s.lower()
    if re.match(r"^#[0-9A-Fa-f]{8}$", s):
        return s[:7].lower()
    m3 = re.match(r"^#([0-9A-Fa-f])([0-9A-Fa-f])([0-9A-Fa-f])$", s)
    if m3:
        return f"#{m3.group(1)*2}{m3.group(2)*2}{m3.group(3)*2}".lower()
    return fallback.lower()


def hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    h = normalize_hex(hex_color)[1:]
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def rgb01_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r * 255.0))))
    gi = max(0, min(255, int(round(g * 255.0))))
    bi = max(0, min(255, int(round(b * 255.0))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def mix_hex(start_hex: str, end_hex: str, amount: float) -> str:
    t = max(0.0, min(1.0, amount))
    r1, g1, b1 = hex_to_rgb01(start_hex)
    r2, g2, b2 = hex_to_rgb01(end_hex)
    return rgb01_to_hex(r1 * (1.0 - t) + r2 * t, g1 * (1.0 - t) + g2 * t, b1 * (1.0 - t) + b2 * t)


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c: float) -> float:
    if c <= 0.0:
        return 0.0
    if c >= 1.0:
        return 1.0
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb01(hex_color)
    return 0.2126 * srgb_to_linear(r) + 0.7152 * srgb_to_linear(g) + 0.0722 * srgb_to_linear(b)


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    la = relative_luminance(hex_a)
    lb = relative_luminance(hex_b)
    hi, lo = (la, lb) if la >= lb else (lb, la)
    return (hi + 0.05) / (lo + 0.05)


def hex_to_oklch(hex_color: str) -> tuple[float, float, float]:
    r_s, g_s, b_s = hex_to_rgb01(hex_color)
    r, g, b = srgb_to_linear(r_s), srgb_to_linear(g_s), srgb_to_linear(b_s)
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_ = math.copysign(abs(l) ** (1.0 / 3.0), l)
    m_ = math.copysign(abs(m) ** (1.0 / 3.0), m)
    s_ = math.copysign(abs(s) ** (1.0 / 3.0), s)
    ok_l = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    ok_a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    ok_b = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    chroma = math.hypot(ok_a, ok_b)
    hue = math.atan2(ok_b, ok_a)
    return (ok_l, chroma, hue)


def oklch_to_linear_rgb(ok_l: float, chroma: float, hue: float) -> tuple[float, float, float]:
    ok_a = chroma * math.cos(hue)
    ok_b = chroma * math.sin(hue)
    l_ = ok_l + 0.3963377774 * ok_a + 0.2158037573 * ok_b
    m_ = ok_l - 0.1055613458 * ok_a - 0.0638541728 * ok_b
    s_ = ok_l - 0.0894841775 * ok_a - 1.2914855480 * ok_b
    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return (r, g, b)


def oklch_to_hex(ok_l: float, chroma: float, hue: float) -> str:
    # Clamp chroma into sRGB gamut by binary search so hue never shifts via channel clipping.
    lo_c, hi_c = 0.0, max(0.0, chroma)
    r, g, b = oklch_to_linear_rgb(ok_l, hi_c, hue)
    if not (-0.0005 <= r <= 1.0005 and -0.0005 <= g <= 1.0005 and -0.0005 <= b <= 1.0005):
        for _ in range(18):
            mid_c = 0.5 * (lo_c + hi_c)
            mr, mg, mb = oklch_to_linear_rgb(ok_l, mid_c, hue)
            if -0.0005 <= mr <= 1.0005 and -0.0005 <= mg <= 1.0005 and -0.0005 <= mb <= 1.0005:
                lo_c = mid_c
            else:
                hi_c = mid_c
        r, g, b = oklch_to_linear_rgb(ok_l, lo_c, hue)
    return rgb01_to_hex(linear_to_srgb(r), linear_to_srgb(g), linear_to_srgb(b))


def min_contrast(candidate: str, surfaces: list[str]) -> float:
    return min(contrast_ratio(candidate, s) for s in surfaces)


def ensure_contrast(color_hex: str, surfaces: list[str], target_ratio: float = 4.55) -> str:
    norm = normalize_hex(color_hex)
    if min_contrast(norm, surfaces) >= target_ratio:
        return norm
    ok_l, chroma, hue = hex_to_oklch(norm)
    avg_lum = sum(relative_luminance(s) for s in surfaces) / len(surfaces)
    lighten = avg_lum < 0.42
    lo_l = ok_l if lighten else 0.02
    hi_l = 0.985 if lighten else ok_l
    best = oklch_to_hex(hi_l if lighten else lo_l, chroma, hue)
    if min_contrast(best, surfaces) < target_ratio:
        return "#ffffff" if lighten else "#0f1115"
    for _ in range(24):
        mid_l = 0.5 * (lo_l + hi_l)
        cand = oklch_to_hex(mid_l, chroma, hue)
        if min_contrast(cand, surfaces) >= target_ratio:
            best = cand
            if lighten:
                hi_l = mid_l
            else:
                lo_l = mid_l
        else:
            if lighten:
                lo_l = mid_l
            else:
                hi_l = mid_l
    return best


def choose_button_pair(fill_hex: str, dark_surface: str, surfaces: list[str]) -> tuple[str, str]:
    """Return (button_fill, inverse_ink) such that fill stands out and inverse_ink >= 4.55:1 on fill."""
    fill = normalize_hex(fill_hex)
    dark_ink = normalize_hex(dark_surface, "#111318")
    if relative_luminance(dark_ink) > 0.12:
        dark_ink = "#111318"
    white_ink = "#ffffff"
    c_dark = contrast_ratio(fill, dark_ink)
    c_white = contrast_ratio(fill, white_ink)
    if max(c_dark, c_white) >= 4.55:
        return (fill, dark_ink if c_dark >= c_white else white_ink)
    # Nudge fill L in OKLCH toward whichever direction aligns with theme ground contrast.
    avg_surface_lum = sum(relative_luminance(s) for s in surfaces) / len(surfaces)
    if avg_surface_lum > 0.45:
        # Light theme: darken fill so #ffffff hits >= 4.55:1.
        tuned_fill = ensure_contrast(fill, [white_ink], 4.55)
        return (tuned_fill, white_ink)
    # Dark theme: lighten fill so dark_ink hits >= 4.55:1.
    tuned_fill = ensure_contrast(fill, [dark_ink], 4.55)
    return (tuned_fill, dark_ink)


def parse_colors_toml(colors_path: Path) -> dict[str, str]:
    raw: dict[str, str] = {}
    if colors_path.is_file():
        for line in colors_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key_part, val_part = stripped.split("=", 1)
            key = key_part.strip().strip("\"'")
            val_part = val_part.strip()
            if val_part and val_part[0] in ("\"", "'"):
                quote = val_part[0]
                end_idx = val_part.find(quote, 1)
                val = val_part[1:end_idx] if end_idx != -1 else val_part.strip("\"'")
            else:
                val = val_part.split("#", 1)[0].strip()
            if key and val:
                raw[key] = val

    c = dict(raw)
    legacy_short = {
        "background": "bg",
        "dark_background": "dark_bg",
        "darker_background": "darker_bg",
        "lighter_background": "lighter_bg",
        "foreground": "fg",
        "dark_foreground": "dark_fg",
        "light_foreground": "light_fg",
        "bright_foreground": "bright_fg",
    }
    for canon, short in legacy_short.items():
        if canon not in c and short in c:
            c[canon] = c[short]

    if "background" not in c and "color0" in c:
        c["background"] = c["color0"]
    if "foreground" not in c and "color7" in c:
        c["foreground"] = c["color7"]
    c.setdefault("background", "#1a1b26")
    c.setdefault("foreground", "#c0caf5")
    c["color0"] = c["background"]
    c["color7"] = c["foreground"]

    ansi_to_named = {
        "red": "color1",
        "green": "color2",
        "yellow": "color3",
        "blue": "color4",
        "magenta": "color5",
        "cyan": "color6",
        "bright_red": "color9",
        "bright_green": "color10",
        "bright_yellow": "color11",
        "bright_blue": "color12",
        "bright_magenta": "color13",
        "bright_cyan": "color14",
    }
    for named, ansi in ansi_to_named.items():
        if named not in c and ansi in c:
            c[named] = c[ansi]
    if "magenta" not in c and "purple" in c:
        c["magenta"] = c["purple"]
    if "bright_magenta" not in c and "bright_purple" in c:
        c["bright_magenta"] = c["bright_purple"]

    defaults = {
        "red": "#e06c75",
        "green": "#98c379",
        "yellow": "#e5c07b",
        "blue": "#61afef",
        "magenta": "#c678dd",
        "cyan": "#56b6c2",
    }
    for k, v in defaults.items():
        c.setdefault(k, v)

    c.setdefault("light_foreground", c.get("color7", c["foreground"]))
    c.setdefault("bright_foreground", c.get("color15", c["foreground"]))
    c.setdefault("lighter_background", mix_hex(c["background"], c["foreground"], 0.06))
    c.setdefault("dark_foreground", c.get("color8", mix_hex(c["foreground"], c["background"], 0.35)))
    c.setdefault("muted", c.get("color8", c["dark_foreground"]))
    c.setdefault("orange", c["yellow"])
    c.setdefault("dark_background", mix_hex(c["background"], "#000000", 0.25))
    c.setdefault("darker_background", mix_hex(c["background"], "#000000", 0.50))
    for hue_key in ("red", "yellow", "green", "cyan", "blue", "magenta"):
        c.setdefault(f"bright_{hue_key}", mix_hex(c[hue_key], "#ffffff", 0.20))

    named_to_ansi = {
        "color1": "red",
        "color2": "green",
        "color3": "yellow",
        "color4": "blue",
        "color5": "magenta",
        "color6": "cyan",
        "color8": "muted",
        "color9": "bright_red",
        "color10": "bright_green",
        "color11": "bright_yellow",
        "color12": "bright_blue",
        "color13": "bright_magenta",
        "color14": "bright_cyan",
        "color15": "bright_foreground",
    }
    for ansi, named in named_to_ansi.items():
        c.setdefault(ansi, c[named])
    c.setdefault("accent", c["color4"])

    mode = c.get("mode") or c.get("theme_type") or ""
    if mode not in ("light", "dark"):
        if (colors_path.parent / "light.mode").is_file():
            mode = "light"
        else:
            bg_hex = normalize_hex(c["background"])[1:]
            rgb_sum = int(bg_hex[0:2], 16) + int(bg_hex[2:4], 16) + int(bg_hex[4:6], 16)
            mode = "light" if rgb_sum > 382 else "dark"
    c["mode"] = mode
    return c


def detect_hyprland_rounding(default_px: int = 8) -> int:
    hyprctl = shutil.which("hyprctl")
    if not hyprctl:
        return default_px
    cmd = [hyprctl]
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        cmd.extend(["--instance", "0"])
    cmd.extend(["-j", "getoption", "decoration:rounding"])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1.5, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            val = data.get("int")
            if isinstance(val, int) and val >= 0:
                return val
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return default_px


def synthesize_theme(palette: dict[str, str], radius_px: int) -> tuple[str, dict[str, str], dict[str, float]]:
    mode = "light" if palette.get("mode") == "light" else "dark"
    bg = normalize_hex(palette["background"])
    fg_raw = normalize_hex(palette["foreground"])
    heading_raw = normalize_hex(palette.get("bright_foreground", fg_raw))

    if mode == "light":
        card_cand = normalize_hex(palette.get("lighter_background", ""), "")
        if not card_cand or abs(relative_luminance(card_cand) - relative_luminance(bg)) < 0.015:
            card_bg = mix_hex(bg, "#ffffff" if relative_luminance(bg) < 0.93 else fg_raw, 0.55 if relative_luminance(bg) < 0.93 else 0.05)
        else:
            card_bg = card_cand
        sect_bg = mix_hex(bg, fg_raw, 0.08)
        form_bg = mix_hex(bg, "#ffffff", 0.65)
        form_active_bg = "#ffffff"
    else:
        card_cand = normalize_hex(palette.get("lighter_background", ""), "")
        if not card_cand or abs(relative_luminance(card_cand) - relative_luminance(bg)) < 0.008:
            card_bg = mix_hex(bg, fg_raw, 0.07)
        else:
            card_bg = card_cand
        sect_bg = mix_hex(card_bg, fg_raw, 0.05)
        form_bg = normalize_hex(palette.get("dark_background", mix_hex(bg, "#000000", 0.25)))
        form_active_bg = form_bg

    code_bg = sect_bg
    surfaces = [bg, card_bg]
    all_text_surfaces = [bg, card_bg, sect_bg, form_bg, form_active_bg]

    body_fg = ensure_contrast(fg_raw, all_text_surfaces, 4.6)
    heading_fg = ensure_contrast(heading_raw, surfaces, 4.8)
    muted_seed = mix_hex(body_fg, bg, 0.30)
    muted_fg = ensure_contrast(muted_seed, surfaces, 4.55)
    muted_border = mix_hex(bg, body_fg, 0.20 if mode == "light" else 0.22)
    form_border = mix_hex(bg, body_fg, 0.30)
    form_fg = ensure_contrast(body_fg, [form_bg, form_active_bg], 4.6)
    switch_bg = mix_hex(bg, body_fg, 0.38)

    accent_raw = normalize_hex(palette.get("accent", palette["blue"]))
    primary_ink = ensure_contrast(accent_raw, surfaces, 4.55)
    dark_ref = bg if mode == "dark" else "#111318"
    primary_bg, primary_inv = choose_button_pair(accent_raw, dark_ref, surfaces)

    red_raw = normalize_hex(palette["red"])
    del_fill, danger_inv = choose_button_pair(red_raw, dark_ref, surfaces)
    # Ensure del_color is ALSO >= 4.55:1 as text on bg & card_bg AND against danger_inv!
    if min_contrast(del_fill, surfaces) < 4.55:
        del_text_and_fill = ensure_contrast(red_raw, surfaces, 4.55)
        _, danger_inv_cand = choose_button_pair(del_text_and_fill, dark_ref, surfaces)
        if contrast_ratio(del_text_and_fill, danger_inv_cand) >= 4.55 and min_contrast(del_text_and_fill, surfaces) >= 4.55:
            del_fill = del_text_and_fill
            danger_inv = danger_inv_cand

    invalid_fg = ensure_contrast(red_raw, surfaces, 4.55)
    ins_fg = ensure_contrast(normalize_hex(palette["green"]), surfaces, 4.55)
    valid_fg = ensure_contrast(normalize_hex(palette.get("cyan", palette["green"])), surfaces, 4.55)

    yellow_raw = normalize_hex(palette["yellow"])
    mark_bg = mix_hex(bg, yellow_raw, 0.26 if mode == "light" else 0.22)
    mark_fg = ensure_contrast(yellow_raw if mode == "dark" else heading_fg, [mark_bg], 4.6)

    actor_fg = ensure_contrast(normalize_hex(palette.get("orange", yellow_raw)), surfaces, 4.55)
    info_fg = ensure_contrast(normalize_hex(palette["blue"]), surfaces, 4.55)

    diff_add_bg = mix_hex(bg, normalize_hex(palette["green"]), 0.16)
    diff_add_fg = ensure_contrast(normalize_hex(palette.get("bright_green", palette["green"])), [diff_add_bg, card_bg], 4.55)
    diff_del_bg = mix_hex(bg, red_raw, 0.16)
    diff_del_fg = ensure_contrast(normalize_hex(palette.get("bright_red", red_raw)), [diff_del_bg, card_bg], 4.55)
    diff_hunk_bg = mix_hex(bg, normalize_hex(palette["blue"]), 0.16)
    diff_hunk_fg = ensure_contrast(normalize_hex(palette.get("bright_blue", palette["blue"])), [diff_hunk_bg, card_bg], 4.55)
    diff_meta_fg = ensure_contrast(muted_fg, [bg, card_bg], 4.55)

    subtle_bg = mix_hex(bg, body_fg, 0.04)
    hover_bg = mix_hex(bg, body_fg, 0.09)
    badge_ok_ink = ensure_contrast(ins_fg, [card_bg, subtle_bg], 4.55)
    badge_warn_ink = ensure_contrast(actor_fg, [card_bg, subtle_bg], 4.55)
    badge_muted_ink = ensure_contrast(muted_fg, [subtle_bg, card_bg], 4.55)

    tokens = {
        "mode": mode,
        "theme_color": primary_bg,
        "--omarchy-radius": f"{max(0, int(radius_px))}px",
        "--otm-border-radius": f"{max(0, int(radius_px))}px",
        "--otm-primary": primary_ink,
        "--otm-primary-background": primary_bg,
        "--otm-primary-inverse": primary_inv,
        "--otm-background-color": bg,
        "--otm-color": body_fg,
        "--otm-heading-color": heading_fg,
        "--otm-muted-color": muted_fg,
        "--otm-muted-border-color": muted_border,
        "--otm-card-background-color": card_bg,
        "--otm-card-sectioning-background-color": sect_bg,
        "--otm-code-background-color": code_bg,
        "--otm-mark-background-color": mark_bg,
        "--otm-mark-color": mark_fg,
        "--otm-ins-color": ins_fg,
        "--otm-del-color": del_fill,
        "--otm-danger-inverse": danger_inv,
        "--otm-invalid-color": invalid_fg,
        "--otm-valid-color": valid_fg,
        "--otm-form-element-background-color": form_bg,
        "--otm-form-element-active-background-color": form_active_bg,
        "--otm-form-element-border-color": form_border,
        "--otm-form-element-color": form_fg,
        "--otm-switch-background-color": switch_bg,
        "--plurnk-surface-subtle": subtle_bg,
        "--plurnk-surface-hover": hover_bg,
        "--plurnk-actor": actor_fg,
        "--plurnk-actor-ink": actor_fg,
        "--plurnk-info-border": info_fg,
        "--plurnk-diff-add-surface": diff_add_bg,
        "--plurnk-diff-add-color": diff_add_fg,
        "--plurnk-diff-del-surface": diff_del_bg,
        "--plurnk-diff-del-color": diff_del_fg,
        "--plurnk-diff-hunk-surface": diff_hunk_bg,
        "--plurnk-diff-hunk-color": diff_hunk_fg,
        "--plurnk-diff-meta-color": diff_meta_fg,
        "--plurnk-badge-ok-ink": badge_ok_ink,
        "--plurnk-badge-warn-ink": badge_warn_ink,
        "--plurnk-badge-muted-ink": badge_muted_ink,
    }

    contrasts = {
        "body/bg": round(contrast_ratio(body_fg, bg), 2),
        "body/card": round(contrast_ratio(body_fg, card_bg), 2),
        "heading/bg": round(contrast_ratio(heading_fg, bg), 2),
        "heading/card": round(contrast_ratio(heading_fg, card_bg), 2),
        "muted/bg": round(contrast_ratio(muted_fg, bg), 2),
        "muted/card": round(contrast_ratio(muted_fg, card_bg), 2),
        "primary/bg": round(contrast_ratio(primary_ink, bg), 2),
        "primary/card": round(contrast_ratio(primary_ink, card_bg), 2),
        "primary-btn": round(contrast_ratio(primary_inv, primary_bg), 2),
        "form/form-bg": round(contrast_ratio(form_fg, form_bg), 2),
        "form/form-active": round(contrast_ratio(form_fg, form_active_bg), 2),
        "mark/mark-bg": round(contrast_ratio(mark_fg, mark_bg), 2),
        "ins/bg": round(contrast_ratio(ins_fg, bg), 2),
        "ins/card": round(contrast_ratio(ins_fg, card_bg), 2),
        "del/bg": round(contrast_ratio(del_fill, bg), 2),
        "del/card": round(contrast_ratio(del_fill, card_bg), 2),
        "danger-btn": round(contrast_ratio(danger_inv, del_fill), 2),
        "invalid/bg": round(contrast_ratio(invalid_fg, bg), 2),
        "invalid/card": round(contrast_ratio(invalid_fg, card_bg), 2),
        "valid/bg": round(contrast_ratio(valid_fg, bg), 2),
        "valid/card": round(contrast_ratio(valid_fg, card_bg), 2),
        "actor/card": round(contrast_ratio(actor_fg, card_bg), 2),
        "diff-add": round(contrast_ratio(diff_add_fg, diff_add_bg), 2),
        "diff-del": round(contrast_ratio(diff_del_fg, diff_del_bg), 2),
        "diff-hunk": round(contrast_ratio(diff_hunk_fg, diff_hunk_bg), 2),
        "badge-muted": round(contrast_ratio(badge_muted_ink, subtle_bg), 2),
    }

    otm_keys = [
        "--otm-primary",
        "--otm-primary-background",
        "--otm-primary-inverse",
        "--otm-background-color",
        "--otm-color",
        "--otm-heading-color",
        "--otm-muted-color",
        "--otm-muted-border-color",
        "--otm-card-background-color",
        "--otm-card-sectioning-background-color",
        "--otm-code-background-color",
        "--otm-mark-background-color",
        "--otm-mark-color",
        "--otm-ins-color",
        "--otm-del-color",
        "--otm-danger-inverse",
        "--otm-invalid-color",
        "--otm-valid-color",
        "--otm-form-element-background-color",
        "--otm-form-element-active-background-color",
        "--otm-form-element-border-color",
        "--otm-form-element-color",
        "--otm-switch-background-color",
    ]
    plurnk_keys = [k for k in tokens if k.startswith("--plurnk-")]

    lines = [
        MANAGED_CSS_HEADER,
        "@layer schema, scheme, structure, style, state;",
        "",
        "@layer scheme {",
        "  :root,",
        '  [data-theme="light"],',
        '  [data-theme="dark"] {',
        f"    color-scheme: {mode};",
        "  }",
        "",
        "  :root {",
        f'    --omarchy-mode: "{mode}";',
        f"    --omarchy-radius: {tokens['--omarchy-radius']};",
        "    --otm-border-radius: var(--omarchy-radius);",
    ]
    for k in otm_keys:
        lines.append(f"    {k}: {tokens[k]};")
    lines.extend(
        [
            "  }",
            "}",
            "",
            "@layer style {",
            "  :root {",
        ]
    )
    for k in plurnk_keys:
        lines.append(f"    {k}: {tokens[k]};")
    lines.extend(["  }", "}", ""])
    return ("\n".join(lines), tokens, contrasts)


def is_managed(path: Path) -> bool:
    if not path.exists() and not path.is_symlink():
        return True
    if not path.is_file() or path.is_symlink():
        return False
    try:
        head = "\n".join(path.read_text(encoding="utf-8", errors="ignore").splitlines()[:3])
        return "Managed by plurnk-omarchy" in head
    except OSError:
        return False


def atomic_write(path: Path, content: str, mode: int, force: bool = False) -> bool:
    if (path.exists() or path.is_symlink()) and not force and not is_managed(path):
        sys.stderr.write(f"plurnk-omarchy: preserving user-owned {path} (pass --force to overwrite)\n")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        tmp_path.replace(path)
        return True
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def is_daemon_running(data_home: Path) -> bool:
    lock_path = data_home / "plurnk" / "plurnk.db.lock"
    if not lock_path.is_file():
        return False
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
        pid = int(payload.get("pid", 0))
        if pid <= 0:
            return False
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync active Omarchy theme into Plurnk XDG config")
    parser.add_argument("--colors-file", default="", help="Explicit path to Omarchy colors.toml")
    parser.add_argument("--radius", type=int, default=None, help="Override Hyprland rounding radius in px")
    parser.add_argument("--no-reload", action="store_true", help="Do not send plurnk-service reload")
    parser.add_argument("--force", action="store_true", help="Overwrite unmanaged theme.css / conf.d files")
    parser.add_argument("--audit-json", action="store_true", help="Print synthesized CSS + WCAG ratios as JSON without writing")
    args = parser.parse_args(argv)

    home = Path(os.environ.get("HOME") or str(Path.home()))
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or str(home / ".config"))
    data_home = Path(os.environ.get("XDG_DATA_HOME") or str(home / ".local" / "share"))
    state_home = Path(os.environ.get("XDG_STATE_HOME") or str(home / ".local" / "state"))

    colors_path = (
        Path(args.colors_file)
        if args.colors_file
        else (state_home / "omarchy" / "current" / "theme" / "colors.toml")
    )
    if not colors_path.is_file():
        if args.audit_json:
            sys.stderr.write(f"colors.toml not found: {colors_path}\n")
            return 1
        return 0

    radius = args.radius if args.radius is not None else detect_hyprland_rounding(8)
    palette = parse_colors_toml(colors_path)
    css, tokens, contrasts = synthesize_theme(palette, radius)

    if args.audit_json:
        result: dict[str, Any] = {
            "colorsFile": str(colors_path),
            "mode": tokens["mode"],
            "radiusPx": max(0, int(radius)),
            "themeColor": tokens["theme_color"],
            "tokens": tokens,
            "contrasts": contrasts,
            "minContrast": min(contrasts.values()),
            "css": css,
        }
        sys.stdout.write(json.dumps(result) + "\n")
        return 0

    theme_css_path = config_home / "plurnk" / "theme.css"
    theme_conf_path = config_home / "plurnk" / "conf.d" / "20-omarchy-theme.conf"
    conf_body = f'{MANAGED_CONF_HEADER}\nPLURNK_WEB_THEME_COLOR="{tokens["theme_color"]}"\n'

    wrote_css = atomic_write(theme_css_path, css, 0o644, force=args.force)
    wrote_conf = atomic_write(theme_conf_path, conf_body, 0o600, force=args.force)

    if (wrote_css or wrote_conf) and not args.no_reload and is_daemon_running(data_home):
        svc_bin = shutil.which("plurnk-service")
        if svc_bin:
            subprocess.run([svc_bin, "reload"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
