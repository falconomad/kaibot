// Audit 8, round 2 (W9): what the pages say while the daily prices are held or late, in the send window, on a short day,
// and about a day that is not this week's. Pure words; the pages' part is audit8r2.dom.test.tsx.
import { describe, expect, it } from "vitest";
import type { Heartbeat, Run } from "./lib/api";
import { type NextInput, nextAction } from "./lib/nextaction";
import { decisionText, nextDecision, nextDecisionShort } from "./lib/nextdecision";
import { ordersOf, points, weeks } from "./lib/results";
import { GROUPS as NETS } from "./lib/safetynets";
import { heroView } from "./lib/safetycards";
import { SAFETY_NET_TEXT, WATCHDOG_TEXT } from "./lib/safetyview";
import { noDecisionFacts } from "./lib/statusrows";
import { multiDayFrom } from "./lib/experiment";
import { LABEL_TINY, tradingLine, tradingState } from "./lib/tradingstate";

const RUN = { id: 1, kind: "paper", status: "running", level: "balanced", amount_usd: 10_000 } as unknown as Run;
/** New York time in December (EST). */
const ny = (d: string, hm: string) => Date.parse(`${d}T${hm}:00-05:00`);
const HELD = [{ session: "2026-12-22", rules: ["trend_momentum"], held: true, why: "the daily prices are held for a person's check: 512 values changed" }];
const LATE = [{ session: "2026-12-22", rules: ["trend_momentum"] }];
const DUE = { state: "due", decided: "2026-12-22", fill_session: "2026-12-23" }, MET = { state: "met", decided: "2026-12-15", fill_session: "2026-12-16", sent_on: "2026-12-16" };
const detail = (standing: object, over: object = {}, md: object = {}, rule: object = {}) => ({ state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true,
  multi_day: { book: "open", rules: { trend_momentum: { standing, last_decision: (standing as { decided: string }).decided, ...rule } }, ...md }, ...over });
const next = (d: unknown, now: number, over: Partial<NextInput> = {}) => nextAction({ run: RUN, detail: d, engine: { live: true, asleep: false }, now, tz: "America/New_York", ...over });
const NOON = ny("2026-12-23", "12:40");

describe("W9-1: a decision already taken comes before the hold's line", () => {
  it("held prices: today's orders first, then what waits", () => {
    expect(next(detail(DUE, {}, { data_late: HELD }), NOON)).toBe("Next: orders go out today at 15:50 ET; the decision after that waits for your check of the prices for Tue 22 Dec");
  });
  it("also when the rule says that its next decision waits, and with a second rule that has none", () => {
    expect(next(detail(DUE, {}, { data_late: HELD }, { waiting: "the daily prices are held" }), NOON)).toMatch(/^Next: orders go out today at 15:50 ET;/);
    const d = detail(DUE, {}, { data_late: HELD }) as { multi_day: { rules: Record<string, unknown> } };
    d.multi_day.rules = { mom_12_1_band: { waiting: "held", standing: { state: "undecided" } }, ...d.multi_day.rules };
    expect(next(d, NOON)).toMatch(/^Next: orders go out today at 15:50 ET;/);
  });
  it("late prices, and buys that are sent again", () => {
    expect(next(detail(DUE, {}, { data_late: LATE }), NOON)).toBe("Next: orders go out today at 15:50 ET; the decision after that waits for the prices for Tue 22 Dec");
    expect(next(detail({ ...MET, state: "sent", short: [["APA", 10, 0]] }, {}, { data_late: HELD }), NOON)).toBe("Next: 1 short buy sent again today at 15:50 ET; the next decision waits for your check of the prices for Tue 22 Dec");
  });
  it("a block of the buys is still said", () => {
    expect(next(detail(DUE, { trading_state: "reducing_only", entry_block: "data_check" }, { data_late: HELD }), NOON)).toContain("; buys on hold, daily prices failed a check; the decision after that waits");
  });
  it("nothing decided: the hold's line, as before", () => {
    expect(next(detail(MET, {}, { data_late: HELD }), NOON)).toBe("Next: decision once the prices for Tue 22 Dec are checked");
    expect(next(detail(MET, {}, { data_late: LATE }), NOON)).toBe("Next: decision once the prices for Tue 22 Dec arrive");
  });
  it("the row does not say that kaibo has not decided when it has", () => {
    const row = (standing: object) => noDecisionFacts(multiDayFrom(detail(standing, {}, { data_late: HELD }) as never))[0];
    expect(row(MET).text).toBe("The prices for Tue 22 Dec are in; kaibo decides once you have checked them");
    expect(row(DUE).text).toBe("The prices for Tue 22 Dec are in; kaibo takes its next decision once you have checked them");
    expect(JSON.stringify(row(DUE).body)).toContain("What it has already decided still goes out");
    expect(JSON.stringify(row(MET).body)).not.toContain("already decided");
  });
});

const beat = (d: object, now: number, age = 5) => ({ process: "engine", ts: new Date(now - age * 1000).toISOString(), detail: d }) as unknown as Heartbeat;
const line = (d: object, now: number, run = RUN, age = 5) => tradingState(run, { heartbeat: [beat(d, now, age)], pending_commands: [], halts_today: [] }, [], now);
describe("W9-2: a hold or late prices in force: amber, never 'all good'", () => {
  it.each([["held", HELD, "your check of the daily prices"], ["late", LATE, "the daily prices"]])("%s: the header's line", (_n, data_late, what) => {
    const s = line(detail(MET, {}, { data_late }), NOON);
    expect(tradingLine(s)).toBe(`Heads up — the next decision waits for ${what}`);
    expect([s.tone, s.needsYou, LABEL_TINY[s.kind]]).toEqual(["warn", false, "Heads up"]);
  });
  it("in every calm state: the send window, the market filter, after the close, asleep", () => {
    const late = { data_late: HELD }, wait = "the next decision waits for your check of the daily prices";
    expect(tradingLine(line(detail(DUE, {}, late), ny("2026-12-23", "15:52")))).toBe(`Heads up — orders are going out now; ${wait}`);
    expect(tradingLine(line(detail(MET, { entry_block: "market_filter_off" }, late), NOON))).toBe(`Heads up — market filter off; ${wait}`);
    expect(tradingLine(line(detail(MET, { state: "market_closed" }, late), ny("2026-12-23", "17:00")))).toBe(`Heads up — ${wait}`);
    const night = line(detail(MET, { state: "stopped" }, late), ny("2026-12-23", "22:00"), RUN, 9000);
    expect(night.kind).toBe("heads_up");
    expect(night.reason).toMatch(/^asleep · starts .*; the next decision waits/);
  });
  it("a red state, a pause and an ended run keep their own words; without a hold nothing changes", () => {
    expect(line(detail(MET, { account_clean: false }, { data_late: HELD }), NOON).kind).toBe("selling_only");
    expect(line(detail(MET, {}, { data_late: HELD }), NOON, { ...RUN, status: "paused" } as Run).reason).toBe("paused by you");
    expect(line(detail(MET, {}, { data_late: HELD, book: "ended" }), NOON).kind).toBe("selling_only");
    expect(tradingLine(line(detail(MET), NOON))).toBe("Running — nothing blocks new buys");
  });
  it("Safety's card says it too, awake and asleep", () => {
    for (const [d, now, chip, age] of [[detail(MET, {}, { data_late: HELD }), NOON, { live: true, asleep: false, sub: "" }, 5],
      [detail(MET, { state: "stopped" }, { data_late: HELD }), ny("2026-12-23", "22:00"), { live: false, asleep: true, sub: "starts 13:45" }, 9000]] as const) {
      const hero = heroView({ run: RUN, chip, ts: line(d, now, RUN, age), beat: beat(d, now, age), lost: false, red: [], warn: [] });
      expect(hero).toMatchObject({ tone: "amber", title: "Heads up" });
      expect(hero.line).toContain("he next decision waits for your check of the daily prices.");
    }
  });
});

describe("W9-7: in the send window nothing is 'next … at 15:50'", () => {
  it("15:52: the orders go out now, with the end of the window", () => {
    expect(next(detail(DUE), ny("2026-12-23", "15:49"))).toBe("Next: orders go out today at 15:50 ET");
    expect(next(detail(DUE), ny("2026-12-23", "15:52"))).toBe("Next: orders go out now, until 15:57 ET");
    expect(next(detail(DUE), ny("2026-12-23", "15:52"), { tz: "Europe/Berlin" })).toBe("Next: orders go out now, until 15:57 ET (21:57 your time)");
    expect(next(detail({ ...DUE, fill_session: "2026-12-24" }), ny("2026-12-24", "12:52"))).toBe("Next: orders go out now, until 12:57 ET");
  });
});

describe("W9-8: times follow the day's real close", () => {
  it("the weekly decision's sheet: the next session's own order time", () => {
    expect(decisionText("trend_momentum", ny("2026-12-23", "17:00"))).toBe("Trend momentum decides after a close, once a week, and its orders go out 10 minutes before the next close (12:50 ET on Thu 24 Dec, a short day).");
    expect(decisionText("trend_momentum", ny("2026-12-24", "12:00"))).toContain("(12:50 ET today, a short day)");
    expect(decisionText("trend_momentum", ny("2026-12-24", "14:00"))).toContain("before the next close (15:50 ET).");
    expect(decisionText("trend_momentum", NOON)).toContain("(15:50 ET).");
  });
  it("the two safety nets act before the close, whenever that is", () => {
    for (const t of [WATCHDOG_TEXT, SAFETY_NET_TEXT, JSON.stringify(NETS)]) expect(t).not.toMatch(/15:5[56]/);
    expect(WATCHDOG_TEXT).toContain("5 minutes before the close");
    expect(SAFETY_NET_TEXT).toContain("4 minutes before the close");
  });
});

describe("W9-9: a day that is not this week's has its date", () => {
  const wed = detail({ ...MET, decided: "2026-12-22", fill_session: "2026-12-23" });
  it("Wed 23 Dec: the next decision is Tue 29 Dec, not 'Tue'", () => {
    expect(nextDecisionShort(wed, ny("2026-12-23", "17:00"), "Europe/Berlin")).toBe("Tue 29 Dec");
    expect(nextDecision(wed, ny("2026-12-23", "17:00"))).toBe("Tue 29 Dec");
    expect(nextDecisionShort(wed, ny("2026-12-27", "12:00"), "Europe/Berlin")).toBe("Tue 29 Dec");
  });
  it("in its own week the weekday is enough", () => {
    expect(nextDecisionShort(wed, ny("2026-12-28", "12:00"), "Europe/Berlin")).toBe("Tue after 22:00");
    expect(nextDecision(wed, ny("2026-12-28", "12:00"))).toBe("Tue");
    expect(nextDecisionShort(wed, ny("2026-12-29", "12:00"), "Europe/Berlin")).toBe("Today after 22:00");
  });
});

describe("W9-6: a week's orders are those up to its last close", () => {
  it("the orders of a day without a close yet are not in the row", () => {
    const all = points(10_000, ["2026-12-21", "2026-12-22"].map((session) => ({ session, closeEquity: 10_000, marked: true, exposure: 0.5 })) as never, []);
    const o = (session: string, side: "buy" | "sell", symbol: string) => ({ session, side, symbol, qty: 1, price: 10, usd: 10, pnl: null, stop: false }) as unknown as ReturnType<typeof ordersOf>[number];
    const w = weeks(all, 10_000, [o("2026-12-22", "sell", "PG"), o("2026-12-23", "buy", "KO"), o("2026-12-23", "sell", "PM")])[0];
    expect([w.sold, w.bought, w.orders.length]).toEqual([1, 0, 1]);
    expect(w.sentence).not.toMatch(/KO|PM/);
  });
});
