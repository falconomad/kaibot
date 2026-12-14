// #1371 (from #1329, docs/design/type_shape_scale.md section 5): the token lint. Every font size and corner in the
// dashboard comes from the design system's scale (v4tokens.css: --t-cap 13, --t-sm 15, --t-md 17, --t-lg 20, --t-xl 28,
// --t-hero 44/60; --r-tag 8, --r-input 12, --r-row 16, --r-card 24, --r-pill), and every width breakpoint is one of
// the agreed set. A literal fails the pull request, not a nightly. An exception is written on its line with
// "token-exempt: <reason>", and this test lists the ones it accepted.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const SRC = fileURLToPath(new URL(".", import.meta.url));
const TOKEN_FILES = new Set(["tokens.css", "v4tokens.css"]);
/** Width breakpoints: 360 and 420 (small phones), 760 / 761 (phone / tablet), 1100 (the header fold), 1280. A
 *  max-width one pixel under a step (359, 1099) is the same line seen from below. */
export const BREAKPOINTS = new Set([359, 360, 420, 760, 761, 1099, 1100, 1280]);
const SIZE_TOKEN: Record<number, string> = { 12: "--t-cap", 13: "--t-cap", 14: "--t-sm", 15: "--t-sm", 16: "--t-md", 17: "--t-md",
  18: "--t-lg", 20: "--t-lg", 24: "--t-xl", 28: "--t-xl", 30: "--t-xl", 34: "--t-xl", 44: "--t-hero", 60: "--t-hero" };
const RADIUS_TOKEN: Record<number, string> = { 2: "--r-pill", 4: "--r-tag or --r-pill", 6: "--r-tag or --r-pill", 8: "--r-tag", 10: "--r-row",
  12: "--r-input", 14: "--r-input or --r-row", 16: "--r-row", 18: "--r-row", 20: "--r-row or --r-card", 24: "--r-card", 999: "--r-pill" };

function files(dir: string, ext: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) files(p, ext, out);
    else if (name.endsWith(ext)) out.push(p);
  }
  return out;
}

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

const show = (f: Finding) => `${f.file.startsWith(SRC) ? relative(SRC, f.file) : f.file}:${f.line} ${f.text}`;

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
    const found = files(SRC, ".css").filter((f) => !TOKEN_FILES.has(f.split(/[\\/]/).pop()!))
      .flatMap((f) => lintCss(f, readFileSync(f, "utf8"), exempt));
    expect(found.map(show).join("\n")).toBe("");
  });
  it("no page or component writes an inline font size or corner by hand", () => {
    const found = files(SRC, ".tsx").filter((f) => !/\.test\.tsx$|testkit/.test(f))
      .flatMap((f) => lintTsx(f, readFileSync(f, "utf8"), exempt));
    expect(found.map(show).join("\n")).toBe("");
  });
  it("lists the exceptions it accepted, so a review sees them", () => {
    // expected after the mapping: the ▲/▼ glyph and the order mark (sized to their figure), the company tile's squircle
    const list = exempt.map(show);
    console.info(`token-exempt (${list.length}):\n${list.join("\n")}`);
    expect(list.length).toBeLessThanOrEqual(8);
  });
});
