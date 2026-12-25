// Audit 8, round 12: a Custom run has its own days, and may sell at a price. The engine says so in the heartbeat's rule block
// (`rhythm`, `next_fill`, `price_exits`); without them every word is as before.
import { describe, expect, it } from "vitest";
import { parseBook } from "./lib/book";
import { reasonText } from "./lib/multiday";
import { homeNext, nextAction, shortNext, type NextInput } from "./lib/nextaction";
import { decisionHead, decisionText, nextDecision } from "./lib/nextdecision";
import { bookCaps, bookCheckWords, limitsLine, stopWords } from "./lib/portfolioview";
import { levelCardLines, levelOptionLines, nextOrders, ownLimits } from "./lib/rule";
import { UNKNOWN_STOPS, stopFacts } from "./lib/stopfacts";
import { stopSection } from "./lib/stopwords";
import { steps } from "./lib/helpwords";
import { WATCHDOG_TEXT } from "./lib/safetyview";
import { RAW_BOOK } from "./pages/testkit-book";

const CAL = ["2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05"];
const NOON = Date.parse("2026-12-23T17:00:00Z"), EVENING = Date.parse("2026-12-23T22:00:00Z");
const MET = { state: "met", fill_session: "2026-12-09" };
const md = (rule: Record<string, unknown>, name = "own_rule") => ({ book: "open", rules: { [name]: { exit: "target_list", standing: MET, ...rule } } });
const next = (rule: Record<string, unknown>, now = NOON, name = "own_rule", over: Partial<NextInput> = {}) =>
  nextAction({ run: { kind: "paper", status: "running" }, detail: { state: "trading", multi_day: md(rule, name) }, engine: { live: true, asleep: false }, calendar: CAL, held: 7, now, tz: "America/New_York", ...over });

describe("the next orders", () => {
  it.each([["weekly", "weekly orders on"], ["two_weeks", "orders every two weeks, on"], ["monthly", "monthly orders on"], ["quarterly", "quarterly orders on"]])("%s: the engine's day, in the rhythm's words", (rhythm, words) => {
    expect(next({ rhythm, next_fill: "2027-01-04" })).toBe(`Next: ${words} Mon 4 Jan 2027 at 15:50 ET`);
  });
  it("a trend momentum run with its own schedule and day does not get the standard Wednesday", () => {
    expect(next({}, NOON, "trend_momentum")).toMatch(/^Next: this week's|^Next: weekly orders/);
    expect(next({ rhythm: "monthly", next_fill: "2027-01-05" }, NOON, "trend_momentum")).toBe("Next: monthly orders on Tue 5 Jan 2027 at 15:50 ET");
  });
  it("a rule that has decided nothing yet has its first day too", () => {
    expect(next({ standing: undefined, rhythm: "monthly", next_fill: "2027-01-04" })).toBe("Next: monthly orders on Mon 4 Jan 2027 at 15:50 ET");
  });
  it("missed today, in the rhythm's words; an old report's day is past, and is not called today or next", () => {
    expect(next({ rhythm: "monthly", next_fill: "2026-12-23" }, EVENING)).toBe("Next: this month's orders were due today at 15:50 ET; the engine has not reported them yet");
    expect(next({ rhythm: "two_weeks", next_fill: "2026-12-23" }, EVENING)).toContain("these two weeks' orders were due today");
    const old = next({ rhythm: "monthly", next_fill: "2026-12-21" })!;
    expect(old).toBe("Next: orders were due on Mon 21 Dec at 15:50 ET; the engine has not reported them yet");
    expect(shortNext(old)).toContain("orders of Mon 21 Dec not reported yet");
  });
  it("Home's short line stays short", () => {
    const x = homeNext({ run: { kind: "paper", status: "running" }, detail: { state: "trading", multi_day: md({ rhythm: "two_weeks", next_fill: "2027-01-04" }) }, engine: { live: true, asleep: false }, calendar: CAL, held: 7, now: NOON, tz: "America/New_York" });
    expect(x?.short).toMatch(/orders Mon 4 Jan/); expect(x?.short).not.toContain("every two weeks");
  });
});

describe("the decision day", () => {
  it("is the session before the engine's day, over a holiday", () => {
    expect(nextDecision({ multi_day: md({ next_fill: "2026-12-28" }) }, NOON)).toMatch(/^Thu/);
    expect(nextOrders(NOON, CAL, md({ next_fill: "2027-01-04" }), false)).toEqual({ decide: "2026-12-31", send: "2027-01-04" });
  });
  it("what is decided and not sent yet comes first; a past day is no next one; silence is not a Wednesday", () => {
    expect(nextOrders(NOON, CAL, md({ next_fill: "2027-01-04", standing: { state: "due", fill_session: "2026-12-24" } }), false)?.send).toBe("2026-12-24");
    expect(nextOrders(NOON, CAL, md({ next_fill: "2026-12-21" }), false)).toBeNull();
    expect(nextOrders(NOON, CAL, md({}), false)).toBeNull();
    expect(nextOrders(NOON, CAL, md({}), true)?.send).toBe("2026-12-23");
  });
  it("head and sentence follow the rhythm", () => {
    expect([decisionHead("monthly"), decisionHead("two_weeks"), decisionHead(null)]).toEqual(["Monthly decision", "Decision every two weeks", "Decision"]);
    expect(decisionText("own_rule", "quarterly")).toMatch(/^Your own rule decides after a close, once a quarter/);
  });
});

describe("a rule that sells at a price", () => {
  const book = parseBook(RAW_BOOK, 1)!, kinds = Object.fromEntries(book.positions.map((p) => [p.rule, "target_list"]));
  const rules = Object.fromEntries(book.positions.map((p) => [p.rule, { exit: "target_list", rhythm: "monthly", price_exits: true }]));
  const bare = { ...book, positions: book.positions.map((p) => ({ ...p, stop: null })) };
  const all = (o: unknown) => JSON.stringify(o);
  it("is not said to sell only by its list, and no stop order is at the broker", () => {
    const on = stopFacts(bare, kinds, Object.keys(rules), null, { rules }), off = stopFacts(bare, kinds, Object.keys(rules));
    expect([on.prices, off.prices]).toEqual([true, undefined]);
    expect(all(stopSection(on))).toMatch(/after each close/); expect(all(stopSection(on))).not.toContain("not at a price");
    expect(all(stopSection(off))).toContain("not at a price"); expect(all(stopSection(off))).not.toContain("after each close");
    expect(all(stopSection(on))).toMatch(/broker/);
  });
  it("on Portfolio", () => {
    expect(bookCheckWords(bare, kinds, true).stops.text).toContain("its own prices after each close");
    expect(bookCheckWords(bare, kinds).stops.text).toContain("sells by its list at a close");
    expect(stopWords(bare.positions[0], null, kinds, true).text).toContain("its own prices after each close");
  });
  it("the engine's codes have words", () => {
    for (const c of ["stop_loss", "stop_swings", "break_even", "trailing_stop", "take_profit", "max_hold", "weak_market", "half_stop", "half_profit", "third_profit"])
      expect(reasonText(c)).not.toContain("_");
    expect(reasonText("half_profit")).toBe("take profit: half sold");
  });
});

it("a Custom run's own limits stand at every level; one that is off is said", () => {
  const own = ownLimits({ max_name_pct: 15, run_end_pct: null });
  expect(levelOptionLines("aggressive", null, own)[1]).toBe("No stock above 15%. No fall from its peak ends this rule: that limit is off.");
  expect(levelCardLines("aggressive", null, null, own).caps).toBe("No stock above 15% · no sector above 40%");
});

describe("the run's own limits and words", () => {
  const book = parseBook(RAW_BOOK, 1)!;
  const own = (settings: Record<string, unknown>, kind = "custom") => ({ kind, current: { settings } }) as never;
  it("Portfolio's line names the run's own caps, says which is off, and names none while they are not known", () => {
    expect(limitsLine(book, bookCaps("balanced"))!.text).toMatch(/of 40% allowed.* · .*of 15% allowed/);
    expect(limitsLine(book, bookCaps("balanced", own({ level: "balanced" }, "flexible")))!.text).toMatch(/of 15% allowed/);
    expect(limitsLine(book, bookCaps("balanced", own({ max_name_pct: 25 })))!.text).toMatch(/of 40% allowed.* · .*of 25% allowed/);
    const off = limitsLine(book, bookCaps("balanced", own({ max_name_pct: false, max_sector_pct: false })))!;
    expect(off.text).toMatch(/^Largest sector: .+%, its limit is off · Largest stock: .+%, its limit is off$/);
    expect(off.near).toBe(false);
    expect(limitsLine(book, null)!.text).toMatch(/^Largest sector: [^·]+% · Largest stock: \w+ [\d.]+%$/);
    expect(limitsLine(book, null)!.text).not.toMatch(/allowed|limit/);
  });
  it("shared texts never say that the standard rule is the one that runs", () => {
    const help = JSON.stringify(steps(UNKNOWN_STOPS));
    expect(help).toContain("The standard rule is Trend momentum");
    expect(help).not.toMatch(/rule running on paper is|fixed day of the week/);
    expect(WATCHDOG_TEXT).not.toContain("Trend momentum");
  });
});
