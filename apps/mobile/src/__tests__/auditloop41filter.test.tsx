// Audit round 41: the ring's filter when its sector has left the pot.
import { act, fireEvent, screen } from "@testing-library/react-native";
import { parseBook } from "@kaibot/shared/book";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
jest.mock("../webapi", () => {
  const fns: Record<string, jest.Mock> = {};
  return { optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: (_, k: string) => (fns[k] ??= jest.fn(() => new Promise(() => {}))) }) };
});
const clock = (iso: string) => jest.useFakeTimers({ now: new Date(iso), doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] });
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });
const pos = (symbol: string, sector: string, qty: number, mark: number) => ({ rule: "trend_momentum", symbol, qty, avg_cost: 100, last: mark, mark, opened_session: "2026-12-04", dividends: 0, sector, stop: null, exit: "target_list", sell_when: [] });
const book = (session: string, positions: unknown[], invested: number) => parseBook({ run_id: RUN.id, session, mtm: { ts: `${session}T21:00:00Z`, at_close: true, cash: 90000, invested, equity: 90000 + invested, equity_reported: 90000 + invested, start_equity: 95000, prev_close_equity: 95500, dividends_to_date: 0 },
  positions, exposure: { gross: 0.06, overnight: 0.06, cap: null, by_rule: [] }, reconciled: { ok: true, ts: `${session}T21:05:00Z`, positions: {}, cash_diff: 0 } });
const texts = () => { const out: string[] = []; const walk = (n: any) => { if (!n) return; if (typeof n === "string") { out.push(n); return; } if (Array.isArray(n)) { n.forEach(walk); return; } walk(n.children); }; walk(screen.toJSON()); return out.join(" | "); };
test("R41-PHONE-1: a sector that is sold whole while it is picked filters nothing", async () => {
  clock("2026-12-11T01:00:00Z");
  const d = await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: [{ key: ["book", RUN.id], data: book("2026-12-10", [pos("NVDA", "XLK", 20, 180), pos("XOM", "XLE", 20, 100), pos("JPM", "XLF", 10, 300)], 8600) }] });
  await act(async () => { jest.advanceTimersByTime(2000); });
  await fireEvent.press(screen.getByRole("button", { name: /^Energy/ }));
  await act(async () => { jest.advanceTimersByTime(2000); });
  expect(texts()).not.toContain("NVDA · 20 shares");
  await act(async () => { d.qc.setQueryData(["book", RUN.id], book("2026-12-16", [pos("NVDA", "XLK", 20, 180), pos("JPM", "XLF", 10, 300)], 6600)); jest.advanceTimersByTime(3000); });
  const names = ["NVDA · 20 shares", "JPM · 10 shares"].map((x) => texts().includes(x));
  expect(names).toEqual([true, true]);
});
