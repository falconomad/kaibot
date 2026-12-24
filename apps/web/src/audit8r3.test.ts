// Audit 8, round 3: words that were not true on a short day or after a lost connection (W10-5, W10-7), and one limit for
// "is this check-in still fresh" on Safety and in the header (QA on #2105).
import { describe, expect, it, vi } from "vitest";
import { sheetOf } from "./lib/activityview";
import { steps } from "./lib/helpwords";
import { lostSight } from "./lib/safetycards";
import { UNKNOWN_STOPS } from "./lib/stopfacts";
import { commandFailed } from "./lib/useControls";
import { firstResults } from "./lib/useResults";
import { NO_ANSWER, NOT_SENT, refusedBy, said } from "./lib/writes";

vi.mock("./lib/api", async () => import("./pages/testkit-api"));

describe("W10-5: a short day closes at 13:00 in New York", () => {
  it("the first results: the start day's own close", () => {
    expect(firstResults("2026-12-24")).toBe("The first results appear after the first close, Thu 24 Dec at 19:00 Berlin (13:00 ET).");
    expect(firstResults("2026-12-23")).toBe("The first results appear after the first close, Wed 23 Dec at 22:00 Berlin (16:00 ET).");
    expect(firstResults("2027-03-17")).toContain("at 21:00 Berlin (16:00 ET)"); // New York is on summer time, Berlin not yet
    expect(firstResults("2026-12-25")).toContain("Mon 28 Dec"); // a start on a holiday
    expect(firstResults(null)).toBe("The first results appear after the first close.");
  });
  it("the help and an unfilled order name the close, never 16:00 alone", () => {
    const help = JSON.stringify(steps(UNKNOWN_STOPS));
    expect(help).toContain("by the close (16:00 ET, 13:00 ET on a short day)");
    expect(help).not.toContain("by 16:00 ET");
    const u = { symbol: "AAA", side: "buy", rule: "trend_momentum", session: "2026-12-24", ts: "2026-12-24T18:01:00Z", qty: 3, filled: 0, left: 3 };
    expect(JSON.stringify(sheetOf({ kind: "unf", u, ts: u.ts } as never))).toContain("not filled by the close expires");
  });
});

describe("W10-7: only the server's own answer says that a command was not taken", () => {
  it("a lost connection says that it may have arrived; a refusal says that nothing was sent", () => {
    expect(commandFailed(Object.assign(new TypeError("Failed to fetch"), { code: "" }))).toBe("No answer to the command: it may have arrived. Check the state shown here. You can try again: a second try of the same command is queued once.");
    expect(commandFailed({ code: "42501", message: "not authorised" })).toBe("The command was refused: this sign-in isn't allowed to do that. Sign out and in again, then try once more. Nothing was sent to the engine.");
    expect(refusedBy(new Error("boom"))).toBe(false);
    expect(refusedBy(null)).toBe(false);
  });
  it("offline and 20 seconds without an answer keep their own words", () => {
    for (const m of [NOT_SENT, NO_ANSWER]) expect(said(new Error(m), commandFailed(new Error(m)))).toBe(m);
  });
});

it("lostSight lets a check-in go when the header does: after 90 s, not 60", () => {
  const beat = (age: number) => ({ ts: new Date(Date.now() - age * 1000).toISOString() });
  const link = { offline: true, dbDown: false };
  expect(lostSight(link, beat(75))).toBe(false);
  expect(lostSight(link, beat(100))).toBe(true);
  expect(lostSight(link, undefined)).toBe(true);
});
