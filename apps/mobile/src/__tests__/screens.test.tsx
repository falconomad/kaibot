// Home, drawn from the server's answers as the app draws it: its content, and the state for every other case.
import { fireEvent, screen } from "@testing-library/react-native";
import { router } from "expo-router";
import { parseBook, parseSeries } from "@kaibot/shared/book";
import { HomeScreen } from "../home/HomeScreen";
import { seriesRaw, RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

jest.mock("../webapi", () => {
  const wait = () => new Promise(() => {});
  return { optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => jest.fn(wait) }) };
});
beforeEach(() => { jest.useFakeTimers({ now: new Date("2026-12-12T15:00:00Z"), doNotFake: ["nextTick", "setImmediate", "queueMicrotask"] }); });
afterEach(() => { jest.useRealTimers(); });
const seeds = (book: unknown = null) => [{ key: ["book", RUN.id], data: parseBook(book) }, { key: ["equity_series", RUN.id], data: parseSeries(seriesRaw) }];

test("the pot, its change, the comparison with SPY, the chart and Details", async () => {
  await draw(<HomeScreen />, { frame: makeFrame(), seeds: seeds() });
  expect(screen.getByTestId("pot")).toHaveTextContent("$95,600.00");
  expect(screen.getByText(/\+\$600\.00 all time/)).toBeTruthy();
  expect(screen.getByTestId("vs")).toHaveTextContent(/the same amount in SPY/);
  expect(screen.getByLabelText(/^Pot \$95,600\.00 versus/)).toBeTruthy();
  expect(screen.getByRole("radio", { name: "Below peak" })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: /^Details/ }));
  expect(screen.getByText("Good enough for real money?")).toBeTruthy();
  expect(screen.getByText(/Pause buying or sell everything on Safety/)).toBeTruthy();
});
test("the chart's second view, by its button", async () => {
  await draw(<HomeScreen />, { frame: makeFrame(), seeds: seeds() });
  await fireEvent.press(screen.getByRole("radio", { name: "%" }));
  expect(screen.getByLabelText(/^Pot \+0\.6% versus/)).toBeTruthy();
});
test("an unread book is never 'no holdings': the Holdings line leads to Portfolio", async () => {
  await draw(<HomeScreen />, { frame: makeFrame(), seeds: [{ key: ["equity_series", RUN.id], data: parseSeries(seriesRaw) }] });
  expect(screen.queryByText(/holds no stocks/i)).toBeNull();
  await fireEvent.press(screen.getByRole("link", { name: /Opens Portfolio$/ }));
  expect(router.navigate).toHaveBeenCalledWith("/positions");
});
test("waiting for the first answer: a skeleton, never a zero", async () => {
  const f = makeFrame(); f.ctx.overview = undefined;
  await draw(<HomeScreen />, { frame: f });
  expect(screen.getByLabelText("Loading Home")).toBeTruthy();
  expect(screen.queryByTestId("pot")).toBeNull();
});
test("an error says what failed and tries again", async () => {
  const f = makeFrame(), again = jest.fn(); f.ctx.overview = undefined; f.ctx.overviewError = new Error("permission denied for function kb_overview"); f.ctx.retryOverview = again;
  await draw(<HomeScreen />, { frame: f });
  expect(screen.getByText("The run overview couldn't load.")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(again).toHaveBeenCalled();
});
