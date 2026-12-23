// The back button (owner, 23 Dec 2026): one component for every page, big enough to see and to hit.
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import css from "./back.css?raw";
import tokens from "../tokens.css?raw";
import { Back } from "./Back";

const draw = (x: React.ReactNode) => renderToStaticMarkup(<MemoryRouter>{x}</MemoryRouter>);
const code = import.meta.glob(["../**/*.tsx", "!../**/*.test.tsx"], { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const lum = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

describe("the back button", () => {
  it("is a link that says where it goes, with the title beside it", () => {
    const html = draw(<Back to="/rule/rules" label="Rules"><h1>New rule</h1></Back>);
    expect(html).toContain('<div class="bk-head"><a class="bk" aria-label="Back to Rules" href="/rule/rules"');
    expect(html).toContain("<h1>New rule</h1>");
    expect(html).not.toContain("<span>Rules</span>"); // the title stands there
  });
  it("shows the page's name when no title stands beside it, and is a button when it goes nowhere by address", () => {
    expect(draw(<Back to="/positions" label="Portfolio" />)).toContain("<span>Portfolio</span>");
    expect(draw(<Back onClick={() => {}} label="Cancel" name="Cancel" />)).toContain('<button type="button" class="bk" aria-label="Cancel"');
  });
  it("has a 40 px disc in a 44 px target, and an arrow in ink of at least 4.5:1 in both themes, pressed too", () => {
    expect(css).toMatch(/\.bk \{[^}]*min-width: var\(--tap\); min-height: var\(--tap\)[^}]*color: var\(--ink\)/);
    expect(css).toMatch(/\.bk svg \{[^}]*width: 40px; height: 40px; padding: var\(--sp-2\)/);
    const all = (n: string) => [...tokens.matchAll(new RegExp(`--${n}: (#[0-9A-F]{6});`, "g"))].map((m) => m[1]);
    const [ink, surface, pressed] = [all("ink"), all("surface"), all("surface-2")];
    expect(ink).toHaveLength(2);
    ink.forEach((c, i) => { expect(contrast(c, surface[i])).toBeGreaterThan(4.5); expect(contrast(c, pressed[i])).toBeGreaterThan(4.5); });
  });
  it("is the only way back: no page writes the arrow as a character", () => {
    expect(Object.entries(code).filter(([, s]) => s.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "").includes("‹")).map(([f]) => f)).toEqual([]);
  });
});
