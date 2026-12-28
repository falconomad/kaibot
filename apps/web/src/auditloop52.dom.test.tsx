// Audit loop, round 52: a stock that a price exit sold after the decision is no short buy to come (R52-WEB-1), and the unfilled sale of a
// part of a holding is not promised for the next session (R52-PHONE-2).
// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { unfilledFrom, unfilledNext } from "./lib/engineevents";
import { nextAction, type NextInput } from "./lib/nextaction";

describe("R52-WEB-1: short buys", () => {
  const detail = { state: "trading", multi_day: { book: "open", rules: { trend_momentum: { last_decision: "2026-12-29", exit: "list", standing: { state: "sent", fill_session: "2026-12-30", short: [["KO", 5], ["NEE", 3]] } } } } };
  const carry = (session: string, skipped: Record<string, string>) => ({ type: "multi_day_carry", ts: `${session}T20:50:00Z`, run_id: 1, payload: { strategy: "trend_momentum", session, of: "2026-12-30", carried: [], skipped, risk_off: false } });
  const next = (events: unknown[], now = "2027-01-04T17:00:00Z") => nextAction({ run: { id: 1, kind: "paper", status: "running" }, detail, engine: { live: true, asleep: false }, calendar: null, held: 7, now: Date.parse(now), tz: "America/New_York", events } as unknown as NextInput);
  const SOLD = "sold since the decision";
  it("what was sold since the decision does not come back before the next one", () => {
    expect(next([])).toBe("Next: 2 short buys sent again today at 15:50 ET");
    expect(next([carry("2026-12-31", { KO: SOLD })])).toBe("Next: 1 short buy sent again today at 15:50 ET");
    expect(next([carry("2026-12-31", { KO: SOLD, NEE: SOLD })])).toBe("Next: weekly orders on Wed 6 Jan 2027 at 15:50 ET");
  });
  it("any other reason counts for its own day only", () => {
    expect(next([carry("2026-12-31", { KO: "not buyable: gap" })])).toBe("Next: 2 short buys sent again today at 15:50 ET");
    expect(next([carry("2027-01-04", { KO: "not buyable: gap" })], "2027-01-04T20:55:00Z")).toBe("Next: 1 short buy sent again now, until 15:57 ET");
  });
});

describe("R52-PHONE-2: the unfilled sale of a part", () => {
  const next = (purpose: string | undefined, filled: number) => unfilledNext(unfilledFrom([{ type: "multi_day_unfilled", ts: "2026-12-15T21:00:00Z", run_id: 1, payload: { strategy: "own_rule", symbol: "KO", side: "sell", qty: 30, filled, left: 30 - filled, session: "2026-12-15", purpose } }] as never, 1)[0]);
  it("is not sent again; a whole sale is", () => {
    for (const p of ["half_stop", "half_profit", "third_profit"]) {
      expect(next(p, 0)).toBe("kaibo judges the stock again after the close.");
      expect(next(p, 10)).toBe("This sale of a part is not sent again: the rest stays in the holding.");
    }
    for (const p of ["sell", undefined]) expect(next(p, 10)).toBe("The sale is sent again at the next session's close.");
  });
});
