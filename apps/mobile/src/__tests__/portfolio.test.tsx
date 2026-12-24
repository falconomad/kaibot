// Portfolio, the stock sheet and the trade page, drawn from the server's answers as the app draws them.
import { act, fireEvent, screen, within } from "@testing-library/react-native";
import { State } from "react-native-gesture-handler";
import { fireGestureHandler, getByGestureTestId } from "react-native-gesture-handler/jest-utils";
import * as expoRouter from "expo-router";
import { parseBook } from "@kaibot/shared/book";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { TradeScreen } from "../trade/TradeScreen";
import { RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

jest.mock("../webapi", () => {
  const fns: Record<string, jest.Mock> = {};
  return { optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: (_, k: string) => (fns[k] ??= jest.fn(() => new Promise(() => {}))) }) };
});
const { router } = expoRouter, route = (expoRouter as unknown as { __route: { params: Record<string, string> } }).__route;
beforeEach(() => { jest.useFakeTimers({ now: new Date("2026-12-12T15:00:00Z"), doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] }); route.params = {}; (router.push as jest.Mock).mockClear(); });
afterEach(() => { jest.useRealTimers(); });

const pos = (symbol: string, qty: number, cost: number, mark: number, more = {}) => ({ rule: "trend_momentum", symbol, qty, avg_cost: cost, last: mark, mark, opened_session: "2026-12-04", dividends: 0, sector: "XLK", stop: null, exit: "target_list", sell_when: [], ...more });
const book = (positions: unknown[], invested = 5600) => parseBook({ run_id: RUN.id, session: "2026-12-11", mtm: { ts: "2026-12-11T21:00:00Z", at_close: true, cash: 90000, invested, equity: 95600, equity_reported: 95600, start_equity: 95000, prev_close_equity: 95500, dividends_to_date: 0 },
  positions, exposure: { gross: 0.06, overnight: 0.06, cap: null, by_rule: [] }, reconciled: { ok: true, ts: "2026-12-11T21:05:00Z", positions: {}, cash_diff: 0 } });
const HELD = [pos("NVDA", 20, 150, 180), pos("XOM", 20, 110, 100, { sector: "XLE" })];
const at = (data: unknown) => [{ key: ["book", RUN.id], data }];
const trade = (over = {}) => ({ id: 7, run_id: 1, signal_id: 1, strategy: "dip_reversal", symbol: "LLY", qty: 5, entry_ts: "2026-12-10T15:16:00Z", exit_ts: "2026-12-10T19:16:00Z", entry_px: 164.37, exit_px: 166.34, stop_px: 154.51, target_px: 184.09,
  pnl_usd: 50, risk_usd: 50, exit_reason: "target", features: { z: -2.4131 }, verdict: null, ...over });

test("the holdings with their figures, biggest first; the sort puts the best result first", async () => {
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book([...HELD].reverse())) });
  expect(screen.getByTestId("count")).toHaveTextContent("2 open · $5,600.00 invested");
  const rows = () => screen.getAllByRole("button", { name: /shares/ }).map((r) => String(r.props.accessibilityLabel).split(",")[0]);
  expect(rows()).toEqual(["NVIDIA", "Exxonmobil"]);
  expect(screen.getByRole("button", { name: /^NVIDIA, \$3,600\.00, \+\$600\.00, NVDA · 20 shares/ })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Sort by, Value" }));
  await fireEvent.press(screen.getByRole("button", { name: "Since bought" }));
  expect(rows()).toEqual(["NVIDIA", "Exxonmobil"]);
  expect(screen.queryByTestId("book-checks")).toBeNull(); // all is well: Safety says so, Portfolio does not repeat it
});
test("under the ring: a Custom run's own limits; none is named before its profile is read", async () => {
  const profile = { id: 4, kind: "custom", name: "Mine", current: { settings: { max_name_pct: 25, max_sector_pct: false }, effective: {}, nets_off: [], market_filter_off: false } };
  (jest.requireMock("../webapi").optionalRpc as jest.Mock).mockImplementationOnce(() => new Promise(() => {}));
  const first = await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book(HELD)) });
  expect(screen.getByText(/^Largest sector: /)).toHaveTextContent(/^Largest sector: [^·]+% · Largest stock: NVDA [\d.]+%$/);
  await first.unmount();
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: [...at(book(HELD)), { key: ["runProfile", RUN.id], data: { run_id: RUN.id, profile } }] });
  expect(screen.getByText(/^Largest sector: /)).toHaveTextContent(/%, its limit is off · Largest stock: NVDA [\d.]+% of 25% allowed$/);
});
test("the ring: one sentence for the picture; a chip shows one sector, its share and its companies; again shows all", async () => {
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book(HELD)) });
  const picture = screen.getByTestId("ring-picture").props.accessibilityLabel as string;
  expect(picture).toMatch(/^The pot by sector: 6% invested, \$5,600\.00\. Technology 4%, Energy 2%, Cash \d+%\.$/);
  await fireEvent.press(screen.getByRole("button", { name: /^Energy/ }));
  expect(screen.queryByRole("button", { name: /^NVIDIA,/ })).toBeNull(); expect(screen.getByRole("button", { name: /^Exxonmobil,/ })).toBeTruthy();
  expect(within(screen.getByTestId("ring-picture")).getByText("$2,000.00")).toBeTruthy();
  expect(screen.getByTestId("ring-tiles", { includeHiddenElements: true })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: /^Energy/ }));
  expect(screen.getByRole("button", { name: /^NVIDIA,/ })).toBeTruthy(); expect(screen.queryByTestId("ring-tiles", { includeHiddenElements: true })).toBeNull();
});
test("a finger on the ring picks the slice under it, and the middle clears", async () => {
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book([pos("NVDA", 500, 150, 180)])) });
  const tap = getByGestureTestId("ring-tap");
  await act(async () => { fireGestureHandler(tap, [{ state: State.BEGAN, x: 228, y: 110 }, { state: State.ACTIVE, x: 228, y: 110 }, { state: State.END, x: 228, y: 110 }]); });
  expect(within(screen.getByTestId("ring-picture")).getByText("Technology")).toBeTruthy();
  await act(async () => { fireGestureHandler(getByGestureTestId("ring-drag"), [{ state: State.BEGAN, x: 228, y: 110 }, { state: State.ACTIVE, x: 228, y: 110 }, { state: State.ACTIVE, x: 116, y: 32 }, { state: State.END, x: 116, y: 32 }]); });
  expect(within(screen.getByTestId("ring-picture")).getByText("Cash")).toBeTruthy();
  await act(async () => { fireGestureHandler(getByGestureTestId("ring-tap"), [{ state: State.BEGAN, x: 130, y: 130 }, { state: State.ACTIVE, x: 130, y: 130 }, { state: State.END, x: 130, y: 130 }]); });
  expect(within(screen.getByTestId("ring-picture")).getByText("Invested")).toBeTruthy();
});
test("a row opens the stock's sheet; next goes on; its orders are on Activity", async () => {
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book(HELD)) });
  await fireEvent.press(screen.getByRole("button", { name: /^NVIDIA,/ }));
  const sheet = within(screen.getByTestId("stock-sheet"));
  expect(sheet.getByText("$3,600.00")).toBeTruthy(); expect(sheet.getByLabelText("Bought at $150.00, at the close $180.00")).toBeTruthy();
  await fireEvent.press(sheet.getByRole("button", { name: /^More about the holding/ }));
  expect(sheet.getByText("Safety stop at the broker")).toBeTruthy(); expect(sheet.getByText(/none by design/)).toBeTruthy();
  await fireEvent.press(sheet.getByRole("button", { name: "Next: XOM" }));
  await fireEvent.press(within(screen.getByTestId("stock-sheet")).getByRole("button", { name: "Orders for XOM" }));
  expect(router.push).toHaveBeenCalledWith("/activity?symbol=XOM");
});
test("a stop that is missing is in the sheet's first facts, never folded away", async () => {
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book([pos("NVDA", 20, 150, 180, { exit: "broker_stop" })])) });
  expect(screen.getByLabelText(/^Safety stops: Problem: .*NVDA missing/)).toBeTruthy(); expect(screen.queryByLabelText(/^Books:/)).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: /^NVIDIA,/ }));
  expect(within(screen.getByTestId("stock-sheet")).getByText(/places it again$/)).toBeTruthy();
});
test("loading, failed and empty: never '0 open' for a book that was not read", async () => {
  const a = await draw(<PortfolioScreen />, { frame: makeFrame() });
  expect(screen.getByLabelText("Loading Holdings")).toBeTruthy(); expect(screen.queryByText(/0 open/)).toBeNull();
  await a.unmount();
  (api.book as jest.Mock).mockRejectedValueOnce(new Error("permission denied"));
  const b = await draw(<PortfolioScreen />, { frame: makeFrame() });
  expect(await screen.findByText("The stocks in the pot couldn't load.")).toBeTruthy(); expect(screen.queryByText(/0 open/)).toBeNull();
  await b.unmount();
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book([], 0)) });
  expect(screen.getByTestId("count")).toHaveTextContent("0 open at the last close");
  // money in stocks beside an empty list is a list that was not read
  await screen.unmount(); await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: at(book([])) });
  expect(screen.queryByText(/0 open/)).toBeNull();
});
test("Closed: the sold holdings and the trades; a trade's sheet leads to its page", async () => {
  route.params = { show: "closed" };
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: [...at(book(HELD)), { key: ["trades", RUN.id, 0], data: { total: 1, rows: [trade()] } }, { key: ["md-sold", RUN.id, 50], data: [{ rule: "trend_momentum", symbol: "PFE", qty: 10, avg_cost: 20, exit_px: 22, opened_session: "2026-12-01", closed_session: "2026-12-09", pnl_usd: 20, reason: "rank" }] }] });
  expect(screen.getByRole("tab", { name: "Closed" }).props.accessibilityState.selected).toBe(true);
  // one page: no pager
  expect(screen.queryByText(/page 1 of 1/)).toBeNull(); expect(screen.getByLabelText(/^Pfizer, \+\$20\.00/)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: /^Eli Lilly, \+\$50\.00, \+1\.0R/ }));
  await fireEvent.press(screen.getByRole("button", { name: "Full trade details" }));
  expect(router.push).toHaveBeenCalledWith("/positions/7");
});

const detail = (over = {}) => ({ trade: trade(), run: RUN, gate: { checks: { kill_switch: { state: "pass", actual: false, limit: false }, quote_age_s: { state: "fail", actual: 9, limit: 5 } }, qty: 5, binding: "position_pct" }, room: null, fills: [], ...over });
test("the trade page: result, prices, and the part named in the address stands open", async () => {
  route.params = { id: "7", tab: "gate" };
  await draw(<TradeScreen />, { frame: makeFrame(), seeds: [{ key: ["trade", "7"], data: detail() }] });
  expect(screen.getByLabelText("+$50.00")).toBeTruthy(); expect(screen.getByLabelText("Shares: 5")).toBeTruthy();
  expect(screen.getByLabelText("Entry $164.37, stop $154.51, target $184.09, exit $166.34")).toBeTruthy();
  expect(screen.getByLabelText(/Result ✕ fail, Actual 9, Limit 5$/)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: /^What the rule saw/ }));
  expect(screen.getByText("-2.413")).toBeTruthy();
});
test("the transcript: model text is only text, a citation outside the pack is marked, a bad address is no link", async () => {
  route.params = { id: "7", tab: "room" };
  const room = { status: "done", verdict: "veto", error: null, rules_only: null, latency_ms: 1000, cost_usd: 0.01, evidence: { items: [{ id: "n1", headline: "<b>Bold</b> claim", url: "javascript:alert(1)", source: "Desk", published_at: "2026-12-10T12:00:00Z" }] },
    proposer: { thesis: "<script>x</script>", cause: "earnings", evidence: [{ id: "zz" }] }, critic: null, judge: null, counterfactual: null };
  await draw(<TradeScreen />, { frame: makeFrame(), seeds: [{ key: ["trade", "7"], data: detail({ room }) }] });
  expect(screen.getByText("<script>x</script>")).toBeTruthy(); expect(screen.getByText("unverified")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText(/^Show Evidence pack/));
  expect(screen.getByText("<b>Bold</b> claim")).toBeTruthy(); expect(screen.queryByRole("link", { name: /Bold/ })).toBeNull();
});
test("a trade that is not there, and one that cannot load", async () => {
  route.params = { id: "9" };
  const a = await draw(<TradeScreen />, { frame: makeFrame(), seeds: [{ key: ["trade", "9"], data: null }] });
  expect(screen.getByText(/^Trade not found/)).toBeTruthy();
  await a.unmount();
  (api.trade as jest.Mock).mockRejectedValueOnce(new Error("x"));
  await draw(<TradeScreen />, { frame: makeFrame() });
  expect(await screen.findByText("This trade couldn't load.")).toBeTruthy();
});
