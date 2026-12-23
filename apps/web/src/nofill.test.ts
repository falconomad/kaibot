// The owner's rule (22 Dec 2026): no coloured or gradient fill behind rows, cards or open groups. Colour lives in icons,
// chips and charts. Every rule that paints a tint or a gradient is named here with what it is; a new one fails until it is
// one of these, or loses its fill (audit 8, W9-4).
import { describe, expect, it } from "vitest";

const sheets = import.meta.glob("./**/*.css", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const FILL = /background(?:-color|-image)?:[^;}]*(?:-tint|gradient|var\(--(?:ht|tt|tf|pt)\b|var\(--fill)/;
/** Small marks: a word, a figure, an icon, a step's dot. */
const CHIP = /\.(tag|badge|kb-badge|kb-pchip|ti-chip|cp-lock|rm-pill|sp-chg|sp-row-tag|row-tag|pf-tag|pf-kind|pf-paper|pf-meter|pf-chip|kb-chip|rules-chip|idea-chip|rules-suggested|rules-phrase|cp-tag|lc-chip|how-mark|pm-mark|rb-chip|rb-nexticon|rb-node|rb-filled li|cp-test-ic|cp-path-nd|cp-letters span|steps span|gain|loss|tk-fx)\b/;
/** Drawn things: a chart's or a picture's own parts, a slider's track, a loading bar's shine. */
const PICTURE = /\.(sk|skel|rx-weeks|lk-in|lk-seal|rules-rankpic|rb-cal|rb-sig|rules-day|cp-range|pf-more)\b/;
/** The two alert strips under the header, one line each (cleanup.md 4, "Notice"), and the header's run button. */
const NOTICE = /\.(riskstrip|haltbar-in|kb-runsw)\b/;

export function fills(css: string): string[] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
  return [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter((m) => FILL.test(m[2])).flatMap((m) => m[1].split(/,(?![^(]*\))/)).map((x) => x.trim());
}
describe("no coloured fill behind rows, cards or groups", () => {
  it("finds one", () => { expect(fills(".card { background: var(--loss-tint); } .a, .b:is(.x, .y) { color: red; background: linear-gradient(red, blue) }")).toEqual([".card", ".a", ".b:is(.x, .y)"]); });
  it("every tint and gradient belongs to a chip, a picture or a notice strip", () => {
    const left = Object.entries(sheets).flatMap(([f, css]) => fills(css).filter((s) => ![CHIP, PICTURE, NOTICE].some((k) => k.test(s))).map((s) => `${f}: ${s}`));
    expect(left).toEqual([]);
  });
});
