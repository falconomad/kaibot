// Audit loop, round 5, on the phones (the web's: apps/web/src/auditloop5.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { parseBook, parseSeries } from "@kaibot/shared/book";
import builderCaps from "../../tools/shots/builder_caps.json";
import { SavedRuleScreen } from "../builder/SavedRuleScreen";
import { HomeScreen } from "../home/HomeScreen";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { ResultsScreen } from "../results/ResultsScreen";
import { RulesScreen } from "../rules/RulesScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { optionalRpc } from "../webapi";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: new Proxy({ health: jest.fn() } as Record<string, unknown>, { get: (o, k: string) => o[k] ?? never }), optionalRpc: jest.fn(async () => null) }; });
beforeEach(() => { localStorage.clear(); __route.params = {}; });
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });
const at = (iso: string) => jest.useFakeTimers({ now: new Date(iso), doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] });

// the auditor's run (round 5, f-flat2): five stocks at the close of Wed 16 Dec, all sold on Thu 17 Dec by 11:16 ET
const HELD: [string, number, number, number][] = [["NVDA", 3, 148.74, 162.36], ["KO", 6, 71.46, 71.04], ["GOOGL", 2, 210.27, 211.96], ["AMZN", 2, 190.45, 182.88], ["V", 1, 277.88, 279.08]];
const BOOK = parseBook({ run_id: 7, session: "2026-12-16", mtm: { ts: "2026-12-16T21:05:00Z", at_close: true, cash: 8020.99, invested: 1982.04, equity: 10_003.03, equity_reported: 10_003.03, start_equity: 10_000, prev_close_equity: 10_003.92, dividends_to_date: 0 },
  positions: HELD.map(([symbol, qty, avg_cost, mark]) => ({ rule: "trend_momentum", symbol, qty, avg_cost, mark, last: mark, opened_session: "2026-12-09", dividends: 0, stop: null, exit: "target_list" })),
  exposure: { gross: 0.198, by_rule: [] }, reconciled: { ok: true, ts: "2026-12-16T21:06:00Z", positions: {}, cash_diff: 0 } }, 7);
const OVER = { ...RUN, amount_usd: 10_000, status: "stopped", ended_on: "2026-12-17", end_reason: "stopped by user" } as typeof RUN;
const SOLD = { ts: "2026-12-17T16:16:00Z", cash: 10_003.3, positions: {}, equity_venue: 10_003.3, equity_shadow: 10_003.3, multi_day: { v: 1, cash_ledger: 10_003.3, invested: 0, settling: [], positions: [] } };
const o = { ...overview(), run: OVER, daily: [], ledger: SOLD };
const seeds = [{ key: ["book", 7], data: BOOK }, { key: ["equity_series", 7], data: parseSeries([{ session: "2026-12-15", close_equity: 10_003.92, marked: true }, { session: "2026-12-16", close_equity: 10_003.03, marked: true }]) },
  { key: ["trades", 7, 0], data: { rows: [], total: 0 } }, { key: ["md-sold", 7, 50], data: { rows: [] } }];

test.each([["the same day", "2026-12-17T17:31:00Z", "sold today; the result is booked after the close.", "today"],
  ["with the Mac off since then", "2026-12-20T17:44:00Z", "sold on Thu 17 Dec; the result shows once that day's close is booked.", "on Thu 17 Dec"]])("R5-APP-1: everything was sold, %s: Home and Portfolio say so, with one pot", async (_n, now, words, day) => {
  at(now);
  const home = await draw(<HomeScreen />, { frame: makeFrame(o, OVER), seeds });
  expect(screen.getByTestId("pot")).toHaveTextContent("$10,003.30");
  expect(screen.getByLabelText(`+$0.27 ${day}`)).toBeTruthy(); expect(screen.getByText(/0% invested, 100% cash/)).toBeTruthy();
  expect(screen.getByText("No stocks now")).toBeTruthy(); expect(screen.getByText(`Every stock was ${words}`)).toBeTruthy();
  expect(screen.queryByText(/^Holding \d|NVIDIA/)).toBeNull();
  await home.unmount();
  const open = await draw(<PortfolioScreen />, { frame: makeFrame(o, OVER), seeds });
  expect(screen.getByTestId("count")).toHaveTextContent("0 open");
  expect(screen.getByText(`No stocks now. Every stock was ${words}`)).toBeTruthy(); expect(screen.queryByText(/NVIDIA|Largest sector/)).toBeNull();
  await open.unmount(); __route.params = { show: "closed" };
  await draw(<PortfolioScreen />, { frame: makeFrame(o, OVER), seeds });
  expect(screen.getByText(`Every stock was ${words}`)).toBeTruthy(); expect(screen.queryByText(/^No trades in this run yet/)).toBeNull();
});

// the auditor's run (round 5, e-after): a run that ends at 5% below its peak; the line was hit the day before
test("R5-APP-2: after the pot's end line ended the run, no page says \"close to\" it, that the rule runs, or that stocks are to come", async () => {
  const on = { ...RUN, amount_usd: 10_000, status: "running" } as typeof RUN, empty = { ...BOOK, positions: [], invested: 0, cash: 9071.86, equity: 9071.86, equityReported: 9071.86 } as typeof BOOK;
  const ended = { ...o, run: on, ledger: null, heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "managing", lease: "ok", account_clean: true, trading_state: "active", entry_block: null, entry_block_why: null,
    multi_day: { book: "ended", rules: {}, book_line: { run_id: on.id, equity: 9071.86, peak: 9828.6, drawdown_pct: 7.7, end_pct: 5, ended: true } } } }] } as unknown as ReturnType<typeof overview>;
  const frame = makeFrame(ended, on), s = [{ key: ["book", on.id], data: empty }, ...seeds.slice(1)];
  const mine = { id: 2, name: "Short leash", kind: "custom", version: 1, active_run_id: on.id, nets_off: [], market_filter_off: false, settings: {}, effective: { level: "balanced" }, created_at: "2026-12-04T17:00:00Z", updated_at: "2026-12-04T17:00:00Z", versions: [] };
  (optionalRpc as jest.Mock).mockImplementation(async (fn: string) => ({ kb_profile_list: [mine], kb_profile_get: mine, kb_profile_capabilities: builderCaps, kb_side_run_list: [], kb_profile_trials: [] } as Record<string, unknown>)[fn] ?? null);
  expect(frame.facts.risk.items).toEqual(["The pot passed its end line (5% below its peak): kaibo buys again only in a new run"]);
  const home = await draw(<HomeScreen />, { frame, seeds: s });
  expect(screen.getByText("No stocks at the last close")).toBeTruthy(); expect(screen.queryByText(/Stocks bought since then/)).toBeNull();
  await home.unmount();
  const pf = await draw(<PortfolioScreen />, { frame, seeds: s });
  expect(screen.queryByText(/Stocks bought since then/)).toBeNull();
  await pf.unmount();
  const rules = await draw(<RulesScreen />, { frame });
  expect(await screen.findByText(/^Ended at its end line · version 1/)).toBeTruthy(); expect(screen.queryByText(/^Running on paper/)).toBeNull();
  await rules.unmount(); __route.params = { id: "2" };
  await draw(<SavedRuleScreen />, { frame });
  expect(await screen.findByText("Ended at its end line · version 1")).toBeTruthy();
});

test("R5-APP-3: a Custom run whose end line is off: never \"100% below its peak\" on Portfolio, Results and Home", async () => {
  const on = { ...RUN, amount_usd: 10_000, status: "running" } as typeof RUN;
  const off = { ...o, run: on, ledger: null, heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "managing", lease: "ok", account_clean: true, trading_state: "active", entry_block: null, entry_block_why: null,
    multi_day: { book: "open", rules: {}, book_line: { run_id: on.id, equity: 9831.79, peak: 10_022.1, drawdown_pct: 1.9, end_pct: 100, ended: false } } } }] } as unknown as ReturnType<typeof overview>;
  const frame = makeFrame(off, on), s = [{ key: ["book", on.id], data: BOOK }, { key: ["equity_series", on.id], data: seeds[1].data }, { key: ["trades", on.id, 0], data: { rows: [], total: 0 } }, { key: ["md-sold", on.id, 50], data: { rows: [] } }, { key: ["md-sold", on.id, 200], data: { rows: [] } }];
  const pf = await draw(<PortfolioScreen />, { frame, seeds: s });
  expect(screen.getByText("The pot is 1.9% below its peak. No fall from its peak ends this rule: that limit is off.")).toBeTruthy();
  await pf.unmount();
  const res = await draw(<ResultsScreen />, { frame, seeds: s });
  expect(screen.getByText("End line")).toBeTruthy(); expect(screen.getByText("Off")).toBeTruthy(); expect(screen.queryByText("Run ends at")).toBeNull();
  await res.unmount();
  await draw(<HomeScreen />, { frame, seeds: s });
  await fireEvent.press(screen.getByText("Details"));
  expect(screen.getByText("1.9% below peak")).toBeTruthy(); expect(screen.queryByText(/ends at 100%/)).toBeNull();
});
