// @vitest-environment jsdom
// #1323 (UI-05): "Sell everything and end the run…" confirms in a sheet: count and value from the book, focus on
// "Keep running", Escape cancels, the red button names the count; the command is the same flatten_and_stop.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, doing, mount, press, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { Controls } from "./Controls";
import { emptyOverview, paperRun } from "./testkit";
import { RAW_BOOK as BOOK } from "./testkit-book";
import { parseBook } from "../lib/book";
import { NO_ANSWER, NOT_SENT } from "../lib/writes";

// #1971: a book whose close is the newest there is, whatever day the test runs (the kit's own date is March 2027)
const RAW_BOOK = { ...BOOK, session: "2099-12-31" };

const rec = vi.hoisted(() => ({ command: vi.fn(async () => ({ id: 1 })), book: null as null | (() => Promise<never>) }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (k === "command" ? rec.command : k === "book" && rec.book ? rec.book : never) }) };
});

const run = paperRun({ started_on: "2026-11-16" });
const btn = (name: string) => all<HTMLButtonElement>("button").find((b) => (b.querySelector(".lc-words b") ?? b).textContent === name);
beforeEach(() => { localStorage.clear(); reducedMotionOn(); rec.command.mockClear(); rec.book = null; });
afterEach(async () => { await unmount(); });

describe("Sell everything confirmation", () => {
  it("names the count and value, focuses Keep running, Escape cancels without sending", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />, { seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    const sheet = q('[role="dialog"]')!;
    expect(sheet.textContent).toContain("Sell everything and end this run?");
    expect(sheet.textContent).toContain("kaibo will sell all 4 stocks (about $3,052) at the market price.");
    expect(sheet.textContent).toContain("This ends Paper 1, which started on Mon 16 Nov. It cannot be resumed.");
    expect(document.activeElement?.textContent).toBe("Keep running");
    expect(btn("Sell all 4 and end the run")!.className).toBe("danger");
    await press("Escape");
    await settle(20);
    expect(q('[role="dialog"]')).toBeNull();
    expect(rec.command).not.toHaveBeenCalled();
  });
  it("the red button sends the same flatten_and_stop command", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />, { seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    await doing(() => { btn("Sell all 4 and end the run")!.click(); });
    expect((rec.command.mock.calls[0] as unknown[])[0]).toBe("flatten_and_stop");
  });
  it("audit 8, W8-3: while kaibo can send no order the question promises no 'now', and the sale can still be asked for", async () => {
    const o = emptyOverview(run), now = new Date().toISOString();
    await mount(<Controls run={run} overview={{ ...o, heartbeat: [{ process: "engine", ts: now, detail: { state: "trading", lease: "held", trading_state: "halted" } as never }] }} />, { seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    const t = q('[role="dialog"]')!.textContent!;
    expect(t).toContain("kaibo is stopped and can send no order now, not even a sale.");
    expect(t).not.toMatch(/go out now|within about 10 seconds/);
    expect(btn("Sell all 4 and end the run")!.disabled).toBe(false);
  });
  const alerts = () => all('[role="alert"]').map((x) => x.textContent);
  it.each([NOT_SENT, NO_ANSWER])("Pause and Sell everything: only %j, never 'not sent' beside 'may have arrived'", async (words) => {
    rec.command.mockImplementation(async () => { throw new Error(words); });
    await mount(<Controls run={run} overview={emptyOverview(run)} />, { seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await activate(all<HTMLButtonElement>("button").find((b) => /Pause buying/.test(b.textContent ?? ""))!);
    await settle();
    expect(alerts()).toEqual([words]);
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    expect(alerts()).toEqual([]); // a new question starts clean
    await doing(() => { btn("Sell all 4 and end the run")!.click(); });
    await settle();
    expect([...q('[role="dialog"]')!.querySelectorAll('[role="alert"]')].map((x) => x.textContent)).toEqual([words]);
    rec.command.mockImplementation(async () => ({ id: 1 }));
  });
  // #1971: the emergency sale never waits for the page's list of holdings
  const UNREAD = "kaibo can't read the holdings right now. It will still sell everything it holds.";
  it.each([
    ["still loading", undefined, "kaibo will sell every stock of this run at the market price. Loading what the run holds…"],
    ["a failed read", "fails", UNREAD],
    ["no close booked yet (the run's first day)", { data: parseBook({ run_id: 1, session: null, mtm: null, positions: [] }, 1) }, UNREAD],
    ["no answer at all", { data: parseBook(null, 1) }, UNREAD],
  ])("#1971: %s: says so, never 'holds no stocks', and the sale can be sent", async (_n, seed, words) => {
    if (seed === "fails") rec.book = async () => { throw Object.assign(new Error("statement timeout"), { code: "57014" }); };
    await mount(<Controls run={run} overview={emptyOverview(run)} />, { seeds: typeof seed === "object" ? [{ key: ["book", 1], ...seed }] : [] });
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    const t = q('[role="dialog"]')!.textContent!;
    expect(t).toContain(words);
    expect(t).not.toContain("holds no stocks");
    expect(t).toContain("It cannot be resumed.");
    expect(document.activeElement?.textContent).toBe("Keep running");
    const go = btn("Sell everything and end the run")!;
    expect(go.disabled).toBe(false);
    await doing(() => { go.click(); });
    expect(rec.command).toHaveBeenCalledTimes(1);
    expect((rec.command.mock.calls[0] as unknown[]).slice(0, 2)).toEqual(["flatten_and_stop", { expected_run: 1 }]);
  });
  it("Pause buying sends pause; its receipt says when it was sent", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    await activate(btn("Pause buying")!);
    await settle();
    expect((rec.command.mock.calls[0] as unknown[])[0]).toBe("pause");
  });
  it("another run comes on the screen: the question closes, says so in words, and nothing is sent", async () => {
    await mount(<Swap />, { seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    expect(q('[role="dialog"]')).not.toBeNull();
    await doing(() => { swap(); });
    await settle(400);
    expect(q('[role="dialog"]')).toBeNull();
    expect(document.body.textContent).toContain("Another run is on the screen now (Paper 9), so the question was closed. Nothing was sent.");
    expect(rec.command).not.toHaveBeenCalled();
    await activate(btn("Sell everything and end the run…")!);
    expect(document.body.textContent).not.toContain("Another run is on the screen now");
  });
  it("while a new run waits for its start, the question says that the sale does not end that one", async () => {
    await mount(<Controls run={run} overview={{ ...emptyOverview(run), pending_commands: [{ kind: "new_run", ts: new Date().toISOString(), payload: {} }] }} />);
    await activate(btn("Sell everything and end the run…")!);
    expect(q('[role="dialog"]')!.textContent).toContain("A new run is waiting to start: kaibo sells this run's stocks for it first. Sell everything is only for this run, so the new run still starts. To end that one too, press it again once it is shown here.");
    expect(btn("Sell everything and end the run")!.disabled).toBe(false); // #1974: it can always be sent
  });
  it("the second tap of a double tap does not reach the sheet's own buttons", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    await activate(btn("Sell everything and end the run…")!);
    const go = btn("Sell everything and end the run")!, tap = () => doing(() => { go.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 })); });
    await tap();
    expect(rec.command).not.toHaveBeenCalled();
    await settle(420);
    await tap();
    expect(rec.command).toHaveBeenCalledTimes(1);
  });
});
let swap = () => {};
function Swap() {
  const [r, set] = useState(run);
  swap = () => set({ ...run, id: 9, label: "Paper 9" });
  return <Controls run={r} overview={emptyOverview(r)} />;
}
