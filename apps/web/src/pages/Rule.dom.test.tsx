// @vitest-environment jsdom
// #1339 (R1) and #1340 (R2): the Rule page and its Change level sheet, mounted in jsdom.
// - the five lines follow the pre-registration (90 trading days, SPY's 200-day average), not the audit's sketch;
// - the level card at Hunter: 100% / 20% / 27%, the fall below the peak, the meter;
// - a level is never changed with one press or by an arrow key: only the confirm button sends set_level, once per
//   intent (one idempotency key for a double click and a retry), and a receipt follows;
// - the sheet's dollar figures are the pot times the level's cap; what a lower level does to holdings is not stated
//   (hand-off #1353);
// - halted: Change level is off; a scheduled change shows with Undo, which asks before it sends.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "../a11y/dom";
import { ctxFor, emptyOverview, paperRun, type Seed } from "./testkit";
import { RAW_BOOK } from "./testkit-book";
import { parseBook } from "../lib/book";
import { about } from "../lib/rule";
import type { Overview } from "../lib/api";
import { Rule } from "./Rule";

const sent = vi.hoisted(() => ({ calls: [] as { kind: string; payload: unknown; idem: string }[], fail: 0 }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  return { ...kit, api: { command: async (kind: string, payload: unknown, idem: string) => {
    sent.calls.push({ kind, payload, idem });
    if (sent.fail > 0) { sent.fail--; throw new Error("network down"); }
    return { queued: true };
  } } };
});

const run = paperRun({ level: "aggressive", amount_usd: 95_000 });
const POT = 93_210;
const book = parseBook({ ...RAW_BOOK, mtm: { ...RAW_BOOK.mtm, equity: POT, equity_reported: POT } }, 1);
const seeds: Seed[] = [{ key: ["book", 1], data: book }, { key: ["equity_series", 1], data: [] },
  { key: ["gate", 1], data: { latest: null, history: [], random_days: 0 } }];
const overview = (over: Partial<Overview> = {}): Overview => ({
  ...emptyOverview(run),
  heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "trading",
    experiments: [{ strategy: "trend_momentum", evidence: "failed_gate_b", experiment: true, label: "Experiment: failed the ten-year test",
      real_money: false, level: "aggressive", decided: "2026-11-30" }],
    multi_day: { book: "open", rules: { trend_momentum: { retired: false } },
      book_line: { run_id: 1, equity: POT, peak: 96_300, drawdown_pct: 3.2, end_pct: 27, ended: false } } } }],
  ...over,
} as Overview);

const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (name: string | RegExp) => [...document.querySelectorAll("button")].find((b) => (typeof name === "string" ? b.textContent === name : name.test(b.textContent ?? "")))!;
const radio = (v: string) => document.querySelector<HTMLInputElement>(`input[type=radio][value=${v}]`)!;
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const open = async (o = overview(), red?: string[]) => {
  await mount(<Rule />, { seeds, ctx: ctxFor(run, { overview: o, red }), path: "/rule", route: "/rule" });
};

beforeEach(() => { sent.calls = []; sent.fail = 0; reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("R1: the Rule page", () => {
  it("the rule card follows the pre-registration, and the level card says Hunter's limits and the fall", async () => {
    await open();
    const t = page();
    expect(document.querySelector("h1")?.textContent).toBe("Trend momentum"); // the name is the title (clean-up, 22 Dec)
    for (const s of ["Picks from", "Looks for", "the last 90 trading days", "Holds", "Up to 30", "Decides", "Weekly", "After Tuesday's close",
      "Stays out when", "SPY is below its 200-day average: buys nothing new, keeps what it holds"]) expect(t).toContain(s);
    expect(t).not.toMatch(/past year|no market filter/i);
    expect(document.querySelectorAll('ul[aria-label="What it does"] > li')).toHaveLength(5);
    expect(t).toContain("Level Hunter");
    expect(t).toContain(`Up to 100% of the pot in stocks (about $${about(POT, 100).toLocaleString("en-US")})`);
    expect(t).toContain("No stock above 20% · no sector above 40%");
    expect(t).toContain("ends this rule if the pot falls 27% below its peak. Now: 3.2% below.");
    const m = document.querySelector('[role="meter"]')!;
    expect([m.getAttribute("aria-valuenow"), m.getAttribute("aria-valuemax")]).toEqual(["3.2", "27"]);
    expect(t).toContain("kaibo decides");
    expect(t).toContain("orders go out");
    expect(t).toContain("Ten-year test: did not pass");
    expect(t).toContain("Ideas tested");
    expect(t).toContain("Not available yet. Every test raises the pass mark.");
    expect(t).not.toContain("Retired day-rule settings"); // #1602: removed with their pages
    // nothing on the page changes anything but Change level
    expect([...document.querySelectorAll("button.primary")].map((b) => b.textContent)).toEqual(["Change level"]);
    // the whole verdict, with its day, is behind its row
    await act(async () => { button(/^Ten-year test/).click(); });
    expect(page()).toContain("Did not pass (Mon 30 Nov)");
    await act(async () => { button(/^Why it runs anyway/).click(); });
    expect(page()).toContain("Review date: not available yet");
  });

  it("halted: Change level is off, with the reason above", async () => {
    await open(overview(), ["Halted: the account holds orders kaibo didn't place"]);
    expect(button("Change level").disabled).toBe(true);
    expect(document.querySelector("[role=alert]")?.textContent).toBe("No level change until this is cleared");
    expect(document.querySelector('a[href="/safety"]')?.textContent).toContain("Halted: the account holds orders kaibo didn't place. Open Safety");
  });

  it("a scheduled change shows with Undo, and Undo asks before it sends", async () => {
    const future = "2099-01-05";
    await open(overview({ segments: [{ level: "balanced", from_session: future }] }));
    expect(page()).toContain("Hunter today · Balanced from");
    await act(async () => { button("Undo").click(); });
    expect(sent.calls).toEqual([]);
    expect(page()).toContain("Keep Hunter after all?");
    await act(async () => { button("Yes, keep Hunter").click(); });
    await settle();
    expect(sent.calls.map((c) => c.payload)).toEqual([{ level: "aggressive" }]);
  });
});

describe("R2: the Change level sheet", () => {
  it("opens on the current level; choosing another (click or arrow key) sends nothing; the button names the change and the date", async () => {
    await open();
    await act(async () => { button("Change level").click(); });
    expect(page()).toContain("How much room should kaibo have?");
    expect(radio("aggressive").checked).toBe(true);
    expect(page()).toContain("Current");
    const confirm = () => button(/^Change to |^Choose another level$/);
    expect(confirm().disabled).toBe(true);
    // the sheet's dollar figures: the pot times each level's cap
    for (const [cap] of [[30], [60], [100]]) expect(page()).toContain(`Up to ${cap}% of the pot in stocks (about $${about(POT, cap).toLocaleString("en-US")}).`);
    expect(page()).toContain("Ends the rule at 13% below the peak.");
    // what a lower level does to the stocks held is not stated until Backend answers (#1353)
    expect(page()).toContain("kaibo keeps the stocks it holds and sells them only as the rule says."); // #1353 answered
    expect(page()).not.toMatch(/sells down|keeps what it holds and buys only/);
    await act(async () => { radio("balanced").click(); });
    await act(async () => { radio("balanced").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true })); });
    expect(sent.calls).toEqual([]);
    expect(confirm().disabled).toBe(false);
    expect(confirm().textContent).toMatch(/^Change to Balanced from \w{3} \d{1,2} \w{3}/);
    expect(button("Keep Hunter")).toBeTruthy();
  });

  it("a double click and a retry after an error carry one key; then the receipt", async () => {
    sent.fail = 1;
    await open();
    await act(async () => { button("Change level").click(); });
    await act(async () => { radio("conservative").click(); });
    const confirm = () => button(/^Change to Steady/);
    await act(async () => { confirm().click(); });
    await settle();
    expect(page()).toContain("No answer came, and it may have arrived: check what is shown here before you try again.");
    expect(page()).not.toContain("Not sent");
    expect(radio("conservative").checked).toBe(true); // the sheet stays open with the choice kept
    await act(async () => { confirm().click(); confirm().click(); }); // a retry, pressed twice
    await settle();
    expect(sent.calls.length).toBeGreaterThanOrEqual(2);
    expect(new Set(sent.calls.map((c) => JSON.stringify([c.kind, c.payload])))).toEqual(new Set([JSON.stringify(["set_level", { level: "conservative" }])]));
    expect(new Set(sent.calls.map((c) => c.idem)).size).toBe(1);
    await settle();
    expect(document.querySelector('[role="status"].rule-receipt')?.textContent).toMatch(/^Sent at .*Waiting for kaibo to pick it up\.$/);
  });

  it("the receipt says Done only once the run's segments show the new level", async () => {
    await open(overview({ segments: [{ level: "conservative", from_session: "2099-01-05" }] }));
    await act(async () => { button("Change level").click(); });
    await act(async () => { radio("balanced").click(); });
    await act(async () => { button(/^Change to Balanced/).click(); });
    await settle(); await settle();
    expect(document.querySelector('[role="status"].rule-receipt')?.textContent).toMatch(/^Sent at /);
  });

  it("a level closer than twice the fall is named with the fall", async () => {
    const o = overview();
    (o.heartbeat[0].detail as { multi_day: { book_line: { drawdown_pct: number } } }).multi_day.book_line.drawdown_pct = 9.5;
    await open(o);
    await act(async () => { button("Change level").click(); });
    await act(async () => { radio("conservative").click(); });
    expect(page()).toContain("The pot is 9.5% below its peak. At Steady the rule would end at 13%.");
    expect(button(/^Change to Steady/).className).toBe("primary");
  });

  it("past the new level's end line the note is red and the confirm turns destructive, naming the end (#1353)", async () => {
    const o = overview();
    (o.heartbeat[0].detail as { multi_day: { book_line: { drawdown_pct: number } } }).multi_day.book_line.drawdown_pct = 15;
    await open(o);
    await act(async () => { button("Change level").click(); });
    await act(async () => { radio("conservative").click(); });
    expect(document.querySelector('[role="alert"].loss')?.textContent).toBe("The pot is 15% below its peak: at Steady kaibo ends this rule in the next session and sells every stock.");
    const end = button(/^End the rule: change to Steady$/);
    expect(end.className).toBe("destructive");
    expect(page()).toMatch(/buys nothing new while the stocks are above the new limit/);
    // Balanced (21%) is not past: the usual button
    await act(async () => { radio("balanced").click(); });
    expect(button(/^Change to Balanced from /).className).toBe("primary");
    expect(sent.calls).toEqual([]);
  });

  it("Evidence: ideas tested is never a guessed number", async () => {
    await open();
    expect(page()).toMatch(/Ideas tested\s*Not available yet/);
  });
});
