// @vitest-environment jsdom
// Audit loop, round 4 (the phones': apps/mobile/src/__tests__/auditloop4.test.tsx; the sign-in: mfagate.dom.test.tsx; the
// notifications: push.dom.test.tsx, lib/pushcheck.test.ts).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { parseBook, parseSeries } from "./lib/book";
import { vsSameText, vsSpyText } from "./lib/marks";
import { ruleFrom } from "./lib/rules";
import { safetyView } from "./lib/safetyview";
import { shellFacts } from "./lib/shellstate";
import { runSentence } from "./lib/settingsview";
import { UNKNOWN_STOPS } from "./lib/stopfacts";
import { Live, loadLow } from "./pages/Home";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { Results } from "./pages/Results";
import { Rule } from "./pages/Rule";
import { RuleResult } from "./pages/RuleScreen";
import { Settings } from "./pages/Settings";
import { withBuilder } from "./profiles/builder/fields";
import { builderCaps } from "./profiles/builder/testkit-builder";

vi.mock("./lib/api", async () => import("./pages/testkit-api"));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

const card = (state: string) => ruleFrom({ rule: { id: 2, name: "Quality dip", state, frozen_at: "2026-12-10T21:30:00Z", fields: {}, test: { state: "could_not_run", idea_no: 2, finished_at: "2026-12-11T12:00:00Z" } }, result: { missing: "prices for CRWV" } })!;
it("R4-APP-4: a rule whose test could not run can be retired, and nothing says that a result is coming or kept", async () => {
  await mount(<RuleResult rule={card("tested")} />, {});
  expect(page()).toContain("The test could not run"); expect(page()).toMatch(/Retire… ?It stays in Retired/);
  expect(page()).not.toMatch(/once its result is in|with its result|Tested /);
  await unmount(); await mount(<RuleResult rule={card("retired")} />, {});
  expect(page()).toContain("Its test could not run. Missing: prices for CRWV.");
  expect(page()).not.toMatch(/kept below|In numbers|Kept unseen|final check|Tested /);
  await unmount(); await mount(<RuleResult rule={{ ...card("frozen"), state: "testing" }} />, {});
  expect(page()).toContain("A rule in its test can be retired once its result is in."); expect(page()).not.toContain("Retire…");
});

it.each([["running", true], ["paused", true], ["scheduled", true], ["stopped", false], ["ended", false], ["halted", false]])("R4-APP-6: a %s run has a decision row: %s", (status, has) => {
  const beat = { process: "engine", ts: new Date().toISOString(), detail: { state: "idle", multi_day: { rules: { trend_momentum: {} } } } };
  const v = safetyView({ h: { now: new Date().toISOString(), heartbeat: [beat], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } as never, dm: null, run: paperRun({ status: status as never }), stops: UNKNOWN_STOPS, chip: { live: true, asleep: false, text: "Running", sub: "" } });
  expect(v.decision !== null).toBe(has);
});

// the auditor's run: the best close is 10,005.24, the database's own peak only the 10,000.00 it started with
const own = (over: object = {}) => paperRun({ id: 7, amount_usd: 10_000, level: "balanced", peak_equity: 10_000, started_on: "2026-11-16", ...over });
const bookAt = (equity: number) => parseBook({ run_id: 7, session: "2026-12-17", mtm: { ts: "2026-12-17T21:05:00Z", at_close: true, cash: equity, invested: 0, equity, equity_reported: equity, start_equity: 10_000, prev_close_equity: 10_003.03, open_equity: null, dividends_to_date: 0 },
  positions: [], exposure: { gross: 0, overnight: 0, cap: null, by_rule: [], market_filter: [] }, reconciled: { ok: true, ts: "2026-12-17T21:06:00Z", positions: {}, cash_diff: 0 } }, 7);
const link = { offline: false, dbDown: false, since: null };
it.each([[10_003.3, 0], [10_000, 0], [9_500, 5]])("R4-APP-7: without the engine's own line, a pot of %s is %s per cent below its peak: never less than nothing", (pot, below) => {
  const run = own(), f = shellFacts({ run, o: emptyOverview(run), book: bookAt(pot), link, stored: false, failed: false });
  expect(f.dd).toBeCloseTo(below, 6); expect(f.limits!.dd.toFixed(1)).toBe(below.toFixed(1));
});
const home = async (over: object) => {
  await loadLow();
  const run = own(over), o = emptyOverview(run), f = shellFacts({ run, o, book: bookAt(10_003.3), link, stored: false, failed: false }), ctx = ctxFor(run, { overview: o });
  await mount(<Live />, { ctx: { ...ctx, meters: { dayPct: f.dayPct, dd: f.dd, replay: false, limits: f.limits } },
    seeds: [{ key: ["book", 7], data: bookAt(10_003.3) }, { key: ["equity_series", 7], data: parseSeries([{ session: "2026-12-10", close_equity: 11_000, marked: true }, { session: "2026-12-17", close_equity: 10_003.3, marked: true }]) }] });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  document.querySelectorAll("details").forEach((d) => { d.open = true; });
};
const ENDED = { status: "stopped", ended_on: "2026-12-17", end_reason: "stopped by user" };
it("R4-APP-7: Home of an ended run has no meter of a limit that no longer applies, and offers nothing for Safety that is not there", async () => {
  await home({});
  expect(page()).toContain("0.0% below peak (ends at 21%)"); expect(page()).toContain("Pause buying or sell everything on Safety.");
  await home(ENDED);
  expect(page()).toContain("run ended"); expect(page()).toContain("Good enough for real money?");
  expect(page()).not.toMatch(/below peak \(ends at|Pause buying or sell everything/);
  expect(document.querySelector(".meters-wait")).toBeNull();
});

it.each([[0], [0.4], [-0.99], [1], [-1], [25]])("R4-APP-8: both lines of Home call the same gap level (%s)", (d) => {
  const like = (at: "close" | "none", amount?: boolean) => vsSameText(d, at, amount).replace("the same amount in SPY", "the S&P 500");
  expect([vsSpyText(d, "none"), vsSpyText(d, "close"), vsSpyText(d, "close", false)]).toEqual([like("none"), like("close"), like("close", false)]);
});
it("R4-APP-8: a new run before its first close is not ahead of the S&P 500 by nothing", async () => {
  const run = own(); await loadLow();
  await mount(<Live />, { ctx: ctxFor(run), seeds: [{ key: ["book", 7], data: null }, { key: ["equity_series", 7], data: [] }] });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect(page()).toContain("Level with the S&P 500"); expect(page()).not.toMatch(/(Ahead of|Behind) the S&P 500/);
});

it("R4-APP-9: what a run started with is not said as what it ended with", () => {
  expect(runSentence(own(ENDED), "balanced")).toBe("This run started on Mon 16 Nov with $10,000.00 at Balanced and ended on Thu 17 Dec.");
  expect(runSentence(own(), "balanced")).toBe("This run started on Mon 16 Nov with $10,000.00 at Balanced.");
});
it.each([["goes on", {}, true], ["is over", ENDED, false]])("R4-APP-9: Settings, when the run %s", async (_n, over, on) => {
  const run = own(over);
  await mount(<Settings />, { ctx: ctxFor(run), path: "/settings?s=runs", route: "/settings" });
  expect(page().includes("A level change never applies mid-session")).toBe(on); expect(page().includes("Pause buying or sell everything on")).toBe(on);
  await mount(<Settings />, { ctx: ctxFor(run), path: "/settings?s=levels", route: "/settings" });
  expect(page()).toContain("The level of a run in progress is changed on the Rule page.");
});
const custom = { run_id: 7, profile: { id: 8, kind: "custom", name: "Calm risers", archived: false, started_version: 1, current_version: 2, pending: true, current: { settings: { rule: "own_rule" }, effective: { rule: "own_rule" }, nets_off: [], market_filter_off: false } } };
it.each([["goes on", {}, true], ["is over", ENDED, false]])("R4-APP-9: Rule, when the run %s", async (_n, over, on) => {
  const run = own(over), at = (profile: object) => ({ ctx: ctxFor(run), path: "/rule", route: "/rule", seeds: [{ key: ["runProfile", 7], data: profile }, { key: ["profiles", "capabilities"], data: withBuilder(builderCaps()) }] });
  await mount(<Rule />, at(custom));
  await vi.waitFor(() => act(async () => { await new Promise((r) => setTimeout(r, 25)); expect(page()).toContain("These are its newest saved settings."); }), 5000);
  expect(page().includes("A change you save applies from the next session.")).toBe(on);
  await mount(<Rule />, at({ run_id: 7, profile: null }));
  expect(page().includes("Why it runs anyway")).toBe(on); expect(page().includes("Why it ran anyway")).toBe(!on);
});
const own5 = { ...custom, profile: { ...custom.profile, pending: false, current: { ...custom.profile.current, settings: { rule: "own_rule", run_end_pct: 5 } } } };
it.each([["goes on", {}, "Run ends at", "21%", { run_id: 7, profile: null }], ["is over", ENDED, "End line", "21%", { run_id: 7, profile: null }],
  ["is over and was a Custom run with its own line (R58-WEB-2)", ENDED, "End line", "5%", own5],
  ["is over and its rule was saved again since (R59-WEB-1)", ENDED, "End line", "Not known yet", { ...own5, profile: { ...own5.profile, pending: true } }]])("R4-APP-9: Results, the name of the line when the run %s", async (_n, over, label, end, profile) => {
  const run = own(over), o = { ...emptyOverview(run), daily: ["2026-12-16", "2026-12-17"].map((session) => ({ session, pnl: 1, pnl_venue: 1, pnl_shadow: 1, spy_ret: 0.001, trades: 0 })) };
  await mount(<Results />, { ctx: ctxFor(run, { overview: o }), path: "/results", route: "/results", seeds: [{ key: ["runProfile", 7], data: profile }, { key: ["equity_series", 7], data: parseSeries([{ session: "2026-12-16", close_equity: 10_001, marked: true }, { session: "2026-12-17", close_equity: 10_003.3, marked: true }]) }] });
  expect(page()).toContain(`${label}${end}`); expect(page().includes("Run ends at")).toBe(label === "Run ends at");
});
