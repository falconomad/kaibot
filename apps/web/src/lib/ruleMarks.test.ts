// #1943: a test's five marks come from the server (0087), also "not judged"; nothing is guessed when it sends none.
import { describe, expect, it } from "vitest";
import { markRows } from "./ruleMarks";
import { ruleFrom } from "./rules";

const rule = (marks: unknown, universe: object = { kind: "sp500" }) => ruleFrom({ id: 1, name: "x", state: "tested", fields: { universe }, test: { state: "done", verdict: "did_not_pass" },
  result: { verdict: "did_not_pass", marks } })!;
const ALL = { s1_after_costs: false, s2_doubled_costs: false, s3_chance: true, s4_luck: null, s5_point_in_time: false };

describe("the five marks", () => {
  it("reads true, false and not judged, in order, and leaves out what was not sent", () => {
    expect(markRows(rule(ALL)).map((m) => [m.id, m.met])).toEqual([["S1", false], ["S2", false], ["S3", true], ["S4", null], ["S5", false]]);
    expect(markRows(rule({ s1_after_costs: true })).map((m) => m.id)).toEqual(["S1"]);
    expect(markRows(rule({ s1_after_costs: "true" }))[0].met).toBeNull(); // not a boolean: never read as met
    for (const none of [undefined, null, [], {}, "yes"]) expect(markRows(rule(none))).toEqual([]);
  });
  it("S5 says why: a hand-picked list, or that the four marks do not all hold", () => {
    expect(markRows(rule(ALL)).at(-1)!.found).toBe("The four marks above do not all hold on the index as it was each day.");
    expect(markRows(rule(ALL, { kind: "list", list_id: 3, list_name: "AI" })).at(-1)!.found).toBe("A hand-picked list is not the S&P 500 as it was on each day.");
  });
});
