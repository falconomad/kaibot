// Audit 8, round 3, on the phones (PH10-1, web audit8r3.dom.test.tsx): Pause buying and Sell everything stand on Safety for
// the run in progress, by its name, whatever run the owner looks at elsewhere. A command carries no run: it acts on the
// newest paper run that is scheduled, running or paused, so that is the one Safety must name.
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
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), book: jest.fn(async () => null), health: never, overview: jest.fn(), runs: jest.fn(), deadmanState: never, llmBudget: never, summarySpend: never, multidayPlan: never }, optionalRpc: jest.fn(async () => null) }; });
const command = api.command as jest.Mock, runs = api.runs as jest.Mock, kinds = () => command.mock.calls.map((c) => c[0]);
const ended: Run = { ...RUN, id: 1, label: "Paper 1", status: "ended", end_reason: "ended by user", ended_on: "2026-12-21" };
const second: Run = { ...RUN, id: 2, label: "Paper 2", started_on: "2026-12-22" }, third: Run = { ...RUN, id: 3, label: "Paper 3", started_on: "2026-12-24" };
let list: Run[] = [];
beforeEach(() => {
  localStorage.clear(); __route.path = "/safety"; command.mockReset(); command.mockResolvedValue({ queued: true });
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
test("the list can't be read again: the run it last named, and that a newer one would be hit instead", async () => {
  const { qc } = await open([second, ended], "1");
  await screen.findByTestId("pause");
  runs.mockRejectedValue(new Error("boom")); await reread(qc);
  expect(await screen.findByText(/If a new run has started since, they act on that one\./)).toBeTruthy();
  await tap("sell-all");
  await screen.findByTestId("sell-confirm");
  expect(screen.getAllByText(/If a new run has started since/, { includeHiddenElements: true }).length).toBeGreaterThan(1);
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
