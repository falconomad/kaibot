// #1984, #1999: on the phone too every command names the run on the screen (migrations 0110, 0111), and a refusal because of
// the run is said in plain words, with the runs read again. The rules themselves: apps/web/src/runname.dom.test.tsx.
import { QueryClient } from "@tanstack/react-query";
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { Controls } from "../safety/Controls";
import { StandIn } from "../safety/StandIn";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), commandResult: jest.fn(), book: jest.fn(async () => null), health: never, runs: never, overview: never }, optionalRpc: jest.fn(async () => null) }; });
const command = api.command as jest.Mock, result = api.commandResult as jest.Mock;
const no = (hint: string) => Object.assign(new Error("server words"), { code: "KB412", hint });
beforeEach(() => { localStorage.clear(); command.mockReset().mockResolvedValue({ queued: true }); result.mockReset().mockResolvedValue({ state: "waiting" }); });

test("what stands in for the controls: named when the run is known, without a name when it is not", async () => {
  const a = await draw(<StandIn run={RUN} retry={jest.fn()} />); await fireEvent.press(screen.getByTestId("stand-in-pause"));
  await waitFor(() => expect(command.mock.calls[0]?.slice(0, 2)).toEqual(["pause", { expected_run: RUN.id }])); await a.unmount(); localStorage.clear();
  await draw(<StandIn run={null} retry={jest.fn()} />);
  await fireEvent.press(screen.getByTestId("stand-in-sell")); await fireEvent.press(await screen.findByTestId("stand-in-confirm"));
  await waitFor(() => expect(command.mock.calls[1]?.slice(0, 2)).toEqual(["flatten_and_stop", {}]));
});
test("refused for its run: plain words, the runs are read again, a new key for the next press", async () => {
  command.mockRejectedValueOnce(no("run_changed")); const asked = jest.spyOn(QueryClient.prototype, "invalidateQueries");
  await draw(<StandIn run={RUN} retry={jest.fn()} />); await fireEvent.press(screen.getByTestId("stand-in-pause"));
  expect(await screen.findByText("Not done: the run on this screen is no longer the one in progress. Check the run shown now, then press again if you still want this.")).toBeTruthy();
  expect(asked).toHaveBeenCalledWith({ queryKey: ["runs"] });
  await fireEvent.press(screen.getByTestId("stand-in-pause")); await waitFor(() => expect(command).toHaveBeenCalledTimes(2));
  expect(command.mock.calls[1][2]).not.toBe(command.mock.calls[0][2]);
});
test("the engine refuses the sale later: the page that sent it says so", async () => {
  result.mockResolvedValue({ state: "refused", kind: "flatten_and_stop", reason: "too_old" });
  await draw(<Controls run={RUN} overview={overview()} />, { frame: makeFrame() });
  await fireEvent.press(screen.getByTestId("sell-all")); await fireEvent.press(await screen.findByTestId("sell-confirm"));
  expect(await screen.findByText("Not done: it waited too long before kaibo could take it. Press again if you still want this.")).toBeTruthy();
  expect(result).toHaveBeenCalledWith(command.mock.calls[0][2]);
  expect(screen.getByTestId("sell-all")).toBeEnabled();
});
