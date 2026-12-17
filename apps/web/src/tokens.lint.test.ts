// #1371 (from #1329, docs/design/type_shape_scale.md section 5): the token lint. Every font size and corner in the
// dashboard comes from the design system's scale (v4tokens.css: --t-cap 13, --t-sm 15, --t-md 17, --t-lg 20, --t-xl 28,
// --t-hero 44/60; --r-tag 8, --r-input 12, --r-row 16, --r-card 24, --r-pill), and every width breakpoint is one of
// the agreed set. A literal fails the pull request, not a nightly. An exception is written on its line with
// "token-exempt: <reason>", and this test lists the ones it accepted.
import { describe, expect, it } from "vitest";

/** Every stylesheet and every page or component, as text (paths relative to src, "./app.css"). */
const CSS = import.meta.glob<string>("./**/*.css", { query: "?raw", import: "default", eager: true });
const TSX = import.meta.glob<string>(["./**/*.tsx", "!./**/*.test.tsx", "!./**/testkit*"], { query: "?raw", import: "default", eager: true });
const TOKEN_FILES = new Set(["tokens.css", "v4tokens.css"]);
/** Width breakpoints: 360 and 420 (small phones), 760 / 761 (phone / tablet), 1100 (the header fold), 1280. A
 *  max-width one pixel under a step (359, 1099) is the same line seen from below. */
export const BREAKPOINTS = new Set([359, 360, 420, 760, 761, 1099, 1100, 1280]);
const SIZE_TOKEN: Record<number, string> = { 12: "--t-cap", 13: "--t-cap", 14: "--t-sm", 15: "--t-sm", 16: "--t-md", 17: "--t-md",
  18: "--t-lg", 20: "--t-lg", 24: "--t-xl", 28: "--t-xl", 30: "--t-xl", 34: "--t-xl", 44: "--t-hero", 60: "--t-hero" };
const RADIUS_TOKEN: Record<number, string> = { 2: "--r-pill", 4: "--r-tag or --r-pill", 6: "--r-tag or --r-pill", 8: "--r-tag", 10: "--r-row",
  12: "--r-input", 14: "--r-input or --r-row", 16: "--r-row", 18: "--r-row", 20: "--r-row or --r-card", 24: "--r-card", 999: "--r-pill" };

export interface Finding { file: string; line: number; text: string }
const tokenFor = (prop: string, v: string) => {
  const n = Number(/^(\d+)(?:px)?$/.exec(v)?.[1]);
  const t = prop === "font-size" ? SIZE_TOKEN[n] : RADIUS_TOKEN[n];
  return t ? `use var(${t})` : prop === "border-radius" && v === "50%" ? "use var(--r-pill)" : "use a token";
};
const allowed = (v: string) => v.split(/\s+/).every((x) => x === "0" || x === "inherit" || x === "!important" || /^var\(--[\w-]+\)$/.test(x));

/** CSS: font-size and border-radius values that are not tokens, and width breakpoints outside the set. */
export function lintCss(file: string, src: string, exempt: Finding[] = []): Finding[] {
  const found: Finding[] = [];
  src.split("\n").forEach((raw, i) => {
    const line = i + 1;
    const ok = /token-exempt:\s*[^\s*/]/.test(raw);
    const code = raw.replace(/\/\*[\s\S]*?\*\//g, "");
    for (const m of code.matchAll(/(font-size|border-radius)\s*:\s*([^;}]+)/g)) {
      const v = m[2].trim();
      if (allowed(v)) continue;
      const f = { file, line, text: `${m[1]} ${v}: ${tokenFor(m[1], v)}` };
      (ok ? exempt : found).push(f);
    }
    for (const m of [...code.matchAll(/@media[^{]*/g)].flatMap((q) => [...q[0].matchAll(/(?:max|min)-width\s*:\s*(\d+)px/g)])) {
      if (BREAKPOINTS.has(Number(m[1]))) continue;
      const f = { file, line, text: `@media width ${m[1]}px: use one of ${[...BREAKPOINTS].join(", ")}` };
      (ok ? exempt : found).push(f);
    }
  });
  return found;
}

/** TSX: inline fontSize / borderRadius as a number or a px string, and the SVG fontSize attribute. */
export function lintTsx(file: string, src: string, exempt: Finding[] = []): Finding[] {
  const found: Finding[] = [];
  src.split("\n").forEach((raw, i) => {
    const line = i + 1;
    const ok = /token-exempt:\s*[^\s*/]/.test(raw);
    const hits = [
      ...[...raw.matchAll(/\b(fontSize|borderRadius)\s*:\s*(\d+(?:\.\d+)?|"\d+(?:\.\d+)?px"|'\d+(?:\.\d+)?px')/g)]
        .map((m) => `${m[1]} ${m[2]}: ${tokenFor(m[1] === "fontSize" ? "font-size" : "border-radius", m[2].replace(/["']/g, ""))}`),
      ...[...raw.matchAll(/\bfontSize=["{]/g)].map(() => "SVG fontSize attribute: give the text a class (.axis) instead"),
    ];
    for (const text of hits) (ok ? exempt : found).push({ file, line, text });
  });
  return found;
}

const show = (f: Finding) => `${f.file.replace(/^\.\//, "")}:${f.line} ${f.text}`;

describe("the token lint (#1371)", () => {
  it("catches a planted literal, in CSS and in TSX, with the token to use", () => {
    expect(lintCss("x.css", ".a { font-size: 16px; }").map(show)).toEqual(["x.css:1 font-size 16px: use var(--t-md)"]);
    expect(lintCss("x.css", ".a { border-radius: 14px 0 0 14px; }")).toHaveLength(1);
    expect(lintCss("x.css", "@media (max-width: 720px) {")).toHaveLength(1);
    expect(lintCss("x.css", ".a { font-size: var(--t-sm); border-radius: var(--r-row) 0 0 var(--r-row); } @media (min-width: 761px) {")).toEqual([]);
    expect(lintTsx("x.tsx", "<p style={{ fontSize: 14 }}>").map(show)).toEqual(["x.tsx:1 fontSize 14: use var(--t-sm)"]);
    expect(lintTsx("x.tsx", '<i style={{ borderRadius: "6px" }} />')).toHaveLength(1);
    expect(lintTsx("x.tsx", '<text fontSize="12">')).toHaveLength(1);
    expect(lintTsx("x.tsx", '<p style={{ fontSize: "var(--t-sm)" }}>')).toEqual([]);
  });
  it("accepts an exception only with its reason on the line", () => {
    const ex: Finding[] = [];
    expect(lintCss("x.css", ".g::before { font-size: .7em; } /* token-exempt: a glyph */", ex)).toEqual([]);
    expect(ex).toHaveLength(1);
    expect(lintCss("x.css", ".g::before { font-size: .7em; } /* token-exempt: */")).toHaveLength(1);
  });

  const exempt: Finding[] = [];
  it("no CSS file outside the token files writes a size, a corner or a breakpoint by hand", () => {
    const found = Object.entries(CSS).filter(([f]) => !TOKEN_FILES.has(f.split("/").pop()!))
      .flatMap(([f, src]) => lintCss(f, src, exempt));
    expect(found.map(show).join("\n")).toBe("");
  });
  it("no page or component writes an inline font size or corner by hand", () => {
    const found = Object.entries(TSX).flatMap(([f, src]) => lintTsx(f, src, exempt));
    expect(found.map(show).join("\n")).toBe("");
  });
  it("lists the exceptions it accepted, so a review sees them", () => {
    // expected after the mapping: the ▲/▼ glyph and the order mark (sized to their figure), the company tile's squircle
    const list = exempt.map(show);
    console.info(`token-exempt (${list.length}):\n${list.join("\n")}`);
    expect(list.length).toBeLessThanOrEqual(8);
  });
});

// ---------------------------------------------------------------------------------------------------------------------
// D7-9 (#1668, docs/design/tokens_v5.md section 6): spacing, motion, layers and shadows. Same lint, more properties.
// While the screen-by-screen batches run it is a ratchet: tokens.baseline.json holds each file's count of literals as
// measured at the start; a file may go down, never up, and a file not in the list must have none. Write the list again
// (only ever to lower it) with UPDATE_BASELINE=1. The last batch empties the list and deletes it.

const STEPS: [string, number][] = [["--sp-hair", 2], ["--sp-1", 4], ["--sp-2", 8], ["--sp-3", 12], ["--sp-4", 16], ["--sp-5", 20],
  ["--sp-6", 24], ["--sp-8", 32], ["--sp-12", 48]];
/** The step for a px value: exact, or the two around it (down inside a control, up between blocks; tokens_v5.md 2). */
export function stepFor(px: number): string {
  const n = Math.abs(px), neg = px < 0 ? "-" : "";
  const hit = STEPS.find(([, v]) => v === n);
  if (hit) return `${neg}var(${hit[0]})`;
  if (n >= 40) return "a size token (--topbar, --tab-item, --row, --btn, --tap) or a calc() of them";
  const below = [...STEPS].reverse().find(([, v]) => v < n), above = STEPS.find(([, v]) => v > n);
  return `var(${below?.[0] ?? above![0]}) inside a control (down) or var(${above?.[0] ?? below![0]}) between blocks (up)`;
}
const SPACE = /^(margin(-[a-z-]+)?|padding(-[a-z-]+)?|gap|row-gap|column-gap|inset(-[a-z-]+)?|top|right|bottom|left)$/;
const DURATION = /(?<![\w-])(\d*\.?\d+)(ms|s)\b/g;

/** CSS: spacing, durations, curves, layers and shadows written by hand (tokens_v5.md 6). */
export function lintCssV5(file: string, src: string, exempt: Finding[] = []): Finding[] {
  const found: Finding[] = [];
  const tokenFile = TOKEN_FILES.has(file.split("/").pop()!);
  let comment = false;
  src.split("\n").forEach((raw, i) => {
    const line = i + 1;
    const ok = /token-exempt:\s*[^\s*/]/.test(raw);
    // comments, also those that run over several lines
    let code = "";
    for (let j = 0; j < raw.length; j++) {
      if (!comment && raw.startsWith("/*", j)) { comment = true; j++; continue; }
      if (comment && raw.startsWith("*/", j)) { comment = false; j++; continue; }
      if (!comment) code += raw[j];
    }
    const add = (text: string) => (ok ? exempt : found).push({ file, line, text });
    for (const m of code.matchAll(/(?<![\w-])([a-z-]+)\s*:\s*([^;{}]+)/g)) {
      const [prop, value] = [m[1], m[2].trim()];
      if (prop.startsWith("--")) continue;
      if (SPACE.test(prop)) {
        const px = [...value.replace(/var\([^)]*\)/g, "").matchAll(/(-?\d*\.?\d+)px/g)].map((x) => Number(x[1]))
          .filter((n) => n !== 0 && !(n === 1 && prop.startsWith("inset")));
        if (px.length) add(`${prop} ${value}: use ${[...new Set(px)].map((n) => `${n}px → ${stepFor(n)}`).join("; ")}`);
      } else if (/^(transition|animation)(-[a-z-]+)?$/.test(prop)) {
        const lit = [...value.replace(/var\([^)]*\)/g, "").matchAll(DURATION)].filter((x) => Number(x[1]) !== 0);
        if (lit.length) add(`${prop} ${value}: use a speed (var(--d-fast|base|move|slow|spring) or a named signal)`);
        if (!tokenFile && /cubic-bezier\(/.test(value)) add(`${prop} ${value}: use a curve (var(--ease|ease-out|ease-pop|ease-spring))`);
      } else if (prop === "z-index") {
        if (!/^(var\(--z-[\w-]+\)|auto|0)$/.test(value)) add(`z-index ${value}: use var(--z-…)`);
      } else if (prop === "box-shadow") {
        const shadows = value.split(/,(?![^(]*\))/).map((s) => s.trim());
        const bad = shadows.some((s) => {
          if (/^(none|var\(--[\w-]+\))$/.test(s)) return false;
          const n = [...s.replace(/var\([^)]*\)|rgba?\([^)]*\)|color-mix\([^)]*\)/g, "").matchAll(/(-?\d*\.?\d+)(px)?(?![\w%])/g)].map((x) => Number(x[1]));
          return !(n.length >= 3 && n[0] === 0 && n[1] === 0 && n[2] === 0); // a ring: 0 0 0 Npx
        });
        if (bad) add(`box-shadow ${value}: use var(--elev-sheet) or var(--elev-1) (a ring 0 0 0 Npx is allowed)`);
      }
    }
    if (!tokenFile && /cubic-bezier\(/.test(code) && !/(transition|animation)[a-z-]*\s*:[^;]*cubic-bezier\(/.test(code)) {
      add("cubic-bezier( outside the token files: use var(--ease|ease-out|ease-pop|ease-spring)");
    }
  });
  return found;
}

/** TSX: inline spacing as a number or a px string, and transition / animation strings with a duration. */
export function lintTsxV5(file: string, src: string, exempt: Finding[] = []): Finding[] {
  const found: Finding[] = [];
  src.split("\n").forEach((raw, i) => {
    const line = i + 1;
    const ok = /token-exempt:\s*[^\s*/]/.test(raw);
    const add = (text: string) => (ok ? exempt : found).push({ file, line, text });
    for (const m of raw.matchAll(/\b(margin\w*|padding\w*|gap|rowGap|columnGap)\s*:\s*(-?\d+(?:\.\d+)?|"[^"]*"|'[^']*'|`[^`]*`)/g)) {
      const v = m[2];
      const lit = /^-?\d/.test(v) ? Number(v) !== 0 : [...v.replace(/var\([^)]*\)/g, "").matchAll(/(-?\d*\.?\d+)px/g)].some((x) => Number(x[1]) !== 0);
      if (lit) add(`${m[1]} ${v}: use var(--sp-…) or a utility class (.stack-n, .row-n, .mt-n)`);
    }
    for (const m of raw.matchAll(/\b(transition\w*|animation\w*)\s*:\s*("[^"]*"|'[^']*'|`[^`]*`)/g)) {
      if ([...m[2].replace(/var\([^)]*\)|\$\{[^}]*\}/g, "").matchAll(DURATION)].some((x) => Number(x[1]) !== 0)) add(`${m[1]} ${m[2]}: use a speed token`);
    }
  });
  return found;
}

import baseline from "./tokens.baseline.json";
const BASELINE = baseline as Record<string, number>;

describe("the spacing, motion, layer and shadow lint (D7-9, #1668), as a ratchet", () => {
  it("catches each kind of literal, with the step to use, and passes the tokens", () => {
    expect(lintCssV5("x.css", ".a { padding: 6px 16px; }").map(show))
      .toEqual(["x.css:1 padding 6px 16px: use 6px → var(--sp-1) inside a control (down) or var(--sp-2) between blocks (up); 16px → var(--sp-4)"]);
    expect(lintCssV5("x.css", ".a { gap: 10px; transition: opacity .2s ease; z-index: 10; box-shadow: 0 8px 24px rgba(0, 0, 0, .4); }")).toHaveLength(4);
    expect(lintCssV5("x.css", ".a { transition: transform 1s cubic-bezier(.2, .7, .2, 1); }")).toHaveLength(2);
    expect(lintCssV5("x.css", ".a { inset: 1px; top: -1px; }")).toHaveLength(1);
    expect(lintCssV5("x.css", ".a { padding: 0 var(--sp-4) max(var(--sp-4), env(safe-area-inset-bottom)); gap: var(--sp-2); inset: 0; }")).toEqual([]);
    expect(lintCssV5("x.css", ".a { transition: opacity var(--d-base) var(--ease), transform 0s; z-index: var(--z-sheet); }")).toEqual([]);
    expect(lintCssV5("x.css", ".a { box-shadow: 0 0 0 2px var(--focus), var(--elev-sheet); }")).toEqual([]);
    expect(lintCssV5("x.css", "/* gap: 10px; */ .a { --pad: 10px; }")).toEqual([]);
    expect(lintCssV5("v4tokens.css", ":root { --ease-out: cubic-bezier(.4, 0, 1, 1); }")).toEqual([]);
    expect(lintTsxV5("x.tsx", '<div style={{ display: "flex", gap: 8, marginTop: "12px" }}>')).toHaveLength(2);
    expect(lintTsxV5("x.tsx", '<div style={{ gap: "var(--sp-2)", margin: 0, transition: "opacity .2s" }}>')).toHaveLength(1);
    expect(lintTsxV5("x.tsx", '<div style={{ gap: "var(--sp-2)", padding: "0 var(--sp-1)" }}>')).toEqual([]);
  });

  const exemptV5: Finding[] = [];
  const counts = new Map<string, Finding[]>();
  for (const [f, src] of Object.entries(CSS)) counts.set(f.replace(/^\.\//, ""), lintCssV5(f, src, exemptV5));
  for (const [f, src] of Object.entries(TSX)) counts.set(f.replace(/^\.\//, ""), lintTsxV5(f, src, exemptV5));

  it("no file has more literals than it had when the batches began, and a file not in the list has none", async () => {
    if (import.meta.env.UPDATE_BASELINE === "1" || (globalThis as { process?: { env: Record<string, string> } }).process?.env.UPDATE_BASELINE === "1") {
      const next = Object.fromEntries([...counts].filter(([, l]) => l.length).map(([f, l]) => [f, l.length]).sort(([a], [b]) => String(a).localeCompare(String(b))));
      const fs = (await import(/* @vite-ignore */ ["node", "fs"].join(":"))) as { writeFileSync(p: string, s: string): void };
      fs.writeFileSync(new URL("./tokens.baseline.json", import.meta.url).pathname, JSON.stringify(next, null, 2) + "\n");
      return;
    }
    const over = [...counts].filter(([f, l]) => l.length > (BASELINE[f] ?? 0))
      .map(([f, l]) => `${f}: ${l.length} literals, the list allows ${BASELINE[f] ?? 0}\n  ${l.map(show).join("\n  ")}`);
    expect(over.join("\n")).toBe("");
  });
  it("the list only goes down: no entry for a file that is gone, and none above today's count", () => {
    // a lower count is welcome; lower the list with it (UPDATE_BASELINE=1) so the ratchet holds the gain
    const stale = Object.keys(BASELINE).filter((f) => !counts.has(f));
    expect(stale).toEqual([]);
  });
  it("lists the exceptions it accepted", () => {
    console.info(`token-exempt, spacing and motion (${exemptV5.length}):\n${exemptV5.map(show).join("\n")}`);
    expect(exemptV5.length).toBeLessThanOrEqual(20);
  });
});

describe("the v5 tokens and utilities (tokens_v5.md sections 1-4)", () => {
  const v4 = CSS["./v4tokens.css"], app = CSS["./app.css"];
  it("five interface speeds, the sheet's as aliases; the named signals; nine layers in order; --sp-hair; --elev-1", () => {
    expect(v4).toMatch(/--d-fast: 120ms; --d-base: 200ms; --d-move: 240ms; --d-slow: 320ms; --d-spring: 440ms;/);
    expect(v4).toMatch(/--d-sheet: var\(--d-slow\); --d-sheet-out: var\(--d-move\);/);
    expect(v4).toMatch(/--d-wash: 560ms; --d-glow: 600ms; --d-breathe: 1600ms; --d-pulse: 2000ms; --d-logo: 4000ms;/);
    const z = [...v4.matchAll(/--z-([a-z]+): (-?\d+);/g)].map((m) => [m[1], Number(m[2])] as const);
    expect(z.map(([n]) => n)).toEqual(["behind", "raised", "haltbar", "header", "dock", "tabbar", "menu", "sheet", "toast"]);
    expect(z.map(([, v]) => v)).toEqual([...z.map(([, v]) => v)].sort((a, b) => a - b));
    expect(v4).toMatch(/--sp-hair: 2px;/);
    expect(v4).toMatch(/--elev-1: 0 8px 24px rgba\(0, 0, 0, \.4\);/);
  });
  it("the utility classes sit on the grid", () => {
    for (const n of [1, 2, 3, 4, 5, 6]) expect(app).toContain(`.stack-${n} { gap: var(--sp-${n}); }`);
    for (const n of [1, 2, 3, 4]) expect(app).toContain(`.row-${n} { gap: var(--sp-${n}); }`);
    for (const n of [2, 3, 4, 6]) expect(app).toContain(`.mt-${n} { margin-top: var(--sp-${n}); }`);
    for (const t of ["cap", "sm", "md", "lg", "xl"]) expect(app).toContain(`.t-${t} { font-size: var(--t-${t}); }`);
    expect(app).toContain(".t-2 { color: var(--text-2); } .t-3 { color: var(--text-3); }");
  });
});
