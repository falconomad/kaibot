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
import { LABEL_TINY } from "./lib/marketsession";
import { tradingLine, tradingState } from "./lib/tradingstate";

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
    expect(next(detail(DUE, {}, { data_late: HELD }), NOON)).toBe("Next: any orders go out today at 15:50 ET; the decision after that waits for your check of the prices for Tue 22 Dec");
  });
  it("also when the rule says that its next decision waits, and with a second rule that has none", () => {
    expect(next(detail(DUE, {}, { data_late: HELD }, { waiting: "the daily prices are held" }), NOON)).toMatch(/^Next: any orders go out today at 15:50 ET;/);
    const d = detail(DUE, {}, { data_late: HELD }) as { multi_day: { rules: Record<string, unknown> } };
    d.multi_day.rules = { mom_12_1_band: { waiting: "held", standing: { state: "undecided" } }, ...d.multi_day.rules };
    expect(next(d, NOON)).toMatch(/^Next: any orders go out today at 15:50 ET;/);
  });
  it("late prices, and buys that are sent again", () => {
    expect(next(detail(DUE, {}, { data_late: LATE }), NOON)).toBe("Next: any orders go out today at 15:50 ET; the decision after that waits for the prices for Tue 22 Dec");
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
    const row = (standing: object) => noDecisionFacts(multiDayFrom(detail(standing, {}, { data_late: HELD }) as never), null, undefined, NOON)[0];
    expect(row(MET).text).toBe("The prices for Tue 22 Dec are in; kaibo decides once you have checked them");
    expect(row(DUE).text).toBe("The prices for Tue 22 Dec are in and wait for your check; the next decision is on Tue 29 Dec");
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
  it("in every calm state: the send window, the market filter, after the close, off at night", () => {
    const late = { data_late: HELD }, wait = "the next decision waits for your check of the daily prices";
    expect(tradingLine(line(detail(DUE, {}, late), ny("2026-12-23", "15:52")))).toBe(`Heads up — orders are going out now; the daily prices wait for your check`);
    expect(tradingLine(line(detail(MET, { entry_block: "market_filter_off" }, late), NOON))).toBe(`Heads up — the market was weak at the last check; ${wait}`);
    expect(tradingLine(line(detail(MET, { state: "market_closed" }, late), ny("2026-12-23", "17:00")))).toBe(`Heads up — ${wait}`);
    const night = line(detail(MET, { state: "stopped" }, late), ny("2026-12-23", "22:00"), RUN, 9000);
    expect(night.kind).toBe("heads_up");
    expect(night.reason).toMatch(/^not running · market closed · must run before the next open; the next decision waits/);
  });
  it("a red state, a pause and an ended run keep their own words; without a hold nothing changes", () => {
    expect(line(detail(MET, { account_clean: false }, { data_late: HELD }), NOON).kind).toBe("selling_only");
    expect(line(detail(MET, {}, { data_late: HELD }), NOON, { ...RUN, status: "paused" } as Run).reason).toBe("paused by you");
    expect(line(detail(MET, {}, { data_late: HELD, book: "ended" }), NOON).kind).toBe("selling_only");
    expect(tradingLine(line(detail(MET), NOON))).toBe("Running — nothing blocks new buys");
  });
  it("Safety's card says it too, running and off at night", () => {
    for (const [d, now, chip, age] of [[detail(MET, {}, { data_late: HELD }), NOON, { live: true, asleep: false, sub: "" }, 5],
      [detail(MET, { state: "stopped" }, { data_late: HELD }), ny("2026-12-23", "22:00"), { live: false, asleep: true, sub: "market closed" }, 9000]] as const) {
      const hero = heroView({ run: RUN, chip, ts: line(d, now, RUN, age), beat: beat(d, now, age), lost: false, red: [], warn: [] });
      expect(hero).toMatchObject({ tone: "amber", title: "Heads up" });
      expect(hero.line).toContain("he next decision waits for your check of the daily prices.");
    }
  });
});

describe("W9-7: in the send window nothing is 'next … at 15:50'", () => {
  it("15:52: the orders go out now, with the end of the window", () => {
    expect(next(detail(DUE), ny("2026-12-23", "15:49"))).toBe("Next: any orders go out today at 15:50 ET");
    expect(next(detail(DUE), ny("2026-12-23", "15:52"))).toBe("Next: any orders go out now, until 15:57 ET");
    expect(next(detail(DUE), ny("2026-12-23", "15:52"), { tz: "Europe/Berlin" })).toBe("Next: any orders go out now, until 15:57 ET (21:57 your time)");
    expect(next(detail({ ...DUE, fill_session: "2026-12-24" }), ny("2026-12-24", "12:52"))).toBe("Next: any orders go out now, until 12:57 ET");
  });
});

describe("W9-8: times follow the day's real close", () => {
  it("the weekly decision's sheet: the next session's own order time", () => {
    // W10-4: no day is named, so the sentence never gives another time than the "Next" row under it
    expect(decisionText("trend_momentum", "weekly")).toBe("Trend momentum decides after a close, once a week, and its orders go out 10 minutes before the next close: 15:50 ET, or 12:50 ET on a short day.");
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

// QA's review of #2102: a hold stays open after the orders of 23 Dec; checking the prices brings no decision then.
describe("a hold with no decision waiting", () => {
  const DONE = { state: "met", decided: "2026-12-22", fill_session: "2026-12-23", sent_on: "2026-12-23" };
  const held = (session: string) => ({ data_late: [{ ...HELD[0], session }] });
  const asleep = { engine: { live: false, asleep: true } };
  it.each([["2026-12-23", "15:58"], ["2026-12-23", "17:10"], ["2026-12-24", "12:00"], ["2026-12-24", "14:00"], ["2026-12-25", "11:00"], ["2026-12-28", "10:00"]])("%s %s: the next decision's date, and apart from it that the prices wait", (day, hm) => {
    const d = detail(DONE, day === "2026-12-25" ? { next_open: "2026-12-28T14:30:00Z" } : {}, held("2026-12-23")), want = "Next: decision on Tue 29 Dec after the close; the prices for Wed 23 Dec wait for your check";
    expect(next(d, ny(day, hm))).toBe(want);
    expect(next(d, ny(day, hm), asleep)).toBe(want);
    expect(noDecisionFacts(multiDayFrom(d as never), null, undefined, ny(day, hm))[0].text).toBe("The prices for Wed 23 Dec are in and wait for your check; the next decision is on Tue 29 Dec");
    const s = line(d, ny(day, hm));
    expect([s.kind, s.waits]).toEqual(["heads_up", "the daily prices wait for your check"]);
  });
  it("late prices the same way", () => {
    expect(next(detail(DONE, {}, { data_late: [{ session: "2026-12-23", rules: [] }] }), ny("2026-12-24", "12:00"))).toBe("Next: decision on Tue 29 Dec after the close; the prices for Wed 23 Dec haven't arrived");
  });
  it("the decision day itself: ahead until its close, waiting after it", () => {
    const d = detail(DONE, {}, held("2026-12-28"));
    expect(next(d, ny("2026-12-29", "12:00"))).toBe("Next: decision today after the close; the prices for Mon 28 Dec wait for your check");
    expect(next(detail(DONE, {}, held("2026-12-29")), ny("2026-12-29", "20:00"))).toBe("Next: decision once the prices for Tue 29 Dec are checked");
    expect(next(detail(DONE, {}, held("2026-12-29")), ny("2026-12-30", "10:00"))).toBe("Next: decision once the prices for Tue 29 Dec are checked");
  });
  it("the monthly rule: its own day", () => {
    const d = detail(DONE, {}, held("2026-12-23")) as { multi_day: { rules: Record<string, unknown> } };
    d.multi_day.rules = { mom_12_1_band: { last_decision: "2026-11-30", standing: { state: "met", fill_session: "2026-12-01" } } };
    expect(next(d, ny("2026-12-24", "12:00"))).toBe("Next: decision on Thu 31 Dec after the close; the prices for Wed 23 Dec wait for your check");
  });
});
describe("a decision missed because of the hold (standing still 16 Dec)", () => {
  it.each([["2026-12-23", "10:00", {}], ["2026-12-24", "13:10", { next_open: "2026-12-28T14:30:00Z" }], ["2026-12-25", "11:00", { next_open: "2026-12-28T14:30:00Z" }]])("%s %s: it waits; no card names Tue 29 Dec", (day, hm, over) => {
    const d = detail(MET, over, { data_late: HELD }), now = ny(day, hm);
    expect(next(d, now)).toBe("Next: decision once the prices for Tue 22 Dec are checked");
    expect(nextDecisionShort(d, now, "Europe/Berlin")).toBe("Waiting");
    expect(line(d, now).waits).toBe("the next decision waits for your check of the daily prices");
    // missed for another reason: when it comes is not known, and no later day is named
    expect(nextDecisionShort(detail(MET, over), now, "Europe/Berlin")).toBeNull();
    expect(nextDecision(detail(MET, over), now)).toBeNull();
  });
  it("on the evening of the decision day: what it waits for, never a time that is past (W11-6)", () => {
    expect(nextDecisionShort(detail(MET), ny("2026-12-22", "15:59"), "Europe/Berlin")).toBe("Today after 22:00");
    for (const hm of ["16:00", "18:00", "23:59"]) {
      expect(nextDecisionShort(detail(MET), ny("2026-12-22", hm), "Europe/Berlin")).toBe("Once prices are in");
      expect(nextDecision(detail(MET), ny("2026-12-22", hm))).toBeNull();
    }
  });
});
