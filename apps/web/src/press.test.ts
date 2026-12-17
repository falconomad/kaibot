// #1661 (audit 7, D7-2): every tappable row, tile and button answers the finger on a phone, and hover styles never
// stick after a tap. Rules checked on the stylesheets as text:
// - every `:hover` rule sits inside `@media (hover: hover)` (a phone applies :hover after a tap and leaves it on);
// - no `:active` rule switches the press feedback off (`transform: none` alone); a row that must not scale gets a
//   pressed background instead;
// - the rows and tiles named in the audit have a pressed state; the browser's grey tap flash is off once they do;
// - the tab bar does not open the iOS link preview on a long press.
import { describe, expect, it } from "vitest";
/** Every stylesheet as text, keyed by its path under src ("app.css", "pages/rules.css"). */
const RAW = import.meta.glob<string>("./**/*.css", { query: "?raw", import: "default", eager: true });
export const SHEETS: Record<string, string> = Object.fromEntries(Object.entries(RAW).map(([f, css]) => [f.slice(2), css]));

export interface Rule { file: string; selector: string; body: string; media: string[] }
/** Every style rule with the @media preludes around it (comments removed; keyframes skipped). */
export function rules(file: string, css: string): Rule[] {
  const src = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const out: Rule[] = [];
  const stack: string[] = [];
  let buf = "";
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (c === "{") {
      const pre = buf.trim(); buf = "";
      if (pre.startsWith("@")) { stack.push(pre); continue; }
      const end = src.indexOf("}", i);
      if (!stack.some((s) => s.startsWith("@keyframes"))) out.push({ file, selector: pre, body: src.slice(i + 1, end).trim(), media: [...stack] });
      i = end;
    } else if (c === "}") { stack.pop(); buf = ""; }
    else if (c === ";" && !stack.length) buf = "";
    else buf += c;
  }
  return out;
}
const ALL = Object.entries(SHEETS).flatMap(([f, css]) => rules(f, css));
const hoverOnly = (r: Rule) => r.media.some((m) => /\(hover:\s*hover\)/.test(m));

describe("press feedback and hover on touch screens (#1661)", () => {
  it("the parser sees the rules (sanity)", () => {
    expect(ALL.length).toBeGreaterThan(500);
    expect(SHEETS["pages/rules.css"]).toContain(".rules-choice");
    expect(rules("x", "@media (hover: hover) { a:hover { color: red; } } b:active { x: y; }")).toEqual([
      { file: "x", selector: "a:hover", body: "color: red;", media: ["@media (hover: hover)"] },
      { file: "x", selector: "b:active", body: "x: y;", media: [] }]);
  });
  it("every :hover rule is inside @media (hover: hover)", () => {
    const bare = ALL.filter((r) => r.selector.includes(":hover") && !hoverOnly(r)).map((r) => `${r.file}: ${r.selector}`);
    expect(bare).toEqual([]);
  });
  it("no :active rule switches the feedback off", () => {
    // `transform: none` alone is allowed only where a child gives the feedback instead (`.haltbar:active .haltbar-in`)
    const visible = (r: Rule) => /background|transform:\s*scale|opacity/.test(r.body);
    const off = ALL.filter((r) => r.selector.includes(":active") && /^transform:\s*none;?$/.test(r.body)
      && !ALL.some((o) => o !== r && visible(o) && o.selector.startsWith(`${r.selector} `))).map((r) => `${r.file}: ${r.selector}`);
    expect(off).toEqual([]);
  });
  it("every row and tile named in the audit has a pressed state", () => {
    const active = ALL.filter((r) => r.selector.includes(":active") && !hoverOnly(r) && /background|transform:\s*scale|opacity/.test(r.body));
    const pressed = (cls: string) => active.some((r) => r.selector.includes(cls));
    for (const cls of [".hold-row", ".row", ".more-row", ".posrow", ".note-btn", ".status-row", ".nt-row", ".since-row", ".hl-card", ".haltbar",
      ".navmenu-btn", ".rules-choice", ".rules-tile", ".kb-srow > button", "tr.click", "[role=menuitem]", ".exp-btn", ".halt-chip"])
      expect(pressed(cls), cls).toBe(true);
  });
  it("the pressed state shows at once and eases out on release (80-120 ms)", () => {
    expect(SHEETS["v4tokens.css"]).toMatch(/--press-out: var\(--d-fast\)/);
    expect(SHEETS["app.css"]).toMatch(/:active[^{]*\{[^}]*transition-duration: 0s/);
  });
  it("the browser's grey tap flash is off, and the tab bar has no long-press preview", () => {
    const css = SHEETS["app.css"];
    expect(css).toMatch(/html \{[^}]*-webkit-tap-highlight-color: transparent/);
    expect(css).toMatch(/\.tabbar \{[^}]*-webkit-touch-callout: none/);
  });
});
