// @vitest-environment jsdom
// Audit 8, round 1 (23 Dec 2026): words and numbers that were not true. W8-5 the runs sheet's "today"; W8-9 offline is
// not "the engine is off"; W8-11 a day already past is not expected; W8-13, W8-14, W8-15, W8-19.
import { afterEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, settle, unmount } from "./a11y/dom";
import css from "./app.css?raw";
import { parseBook } from "./lib/book";
import { haltText, riskStatus } from "./lib/derive";
import { exitText } from "./lib/explain";
import { atClock } from "./lib/fmt";
import { nextAction } from "./lib/nextaction";
import { ruleRow, verdictView } from "./lib/rulesview";
import { type StoredRule, verdict } from "./lib/rules";
import { runDay } from "./lib/runday";
import { type CheckRow, checkTally, pauseCaption } from "./lib/safetycards";
import { asOfLine } from "./lib/snapshot";
import { emptyOverview, paperRun } from "./pages/testkit";
import { RAW_BOOK } from "./pages/testkit-book";
import { profileErrorWords } from "./profiles/errors";
import { RunSwitch } from "./profiles/RunSwitch";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
afterEach(async () => { await unmount(); });

const run = paperRun({ id: 1, label: "Main run" });
const book = parseBook({ ...RAW_BOOK, session: "2026-12-21" }, 1)!;
const series = [{ session: "2026-12-18", closeEquity: (book.equityReported ?? book.equity)! - 40, marked: true }];
const TUE = new Date("2026-12-22T17:40:00Z"); // Tuesday 12:40 in New York

describe("W8-5: the runs sheet", () => {
  // kb_overview's today.pnl is the retired day rule's trades: 0 every day
  const o = { ...emptyOverview(run), today: { pnl: 0 } as never, ledger: null };
  it("the main run's change is the pot's, with the day it is of", () => {
    expect(runDay(run, o, book, series, null, TUE)).toEqual({ usd: 40, label: "on Mon 21 Dec" });
  });
  it("nothing while the book or the overview has not been read", () => {
    expect(runDay(run, undefined, book, series, null, TUE)).toBeNull();
    expect(runDay(run, o, undefined, series, null, TUE)).toBeNull();
  });
  it("a side run's last evening carries its date, never 'today'", async () => {
    const side = { id: "s1", status: "active", profile: { kind: "guided", name: "Guided" }, level: "balanced", amount_usd: 10_000, equity: 10_020, nets_off: [], market_filter_off: false,
      last_session: "2026-12-21", day_change_pct: 0.2, total_change_pct: 0.2, started_on: "2026-12-14" };
    await mount(<RunSwitch run={run} runs={[run]} overview={o} />, { seeds: [{ key: ["book", 1], data: book }, { key: ["equity_series", 1], data: series }, { key: ["runProfile", 1], data: null },
      { key: ["sideRuns"], data: [side] }, { key: ["profileCaps"], data: { side_runs: true } }] });
    await doing(() => { q<HTMLButtonElement>("button.kb-runsw")!.click(); });
    for (let i = 0; i < 100 && all("[data-testid='run-row']").length < 2; i++) await settle(20); // the sheet is a chunk of its own
    const t = q('[role="dialog"]')!.textContent!;
    expect(t).not.toContain("$0.00 today");
    expect(all("[data-testid='run-row']")[0].textContent).toContain("+$40.00 on Mon 21 Dec");
    expect(all("[data-testid='run-row']")[1].textContent).toContain("+0.2% on Mon 21 Dec");
  });
});

describe("W8-9: this device's connection is lost", () => {
  const detail = { multi_day: { rules: { trend_momentum: {} } } }, r = { kind: "paper", status: "running" };
  it("no word about the engine; the engine really off is still said", () => {
    expect(nextAction({ run: r, detail, engine: { live: false, asleep: false, lost: true } })).toBeNull();
    expect(nextAction({ run: r, detail, engine: { live: false, asleep: false } })).toBe("Next: nothing new until the engine runs again");
  });
  it("W8-19: the caption promises no 10 seconds", () => {
    expect(pauseCaption(false, true, { offline: true, dbDown: false })).toBe("The connection is lost: a command cannot be sent from here until it is back.");
    expect(pauseCaption(true, true)).toContain("within about 10 seconds");
  });
});

describe("W8-11: a rule waiting longer than expected", () => {
  const rule = { id: "a", name: "12-month trend", state: "queued", frozenAt: "2026-12-11T12:00:00Z", fields: {}, result: null, experiment: null } as unknown as StoredRule;
  const late = Date.parse("2026-12-22T17:00:00Z"), early = Date.parse("2026-12-14T17:00:00Z");
  it("the day while it is ahead, then 'later than expected', in the list and on its page", () => {
    expect(ruleRow(rule, early).sub).toBe("Waiting for its test, by Mon 14 Dec");
    expect(ruleRow(rule, late).sub).toBe("Waiting for its test, later than expected");
    expect(verdictView(rule, early).line).toBe("Expected by Mon 14 Dec.");
    expect(verdictView(rule, late).line).toBe("Later than expected: the test has not run yet.");
    expect(verdict(rule, late).head).toBe("Waiting for its test, later than expected.");
  });
});

describe("the notes", () => {
  it("W8-13: when no order may leave, the red bar says that, not only 'halted buying'", () => {
    const beat = (d: object) => ({ ...emptyOverview(run), heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { halted: true, ...d } }] }) as never;
    expect(riskStatus(run, beat({ trading_state: "halted" }), 0, 0).red).toEqual(["kaibo can send no order now, not even a sale"]);
    expect(riskStatus(run, beat({ trading_state: "reducing_only" }), 0, 0).red).toEqual(["kaibo halted buying for today"]);
  });
  it("W8-14: one clock, 24 hours, whatever the device's language", () => {
    const at = new Date(2026, 11, 22, 18, 40).getTime();
    vi.useFakeTimers({ now: at + 60_000, toFake: ["Date"] });
    try {
      expect(atClock(at)).toBe("18:40"); expect(asOfLine(at, true)).toBe("as of 18:40 · updating");
      vi.setSystemTime(at + 3 * 86_400_000); // R61-PHONE-2: figures of another day name it
      expect(atClock(at)).toBe("Tue 22 Dec, 18:40");
    } finally { vi.useRealTimers(); }
  });
  it("W8-15: every row is counted", () => {
    const row = (tone: string, word: string) => ({ state: { tone, word } }) as CheckRow;
    expect(checkTally([row("green", "Working"), row("grey", "Clean"), row("grey", "Matched"), row("grey", "Not running"), row("grey", "Not in use"), row("grey", "Not known now")]).text)
      .toBe("1 working · 2 fine at the last check · 1 not in use · 1 not running · 1 not known now");
  });
  it("W8-16: the chart's note is a full target", () => { expect(css).toMatch(/\.chart-notes > summary \{[^}]*min-height: var\(--tap\)/); });
  it("the daily stop halts buying and sells none of this book (engine/core.py _risk_halts, INTRADAY_ONLY)", () => {
    expect(haltText({ kind: "daily_stop", reason: "x" } as never)).toBe("Daily stop: buying halted for today; the stop itself sells nothing");
    expect(exitText("daily_stop")).toBe("daily loss stop: the day trades sold");
  });
  it("a run without the market filter waits, the main run as well as a side run", () => {
    expect(profileErrorWords({ code: "55000", hint: "market_filter" })).toBe("a run without the market filter waits until that idea has been tested. Switch the filter on to start now");
  });
});

it("the final test of 24 Dec: the list of what a run does says the market filter is off while it is", async () => {
  const { NetRows } = await import("./profiles/NetRows");
  await mount(<NetRows level="balanced" kind="flexible" yours={["market_filter"]} off={["market_filter"]} />);
  const row = all(".pf-row").find((r) => r.textContent!.startsWith("Market filter"))!.textContent;
  expect(row).toBe("Market filteroffOff: kaibo keeps buying while SPY is below its 200-day average.yours to set");
});
