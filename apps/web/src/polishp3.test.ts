// Audit 7 area D polish (#1680; Design's answers in docs/design/polish_p3_v5.md): D7-14 type, D7-15 iPhone safe areas
// and the keyboard over a sheet, D7-16 what may be animated. Read from the stylesheets, as the token lint does.
import { describe, expect, it } from "vitest";
import app from "./app.css?raw";
import potchart from "./components/potchart.css?raw";
import haltchip from "./components/haltchip.css?raw";
import themes from "./tokens.css?raw";
import { keyboardViewport } from "./lib/viewport";

const CSS = import.meta.glob<string>("./**/*.css", { query: "?raw", import: "default", eager: true });
const bare = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "");
/** Every declaration block whose selector list matches `sel` exactly, inside or outside a media query. */
const blocks = (src: string, sel: string) =>
  [...bare(src).matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter((m) => m[1].trim() === sel).map((m) => m[2]);
const decl = (body: string, prop: string) => new RegExp(`(?:^|;)\\s*${prop}\\s*:\\s*([^;]+)`).exec(body)?.[1].trim();

describe("D7-14: type on the scale, weights that are loaded", () => {
  it("the chart's order mark is --t-cap (13 px), not 0.75 em", () => {
    expect(decl(blocks(potchart, ".chart-ordermark")[0], "font-size")).toBe("var(--t-cap)");
  });
  it("no stylesheet asks for weight 800 or 900 (Outfit is loaded at 400 to 700)", () => {
    for (const [file, src] of Object.entries(CSS)) expect(bare(src), file).not.toMatch(/font-weight\s*:\s*(800|900)/);
  });
});

describe("D7-15: the notch never covers the header or the page, at every width", () => {
  /** The words of a value split at top-level spaces (not inside max(...) or calc(...)). */
  const words = (v: string) => {
    const out: string[] = []; let depth = 0, cur = "";
    for (const ch of v) {
      if (ch === "(") depth++; if (ch === ")") depth--;
      if (ch === " " && depth === 0) { if (cur) out.push(cur); cur = ""; } else cur += ch;
    }
    return cur ? [...out, cur] : out;
  };
  const sides = (body: string) => {
    const p = words(decl(body, "padding") ?? "");
    return [decl(body, "padding-left") ?? p[3] ?? p[1], decl(body, "padding-right") ?? p[1]];
  };
  it("every header.top and main padding rule takes the larger of its own and the safe-area inset on each side", () => {
    let seen = 0;
    for (const sel of ["header.top", "main"]) {
      for (const body of blocks(app, sel)) {
        if (!/padding(-left|-right)?\s*:/.test(body)) continue;
        const [l, r] = sides(body);
        expect(l, `${sel} { ${body} }`).toMatch(/^max\((\d+px|var\(--sp-\d+\)), env\(safe-area-inset-left\)\)$/);
        expect(r, `${sel} { ${body} }`).toMatch(/^max\((\d+px|var\(--sp-\d+\)), env\(safe-area-inset-right\)\)$/);
        seen++;
      }
    }
    expect(seen).toBeGreaterThanOrEqual(6); // header: base, phones, from 761 px, under 360; main: base, phones
  });

  it("a sheet fits the visible part of the screen: above the keyboard while it is open", () => {
    const root = blocks(app, ".sheet-root")[0], sheet = blocks(app, ".sheet")[0];
    expect(decl(root, "top")).toBe("var(--vv-top, 0px)");
    expect(decl(root, "height")).toBe("var(--vv-h, 100%)");
    expect(bare(sheet)).toMatch(/max-height: calc\(var\(--vv-h, 100dvh\) \* \.88\)/);
  });

  it("keyboardViewport writes the visible height and offset while it runs and removes them when it stops", () => {
    const listeners: Record<string, () => void> = {};
    const vv = { height: 844, offsetTop: 0, addEventListener: (t: string, f: () => void) => { listeners[t] = f; },
      removeEventListener: (t: string) => { delete listeners[t]; } };
    const style = new Map<string, string>();
    const el = { style: { setProperty: (k: string, v: string) => style.set(k, v), removeProperty: (k: string) => style.delete(k) } };
    const stop = keyboardViewport(el, vv);
    expect(style.get("--vv-h")).toBe("844px");
    vv.height = 508; vv.offsetTop = 12; // the keyboard opens and iOS scrolls the page a little
    listeners.resize(); listeners.scroll();
    expect(style.get("--vv-h")).toBe("508px");
    expect(style.get("--vv-top")).toBe("12px");
    stop();
    expect(style.size).toBe(0);
    expect(Object.keys(listeners)).toEqual([]);
    expect(keyboardViewport(el, undefined)()).toBeUndefined(); // no visualViewport: nothing set, nothing to undo
    expect(style.size).toBe(0);
  });
});

describe("D7-16: anything that moves, grows or fades uses only transform and opacity", () => {
  const transitions = Object.entries(CSS).flatMap(([file, src]) =>
    [...bare(src).matchAll(/transition\s*:\s*([^;}]+)/g)].map((m) => [file, m[1]] as const));
  it("no transition on width, height, top, left, filter or box-shadow, and none on all", () => {
    for (const [file, t] of transitions) {
      for (const part of t.split(",")) {
        expect(part.trim().split(/\s+/)[0], `${file}: ${t}`).not.toMatch(/^(width|height|top|left|right|bottom|filter|box-shadow|all|x)$/);
      }
    }
  });
  it("no hover brightens with a filter: the buttons, the halt chip and the explain tags lay a veil token over their colour", () => {
    for (const [file, src] of Object.entries(CSS)) expect(bare(src), file).not.toMatch(/filter:\s*brightness/);
    expect(bare(themes)).toMatch(/--hover-veil:\s*linear-gradient\(/);
    expect(bare(app)).toMatch(/button:hover:not\(:disabled\), \.btn:hover \{ background-image: var\(--hover-veil\); \}/);
    expect(bare(haltchip)).toMatch(/\.halt-chip:hover \.tag \{ background-image: var\(--hover-veil\); \}/);
  });
  it("the hatched experiment row keeps its hatch under the veil", () => {
    expect(bare(app)).toMatch(/\.status-row\.exp:hover:not\(:disabled\) \{ background-image: var\(--hover-veil\), repeating-linear-gradient/);
  });
});
