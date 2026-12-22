// Audit 7's small visual defects, fixed together: #1664 (D7-5) the header and tab bar blur in every browser, #1665
// (D7-6) the trading chip keeps its words inside the pill at 761-1099 px, #1666 (D7-7) the light theme's link hover
// and select arrow are readable, #1663 (D7-4) a short page does not scroll, #1679 (S7-12) "run.kaibo" on Safety.
import { LOADING_FIGURES, SELL_NOTE, UNKNOWN_HOLDINGS, UNREAD, pauseCaption } from "./lib/safetycards";
import { describe, expect, it } from "vitest";
import css from "./app.css?raw";
import toggleCss from "./components/toggle.css?raw";
import tokens from "./tokens.css?raw";
// the same check `npm run build` runs on its output
import { check as cssCheck } from "../scripts/css_check.mjs";

const block = (sel: string) => tokens.slice(tokens.indexOf(sel)).split("\n}")[0];
const DARK = block(':root, :root[data-theme="dark"] {'), LIGHT = block(':root[data-theme="light"] {');
const lum = (hex: string) => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const hex = (name: string, where: string): string => {
  const v = new RegExp(`--${name}: ([^;]+);`).exec(where)?.[1] ?? new RegExp(`--${name}: ([^;]+);`).exec(tokens)![1];
  const ref = /^var\(--([\w-]+)\)$/.exec(v.trim());
  return ref ? hex(ref[1], where) : v.trim();
};

describe("the header and the tab bar are opaque (Product, 22 Dec 2026; was a blur, #1664)", () => {
  it("nothing is blurred behind them, and nothing shows through", () => {
    expect(css).not.toMatch(/backdrop-filter:/);
    expect(css).toContain("background: color-mix(in srgb, var(--surface) 92%, var(--paper));");
    expect(css).toMatch(/\.tabbar \{[^}]*background: var\(--paper\); border-top/);
  });
  it("the build runs a check that no backdrop-filter is in the output", () => {
    expect(cssCheck("/no/such/dist")).toEqual(["no build: dist/assets is missing"]);
  });
});

describe("#1665 (D7-6): the chip at 761-1099 px", () => {
  it("never shrinks below its words, and the header's items sit 8 px apart to make room", () => {
    const tablet = css.slice(css.indexOf("@media (min-width: 761px) and (max-width: 1099px) {\n  header.top { min-height: 64px;"));
    const body = tablet.slice(0, tablet.indexOf("\n}\n"));
    expect(body).toContain("header.top .ts-chip { flex: none; padding: 0 var(--sp-2); }");
    expect(body).toContain("header.top { column-gap: var(--sp-2); }");
  });
});

describe("#1666 (D7-7): link hover and the select arrow in both themes", () => {
  it("a hovered link is at least 4.5:1 on the page and on a card, in dark and light", () => {
    expect(css).toContain("@media (hover: hover) { a:hover { color: var(--link-hover); } }");
    for (const t of [DARK, LIGHT])
      for (const bg of ["paper", "surface"]) expect(ratio(hex("link-hover", t), hex(bg, t))).toBeGreaterThanOrEqual(4.5);
  });
  it("the select arrow follows the theme and is at least 3:1 on the card", () => {
    expect(css).toContain("background: var(--surface) var(--chevron) no-repeat right 12px center;");
    for (const t of [DARK, LIGHT]) {
      const stroke = "#" + /stroke='%23([0-9A-F]{6})'/.exec(/--chevron: url\([^;]+/.exec(t)![0])![1];
      expect(ratio(stroke, hex("surface", t))).toBeGreaterThanOrEqual(3);
    }
  });
  it("the switch's off track is --control (at least 3:1 on the card)", () => {
    expect(toggleCss).toMatch(/\.kb-tog::before \{[^}]*background: var\(--control\);/);
    for (const t of [DARK, LIGHT]) expect(ratio(hex("control", t), hex("surface", t))).toBeGreaterThanOrEqual(3);
  });
});

describe("#1663 (D7-4): a short page does not scroll", () => {
  it(".body has no minimum height (it fills the .shell column); only a loading page keeps the footer below the fold", () => {
    expect(css).not.toMatch(/(^|[\s,])\.body[\s,]+[^{]*\{[^}]*min-height/m);
    expect(css).toContain(".body-pending { min-height: 100vh; min-height: 100dvh; }");
    expect(css).toMatch(/\.body \{ flex: 1 1 auto; display: flex; flex-direction: column; \}/);
  });
});

describe("#1679 (S7-12): Safety's two sentences are apart", () => {
  it("a space after every full stop in what stands around the two controls", () => {
    const words = [pauseCaption(true, true), pauseCaption(false, true), pauseCaption(false, false), SELL_NOTE, UNKNOWN_HOLDINGS, LOADING_FIGURES, UNREAD];
    expect(pauseCaption(true, true)).toContain("still sells. It applies");
    for (const w of words) expect(w).not.toMatch(/[.:;][A-Za-z]/);
  });
});
