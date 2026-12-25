// Audit loop, round 4, on the phones (the web's: apps/web/src/auditloop4.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { parseBook, parseSeries } from "@kaibot/shared/book";
import { HomeScreen } from "../home/HomeScreen";
import { SafetyScreen } from "../safety/SafetyScreen";
import { RUN, overview, seriesRaw } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: new Proxy({ health: jest.fn() } as Record<string, unknown>, { get: (o, k: string) => o[k] ?? never }), optionalRpc: jest.fn(async () => null) }; });
beforeEach(() => localStorage.clear());
afterEach(() => { jest.restoreAllMocks(); });
const OVER = { ...RUN, status: "stopped", ended_on: "2026-12-10", end_reason: "stopped by user" } as typeof RUN;
const frameOf = (over: boolean, o = overview()) => makeFrame({ ...o, run: over ? OVER : RUN }, over ? OVER : RUN);
const beat = () => [{ process: "engine", ts: new Date().toISOString(), detail: { state: "idle", multi_day: { rules: { trend_momentum: { rhythm: "weekly" } } } } }];

test.each([["goes on", false], ["is over", true]])("R4-APP-6: Safety, the row of the weekly decision when the run %s", async (_n, over) => {
  (api.health as jest.Mock).mockResolvedValue({ now: new Date().toISOString(), heartbeat: beat(), halts: [], events: [], pending_commands: [], deadman: { armed: false, jobs: [], runs: [] } });
  await draw(<SafetyScreen />, { frame: frameOf(over) });
  expect(await screen.findByTestId("technical")).toBeTruthy();
  expect(screen.queryAllByText("Weekly decision")).toHaveLength(over ? 0 : 1);
  if (over) expect(screen.queryByText(/No decision of this run/)).toBeNull();
});

test.each([["goes on", false], ["is over", true]])("R4-APP-7: Home's Details when the run %s: the meter and the controls are of a run that goes on", async (_n, over) => {
  await draw(<HomeScreen />, { frame: frameOf(over), seeds: [{ key: ["book", RUN.id], data: parseBook(null) }, { key: ["equity_series", RUN.id], data: parseSeries(seriesRaw) }] });
  await fireEvent.press(screen.getByRole("button", { name: /^Details/ }));
  expect(screen.getByText("Good enough for real money?")).toBeTruthy();
  expect(screen.queryAllByText(/below peak \(ends at/)).toHaveLength(over ? 0 : 1);
  expect(screen.queryAllByText(/Pause buying/)).toHaveLength(over ? 0 : 2);
  expect(screen.queryAllByText("Its safety checks")).toHaveLength(over ? 1 : 0);
});
