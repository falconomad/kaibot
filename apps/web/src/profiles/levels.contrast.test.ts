// The level's figures are text on the profile's tint: at least 4.5 to 1 in both themes (Guided and Flexible, light: 1.8 and
// 4.0 before 22 Dec 2026). Reads the stylesheets as they ship.
import { describe, expect, it } from "vitest";
import css from "./profiles.css?raw";
import { dark, light } from "../../../../packages/shared/src/tokens";

const lum = (h: string) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };

describe("the level's colour as text", () => {
  it("light uses one readable blue for every level", () => {
    expect(css).toMatch(/:root\[data-theme="light"\] :is\(\.pf-lv-conservative, \.pf-lv-balanced, \.pf-lv-aggressive, \.pf-gauge-fig\) \{ color: var\(--sea-ink\); \}/);
    for (const tint of [light.pGuidedTint, light.pFlexibleTint]) expect(ratio(light.seaInk, tint)).toBeGreaterThanOrEqual(4.5);
  });
  it("dark keeps the level's own blue", () => {
    for (const c of [dark.lvSteady, dark.lvBalanced, dark.lvHunter]) for (const tint of [dark.pGuidedTint, dark.pFlexibleTint]) expect(ratio(c, tint)).toBeGreaterThanOrEqual(4.5);
  });
});
