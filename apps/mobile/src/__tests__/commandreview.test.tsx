// The independent review of #2073 on the phones: its failing tests, taken over. T2, T9: a pause never turns into a resume,
// and never stays dead; T3: a new wish has a new key; T5, T6: a sale can always be asked for again.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { useState } from "react";
import { Controls } from "../safety/Controls";
import { StandIn } from "../safety/StandIn";
import { overview, RUN } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { api } from "../webapi";
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), runs: jest.fn(), overview: never, book: never, health: never }, optionalRpc: jest.fn(async () => null) }; });
const command = api.command as jest.Mock, kinds = () => command.mock.calls.map((c) => c[0]), keys = () => command.mock.calls.map((c) => c[2]);
beforeEach(() => { localStorage.clear(); command.mockReset(); command.mockResolvedValue({ queued: true }); });
afterEach(() => { jest.restoreAllMocks(); });
const later = (ms: number) => { const n = Date.now(); jest.spyOn(Date, "now").mockReturnValue(n + ms); };
const tap = async (id: string) => { const b = screen.getByTestId(id); await fireEvent(b, "pressIn"); await fireEvent.press(b); };
/** each call is a new answer of the server, also when the status is the same */
let to = (_: string) => {};
// eslint-disable-next-line react-hooks/globals
const Host = () => { const [x, set] = useState({ s: "running" }); to = (s) => set({ s }); const r = { ...RUN, status: x.s } as typeof RUN; return <Controls run={r} overview={{ ...overview(), run: r }} />; };
test("T2 the pause is applied: a tap right after it sends no resume", async () => {
  await draw(<Host />); await tap("pause"); await screen.findByText("Pause sent"); later(5000);
  await act(async () => { to("paused"); }); await tap("pause"); await act(async () => {});
  expect(kinds()).toEqual(["pause"]);
});
test("T3 a later pause has a new key", async () => {
  await draw(<Host />); command.mockRejectedValueOnce(new Error("No answer")); await tap("pause"); await act(async () => {});
  await act(async () => { to("paused"); }); later(60000); await tap("pause"); await act(async () => {});
  await act(async () => { to("running"); }); jest.restoreAllMocks(); command.mockResolvedValue({ queued: true }); later(3600000); await tap("pause"); await act(async () => {});
  expect(kinds()).toEqual(["pause", "resume", "pause"]); expect(keys()[2]).not.toBe(keys()[0]);
});
test("T5 unknown for ever", async () => {
  const a = await draw(<Controls run={RUN} overview={overview()} />);
  await fireEvent.press(screen.getByTestId("sell-all")); await fireEvent.press(await screen.findByTestId("sell-confirm")); await screen.findByText(/^Sell everything is sent/); await a.unmount(); later(7200000);
  await draw(<Controls run={RUN} overview={overview()} />); expect(screen.queryByTestId("sell-all")).toBeTruthy();
});
test("T6 next run, stand-in", async () => {
  const a = await draw(<Controls run={RUN} overview={overview()} />);
  await fireEvent.press(screen.getByTestId("sell-all")); await fireEvent.press(await screen.findByTestId("sell-confirm")); await screen.findByText(/^Sell everything is sent/); await a.unmount(); later(1800000);
  await draw(<StandIn run={null} retry={jest.fn()} />); expect(screen.getByTestId("stand-in-sell")).toBeEnabled();
});
test("T9 taken back elsewhere", async () => {
  await draw(<Host />); await tap("pause"); await screen.findByText("Pause sent"); later(3600000);
  await act(async () => { to("running"); }); expect(screen.getByTestId("pause")).toBeEnabled();
});
test("T5b sent again: a new key, and the question says that it was sent before", async () => {
  const a = await draw(<Controls run={RUN} overview={overview()} />);
  await fireEvent.press(screen.getByTestId("sell-all")); await fireEvent.press(await screen.findByTestId("sell-confirm")); await screen.findByText(/^Sell everything is sent/); await a.unmount(); later(121000);
  await draw(<Controls run={RUN} overview={overview()} />);
  await fireEvent.press(screen.getByTestId("sell-all")); expect(await screen.findByText(/already sent at .* This one is only for the run shown here: a run started since is not touched\.$/)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("sell-confirm")); await waitFor(() => expect(command).toHaveBeenCalledTimes(2));
  expect(keys()[1]).not.toBe(keys()[0]);
});
test("T10 a pause from the stand-in is said on Safety", async () => {
  const a = await draw(<StandIn run={null} retry={jest.fn()} />); await fireEvent.press(screen.getByTestId("stand-in-pause")); await screen.findByText(/^Pause is sent/); await a.unmount();
  await draw(<Controls run={RUN} overview={overview()} />); expect(screen.getByText("Pause sent")).toBeTruthy();
});
