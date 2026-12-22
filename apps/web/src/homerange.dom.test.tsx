// @vitest-environment jsdom
// S7-16 (#1653): the pot's changes in dollars and per cent; a range chosen on the chart puts that range's change in
// place of today's, so the buttons show a result and not only another line.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { parseBook, parseSeries } from "./lib/book";
import { Live, loadLow } from "./pages/Home";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
await loadLow(); // Home's second file, as on a page that has settled

vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: () => never }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

// ten closes: 95,000 rising by 100 a day to 95,900
const DAYS = ["2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-16"];
const LAST = DAYS.at(-1)!;
const run = paperRun({ id: 7, amount_usd: 95000 });
const BOOK = parseBook({ run_id: 7, session: LAST,
  mtm: { ts: "2026-11-16T21:05:00Z", at_close: true, cash: 92000, invested: 3900, equity: 95900, equity_reported: 95900,
    start_equity: 95000, prev_close_equity: 95800, open_equity: null, dividends_to_date: 0 },
  positions: [], exposure: { gross: 0.04, overnight: 0.04, cap: null, by_rule: [], market_filter: [] },
  reconciled: { ok: true, ts: "2026-11-16T21:06:00Z", positions: {}, cash_diff: 0 } }, 7);
const SERIES = parseSeries(DAYS.map((d, i) => ({ session: d, close_equity: 95000 + 100 * i, marked: true })));
const overview: Overview = { ...emptyOverview(run),
  daily: DAYS.map((d) => ({ session: d, pnl: 100, pnl_venue: 100, pnl_shadow: 100, spy_ret: 0, trades: 0 })),
  heartbeat: [{ process: "engine", ts: "2026-11-17T02:00:00Z", detail: { state: "market_closed" } }] };
const seeds = [{ key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: SERIES }];
const change = () => (document.querySelector(".home-change")?.textContent ?? "").replace(/\s+/g, " ");

beforeEach(() => { vi.useFakeTimers({ now: new Date("2026-11-17T02:00:00Z"), toFake: ["Date"] }); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

describe("S7-16: the pot's change in dollars and per cent", () => {
  it("all time and the day each carry their per cent; 1W shows the week's change instead of the day's", async () => {
    await mount(<Live />, { ctx: ctxFor(run, { overview }), seeds });
    expect(change()).toContain("+$900.00 all time (+0.95%)");
    expect(change()).toMatch(/\+\$100\.00 (today|on [^()]+) \(\+0\.10%\)/);
    const w = [...document.querySelectorAll<HTMLButtonElement>(".range button")].find((b) => b.textContent === "1W")!;
    await act(async () => { w.click(); });
    // the chart's 1W shows the last six closes: from 95,400 to 95,900
    expect(change()).toContain("+$500.00 past week (+0.52%)");
    expect(change()).not.toMatch(/today|on Mon/);
    expect(document.querySelector(".range .range-result")?.textContent).toBe("+$500.00 (+0.52%)");
  });
});
