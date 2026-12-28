// Audit loop, round 6, on the phones, with the second correction of R5-APP-1 (the web's: apps/web/src/auditloop6.dom.test.tsx, heldbook.dom.test.tsx).
import { screen } from "@testing-library/react-native";
import { parseBook, parseSeries } from "@kaibot/shared/book";
import { ActivityScreen } from "../activity/ActivityScreen";
import { HomeScreen } from "../home/HomeScreen";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: new Proxy({ health: jest.fn() } as Record<string, unknown>, { get: (o, k: string) => o[k] ?? never }), optionalRpc: jest.fn(async () => null) }; });
beforeEach(() => { localStorage.clear(); __route.params = {}; });
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });
const at = (iso: string) => jest.useFakeTimers({ now: new Date(iso), doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] });

// two stocks at the close of Tue 15 Dec; on Wed 16 Dec the weekly orders sell one or both and buy LLY
const HELD: [string, number, number, number][] = [["NVDA", 3, 148.74, 162.36], ["KO", 6, 71.46, 71.04]];
const pos = (l: typeof HELD) => l.map(([symbol, qty, avg_cost, mark]) => ({ rule: "trend_momentum", symbol, qty, avg_cost, mark, last: mark, opened_session: "2026-12-09", dividends: 0, stop: null, stop_state: "none_by_design" }));
const BOOK = parseBook({ run_id: 7, session: "2026-12-15", mtm: { ts: "2026-12-15T21:05:00Z", cash: 9086.68, invested: 913.32, equity: 10_000, equity_reported: 10_000, start_equity: 10_000, prev_close_equity: 10_000, dividends_to_date: 0 }, positions: pos(HELD), exposure: { gross: 0.09, by_rule: [] }, reconciled: null }, 7);
const row = (l: typeof HELD) => { const invested = l.reduce((a, [, q, , m]) => a + q * m, 0); return { ts: "2026-12-16T20:58:00Z", cash: 10_010 - invested, positions: {}, equity_venue: 10_010, equity_shadow: 10_010, multi_day: { v: 1, cash_ledger: 10_010 - invested, invested, settling: [], positions: pos(l) } }; };
const run = { ...RUN, amount_usd: 10_000 } as typeof RUN;
const seeds = [{ key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: parseSeries([{ session: "2026-12-15", close_equity: 10_000, marked: true }]) }, { key: ["trades", 7, 0], data: { rows: [], total: 0 } }, { key: ["md-sold", 7, 50], data: { rows: [] } }];

const SOLD2 = "NVDA and KO were sold today; the result is booked after the close.", GOT = "LLY is new today; what is still held shows here after the close.";
test.each([["one swapped", [HELD[0], ["LLY", 1, 810, 812]] as typeof HELD, 2, "$1,299.08", "13% invested, 87% cash", `KO was sold today; the result is booked after the close. ${GOT}`],
  ["everything swapped", [["LLY", 1, 810, 812]] as typeof HELD, 1, "$812.00", "8% invested, 92% cash", `${SOLD2} ${GOT}`]])("R5-APP-1: %s: Home and Portfolio give what is held now, and name what has no row yet", async (_n, now, n, usd, share, words) => {
  at("2026-12-16T20:58:20Z");
  const o = { ...overview(), run, daily: [], ledger: row(now) };
  const home = await draw(<HomeScreen />, { frame: makeFrame(o, run), seeds });
  expect(screen.getByTestId("pot")).toHaveTextContent("$10,010.00"); expect(screen.getByText(new RegExp(share))).toBeTruthy();
  expect(screen.getByText(`Holding ${n}`)).toBeTruthy(); expect(screen.getByText(words)).toBeTruthy(); expect(screen.queryByText(/No stocks/)).toBeNull();
  await home.unmount();
  await draw(<PortfolioScreen />, { frame: makeFrame(o, run), seeds });
  expect(screen.getByTestId("count")).toHaveTextContent(`${n} open · ${usd} invested`); expect(screen.getByText(new RegExp(words.replace(/[.]/g, "\\.")))).toBeTruthy(); expect(screen.queryByText(/No stocks/)).toBeNull();
});

test.each([["a stock it may buy", ["NEE"], "Sell none · may buy NEE · orders at the close of Wed 30 Dec"], ["nothing", [], "Nothing to sell or buy · sizes may be adjusted at the close of Wed 30 Dec"]])("R6-APP-1: a decision that names %s stands in Activity from the evening it is taken", async (_n, buy, line) => {
  at("2026-12-30T10:00:00Z");
  const o = { ...overview(), run }, plan = { rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-12-29", decided_at: "2026-12-30T03:00:00Z", fills_at_close_of: "2026-12-30", decides: true, sell: [], buy_candidates: buy, orders: [], note: "sized at 09:00 ET on the fill session" }] };
  await draw(<ActivityScreen />, { frame: makeFrame(o, run), seeds: [{ key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }, { key: ["md-plan", 7], data: plan }, { key: ["health"], data: { events: [], heartbeat: [], pending_commands: [] } }] });
  expect(screen.getByText(line)).toBeTruthy();
});
