// @vitest-environment jsdom
// Third audit, W-7 (#884): "Buys & sells" lists every sale, the watchdog's and the fail-safe stops' included, at the
// broker's own fill time (lib/tapesales.ts). The audit's acceptance test: for a run, the set of (symbol, side,
// shares, price, minute) on "Buys & sells" equals Alpaca's FILL activities.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, q, reducedMotionOn, unmount } from "./a11y/dom";
import type { Health, TapeItem } from "./lib/api";
import { eventsFrom, failsafeCoid, fillTime, healthSales, mergeSales } from "./lib/tapesales";
import { Tape } from "./pages/Activity";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: () => never }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
type Fill = Extract<TapeItem, { kind: "fill" }>;
const fill = (o: Partial<Fill>): Fill => ({ kind: "fill", source: "multi_day", ts: "2026-11-18T21:00:07Z", side: "buy", qty: 1, venue_px: 1,
  shadow_px: null, fees: null, tag: null, symbol: "X", strategy: "trend_momentum", coid: "kb1-trend_momentum-X-20261118-buy-1", trade_id: null,
  exit_reason: null, pnl_usd: null, ...o });
const ev = (type: string, ts: string, payload: Record<string, unknown>) => ({ type, ts, run_id: run.id, payload });
const health = (events: Health["events"]): Health => ({ now: "2026-11-30T15:00:00Z", heartbeat: [], halts: [], events,
  deadman: { armed: true, jobs: [], runs: [] }, pending_commands: [] });

// The run of 16 Nov 2026 (third audit, "Activity"): Alpaca's nine FILL activities, with their transaction times. The
// engine booked them seconds later (the tape's `ts`); a later engine sends the broker's time as `filled_at`.
const ALPACA: [string, "buy" | "sell", number, number, string][] = [
  ["APA", "buy", 26, 45.54, "2026-11-18T20:59:55Z"], ["ABBV", "buy", 5, 286.16, "2026-11-18T20:59:55Z"],
  ["BBY", "buy", 23, 100.32, "2026-11-18T20:59:56Z"], ["TMO", "buy", 4, 692.95, "2026-11-18T20:59:56Z"],
  ["XOM", "buy", 20, 160.59, "2026-11-18T20:59:57Z"], ["PFE", "buy", 59, 28.07, "2026-11-18T20:59:57Z"],
  ["BIIB", "buy", 11, 251.48, "2026-11-18T20:59:58Z"],
  ["XOM", "sell", 4, 158.87, "2026-11-25T20:51:25Z"], ["XOM", "sell", 16, 158.86, "2026-11-25T20:51:25Z"],
];
const booked = (t: string) => new Date(Date.parse(t) + 12_000).toISOString().replace(".000", ""); // the engine, 12 s later
const TAPE: TapeItem[] = ALPACA.map(([symbol, side, qty, px, t]) => fill({ symbol, side, qty, venue_px: px, ts: booked(t), filled_at: t,
  coid: `kb1-trend_momentum-${symbol}-x-${side}-1`, exit_reason: side === "sell" ? "trend" : null }))
  .sort((a, b) => b.ts.localeCompare(a.ts));
// a watchdog sale while the engine was down (engine/live_daily.py _book_failsafe_closes); Alpaca's FILL at 15:31:02 ET
const WD = ev("watchdog_close_booked", "2026-11-30T20:45:10Z", { symbol: "BIIB", qty: 11, px: 264.2, order_id: "o-9", activity: "20261130::a9",
  sleeves: { trend_momentum: 11 }, ts: "2026-11-30T20:31:02Z" });
// a fail-safe stop (the dead-man's) that filled, adopted and booked by the engine as a multi_day_fill
const DM = fill({ symbol: "TMO", side: "sell", qty: 4, venue_px: 615.1, ts: "2026-11-30T20:45:11Z", filled_at: "2026-11-30T19:02:41Z",
  coid: "kbdm-trend_momentum-TMO-20261130-dmstop.g1", exit_reason: "below_average" });

const start = (items: TapeItem[], events: Health["events"] = []) => mount(<Tape />, { ctx: ctxFor(run, { overview: emptyOverview(run) }),
  seeds: [{ key: ["tape", run.id], data: items, infinite: true }, { key: ["health"], data: health(events) }] });
const norm = (el: Element | null | undefined) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const rows = () => all<HTMLButtonElement>(".act-days button.lc-row")
  .map((b) => [norm(b.querySelector(".lc-words b")), norm(b.querySelector(".sp-one")), norm(b.querySelector(".sp-end"))].join(" | "));
/** The rows with New York's time, as the audit's list has it. */
const timedRows = () => rows().map((r) => { const m = /(\d\d):(\d\d)( ET)?$/.exec(r)!; return [r.slice(0, m.index).trim(), m[3] ? `${m[1]}:${m[2]}` : etOf(m[1], m[2])]; }).map(([r, t]) => r.replace(/ \| ([^|]*)$/, ` · ${t} ET | $1`));
const etOf = (h: string, m: string) => `${String((Number(h) + 24 - 6) % 24).padStart(2, "0")}:${m}`;
const row = (sym: string) => all<HTMLButtonElement>(".act-days button.lc-row").find((b) => (b.textContent ?? "").includes(sym))!;
const chip = (label: string) => all<HTMLButtonElement>(".act-tools button").find((b) => norm(b) === label)!;
const sheet = () => norm(q('[role="dialog"]'));
const etMin = (iso: string) => new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(iso));

beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("lib/tapesales", () => {
  it("a watchdog_close_booked event is one sale row; malformed ones and other runs' are skipped", () => {
    const out = healthSales([WD, ev("watchdog_close_booked", WD.ts, { symbol: "X", qty: 0, px: 1 }),
      { ...WD, run_id: run.id + 1 }, ev("multi_day_fill", WD.ts, { symbol: "Y" })], run.id);
    expect(out).toHaveLength(1);
    expect(out[0]).toMatchObject({ kind: "fill", side: "sell", symbol: "BIIB", qty: 11, venue_px: 264.2, strategy: "trend_momentum",
      exit_reason: "watchdog_close", activity: "20261130::a9", filled_at: "2026-11-30T20:31:02Z", ts: WD.ts });
    expect(fillTime(out[0])).toEqual({ ts: "2026-11-30T20:31:02Z", broker: true });
    expect(fillTime(fill({ filled_at: "nonsense" }))).toEqual({ ts: "2026-11-18T21:00:07Z", broker: false });
  });

  it("a sale kb_tape already lists (0056) is not added again; while older pages are unloaded, only those in range are", () => {
    const sale = healthSales([WD], run.id);
    const listed = fill({ side: "sell", symbol: "BIIB", qty: 11, venue_px: 264.2, ts: WD.ts, exit_reason: "watchdog_close", activity: "20261130::a9" });
    expect(mergeSales([listed], sale, true)).toEqual([]);
    expect(mergeSales([], sale, true)).toEqual(sale);
    const newer = fill({ ts: "2026-12-01T21:00:00Z" });
    expect(mergeSales([newer], sale, false)).toEqual([]); // older than the loaded part: comes with the older page
    expect(mergeSales([newer], sale, true)).toEqual(sale);
  });

  it("fail-safe client ids are the kbdm- and kbwd- stops, never the engine's own", () => {
    expect([DM.coid, "kbwd-trend_momentum-TMO-1732-stop", "kb1-trend_momentum-TMO-20261130-stop-1", null].map(failsafeCoid))
      .toEqual([true, true, false, false]);
  });

  it("0056's tape events join kb_health's, each once", () => {
    const u = { strategy: "trend_momentum", symbol: "MPC", side: "buy", qty: 4, filled: 0, left: 4, session: "2026-11-18" };
    const tapeEv: TapeItem = { kind: "event", type: "multi_day_unfilled", ts: "2026-11-18T21:00:30Z", run_id: run.id, payload: u };
    const out = eventsFrom([tapeEv], [ev("multi_day_unfilled", "2026-11-18T21:00:30.000Z", u), ev("halt", "2026-11-18T21:00:00Z", {})]);
    expect(out.map((e) => e.type)).toEqual(["multi_day_unfilled", "halt"]);
  });
});

describe("Activity: every sale, at the broker's time (#884)", () => {
  it("the audit's test: Orders equals Alpaca's FILL activities by symbol, side, shares, average price and minute (one row per order, #1325)", async () => {
    await start(TAPE);
    await activate(chip("Orders"));
    const seen = timedRows().map((r) => {
      const m = r.match(/^(Bought|Sold) (\w+) \| (\d+) shares? at \$([\d.]+)(?: average)? · (?:.* · )?(\d\d:\d\d) ET \|/);
      expect(m, r).not.toBeNull();
      return `${m![2]} ${m![1] === "Sold" ? "sell" : "buy"} ${m![3]} ${m![4]} ${m![5]}`;
    }).sort();
    // Alpaca's fills of one order (same stock, side and client id) summed: the two XOM sales of 25 Nov are one order
    const by = new Map<string, { n: number; v: number; t: string }>();
    for (const [sym, side, n, p, t] of ALPACA) {
      const k = `${sym} ${side}`, g = by.get(k) ?? { n: 0, v: 0, t };
      by.set(k, { n: g.n + n, v: g.v + n * p, t: t > g.t ? t : g.t });
    }
    const want = [...by].map(([k, g]) => `${k} ${g.n} ${(g.v / g.n).toFixed(2)} ${etMin(g.t)}`).sort();
    expect(seen).toEqual(want);
    expect(rows().find((r) => r.startsWith("Sold XOM"))).toContain("20 shares at $158.86 average · fell below its average · 2 fills");
    // the buys of 18 Nov filled at 15:59 ET, before the close: never "16:00", the minute the engine booked them
    expect(timedRows().filter((r) => r.startsWith("Bought")).every((r) => r.includes("15:59"))).toBe(true);
  });

  it("a sale the watchdog made is listed under Buys & sells from kb_health, before 0056, with its reason and time", async () => {
    await start(TAPE, [WD]);
    await activate(chip("Orders"));
    expect(rows()[0]).toBe("Sold BIIB | 11 shares at $264.20 · closed by the backup guard while kaibo was down | $2,906.20 21:31");
    await activate(row("BIIB"));
    expect(sheet()).toContain("Why it soldclosed by the backup guard while kaibo was down");
    expect(sheet()).toContain("Filled at the broker Mon 30 Nov 15:31:02 ET (21:31:02 CET)");
  });

  it("after 0056 the same sale comes from kb_tape and is shown once", async () => {
    const listed = fill({ side: "sell", symbol: "BIIB", qty: 11, venue_px: 264.2, ts: WD.ts, filled_at: "2026-11-30T20:31:02Z",
      exit_reason: "watchdog_close", activity: "20261130::a9", coid: null });
    await start([listed, ...TAPE], [WD]);
    await activate(chip("Orders"));
    expect(rows().filter((r) => r.includes("BIIB") && r.startsWith("Sold"))).toHaveLength(1);
  });

  it("a fail-safe stop's fill says so, whatever the decision said for the stock", async () => {
    await start([DM, ...TAPE]);
    await activate(chip("Orders"));
    expect(rows()[0]).toBe("Sold TMO | 4 shares at $615.10 · last-resort stop filled while kaibo was down | $2,460.40 20:02");
  });

  it("a row without the broker's time keeps the booking time and its sheet says which it is", async () => {
    const old = fill({ side: "sell", symbol: "XOM", qty: 16, venue_px: 158.86, ts: "2026-11-25T20:52:10Z", exit_reason: "trend" });
    await start([old]);
    expect(rows()[0]).toMatch(/ 21:52$/);
    await activate(row("XOM"));
    expect(sheet()).toContain("Booked by kaibo Wed 25 Nov 21:52 (15:52 ET). The broker's own fill time was not sent with this row");
    expect(sheet()).not.toContain("Filled at the broker");
  });

  it("orders not filled at the close come from the tape (0056) too, once, beside kb_health's copy", async () => {
    const u = { strategy: "trend_momentum", symbol: "MPC", side: "buy", qty: 4, filled: 0, left: 4, session: "2026-11-18" };
    await start([{ kind: "event", type: "multi_day_unfilled", ts: "2026-11-18T21:00:30Z", run_id: run.id, payload: u }, ...TAPE],
      [ev("multi_day_unfilled", "2026-11-18T21:00:30Z", u)]);
    expect(rows().filter((r) => r.startsWith("MPC"))).toEqual([expect.stringMatching(/^MPC \| 4 shares not filled · expired at the close/)]);
  });

  it("R51-PHONE-1: one booked after its day stands under its own day, and that day's summary counts it", async () => {
    const u = { strategy: "trend_momentum", symbol: "MPC", side: "buy", qty: 4, filled: 1, left: 3, session: "2026-11-18" };
    await start(TAPE, [ev("multi_day_unfilled", "2026-11-25T13:30:00Z", u)]); // the engine was away: written a week later, before the open
    const list = rows(), i = list.findIndex((r) => r.startsWith("MPC"));
    expect(list[i]).toMatch(/ 22:00$/); // the close of its own day, in Berlin
    expect(i).toBeGreaterThan(list.findIndex((r) => r.startsWith("XOM"))); // below the sales of 25 Nov
    const [sold, bought] = [...document.body.textContent!.matchAll(/\d+ (?:sold|bought)[^A-Z]*/g)].map((m) => m[0]);
    expect(sold).not.toMatch(/filled in part/); expect(bought).toMatch(/1 filled in part/);
  });

  it("the empty page no longer describes the retired 5-minute setup checks", async () => {
    await start([]);
    const t = norm(document.body);
    expect(t).not.toMatch(/every 5 minutes|09:35 to 15:45/);
    expect(t).toContain("buys and sells are listed here as the broker fills them");
  });
});
