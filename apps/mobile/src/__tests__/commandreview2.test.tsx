// The second independent review of #2073 on the phones, its tests taken over. S: what is known of a sale is said as long as
// its outcome is open; T: a tap sends only what its words said.
import { act, fireEvent, screen } from "@testing-library/react-native";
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
