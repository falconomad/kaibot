// The Rules area's rows (lib/rulesview.ts): the facts of the pre-registration, and that nothing missing or failed looks passed.
import { describe, expect, it } from "vitest";
import prereg from "../../../../docs/prereg/trend_momentum.md?raw";
import type { Experiment } from "./experiment";
import { ruleFrom, type RuleState, type StoredRule } from "./rules";
import { TEMPLATES } from "./ruleTemplates";
import { CURRENT_FACTS, VIEW_ICON, currentRuleRows, exampleRow, figures, markView, pathOf, ruleRow, tenYearRow, testsLeft, verdictView } from "./rulesview";

describe("the current rule's five rows (docs/prereg/trend_momentum.md, not the audit's sketch)", () => {
  const lines = currentRuleRows("21:50 (15:50 ET)");
  it("five labels in the spec's order", () => {
    expect(lines.map((l) => l.title)).toEqual(["Picks from", "Looks for", "Sells when", "Decides", "Stays out when"]);
  });
  it("each figure is the pre-registration's", () => {
    const all = lines.map((l) => l.sub).join(" ");
    expect(all).toContain("90 trading days");
    expect(prereg).toMatch(/over the last 90 sessions/);
    expect(all).toContain("$5 or more");
    expect(all).toContain("$50 million");
    expect(prereg).toMatch(/price >= \$5 and 20-day average dollar volume >= \$50M/);
    expect(CURRENT_FACTS.holds).toBe("Up to 30");
    expect(prereg).toMatch(/at most 30 names/);
    expect(all).toContain("100-day average");
    expect(all).toContain("more than 15% in one day");
    expect(all).toContain("SPY is below its 200-day average: buys nothing new, keeps what it holds");
    expect(prereg).toMatch(/new buys only while SPY's close is above its 200-day simple average/);
    expect(all).not.toMatch(/past year|no market filter/i);
    expect(lines[3].sub).toContain("orders go out on Wednesday near the close: 21:50 (15:50 ET)");
  });
});

const rule = (over: object = {}): StoredRule => ruleFrom({ id: 2, name: "Quality dip", state: "tested", frozen_at: "2026-12-12T20:00:00Z", fields: { universe: { kind: "sp500" } }, test: { state: "done", idea_no: 2 },
  result: { verdict: "did_not_pass", marks: { s1_after_costs: true, s2_doubled_costs: true, s3_chance: null, s4_luck: false, s5_point_in_time: false }, after_costs_vs_spy: 1.1, doubled_costs_vs_spy: 0.2, luck_range: [-2, 4.1],
    power_line: { could_detect_pts: 3, shows_pts: 1.1 }, idea_no_programme: 31, pass_mark_now: "2.4%" }, ...over })!;
const at = (state: RuleState): StoredRule => ({ ...rule(), state });
const ALL: RuleState[] = ["draft", "queued", "testing", "could_not_run", "tested", "did_not_pass", "passed", "experiment", "retired"];

describe("rows", () => {
  it("only a rule that passed is green, in the list, on its page and on its way", () => {
    for (const s of ALL) {
      const good = s === "passed" || s === "experiment";
      expect([s, ruleRow(at(s)).tone === "green"]).toEqual([s, s === "passed"]);
      expect([s, verdictView(at(s)).tone === "green"]).toEqual([s, good]);
      expect([s, pathOf(s).some((m) => m.tone === "green")]).toEqual([s, good]);
      expect(VIEW_ICON[ruleRow(at(s)).icon]).toBeTruthy();
    }
  });
  it("a result: the marks met fill the ring, the bar's height is one line", () => {
    const v = verdictView(rule());
    expect(v).toMatchObject({ title: "Did not pass", tone: "red", share: 2 / 5 });
    expect(v.info).toBe("It had to clear 2.4%: idea 31 tested so far. The more ideas, the higher the bar.");
    expect(verdictView(rule({ result: { verdict: "did_not_pass" } })).share).toBeNull(); // no marks sent: none counted
    expect(verdictView(at("queued"), Date.parse("2026-12-14T15:00:00Z"))).toMatchObject({ title: "Waiting for its test", line: "Expected by Mon 14 Dec.", share: null });
  });
  it("a mark that was not judged is grey and says so", () => {
    expect(markView(null)).toEqual({ icon: "minus", tone: "grey", word: "not judged" });
    expect([markView(true).tone, markView(false).tone]).toEqual(["green", "red"]);
  });
  it("four figures; what a result does not carry stays a dash", () => {
    expect(figures(rule()).map((f) => [f.label, f.value, f.note])).toEqual([["After costs", "+1.1% a year", "against the same amount in SPY"], ["If costs were double", "+0.2% a year", "against the same amount in SPY"],
      ["Could it be luck?", "Yes", "−2.0% to +4.1% a year"], ["Smallest edge it can see", "3.0% a year", "yours shows 1.1"]]);
    expect(figures(rule({ result: null })).map((f) => f.value)).toEqual(["—", "—", "—", "—"]);
  });
  it("tests left: a dot per test; without an answer no number", () => {
    expect(testsLeft({ limit: 3, used: 1, left: 2, resetsOn: "2027-01-01" } as never)).toEqual({ title: "2 of 3 tests left", sub: expect.stringMatching(/^New count on Fri 1 Jan/), dots: [true, true, false] });
    expect(testsLeft(null)).toEqual({ title: "Tests left this month", sub: "Not available yet", dots: [] });
  });
  it("an example says its own fields, and no figure about returns", () => {
    expect(TEMPLATES.map((t) => exampleRow(t).sub)).toEqual(["Weekly · 30 stocks · market filter", "Monthly · 20 stocks · no market filter", "Weekly · 20 stocks · market filter", "Weekly · 15 stocks · market filter", "Weekly · 20 stocks · no market filter"]);
  });
  it("the ten-year test: unknown is grey, failed is red, being re-run is amber", () => {
    const e = { evidence: "failed_gate_b", label: "x" } as Experiment;
    expect(tenYearRow(null)).toMatchObject({ tone: "grey", title: "Ten-year test: not available yet" });
    expect(tenYearRow(e)).toMatchObject({ tone: "red", title: "Ten-year test: did not pass" });
    expect(tenYearRow({ ...e, retest: true } as Experiment).tone).toBe("amber");
  });
});
