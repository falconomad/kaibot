// Audit 7 follow-up (D7-10 area): a push to a detail page slides its content (the loading skeleton first) in from 24 px
// to the right (kb-push). A transform counts as scrollable overflow, so on a 390 px phone the skeleton reached 398 px
// and the page became 398 px wide: wider than the screen, which can leave a phone's page zoomed out. The page's main
// column clips what slides past its sides (overflow-x: clip: no scroll box, so sticky headers keep working).
import { describe, expect, it } from "vitest";

const { readFileSync } = (await import(/* @vite-ignore */ ["node", "fs"].join(":"))) as { readFileSync(path: URL, enc: "utf8"): string };
const css = readFileSync(new URL("./app.css", import.meta.url), "utf8");

describe("a push never makes the page wider than the screen", () => {
  it("the push still slides in from the right", () => {
    expect(css).toMatch(/@keyframes kb-push \{ from \{[^}]*translateX\(24px\)/);
  });
  it("main clips horizontal overflow without becoming a scroll box", () => {
    const rules = [...css.matchAll(/(^|\n)main \{([^}]*)\}/g)].map((m) => m[2]);
    expect(rules.some((r) => /overflow-x:\s*clip/.test(r))).toBe(true);
    // never hidden or auto: either would make main a scroll container and break position: sticky inside it
    expect(rules.some((r) => /overflow(-x)?:\s*(hidden|auto|scroll)/.test(r))).toBe(false);
  });
  it("the skeleton itself is never wider than its column", () => {
    expect(css).toMatch(/\.sk \{[^}]*max-width: 100%/);
    expect(css).toMatch(/\.sk-stack \{[^}]*min-width: 0/);
  });
});
