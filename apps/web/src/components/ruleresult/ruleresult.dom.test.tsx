// @vitest-environment jsdom
// #1943: a test's five marks come from the server (0087), also "not judged"; nothing is guessed when it sends none.
import { afterEach, describe, expect, it } from "vitest";
import { mount, unmount } from "../../a11y/dom";
import { markRows } from "../../lib/ruleMarks";
import { ruleFrom } from "../../lib/rules";
import { Marks } from "./Marks";
import { RuleRoad } from "./RuleRoad";

const rule = (marks: unknown, universe: object = { kind: "sp500" }) => ruleFrom({ id: 1, name: "x", state: "tested", fields: { universe }, test: { state: "done", verdict: "did_not_pass" },
  result: { verdict: "did_not_pass", marks } })!;
const ALL = { s1_after_costs: false, s2_doubled_costs: false, s3_chance: true, s4_luck: null, s5_point_in_time: false };
afterEach(async () => { await unmount(); });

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
  it("each mark says its state in a word; the card is absent without marks", async () => {
    await mount(<Marks rule={rule(ALL)} />);
    expect([...document.querySelectorAll(".rr-word")].map((e) => e.textContent)).toEqual(["not met", "not met", "met", "not judged", "not met"]);
    expect(document.querySelector(".rr-markhead")!.textContent).toBe("The five marks1 of 5 met");
    await unmount();
    await mount(<Marks rule={rule(null)} />);
    expect(document.querySelector(".rr-marks")).toBeNull();
  });
});

describe("the waiting rule's road", () => {
  it("opens the stage it stands at, and says each stage's state in a word", async () => {
    await mount(<RuleRoad state="queued" />);
    expect([...document.querySelectorAll("details")].map((d) => [d.querySelector(".rr-word")!.textContent, d.open])).toEqual([["done", false], ["now", true], ["later", false], ["later", false]]);
  });
});
