// Audit round 40: an open stock sheet follows its holding, and "Since you last looked" begins again when the app is opened again.
import { AppState } from "react-native";
import { act, fireEvent, screen, within } from "@testing-library/react-native";
import { parseBook } from "@kaibot/shared/book";
import { lookWords } from "@kaibot/shared/sincelast";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { SinceLastLook } from "../home/Notes";
import { RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

jest.mock("../webapi", () => {
  const fns: Record<string, jest.Mock> = {};
  return { optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: (_, k: string) => (fns[k] ??= jest.fn(() => new Promise(() => {}))) }) };
});
const clock = (iso: string) => jest.useFakeTimers({ now: new Date(iso), doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] });
const pass = (ms: number) => act(async () => { jest.advanceTimersByTime(ms); });
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });

const pos = (symbol: string, qty: number, cost: number, mark: number) => ({ rule: "trend_momentum", symbol, qty, avg_cost: cost, last: mark, mark, opened_session: "2026-12-04", dividends: 0, sector: "XLK", stop: null, exit: "target_list", sell_when: [] });
const book = (session: string, positions: unknown[], invested: number) => parseBook({ run_id: RUN.id, session, mtm: { ts: `${session}T21:00:00Z`, at_close: true, cash: 90000, invested, equity: 90000 + invested, equity_reported: 90000 + invested, start_equity: 95000, prev_close_equity: 95500, dividends_to_date: 0 },
  positions, exposure: { gross: 0.06, overnight: 0.06, cap: null, by_rule: [] }, reconciled: { ok: true, ts: `${session}T21:05:00Z`, positions: {}, cash_diff: 0 } });

test("R40-PHONE-2: the open sheet shows the holding of the new close, and closes when it is sold whole", async () => {
  clock("2026-12-11T01:00:00Z");
  const d = await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: [{ key: ["book", RUN.id], data: book("2026-12-10", [pos("NVDA", 20, 150, 180), pos("XOM", 20, 110, 100)], 5600) }] });
  await fireEvent.press(screen.getByRole("button", { name: /^NVIDIA,/ }));
  expect(within(screen.getByTestId("stock-sheet")).getByText("$3,600.00")).toBeTruthy();
  await act(async () => { d.qc.setQueryData(["book", RUN.id], book("2026-12-11", [pos("NVDA", 12, 150, 140), pos("XOM", 20, 110, 100)], 3680)); jest.advanceTimersByTime(50); });
  expect(within(screen.getByTestId("stock-sheet")).getByText("$1,680.00")).toBeTruthy();
  await act(async () => { d.qc.setQueryData(["book", RUN.id], book("2026-12-14", [pos("XOM", 20, 110, 100)], 2000)); jest.advanceTimersByTime(50); });
  await pass(2000);
  expect(screen.queryByTestId("stock-sheet")).toBeNull();
});

test("R40-PHONE-1: opened every day and never ended, the app counts from the visit before", async () => {
  clock("2026-12-07T14:00:00Z");
  const on = new Set<(s: string) => void>(); let now = "active";
  Object.defineProperty(AppState, "currentState", { configurable: true, get: () => now });
  jest.spyOn(AppState, "addEventListener").mockImplementation(((_e: string, f: (s: string) => void) => { on.add(f); return { remove: () => on.delete(f) }; }) as never);
  const say = (s: string) => act(async () => { now = s; for (const f of [...on]) f(s); jest.advanceTimersByTime(100); });
  const api = (jest.requireMock("../webapi") as { api: Record<string, jest.Mock> }).api;
  const fill = (symbol: string, ts: string) => ({ kind: "fill", ts, symbol, side: "buy", qty: 5, px: 100, strategy: "trend_momentum", trade_id: 1, coid: symbol });
  api.health.mockImplementation(async () => ({ events: [], halts: [], heartbeat: [] }));
  api.tape.mockImplementation(async () => [fill("AAPL", "2026-12-04T20:59:00Z"), fill("MSFT", "2026-12-08T20:59:00Z")].filter((x) => Date.parse(x.ts) <= Date.now()));
  const before = Date.parse("2026-12-04T14:00:00Z");
  localStorage.setItem(`kb.lastLook.${RUN.id}`, JSON.stringify({ at: before, prev: null }));
  const d = await draw(<SinceLastLook run={RUN} />, { frame: makeFrame() });
  await pass(100);
  expect(screen.getByText(`Since you last looked · ${lookWords(before)}`)).toBeTruthy();
  const cards: boolean[] = [];
  for (const day of ["08", "09", "10"]) {
    await say("background"); jest.setSystemTime(new Date(`2026-12-${day}T14:00:00Z`)); await say("active");
    await act(async () => { await d.qc.refetchQueries(); jest.advanceTimersByTime(100); });
    cards.push(screen.queryByText(/^Since you last looked/) !== null);
  }
  expect(cards).toEqual([false, true, false]); // Wednesday tells Tuesday evening's buy, once
});
