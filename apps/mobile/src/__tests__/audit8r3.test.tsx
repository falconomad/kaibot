// Audit 8, round 3, on the phones (PH10-1, web audit8r3.dom.test.tsx): Pause buying and Sell everything stand on Safety for
// the run in progress, by its name, whatever run the owner looks at elsewhere. The newest paper run
// that is scheduled, running or paused is the one Safety must name; the sale and Resume carry its name (migration 0110).
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { Held } from "../Held";
import { RunProvider, useRunCtx } from "../run";
import { SafetyScreen } from "../safety/SafetyScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { T } from "../ui/Text";
import { api } from "../webapi";
import type { Run } from "@kaibot/shared/types";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), commandResult: jest.fn(), book: jest.fn(async () => null), health: never, overview: jest.fn(), runs: jest.fn(), deadmanState: never, llmBudget: never, summarySpend: never, multidayPlan: never }, optionalRpc: jest.fn(async () => null) }; });
const command = api.command as jest.Mock, runs = api.runs as jest.Mock, kinds = () => command.mock.calls.map((c) => c[0]);
const ended: Run = { ...RUN, id: 1, label: "Paper 1", status: "ended", end_reason: "ended by user", ended_on: "2026-12-21" };
const second: Run = { ...RUN, id: 2, label: "Paper 2", started_on: "2026-12-22" }, third: Run = { ...RUN, id: 3, label: "Paper 3", started_on: "2026-12-24" };
let list: Run[] = [];
beforeEach(() => {
  localStorage.clear(); __route.path = "/safety"; command.mockReset(); command.mockResolvedValue({ queued: true }); (api.commandResult as jest.Mock).mockReset().mockResolvedValue({ state: "waiting" });
  runs.mockReset(); runs.mockImplementation(async () => list);
  (api.overview as jest.Mock).mockImplementation(async (id: number) => overview({ run: list.find((r) => r.id === id) ?? RUN }));
});
afterEach(() => { __route.path = "/"; });
const Elsewhere = () => <T testID="seen">{`Home shows ${useRunCtx().run.label}`}</T>;
const safety = <RunProvider><Held><SafetyScreen /></Held></RunProvider>, home = <RunProvider><Held><Elsewhere /></Held></RunProvider>;
const open = async (r: Run[], pick?: string) => { list = r; if (pick) localStorage.setItem("kb.run", pick); return draw(safety); };
const reread = async (qc: { refetchQueries: (o: object) => Promise<unknown> }) => { await act(async () => { await qc.refetchQueries({ queryKey: ["runs"] }).catch(() => {}); }); };
const tap = async (id: string) => { const b = await screen.findByTestId(id); await fireEvent(b, "pressIn"); await fireEvent.press(b); };

test("a remembered pick of a run that ended: both controls, for the run that trades, by its name; the pick stays elsewhere", async () => {
  const p = await open([second, ended], "1");
  expect(await screen.findByText("For Paper 2, the run in progress. The other pages show Paper 1.")).toBeTruthy();
  await tap("pause");
  await waitFor(() => expect(kinds()).toEqual(["pause"]));
  await tap("sell-all");
  expect(await screen.findByText(/^This ends Paper 2, which started on Tue 22 Dec\./)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  await waitFor(() => expect(kinds()).toEqual(["pause", "flatten_and_stop"]));
  __route.path = "/";
  await p.again(home);
  expect(await screen.findByText("Home shows Paper 1")).toBeTruthy();
  expect(localStorage.getItem("kb.run")).toBe("1");
});
test("a new run that waits for its start is the one a command hits, also with no pick", async () => {
  await open([{ ...third, status: "scheduled" }, ended]);
  expect(await screen.findByText("For Paper 3, the run that starts next. The other pages show Paper 1.")).toBeTruthy();
  expect(screen.getByTestId("pause")).toBeTruthy(); expect(screen.getByTestId("sell-all")).toBeTruthy();
});
test("an ended pick and no run in progress: no button that would do nothing, and the page says why", async () => {
  await open([ended], "1");
  expect(await screen.findByText(/^No run is in progress now\./)).toBeTruthy();
  expect(screen.queryByTestId("pause")).toBeNull(); expect(screen.queryByTestId("sell-all")).toBeNull();
});
test("the list can't be read again and the last one has only ended runs: both controls stand, and an open question stays", async () => {
  const { qc } = await open([ended], "1");
  await screen.findByTestId("no-live-run");
  runs.mockRejectedValue(new Error("boom")); await reread(qc);
  expect(await screen.findByText("Your runs couldn't be read again: a new run may be in progress.")).toBeTruthy();
  await tap("stand-in-sell");
  expect(await screen.findByText(/^This ends the run in progress now\./)).toBeTruthy();
  list = [second, ended]; runs.mockImplementation(async () => list); await reread(qc);
  await fireEvent.press(screen.getByTestId("stand-in-confirm"));
  await waitFor(() => expect(kinds()).toEqual(["flatten_and_stop"]));
  expect(await screen.findByText(/^For Paper 2, the run in progress\./)).toBeTruthy();
});
test("the list can't be read again: the run it last named, and what each command would do with a newer one", async () => {
  const { qc } = await open([second, ended], "1");
  await screen.findByTestId("pause");
  runs.mockRejectedValue(new Error("boom")); await reread(qc);
  expect(await screen.findByText(/Your runs couldn't be read again\. If a new run has started since, Pause buying acts on that one, but Resume buying and Sell everything are only for Paper 2\./)).toBeTruthy();
  await tap("sell-all");
  await screen.findByTestId("sell-confirm");
  expect(screen.getByText("Your runs couldn't be read again. This sale is only for Paper 2: if a new run has started since, nothing is sold and this page tells you.")).toBeTruthy();
});
const refuse = () => command.mockImplementation(async (_k: string, p: { expected_run?: number }) => { if (p.expected_run) throw Object.assign(new Error("server words"), { code: "KB412", hint: "run_changed" }); return { queued: true }; });
const payloads = () => command.mock.calls.map((c) => c[1]);
const GONE = "Your command for Paper 2 was not carried out: that run is no longer in progress. Your runs couldn't be read again, so these two controls are for the run in progress now.";
const REFUSED = { state: "refused", kind: "flatten_and_stop", reason: "run_changed", expected_run: 2 };
test.each(["at once", "later, by the engine"])("the list can't be read and the sale is refused %s, another run is in progress: the second press goes through, without a name and under its own question", async (when) => {
  const { qc } = await open([second, ended]);
  await screen.findByTestId("pause");
  runs.mockRejectedValue(new Error("boom")); await reread(qc);
  if (when === "at once") refuse(); else (api.commandResult as jest.Mock).mockResolvedValue(REFUSED);
  await tap("sell-all"); await fireEvent.press(await screen.findByTestId("sell-confirm"));
  expect(await screen.findByText(GONE)).toBeTruthy();
  expect(screen.queryByTestId("sell-confirm")).toBeNull(); expect(screen.queryByTestId("stand-in-confirm")).toBeNull();
  expect(payloads()).toEqual([{ expected_run: 2 }]);
  await tap("stand-in-sell");
  expect(await screen.findByText(/^This ends the run in progress now\./)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("stand-in-confirm"));
  await waitFor(() => expect(payloads()).toEqual([{ expected_run: 2 }, {}]));
  expect(command.mock.calls[1][2]).not.toBe(command.mock.calls[0][2]);
  list = [third, { ...second, status: "ended" }, ended]; runs.mockImplementation(async () => list); await reread(qc);
  expect(await screen.findByText(/^For Paper 3, the run in progress\./)).toBeTruthy();
  expect(screen.queryByText(GONE)).toBeNull();
});
test("the list hangs longer than the open question asks for it: the slow read still gets to fail, and the sale is not stuck", async () => {
  const every = jest.spyOn(global, "setInterval");
  await open([second, ended]);
  await screen.findByTestId("pause"); refuse();
  let fail!: (e: Error) => void; const slow = new Promise<Run[]>((_, no) => { fail = no; });
  runs.mockImplementation(() => slow); every.mockClear();
  await tap("sell-all"); await fireEvent.press(await screen.findByTestId("sell-confirm"));
  await waitFor(() => expect(payloads()).toEqual([{ expected_run: 2 }]));
  runs.mockImplementation(() => new Promise(() => {})); // a read started from here on never answers
  const asks = every.mock.calls.filter((c) => c[1] === 5_000).map((c) => c[0] as () => void);
  expect(asks.length).toBeGreaterThan(0);
  await act(async () => { asks.forEach((f) => f()); });
  await act(async () => { fail(new Error("timeout")); await slow.catch(() => {}); });
  expect(await screen.findByText(GONE)).toBeTruthy();
  await tap("stand-in-sell"); await fireEvent.press(await screen.findByTestId("stand-in-confirm"));
  await waitFor(() => expect(payloads()).toEqual([{ expected_run: 2 }, {}]));
  every.mockRestore();
});
test.each(["at once", "later, by the engine"])("a sale for the run before is refused %s, and the next run is shown by then: the words are for the run it named", async (when) => {
  await open([second, ended]);
  await tap("sell-all"); await screen.findByTestId("sell-confirm");
  if (when === "at once") refuse(); else (api.commandResult as jest.Mock).mockResolvedValue(REFUSED);
  list = [third, { ...second, status: "ended" }, ended];
  await fireEvent.press(screen.getByTestId("sell-confirm"));
  expect(await screen.findByText(/^For Paper 3, the run in progress\./)).toBeTruthy();
  expect(await screen.findByText("Not done: this was for the run before the one shown now, and that run is over. Press again if you want it for this run.")).toBeTruthy();
});
test.each([["with an old pick", "1"], ["with no pick", undefined]])("a new run starts while the question is open, %s: it closes, nothing is sent, the page says so", async (_t, pick) => {
  const { qc } = await open([second, ended], pick);
  await tap("sell-all");
  await screen.findByText(/^This ends Paper 2/);
  list = [third, { ...second, status: "ended" }, ended]; await reread(qc);
  expect(await screen.findByText(/^Another run is on the screen now \(Paper 3\), so the question was closed\. Nothing was sent\./)).toBeTruthy();
  await waitFor(() => expect(screen.queryByTestId("sell-confirm")).toBeNull());
  expect(kinds()).toEqual([]);
  expect(screen.getByText(/^For Paper 3, the run in progress\./)).toBeTruthy();
});
