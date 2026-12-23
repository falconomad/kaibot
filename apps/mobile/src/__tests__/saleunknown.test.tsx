// Audit 8, W8-3 on the phones, as on the web (saleunknown.dom.test.tsx): what the page does not know reads as not known.
// The sale's question never says "not running" without a good reading, and the caption says that nothing can be sent only
// while this phone is offline.
import { fireEvent, screen } from "@testing-library/react-native";
import { SafetyScreen } from "../safety/SafetyScreen";
import { StandIn } from "../safety/StandIn";
import { overview, RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), book: never, health: jest.fn(), deadmanState: never, runs: never, llmBudget: never, summarySpend: never, multidayPlan: never }, optionalRpc: jest.fn(async () => null) }; });
const NOON = Date.parse("2026-12-22T17:40:00Z"); // Tuesday 12:40 in New York: the market is open
const CANT = "This page can't tell whether kaibo is running. The orders go out once it runs and the market is open.";
const beat = (minutes: number) => ({ process: "engine", ts: new Date(NOON - minutes * 60_000).toISOString(), detail: { state: "trading", lease: "held", trading_state: "active", entry_block: null } });
const seen = (minutes: number) => overview({ heartbeat: [beat(minutes)] as never });
const health = api.health as jest.Mock;
beforeEach(() => { localStorage.clear(); jest.spyOn(Date, "now").mockReturnValue(NOON); health.mockReset(); health.mockImplementation(() => new Promise(() => {})); });
afterEach(() => { jest.restoreAllMocks(); });
const link = (over: object) => ({ offline: false, dbDown: false, since: null, ...over });
const show = (extra: object) => { const frame = makeFrame(seen(0)); return draw(<SafetyScreen />, { frame: { ...frame, ctx: { ...frame.ctx, ...extra } } }); };
const ask = () => fireEvent.press(screen.getByTestId("sell-all"));
const unknown = () => { expect(screen.getByText(CANT)).toBeTruthy(); expect(screen.queryByText(/is not running now|go out now/)).toBeNull(); expect(screen.getByTestId("sell-confirm")).toBeEnabled(); };

test.each([
  ["the overview has not come yet", { overview: undefined }],
  ["the overview failed", { overview: undefined, overviewError: new Error("HTTP 500"), retryOverview: () => {} }],
  ["the database does not answer and the last check-in is 5 minutes old", { overview: seen(5), link: link({ dbDown: true }) }],
])("the sale's question, %s: not known", async (_n, ctx) => { await show(ctx); await ask(); unknown(); });
test("what a good reading says is still said", async () => {
  await show({ overview: seen(5) }); await ask();
  expect(screen.getByText(/^kaibo is not running now\./)).toBeTruthy();
});
test("the stand-in can't know either: no 'now', no 'not running'", async () => {
  await draw(<StandIn run={RUN} retry={jest.fn()} />);
  await fireEvent.press(screen.getByTestId("stand-in-sell"));
  expect(screen.getByText(CANT)).toBeTruthy();
  expect(screen.queryByText(/go out now|at the next open/)).toBeNull();
});
test("the caption: only the overview fails, a command may still arrive; offline, none can be sent", async () => {
  health.mockResolvedValue({ now: new Date(NOON).toISOString(), heartbeat: [beat(5)], halts: [], events: [], pending_commands: [], deadman: { armed: false, jobs: [], runs: [] } });
  const first = await show({ overview: seen(5), link: link({ dbDown: true }) });
  expect(await screen.findByText("The connection is unsteady: a command may not arrive. Watch for its receipt.")).toBeTruthy();
  expect(screen.queryByText(/cannot be sent/)).toBeNull();
  expect(screen.getByTestId("pause")).toBeEnabled();
  await first.unmount();
  await show({ overview: undefined, link: link({ offline: true }) });
  expect(screen.getByText(/a command cannot be sent from here until it is back/)).toBeTruthy();
});
