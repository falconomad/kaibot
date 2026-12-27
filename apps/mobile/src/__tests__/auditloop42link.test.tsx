// Audit round 42: a line of "Since you last looked" opens Activity while its rows are the ones of the last visit.
import { act, fireEvent, screen } from "@testing-library/react-native";
import { ActivityScreen } from "../activity/ActivityScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";
jest.mock("../webapi", () => { const f: Record<string, jest.Mock> = { tape: jest.fn(), health: jest.fn(async () => ({ events: [], heartbeat: [], halts: [], pending_commands: [] })) }; return { optionalRpc: jest.fn(async () => null), api: new Proxy(f, { get: (o, k: string) => o[k] ?? (() => new Promise(() => {})) }) }; });
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { __route, router } = require("expo-router");
const fill = (symbol: string, ts: string) => ({ kind: "fill", ts, symbol, side: "buy", qty: 5, px: 100, strategy: "trend_momentum", trade_id: 1, coid: symbol });
const OLD = fill("XOM", "2026-12-18T20:51:00Z"), NEW = fill("AAPL", "2026-12-23T20:51:00Z");
const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
test.each([["rows of the last visit are there", true], ["control: nothing read yet", false]])("%s", async (_n, warm) => {
  const run = { ...RUN, id: 7, status: "running" } as typeof RUN; let give: (v: unknown) => void = () => {};
  (api.tape as jest.Mock).mockImplementation(() => new Promise((r) => { give = r; }));
  __route.params = { show: "orders", at: NEW.ts }; router.setParams.mockClear();
  const d = await draw(<ActivityScreen />, { frame: makeFrame({ ...overview(), run } as never, run), seeds: warm ? [{ key: ["tape", 7], data: { pages: [[OLD]], pageParams: [undefined] } }] : [] });
  if (warm) await act(async () => { void d.qc.invalidateQueries({ queryKey: ["tape"] }); });
  await wait(50); if (warm) expect(router.setParams).not.toHaveBeenCalled();
  await act(async () => { give([NEW, OLD]); }); await wait(100);
  expect(router.setParams).toHaveBeenCalled(); expect(screen.queryByTestId("activity-sheet")).not.toBeNull();
});
test("a link without a stock shows every stock again (R43-PHONE-3)", async () => {
  const run = { ...RUN, id: 7, status: "running" } as typeof RUN;
  (api.tape as jest.Mock).mockImplementation(async () => [NEW, OLD]);
  __route.params = { symbol: "XOM" };
  await draw(<ActivityScreen />, { frame: makeFrame({ ...overview(), run } as never, run) });
  await wait(100); expect(screen.queryAllByText(/AAPL/)).toHaveLength(0);
  __route.params = { symbol: "" }; await fireEvent.changeText(screen.getByLabelText("Find a stock"), "KO"); // the page draws again with the new address
  await wait(100);
  expect(screen.queryAllByText(/AAPL/).length).toBeGreaterThan(0);
});
