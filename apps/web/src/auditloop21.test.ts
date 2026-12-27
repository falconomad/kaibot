// Audit loop, round 21: what jsdom can't lay out is measured by scripts/mobile_check.py --stress (stress_names); this keeps its rules.
import { describe, expect, it } from "vitest";
import css from "./app.css?raw";

describe("R21-APP-1: a sheet's Close stays on a narrow screen", () => {
  it("a long word in the title can be broken, and on a phone the arrows stand on a line of their own", () => {
    expect(css).toMatch(/\.sheet-title \{[^}]*overflow-wrap: anywhere;/);
    expect(css).toMatch(/@media \(max-width: 420px\) \{ \.sheet-head \{ flex-wrap: wrap; \} \.sheet-nav \{ order: 1; width: 100%;/);
  });
});
