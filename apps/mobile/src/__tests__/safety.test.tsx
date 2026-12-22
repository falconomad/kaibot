// Pause buying and Sell everything on the phone (#1407): the same commands as the web, one key per intent, never on a
// single tap, never half sent when Android's back button is pressed.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { Controls } from "../safety/Controls";
import { SafetyScreen } from "../safety/SafetyScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

jest.mock("../webapi", () => {
  const never = jest.fn(() => new Promise(() => {}));
  return { api: { command: jest.fn(), book: jest.fn(async () => ({ session: "2026-12-10", positions: [], invested: 0 })), health: never, deadmanState: never, runs: never, llmBudget: never, summarySpend: never, multidayPlan: never }, optionalRpc: jest.fn(async () => null) };
});
const command = api.command as jest.Mock;
beforeEach(() => { command.mockReset(); command.mockResolvedValue({ queued: true }); });
const press = async (name: string | RegExp) => { await fireEvent.press(screen.getByRole("button", { name })); };
const show = () => draw(<Controls run={RUN} overview={overview()} />, { frame: makeFrame() });

test("Pause buying sends `pause` once with one key, and says it was sent", async () => {
  await show();
  await press("Pause buying");
  await waitFor(() => expect(command).toHaveBeenCalledTimes(1));
  expect(command).toHaveBeenCalledWith("pause", undefined, expect.stringMatching(/^[0-9a-f-]{32,36}$/));
  expect(await screen.findByText(/^Pause sent \d\d:\d\d/)).toBeTruthy();
});

test("Sell everything: a tap only asks; Keep running sends nothing; the second button sends flatten_and_stop", async () => {
  await show();
  await press("Sell everything and end the run…");
  expect(command).not.toHaveBeenCalled();
  expect(screen.getByText("Sell everything and end this run?")).toBeTruthy();
  expect(screen.getByText(/It cannot be resumed\.$/)).toBeTruthy();
  await press("Keep running");
  await waitFor(() => expect(screen.queryByText("Sell everything and end this run?")).toBeNull());
  await press("Sell everything and end the run…");
  await fireEvent(screen.getByTestId("sell-sheet"), "requestClose"); // before anything is sent, back leaves the question
  await waitFor(() => expect(screen.queryByText("Sell everything and end this run?")).toBeNull());
  expect(command).not.toHaveBeenCalled();
  await press("Sell everything and end the run…");
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(1));
  expect(command.mock.calls[0][0]).toBe("flatten_and_stop");
});

test("the button never waits for the holdings (#1971, #1974): it can be sent while the book is not read", async () => {
  (api.book as jest.Mock).mockRejectedValueOnce(new Error("statement timeout"));
  await show();
  await press("Sell everything and end the run…");
  expect(await screen.findByText(/can't read the holdings right now\. It will still sell everything it holds\./)).toBeTruthy();
  expect(screen.getByTestId("sell-confirm").props.accessibilityState?.disabled).toBeFalsy();
});

test("while it is being sent, back closes nothing and a second tap sends nothing; a failed one is retried with the same key", async () => {
  let fail: (e: Error) => void = () => {};
  command.mockImplementationOnce(() => new Promise((_, no) => { fail = no; }));
  await show();
  await press("Sell everything and end the run…");
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(1));
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  await fireEvent(screen.getByTestId("sell-sheet"), "requestClose"); // Android's back button
  expect(screen.getByText("Sell everything and end this run?")).toBeTruthy();
  expect(command).toHaveBeenCalledTimes(1);
  fail(new Error("network down"));
  expect((await screen.findAllByText(/The command was not sent: network down/)).length).toBeGreaterThan(0);
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(2));
  expect(command.mock.calls[1][2]).toBe(command.mock.calls[0][2]);
});

test("Safety shows the controls while the engine's health is still loading", async () => {
  await draw(<SafetyScreen />, { frame: makeFrame() });
  expect(screen.getByRole("button", { name: "Pause buying" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Sell everything and end the run…" })).toBeTruthy();
});

test("two taps in one moment send one command", async () => {
  command.mockImplementationOnce(() => new Promise(() => {}));
  await show();
  const b = screen.getByRole("button", { name: "Pause buying" });
  await Promise.all([fireEvent.press(b), fireEvent.press(b)]);
  await waitFor(() => expect(command).toHaveBeenCalled());
  expect(command).toHaveBeenCalledTimes(1);
});
