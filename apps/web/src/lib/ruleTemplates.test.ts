// C7-2 (#1611): the "Start from" examples stay inside the grammar and carry no figure about returns.
import { describe, expect, it } from "vitest";
import { LIVE_TEMPLATE, TEMPLATES, TEMPLATE_KEYS, templateLine, templateOf } from "./ruleTemplates";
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
  it("shows the rule in words and no performance figure on any card", () => {
    for (const x of TEMPLATES) {
      const words = [x.title, x.idea, templateLine(x)].join(" ");
      expect(words).not.toMatch(/%|a year|return|beat|backtest|profit|gain|outperform|\$/i);
      // the live copy's note names a sell threshold of the rule (15% in one day), never a result
      expect(x.note ?? "").not.toMatch(/a year|return|beat|backtest|profit|gain|outperform|\$/i);
    }
    expect(templateLine(LIVE_TEMPLATE)).toBe("Each week after Tuesday's close, from the S&P 500, hold the 30 stocks with the strongest and steadiest rise over the last 90 trading days; keep each until it falls below rank 100. It buys nothing new while the S&P 500 is below its 200-day average.");
    expect(LIVE_TEMPLATE.note).toMatch(/not the same/);
  });
  it("marks every field it fills as suggested, and leaves 'Why should this work?' to the owner", () => {
    expect(TEMPLATE_KEYS).not.toContain("why");
    expect(templateOf("leaders_monthly")?.title).toBe("12-month leaders, monthly");
    expect(templateOf("nope")).toBeNull();
  });
});
