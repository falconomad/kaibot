// @vitest-environment jsdom
// P7-1 / S7-5 (#1632, #1645): Home draws the pot from the overview, the book and the pot line; it never waits for, nor
// asks for, the 500 trade rows of a paper run. A replay still lists its last day's trades, in its own card.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { parseBook, parseSeries } from "./lib/book";
import { Live } from "./pages/Live";
import { ctxFor, emptyOverview, paperRun, replayRun } from "./pages/testkit";

const asked = vi.hoisted(() => ({ calls: [] as string[] }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (...a: unknown[]) => { asked.calls.push(String(k)); void a; return never(); } }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const SESSION = "2026-11-18";
const BOOK = parseBook({ run_id: 7, session: SESSION,
  mtm: { ts: "2026-11-18T21:05:00Z", at_close: true, cash: 91784.86, invested: 3212.4, equity: 94997.26, equity_reported: 94997.26,
    start_equity: 95000, prev_close_equity: 95000, open_equity: null, dividends_to_date: 0 },
  positions: [], exposure: { gross: 0, overnight: 0, cap: null, by_rule: [], market_filter: [] },
  reconciled: { ok: true, ts: "2026-11-18T21:06:00Z", positions: {}, cash_diff: 0 } }, 7);
const SERIES = parseSeries([{ session: "2026-11-17", close_equity: 95000, marked: true }, { session: SESSION, close_equity: 94997.26, marked: true }]);
const daily = [{ session: "2026-11-17", pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0, trades: 0 },
  { session: SESSION, pnl: -2.74, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0, trades: 1 }];
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");

beforeEach(() => { asked.calls = []; });
afterEach(async () => { await unmount(); });

describe("Home's first figures do not wait for kb_trades", () => {
  it("a paper run shows its pot with no trades answer, and never asks for the trades", async () => {
    const run = paperRun({ id: 7, amount_usd: 95000, status: "ended" });
    const overview: Overview = { ...emptyOverview(run), daily };
    await mount(<Live />, { ctx: ctxFor(run, { overview }), seeds: [{ key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: SERIES }] });
    expect(page()).toContain("$94,997.26");
    expect(asked.calls).not.toContain("trades");
  });

  it("a paper run still waits for its book and pot line (asked beside the overview), so the hero never changes source", async () => {
    const run = paperRun({ id: 7, amount_usd: 95000, status: "ended" });
    await mount(<Live />, { ctx: ctxFor(run, { overview: { ...emptyOverview(run), daily } }), seeds: [{ key: ["book", 7], data: BOOK }] });
    expect(page()).not.toContain("$94,997.26");
    expect(document.querySelector(".sk")).not.toBeNull();
  });

  it("a replay shows its pot at once and its trades card loads on its own", async () => {
    const run = replayRun({ id: 9, amount_usd: 95000 });
    await mount(<Live />, { ctx: ctxFor(run, { overview: { ...emptyOverview(run), daily } }) });
    expect(page()).toContain("Pot at the end of the replay");
    expect(page()).toContain("Trades on");
    expect(asked.calls).toContain("trades");
  });
});
