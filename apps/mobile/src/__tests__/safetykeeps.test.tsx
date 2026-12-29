// The controls stay (#1407, #1974): whatever answer lands, fails or breaks a part of Safety, Pause buying and Sell
// everything are there, with the command they are sending, its question and its error.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { SafetyScreen } from "../safety/SafetyScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), book: jest.fn(async () => null), health: jest.fn(), deadmanState: never, runs: never, llmBudget: never, summarySpend: never, multidayPlan: never }, optionalRpc: jest.fn(async () => null) }; });
const command = api.command as jest.Mock, health = api.health as jest.Mock;
const H = { now: "2026-12-10T15:00:00Z", heartbeat: [], halts: [], events: [], pending_commands: [], deadman: { armed: false, jobs: [], runs: [] } };
beforeEach(() => { localStorage.clear(); command.mockReset(); command.mockResolvedValue({ queued: true }); health.mockReset(); });
const show = (o = overview() as ReturnType<typeof overview> | undefined, extra: object = {}) => { const frame = makeFrame(o); return draw(<SafetyScreen />, { frame: { ...frame, ctx: { ...frame.ctx, ...extra } } }); };

test("the health answer lands while Sell everything is being sent: the question stays, a failure is said, a second press is the same command", async () => {
  let land: (v: unknown) => void = () => {}, fail: (e: Error) => void = () => {};
  health.mockImplementation(() => new Promise((r) => { land = r; }));
  command.mockImplementationOnce(() => new Promise((_, no) => { fail = no; }));
  await show();
  await fireEvent.press(screen.getByTestId("sell-all"));
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(1));
  await act(async () => { land(H); });
  expect(await screen.findByText("Safety checks", { includeHiddenElements: true })).toBeTruthy();
  expect(screen.getByTestId("sell-sheet")).toBeTruthy();
  await act(async () => { fail(new Error("boom")); });
  expect((await screen.findAllByText(/No answer to the command: it may have arrived/)).length).toBeGreaterThan(0);
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(2));
  expect(command.mock.calls[1]).toEqual(command.mock.calls[0]);
});
test("a health answer that breaks the checks leaves both controls", async () => {
  jest.spyOn(console, "error").mockImplementation(() => {});
  health.mockResolvedValue({ heartbeat: 5 });
  await show();
  expect(await screen.findByText("Whether kaibo is running could not be read.")).toBeTruthy();
  expect(screen.getByTestId("pause")).toBeEnabled();
  expect(screen.getByTestId("sell-all")).toBeEnabled();
});
test("the controls card itself breaks: the stand-in pauses, and sells only after its question", async () => {
  jest.spyOn(console, "error").mockImplementation(() => {});
  health.mockResolvedValue(H);
  await show(overview({ pending_commands: 5 as never }));
  await fireEvent.press(await screen.findByTestId("stand-in-pause"));
  await waitFor(() => expect(command).toHaveBeenCalledWith("pause", { expected_run: RUN.id }, expect.any(String)));
  expect(await screen.findByText(/^Pause is sent/)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("stand-in-sell"));
  expect(command).toHaveBeenCalledTimes(1);
  expect(await screen.findByText("Sell everything and end this run?")).toBeTruthy();
  command.mockRejectedValueOnce(new Error("no answer"));
  await fireEvent.press(screen.getByTestId("stand-in-confirm"));
  expect((await screen.findAllByText(/^No answer to the command: it may have arrived/)).length).toBeGreaterThan(0);
  await fireEvent.press(screen.getByTestId("stand-in-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(3));
  expect(command.mock.calls[2]).toEqual(command.mock.calls[1]);
  // after a try without an answer the server may have done it long ago: sent, and no more is claimed (#2097, 5)
  expect(await screen.findByText(/^Sell everything was sent at/)).toBeTruthy();
});
test("the overview could not be read: both controls work and the page says the holdings are not known", async () => {
  health.mockResolvedValue(H);
  await show(undefined, { overview: undefined, overviewError: new Error("statement timeout"), retryOverview: jest.fn() });
  expect(await screen.findByText(/^What the run holds, and what is already waiting for the engine, is not known right now\./)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("sell-all"));
  await fireEvent.press(await screen.findByTestId("sell-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledWith("flatten_and_stop", { expected_run: RUN.id }, expect.any(String)));
});

const beat = (age: number, detail: object = {}) => [{ process: "engine", ts: new Date(Date.now() - age * 1000).toISOString(), detail: { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true, reconcile: { ok: true, ts: new Date().toISOString(), diffs: [] }, ...detail } },
  { process: "watchdog", ts: new Date(Date.now() - age * 1000).toISOString(), detail: { state: "watching" } }];
test("the page: the card's word, one row per check with its sheet, technical details in place", async () => {
  health.mockResolvedValue({ ...H, now: new Date().toISOString(), heartbeat: beat(4, { account_clean: false, trading_state: "reducing_only", entry_block: "account_not_clean" }) });
  await show();
  expect(await screen.findByRole("button", { name: /^Halted\. Account holds positions or orders kaibo didn't place: no new buys\. kaibo still sells\.$/ })).toBeTruthy();
  await fireEvent.press(screen.getByTestId("check-account"));
  expect(await screen.findByText(/^The paper account holds positions or orders kaibo didn't place/)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("technical", { includeHiddenElements: true }));
  expect(await screen.findByText("Engine version", { includeHiddenElements: true })).toBeTruthy();
});
test("without a connection nothing is claimed: no check is well, and the page never says that kaibo still sells", async () => {
  health.mockResolvedValue({ ...H, heartbeat: beat(4000, { halted: true, state: "stopped" }) });
  const lost = { offline: true, dbDown: false, since: Date.now() };
  await show(overview(), { link: lost });
  expect(await screen.findByRole("button", { name: /^Not known\. Connection lost\./ })).toBeTruthy();
  expect(screen.queryByText(/still sells/)).toBeNull();
  expect(screen.getAllByText("Not known now").length).toBeGreaterThan(2);
  expect(screen.queryByText("Watching")).toBeNull();
});
