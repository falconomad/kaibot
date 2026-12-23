// The blue glow behind sign-in, and no other page (owner, 23 Dec 2026). A fixed layer, opaque cards on top, and text that
// stands directly on the glow keeps its contrast at the glow's brightest point.
import { describe, expect, it } from "vitest";
import css from "./app.css?raw";
import tokens from "./tokens.css?raw";
import { ANCHORS, anchorFor, setGlow } from "./lib/glow";

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
const lum = (h: string) => { const [r, g, b] = hex(h).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
const theme = (head: string) => Object.fromEntries([...tokens.slice(tokens.indexOf(head)).split("}")[0].matchAll(/(--[a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})/g)].map((m) => [m[1], m[2]]));

describe("the glow behind sign-in", () => {
  it("one layer fixed to the viewport, on sign-in only", () => {
    expect(css.match(/body[^\s,{]*::before/g)).toEqual(['body[data-glow="signin"]::before', 'body[data-glow="signin"][data-still]::before']);
    expect(css).toMatch(/body\[data-glow="signin"\]::before \{ content: ""; position: fixed; z-index: var\(--z-behind\); pointer-events: none; top: -100vh; left: -100vw; width: 300vw; height: 300vh;/);
    expect(css).toMatch(/background: var\(--glow-noise\), var\(--glow\); will-change: transform; transform: translate\(-50vw, 50vh\);\s*animation: kb-glow-arrive var\(--d-glow\) var\(--ease\) backwards, kb-glow-drift var\(--d-drift\) ease-in-out infinite;/);
    expect(css).not.toMatch(/background-attachment:\s*fixed/);
    expect(css).toMatch(/\.center \{[^}]*padding: var\(--sp-6\); \}/);
    expect(tokens).toContain("--glow: radial-gradient(36.667% 23.333% at 50% 50%, var(--sea-tint) 0%, var(--paper) 60%);");
    expect(tokens).toMatch(/:root\[data-theme="light"\] \{[^}]*--glow: radial-gradient\(36\.667% 23\.333% at 50% 50%, var\(--blue-100\) 0%, var\(--paper\) 60%\);/);
  });
  it("cards, rows, accordions and sheets are opaque, so text on them keeps the contrast it had", () => {
    for (const sel of [".card {", ".rows {", ".acc {"]) expect(css.slice(css.indexOf(sel)).split("}")[0], sel).toContain("background: var(--surface)");
    expect(css.slice(css.indexOf(".sheet {")).split("}")[0]).toContain("background: var(--surface)");
    expect(css).toMatch(/header\.top \{[^}]*background: color-mix\(in srgb, var\(--surface\) 92%, var\(--paper\)\)/);
  });
  it("text standing on the glow passes AA at its brightest point, dark and light", () => {
    for (const [head, glow] of [[':root, :root[data-theme="dark"] {', "--sea-tint"], [':root[data-theme="light"] {', null]] as const) {
      const t = theme(head);
      const bright = glow ? t[glow] : "#D9E9FF"; // light: --blue-100
      for (const role of ["--ink", "--slate", "--stale", "--sea-ink", "--gain", "--loss"]) expect(ratio(t[role], bright), `${head} ${role}`).toBeGreaterThanOrEqual(4.5);
      expect(ratio(t["--control"], bright), `${head} --control`).toBeGreaterThanOrEqual(3);
    }
  });
});

describe("the glow's place and its slow round", () => {
  it("the round adds to the layer's own transform, starts and ends at rest, and is off with reduced motion", () => {
    const round = /@keyframes kb-glow-drift \{(.*)\}\n/.exec(css)![1];
    expect(round).toContain("0%, 100% { translate: 0 0; scale: 1; }"); // no jump where it starts again
    expect(round).not.toContain("transform"); // the entrance owns that one
    const far = [...round.matchAll(/(-?\d+)v[wh]/g)].map((m) => Math.abs(Number(m[1])));
    expect(far).toHaveLength(4);
    expect(Math.max(...far)).toBeLessThan(50); // the layer reaches a screen past every edge
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{ animation: none !important;/);
    expect(css).toContain('body[data-glow="signin"][data-still]::before { animation: none; }');
  });
  it("only sign-in and /register are its place", () => {
    for (const p of ["/", "/positions", "/activity", "/health", "/more", "/start", "/positions/12", "/report"]) expect(anchorFor(p)).not.toBe("signin");
    const body = { dataset: {} as Record<string, string> }, d = { body } as unknown as Document;
    setGlow("signin", d); expect(body.dataset.glow).toBe("signin");
    setGlow("home", d); expect(body.dataset.glow).toBe("home");
    expect(ANCHORS.signin).toEqual([-50, 50]);
  });
});
