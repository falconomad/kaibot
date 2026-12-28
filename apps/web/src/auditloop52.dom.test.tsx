// Audit loop, round 52: a stock that a price exit sold after the decision is no short buy to come (R52-WEB-1), and the unfilled sale of a
// part of a holding is not promised for the next session (R52-PHONE-2).
// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { unfilledFrom, unfilledNext } from "./lib/unfilled";
import { planView } from "./lib/activityview";
import { sellsLine } from "./lib/holdings";
import { parsePlan, sellWhen } from "./lib/multiday";
import { nextAction, type NextInput } from "./lib/nextaction";
import { mayBuy } from "./lib/planwords";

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

describe("R53-PHONE-1: a stock sold again on a later day", () => {
  const detail = { state: "trading", multi_day: { book: "open", rules: { trend_momentum: { last_decision: "2026-12-29", exit: "list", standing: { state: "sent", fill_session: "2026-12-30", short: ["KO", "NEE"] } } } } };
  const carry = (session: string, skipped: Record<string, string>, more = {}) => ({ type: "multi_day_carry", ts: `${session}T20:50:00Z`, run_id: 1, payload: { strategy: "trend_momentum", session, carried: [], skipped, ...more } });
  const next = (events: unknown[], more = {}) => nextAction({ run: { id: 1, kind: "paper", status: "running" }, detail: { ...detail, ...more }, engine: { live: true, asleep: false }, calendar: null, held: 7, now: Date.parse("2027-01-04T17:00:00Z"), tz: "America/New_York", events } as unknown as NextInput);
  const SOLD = "sold since the decision", WEEKLY = "Next: weekly orders on Wed 6 Jan 2027 at 15:50 ET";
  it("stays out of the short buys, although that day's list leaves it out", () => {
    expect(next([carry("2026-12-31", { NEE: "not buyable: gap" }), carry("2026-12-30", { KO: SOLD })])).toBe("Next: 2 short buys sent again today at 15:50 ET"); // the send's own day
    expect(next([carry("2027-01-01", {}), carry("2026-12-31", { KO: SOLD })])).toBe("Next: 1 short buy sent again today at 15:50 ET");
    expect(next([carry("2027-01-01", { NEE: SOLD }), carry("2026-12-31", { KO: SOLD })])).toBe(WEEKLY);
  });
  it("R67-WEB-2: left out of a late send it stays due", () => {
    expect(next([carry("2026-12-31", { KO: SOLD }, { late_of: "2026-12-30" })])).toBe("Next: 2 short buys sent again today at 15:50 ET");
  });
  it("and is no carried buy on hold", () => {
    expect(next([carry("2026-12-31", { KO: SOLD, NEE: SOLD }, { risk_off: true })])).toBe(WEEKLY);
    expect(next([carry("2026-12-31", { KO: SOLD }, { risk_off: true })])).toBe("Next: carried buys on hold, the market was weak at the last check");
  });
});

describe("R53-WEB-1: the rule's own limit paused its buys", () => {
  const plans = (limits: unknown, sell: unknown[] = []) => parsePlan({ rules: [{ rule: "own_rule", decided_after_close_of: "2027-01-26", fills_at_close_of: "2027-01-27", orders: [], sell, buy_candidates: ["UNH", "AMZN"], note: "sized at 09:00", limits }] });
  const RULE = [{ why: "rule", symbols: [], text: "Your rule paused buying: the pot fell 2% or more this month" }];
  it("Activity names no buy and says the limit", () => {
    expect(planView(plans(RULE)[0]).line).toBe("nothing to sell · no buys: your rule paused buying: the pot fell 2% or more this month · sizes may be adjusted at the close of Wed 27 Jan 2027");
    expect(planView(plans(RULE, [{ symbol: "COST" }])[0]).line).toBe("sell COST · no buys: your rule paused buying: the pot fell 2% or more this month · orders at the close of Wed 27 Jan 2027");
    expect(mayBuy(plans(RULE)[0])).toMatchObject({ names: [], text: ["Your rule paused buying: the pot fell 2% or more this month."] });
  });
  it("a reason without its words is left out", () => expect(mayBuy(plans([{ why: "rule", symbols: [] }])[0]).names).toEqual(["UNH", "AMZN"]));
});

describe("round 54", () => {
  it("R54-WEB-1: a stock that the shortest time held keeps is not said to be sold at the next close", () => {
    const row = { code: "rank", reading: 8, threshold: 7, of: 14, as_of: "2026-12-29" };
    expect(sellWhen([{ ...row, met: false, min_hold: 40 }])[0]).toMatchObject({ met: false, text: "Ranked 8 of 14, outside the top 7: kept until held 40 trading days" });
    expect(sellWhen([{ ...row, reading: null, met: false, min_hold: 40 }])[0].text).toBe("Not ranked today, outside the top 7: kept until held 40 trading days");
    expect(sellWhen([{ ...row, met: true }])[0]).toMatchObject({ met: true, text: "Ranked 8 of 14: sells when outside the top 7" });
  });
  it("R54-WEB-2: with all places taken Activity names no buy", () => {
    const [p] = parsePlan({ rules: [{ rule: "own_rule", decided_after_close_of: "2026-12-15", fills_at_close_of: "2026-12-16", orders: [], sell: [], buy_candidates: ["NEE", "UNH"], note: "sized at 09:00", limits: [{ why: "rule", symbols: [], text: "All places for stocks are taken" }] }] });
    expect(planView(p).line).toMatch(/^nothing to sell · no buys: all places for stocks are taken · sizes may be adjusted at the close of Wed 16 Dec/);
    expect(mayBuy(p)).toMatchObject({ names: [], text: ["All places for stocks are taken."] });
  });
});

describe("R55-WEB-1: the rule's own exits stand beside the decision's readings", () => {
  const near = sellWhen([{ code: "rank", reading: 3, threshold: 9, of: 14, met: false, as_of: "2026-12-17" }])[0];
  it("in the line, also without readings; nothing for a rule without them", () => {
    expect(sellsLine(near, true)).toBe("rank 3 of 14 · out past 9, or by an exit set in your rule");
    expect(sellsLine(null, true)).toBe("by an exit set in your rule");
    expect(sellsLine(near, false)).toBe("rank 3 of 14 · out past 9");
    expect(sellsLine(null)).toBeUndefined();
  });
});
