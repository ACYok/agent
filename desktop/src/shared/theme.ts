import type { Theme } from "./protocol";

export function resolveTheme(
  theme: Theme,
  systemPrefersDark: boolean
): "light" | "dark" {
  if (theme === "light" || theme === "dark") {
    return theme;
  }
  return systemPrefersDark ? "dark" : "light";
}
