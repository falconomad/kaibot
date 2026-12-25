// Audit loop, round 1, on the phones (the web's: apps/web/src/auditloop1.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { onlineManager } from "@tanstack/react-query";
import { Controls } from "../safety/Controls";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

jest.mock("../webapi", () => {
  const never = jest.fn(() => new Promise(() => {}));
  return { api: { command: jest.fn(), book: jest.fn(async () => ({ session: "2026-12-10", positions: [{ symbol: "AAPL" }], invested: 100 })), bookClosed: jest.fn(async () => []), multidayPlan: jest.fn(async () => []), tape: jest.fn(async () => []),
    health: never, deadmanState: never, runs: never, llmBudget: never, summarySpend: never }, optionalRpc: jest.fn(async () => null) };
});
const OPEN = Date.parse("2026-12-10T15:30:00Z");
beforeEach(() => localStorage.clear());
afterEach(() => { jest.restoreAllMocks(); onlineManager.setOnline(true); });

test.each([[true, "The market is open: the orders go out now, within about 10 seconds."], [false, null]])("R1-PHONE-1: the question of the sale, connected: %s", async (on, words) => {
  jest.spyOn(Date, "now").mockReturnValue(OPEN); onlineManager.setOnline(on);
  const o = { ...overview(), heartbeat: [{ process: "engine", ts: new Date(OPEN - 5000).toISOString(), detail: { state: "running" } }] } as unknown as ReturnType<typeof overview>;
  await draw(<Controls run={RUN} overview={o} />, { frame: makeFrame(o, RUN, { online: on }), seeds: [{ key: ["overview", RUN.id], data: o }, { key: ["book", RUN.id], data: { session: "2026-12-09", positions: [{ symbol: "AAPL" }], invested: 100 } }] });
  await fireEvent.press(screen.getByRole("button", { name: "Sell everything and end the run…" }));
  if (words) expect(screen.getByText(words)).toBeTruthy();
  else { expect(screen.queryByText(/orders go out now/)).toBeNull(); expect(screen.getByText(/can't tell/)).toBeTruthy(); }
});
