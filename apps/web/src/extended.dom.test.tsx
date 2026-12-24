// @vitest-environment jsdom
// #1070: the extended-hours price on Home and Positions, mounted in jsdom with the clock in the test's hands and
// /api/extended replaced by a stub.
// - Each session gets its own label and ET time: Pre-market, After hours, Overnight.
// - It never changes the booked value: the pot, the all-time figure and each row's value stay at the last close.
// - Hidden during the regular session (and nothing is asked) and on the weekend.
// - No extended print since the close: "No extended-hours trades yet".
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { parseBook, parseSeries } from "./lib/book";
import type { ExtAnswer } from "./lib/extended";
import { Live, loadLow } from "./pages/Home";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
await loadLow(); // Home's second file, as on a page that has settled

const asked = vi.hoisted(() => ({ extended: vi.fn<() => Promise<unknown>>() }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (k === "extended" ? asked.extended : k === "prices" ? () => () => {} : never) }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const SESSION = "2026-12-07"; // Monday
const pos = (symbol: string, qty: number, mark: number) =>
  ({ rule: "trend_momentum", symbol, qty, avg_cost: 160.59, mark, last: mark, opened_session: SESSION, dividends: 0, stop: null, stop_state: "none_by_design", exit: "target_list" });
const BOOK = parseBook({ run_id: 7, session: SESSION,
  mtm: { ts: "2026-12-07T21:05:00Z", at_close: true, cash: 91784.86, invested: 3212.4, equity: 94997.26, equity_reported: 94997.26,
    start_equity: 95000, prev_close_equity: 95000, open_equity: null, dividends_to_date: 0 },
  positions: [pos("XOM", 20, 160.62)], exposure: { gross: 0.03, overnight: 0.03, cap: null, by_rule: [], market_filter: [] },
  reconciled: { ok: true, ts: "2026-12-07T21:06:00Z", positions: {}, cash_diff: 0 } }, 7);
const SERIES = parseSeries([{ session: "2026-12-04", close_equity: 95000, marked: true }, { session: SESSION, close_equity: 94997.26, marked: true }]);
const run = paperRun({ id: 7, amount_usd: 95000 });
const overview = (): Overview => ({ ...emptyOverview(run),
  daily: [{ session: "2026-12-04", pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0, trades: 0 }, { session: SESSION, pnl: -2.74, pnl_venue: -2.74, pnl_shadow: -2.74, spy_ret: 0, trades: 0 }],
  heartbeat: [{ process: "engine", ts: "2026-12-07T21:10:00Z", detail: { state: "market_closed" } }] });
const seeds = [{ key: ["trades-all", 7], data: { total: 0, rows: [] } }, { key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: SERIES },
  { key: ["md-plan", 7], data: null }, { key: ["health"], data: { events: [] } }];

const answer = (price: number | null, at: string, delayed = false) => async (): Promise<ExtAnswer> =>
  ({ at: Date.now(), window: "overnight", delayed, by: price === null ? {} : { XOM: { price, at: Date.parse(at) } } });
const start = async (now: string, page = <Live />) => {
  vi.useFakeTimers({ now: new Date(now), toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  await mount(page, { ctx: ctxFor(run, { overview: overview() }), seeds });
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
};
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const ext = () => document.querySelector("[data-testid=ext-pot]")?.textContent?.replace(/\s+/g, " ") ?? null;

beforeEach(() => { asked.extended.mockReset(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

describe("each session has its own label and time", () => {
  it.each([
    ["Overnight", "2026-12-08T08:12:00Z", "2026-12-08T08:12:00Z", "Overnight · 03:12 ET"],
    ["After hours", "2026-12-07T23:45:00Z", "2026-12-07T23:42:10Z", "After hours · 18:42 ET"],
    ["Pre-market", "2026-12-08T13:06:00Z", "2026-12-08T13:05:00Z", "Pre-market · 08:05 ET"],
  ])("%s", async (_name, now, at, label) => {
    asked.extended.mockImplementation(answer(161.2, at));
    await start(now);
    // 94,997.26 + 20 x (161.20 - 160.62) = 95,008.86
    expect(ext()).toContain(`${label}: pot ≈ $95,008.86 (+0.01% vs last close)`);
    expect(ext()).toContain("Thin trading");
  });

  it("says when the prices are 15 minutes late (the delayed SIP feed)", async () => {
    asked.extended.mockImplementation(answer(161.2, "2026-12-08T08:00:00Z", true));
    await start("2026-12-08T08:20:00Z");
    expect(ext()).toContain("15 min delayed");
  });
});

describe("it never changes the booked value", () => {
  it("Home: the pot and the all-time figure stay at the last close, the estimate is its own line", async () => {
    asked.extended.mockImplementation(answer(170, "2026-12-08T08:12:00Z"));
    await start("2026-12-08T08:12:30Z");
    expect(text()).toContain("Paper pot$94,997.26");
    expect(text()).toContain("−$2.74 all time");
    expect(text()).not.toContain("Paper pot$95,184.86");
    expect(ext()).toContain("pot ≈ $95,184.86");
    expect(document.querySelector(".hero")?.textContent).toBe("$94,997.26");
  });

  it("Positions: the row keeps its booked value, the extended price sits on its own line", async () => {
    asked.extended.mockImplementation(answer(161.2, "2026-12-07T23:42:10Z"));
    await start("2026-12-07T23:45:00Z", <Positions />);
    const row = document.querySelector(".pos-list li")?.textContent?.replace(/\s+/g, " ") ?? "";
    expect(row).toContain("After hours $161.20 (+0.36%)");
    expect(row).toContain("$3,212.40"); // 20 x 160.62, the close
    expect(row).not.toContain("$3,224.00");
    expect(document.querySelector(".sp-more")?.closest(".lc-sub")).toBeTruthy();
  });
});

describe("hidden, or no data", () => {
  it("the regular session: nothing shows and nothing is asked", async () => {
    asked.extended.mockImplementation(answer(161.2, "2026-12-08T17:39:00Z"));
    await start("2026-12-08T17:40:00Z");
    await act(async () => { await vi.advanceTimersByTimeAsync(120_000); });
    expect(asked.extended).not.toHaveBeenCalled();
    expect(ext()).toBeNull();
  });

  it("the weekend: nothing shows and nothing is asked", async () => {
    asked.extended.mockImplementation(answer(161.2, "2026-12-11T23:00:00Z"));
    await start("2026-12-12T17:00:00Z");
    expect(asked.extended).not.toHaveBeenCalled();
    expect(ext()).toBeNull();
  });

  it("no extended print since the close: 'No extended-hours trades yet', and no row line", async () => {
    asked.extended.mockImplementation(answer(null, ""));
    await start("2026-12-07T21:30:00Z");
    expect(ext()).toContain("No extended-hours trades yet");
    await unmount();
    // a print from the regular session (before the close the pot is valued at) is not an extended print
    asked.extended.mockImplementation(answer(160.7, "2026-12-07T20:59:00Z"));
    await mount(<Positions />, { ctx: ctxFor(run, { overview: overview() }), seeds });
    await act(async () => { await vi.advanceTimersByTimeAsync(50); });
    expect(ext()).toContain("No extended-hours trades yet");
    expect(document.querySelector(".ext-row")).toBeNull();
  });

  it("on its way: two grey lines of the longest answer, not read aloud; the answer comes in the same box", async () => {
    const box = () => document.querySelector<HTMLElement>("[data-testid=ext-pot]")!;
    let land: (v: unknown) => void = () => {};
    asked.extended.mockImplementation(() => new Promise((r) => { land = r; }));
    await start("2026-12-08T08:12:00Z");
    expect([box().className, box().getAttribute("aria-hidden"), box().textContent]).toEqual(["ext-pot muted wait", "true", ""]);
    const room = [...box().querySelectorAll("p")].map((p) => p.getAttribute("data-ghost"));
    expect(room[0]).toMatch(/pot ≈ .* of 20 stocks traded$/);
    await act(async () => { land(await answer(161.2, "2026-12-08T08:11:00Z")()); await vi.advanceTimersByTimeAsync(10); });
    expect([box().className, box().getAttribute("aria-hidden")]).toEqual(["ext-pot muted", null]);
    expect([...box().querySelectorAll("p")].map((p) => p.getAttribute("data-ghost"))).toEqual(room);
    expect(box().textContent).toContain("stocks traded");
  });
  it("the function unavailable (a preview, no keys): the line keeps its place and says so", async () => {
    asked.extended.mockImplementation(async () => null);
    await start("2026-12-08T08:12:00Z");
    expect(asked.extended).toHaveBeenCalled();
    expect(ext()).toContain("Extended-hours prices are not available right now");
  });
});
