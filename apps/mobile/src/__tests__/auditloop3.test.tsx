// Audit loop, round 3, on the phones (the web's: apps/web/src/auditloop3.dom.test.tsx, pages/Onboarding.dom.test.tsx).
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { StartScreen } from "../profiles/StartScreen";
import caps from "../../tools/shots/profile_caps.json";
import { RUN } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

const { router } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ api: { runs: jest.fn(), book: jest.fn(async () => null), health: jest.fn(), newRun: jest.fn() }, optionalRpc: jest.fn() }));
const rpc = optionalRpc as jest.Mock, runs = api.runs as jest.Mock, health = api.health as jest.Mock;
beforeEach(() => {
  router.push.mockClear(); router.dismissTo.mockClear(); runs.mockReset(); health.mockReset(); rpc.mockReset(); runs.mockResolvedValue([]); health.mockResolvedValue({ heartbeat: [], pending_commands: [] });
  rpc.mockImplementation(async (fn: string) => (fn === "kb_profile_capabilities" ? caps : fn === "kb_new_run" ? { queued: true } : fn === "kb_profile_save" ? { id: 40, kind: "default", name: "kaibo default", version: 1, settings: {} } : []));
});
const beat = () => ({ process: "engine", ts: new Date().toISOString(), detail: { state: "idle" } });
const waits = (heartbeat: unknown[]) => ({ heartbeat, pending_commands: [{ kind: "new_run", ts: new Date(Date.now() - 5_000).toISOString() }] });

test("R3-APP-6: the first run is queued: said in place of the cards, and Home opens once it is there", async () => {
  health.mockResolvedValue(waits([beat()]));
  const { qc } = await draw(<StartScreen />);
  expect(await screen.findByText("Your first run is queued")).toBeTruthy();
  expect(screen.getByText(/The engine is running and picks it up in a moment\./)).toBeTruthy(); expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
  runs.mockResolvedValue([RUN]); health.mockResolvedValue({ heartbeat: [], pending_commands: [] });
  await act(async () => { await qc.invalidateQueries(); });
  await waitFor(() => expect(router.dismissTo).toHaveBeenCalledWith("/"));
});
test("R3-APP-6: with the engine off it says so", async () => {
  health.mockResolvedValue(waits([]));
  await draw(<StartScreen />);
  expect(await screen.findByText(/The engine is not running now\. It picks the run up when it is back\./)).toBeTruthy();
});
test("R3-APP-6: Start, and this page again: queued, although the server does not list it yet", async () => {
  await draw(<StartScreen />);
  await fireEvent.press(await screen.findByRole("button", { name: "Next" }));
  await fireEvent.changeText(await screen.findByLabelText(/^Pot/), "5000");
  await fireEvent.press(screen.getByRole("radio", { name: /^Main run/ }));
  await fireEvent.press(await screen.findByRole("button", { name: /^Start as the main run/ }));
  expect(await screen.findByText("Your first run is queued")).toBeTruthy();
  await waitFor(() => expect(router.dismissTo).toHaveBeenCalledWith("/"));
});
test("R5-APP-4: the engine refused the first run: the page opened afresh says so, and why", async () => {
  health.mockResolvedValue({ heartbeat: [], pending_commands: [], events: [{ type: "command_rejected", ts: "2026-12-21T14:31:00Z", run_id: null, payload: { kind: "new_run", code: "too_old", reason: "expired" } }] });
  await draw(<StartScreen />);
  expect(await screen.findByText(/^Your run was not started\. kaibo refused it on .*21 Dec.*: it waited too long before kaibo could take it\. Press again if you still want this\.$/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Next" })).toBeTruthy();
});
test("two taps on Next in one moment open Custom's page once; back on this page Next works again", async () => {
  const { __route } = jest.requireMock("expo-router");
  await draw(<StartScreen />);
  await fireEvent.press(await screen.findByRole("radio", { name: /Custom/ }));
  const b = await screen.findByRole("button", { name: /^Next/ });
  await fireEvent.press(b); await fireEvent.press(b);
  expect(router.push).toHaveBeenCalledTimes(1);
  await act(async () => { __route.focus(); });
  await fireEvent.press(b); expect(router.push).toHaveBeenCalledTimes(2);
});
