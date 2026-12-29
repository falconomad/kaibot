// Audit loop, round 7, on the phones (the web's: apps/web/src/auditloop7.dom.test.tsx).
import { act, screen, waitFor } from "@testing-library/react-native";
import { parseBook, parseSeries } from "@kaibot/shared/book";
import type { Overview } from "@kaibot/shared/types";
import { ActivityScreen } from "../activity/ActivityScreen";
import { Held } from "../Held";
import { HomeScreen } from "../home/HomeScreen";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { RunProvider } from "../run";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

const { __route } = jest.requireMock("expo-router");
const mockNet = { answers: {} as Record<string, unknown>, asked: [] as string[] };
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: (_t, k: string) => (k in mockNet.answers ? async () => { mockNet.asked.push(k); return mockNet.answers[k]; } : () => new Promise(() => {})) }) }));
const at = (iso: string) => jest.useFakeTimers({ now: new Date(iso), doNotFake: ["nextTick", "setImmediate", "queueMicrotask", "setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
beforeEach(() => { localStorage.clear(); __route.params = {}; __route.path = "/"; mockNet.answers = {}; mockNet.asked = []; });
afterEach(() => { jest.useRealTimers(); });

// the auditor's run (w-1230mid, w-1230pm)
const run = { ...RUN, amount_usd: 10_000, started_on: "2026-12-28" } as typeof RUN;
const CLOSES: [string, number, number][] = [["2026-12-28", 9_999.43, 0.002], ["2026-12-29", 9_995.46, -0.001], ["2026-12-30", 9_988.75, 0.004]];
const bookAt = (n: number) => { const [session, eq] = CLOSES[n - 1]; return parseBook({ run_id: run.id, session, mtm: { ts: `${session}T21:00:07Z`, cash: eq / 2, invested: eq / 2, equity: eq, equity_reported: eq, start_equity: CLOSES[n - 2]?.[1] ?? 10_000, prev_close_equity: CLOSES[n - 2]?.[1] ?? 10_000, dividends_to_date: 0 },
  positions: [{ rule: "trend_momentum", symbol: "KO", qty: 10, avg_cost: 70, mark: 70, last: 70, opened_session: "2026-12-28", dividends: 0, stop: null, exit: "target_list" }], exposure: { gross: 0.5, by_rule: [] }, reconciled: null }, run.id); };
const seriesAt = (n: number) => parseSeries(CLOSES.slice(0, n).map(([session, close_equity]) => ({ session, close_equity, marked: true, gross: 0.5 })));
const overAt = (n: number): Overview => ({ ...overview(), run, ledger: null, daily: CLOSES.slice(0, n).map(([session, , spy_ret]) => ({ session, pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret, trades: 0 }) as never) });
const booked = (n: number) => { mockNet.answers = { runs: [run], overview: overAt(n), book: bookAt(n), equitySeries: seriesAt(n), chapters: [], health: { now: new Date().toISOString(), heartbeat: [], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }; };

test.each([["one close", 2], ["two closes", 1]])("R7-APP-1: Home stays open over %s: the pot, all time and today are of one moment", async (_n, from) => {
  at("2026-12-30T18:00:00Z"); booked(from);
  const p = await draw(<RunProvider><Held><HomeScreen /></Held></RunProvider>, { seeds: [{ key: ["runs"], data: [run] }, { key: ["overview", run.id], data: overAt(from) }, { key: ["book", run.id], data: bookAt(from) }, { key: ["equity_series", run.id], data: seriesAt(from) }] });
  await waitFor(() => expect(screen.getByTestId("pot")).toBeTruthy(), { timeout: 4_000 });
  jest.setSystemTime(new Date("2026-12-30T21:06:00Z")); booked(3); mockNet.asked = [];
  await act(async () => { await p.qc.refetchQueries({ queryKey: ["book", run.id] }); }); // the frame's own five minutes
  await waitFor(() => expect(screen.getByTestId("pot")).toHaveTextContent("$9,988.75"));
  expect(screen.getAllByText(/−\$11\.25/).length).toBeGreaterThan(0); expect(screen.getAllByText(/−\$6\.71/).length).toBeGreaterThan(0); expect(screen.queryByText(/−\$10\.68|−\$4\.54/)).toBeNull();
  expect(mockNet.asked.filter((k) => k === "equitySeries")).toHaveLength(1);
});

const ID = (d: string) => `kb3-trend_momentum-JPM-${d}-sell-1`;
const JPM = { rule: "trend_momentum", symbol: "JPM", opened_session: "2026-11-18", closed_session: "2026-12-10", qty: 2, avg_cost: 230.263, exit_px: 229.434999, pnl_usd: -1.66, dividends: 3, days_held: 22, reason: "rank",
  sales: [{ coid: ID("20261209"), session: "2026-12-09", qty: 1, pnl_usd: -3.43 }, { coid: ID("20261210"), session: "2026-12-10", qty: 1, pnl_usd: 1.77 }] };
const fill = (d: string, px: number) => ({ kind: "fill", ts: `${d}T20:51:07Z`, filled_at: `${d}T20:50:00Z`, side: "sell", qty: 1, venue_px: px, shadow_px: null, fees: null, tag: null, symbol: "JPM", strategy: "trend_momentum", trade_id: null, exit_reason: "rank", pnl_usd: null, source: "multi_day", coid: ID(d.replace(/-/g, "")) });

test("R7-APP-2: a stock sold in parts: Closed has all of it, Activity each sale's own figure", async () => {
  at("2026-12-10T22:00:00Z");
  const o = { ...overview(), run, ledger: null }, seeds = [{ key: ["book", run.id], data: { ...bookAt(1), session: "2026-12-10" } }, { key: ["equity_series", run.id], data: [] }, { key: ["trades", run.id, 0], data: { rows: [], total: 0 } }, { key: ["md-plan", run.id], data: null },
    ...[50, 200].map((n) => ({ key: ["md-sold", run.id, n], data: [JPM] })), { key: ["health"], data: { events: [], heartbeat: [], pending_commands: [] } }, { key: ["tape", run.id], data: { pages: [[fill("2026-12-10", 232.03233), fill("2026-12-09", 226.837669)]], pageParams: [undefined] } }];
  __route.params = { show: "closed" };
  const p = await draw(<PortfolioScreen />, { frame: makeFrame(o, run), seeds });
  expect(screen.getAllByText(/2 shares · \$3\.00 of it dividends/).length).toBeGreaterThan(0); expect(screen.getAllByText(/\+\$1\.34/).length).toBeGreaterThan(0);
  await p.unmount(); __route.params = {};
  await draw(<ActivityScreen />, { frame: makeFrame(o, run), seeds });
  expect(screen.getAllByText(/−\$1\.93/).length).toBeGreaterThan(0); expect(screen.getAllByText(/\+\$3\.27/).length).toBeGreaterThan(0);
});
