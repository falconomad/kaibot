import { describe, expect, it } from "vitest";
import { nextStep, stageOf, track, trackChip } from "./ruletrack";

describe("C7-4 (#1613): the road of a rule", () => {
  it("places each state on the four stages", () => {
    expect(stageOf("draft")).toBe(0);
    expect(stageOf("queued")).toBe(1);
    expect(stageOf("passed")).toBe(2);
    expect(stageOf("experiment")).toBe(3);
    expect(stageOf("retired")).toBeNull();
  });
  it("marks done, now, next; a rule that did not pass closes the road after it", () => {
    expect(track("draft").map((s) => s.mark)).toEqual(["now", "next", "next", "next"]);
    expect(track("passed").map((s) => s.mark)).toEqual(["done", "done", "now", "next"]);
    expect(track("did_not_pass").map((s) => s.mark)).toEqual(["done", "done", "now", "closed"]);
    expect(track("could_not_run").map((s) => s.mark)).toEqual(["done", "now", "closed", "closed"]);
    expect(track("retired").every((s) => s.mark === "closed")).toBe(true);
  });
  it("says the test's cost, that a paper experiment does not run yet, and no figure", () => {
    const words = track("draft").map((s) => `${s.title} ${s.note}`).join(" ");
    expect(words).toBe("Draft free Frozen and tested uses 1 of 3 tests a month Result passed or not Paper experiment not run yet");
    expect(nextStep("passed")).toMatch(/Nothing runs paper experiments yet/);
    expect(trackChip("testing")).toBe("2 of 4 · Frozen and tested");
    for (const s of ["draft", "queued", "testing", "could_not_run", "tested", "did_not_pass", "passed", "experiment", "retired"] as const)
      expect(nextStep(s)).not.toMatch(/%|a year/);
  });
});
