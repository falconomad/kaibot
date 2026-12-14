// Third audit, W-11 and W-12 (#886): the status pill uses the database's clock, warns when the engine is late, and
// says "Offline" when this device has no connection. #886's "Done when": with the device clock five minutes wrong
// either way the pill is unchanged; on a Monday at 08:50 ET with a Friday heartbeat the pill is amber.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { Heartbeat, Overview, Run } from "./lib/api";
import { clockOffset, noteServerTime, resetServerClock, serverNow } from "./lib/serverclock";
import { lateSince } from "./lib/engineclock";
import { tradingLine, tradingState } from "./lib/tradingstate";
import { engineOnline } from "./lib/startstate";
import { overviewPollMs } from "./lib/poll";
import { Shell, engineChip, loadTradingState } from "./components/Shell";
import { paperRun, render, text } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
beforeAll(async () => { await loadTradingState(); });
beforeEach(() => { resetServerClock(); });
afterEach(() => { vi.useRealTimers(); resetServerClock(); });

const run = (over: Partial<Run> = {}): Run => ({ ...paperRun(), ...over });
const FREE = { trading_state: "active", entry_block: null, entry_block_why: null };
const beat = (ts: string, detail: Record<string, unknown> = {}): Heartbeat =>
  ({ process: "engine", ts, detail: { lease: "ok", account_clean: true, ...FREE, state: "managing", ...detail } as Heartbeat["detail"] });
type O = Pick<Overview, "heartbeat" | "pending_commands" | "halts_today">;
const ov = (b: Heartbeat | null): O => ({ heartbeat: b ? [b] : [], pending_commands: [], halts_today: [] });
const iso = (ms: number) => new Date(ms).toISOString();
const MIN = 60_000;

// Mon 30 Nov 2026 11:00 ET: market hours
const OPEN = Date.parse("2026-11-30T16:00:00Z");
/** The device's clock is `skew` ms off; the server's answer (kb_health's now) was seen once, a 200 ms round trip. */
function deviceOff(trueNow: number, skew: number) {
  vi.useFakeTimers({ now: trueNow + skew, toFake: ["Date"] });
  const sent = Date.now();
  noteServerTime(iso(trueNow + 100), sent, sent + 200);
}

describe("lib/serverclock", () => {
  it("the offset is the server's time less the middle of the round trip; slow or unreadable answers are not used", () => {
    noteServerTime("2026-11-30T16:00:00.100Z", Date.parse("2026-11-30T16:05:00Z"), Date.parse("2026-11-30T16:05:00.200Z"));
    expect(clockOffset()).toBe(-5 * MIN);
    noteServerTime("garbage", 0, 1);
    noteServerTime("2026-11-30T16:00:00Z", 0, 20_000);
    noteServerTime(null, 0, 1);
    expect(clockOffset()).toBe(-5 * MIN);
    noteServerTime("Mon, 30 Nov 2026 16:00:00 GMT", OPEN, OPEN); // an HTTP Date header (api/marks.ts)
    expect(clockOffset()).toBe(0);
  });
  it("before any server time, serverNow is the device's clock", () => {
    vi.useFakeTimers({ now: OPEN, toFake: ["Date"] });
    expect(serverNow()).toBe(OPEN);
  });
});

describe("#886: the device clock five minutes wrong either way changes nothing", () => {
  const cases: [string, (now: number) => Heartbeat | null][] = [
    ["a live engine (5 s old)", (n) => beat(iso(n - 5_000))],
    ["a dead engine (3 min old)", (n) => beat(iso(n - 3 * MIN))],
    ["no heartbeat", () => null],
  ];
  for (const [what, mk] of cases)
    it(what, () => {
      vi.useFakeTimers({ now: OPEN, toFake: ["Date"] });
      const right = tradingLine(tradingState(run(), ov(mk(OPEN))));
      for (const skew of [5 * MIN, -5 * MIN]) {
        deviceOff(OPEN, skew);
        // the defaults read the server's clock: no page passes the device's own time
        expect(tradingLine(tradingState(run(), ov(mk(OPEN))))).toBe(right);
        expect(engineChip({ heartbeat: ov(mk(OPEN)).heartbeat } as Overview, run()).text).toBe(engineChip({ heartbeat: ov(mk(OPEN)).heartbeat } as Overview, run(), undefined, OPEN).text);
        expect(engineOnline(ov(mk(OPEN)))).toBe(engineOnline(ov(mk(OPEN)), OPEN));
        expect(overviewPollMs(run(), { heartbeat: ov(mk(OPEN)).heartbeat } as Overview)).toBe(overviewPollMs(run(), { heartbeat: ov(mk(OPEN)).heartbeat } as Overview, OPEN));
        resetServerClock();
      }
    });
  it("on main the same fast clock called a live engine 'Not running': the device's own clock is never used once the server's is known", () => {
    deviceOff(OPEN, 5 * MIN);
    const live = beat(iso(OPEN - 5_000));
    expect(tradingLine(tradingState(run(), ov(live), undefined, Date.now()))).toMatch(/^Not running/); // the old way
    expect(tradingLine(tradingState(run(), ov(live)))).toBe(tradingLine(tradingState(run(), ov(live), undefined, OPEN)));
    expect(tradingLine(tradingState(run(), ov(live)))).not.toMatch(/^Not running/);
  });
  it("a heartbeat stamped 10 minutes ahead of the database's clock is 'State unknown', never live", () => {
    vi.useFakeTimers({ now: OPEN, toFake: ["Date"] });
    const ahead = beat(iso(OPEN + 10 * MIN));
    const x = tradingState(run(), ov(ahead));
    expect(tradingLine(x)).toBe("State unknown — the engine's clock is 10 min ahead of the database's");
    expect([x.kind, x.tone, x.needsYou]).toEqual(["unknown", "warn", true]);
    const c = engineChip({ heartbeat: [ahead] } as unknown as Overview, run());
    expect([c.live, c.text]).toEqual([false, "Engine clock ahead"]);
    // a few seconds ahead is ordinary jitter: still live
    expect(tradingState(run(), ov(beat(iso(OPEN + 10_000)))).kind).toBe("holding");
  });
});

describe("#886 (W-11): the engine is late before the open", () => {
  const FRI = beat("2026-11-28T00:56:10Z", { state: "market_closed" }); // Fri 27 Nov, 19:56 ET: the last beat of the week
  const mon = (hm: string) => Date.parse(`2026-11-30T${hm}:00-05:00`);
  it("Monday 08:50 ET (14:50 CET) with a Friday heartbeat: amber, needs you", () => {
    vi.useFakeTimers({ now: mon("08:50"), toFake: ["Date"] });
    const x = tradingState(run(), ov(FRI));
    expect(x.kind).toBe("not_running");
    expect(x.tone).toBe("warn");
    expect(x.needsYou).toBe(true);
    expect(tradingLine(x)).toMatch(/^Not running — expected since \d\d:\d\d( \(\d\d:\d\d ET\)| ET), not seen yet$/);
    const c = engineChip({ heartbeat: [FRI] } as unknown as Overview, run());
    expect([c.text, c.live, c.asleep, c.late]).toEqual(["Engine late", false, false, true]);
    expect(c.note).toMatch(/^Engine expected since \d\d:\d\d( \(\d\d:\d\d ET\)| ET), not seen yet · check the Mac before the open$/);
    expect(lateSince(new Date(mon("08:50")), FRI)?.toISOString()).toBe("2026-11-30T12:45:00.000Z"); // 13:45 CET
  });
  it("no heartbeat at all is late too", () => {
    vi.useFakeTimers({ now: mon("08:50"), toFake: ["Date"] });
    expect(tradingState(run(), ov(null)).tone).toBe("warn");
    expect(engineChip({ heartbeat: [] } as unknown as Overview, run()).text).toBe("Engine late");
  });
  it("calm before the wake time plus 10 minutes, at night, at weekends, on a holiday, and once it has beaten today", () => {
    const calm = (now: number, b: Heartbeat | null = FRI) => { vi.useFakeTimers({ now, toFake: ["Date"] }); const x = tradingState(run(), ov(b)); return `${x.tone} ${tradingLine(x)}`.split(" ")[0] === "calm" ? "calm" : tradingLine(x); };
    expect(calm(mon("07:50"))).toBe("calm"); // 13:50 CET: the Mac may still be starting
    expect(calm(mon("02:00"))).toBe("calm"); // the night
    expect(calm(Date.parse("2026-11-29T15:00:00Z"))).toBe("calm"); // Sunday
    expect(calm(Date.parse("2026-11-26T13:50:00Z"), beat("2026-11-26T03:00:00Z", { state: "market_closed" }))).toBe("calm"); // Thanksgiving, 08:50 ET
    expect(calm(mon("08:50"), beat("2026-11-30T13:00:00Z", { state: "stopped" }))).toBe("calm"); // it ran today, stopped on purpose
  });
  it("in the weeks the clocks differ, the wake time still comes before the open", () => {
    // Mon 15 Mar 2027: New York on EDT, Berlin still on CET; the open is 14:30 CET
    const at = Date.parse("2027-03-15T13:00:00Z"); // 14:00 CET, 09:00 EDT
    expect(lateSince(new Date(at), null)?.toISOString()).toBe("2027-03-15T12:45:00.000Z");
    expect(lateSince(new Date(Date.parse("2027-03-15T13:40:00Z")), null)).toBeNull(); // 09:40 EDT: market hours instead
  });
});

describe("#886: this device offline", () => {
  it("the pill says Offline first, with how long ago the engine was heard from", () => {
    vi.useFakeTimers({ now: OPEN, toFake: ["Date"] });
    const x = tradingState(run(), ov(beat(iso(OPEN - 3 * MIN))), undefined, OPEN, false);
    expect(tradingLine(x)).toBe("Offline — this device has no connection · engine last heard from 3 min ago");
    expect([x.kind, x.tone]).toEqual(["offline", "warn"]);
    expect(tradingLine(tradingState(run(), ov(beat(iso(OPEN - 5_000))), undefined, OPEN, false))).toBe("Offline — this device has no connection · engine last heard from under a minute ago");
  });
  it("the top bar shows the line and an offline strip while navigator.onLine is false", () => {
    vi.useFakeTimers({ now: OPEN, toFake: ["Date"] });
    vi.stubGlobal("navigator", { onLine: false });
    try {
      const r = run();
      const html = render(<Shell />, { seeds: [{ key: ["runs"], data: [r] },
        { key: ["overview", r.id], data: { run: r, daily: [], pending_commands: [], ledger: null, today: null, segments: [], halts_today: [], heartbeat: [beat(iso(OPEN - 5_000))] } }] });
      expect(text(html)).toContain("Offline — this device has no connection");
      expect(text(html)).toContain("This device is offline: the figures below are from");
      expect(text(html)).not.toMatch(/Holding — nothing blocks/);
    } finally {
      vi.unstubAllGlobals();
      vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
    }
  });
});
