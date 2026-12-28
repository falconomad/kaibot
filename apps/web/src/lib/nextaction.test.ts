// #604 "Next action" (ui_after_engine_v3 N5) and #645's late daily prices (lib/nextaction.ts).
import { describe, expect, it } from "vitest";
import { dataLate, dayText, etInstant, localSuffix, nextAction, nextDecisionFill, sessionsFrom, type NextInput, homeNext, shortNext } from "./nextaction";
import { lateText } from "./nextdecision";
import { BLOCK_CODES } from "./entryblock";

const at = (iso: string) => Date.parse(iso);
const MORNING = at("2026-11-25T14:00:00Z");  // Wed 25 Nov, 09:00 New York (before the open)
const NOON = at("2026-11-25T17:40:00Z");     // 12:40 New York
const EVENING = at("2026-11-25T22:00:00Z");  // 17:00 New York, after the close
// kb_market_notices' sessions on 25 Nov 2026: Thanksgiving (Thu 26) is closed
const CAL = ["2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"];
const LIVE = { live: true, asleep: false };
const run = { kind: "paper", status: "running" };

const detail = (rule: Record<string, unknown>, extra: Record<string, unknown> = {}, md: Record<string, unknown> = {}) =>
  ({ state: "trading", ...extra, multi_day: { book: "open", rules: { trend_momentum: { last_decision: "2026-11-24", exit: "broker_stop", ...rule } }, ...md } });
const next = (d: unknown, over: Partial<NextInput> = {}) => nextAction({ run, detail: d, engine: LIVE, calendar: CAL, held: 7, now: NOON, tz: "America/New_York", ...over });

describe("the calendar", () => {
  it("the notices' sessions first, then weekdays after them; without them weekdays from the next open", () => {
    expect(sessionsFrom("2026-11-25", CAL).slice(0, 8)).toEqual([...CAL, "2026-12-04", "2026-12-07"]);
    expect(sessionsFrom("2026-11-26", null, "2026-11-27T09:30:00-05:00").slice(0, 2)).toEqual(["2026-11-27", "2026-11-30"]);
    expect(sessionsFrom("2026-11-28", null).slice(0, 2)).toEqual(["2026-11-30", "2026-12-01"]); // a Saturday: weekdays
  });
  it("trend_momentum's next decision fills on the first session of the next week on Wednesday or later", () => {
    const s = sessionsFrom("2026-11-25", CAL);
    expect(nextDecisionFill("trend_momentum", "2026-11-25", s)).toBe("2026-12-02");
    expect(nextDecisionFill("trend_momentum~a", "2026-11-25", s)).toBe("2026-12-02");
    expect(nextDecisionFill("mom_12_1_band", "2026-11-25", s)).toBe("2026-12-01");
    expect(nextDecisionFill("dip_reversal", "2026-11-25", s)).toBeNull();
  });
  it("days read 'Wed 25 Nov'", () => { expect(dayText("2026-11-25")).toBe("Wed 25 Nov"); });
  it("without the notices' calendar, NYSE days (lib/nyse.ts): Thanksgiving and Christmas are skipped (audit)", () => {
    expect(sessionsFrom("2026-11-25", null).slice(0, 3)).toEqual(["2026-11-25", "2026-11-27", "2026-11-30"]);
    expect(sessionsFrom("2026-12-23", null).slice(0, 3)).toEqual(["2026-12-23", "2026-12-24", "2026-12-28"]);
  });
});

describe("early closes (audit): orders at the close minus 10 minutes", () => {
  const due = (fill: string) => detail({ standing: { state: "due", fill_session: fill } });
  const FRI = (hhmmZ: string) => at(`2026-11-27T${hhmmZ}:00Z`);
  it("Thanksgiving, 26 Nov, is closed: a due decision goes out on Fri 27 Nov at 12:50 ET", () => {
    expect(next(due("2026-11-27"), { calendar: null, now: at("2026-11-26T16:00:00Z") })).toBe("Next: any orders go out on Fri 27 Nov at 12:50 ET");
  });
  it("on Fri 27 Nov the window is 12:50-12:57 ET; after 12:57 it is the next session's 15:50", () => {
    expect(next(due("2026-11-27"), { calendar: null, now: FRI("17:00") })).toBe("Next: any orders go out today at 12:50 ET");   // 12:00 ET
    expect(next(due("2026-11-27"), { calendar: null, now: FRI("17:56") })).toBe("Next: any orders go out now, until 12:57 ET");   // 12:56 ET
    expect(next(due("2026-11-27"), { calendar: null, now: FRI("17:58") })).toBe("Next: any orders go out late, on Mon 30 Nov at 15:50 ET");
  });
  it("the market closes at 13:00 on 27 Nov: from then the stops line, as after any close", () => {
    const met = detail({ standing: { state: "met", fill_session: "2026-11-25" } });
    expect(next(met, { calendar: null, now: FRI("17:30") })).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET"); // 12:30, open
    expect(next(met, { calendar: null, now: FRI("18:05") })).toBe("Next: stops checked at the open, Mon 30 Nov 09:30 ET"); // 13:05, closed
  });
  it("Christmas Eve sends at 12:50 ET; Christmas Day is closed, so the next window after it is Mon 28 Dec", () => {
    expect(next(due("2026-12-24"), { calendar: null, now: at("2026-12-24T15:00:00Z") })).toBe("Next: any orders go out today at 12:50 ET");
    expect(next(due("2026-12-24"), { calendar: null, now: at("2026-12-24T19:00:00Z") })).toBe("Next: any orders go out late, on Mon 28 Dec at 15:50 ET");
    expect(next(due("2026-12-28"), { calendar: null, now: at("2026-12-25T16:00:00Z") })).toBe("Next: any orders go out on Mon 28 Dec at 15:50 ET");
  });
});

describe("the next action, from the standing targets (multi_day.rules.<rule>.standing)", () => {
  it("a decision due: its orders go out on the fill session at 15:50 ET", () => {
    const due = { standing: { state: "due", decided: "2026-11-24", fill_session: "2026-11-25" } };
    expect(next(detail(due))).toBe("Next: any orders go out today at 15:50 ET");
    expect(next(detail(due), { now: MORNING })).toBe("Next: any orders go out today at 15:50 ET");
    expect(next(detail({ standing: { state: "due", fill_session: "2026-11-27" } }))).toBe("Next: any orders go out on Fri 27 Nov at 12:50 ET");
  });
  it("a due decision whose window has passed goes out late, at the next session's window", () => {
    const due = { standing: { state: "due", fill_session: "2026-11-25" } };
    expect(next(detail(due), { now: EVENING })).toBe("Next: any orders go out late, on Fri 27 Nov at 12:50 ET");
  });
  it("buys still short after the send: carried at the next window, or on hold while the market filter is off", () => {
    const sent = { standing: { state: "sent", fill_session: "2026-11-24", sent_on: "2026-11-24", short: ["XOM", "TMO"] } };
    expect(next(detail(sent))).toBe("Next: 2 short buys sent again today at 15:50 ET");
    expect(next(detail(sent), { now: EVENING })).toBe("Next: 2 short buys sent again on Fri 27 Nov at 12:50 ET");
    const carry = (risk_off: boolean, session = "2026-11-25") =>
      ({ type: "multi_day_carry", ts: `${session}T20:51:00Z`, payload: { strategy: "trend_momentum", session, of: "2026-11-24", carried: [], skipped: {}, risk_off } });
    expect(next(detail(sent), { events: [carry(true)] })).toBe("Next: carried buys on hold, the market was weak at the last check");
    expect(next(detail(sent), { events: [carry(true, "2026-11-24")] })).toBe("Next: 2 short buys sent again today at 15:50 ET"); // the fill day itself
    expect(next(detail(sent), { events: [carry(true), { ...carry(false), ts: "2026-11-25T20:55:00Z" }] })).toBe("Next: 2 short buys sent again today at 15:50 ET");
    expect(next(detail({ ...sent, note: "carried buys skipped: market filter off" }))).toBe("Next: carried buys on hold, the market was weak at the last check");
  });
  it("a short buy that the engine left out at today's send is not said to be sent again today (round 36)", () => {
    const sent = { standing: { state: "sent", fill_session: "2026-11-24", sent_on: "2026-11-24", short: ["TMO", "XOM"] } }, SENT = at("2026-11-25T20:53:00Z");
    const carry = (skipped: object) => ({ type: "multi_day_carry", ts: "2026-11-25T20:50:07Z", payload: { strategy: "trend_momentum", session: "2026-11-25", of: "2026-11-24", carried: [], skipped, risk_off: false } });
    expect(next(detail(sent), { now: SENT, events: [carry({})] })).toBe("Next: 2 short buys sent again now, until 15:57 ET");
    expect(next(detail(sent), { now: SENT, events: [carry({ XOM: "not buyable: trend" })] })).toBe("Next: 1 short buy sent again now, until 15:57 ET");
    expect(next(detail(sent), { now: SENT, events: [carry({ XOM: "not buyable: trend", TMO: "not buyable: gap" })] })).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET");
    expect(next(detail(sent), { now: EVENING, events: [carry({ XOM: "not buyable: trend" })] })).toBe("Next: 2 short buys sent again on Fri 27 Nov at 12:50 ET"); // tried again then
  });
  it("nothing owed: the stops at the open while the market is closed, the next decision while it is open", () => {
    const met = { standing: { state: "met", fill_session: "2026-11-25", sent_on: "2026-11-25", short: [] } };
    expect(next(detail(met))).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET");
    expect(next(detail(met), { now: EVENING })).toBe("Next: stops checked at the open, Fri 27 Nov 09:30 ET");
    expect(next(detail(met), { now: MORNING })).toBe("Next: stops checked at the open, Wed 25 Nov 09:30 ET");
    expect(next(detail(met), { now: EVENING, held: 0 })).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET");
  });
  it("a rule without broker stops by design (trend_momentum sells by its list): never 'stops checked'", () => {
    const met = { exit: "target_list", standing: { state: "met", fill_session: "2026-11-25", sent_on: "2026-11-25", short: [] } };
    expect(next(detail(met), { now: EVENING })).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET");
    const noExit = { trend_momentum: { last_decision: "2026-11-24", standing: met.standing } };
    expect(next({ state: "market_closed", multi_day: { rules: noExit } }, { now: EVENING })).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET");
    expect(next({ state: "market_closed", multi_day: { rules: { trend_momentum: {} } } }, { now: EVENING })).toBeNull();
  });
  it("waiting for the evening's prices, or a session without its decision yet", () => {
    expect(next(detail({ waiting: "daily store not refreshed yet", standing: { state: "met", fill_session: "2026-11-25" } }), { now: EVENING }))
      .toBe("Next: decision once the daily prices are in");
    expect(next(detail({ standing: { state: "undecided" } }))).toBe("Next: decision once the daily prices are in");
  });
});

describe("what comes first, and when there is nothing to say", () => {
  const due = { standing: { state: "due", fill_session: "2026-11-25" } };
  // third audit, W-3: the line printed the engine's code ("buys on hold, data_check"). It says the block in plain words.
  const block = (code: string | null, why: string | null = null, state = "reducing_only") => ({ trading_state: state, entry_block: code, entry_block_why: why });
  it("the engine's own entry block (#446), in plain words, never its code or its text", () => {
    expect(next(detail(due, block("data_check", "data check benchmark_bar_missing SPY: no daily bar for 2026-11-24"))))
      .toBe("Next: any orders go out today at 15:50 ET; buys on hold, daily prices failed a check");
    expect(next(detail(due, block("lease_unverified", "lease unverified")))).toBe("Next: any orders go out today at 15:50 ET; buys on hold, engine lease not verified");
    expect(next(detail(due, block("positions_unread", "positions unread: TimeoutError")))).toBe("Next: any orders go out today at 15:50 ET; buys on hold, can't read the broker's positions");
    expect(next(detail(due, block("config_refused", "config refused: bad")))).toBe("Next: any orders go out today at 15:50 ET; buys on hold, strategy settings refused");
    expect(next(detail(due, { trading_state: "active", entry_block: null, entry_block_why: null }))).toBe("Next: any orders go out today at 15:50 ET");
    expect(next(detail(due))).toBe("Next: any orders go out today at 15:50 ET"); // a heartbeat without the fields: what the others say
  });
  it("a block this page has no words for, or 'reducing only' with no reason: said as unknown, the engine's text not shown", () => {
    const unknown = "Next: any orders go out today at 15:50 ET; buys on hold, reason not known here";
    expect(next(detail(due, block("solar_flare", "solar_flare: x_ray_class M5")))).toBe(unknown);
    expect(next(detail(due, { trading_state: "reducing_only" }))).toBe(unknown);
    // the shapes an earlier design allowed (a text, a list of {code, text}): read, never printed
    expect(next(detail(due, { entry_block: "lease unverified" }))).toBe(unknown);
    expect(next(detail(due, { entry_block: [{ code: "data_check", text: "data check daily_bar_stale XOM" }] })))
      .toBe("Next: any orders go out today at 15:50 ET; buys on hold, daily prices failed a check");
    expect(next(detail(due, { entry_block: [] }))).toBe("Next: any orders go out today at 15:50 ET");
  });
  it("every block code of the engine has words, and no line carries a code", () => {
    for (const code of BLOCK_CODES) {
      const line = next(detail(due, block(code, `${code}: engine text here`, code === "market_filter_off" ? "active" : "reducing_only")))!;
      expect(line, code).toMatch(/^Next: /);
      expect(line, code).not.toMatch(/_|engine text here/); // no code (every multi-word code has an underscore), no engine text
    }
  });
  it("the market filter holds the carried buys only: a new decision's orders are not 'on hold'", () => {
    const off = block("market_filter_off", "market filter off: trend_momentum (read at the close before 2026-11-24): carried buys on hold", "active");
    expect(next(detail(due, off))).toBe("Next: any orders go out today at 15:50 ET");
    expect(next(detail({ standing: { state: "sent", fill_session: "2026-11-24", short: [["APA", 10, 0]] } }, off))).toBe("Next: carried buys on hold, the market was weak at the last check");
  });
  it("a block while the next orders are days away is said as 'now'; with nothing else to say, on its own", () => {
    const met = { standing: { state: "met", decided: "2026-11-24", fill_session: "2026-11-25", sent_on: "2026-11-25" } };
    const check = block("data_check", "data check benchmark_bar_missing SPY: no bar");
    expect(next(detail({ ...met, exit: "target_list" }, check), { now: at("2026-11-27T16:00:00Z") }))
      .toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET; buys are on hold now, daily prices failed a check");
    expect(next(detail({ ...met, exit: "target_list" }), { now: at("2026-11-27T16:00:00Z") })).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET");
    expect(next(detail({ exit: "target_list" }, check))).toBe("Next: no new buys for now, daily prices failed a check");
    expect(next(detail({ exit: "target_list" }))).toBeNull();
  });
  it("a heartbeat from before the engine's night says nothing about a block now", () => {
    const check = block("data_check", "data check benchmark_bar_missing SPY: no bar");
    expect(next(detail(due, check), { engine: { live: false, asleep: true } })).toBe("Next: any orders go out today at 15:50 ET");
    expect(next(detail(due, block("lease_unverified", "lease unverified", "halted")), { engine: { live: false, asleep: true } })).toBe("Next: any orders go out today at 15:50 ET");
  });
  it("a halted engine sends nothing", () => {
    expect(next(detail(due, block("lease_unverified", "lease unverified", "halted")))).toBe("Next: no order goes out while the engine is halted");
    expect(next(detail(due, { trading_state: { state: "halted", why: "daily stop" } }))).toBe("Next: no order goes out while the engine is halted");
  });
  it("late daily prices are said after orders that are due (W9-1), and alone when none are", () => {
    expect(next(detail(due, {}, { data_late: [{ session: "2026-11-24", deadline: "2026-11-25T03:30:00-05:00", rules: ["trend_momentum"] }] })))
      .toBe("Next: any orders go out today at 15:50 ET; the decision after that waits for the prices for Tue 24 Nov");
  });
  it("an engine that should run and does not; a paused run", () => {
    expect(next(detail(due), { engine: { live: false, asleep: false } })).toBe("Next: nothing new until the engine runs again");
    expect(next(detail(due), { engine: { live: false, asleep: true } })).toBe("Next: any orders go out today at 15:50 ET");
    // W-2: no word about stop orders here (the momentum rules have none; lib/stopfacts.ts says what the holdings have)
    expect(next(detail(due), { run: { kind: "paper", status: "paused" } })).toBe("Next: no new buys while the run is paused; sales still go out");
  });
  it("nothing: a replay, an ended run, a damaged journal, no multi-day book, its end, every rule retired", () => {
    expect(next(detail(due), { run: { kind: "replay", status: "ended" } })).toBeNull();
    expect(next(detail(due), { run: { kind: "paper", status: "ended" } })).toBeNull();
    expect(next(detail(due), { engine: { live: false, asleep: false, journal: true } })).toBeNull();
    expect(next({ state: "trading" })).toBeNull();
    expect(next(detail(due, {}, { book: "ended" }))).toBeNull();
    expect(next(detail({ retired: true, ...due }))).toBeNull();
  });
  it("an older engine without standing targets: only the stops at the open, when closed", () => {
    expect(next(detail({}))).toBeNull();
    expect(next(detail({}), { now: EVENING })).toBe("Next: stops checked at the open, Fri 27 Nov 09:30 ET");
  });
  it("untrusted fields are read defensively", () => {
    expect(next(detail({ standing: { state: "due", fill_session: "<b>x</b>" } }), { now: EVENING })).toBe("Next: stops checked at the open, Fri 27 Nov 09:30 ET");
    expect(next(detail({ standing: "due" }))).toBeNull();
    expect(next({ multi_day: { rules: [1, 2] } })).toBeNull();
  });
});

describe("late daily prices (#645: heartbeat multi_day.data_late, event multi_day_data_late)", () => {
  const ev = (session: string, strategy = "trend_momentum") =>
    ({ type: "multi_day_data_late", ts: "2026-11-25T08:30:00Z", payload: { session, strategy, deadline: "2026-11-25T03:30:00-05:00", why: "store not refreshed" } });
  it("the heartbeat's list, newest session first", () => {
    expect(dataLate({ data_late: [{ session: "2026-11-23", rules: ["trend_momentum"] }, { session: "2026-11-24", rules: [] }] }))
      .toEqual([{ session: "2026-11-24", rules: [] }, { session: "2026-11-23", rules: ["trend_momentum"] }]);
    expect(dataLate({ data_late: [{ session: "yesterday" }, null] })).toEqual([]);
  });
  it("an event counts until the rule has decided on that session", () => {
    expect(dataLate({ rules: { trend_momentum: { last_decision: "2026-11-23" } } }, [ev("2026-11-24")])).toEqual([{ session: "2026-11-24", rules: ["trend_momentum"] }]);
    expect(dataLate({ rules: { trend_momentum: { last_decision: "2026-11-24" } } }, [ev("2026-11-24")])).toEqual([]);
    expect(dataLate(null, [{ ...ev("2026-11-24"), type: "multi_day_waiting" }])).toEqual([]);
  });
  it("prices held for a check are no late prices (audit 8, D8-2)", () => {
    const why = "the daily prices are held for a person's check: Alpaca changed 506 past values (data/daily/revisions.csv). Then run ./scripts/fetch_daily.sh --confirm-revisions";
    const l = dataLate({ data_late: [{ session: "2026-12-22", rules: ["trend_momentum"], held: true, why }] });
    expect(l).toEqual([{ session: "2026-12-22", rules: ["trend_momentum"], held: true, why }]);
    expect(dataLate(null, [{ ...ev("2026-12-22"), payload: { session: "2026-12-22", strategy: "trend_momentum", held: true, why } }])).toEqual(l);
    expect(dataLate({ data_late: [{ session: "2026-12-22", held: "yes", why }] })).toEqual([{ session: "2026-12-22", rules: [] }]);
    expect(lateText(l[0])).toBe("The prices for Tue 22 Dec are in; kaibo decides once you have checked them");
  });
  it("in plain words", () => {
    expect(lateText({ session: "2026-11-24", rules: [] })).toBe("The prices for Tue 24 Nov haven't arrived; kaibo is waiting");
  });
});

// Third audit, W-14 (#887): the line never names a past time, says the rule's rhythm, and shows the viewer's time.
describe("#887: the 'Next' line", () => {
  const met = { multi_day: { book: "open", rules: { trend_momentum: { retired: false, exit: "target_list", last_decision: "2026-11-24",
    standing: { state: "met", decided: "2026-11-24", fill_session: "2026-11-25", sent_on: "2026-11-25" } } } },
    trading_state: "active", entry_block: null, entry_block_why: null };
  const cal = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"];
  const at = (iso: string, tz?: string) => nextAction({ run, detail: met, engine: LIVE, calendar: cal, held: 6, now: Date.parse(iso), tz });
  it("a viewer in Berlin sees 21:50 beside 15:50 ET; in New York, ET only; in Tokyo the weekday too", () => {
    expect(at("2026-11-30T15:00:00Z", "Europe/Berlin")).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET (21:50 your time)");
    expect(at("2026-11-30T15:00:00Z", "America/New_York")).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET");
    expect(at("2026-11-30T15:00:00Z", "Asia/Tokyo")).toBe("Next: weekly orders on Wed 2 Dec at 15:50 ET (Thu 05:50 your time)");
  });
  it("in the weeks the clocks differ, the local time follows (15 Mar 2027: 15:50 EDT is 20:50 CET)", () => {
    expect(localSuffix("2027-03-17", 15 * 60 + 50, "Europe/Berlin")).toBe(" (20:50 your time)");
    expect(etInstant("2027-03-17", 15 * 60 + 50)).toBe(Date.parse("2027-03-17T19:50:00Z"));
    expect(etInstant("2026-12-02", 15 * 60 + 50)).toBe(Date.parse("2026-12-02T20:50:00Z"));
  });
  it("Wed 2 Dec before the window: today; after it, with last week's decision still standing, never a time already past", () => {
    expect(at("2026-12-02T15:00:00Z", "America/New_York")).toBe("Next: weekly orders today at 15:50 ET");
    const late = at("2026-12-02T20:58:00Z", "America/New_York"); // 15:58 ET
    expect(late).toBe("Next: this week's orders were due today at 15:50 ET; the engine has not reported them yet");
    expect(late).not.toMatch(/orders today at/);
  });
});

describe("Home's line (owner, 23 Dec 2026)", () => {
  it("nothing coming up, no block: the engine is off or halted", () => {
    const d = detail({ standing: { state: "due", fill_session: "2026-11-25" } }), base = { run, calendar: CAL, held: 7, now: NOON, tz: "Europe/Berlin" };
    expect(homeNext({ ...base, detail: d, engine: { live: false, asleep: false } })).toBeNull();
    expect(homeNext({ ...base, detail: { ...d, trading_state: "halted" }, engine: LIVE })).toBeNull();
    expect(homeNext({ ...base, detail: d, engine: LIVE })).toEqual({ text: "Next: any orders go out today at 15:50 ET (21:50 your time)", short: "Next: any orders go out today, 21:50" });
  });
  it.each([
    ["Next: weekly orders on Wed 2 Dec at 15:50 ET (21:50 your time)", "Next: weekly orders Wed 2 Dec, 21:50"],
    ["Next: weekly orders on Wed 2 Dec at 15:50 ET; buys are on hold now, daily prices failed a check", "Next: weekly orders Wed 2 Dec, 15:50 ET"],
    ["Next: any orders go out today at 15:50 ET (21:50 your time); buys on hold, daily prices failed a check", "Next: any orders today, 21:50; buys on hold"],
    ["Next: any orders go out now, until 15:57 ET (21:57 your time); buys on hold, daily prices failed a check; the decision after that waits for the prices for Tue 24 Nov", "Next: any orders now, until 21:57; buys on hold"],
    ["Next: any orders go out late, on Mon 28 Dec at 15:50 ET (21:50 your time); buys on hold, reason not known here", "Next: any orders late, Mon 28 Dec; buys on hold"],
    ["Next: any orders go out on Fri 27 Nov at 12:50 ET (Sat 04:50 your time)", "Next: any orders go out Fri 27 Nov, 12:50 ET"],
    ["Next: any orders go out late, on Mon 28 Dec at 15:50 ET (21:50 your time)", "Next: any orders go out late, Mon 28 Dec, 21:50"],
    ["Next: any orders go out now, until 15:57 ET (21:57 your time)", "Next: any orders go out now, until 21:57"],
    ["Next: decision once the daily prices are in", "Next: decision once prices are in"],
    ["Next: decision once the prices for Tue 22 Dec are checked", "Next: decision after your price check"],
    ["Next: decision once the prices for Tue 22 Dec arrive", "Next: decision once prices arrive"],
    ["Next: decision on Tue 29 Dec after the close; the prices for Wed 23 Dec wait for your check", "Next: decision Tue 29 Dec, after close"],
    ["Next: carried buys on hold, the market was weak at the last check", "Next: carried buys on hold, the market was weak"],
    ["Next: 2 short buys sent again today at 15:50 ET (21:50 your time)", "Next: 2 short buys again today, 21:50"],
    ["Next: stops checked at the open, Mon 30 Nov 09:30 ET", "Next: stops checked Mon 30 Nov 09:30 ET"],
    ["Next: this week's orders were due today at 15:50 ET; the engine has not reported them yet", "Next: today's orders not reported yet"],
    ["Next: no new buys while the run is paused; sales still go out", "Next: sales only, run paused"],
    ["Next: no new buys for now, strategy settings refused", "Next: no new buys for now"],
  ])("one phone line: %s", (whole, short) => expect(shortNext(whole)).toBe(short));
});
