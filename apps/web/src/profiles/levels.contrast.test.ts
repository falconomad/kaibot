// The level's figure is text in the profile's colour, on a plain card: at least 4.5 to 1 in both themes (clean-up, 22 Dec 2026). Reads the stylesheets as they ship.
import { describe, expect, it } from "vitest";
import css from "./profiles.css?raw";
import { dark, light } from "../../../../packages/shared/src/tokens";

const lum = (h: string) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };

describe("the level's figure in the profile's own colour", () => {
  it("is readable on the plain card and on the profile's tint, in both themes", () => {
    expect(css).toMatch(/\.pf-gauge-fig \{[^}]*color: var\(--pf-hue\)/);
    for (const c of [dark, light]) for (const [hue, tint] of [[c.pGuided, c.pGuidedTint], [c.pFlexible, c.pFlexibleTint]]) for (const under of [c.surface, tint]) expect(ratio(hue, under)).toBeGreaterThanOrEqual(4.5);
  });
});
