// @vitest-environment jsdom
// M38 colour v6: Safety's checks turn over (a button with aria-expanded), a failing one says its problem on the front and
// keeps Details one tap away, and "Stop orders" says what the book says, never "4 of 4 have one" for a rule without stops.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, q, reducedMotionOn, unmount } from "../a11y/dom";
import { stopsCheck } from "../lib/safetychecks";
import { UNKNOWN_STOPS, type StopFacts } from "../lib/stopfacts";
import { Health } from "./Safety";
import { eventText } from "../lib/safetyview";
import { ctxFor, emptyOverview, paperRun } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));
beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

const run = paperRun();
const byDesign: StopFacts = { ...UNKNOWN_STOPS, known: true, n: 4, byDesign: ["GM", "KO", "JPM", "CAT"], cadence: "weekly", endPct: 21 };
const show = async (detail: Record<string, unknown> = {}, stops: StopFacts = byDesign) => {
  const now = new Date().toISOString();
  const heartbeat = [{ process: "engine", ts: now, detail: { state: "managing", account_clean: true, ...detail } as never }, { process: "watchdog", ts: now, detail: { state: "watching" } }];
  await mount(<Health />, { ctx: ctxFor(run, { overview: { ...emptyOverview(run), heartbeat }, stops }),
    seeds: [{ key: ["health"], data: { now, heartbeat, halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }] });
};
const row = (key: string) => q<HTMLButtonElement>(`[data-testid="check-${key}"]`)!;

describe("Safety's checks", () => {
  it("one row each: its state in words with its mark, and its sheet one tap away", async () => {
    await show();
    const b = row("account");
    expect(b.textContent).toMatch(/^Paper account Holds only what kaibo placed Clean \d\d:\d\d$/);
    expect(b.querySelector(".lc-state")!.className).toContain("tn-green");
    expect(b.querySelector(".lc-state svg")).not.toBeNull();
    await activate(b);
    expect(q('[role="dialog"]')!.textContent).toContain("The paper account holds only what kaibo placed.");
  });
  it("a failing check says its problem in the row, and the count says that it needs a look", async () => {
    await show({ account_clean: false });
    expect(row("account").textContent).toContain("Has positions or orders kaibo didn't place");
    expect(row("account").querySelector(".lc-state")!.className).toContain("tn-red");
    expect(q(".safety-checks .lc-head span")!.textContent).toContain("need");
  });
  it("Stop orders: not in use for a rule without stops; the count only from the book", async () => {
    await show();
    expect(row("stops").textContent).toBe("Stop orders This rule sells by its list Not in use");
    expect(document.body.textContent).not.toContain("4 of 4");
    expect(stopsCheck(UNKNOWN_STOPS)).toBeNull();
    expect(stopsCheck({ ...byDesign, byDesign: [], resting: ["A", "B", "C", "D"] })).toEqual({ state: "ok", line: "4 of 4 stocks have one" });
    expect(stopsCheck({ ...byDesign, byDesign: [], resting: ["A", "B", "C"], missing: ["D"] })).toEqual({ state: "problem", line: "1 of 4 stocks should have one and has none" });
  });
  it("the backup guard's word at a silent close: it says sold only when something was sold (T9-1)", () => {
    const at = (payload: Record<string, unknown>) => eventText({ type: "watchdog_flatten", ts: "2026-12-22T20:55:00Z", run_id: 1, payload } as never);
    expect(at({ closed: [], kept: { AAPL: 5 } })).toBe("kaibo was silent at the close: the backup guard sold nothing");
    expect(at({ closed: ["AAPL"] })).toBe("Backup guard sold AAPL");
    expect(at({})).toBe("Watchdog flattened"); // an old row that does not say what it sold
  });
  it("says that the Mac's alarms are off and that its nightly job failed, with what to do (O8-4)", async () => {
    await show({ mac: { alarms_off: ["engine", "daily", "release"], daily: { at: "2026-12-22T02:20:00Z", failed: ["backup", "fetch_daily"], why: ["offbox_permission"] } } });
    const card = q('[aria-label="Needs a look"]')!;
    expect(card.textContent).toContain("The Mac's alarms are off");
    expect(card.textContent).toContain("The Mac's nightly job failed");
    expect(card.textContent).toContain("the backup, the daily prices");
    await activate(all<HTMLButtonElement>('[aria-label="Needs a look"] button').find((b) => b.textContent!.includes("nightly job"))!);
    expect(q('[role="dialog"]')!.textContent).toContain("Full Disk Access");
  });
  it("names which alarms are off when only some are, never the one that works", async () => {
    await show({ mac: { alarms_off: ["engine", "release"] } });
    const card = q('[aria-label="Needs a look"]')!;
    expect(card.textContent).toContain("Some of the Mac's alarms are off");
    expect(card.textContent).toContain("kaibo itself, updates of kaibo");
    expect(card.textContent).not.toContain("nightly job");
  });
  it("says nothing about the Mac when all is well, the engine does not tell, or the block is odd", async () => {
    for (const mac of [undefined, { alarms_off: [], daily: { at: "2026-12-22T02:20:00Z", failed: [], why: [] } }, "x", { alarms_off: 3, daily: { at: "never", failed: ["backup"] } }]) {
      await show({ mac });
      expect(document.body.textContent).not.toMatch(/Mac's/);
      await unmount();
    }
  });
  it("the controls stand between the status and the checks, with the same two commands", async () => {
    await show();
    const c = q('section[aria-label="Controls"]')!;
    expect(c.textContent).toContain("Pause buying");
    expect(c.textContent).toContain("Sell everything and end the run…");
    expect(q(".lc-status")!.compareDocumentPosition(c) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(c.compareDocumentPosition(q(".safety-checks")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
  it("without a connection no row and no card is green, and both controls stay", async () => {
    const old = new Date(Date.now() - 120_000).toISOString();
    const heartbeat = [{ process: "engine", ts: old, detail: { state: "managing", account_clean: true } as never }, { process: "watchdog", ts: old, detail: { state: "watching" } }];
    await mount(<Health />, { ctx: { ...ctxFor(run, { overview: { ...emptyOverview(run), heartbeat }, stops: byDesign }), link: { offline: true, dbDown: false, since: Date.now() - 120_000 } },
      seeds: [{ key: ["health"], data: { now: old, heartbeat, halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }] });
    expect(q(".lc-status")!.textContent).toContain("Not known Connection lost.");
    expect(all(".safety-state .tn-green, .safety-checks .lc-state.tn-green")).toHaveLength(0);
    expect(q('section[aria-label="Controls"]')!.textContent).toContain("Sell everything and end the run…");
  });
  it("an answer that the page cannot read says so and leaves both controls", async () => {
    await mount(<Health />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["health"], data: { heartbeat: 5 } }] });
    expect(q(".lc-status")!.textContent).toContain("Not known");
    expect(q('section[aria-label="Controls"]')!.textContent).toContain("Sell everything and end the run…");
  });
  it("without the run's figures the controls work, and the page says that the holdings are not known", async () => {
    await mount(<Health />, { ctx: { ...ctxFor(run, {}), overview: undefined, overviewError: new Error("no answer") }, seeds: [] });
    const c = q(".safety-controls")!;
    expect(c.textContent).toContain("Pause buying");
    expect(c.textContent).toContain("Sell everything and end the run…");
    expect(c.textContent).toContain("is not known right now");
  });
});
