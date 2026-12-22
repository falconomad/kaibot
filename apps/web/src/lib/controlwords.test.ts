// #1323 (UI-05): the confirmation names the count, the value and the real time; the pause leaves a receipt.
import { describe, expect, it } from "vitest";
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
  it("nothing held: nothing sold; the book still loading: no count", () => {
    expect(flattenWords({ stocks: 0, value: 0, started: null, now: SAT })).toMatchObject({ what: "This run holds no stocks, so nothing is sold.", when: "", confirm: "End the run" });
    expect(flattenWords({ stocks: null, value: null, started: null, now: SAT }).what).toBe("kaibo will sell every stock of this run at the market price.");
  });
  it("#1971: the holdings can't be read: it says so, and that everything is still sold", () => {
    expect(flattenWords({ stocks: null, value: null, unread: true, started: null, now: WED_OPEN })).toMatchObject({
      what: "kaibo can't read the holdings right now. It will still sell everything it holds.",
      when: "The market is open: the orders go out now, within about 10 seconds.", confirm: "Sell everything and end the run" });
  });
});

describe("#1323 pause receipt", () => {
  const z = "Europe/Berlin";
  it("sent, then applied", () => {
    expect(pauseLine({ paused: false, pending: [{ id: 1, kind: "pause", ts: "2026-12-12T14:41:00Z", payload: {} } as never], sentAt: null, appliedAt: null, zone: z }))
      .toEqual({ text: "Pause sent 15:41 (09:41 ET) · waiting for the engine to apply it · until then you can take it back: buying then goes on", tone: "warn" });
    expect(pauseLine({ paused: true, pending: [], sentAt: "2026-12-12T14:41:00Z", appliedAt: "2026-12-12T14:41:09Z", zone: z })?.text)
      .toBe("Paused (sent 15:41 (09:41 ET) · applied by the engine 15:41 (09:41 ET)) · kaibo will not buy at the next weekly orders · sales still happen");
    expect(pauseLine({ paused: true, pending: [], sentAt: null, appliedAt: null, zone: z })?.text).toBe("Paused · kaibo will not buy at the next weekly orders · sales still happen");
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
