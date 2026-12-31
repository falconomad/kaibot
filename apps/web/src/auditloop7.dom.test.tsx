// @vitest-environment jsdom
// Audit loop, round 7 (the phones': apps/mobile/src/__tests__/auditloop7.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import { sheetOf } from "./lib/activityview";
import type { Overview } from "./lib/api";
import { heldBook, parseBook, parseSeries, potNow } from "./lib/book";
import { extendedView } from "./lib/extended";
import { homeView } from "./lib/homeview";
import { liveBook, potLive } from "./lib/marks";
import { type Plan, parseSold, soldPct } from "./lib/multiday";
import { groupOrders } from "./lib/orders";
import { soldLine } from "./lib/portfolioview";
import { contributions, ordersOf, weekSentence } from "./lib/results";
import { Live, loadLow } from "./pages/Home";
import { Results } from "./pages/Results";
import { emptyOverview, paperRun } from "./pages/testkit";

const net = vi.hoisted(() => ({ answers: {} as Record<string, unknown>, asked: [] as string[] }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  const ask = (k: string) => async () => { net.asked.push(k); const a = net.answers[k]; if (a instanceof Error) throw a; return a; };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => (k in net.answers ? ask(k) : kit.api[k]) }), optionalRpc: (k: string) => ask(k)() };
});
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
beforeEach(() => { reducedMotionOn(); localStorage.clear(); net.answers = {}; net.asked = []; });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

// ---------------------------------------------------------------- R7-APP-1: the auditor's run (w-1230mid, w-1230pm)
const run = paperRun({ id: 7, amount_usd: 10_000, level: "balanced", started_on: "2026-12-28", status: "running" });
const CLOSES: [string, number, number][] = [["2026-12-28", 9_999.43, 0.002], ["2026-12-29", 9_995.46, -0.001], ["2026-12-30", 9_988.75, 0.004]];
const upTo = (n: number) => CLOSES.slice(0, n);
const bookAt = (n: number) => { const [session, eq] = CLOSES[n - 1]; return parseBook({ run_id: 7, session, mtm: { ts: `${session}T21:00:07Z`, cash: eq / 2, invested: eq / 2, equity: eq, equity_reported: eq, start_equity: CLOSES[n - 2]?.[1] ?? 10_000,
  prev_close_equity: CLOSES[n - 2]?.[1] ?? 10_000, dividends_to_date: 0 }, positions: [{ rule: "trend_momentum", symbol: "KO", qty: 10, avg_cost: 70, mark: 70, last: 70, opened_session: "2026-12-28", dividends: 0, stop: null, exit: "target_list" }], exposure: { gross: 0.5, by_rule: [] }, reconciled: null }, 7); };
const seriesAt = (n: number) => parseSeries(upTo(n).map(([session, close_equity]) => ({ session, close_equity, marked: true, gross: 0.5 })));
const overAt = (n: number): Overview => ({ ...emptyOverview(run), daily: upTo(n).map(([session, eq, spy_ret], i) => ({ session, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret, trades: 0, start: i, eq }) as never) });
const booked = (n: number) => { Object.assign(net.answers, { runs: [run], overview: overAt(n), book: bookAt(n), equitySeries: seriesAt(n), bookClosed: [], kb_results_orders: [], chapters: [],
  health: { now: new Date().toISOString(), heartbeat: [], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }); };
const ask = (key: string) => act(async () => { await client.refetchQueries({ queryKey: [key, 7] }); });
const count = (k: string) => net.asked.filter((x) => x === k).length;
const calm = () => client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, enabled: true, staleTime: Infinity } });
const seedsAt = (n: number) => [{ key: ["runs"], data: [run] }, { key: ["overview", 7], data: overAt(n) }, { key: ["book", 7], data: bookAt(n) }, { key: ["equity_series", 7], data: seriesAt(n) }];

describe("R7-APP-1: a page that stays open over a close", () => {
  it.each([["one close", 2], ["two closes", 1]])("%s: the pot, all time and today are of one moment, and the line was asked again once", async (_n, from) => {
    at("2026-12-30T18:00:00Z"); booked(from); await loadLow();
    await mount(<Shell tabs={{ "/": <Live /> }} />, { path: "/", route: "*", seeds: seedsAt(from) }); calm(); await settle(40);
    at("2026-12-30T21:06:00Z"); booked(3); net.asked = [];
    await ask("book"); await settle(40); // the frame's own five minutes
    expect(page()).toContain("$9,988.75"); expect(page()).toMatch(/−\$11\.25/); expect(page()).toContain("−$6.71"); expect(page()).not.toMatch(/9,995\.46|9,999\.43|−\$10\.68/);
    expect(count("equitySeries")).toBe(1);
    await ask("book"); await settle(40);
    expect([count("equitySeries"), count("book")]).toEqual([1, 2]); // nothing new: nothing more is asked
  });

  it("the overview has the close first: the book is asked for then, once, not five minutes later", async () => {
    at("2026-12-30T18:00:00Z"); booked(2);
    await mount(<Shell tabs={{ "/": <Live /> }} />, { path: "/", route: "*", seeds: seedsAt(2) }); calm(); await settle(40);
    at("2026-12-30T21:01:00Z"); net.asked = []; net.answers.overview = overAt(3); // the ledger's row is not written yet
    await ask("overview"); await ask("overview"); await settle(40);
    expect([count("book"), count("equitySeries")]).toEqual([1, 0]);
    booked(3); await ask("book"); await settle(40);
    expect(count("equitySeries")).toBe(1); expect(page()).toContain("$9,988.75");
  });

  it("Results counts the new session too", async () => {
    at("2026-12-30T18:00:00Z"); booked(2);
    await mount(<Shell tabs={{ "/results": <Results /> }} />, { path: "/results", route: "*", seeds: seedsAt(2) }); calm(); await settle(60);
    expect(page()).toContain("29 Dec");
    at("2026-12-30T21:06:00Z"); booked(3); net.asked = [];
    await ask("book"); await settle(60);
    for (let i = 0; i < 40 && !page().includes("30 Dec"); i++) await settle(50); // a busy machine draws later than 60 ms
    expect(page()).toContain("30 Dec"); expect([count("equitySeries"), count("bookClosed"), count("kb_results_orders")]).toEqual([1, 1, 1]);
  });

  it("while the line's answer is on its way, or fails, Home adds the book's own close to it", () => {
    at("2026-12-30T21:06:00Z");
    const view = (n: number, over = overAt(3)) => homeView({ run, runs: [run], overview: over, book: bookAt(3), series: seriesAt(n), marks: null, stored: false, range: "ALL", watching: false, pricesAt: null });
    const v = view(2), whole = view(3);
    expect(v.pot).toBe(9_988.75); expect(v.allTime).toBeCloseTo(-11.25, 6); expect(v.live?.dayPnl).toBeCloseTo(-6.71, 6); expect(v.curve).toEqual(whole.curve); expect([v.vsSame, v.vsSpy]).toEqual([whole.vsSame, whole.vsSpy]);
    expect(view(1).live?.dayPnl).toBeCloseTo(-6.71, 6); // the line lacks the close before too: the book has it
    expect(view(1).pot).toBe(9_988.75);
    // a line that ends the close before is that close: the reported figure, not the venue's
    expect(potNow(run, overAt(3), { ...bookAt(3), prevClose: 9_990 }, seriesAt(2), new Date()).dayPnl).toBeCloseTo(-6.71, 6);
  });
});

// ---------------------------------------------------------------- R7-APP-2 and -3: one figure for one sale (kb_book_closed, 0122)
const ID = (d: string, s = "JPM") => `kb3-trend_momentum-${s}-${d}-sell-1`;
const JPM = { rule: "trend_momentum", symbol: "JPM", opened_session: "2026-11-18", closed_session: "2026-12-10", qty: 2, avg_cost: 230.263, exit_px: 229.434999, pnl_usd: -1.66, dividends: 3, days_held: 22, reason: "rank",
  sales: [{ coid: ID("20261209"), session: "2026-12-09", qty: 1, pnl_usd: -3.43 }, { coid: ID("20261210"), session: "2026-12-10", qty: 1, pnl_usd: 1.77 }] };
const fill = (symbol: string, d: string, qty: number, px: number, coid: string | null = ID(d.replaceAll("-", ""), symbol)) => ({ kind: "fill", ts: `${d}T20:51:07Z`, filled_at: `${d}T20:50:00Z`, side: "sell", qty, venue_px: px, shadow_px: null, fees: null, tag: null, symbol,
  strategy: "trend_momentum", trade_id: null, exit_reason: "rank", pnl_usd: null, source: "multi_day", coid }) as never;
const FILLS = [fill("JPM", "2026-12-09", 1, 226.837669), fill("JPM", "2026-12-10", 1, 232.03233)];
const ROWS = [["2026-12-09", 226.837669], ["2026-12-10", 232.03233]].map(([session, px]) => ({ key: `c:${ID(String(session).replaceAll("-", ""))}`, session: String(session), side: "sell" as const, symbol: "JPM", qty: 1, avg_px: Number(px), pnl_usd: null, reason: "rank" }));

describe("R7-APP-2: a stock sold in parts", () => {
  it("Closed has all of it; Activity and Results have the same figure for each sale, and they add up to it", () => {
    const sold = parseSold([JPM]);
    expect([sold[0].pnl, sold[0].qty, soldPct(sold[0])!.toFixed(1)]).toEqual([1.34, 2, "0.3"]); expect(soldLine(sold[0])).toContain("2 shares · $3.00 of it dividends");
    const activity = groupOrders(FILLS, sold).map((o) => [o.session, o.pnl]).reverse(), results = ordersOf(ROWS, sold).map((o) => [o.session, o.pnl]);
    expect(activity).toEqual([["2026-12-09", -1.93], ["2026-12-10", 3.27]]); expect(results).toEqual(activity);
    expect(weekSentence(ordersOf(ROWS, sold))).toBe("Sold JPM ▼ −$1.93, JPM ▲ +$3.27.");
    const start = { positions: [{ symbol: "JPM", qty: 2, mark: 230.263, dividends: 0 }] } as never;
    expect(contributions(start, { positions: [], session: "2026-12-10" }, ordersOf(ROWS, sold), sold)[0].usd).toBe(1.34);
  });
  it("one sale, a sale booked a day late, one without an order id: each finds its own", () => {
    const one = parseSold([{ ...JPM, pnl_usd: 4.05, sales: [{ coid: ID("20261209"), session: "2026-12-09", qty: 2, pnl_usd: 4.05 }] }]); // closed on the 10th by the ledger
    expect([groupOrders([FILLS[0]], one)[0].pnl, ordersOf([ROWS[0]], one)[0].pnl]).toEqual([7.05, 7.05]);
    const none = fill("JPM", "2026-12-09", 1, 226.837669, null);
    expect(groupOrders([none], parseSold([JPM]))[0].pnl).toBe(-1.93);
    expect(groupOrders([fill("JPM", "2026-12-10", 1, 1, "another-order")], parseSold([JPM]))[0].pnl).toBeNull(); // never another order's result
  });
  it("a database before 0122, or sales that are not all of it: the row's own result on the day it closed, as before", () => {
    const { sales, ...before } = { ...JPM, qty: 1, pnl_usd: 1.77 };
    for (const raw of [before, { ...before, sales: [] }, { ...before, qty: 5, sales }]) {
      const sold = parseSold([raw]);
      expect(sold[0].parts).toBeUndefined(); expect(groupOrders(FILLS, sold).map((o) => o.pnl)).toEqual([4.77, null]); expect(ordersOf(ROWS, sold).map((o) => o.pnl)).toEqual([null, 4.77]);
    }
  });
});

// ---------------------------------------------------------------- R7-APP-4: the morning of a split, the engine not running
const NV: [string, number, number][] = [["NVDA", 3, 154.21], ["KO", 6, 71.04]];
const SPLIT = parseBook({ run_id: 7, session: "2026-12-08", mtm: { ts: "2026-12-08T21:00:07Z", cash: 9_000, invested: 976.84, equity: 9_976.84, equity_reported: 9_976.84, prev_close_equity: 9_970 },
  positions: NV.map(([symbol, qty, mark]) => ({ rule: "trend_momentum", symbol, qty, avg_cost: mark, mark, last: mark, opened_session: "2026-11-18", dividends: 0 })), exposure: null, reconciled: null }, 7);
const marksAt = (now: number, nvda: number) => ({ at: now - 4_000, by: { NVDA: { qty: 3, price: nvda, prevClose: 154.21 }, KO: { qty: 6, price: 71.5, prevClose: 71.04 } } });

describe("R7-APP-4: prices after a split are not used with the shares from before it", () => {
  it.each([["4 for 1", 38.3], ["2 for 1", 78.9], ["3 for 2", 101.9], ["1 for 2", 310]])("%s: the page keeps the last close", (_n, px) => {
    const now = Date.parse("2026-12-09T15:00:00Z"), o = emptyOverview(run);
    expect(liveBook(SPLIT, marksAt(now, px), o, now)).toBeNull();
    const p = potLive(run, o, SPLIT, null, marksAt(now, px), new Date(now));
    expect([p.pot, p.fresh]).toEqual([9_976.84, { kind: "close", session: "2026-12-08" }]);
  });
  it("a hard day is no split: 25% down and 40% up stay live", () => {
    const now = Date.parse("2026-12-09T15:00:00Z");
    for (const px of [154.21 * 0.75, 154.21 * 1.4]) expect(liveBook(SPLIT, marksAt(now, px), emptyOverview(run), now)?.pot).toBeCloseTo(9_976.84 + 3 * (px - 154.21) + 6 * 0.46, 6);
  });
  it("before the open the estimate leaves that stock at its close", () => {
    const now = Date.parse("2026-12-09T13:00:00Z"), print = (price: number) => ({ price, at: now - 60_000 });
    const v = extendedView(SPLIT, { at: now, window: "pre", delayed: false, by: { NVDA: print(38.3), KO: print(71.54) } }, now);
    expect(v).toMatchObject({ state: "ok", delta: expect.closeTo(3, 6), traded: 1, held: 2 });
  });
});

// ---------------------------------------------------------------- remarks
it("remark: one share of 400 sold is said; a split is not", () => {
  at("2026-12-09T18:00:00Z");
  const book = { ...SPLIT, positions: [{ ...SPLIT.positions[1], qty: 400, avgCost: 70 }] };
  const row = (qty: number, avg_cost: number) => ({ ts: "2026-12-09T17:59:00Z", cash: 1, positions: {}, equity_venue: 9_980, equity_shadow: 9_980, multi_day: { v: 1, settling: [], invested: 9_000, positions: [{ rule: "trend_momentum", symbol: "KO", qty, mark: 71, avg_cost }] } }) as never;
  expect(heldBook(book, row(399, 70)).now?.resized).toEqual(["KO"]);
  expect(heldBook(book, row(401, 70.01)).now?.resized).toEqual(["KO"]);
  const after = heldBook(book, row(1600, 17.5));
  expect(after.now?.resized ?? []).toEqual([]); expect(after.positions[0]).toMatchObject({ qty: 1600, mark: 17.76 });
});

it("remark: a decision's sheet says that its orders went out once they were filled", () => {
  const order = (state: string) => ({ symbol: "NEE", action: "buy", sharesNow: 0, sharesTarget: 6, why: null, state });
  const said = (...states: string[]) => sheetOf({ kind: "plan", ts: "2026-12-30T03:00:00Z", p: { rule: "trend_momentum", decidedAfter: "2026-12-29", fillsAt: "2026-12-30", decidedAt: "2026-12-30T03:00:00Z", orders: states.map(order), sellSoon: [], sized: true, note: null } as unknown as Plan }, new Date("2026-12-30T20:52:00Z")).text[0].t;
  expect(said("filled", "canceled")).toContain("its orders went out at the close of Wed 30 Dec."); expect(said("filled", "working")).toContain("its orders go out at the close"); expect(said("planned")).toContain("its orders go out at the close");
});
