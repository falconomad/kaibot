// The start question on the phone, as on the web (StartRole.dom.test.tsx): side run or main run is her visible choice when
// both are possible, the button names what is sent, and no main run starts while it is not known what it would sell.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { StartSheet } from "../custom/parts";
import { StartScreen } from "../profiles/StartScreen";
import caps from "../../tools/shots/profile_caps.json";
import { RUN } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

jest.mock("../webapi", () => ({ api: { runs: jest.fn(), book: jest.fn(async () => ({ session: "2026-12-10", positions: [{ symbol: "NVDA", qty: 1, value: 1000 }], invested: 1000, cash: 9000, equity: 10000 })), health: jest.fn(async () => ({ pending_commands: [] })), newRun: jest.fn() }, optionalRpc: jest.fn() }));
const { router, __route } = jest.requireMock("expo-router");
const rpc = optionalRpc as jest.Mock, runs = api.runs as jest.Mock;
let answers: Record<string, unknown>;
beforeEach(() => {
  runs.mockReset(); runs.mockResolvedValue([{ ...RUN, status: "ended" }]);
  answers = { kb_profile_capabilities: { ...caps, side_runs: true }, kb_profile_list: [], kb_side_run_list: [], kb_side_run_start: { id: 3 }, kb_new_run: { queued: true },
    kb_profile_save: { id: 40, kind: "guided", name: "x", version: 1, settings: {}, effective: {}, nets_off: [], active_run_id: null } };
  rpc.mockReset(); rpc.mockImplementation(async (fn: string) => answers[fn] ?? null);
});
const sent = (fn: string) => rpc.mock.calls.filter((c) => c[0] === fn).map((c) => c[1]);
const go = () => screen.getByTestId("start-run"), radio = (name: string) => screen.getByRole("radio", { name });
const pot = async () => { await fireEvent.changeText(await screen.findByTestId("pot"), "5000"); };
const KINDS = ["default", "guided", "flexible", "custom"] as const;
async function open(kind: (typeof KINDS)[number]) {
  if (kind === "custom") await draw(<StartSheet id={40} open onClose={() => {}} />);
  else {
    await draw(<StartScreen />);
    await fireEvent.press(await screen.findByTestId(`pick-${kind}`));
    await fireEvent.press(await screen.findByRole("button", { name: "Next" }));
  }
  await pot();
}
const noWarning = () => { expect(screen.queryByText(/ends that run for good|ends your current run/)).toBeNull(); };

describe.each(KINDS)("%s, no run in progress", (kind) => {
  test("side runs live: nothing is chosen for her; Side run sends only a side run", async () => {
    await open(kind);
    await waitFor(() => expect(radio("Side run")).toBeEnabled());
    expect([radio("Side run"), radio("Main run")].map((r) => r.props.accessibilityState.checked)).toEqual([false, false]);
    expect(go()).toBeDisabled();
    expect(screen.getByText("Choose where it runs: Side run or Main run.")).toBeTruthy();
    await fireEvent.press(radio("Side run"));
    await fireEvent.press(await screen.findByRole("button", { name: /^Start as a side run · \$/ }));
    await waitFor(() => expect(sent("kb_side_run_start")).toEqual([{ p_profile: 40, p_amount: 5000, p_idem: expect.any(String) }]));
    expect(sent("kb_new_run")).toHaveLength(0);
  });
  test("side runs live: Main run is a normal choice without a warning and sends only a main run", async () => {
    await open(kind);
    await waitFor(() => expect(radio("Main run")).toBeEnabled());
    await fireEvent.press(radio("Main run"));
    await waitFor(() => expect(go()).toBeEnabled());
    noWarning();
    await fireEvent.press(screen.getByRole("button", { name: /^Start as the main run · \$/ }));
    await waitFor(() => expect(sent("kb_new_run")).toHaveLength(1));
    expect(sent("kb_new_run")[0]).toMatchObject({ p_amount: 5000, p_profile: 40, p_replaces: "none" });
    expect(sent("kb_side_run_start")).toHaveLength(0);
  });
  test("no side runs on this server: only a main run, and the button says so", async () => {
    answers.kb_profile_capabilities = { ...caps, side_runs: false };
    await open(kind);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Start as the main run · \$/ })).toBeEnabled());
    expect(screen.queryByRole("radio", { name: "Side run" })).toBeNull();
    noWarning();
  });
});

test("the runs can't be read: no main run, said in words, with Try again; then the run in progress shows its warning", async () => {
  runs.mockRejectedValue(new Error("down"));
  await open("custom");
  await waitFor(() => expect(radio("Main run")).toBeEnabled());
  await fireEvent.press(radio("Main run"));
  expect(await screen.findByText("kaibo can't read your runs right now, so it can't say what a main run would sell.")).toBeTruthy();
  expect(go()).toBeDisabled();
  runs.mockResolvedValue([RUN]);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/ends that run for good/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Start as the main run · \$/ })).toBeNull();
  expect(sent("kb_new_run")).toHaveLength(0);
});

test.each(["default", "custom"] as const)("%s: the owner is on another tab when the start is answered: Home opens on the return, not before", async (kind) => {
  let answer = () => {};
  answers.kb_side_run_start = new Promise((r) => { answer = () => r({ id: 3 }); });
  await open(kind);
  await waitFor(() => expect(radio("Side run")).toBeEnabled());
  await fireEvent.press(radio("Side run"));
  await waitFor(() => expect(go()).toBeEnabled());
  router.dismissTo.mockClear();
  await fireEvent.press(go());
  await waitFor(() => expect(sent("kb_side_run_start")).toHaveLength(1));
  __route.focused = false;
  try {
    await act(async () => { answer(); await new Promise((r) => setTimeout(r, 20)); });
    expect(router.dismissTo).not.toHaveBeenCalled();
    await act(async () => { __route.focus(); });
    expect(router.dismissTo).toHaveBeenCalledWith("/");
  } finally { __route.focused = true; }
});
