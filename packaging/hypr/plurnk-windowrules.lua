-- {§agent-launcher} Hyprland Lua window rules for Plurnk TUI and standalone Web windows.
-- Optional: include in ~/.config/hypr/hyprland.lua via:
--   require("hypr.plurnk-windowrules")

o.window("(org\\.omarchy\\.plurnk|org\\.plurnk\\.Plurnk|plurnk)", {
  tag = "+plurnk-agent",
})

o.window("org\\.omarchy\\.plurnk", {
  float = true,
  center = true,
  size = { 1180, 820 },
})
