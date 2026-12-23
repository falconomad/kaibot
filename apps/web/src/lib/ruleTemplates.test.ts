// C7-2 (#1611): the "Start from" examples stay inside the grammar and carry no figure about returns.
import { describe, expect, it } from "vitest";
import { LIVE_TEMPLATE, TEMPLATES } from "./ruleTemplates";
import { SIGNALS, normalise } from "./rules";

describe("C7-2 (#1611): Start from", () => {
  it("has four to six examples, the live rule first, each a valid card", () => {
    expect(TEMPLATES.length).toBeGreaterThanOrEqual(4);
    expect(TEMPLATES.length).toBeLessThanOrEqual(6);
    expect(TEMPLATES[0]).toBe(LIVE_TEMPLATE);
    for (const x of TEMPLATES) {
      expect(normalise(x.fields)).toEqual(x.fields);
      expect(x.fields.signals.length).toBeGreaterThan(0);
      for (const s of x.fields.signals) expect(SIGNALS.map((k) => k.id)).toContain(s);
      expect(x.fields.universe).toBe("sp500");
    }
    expect(new Set(TEMPLATES.map((x) => x.id)).size).toBe(TEMPLATES.length);
  });
});
