import { describe, expect, it } from "vitest";
import type { Halt } from "./api";
import { ruleName } from "./explain";
import { experimentHaltText, experimentTag, retesting, verdictWords, experimentsFrom, findExperiment, haltRule, haltTone, multiDayFrom, parseRetired, retirementUndone } from "./experiment";
import { reviewLine, experimentView, noDecisionText } from "./experimentwords";

// The heartbeat detail as #205 (risk/profiles.experiments) and #207 (LiveDaily.status) send it.
const EXP_ROW = { strategy: "trend_momentum", evidence: "failed_gate_b", experiment: true, label: "Experiment: failed the ten-year test",
  real_money: false, decided: "2026-11-13", decision: "docs/decisions/15_engine_v3.md section 11", level: "balanced",
  max_exposure_pct: 60, retire_drawdown_pct: 21 };

describe("experimentsFrom / experimentView (#210)", () => {
  it("reads the heartbeat's label rows and says them plainly", () => {
    const [e] = experimentsFrom({ experiments: [EXP_ROW] });
    const v = experimentView(e);
    expect(v.text).toBe("Experiment · failed the ten-year test · paper only");
    expect(v.cap).toBe("up to 60% invested");
    expect(v.stop).toBe("retires if it falls 21% from its peak");
    expect(v.tip).toMatch(/did not pass the ten-year test of past prices/);
    expect(v.tip).toMatch(/never trades real money/);
  });
  it("other levels: 30% / 13% and 100% / 27%", () => {
    const [e] = experimentsFrom({ experiments: [{ ...EXP_ROW, level: "conservative", max_exposure_pct: 30, retire_drawdown_pct: 13 }] });
    expect(experimentView(e)).toMatchObject({ cap: "up to 30% invested", stop: "retires if it falls 13% from its peak" });
  });
  it("finds a neighbour setting by its rule", () => {
    const list = experimentsFrom({ experiments: [EXP_ROW] });
    expect(findExperiment("trend_momentum~a", list)?.strategy).toBe("trend_momentum");
    expect(findExperiment("dip_reversal", list)).toBeNull();
  });
  it("absent or malformed fields: nothing (old engines, flag off)", () => {
    expect(experimentsFrom(null)).toEqual([]);
    expect(experimentsFrom({ state: "trading" })).toEqual([]);
    expect(experimentsFrom({ experiments: "x" })).toEqual([]);
    expect(experimentsFrom({ experiments: [{ strategy: "trend_momentum" }, 3, null] })).toEqual([]);
    expect(multiDayFrom({ state: "trading" })).toBeNull();
  });
  it("a missing cap or trigger leaves that line out", () => {
    const [e] = experimentsFrom({ experiments: [{ ...EXP_ROW, max_exposure_pct: null, retire_drawdown_pct: undefined }] });
    expect(experimentView(e)).toMatchObject({ cap: null, stop: null });
  });
});

describe("the daily path's notes (#207 heartbeat multi_day)", () => {
  it("parses the block", () => {
    const md = multiDayFrom({ multi_day: { book: "open", rules: { trend_momentum: { last_decision: "2026-11-12",
      note: "no decision today: daily store not refreshed (see logs/fetch_daily.log) (store ends 2026-11-11)" } } } });
    expect(md?.bookEnded).toBe(false);
    expect(md?.rules[0]).toMatchObject({ rule: "trend_momentum", retired: false, lastDecision: "2026-11-12" });
    expect(noDecisionText(md!.rules[0].note!)).toBe("No decision today: the daily prices weren't refreshed after the last close, so the rule made no new choice.");
  });
  it("the other no-decision notes", () => {
    expect(noDecisionText("no decision yet: the first one is taken after a close")).toMatch(/first choice after a market close/);
    expect(noDecisionText("no decision today: none was taken after the last close (engine off then?)")).toMatch(/engine off then/);
    expect(noDecisionText("something new")).toBe("Something new");
  });
  it("reads a retirement note", () => {
    expect(parseRetired("trend_momentum retired: book fell 21.3% from its peak on 2026-11-20")).toEqual({ fellPct: 21.3, session: "2026-11-20" });
    expect(parseRetired("trend_momentum retired: book reached its drawdown end on None")).toEqual({ fellPct: null, session: null });
  });
});

const halt = (kind: string, reason: string, ts = "2026-11-20T15:00:00Z"): Halt => ({ kind, reason, ts, session: "2026-11-20" });
const RETIRED = halt("multi_day_retired", "rule=trend_momentum; trend_momentum retired: book fell 21.3% from its peak on 2026-11-20");
const BOOK = halt("book_drawdown", "multi-day book drawdown 21.3% reached its end of 21% (peak 10,412.00, now 8,194.24): no new multi-day trades in this run, the book is sold at market");
const BACK = halt("multi_day_reenabled", "rule=trend_momentum; re-enabled by the stakeholder (KAIBOT_REENABLE)", "2026-11-21T13:00:00Z");

describe("#207 halt rows", () => {
  it("tones: the experiment's end is not a breach", () => {
    expect(haltTone("multi_day_retired")).toBe("ended");
    expect(haltTone("book_drawdown")).toBe("ended");
    expect(haltTone("multi_day_reenabled")).toBe("info");
    expect(haltTone("drift")).toBe("breach");
    expect(haltTone("daily_stop")).toBe("breach");
    expect(haltTone("watchdog")).toBe("note");
  });
  it("plain text with reason and date", () => {
    expect(haltRule(RETIRED)).toBe("trend_momentum");
    expect(experimentHaltText(RETIRED, ruleName)).toBe(
      "Experiment ended: Trend momentum retired: its book fell 21.3% from its peak on Fri 20 Nov. It trades no more until you switch it back on.");
    expect(experimentHaltText(BOOK, ruleName)).toBe(
      "Experiment ended: the pot fell 21.3% from its peak (stop line 21%); its shares are sold");
    expect(experimentHaltText(BACK, ruleName)).toBe("Trend momentum switched back on by you");
    expect(experimentHaltText(halt("drift", "x"), ruleName)).toBeNull();
  });
  it("a later re-enabling undoes the retirement", () => {
    expect(retirementUndone(RETIRED, [RETIRED, BACK])).toBe(true);
    expect(retirementUndone(RETIRED, [RETIRED])).toBe(false);
    expect(retirementUndone(RETIRED, [RETIRED, { ...BACK, ts: "2026-11-19T00:00:00Z" }])).toBe(false);
  });
});

// Audit 4, W4-11 (#1225): no date of the web's own softens the engine's verdict; only the engine's `retest` does
describe("the ten-year verdict is the engine's", () => {
  it("dated before 27 Nov 2026 or undated, it is the engine's own label: no date in the web overrules it", () => {
    for (const decided of ["2026-11-13", undefined]) {
      const [e] = experimentsFrom({ experiments: [{ ...EXP_ROW, decided, label: "Experiment: failed the ten-year test" }] });
      expect(retesting(e)).toBe(false);
      expect(experimentTag(e)).toBe("Experiment: failed the ten-year test");
      expect(experimentView(e).text).toBe("Experiment · failed the ten-year test · paper only");
      expect(experimentView(e).tip).toMatch(/did not pass the ten-year test/);
      expect(verdictWords(e)).toBe("it failed the ten-year test");
    }
  });
  it("the engine saying the test is being run again (`retest: true`) is the only way to 'being re-run'", () => {
    const [e] = experimentsFrom({ experiments: [{ ...EXP_ROW, decided: "2026-12-02", retest: true }] });
    expect(retesting(e)).toBe(true);
    expect(experimentTag(e)).toBe("Experiment: ten-year test being re-run");
    expect(verdictWords(e)).toBe("its ten-year test is being re-run");
    expect(experimentView(e).tip).toMatch(/the engine says the test is being run again/);
    const [no] = experimentsFrom({ experiments: [{ ...EXP_ROW, retest: "yes" }] });
    expect(retesting(no)).toBe(false); // only an explicit true
  });
});

describe("reviewLine (#1289, audit 4 P-9)", () => {
  // a fixed clock: noon in Berlin on each day
  const at = (d: string) => new Date(`${d}T11:00:00Z`);
  it("shows nothing 8 days before, the due line from 7 days before to the day, then the pending line", () => {
    expect(reviewLine("2027-01-31", at("2027-01-23"))).toBeNull();
    expect(reviewLine("2027-01-31", at("2027-01-24"))).toBe("The experiment ends on Sun 31 Jan 2027. Your review is due.");
    expect(reviewLine("2027-01-31", at("2027-01-31"))).toBe("The experiment ends on Sun 31 Jan 2027. Your review is due.");
    expect(reviewLine("2027-01-31", at("2027-02-01"))).toBe("The experiment's end date has passed; your review is pending.");
  });
  it("counts the Berlin day: 23:30 UTC on 23 Jan is already 24 Jan in Berlin (UTC+1 in winter)", () => {
    expect(reviewLine("2027-01-31", new Date("2027-01-23T23:30:00Z"))).toContain("due");
    expect(reviewLine("2027-01-31", new Date("2027-01-23T22:59:00Z"))).toBeNull();
  });
  it("shows nothing without a date, with a bad one, or once a verdict is recorded", () => {
    expect(reviewLine(null, at("2027-01-30"))).toBeNull();
    expect(reviewLine("31 Jan", at("2027-01-30"))).toBeNull();
    expect(reviewLine("2027-01-31", at("2027-02-03"), true)).toBeNull();
  });
  it("reads ends_on from the heartbeat's experiment row; an older engine sends none", () => {
    expect(experimentsFrom({ experiments: [{ ...EXP_ROW, ends_on: "2027-01-31" }] })[0].endsOn).toBe("2027-01-31");
    expect(experimentsFrom({ experiments: [EXP_ROW] })[0].endsOn).toBeNull();
    expect(experimentsFrom({ experiments: [{ ...EXP_ROW, ends_on: "soon" }] })[0].endsOn).toBeNull();
  });
});
