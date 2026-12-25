// Results and Activity (#1405, #1404): loading, error, empty, the week's sheet, the files through the share sheet, the
// filters and a row's details, with the web's words.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { ActivityScreen } from "../activity/ActivityScreen";
import { ResultsScreen } from "../results/ResultsScreen";
import { shareCsv } from "../share";
import { RUN, overview, seriesRaw } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

const { router, __route } = jest.requireMock("expo-router");
jest.mock("../share", () => ({ shareCsv: jest.fn(async () => {}) }));
jest.mock("../webapi", () => ({ api: { equitySeries: jest.fn(), book: jest.fn(async () => null), bookAt: jest.fn(async () => null), bookClosed: jest.fn(async () => []), tape: jest.fn(async () => []), health: jest.fn(async () => ({ events: [], pending_commands: [] })), multidayPlan: jest.fn(async () => []), room: jest.fn(async () => null) },
  optionalRpc: jest.fn(async () => null) }));
const series = seriesRaw.map((s) => ({ session: s.session, closeEquity: s.close_equity, marked: s.marked, gross: s.gross }));
const equity = api.equitySeries as jest.Mock, tape = api.tape as jest.Mock;
const fill = (over: object) => ({ kind: "fill", ts: "2026-12-10T20:59:00Z", trade_id: 5, symbol: "NVDA", side: "sell", qty: 3, price: 150, exit_reason: "target", source: "intraday", pnl_usd: 38.2, strategy: "trend_momentum", coid: "x1", ...over });
beforeEach(() => { router.push.mockClear(); router.setParams.mockClear(); __route.params = {}; equity.mockReset(); equity.mockResolvedValue(series); tape.mockReset(); tape.mockResolvedValue([]); (shareCsv as jest.Mock).mockClear(); });
const show = (ui: React.ReactNode, o = overview()) => draw(ui, { frame: makeFrame(o) });

test("Results: an error offers Try again, and asks once more only then", async () => {
  equity.mockRejectedValueOnce(new Error("boom"));
  await show(<ResultsScreen />);
  expect(await screen.findByText("The pot by day couldn't load.")).toBeTruthy();
  expect(equity).toHaveBeenCalledTimes(1);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Week by week")).toBeTruthy();
});
test("Results: nothing closed yet says when the first results appear", async () => {
  equity.mockResolvedValue([]);
  await show(<ResultsScreen />, overview({ daily: [] }));
  expect(await screen.findByText(/^The first results appear after the first close/)).toBeTruthy();
});
test.each([["in progress", {}, true], ["ended", { status: "ended", ended_on: "2026-12-10" }, false], ["a replay", { kind: "replay", status: "ended" }, false]])("Results: \"so far\" is only of a run that goes on: %s (R1-WEBSITE-4)", async (_n, over, says) => {
  await draw(<ResultsScreen />, { frame: makeFrame(overview(), { ...RUN, ...over } as typeof RUN) });
  const row = await screen.findByRole("button", { name: /^8–10 Dec/ });
  expect(/so far/.test(row.props.accessibilityLabel)).toBe(says);
  expect(screen.queryAllByText(/so far/).length > 0).toBe(says);
});
test("Results: a week opens its sheet; the pot by day goes to the share sheet as a file", async () => {
  await show(<ResultsScreen />);
  await fireEvent.press(await screen.findByRole("button", { name: /^8–10 Dec/ }));
  expect(await screen.findByText("Day by day")).toBeTruthy();
  await fireEvent.press(await screen.findByRole("button", { name: /CSV files/ }, { timeout: 6_000 })); // the files are in their own sheet
  await fireEvent.press(screen.getAllByRole("button", { name: "Pot by day (CSV)" })[0]);
  await waitFor(() => expect(shareCsv).toHaveBeenCalledTimes(1));
  expect((shareCsv as jest.Mock).mock.calls[0]).toEqual([expect.stringMatching(/^kaibo-7-pot-by-day\.csv$/), expect.stringMatching(/^session,pot_usd\r\n2026-12-08,95500/)]);
  expect(screen.getAllByRole("button", { name: "Statement (CSV)" })[0]).toBeDisabled();
});
test("Activity: empty says what comes; an error offers Try again", async () => {
  const first = await show(<ActivityScreen />);
  expect(await screen.findByText(/^Nothing yet\. kaibo's buys and sells are listed here/)).toBeTruthy();
  await first.unmount();
  tape.mockRejectedValue(new Error("boom"));
  await show(<ActivityScreen />);
  expect(await screen.findByText("The activity couldn't load.")).toBeTruthy();
});
test("Activity: a sale's row says its result, its sheet leads to the trade; a filter goes to the address", async () => {
  tape.mockResolvedValue([fill({})]);
  await show(<ActivityScreen />);
  await fireEvent.press(await screen.findByRole("button", { name: /Sold NVDA\..*Result \+\$38\.20/ }));
  await fireEvent.press(await screen.findByRole("button", { name: "Full trade details" }));
  expect(router.push).toHaveBeenCalledWith("/positions/5");
  await fireEvent.press(screen.getByRole("button", { name: "Orders" }));
  expect(router.setParams).toHaveBeenCalledWith({ show: "orders" });
});
test("Activity: a link's stock and time are taken, and the stock can be cleared", async () => {
  tape.mockResolvedValue([fill({}), fill({ symbol: "AMZN", trade_id: 6, coid: "x2", ts: "2026-12-10T20:58:00Z" })]);
  __route.params = { symbol: "nvda" };
  await show(<ActivityScreen />);
  expect(await screen.findByRole("button", { name: /Sold NVDA/ })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Sold AMZN/ })).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Only NVDA: show every stock" }));
  expect(await screen.findByRole("button", { name: /Sold AMZN/ })).toBeTruthy();
});
test("Activity: a link to one row clears another stock's filter and opens the row", async () => {
  tape.mockResolvedValue([fill({}), fill({ symbol: "AMZN", trade_id: 6, coid: "x2", ts: "2026-12-10T20:58:00Z" })]);
  __route.params = { symbol: "nvda" };
  const { again } = await show(<ActivityScreen />);
  expect(await screen.findByRole("button", { name: /Sold NVDA/ })).toBeTruthy();
  __route.params = { show: "orders", at: "2026-12-10T20:58:00Z" };
  await again(<ActivityScreen />);
  expect(await screen.findByRole("button", { name: "Full trade details" })).toBeTruthy();
  expect(router.setParams).toHaveBeenCalledWith({ at: undefined });
});
