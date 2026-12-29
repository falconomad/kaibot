import { describe, expect, it } from "vitest";
import type { TapeItem } from "./api";
import type { SeriesPoint } from "./book";
import { arrowMoney, arrowPct, comparison, contributions, defaultPeriod, figures, helpedHurt, mondayOf, periods, points,
  groupFills, nextTapeBefore, ordersOf, runOrders, span, tapeSince, weekEnd, weekSentence, weeks, type Order } from "./results";
import recorded from "./results.orders.fixture.json";

const fill = (o: Partial<Extract<TapeItem, { kind: "fill" }>>): TapeItem => ({ kind: "fill", ts: "2026-12-09T20:59:00Z", side: "buy", qty: 1,
  venue_px: 10, shadow_px: null, fees: null, tag: null, symbol: "PG", strategy: "trend_momentum", trade_id: null, exit_reason: null, pnl_usd: null,
  source: "multi_day", ...o } as TapeItem);

// Mon 16 Nov to Fri 11 Dec 2026, weekdays except Thanksgiving (26 Nov)
const sessions: string[] = [];
for (let d = new Date("2026-11-16T00:00:00Z"); d <= new Date("2026-12-11T00:00:00Z"); d = new Date(d.getTime() + 86_400_000)) {
  const s = d.toISOString().slice(0, 10);
  if (d.getUTCDay() !== 0 && d.getUTCDay() !== 6 && s !== "2026-11-26") sessions.push(s);
}
const eq = (i: number) => 100_000 + [0, 200, -300, 500, 900, 400, -100, 100, 1_200, 800, 300, -2_000, -1_500, -800, -1_000, -1_200, -1_600, -1_800, -1_815.83][i];
const series: SeriesPoint[] = sessions.map((s, i) => ({ session: s, closeEquity: eq(i), marked: true, exposure: 0.5 }));
const daily = sessions.map((s) => ({ session: s, spy_ret: -0.003 }));

describe("results: line, periods and figures", () => {
  const all = points(100_000, series, daily);
  it("tracks the running peak from the start amount and never goes negative below it", () => {
    expect(all[0].belowPct).toBe(0);
    const peakAt = all.findIndex((p) => p.pot === 101_200);
    expect(all[peakAt].belowPct).toBe(0);
    expect(all.at(-1)!.peak).toBe(101_200);
    expect(all.at(-1)!.belowPct).toBeCloseTo(((101_200 - 98_184.17) / 101_200) * 100, 6);
  });
  it("weeks start on Monday", () => {
    expect(mondayOf("2026-12-11")).toBe("2026-12-07");
    expect(mondayOf("2026-12-07")).toBe("2026-12-07");
    expect(mondayOf("2026-12-06")).toBe("2026-11-30");
    expect(span("2026-11-30", "2026-12-04")).toBe("30 Nov–4 Dec");
    expect(span("2026-12-07", "2026-12-11")).toBe("7–11 Dec");
  });
  it("the run period measures from the start amount; the week from the close before it", () => {
    const ps = periods(all, "2026-11-16", "2026-12-11");
    const run = ps.find((p) => p.key === "run")!;
    expect(run.label).toBe("Since 16 Nov · 19 sessions");
    const f = figures(run.pts, run.prev, 100_000)!;
    expect(f.potUsd).toBeCloseTo(-1_815.83, 2);
    expect(f.potPct).toBeCloseTo(-1.81583, 4);
    const wk = ps.find((p) => p.key === "week")!;
    expect(wk.pts.map((p) => p.session)).toEqual(["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]);
    expect(wk.prev!.session).toBe("2026-12-04");
    expect(wk.label).toBe("This week · Mon 7 Dec–Fri 11 Dec");
    const wf = figures(wk.pts, wk.prev, 100_000)!;
    expect(wf.potUsd).toBeCloseTo(eq(18) - eq(13), 2);
    expect(wf.spyPct).toBeCloseTo((0.997 ** 5 - 1) * 100, 6);
    expect(wf.samePct).not.toBeNull();
    expect(ps.find((p) => p.key === "month")!.label).toBe("December · 9 sessions so far");
    // audit 8, round 13: the month is over although January has no close yet
    expect(periods(all, "2026-11-16", "2027-01-02").find((p) => p.key === "month")!.label).toBe("December · 9 sessions");
  });
  it("default: since the start in the first eight weeks; only this week before the fifth close", () => {
    expect(defaultPeriod(all, "2026-11-16")).toBe("run");
    expect(defaultPeriod(all, "2026-09-01")).toBe("month");
    const early = all.slice(0, 3);
    expect(defaultPeriod(early, "2026-11-16")).toBe("week");
    expect(periods(early, "2026-11-16").filter((p) => p.enabled).map((p) => p.key)).toEqual(["week"]);
  });
  it("mid-week: the label says so far", () => {
    const wed = all.slice(0, all.findIndex((p) => p.session === "2026-12-09") + 1);
    expect(periods(wed, null, "2026-12-09")[0].label).toBe("This week · 7–9 Dec · so far");
    expect(weeks(wed, 100_000, [])[0].soFar).toBe(true);
  });
  it("a run that is over has nothing \"so far\" (R1-WEBSITE-4)", () => {
    const wed = all.slice(0, all.findIndex((p) => p.session === "2026-12-09") + 1), ps = periods(wed, null, "2026-12-09", true), w = weeks(wed, 100_000, [], false, "", true)[0];
    expect(ps[0].label).toBe("This week · 7–9 Dec");
    expect(ps[1].label).toBe("December · 7 sessions");
    expect([w.soFar, w.said.includes("so far")]).toEqual([false, false]);
  });
});

describe("results: orders and weeks", () => {
  it("weeks before the oldest order read are not loaded, never \"no orders\"", () => {
    const all = points(100_000, series, daily), some = ordersOf(groupFills([fill({ side: "buy", symbol: "PG", qty: 10, venue_px: 150, ts: "2026-12-02T20:59:00Z" })]));
    const ws = weeks(all, 100_000, some, false, some[0].session), at = (m: string) => ws.find((w) => w.monday === m)!;
    expect(at("2026-11-23").sentence).toBe("Orders not loaded.");
    expect(at("2026-11-23").said).toMatch(/orders not loaded$/);
    expect(at("2026-11-30").sentence).toBe("Bought PG.");
    expect(at("2026-12-07").sentence).toBe("No orders this week.");
  });
  const sold = [{ rule: "trend_momentum", symbol: "BIIB", opened: "2026-11-18", closed: "2026-12-09", qty: 8, avgCost: 245.3, exitPx: 301.11,
    pnl: 446.69, days: 21, reason: "gap" }];
  const tape = [
    fill({ side: "sell", symbol: "BIIB", qty: 5, venue_px: 301, coid: "a" }), fill({ side: "sell", symbol: "BIIB", qty: 3, venue_px: 301.3, coid: "a" }),
    fill({ side: "sell", symbol: "PFE", qty: 140, venue_px: 25.02, coid: "b", pnl_usd: -17.4, exit_reason: "rank" }),
    fill({ side: "sell", symbol: "TSLA", qty: 4, venue_px: 361, coid: "c", pnl_usd: -205, exit_reason: "stop", ts: "2026-12-07T14:31:00Z" }),
    fill({ side: "buy", symbol: "PG", qty: 10, venue_px: 150, ts: "2026-11-18T20:59:00Z" }),
    { kind: "event", ts: "2026-12-09T21:00:00Z", type: "x", payload: {} } as TapeItem,
  ];
  const orders = ordersOf(groupFills(tape), sold);
  it("one row per order: fills of one client order id are one order at their average price", () => {
    const biib = orders.find((o) => o.symbol === "BIIB")!;
    expect(orders).toHaveLength(4);
    expect(biib.qty).toBe(8);
    expect(biib.avgPx).toBeCloseTo((5 * 301 + 3 * 301.3) / 8, 6);
    expect(biib.pnl).toBe(446.69); // from kb_book_closed: the fills carry no result
    expect(biib.session).toBe("2026-12-09");
    expect(orders.find((o) => o.symbol === "TSLA")!.stop).toBe(true);
  });
  it("week sentences", () => {
    expect(weekSentence([])).toBe("No orders this week.");
    expect(weekSentence(orders.filter((o) => o.session === "2026-12-09"))).toBe("Sold BIIB ▲ +$446.69, PFE ▼ −$17.40.");
    expect(weekSentence(orders.filter((o) => o.symbol === "TSLA"))).toBe("Stop-out: TSLA ▼ −$205.00.");
    const buys: Order[] = Array.from({ length: 21 }, (_, i) => ({ key: String(i), session: "2026-11-18", side: "buy", symbol: `S${i}`, qty: 1, avgPx: 1, pnl: null, reason: null, stop: false }));
    expect(weekSentence(buys)).toBe("Bought 21 stocks.");
    expect(weekSentence([...buys.slice(0, 3), ...orders.filter((x) => x.session === "2026-12-09")])).toBe("Sold 2, bought 3.");
  });
  it("every week of the run has a row with a non-empty sentence, newest first", () => {
    const all = points(100_000, series, daily);
    const ws = weeks(all, 100_000, orders);
    expect(ws.map((w) => w.monday)).toEqual(["2026-12-07", "2026-11-30", "2026-11-23", "2026-11-16"]);
    expect(ws.every((w) => w.sentence.length > 0)).toBe(true);
    expect(ws[0].sold).toBe(3);
    expect(ws[0].said).toContain("Week of 7 to 11 December, pot down");
    expect(ws[2].fig.sessions).toBe(4);
    expect(ws[3].sentence).toBe("Bought PG.");
  });
});

describe("results: what helped, what hurt", () => {
  const pos = (symbol: string, qty: number, mark: number, dividends = 0) => ({ rule: "r", symbol, qty, avgCost: 1, mark, priced: true, opened: null, dividends, stop: null });
  const o = (symbol: string, side: "buy" | "sell", qty: number, avgPx: number, session = "2026-12-09"): Order =>
    ({ key: symbol + side, session, side, symbol, qty, avgPx, pnl: null, reason: null, stop: false });
  it("value at the end less value at the start less buys plus sales, plus dividends in the period", () => {
    const cs = contributions({ positions: [pos("A", 10, 100), pos("B", 5, 50, 1)] },
      { session: "2026-12-11", positions: [pos("A", 10, 110), pos("C", 2, 40), pos("B", 5, 50, 3)] },
      [o("C", "buy", 2, 45), o("D", "buy", 1, 10, "2026-12-08"), o("D", "sell", 1, 12), o("E", "buy", 1, 1, "2026-12-14")]);
    const by = Object.fromEntries(cs.map((c) => [c.symbol, c]));
    expect(by.A.usd).toBe(100);
    expect(by.A.pct).toBeCloseTo(10, 6);
    expect(by.B.usd).toBe(2);
    expect(by.C.usd).toBe(-10);
    expect(by.D).toMatchObject({ usd: 2, state: "sold" });
    expect(by.E).toBeUndefined(); // after the latest booked close
    const hh = helpedHurt(cs);
    expect(hh.helped.map((c) => c.symbol)).toEqual(["A", "B", "D"]);
    expect(hh.hurt.map((c) => c.symbol)).toEqual(["C"]);
  });
  it("the run's start holds nothing", () => {
    const cs = contributions(null, { session: "2026-12-11", positions: [pos("A", 10, 110)] }, [o("A", "buy", 10, 100, "2026-11-16")]);
    expect(cs[0].usd).toBe(100);
  });
});

describe("results: words", () => {
  it("money and per cent carry arrow and sign", () => {
    expect(arrowMoney(446.69)).toBe("▲ +$446.69");
    expect(arrowMoney(-17.4)).toBe("▼ −$17.40");
    expect(arrowMoney(null)).toBe("—");
    expect(arrowPct(-1.94)).toBe("▼ −1.9%");
    expect(arrowPct(0.04)).toBe("0.0%");
  });
  it("comparison sentence", () => {
    expect(comparison(-1_815.83, -2_770.4)).toBe("$955 ahead of the same amount in SPY.");
    expect(comparison(-500, -88)).toBe("$412 behind the same amount in SPY.");
    expect(comparison(10, 10.5)).toBe("Level with the same amount in SPY.");
    expect(comparison(10, null)).toBeNull();
  });
  it("pages kb_tape back until the start", async () => {
    const pageA = Array.from({ length: 500 }, (_, i) => fill({ ts: new Date(Date.parse("2026-12-11T21:00:00Z") - i * 3_600_000).toISOString() }));
    const pageB = [fill({ ts: "2026-11-10T21:00:00Z" })];
    const calls: (string | undefined)[] = [];
    const r = await tapeSince(async (b) => { calls.push(b); return b ? pageB : pageA; }, "2026-11-16");
    // W6-9: the next page overlaps the last row's instant by 1 ms
    expect(calls).toEqual([undefined, new Date(Date.parse(pageA[499].ts) + 1).toISOString()]);
    expect(r).toMatchObject({ complete: true });
    expect(r.items).toHaveLength(501);
  });
});

describe("W6-30 (#1599): short weeks and the week's name", () => {
  const pt = (session: string) => ({ session, pot: 10_000, spy: 10_000, same: null, peak: 10_000, belowPct: 0, spyGap: 0 });
  it("a week that ends on Thursday (Christmas) is done, not 'so far'", () => {
    const xmas = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"].map(pt);
    expect(weekEnd("2026-12-24")).toBe("2026-12-24");
    expect(periods(xmas, null, "2026-12-26")[0].label).toBe("This week · Mon 21 Dec–Thu 24 Dec");
    expect(weeks(xmas, 10_000, [])[0].soFar).toBe(false);
  });
  it("on Monday before the close, the latest week is last week", () => {
    const wk = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"].map(pt);
    const p = periods(wk, null, "2026-12-14")[0];
    expect(p.name).toBe("Last week");
    expect(p.label).toBe("Last week · Mon 7 Dec–Fri 11 Dec");
  });
});

describe("W6-9 (#1598): rows that share the page boundary's time are not skipped", () => {
  it("the next page overlaps that instant and duplicates are dropped", async () => {
    const t0 = Date.parse("2026-12-11T21:00:00Z");
    const all = Array.from({ length: 600 }, (_, i) => fill({ ts: new Date(t0 - Math.floor(i / 3) * 60_000).toISOString(), qty: i + 1 }));
    const page = async (before?: string) => all.filter((r) => !before || r.ts < before).slice(0, 500);
    const r = await tapeSince(page, "2026-11-01");
    expect(r.items).toHaveLength(600);
    expect(new Set(r.items.map((x) => (x as { qty: number }).qty)).size).toBe(600);
  });
  it("a page all at one instant still moves on", () => {
    expect(nextTapeBefore("2026-12-11T21:00:00.000Z", "2026-12-11T21:00:00.001Z")).toBe("2026-12-11T21:00:00.000Z");
    expect(nextTapeBefore("2026-12-11T21:00:00.000Z", undefined, false)).toBe("2026-12-11T21:00:00.000Z");
  });
});

// #1639: one database run (made-up fills on a scratch Postgres with every migration applied), read both ways: `tape` is
// kb_tape's answer, `orders` is kb_results_orders' answer.
describe("#1639: kb_results_orders gives the page the same orders and totals as paging the tape", () => {
  const rec = recorded as unknown as { tape: TapeItem[]; orders: Parameters<typeof ordersOf>[0] };
  const noTape = async (): Promise<TapeItem[]> => { throw new Error("the tape must not be read"); };
  const sold = [...new Set(rec.orders.filter((o) => o.side === "sell").map((o) => `${o.symbol}|${o.session}`))].slice(0, 6).map((k, i) => {
    const [symbol, closed] = k.split("|");
    return { rule: "trend_momentum", symbol, opened: "2026-11-01", closed, qty: 1, avgCost: 1, exitPx: 1, pnl: 100.25 * (i - 2), days: 9, reason: "rank" };
  });
  const both = async () => {
    const one = await runOrders(async () => rec.orders, noTape, "2026-11-16");
    const old = await runOrders(async () => null, async () => rec.tape, "2026-11-16");
    return { one, old, a: ordersOf(old.rows, sold), b: ordersOf(one.rows, sold) };
  };
  it("the recording has the cases that matter: split orders, no order id, a result of its own, stops, a watchdog sale", () => {
    expect(rec.tape.length).toBeGreaterThan(rec.orders.length);
    expect(rec.orders.some((o) => !o.key.startsWith("c:"))).toBe(true);
    expect(rec.orders.some((o) => o.pnl_usd !== null)).toBe(true);
    for (const r of ["failsafe_stop", "watchdog_close"]) expect(rec.orders.map((o) => o.reason)).toContain(r);
  });
  it("order by order: the same, the price to the 6 places the database keeps", async () => {
    const { a, b, one, old } = await both();
    expect([one.complete, old.complete]).toEqual([true, true]);
    expect(b.map((o) => ({ ...o, avgPx: 0 }))).toEqual(a.map((o) => ({ ...o, avgPx: 0 })));
    b.forEach((o, i) => expect(Math.abs(o.avgPx - a[i].avgPx)).toBeLessThanOrEqual(5.1e-7));
  });
  it("the page's totals: every week's counts and sentence, and what each stock added to the cent", async () => {
    const { a, b } = await both();
    const days = [...new Set(a.map((o) => o.session))].sort();
    const all = days.map((session) => ({ session, pot: 100_000, spy: 100_000, same: null, peak: 100_000, belowPct: 0, spyGap: 0 }));
    expect(weeks(all, 100_000, b).map((w) => [w.monday, w.sold, w.bought, w.sentence, w.said]))
      .toEqual(weeks(all, 100_000, a).map((w) => [w.monday, w.sold, w.bought, w.sentence, w.said]));
    const end = { session: days[days.length - 1], positions: [] };
    expect(contributions(null, end, b).map((c) => [c.symbol, c.usd, c.state])).toEqual(contributions(null, end, a).map((c) => [c.symbol, c.usd, c.state]));
    expect(contributions(null, end, b).length).toBeGreaterThan(5);
  });
  it("an answer that is no list reads the tape; a failure is an error, never a quiet fallback", async () => {
    expect((await runOrders(async () => ({ ok: true }), async () => rec.tape, "2026-11-16")).rows).toEqual(groupFills(rec.tape));
    await expect(runOrders(async () => { throw new Error("not authorised"); }, async () => rec.tape, "2026-11-16")).rejects.toThrow("not authorised");
  });
});
