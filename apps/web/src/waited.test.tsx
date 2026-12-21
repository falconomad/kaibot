// B7-5 (#1622): the page of a rule waiting for its test says how long it has waited, and when that is past the expected
// weekday, that it is late and still in the queue. (Expected by and the minute's re-read: lib/rules.test.ts and
// pages/RuleBuilderM37.dom.test.tsx.)
import { describe, expect, it, vi } from "vitest";
import { ruleFrom } from "./lib/rules";
import { waitedLine } from "./lib/ruleWait";
import { RuleResult } from "./pages/RuleResult";
import { render } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const rule = (state: string, test: unknown, frozen_at: string | null = "2026-12-17T21:30:00Z") =>
  ruleFrom({ id: 2, name: "Quality dip", state, frozen_at, test, fields: {} })!;
const queued = rule("frozen", { state: "queued" });
const at = (iso: string) => Date.parse(iso);

describe("B7-5: the time waited", () => {
  it("counts from the lock, in whole units, with the lock day", () => {
    expect(waitedLine(queued, at("2026-12-17T21:55:00Z"))).toBe("Waiting 25 min so far, since it was locked Thu 17 Dec.");
    expect(waitedLine(queued, at("2026-12-18T02:00:00Z"))).toBe("Waiting 4 h so far, since it was locked Thu 17 Dec.");
    expect(waitedLine(rule("frozen", { state: "running" }), at("2026-12-18T23:30:00Z"))).toBe("Waiting 26 h so far, since it was locked Thu 17 Dec.");
  });
  it("on the expected day it is not late; the New York day after, it says so (queued only)", () => {
    expect(waitedLine(queued, at("2026-12-19T04:00:00Z"))).not.toMatch(/later than expected/); // still Fri 18 Dec in New York
    expect(waitedLine(queued, at("2026-12-19T06:00:00Z"))).toBe("Waiting 32 h so far, since it was locked Thu 17 Dec. "
      + "That is later than expected: the test has not run yet, and the rule is still in the queue.");
    expect(waitedLine(rule("frozen", { state: "running" }), at("2026-12-21T06:00:00Z"))).not.toMatch(/later/);
  });
  it("nothing for a rule that is not waiting, or without a lock time", () => {
    expect(waitedLine(rule("frozen", { state: "queued" }, null))).toBeNull();
    expect(waitedLine(rule("tested", { state: "done", verdict: "passed" }))).toBeNull();
    expect(waitedLine(rule("draft", undefined, null))).toBeNull();
  });
  it("the page shows it under the verdict", () => {
    vi.useFakeTimers({ now: at("2026-12-18T02:00:00Z"), toFake: ["Date"] });
    const html = render(<RuleResult rule={queued} />);
    vi.useRealTimers();
    expect(html).toContain('<p class="muted num rules-waited" style="margin-bottom:0">Waiting 4 h so far, since it was locked Thu 17 Dec.</p>');
    expect(html.indexOf("rules-waited")).toBeGreaterThan(html.indexOf("Waiting for its test: expected by Fri 18 Dec."));
  });
});
