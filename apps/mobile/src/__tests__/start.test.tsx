// Starting a run and making a side run the main run (#1409, #1407): never on a single tap from the page, never half sent
// when Android's back is pressed, one key per intent, and the names and arguments the web sends.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { StartScreen } from "../profiles/StartScreen";
import { SideRunScreen } from "../profiles/SideRunScreen";
import { RunMenu } from "../profiles/RunMenu";
import caps from "../../tools/shots/profile_caps.json";
import { RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

const { router, __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ api: { runs: jest.fn(), book: jest.fn(async () => ({ session: "2026-12-10", positions: [{ symbol: "NVDA", qty: 1, value: 1000 }], invested: 1000, cash: 9000, equity: 10000 })), health: jest.fn(async () => ({ pending_commands: [] })), newRun: jest.fn() }, optionalRpc: jest.fn() }));
const rpc = optionalRpc as jest.Mock, runs = api.runs as jest.Mock;
const side = { id: 2, role: "side", simulated: true, label: "simulated, not sent to Alpaca", status: "active", end_reason: null, amount_usd: 10000, created_at: "2026-12-01T20:00:00Z", finished_at: null,
  profile: { id: 12, kind: "custom", name: "My tech mix", started_version: 1, current_version: 1 }, level: "balanced", nets_off: ["trend_exit"], market_filter_off: false, not_tested: true, last_session: "2026-12-10", equity: 10100, day_change_pct: 0.4, total_change_pct: 1, positions: 0, note: null, note_at: null };
let answers: Record<string, unknown>;
beforeEach(() => {
  router.push.mockClear(); router.dismissTo.mockClear(); router.canGoBack.mockReturnValue(false); __route.params = { id: "2" }; rpc.mockReset(); (api.newRun as jest.Mock).mockReset(); runs.mockResolvedValue([RUN]);
  answers = { kb_profile_capabilities: caps, kb_profile_list: [], kb_side_run_list: [side], kb_side_run_results: { label: side.label, run: side, days: [], positions: [], ledger: [] }, kb_run_profile: null,
    kb_profile_save: { id: 40, kind: "guided", name: "Guided", version: 1, settings: { level: "aggressive" }, effective: {}, nets_off: [], active_run_id: null }, kb_side_run_start: side, kb_new_run: { queued: true }, kb_side_run_promote: { new_run: { queued: true }, side_run: side } };
  rpc.mockImplementation(async (fn: string) => { const v = answers[fn]; if (v instanceof Promise) return v; return v ?? null; });
});
const press = async (name: string | RegExp) => { await fireEvent.press(await screen.findByRole("button", { name })); };
const sent = (fn: string) => rpc.mock.calls.filter((c) => c[0] === fn);

test("before the profiles are in the database only kaibo default can be chosen", async () => {
  answers.kb_profile_capabilities = null;
  await draw(<StartScreen />);
  expect(await screen.findByText(/arrive with the next kaibo release/)).toBeTruthy();
  for (const k of ["guided", "flexible", "custom"]) expect(screen.getByTestId(`pick-${k}`)).toBeDisabled();
  expect(screen.getByTestId("pick-default")).toBeEnabled();
});

test("kaibo default: Next opens the sheet; as the main run it says what it sells before the red button", async () => {
  await draw(<StartScreen />);
  await press("Next");
  expect(await screen.findByText("kaibo does it all.")).toBeTruthy();
  expect(sent("kb_new_run")).toHaveLength(0);
  await fireEvent.press(await screen.findByRole("radio", { name: "Main run" }));
  expect(await screen.findByText(/ends that run for good/)).toBeTruthy();
  expect(sent("kb_new_run").length + sent("kb_side_run_start").length).toBe(0);
});

test("Guided as a side run saves the profile and starts it once; while it is sent nothing leaves the page; a retry keeps the key", async () => {
  let fail: (e: Error) => void = () => {};
  await draw(<StartScreen />);
  await fireEvent.press(await screen.findByTestId("pick-guided"));
  await press("Next");
  await fireEvent.press(await screen.findByRole("radio", { name: "Hunter" }));
  answers.kb_side_run_start = new Promise((_, no) => { fail = no; });
  await waitFor(() => expect(screen.getByTestId("start-run")).toBeEnabled());
  await fireEvent.press(screen.getByTestId("start-run"));
  await waitFor(() => expect(sent("kb_side_run_start")).toHaveLength(1));
  await fireEvent.press(screen.getByTestId("start-run"));
  await waitFor(() => expect(screen.getByTestId("start-run")).toBeDisabled()); // drawn as being sent
  await fireEvent.press(screen.getByRole("link", { name: "Back to Profiles" }));
  expect(screen.getByTestId("level-guided")).toBeTruthy();
  expect(sent("kb_side_run_start")).toHaveLength(1);
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_kind: "guided", p_settings: { level: "aggressive" } });
  fail(new Error("fetch failed"));
  expect(await screen.findByText(/Press again to retry; the same request is queued only once\./)).toBeTruthy();
  answers.kb_side_run_start = side;
  await fireEvent.press(screen.getByTestId("start-run"));
  await waitFor(() => expect(sent("kb_side_run_start")).toHaveLength(2));
  expect(sent("kb_side_run_start")[1][1]).toEqual(sent("kb_side_run_start")[0][1]);
  await waitFor(() => expect(router.dismissTo).toHaveBeenCalledWith("/"));
});

test("Flexible: switching the market filter off asks first; Keep leaves it on", async () => {
  await draw(<StartScreen />);
  await fireEvent.press(await screen.findByTestId("pick-flexible"));
  await press("Next");
  await fireEvent.press(await screen.findByRole("switch", { name: /^Market filter/ }));
  expect(await screen.findByText("Switch off the market filter?")).toBeTruthy();
  await press("Keep the filter on");
  expect(screen.getByRole("switch", { name: /^Market filter/ }).props.accessibilityState.checked).toBe(true);
});

test("Make it the main run: locked until the words are typed, sent once with them, and busy closes nothing", async () => {
  answers.kb_side_run_promote = new Promise(() => {});
  await draw(<SideRunScreen />, { frame: makeFrame() });
  await press("Make it the main run…");
  expect(await screen.findByText(/This replaces your main run\./)).toBeTruthy();
  const go = () => screen.getByRole("button", { name: "Replace the main run" });
  expect(go()).toBeDisabled();
  await fireEvent.changeText(screen.getByLabelText("Type replace main run to confirm"), "Replace main run");
  await fireEvent.press(go());
  await waitFor(() => expect(sent("kb_side_run_promote")).toHaveLength(1));
  expect(sent("kb_side_run_promote")[0][1]).toEqual({ p_id: 2, p_idem: expect.any(String), p_confirm: "replace main run", p_replaces: RUN.id });
  await waitFor(() => expect(screen.getByRole("button", { name: "Keep my main run" })).toBeDisabled());
  expect(router.dismissTo).not.toHaveBeenCalled();
});

test("Make it the main run with no main run in progress: nothing is said of one that is sold (R1-WEBSITE-3)", async () => {
  await draw(<SideRunScreen />, { frame: makeFrame(), seeds: [{ key: ["runs"], data: [{ ...RUN, status: "ended" }] }] });
  await press("Make it the main run…");
  expect(await screen.findByText(/^This starts .+ as your main run\. It trades on the Alpaca paper account/)).toBeTruthy();
  expect(screen.queryByText(/sells everything|replaces your main run/)).toBeNull();
  expect(screen.getByRole("button", { name: "Make it the main run" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Keep it a side run" })).toBeTruthy();
});

test("the run menu names the side run simulated and not tested, and opens its page", async () => {
  await draw(<RunMenu open onClose={jest.fn()} run={RUN} runs={[RUN]} />);
  expect(await screen.findByText("Side runs · simulated each evening, not tested")).toBeTruthy();
  expect(screen.getAllByText("Shown")).toHaveLength(1);
  await fireEvent.press(await screen.findByRole("button", { name: /^My tech mix, Custom.*simulated, not sent to Alpaca · simulated, not tested/ }));
  expect(router.push).toHaveBeenCalledWith("/side/2");
});

test("a start without an answer keeps its key when the page is left and the same start is sent again", async () => {
  const start = async () => {
    await press("Next");
    await fireEvent.press(await screen.findByTestId("start-run"));
  };
  answers.kb_profile_list = [{ id: 40, kind: "default", name: "kaibo default", version: 1, settings: {}, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null }];
  let fail: (e: Error) => void = () => {};
  answers.kb_side_run_start = new Promise((_, no) => { fail = no; });
  const first = await draw(<StartScreen />);
  await start();
  await waitFor(() => expect(sent("kb_side_run_start")).toHaveLength(1));
  await act(async () => { fail(new Error("No answer came within 20 seconds.")); });
  await first.unmount();
  answers.kb_side_run_start = side;
  await draw(<StartScreen />);
  await start();
  await waitFor(() => expect(sent("kb_side_run_start")).toHaveLength(2));
  expect(sent("kb_side_run_start")[1]).toEqual(sent("kb_side_run_start")[0]);
});

test("stopping a side run asks first: a tap sends nothing, Keep it running neither; the second button stops it once", async () => {
  answers.kb_side_run_stop = { ...side, status: "stopped" };
  await draw(<SideRunScreen />);
  await fireEvent.press(await screen.findByTestId("stop-side"));
  expect(await screen.findByText("It plays no more evenings, and this cannot be undone.")).toBeTruthy();
  await press("Keep it running");
  await waitFor(() => expect(screen.queryByText("Stop this side run?")).toBeNull());
  expect(sent("kb_side_run_stop")).toHaveLength(0);
  await fireEvent.press(screen.getByTestId("stop-side"));
  const go = await screen.findByTestId("stop-side-go");
  await Promise.all([fireEvent.press(go), fireEvent.press(go)]);
  await waitFor(() => expect(sent("kb_side_run_stop")).toEqual([["kb_side_run_stop", { p_id: 2 }]]));
});
