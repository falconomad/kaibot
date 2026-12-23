// Audit 8, the commands on the phones, as on the web (commandsafety.dom.test.tsx): a second tap on "Pause buying" sends
// nothing (W8-2); both controls are there while the list of runs hangs or fails (W8-1, W8-6); a sale has its receipt and
// one key (W8-7); the start pages say when the phone is offline.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { onlineManager } from "@tanstack/react-query";
import { OFFLINE } from "@kaibot/shared/writes";
import { Held } from "../Held";
import { RunProvider } from "../run";
import { Controls } from "../safety/Controls";
import { STAND_IN, StandIn } from "../safety/StandIn";
import { overview, RUN } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { AppHeader } from "../ui/AppHeader";
import { T } from "../ui/Text";
import { api } from "../webapi";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), runs: jest.fn(), overview: never, book: never, health: never }, optionalRpc: jest.fn(async () => null) }; });
const command = api.command as jest.Mock, runs = api.runs as jest.Mock, kinds = () => command.mock.calls.map((c) => c[0]), keys = () => command.mock.calls.map((c) => c[2]);
beforeEach(() => { localStorage.clear(); command.mockReset(); command.mockResolvedValue({ queued: true }); runs.mockReset(); });
const tap = async (id: string) => { const b = screen.getByTestId(id); await fireEvent(b, "pressIn"); await fireEvent.press(b); };

test("W8-2: three quick taps on Pause buying send one pause; taking it back is another button", async () => {
  await draw(<Controls run={RUN} overview={overview()} />);
  await tap("pause");
  expect(await screen.findByText("Pause sent")).toBeTruthy();
  await tap("pause"); await tap("pause");
  expect(kinds()).toEqual(["pause"]);
  await fireEvent.press(screen.getByTestId("take-back"));
  await waitFor(() => expect(kinds()).toEqual(["pause", "resume"]));
});
test("W8-7: the sale is not offered again while the page can't tell what became of it, also when it is drawn anew", async () => {
  const first = await draw(<Controls run={RUN} overview={overview()} />);
  await fireEvent.press(screen.getByTestId("sell-all"));
  await fireEvent.press(await screen.findByTestId("sell-confirm"));
  expect(await screen.findByText(/^Sell everything is sent/)).toBeTruthy();
  await first.unmount();
  await draw(<Controls run={RUN} overview={overview()} />);
  expect(screen.queryByTestId("sell-all")).toBeNull();
  expect(kinds()).toEqual(["flatten_and_stop"]);
});
test("W8-7: no answer on the page, then asked again from the stand-in: the same key", async () => {
  command.mockRejectedValue(new Error("no answer"));
  const first = await draw(<Controls run={RUN} overview={overview()} />);
  await fireEvent.press(screen.getByTestId("sell-all"));
  await fireEvent.press(await screen.findByTestId("sell-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(1));
  await first.unmount();
  await draw(<StandIn run={null} retry={jest.fn()} />);
  await fireEvent.press(screen.getByTestId("stand-in-sell"));
  await fireEvent.press(await screen.findByTestId("stand-in-confirm"));
  await waitFor(() => expect(command).toHaveBeenCalledTimes(2));
  expect(keys()[1]).toBe(keys()[0]);
});
describe("W8-1, W8-6: Safety without a list of runs", () => {
  beforeEach(() => { __route.path = "/safety"; });
  afterEach(() => { __route.path = "/"; });
  const page = <RunProvider><Held><T>the page</T></Held></RunProvider>;
  test("it hangs: after a moment both controls stand in, and an open question stays when the list comes", async () => {
    let come: (v: unknown) => void = () => {};
    runs.mockImplementation(() => new Promise((ok) => { come = ok; }));
    await draw(page);
    expect(screen.queryByTestId("stand-in")).toBeNull();
    expect(await screen.findByText("Your run is still loading.", {}, { timeout: 4_000 })).toBeTruthy();
    await fireEvent.press(screen.getByTestId("stand-in-sell"));
    await act(async () => { come([RUN]); });
    await fireEvent.press(await screen.findByTestId("stand-in-confirm"));
    await waitFor(() => expect(kinds()).toEqual(["flatten_and_stop"]));
    expect(await screen.findByText("the page")).toBeTruthy();
  });
  test("it fails: both controls, and what is missing", async () => {
    runs.mockRejectedValue(new Error("boom"));
    await draw(page);
    expect(await screen.findByText("Your runs couldn't load.", {}, { timeout: 4_000 })).toBeTruthy();
    await fireEvent.press(screen.getByTestId("stand-in-pause"));
    await waitFor(() => expect(kinds()).toEqual(["pause"]));
  });
  test("offline: it says so and promises neither control; back online the two work from here again", async () => {
    runs.mockImplementation(() => new Promise(() => {}));
    await act(async () => { onlineManager.setOnline(false); });
    try {
      await draw(page);
      const card = within(await screen.findByTestId("stand-in", {}, { timeout: 4_000 }));
      expect(card.getByText(OFFLINE.title)).toBeTruthy();
      expect(card.getByText(OFFLINE.text)).toBeTruthy();
      expect(screen.queryByText(/still loading|still work from here/)).toBeNull();
      await act(async () => { onlineManager.setOnline(true); });
      expect(await screen.findByText("Your run is still loading.")).toBeTruthy();
      expect(screen.getByText(STAND_IN.text)).toBeTruthy();
    } finally { await act(async () => { onlineManager.setOnline(true); }); }
  });
});
test("the start pages say when the phone is offline", async () => {
  await draw(<AppHeader run={false} />);
  expect(screen.queryByText(/This device is offline/)).toBeNull();
  await act(async () => { onlineManager.setOnline(false); });
  await waitFor(() => expect(screen.getByText(/This device is offline/)).toBeTruthy());
  await act(async () => { onlineManager.setOnline(true); });
});
