// #1323 (UI-05): the confirmation names the count, the value and the real time; the pause leaves a receipt.
import { describe, expect, it } from "vitest";
import type { Heartbeat } from "./api";
import type { TradingState } from "./tradingstate";
import { flattenWords, marketOpen, nextOpen, pauseControl, pauseLine } from "./controlwords";

const SAT = new Date("2026-12-12T14:00:00Z"); // Saturday
const WED_OPEN = new Date("2026-12-16T16:00:00Z"); // Wed 11:00 ET

describe("#1323 flatten confirmation words", () => {
  it("market closed (Saturday): the orders go out at Monday's open, in the viewer's time", () => {
    const w = flattenWords({ stocks: 24, value: 83006.97, started: "2026-11-16", now: SAT, zone: "Europe/Berlin",
      beat: { process: "engine", ts: "", detail: { next_open: "2026-12-14T09:30:00-05:00" } } });
    expect(w.title).toBe("Sell everything and end this run?");
    expect(w.what).toBe("kaibo will sell all 24 stocks (about $83,007) at the market price.");
    expect(w.when).toBe("The market is closed, so the orders go out at the next open: Mon 14 Dec, 15:30 (09:30 ET).");
    expect(w.ends).toBe("This ends the run that started on Mon 16 Nov. It cannot be resumed.");
    expect(w.confirm).toBe("Sell all 24 and end the run");
  });
  it("market open: now", () => {
    expect(marketOpen(WED_OPEN)).toBe(true);
    expect(flattenWords({ stocks: 3, value: 100, started: null, now: WED_OPEN }).when).toBe("The market is open: the orders go out now, within about 10 seconds.");
  });
  it("without the engine's next_open: the calendar's next trading day at 09:30 ET (Christmas skipped)", () => {
    expect(nextOpen(new Date("2026-12-24T22:00:00Z")).day).toBe("2026-12-28");
    expect(flattenWords({ stocks: 1, value: 10, started: null, now: SAT }).when).toBe("The market is closed, so the orders go out at the next open: Mon 14 Dec, 09:30 ET.");
  });
  it("no stocks at the last close: said as of that close (#1971); the book still loading: no count", () => {
    expect(flattenWords({ stocks: 0, value: 0, started: null, now: SAT })).toMatchObject({ what: "At the last close this run held no stocks. Anything bought since is sold too.", when: "", confirm: "End the run" });
    // after today's 15:50 orders and before the close is booked: stocks may be there, so the time and the button say so
    expect(flattenWords({ stocks: 0, value: 0, since: true, started: null, now: WED_OPEN })).toMatchObject({
      when: "The market is open: the orders go out now, within about 10 seconds.", confirm: "Sell everything and end the run" });
    expect(flattenWords({ stocks: null, value: null, started: null, now: SAT }).what).toBe("kaibo will sell every stock of this run at the market price.");
  });
  it("#1971: stocks may have been bought since the last close: the count is of that close, and the button promises no number", () => {
    const w = flattenWords({ stocks: 24, value: 83006.97, since: true, started: null, now: WED_OPEN });
    expect(w.what).toBe("At the last close this run held 24 stocks (about $83,007). kaibo will sell everything it holds now, at the market price.");
    expect(w.confirm).toBe("Sell everything and end the run");
  });
  it("#1971: the holdings can't be read: it says so, and that everything is still sold", () => {
    expect(flattenWords({ stocks: null, value: null, unread: true, started: null, now: WED_OPEN })).toMatchObject({
      what: "kaibo can't read the holdings right now. It will still sell everything it holds.",
      when: "The market is open: the orders go out now, within about 10 seconds.", confirm: "Sell everything and end the run" });
  });
});

describe("audit 8, W8-3: when the sale goes out is only promised when kaibo can send it", () => {
  const at = (now: Date, state: TradingState | null, beat: Heartbeat | null = null) => flattenWords({ stocks: 3, value: 100, started: null, now, state, beat }).when;
  const st = (kind: TradingState["kind"], tone: TradingState["tone"] = "calm"): TradingState => ({ kind, tone, label: "", reason: "", needsYou: false });
  it("not running, market open: it waits until kaibo runs again", () => {
    expect(at(WED_OPEN, st("not_running", "warn"))).toBe("kaibo is not running now. The orders wait, and go out once it runs and the market is open.");
  });
  it("stopped (it may send no order at all): it waits, and says so, open or closed", () => {
    for (const now of [WED_OPEN, SAT]) expect(at(now, st("stopped", "red"))).toBe("kaibo is stopped and can send no order now, not even a sale. The orders wait until it can trade again and the market is open.");
  });
  it("offline or unknown: no promise from a page that cannot tell", () => {
    for (const k of ["offline", "unknown"] as const) expect(at(WED_OPEN, st(k, "warn"))).toBe("This page can't tell whether kaibo is running. The orders go out once it runs and the market is open.");
  });
  it("selling only (a halt of new buys), running, paused: a sale goes out now", () => {
    for (const s of [st("selling_only", "red"), st("running"), st("buying", "ok"), st("holding"), null]) expect(at(WED_OPEN, s)).toBe("The market is open: the orders go out now, within about 10 seconds.");
  });
  it("market closed: only a running kaibo gets the next open promised; one that is off, calm or not, does not", () => {
    expect(at(SAT, st("holding", "calm"))).toBe("The market is closed, so the orders go out at the next open: Mon 14 Dec, 09:30 ET.");
    for (const tone of ["calm", "warn"] as const) expect(at(SAT, st("not_running", tone))).toBe("kaibo is not running now. The orders wait, and go out once it runs and the market is open.");
  });
  it("a closure the calendar does not know, told by the engine: closed", () => {
    const beat: Heartbeat = { process: "engine", ts: "", detail: { state: "market_closed", next_open: "2026-12-17T09:30:00-05:00" } };
    expect(at(WED_OPEN, st("running"), beat)).toMatch(/^The market is closed, so the orders go out at the next open: Thu 17 Dec/);
  });
});

describe("#1323 pause receipt", () => {
  const z = "Europe/Berlin";
  it("sent, then applied", () => {
    expect(pauseLine({ paused: false, pending: [{ id: 1, kind: "pause", ts: "2026-12-12T14:41:00Z", payload: {} } as never], sentAt: null, appliedAt: null, zone: z }))
      .toEqual({ text: "Pause sent 15:41 (09:41 ET) · waiting for the engine to apply it · until then you can take it back: buying then goes on", tone: "warn" });
    expect(pauseLine({ paused: true, pending: [], sentAt: "2026-12-12T14:41:00Z", appliedAt: "2026-12-12T14:41:09Z", zone: z })?.text)
      .toBe("Paused (sent 15:41 (09:41 ET) · applied by the engine 15:41 (09:41 ET)) · kaibo will not buy at the next decision · sales still happen");
    expect(pauseLine({ paused: true, pending: [], sentAt: null, appliedAt: null, zone: z })?.text).toBe("Paused · kaibo will not buy at the next decision · sales still happen");
    expect(pauseLine({ paused: false, pending: [], sentAt: null, appliedAt: null })).toBeNull();
  });
});

describe("W6-1 (#1575): a waiting pause or resume can be taken back", () => {
  const cmd = (kind: string, ts: string) => ({ kind, ts, payload: {} });
  it("no waiting command: the button follows the run", () => {
    expect(pauseControl({ paused: true, pending: [] })).toEqual({ kind: "resume", label: "Resume buying", takesBack: false });
    expect(pauseControl({ paused: false, pending: [] })).toEqual({ kind: "pause", label: "Pause buying", takesBack: false });
  });
  it("paused with a resume waiting: the button sends a pause and says it stays paused", () => {
    expect(pauseControl({ paused: true, pending: [cmd("resume", "2026-12-12T02:00:00Z")] }))
      .toEqual({ kind: "pause", label: "Stay paused (take back the resume)", takesBack: true });
    expect(pauseLine({ paused: true, pending: [cmd("resume", "2026-12-12T02:00:00Z")], sentAt: null, appliedAt: null, zone: "Europe/Berlin" })?.text)
      .toBe("Resume sent 03:00 (21:00 ET) · waiting for the engine to apply it · until then you can take it back: the run then stays paused");
  });
  it("running with a pause waiting: the button sends a resume", () => {
    expect(pauseControl({ paused: false, pending: [cmd("pause", "2026-12-12T02:00:00Z")] }))
      .toEqual({ kind: "resume", label: "Keep buying (take back the pause)", takesBack: true });
  });
  it("the newest of several waiting commands decides, whatever the list's order", () => {
    const pending = [cmd("pause", "2026-12-12T02:05:00Z"), cmd("resume", "2026-12-12T02:00:00Z"), cmd("flatten_and_stop", "2026-12-12T02:09:00Z")];
    expect(pauseControl({ paused: true, pending })).toEqual({ kind: "resume", label: "Resume buying", takesBack: false });
    expect(pauseLine({ paused: true, pending, sentAt: null, appliedAt: null, zone: "Europe/Berlin" })?.text)
      .toBe("Pause sent 03:05 (21:05 ET) · waiting for the engine to apply it");
  });
});
