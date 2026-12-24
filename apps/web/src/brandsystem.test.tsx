// Brand system v1 (docs/design/brand/brand_system_v1.md, #265): the colours derive from the Rising k logo, blue is
// kept for the logo, the one action, links, focus and the live point, and the experiment is a neutral lab note.
import { describe, expect, it } from "vitest";
import appCss from "./app.css?raw";
import listsCss from "./pages/lists.css?raw";
// #723: the list editor's rules come with its chunk (pages/lists.css); together they are what that page gets
const css = `${appCss}\n${listsCss}`;
import tokens from "./tokens.css?raw";

// Design's file lives outside apps/web; read it from disk (this project has no Node types, so the reader is typed by hand).
const { readFileSync } = (await import(/* @vite-ignore */ ["node", "fs"].join(":"))) as { readFileSync(path: URL, enc: "utf8"): string };
const designTokens = readFileSync(new URL("../../../docs/design/brand/tokens_v1.css", import.meta.url), "utf8");

const block = (src: string, head: string) => src.slice(src.indexOf(head)).split("}")[0];
const values = (b: string) => Object.fromEntries([...b.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].replace(/\s*\/\*.*$/, "").trim()]));

describe("brand system v1", () => {
  it("the app's colour tokens are Design's, dark and light, value for value", () => {
    for (const head of [':root, :root[data-theme="dark"] {', ':root[data-theme="light"] {']) {
      const want = values(block(designTokens, head)), have = values(block(tokens, head));
      for (const [name, v] of Object.entries(want)) if (!name.startsWith("--font")) expect(have[name], `${head} ${name}`).toBe(v);
      expect(Object.keys(want).length).toBeGreaterThan(40);
    }
  });
  it("only the theme setting switches the theme (#720): lib/theme.ts, and index.html before the first paint", () => {
    const sources = import.meta.glob("./**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
    expect(Object.entries(sources).filter(([f, s]) => !/\.test\./.test(f) && /data-theme|dataset\.theme/.test(s)).map(([f]) => f)).toEqual(["./lib/theme.ts"]);
  });
  it("no colour is typed into the stylesheet: every one is a token", () => {
    expect(css.match(/#[0-9A-Fa-f]{6}\b/g) ?? []).toEqual([]);
  });
  it("the one action is brand blue; a selected filter is ink; a destructive button is never blue", () => {
    // "Soft" (owner's pick, 23 Dec 2026): white words on a deeper blue, and red words on the raised face
    expect(css).toMatch(/:is\(button, a\.btn\)\.primary \{[^}]*background-image: var\(--face-main\)[^}]*color: var\(--on-main\)/);
    expect(css).toContain(".chip-btn[aria-pressed=true] { border-color: var(--ink); background: var(--ink); color: var(--paper); }");
    expect(css).toContain("button.danger { color: var(--loss); }");
    expect(css).toMatch(/button\.destructive \{[^}]*background-image: var\(--face-end\)/);
  });
  it("a push button is raised, sinks in when pressed, and gets its border back in high contrast", () => {
    expect(css).toMatch(/border: 0; background-color: var\(--raised\); box-shadow: var\(--lift\)/);
    expect(css).toMatch(/:active[^{]*\{\s*box-shadow: var\(--press\)/);
    expect(css).toMatch(/@media \(forced-colors: active\), \(prefers-contrast: more\) \{ button[^{]*\{ border: 1px solid; \}/);
    // a link drawn as a button too: `.btn` stands bare, as weak as :where() the base rule kept its outline (23 Dec 2026)
    expect(css).toMatch(/\), \.btn \{\s*border: 0;/);
    expect(css).toContain(":is(button, a).btn { border: 1px solid; } }");
    // a row in a card is no push button: no shadow of its own
    expect(css).toContain(".danger:not(.lc-row)");
  });
  it("the words on the two solid faces read at 4.5:1 in the middle of the face, both themes", () => {
    const lum = (h: string) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((x) => (x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4)); return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]; };
    const mid = (a: string, b: string) => "#" + [1, 3, 5].map((i) => Math.round((parseInt(a.slice(i, i + 2), 16) + parseInt(b.slice(i, i + 2), 16)) / 2).toString(16).padStart(2, "0")).join("");
    for (const k of ["main", "end"]) {
      const one = [...tokens.matchAll(new RegExp(`--${k}-1: (#\\w{6})`, "g"))], two = [...tokens.matchAll(new RegExp(`--${k}-2: (#\\w{6})`, "g"))];
      expect(one.length).toBe(2);
      one.forEach((m, i) => expect(1.05 / (lum(mid(m[1], two[i][1])) + .05)).toBeGreaterThanOrEqual(4.5));
    }
  });
  it("controls have a border that can be seen, and one focus ring", () => {
    expect(css).toMatch(/button, \.btn \{[^}]*border: 1px solid var\(--control\)/);
    expect(css).toMatch(/input\[type=email\][^{]*\{[^}]*border: 1px solid var\(--control\)/);
    expect(css).not.toContain("outline: 2px solid var(--sea)");
    expect(css.match(/outline: 2px solid var\(--focus\)/g)!.length).toBeGreaterThan(5);
  });
  it("the experiment is a lab note: neutral, dashed, with the flask; other notes are neutral and nothing honest is blue", () => {
    expect(css).toMatch(/\.exp-tag, \.exp-pill, \.row-tag \{ color: var\(--exp-text\); background: var\(--exp-bg\); border: 1px dashed var\(--exp-line\); \}/);
    // on Home the rows are plain; the experiment is violet and a note grey in the icon's square only (owner, 22 Dec 2026)
    expect(css).toContain(".status-chip.exp { --c: var(--ai); --t: var(--ai-tint); --l: var(--ai-line); }");
    expect(css).not.toMatch(/\.status-row\.(exp|info|warn|breach) \{/);
    expect(css).toContain(".tag.info { color: var(--slate); background: var(--surface-2); }");
    // halts keep their red, in the icon
    expect(css).toContain(".status-chip.breach { --c: var(--loss); --t: var(--loss-tint); --l: var(--loss-line); }");
  });
  it("a gain or loss figure carries its arrow as well as its sign; the active tab carries a short bar", () => {
    expect(css).toMatch(/\.num \.gain::before, \.num\.gain::before \{ content: "▲/);
    expect(css).toMatch(/\.num \.loss::before, \.num\.loss::before \{ content: "▼/);
    expect(css).toMatch(/\.tabbar a\.active::before \{[^}]*width: 28px; height: 3px;[^}]*background: var\(--sea\)/); // owner, 22 Dec 2026: a short bar in place of the point
  });
});
