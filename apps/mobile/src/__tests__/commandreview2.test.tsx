// The second independent review of #2073 on the phones, its tests taken over. S: what is known of a sale is said as long as
// its outcome is open; T: a tap sends only what its words said.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { useState } from "react";
import { reconcileFrom } from "@kaibot/shared/reconcile";
import { Controls } from "../safety/Controls";
import { Reconcile } from "../safety/Reconcile";
import { StandIn } from "../safety/StandIn";
import { overview, RUN } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { api } from "../webapi";
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), runs: jest.fn(), overview: never, book: never, health: never }, optionalRpc: jest.fn(async () => null) }; });
const command = api.command as jest.Mock, kinds = () => command.mock.calls.map((c) => c[0]), keys = () => command.mock.calls.map((c) => c[2]);
beforeEach(() => { localStorage.clear(); command.mockReset(); command.mockResolvedValue({ queued: true }); });
afterEach(() => { jest.restoreAllMocks(); });
const later = (ms: number) => { jest.restoreAllMocks(); const n = Date.now(); jest.spyOn(Date, "now").mockReturnValue(n + ms); };
const AG = "Send it again: sell everything and end the run…";
const said = () => !!screen.queryByText(/already sent at/), was = () => !!screen.queryByText(/Sell everything was sent at/);
const C = () => <Controls run={RUN} overview={overview()} />;
const sell = async () => { await fireEvent.press(screen.getByTestId("sell-all")); await screen.findByTestId("sell-confirm"); };
const yes = async () => { await fireEvent.press(screen.getByTestId("sell-confirm")); await act(async () => {}); };
let set2 = (_: any) => {};
// eslint-disable-next-line react-hooks/globals
const H = ({ first }: any) => { const [x, set] = useState<any>(first); set2 = (o) => set((p: any) => ({ ...p, ...o })); const r = { ...RUN, status: x.status } as typeof RUN; return <Controls run={r} overview={{ ...overview(), pending_commands: x.pending ?? [], run: { ...r, status: x.told ?? x.status } }} />; };
const pend = (kind: string) => ({ kind, ts: new Date(Date.now() - 60000).toISOString(), payload: {} });
test("S1 unanswered, 3 min later: new key, said", async () => {
  command.mockRejectedValue(new Error("No answer")); const a = await draw(<C />); await sell(); await yes(); await a.unmount(); later(180000);
  await draw(<C />); await sell(); const w = said(); await yes(); expect({ w, newKey: keys()[0] !== keys()[1] }).toEqual({ w: true, newKey: true });
});
test("S2 answered, again without answer: warning and receipt stay", async () => {
  const a = await draw(<C />); await sell(); await yes(); await a.unmount(); later(180000);
  const b = await draw(<C />); await sell(); const before = said(); command.mockRejectedValue(new Error("No answer")); await yes(); const after = said();
  await b.unmount(); await draw(<C />); const w = was(); await sell(); expect({ before, after, w, again: said() }).toEqual({ before: true, after: true, w: true, again: true });
});
test("S3 waiting page's sale, Safety 3 min later", async () => {
  const a = await draw(<StandIn run={null} retry={jest.fn()} />); await fireEvent.press(screen.getByTestId("stand-in-sell")); await fireEvent.press(await screen.findByTestId("stand-in-confirm")); await act(async () => {}); await a.unmount(); later(180000);
  await draw(<C />); const w = was(); await sell(); expect({ w, n: said(), sent: kinds() }).toEqual({ w: true, n: true, sent: ["flatten_and_stop"] });
});
test("S4 overview says over, list does not", async () => {
  await draw(<H first={{ status: "running" }} />); await sell(); await yes(); await act(async () => { set2({ told: "stopped" }); }); later(600000); await act(async () => { set2({}); });
  expect(screen.queryByText(AG)).toBeTruthy();
});
test("T1 take-back changes under the finger", async () => {
  await draw(<H first={{ status: "paused", pending: [pend("resume")] }} />); await fireEvent(screen.getByTestId("take-back"), "pressIn");
  await act(async () => { set2({ status: "running", pending: [pend("pause")] }); }); await fireEvent.press(screen.getByTestId("take-back")); await act(async () => {});
  expect(kinds()).toEqual([]);
});
test("T2 slid off Resume, later a screen reader press on Pause buying", async () => {
  await draw(<H first={{ status: "paused" }} />); later(5000); await fireEvent(screen.getByTestId("pause"), "pressIn"); await fireEvent(screen.getByTestId("pause"), "pressOut");
  await act(async () => { set2({ status: "running" }); }); later(60000); await screen.findByText("Pause buying"); await fireEvent.press(screen.getByTestId("pause")); await act(async () => {});
  expect(kinds()).toEqual(["pause"]);
});
// the third review (#2097, 1): "Resume buying" stood there and a press did nothing
test("a paused run in the stand-in: the button says Pause buying, and that is what it sends", async () => {
  await draw(<StandIn run={{ ...RUN, status: "paused" } as typeof RUN} retry={jest.fn()} />);
  expect(screen.queryByText("Resume buying")).toBeNull(); expect(screen.getByText("Pause buying")).toBeTruthy();
  await fireEvent.press(screen.getByTestId("stand-in-pause")); await screen.findByText(/^Pause is sent/); expect(kinds()).toEqual(["pause"]);
});

// the third review's tests (#2097)
const P = () => screen.getByTestId("stand-in-pause");
test("M1 stand-in: a pause unanswered, then again: same key; sale unanswered then Safety names it", async () => {
  command.mockRejectedValue(new Error("No answer")); const a = await draw(<StandIn run={RUN} retry={jest.fn()} />); await fireEvent.press(P()); await act(async () => {}); await fireEvent.press(P()); await act(async () => {}); expect(keys()[0]).toBe(keys()[1]);
  await fireEvent.press(screen.getByTestId("stand-in-sell")); await fireEvent.press(await screen.findByTestId("stand-in-confirm")); await act(async () => {}); await a.unmount(); later(180000);
  await draw(<C />); await sell(); expect(said()).toBe(true);
});
test("M3 the page is drawn while the command is on its way", async () => {
  let go = () => {}; command.mockImplementation(() => new Promise((ok) => { go = () => ok({}); })); await draw(<><StandIn run={null} retry={jest.fn()} /><C /></>);
  await fireEvent.press(screen.getByTestId("stand-in-sell")); await fireEvent.press(await screen.findByTestId("stand-in-confirm")); expect(screen.queryByTestId("sell-all")).toBeNull(); await act(async () => { go(); }); expect(screen.queryByTestId("sell-all")).toBeNull(); expect(screen.getByTestId("pause")).toBeEnabled(); expect(kinds().length).toBe(1);
});
test("M4 waits long in a readable list: take-back works", async () => {
  await draw(<H first={{ status: "running", pending: [pend("pause")] }} />); later(600000); await act(async () => { set2({}); }); later(600000 + 5000); await fireEvent.press(screen.getByTestId("take-back")); await act(async () => {}); expect(kinds()).toEqual(["resume"]);
});
test("a sale that waits in the list: the question says so; a second quick tap in the stand-in leaves the question open", async () => {
  const a = await draw(<H first={{ status: "running", pending: [{ ...pend("flatten_and_stop"), ts: new Date(Date.now() - 180000).toISOString() }] }} />); await sell(); expect(screen.getByText(/is still waiting\. This one is only for the run shown here: a run started since is not touched\./)).toBeTruthy(); await a.unmount();
  let go = () => {}; command.mockImplementation(() => new Promise((ok) => { go = () => ok({}); })); await draw(<StandIn run={null} retry={jest.fn()} />);
  await fireEvent.press(screen.getByTestId("stand-in-sell")); const b = await screen.findByTestId("stand-in-confirm"); const press = b.props.onClick as (e: object) => void;
  await act(async () => { press({}); press({}); });
  await act(async () => { await new Promise((ok) => setTimeout(ok, 800)); }); // a sheet that closes is gone by then
  expect(screen.queryByTestId("stand-in-confirm")).toBeTruthy(); await act(async () => { go(); }); expect(kinds()).toEqual(["flatten_and_stop"]);
  await waitFor(() => expect(screen.queryByTestId("stand-in-confirm")).toBeNull());
});
test("an order of an earlier day not read yet: the sheet of the difference advises to wait (audit 8, E9-1)", async () => {
  const state = reconcileFrom({ reconcile: { ok: false, diffs: [{ kind: "quantity", symbol: "XOM", ledger: 10, broker: 8, offset: -2 }] } })!;
  const a = await draw(<Reconcile state={state} unread={["XOM"]} engineLive waiting={false} />); expect(screen.getByText(/^Better wait: .* in XOM ended/)).toBeTruthy(); await a.unmount();
  await draw(<Reconcile state={state} engineLive waiting={false} />); expect(screen.queryByText(/^Better wait/)).toBeNull();
});
