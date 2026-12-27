// Audit loop, round 21 (the web's: apps/web/src/auditloop21.dom.test.tsx). R21-APP-3: a second press between the answer and the next page.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { useState } from "react";
import { StartScreen } from "../profiles/StartScreen";
import { StartSheet } from "../custom/parts";
import { Button } from "../ui/Button";
import { Sheet } from "../ui/Sheet";
import caps from "../../tools/shots/profile_caps.json";
import { RUN } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

const { router, __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ api: { runs: jest.fn(), book: jest.fn(async () => ({ session: "2026-12-10", positions: [], invested: 0, cash: 10000, equity: 10000 })), health: jest.fn(async () => ({ pending_commands: [] })), newRun: jest.fn() }, optionalRpc: jest.fn() }));
const rpc = optionalRpc as jest.Mock, side = { id: 2, status: "active", profile: { id: 12 } };
let answers: Record<string, unknown>;
beforeEach(() => {
  router.replace.mockClear(); rpc.mockReset(); __route.focused = true; (api.runs as jest.Mock).mockResolvedValue([RUN]);
  answers = { kb_profile_capabilities: caps, kb_profile_list: [{ id: 40, kind: "default", name: "kaibo default", version: 1, settings: {}, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null }], kb_side_run_list: [], kb_side_run_start: side };
  rpc.mockImplementation(async (fn: string) => { const v = answers[fn]; if (v instanceof Error) throw v; return v ?? null; });
});
const sent = () => rpc.mock.calls.filter((c) => c[0] === "kb_side_run_start"), go = () => screen.getByTestId("start-run"), wait = () => act(async () => { await new Promise((r) => setTimeout(r, 20)); });
const away = () => act(async () => { __route.blur(); }), back = () => act(async () => { __route.focus(); });

test.each([["the start page", async () => { await draw(<StartScreen />); await fireEvent.press(await screen.findByRole("button", { name: "Next" })); }],
  ["a saved rule's sheet", async () => { await draw(<StartSheet id={40} open onClose={() => {}} />); }]])("%s: sent once until the owner has left the page and is back", async (_where, open) => {
  answers.kb_side_run_start = new Error("No answer came within 20 seconds.");
  await open(); await waitFor(() => expect(go()).toBeEnabled());
  await fireEvent.press(go()); await waitFor(() => expect(sent()).toHaveLength(1)); await wait();
  expect(go()).toBeEnabled(); answers.kb_side_run_start = side;
  await fireEvent.press(go()); await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/")); await wait();
  expect(sent()).toHaveLength(2); expect(sent()[1][1]).toEqual(sent()[0][1]);
  expect(go()).toBeDisabled(); await fireEvent.press(go()); await wait(); expect(sent()).toHaveLength(2);
  await away(); expect(go()).toBeDisabled(); // still in sight while the next page slides in
  await back(); await waitFor(() => expect(go()).toBeEnabled());
  await fireEvent.press(go()); await waitFor(() => expect(sent()).toHaveLength(3)); expect(sent()[2][1].p_idem).not.toBe(sent()[0][1].p_idem);
});
test("answered while another page covers it: back here it goes Home, and takes no second press meanwhile", async () => {
  let answer: (v: unknown) => void = () => {}; answers.kb_side_run_start = new Promise((r) => { answer = r; });
  await draw(<StartSheet id={40} open onClose={() => {}} />); await waitFor(() => expect(go()).toBeEnabled()); await fireEvent.press(go());
  await waitFor(() => expect(sent()).toHaveLength(1)); await away(); await act(async () => { answer(side); }); await wait();
  expect(router.replace).not.toHaveBeenCalled(); await back(); expect(router.replace).toHaveBeenCalledWith("/");
  await fireEvent.press(go()); await wait(); expect(sent()).toHaveLength(1);
});
test("a sheet that is closing takes no press: its command was answered", async () => {
  const send = jest.fn();
  function Page() { const [open, setOpen] = useState(true); return <Sheet open={open} onClose={() => {}} title="Sure?" footer={<Button label="Replace" onPress={() => { send(); setOpen(false); }} />}>x</Sheet>; }
  await draw(<Page />); const b = screen.getByText("Replace"); await fireEvent.press(b); await fireEvent.press(b);
  expect(send).toHaveBeenCalledTimes(1);
});
