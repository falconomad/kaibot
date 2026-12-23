// Dark and light, from the web's tokens (packages/shared/src/tokens.ts, generated from the web's CSS). System follows
// the device, as on the web; Settings' own choice is kept under the web's key (lib/theme.ts, "kb-theme").
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { useColorScheme } from "react-native";
import type { ProfileKind } from "@kaibot/shared/profiles/types";
import { dark, duration, ease, groups, light, radius, size, space, type } from "@kaibot/shared/tokens";

export type Colours = { [K in keyof typeof dark]: string };
export interface ToneColours { c: string; t: string; l: string; f: string }
export interface HueColours { h: string; ht: string; hl: string }
export type Tone = keyof (typeof groups)["dark"]["tones"];
/** A hue's name: a sector's fund ("XLK"), a rule field ("from"), "other"; the web's class name ("hue-XLK") works too. */
export type Hue = string;
export type ThemeChoice = "system" | "dark" | "light";
export interface Theme { scheme: "dark" | "light"; c: Colours; space: typeof space; type: typeof type; radius: typeof radius; size: typeof size;
  duration: typeof duration; ease: typeof ease; glow: string; shadow: (typeof groups)["dark" | "light"]["shadows"]; tone: (k: Tone) => ToneColours; hue: (k: Hue) => HueColours;
  /** the two values of a pair [dark, light] that are data, not tokens (a stock's tint) */ pick: (pair: readonly [string, string]) => string;
  /** a profile's colours (the web's .pf-k-*): text, tint, line and the card's two fills */ profile: (k: ProfileKind) => { hue: string; tint: string; line: string; fill: string; fill2: string } }

const make = (scheme: "dark" | "light"): Theme => {
  const g = groups[scheme], c: Colours = scheme === "light" ? light : dark;
  return { scheme, c, space, type, radius, size, duration, ease, glow: g.glow, shadow: g.shadows,
    tone: (k) => g.tones[k] as ToneColours,
    hue: (k) => { const n = k.replace(/^hue-/, "") as keyof typeof g.hues; return (g.hues[n] as HueColours | undefined) ?? { h: c.text2, ht: c.surface2, hl: c.lineStrong }; },
    pick: (p) => p[scheme === "light" ? 1 : 0],
    profile: (k) => ({ default: { hue: c.pDefault, tint: c.pDefaultTint, line: c.pDefaultLine, fill: c.fillBlue, fill2: c.fillBlue2 },
      guided: { hue: c.pGuided, tint: c.pGuidedTint, line: c.pGuidedLine, fill: c.fillCyan, fill2: c.fillCyan2 },
      flexible: { hue: c.pFlexible, tint: c.pFlexibleTint, line: c.pFlexibleLine, fill: c.fillViolet, fill2: c.fillViolet2 },
      custom: { hue: c.pCustom, tint: c.pCustomTint, line: c.pCustomLine, fill: c.fillMauve, fill2: c.fillMauve2 } })[k] };
};
const themes = { dark: make("dark"), light: make("light") };
export const makeTheme = (scheme: "dark" | "light"): Theme => themes[scheme];

const KEY = "kb-theme";
export function savedTheme(): ThemeChoice {
  try { const v = localStorage.getItem(KEY); return v === "dark" || v === "light" ? v : "system"; } catch { return "system"; }
}
const Ctx = createContext<Theme>(themes.dark);
const Choice = createContext<{ choice: ThemeChoice; setChoice: (c: ThemeChoice) => void }>({ choice: "system", setChoice: () => {} });

export function ThemeProvider({ children, scheme }: { children: ReactNode; scheme?: "dark" | "light" }) {
  const sys = useColorScheme();
  const [choice, set] = useState<ThemeChoice>(savedTheme);
  const value = useMemo(() => ({ choice, setChoice: (c: ThemeChoice) => {
    set(c);
    try { if (c === "system") localStorage.removeItem(KEY); else localStorage.setItem(KEY, c); } catch { /* kept for this visit */ }
  } }), [choice]);
  const drawn = scheme ?? (choice !== "system" ? choice : sys === "light" ? "light" : "dark");
  return <Choice.Provider value={value}><Ctx.Provider value={themes[drawn]}>{children}</Ctx.Provider></Choice.Provider>;
}
export const useTheme = () => useContext(Ctx);
/** Settings' Theme: the choice and how to change it. */
export const useThemeChoice = () => useContext(Choice);
