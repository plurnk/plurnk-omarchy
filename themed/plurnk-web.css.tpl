/* Managed by plurnk-omarchy ({§theme-sync}) — pure CSS Omarchy template (`INSTALLED_THEME_DENIED`-safe). */
@layer schema, scheme, structure, style, state;

@layer scheme {
  :root,
  [data-theme="light"],
  [data-theme="dark"] {
    color-scheme: {{ mode }};
  }

  :root {
    --omarchy-mode: "{{ mode }}";
    --omarchy-bg: {{ background }};
    --omarchy-fg: {{ foreground }};
    --omarchy-accent: {{ accent }};
    --omarchy-radius: 8px;
    --otm-border-radius: var(--omarchy-radius);

    --otm-primary: {{ accent }};
    --otm-primary-background: {{ accent }};
    --otm-primary-inverse: {{ background }};
    --otm-background-color: {{ background }};
    --otm-color: {{ foreground }};
    --otm-heading-color: {{ bright_foreground }};
    --otm-muted-color: {{ mix foreground background 28% }};
    --otm-muted-border-color: {{ mix background foreground 20% }};
    --otm-card-background-color: {{ mix background foreground 6% }};
    --otm-card-sectioning-background-color: {{ mix background foreground 10% }};
    --otm-code-background-color: {{ dark_background }};
    --otm-mark-background-color: {{ mix background yellow 24% }};
    --otm-mark-color: {{ foreground }};
    --otm-ins-color: {{ color2 }};
    --otm-del-color: {{ color1 }};
    --otm-danger-inverse: {{ background }};
    --otm-invalid-color: {{ color1 }};
    --otm-valid-color: {{ color6 }};
    --otm-form-element-background-color: {{ dark_background }};
    --otm-form-element-active-background-color: {{ background }};
    --otm-form-element-border-color: {{ mix background foreground 26% }};
    --otm-form-element-color: {{ foreground }};
    --otm-switch-background-color: {{ mix background foreground 34% }};
  }
}

@layer style {
  :root {
    --plurnk-surface-subtle: {{ mix background foreground 4% }};
    --plurnk-surface-hover: {{ mix background foreground 9% }};
    --plurnk-actor: {{ color3 }};
    --plurnk-actor-ink: {{ color3 }};
    --plurnk-info-border: {{ color4 }};
    --plurnk-diff-add-surface: {{ mix background color2 16% }};
    --plurnk-diff-add-color: {{ color10 }};
    --plurnk-diff-del-surface: {{ mix background color1 16% }};
    --plurnk-diff-del-color: {{ color9 }};
    --plurnk-diff-hunk-surface: {{ mix background color4 16% }};
    --plurnk-diff-hunk-color: {{ color12 }};
    --plurnk-diff-meta-color: {{ mix foreground background 24% }};
    --plurnk-badge-ok-ink: {{ color2 }};
    --plurnk-badge-warn-ink: {{ color3 }};
  }
}
