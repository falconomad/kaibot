// Audit loop, round 8, on the phones (the web's: apps/web/src/auditloop8.dom.test.tsx).
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import type { SideRun } from "@kaibot/shared/profiles/types";
import { NextClose } from "../portfolio/Blocks";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { RunMenu } from "../profiles/RunMenu";
import { SideRunScreen } from "../profiles/SideRunScreen";
import { RunProvider, pageOfRun, useFrame } from "../run";
import { SettingsScreen } from "../settings/SettingsScreen";
import { T } from "../ui/Text";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

const { __route, router } = jest.requireMock("expo-router");
const mockNet = { answers: {} as Record<string, unknown>, asked: [] as string[] };
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: (_t, k: string) => (k in mockNet.answers ? async () => { mockNet.asked.push(k); return mockNet.answers[k]; } : () => new Promise(() => {})) }) }));
beforeEach(() => { localStorage.clear(); __route.params = {}; __route.path = "/"; mockNet.answers = {}; mockNet.asked = []; });
afterEach(() => { jest.useRealTimers(); });

// ---------------------------------------------------------------- R8-APP-4
const side = (o: Partial<SideRun> = {}): SideRun => ({ id: 5, role: "side", simulated: true, label: "Side run: simulated, not sent to Alpaca", status: "ended", end_reason: "run_end", amount_usd: 10_000, created_at: "2026-12-01T20:00:00Z",
  finished_at: "2026-12-17T01:30:00Z", profile: { id: 8, kind: "custom", name: "Wild one", started_version: 1, current_version: 1 }, level: "aggressive", nets_off: [], market_filter_off: false, not_tested: true, last_session: "2026-12-16",
  equity: 7_875, day_change_pct: -4, total_change_pct: -21.25, positions: 0, note: null, note_at: null, ...o });
const STOPPED = side({ id: 3, status: "stopped", end_reason: "stopped by you", finished_at: "2026-12-10T15:00:00Z", profile: { id: 9, kind: "guided", name: "Try two", started_version: 1, current_version: 1 } });
const caps = (live: boolean) => ({ version: 1, kinds: [], fields: [], always_on: [], side_runs: live });
const known = (sides: SideRun[] | null, live = true) => [{ key: ["profileCaps"], data: caps(live) }, { key: ["sideRuns"], data: sides }, { key: ["runProfile", RUN.id], data: { run_id: RUN.id, profile: null } }, { key: ["profiles"], data: [] }];

test("R8-APP-4: the switcher lists a side run that ended, with why and when, and opens it", async () => {
  await draw(<RunMenu open onClose={() => {}} run={RUN} runs={[RUN]} overview={overview()} />, { frame: makeFrame(), seeds: known([STOPPED, side()]) });
  expect(screen.getByText("Side runs that ended")).toBeTruthy(); expect(screen.getByText("Ended at its end line on Wed 16 Dec")).toBeTruthy(); expect(screen.getByLabelText("−21.3% in all")).toBeTruthy(); expect(screen.queryByText("Try two")).toBeNull();
  fireEvent.press(screen.getByLabelText(/^Wild one, Custom.*Ended at its end line on Wed 16 Dec/));
  expect(router.push).toHaveBeenCalledWith("/side/5");
});
test("R8-APP-4: the evening job idle for a week: never 'coming soon' beside one that ended", async () => {
  await draw(<RunMenu open onClose={() => {}} run={RUN} runs={[RUN]} overview={overview()} />, { frame: makeFrame(), seeds: known([side()], false) });
  expect(screen.queryByText(/coming soon/)).toBeNull(); expect(screen.getByText(/has not run for a week\. A new side run can start/)).toBeTruthy();
});
test("R8-APP-4: Settings, Runs lists every side run; an older database has none and shows the page", async () => {
  __route.params = { s: "runs" };
  const r = await draw(<SettingsScreen />, { frame: makeFrame(), seeds: known([STOPPED, side()]) });
  expect(screen.getByText("Stopped by you on Thu 10 Dec")).toBeTruthy(); expect(screen.getByText("Ended at its end line on Wed 16 Dec")).toBeTruthy();
  await r.unmount();
  await draw(<SettingsScreen />, { frame: makeFrame(), seeds: known(null) });
  expect(screen.getByText(/^This run started on/)).toBeTruthy(); expect(screen.queryByText(/^Side runs/)).toBeNull();
});
test("R8-APP-4: its page says how far below its peak it closed", async () => {
  __route.params = { id: "5" };
  const day = (session: string, start_equity: number, close_equity: number) => ({ session, profile_version: 1, start_equity, close_equity, cash: 0, exposure: 1, costs: 0, positions: 0 });
  await draw(<SideRunScreen />, { frame: makeFrame(), seeds: [{ key: ["sideRun", 5], data: { label: "", run: side(), days: [day("2026-12-15", 10_000, 10_500), day("2026-12-16", 10_500, 7_875)], positions: [], ledger: [] } }, { key: ["runs"], data: [RUN] }] });
  expect(screen.getByText("Ended at its end line on Wed 16 Dec, 25.0% below its peak.")).toBeTruthy();
});

// ---------------------------------------------------------------- R8-APP-2
const OLD = { ...RUN, id: 3, label: "Old run", status: "ended", started_on: "2026-11-16", ended_on: "2026-12-07" } as typeof RUN, NEW = { ...RUN, id: 7, label: "New run", status: "running", started_on: "2026-12-07" } as typeof RUN;
const Which = () => <T testID="which">{useFrame()?.ctx.run.label ?? "none"}</T>;
test("R8-APP-2: a tapped notification shows the run it is about, whatever this phone picked before", async () => {
  mockNet.answers = { runs: [NEW, OLD], overview: overview(), book: null, health: { events: [], heartbeat: [], pending_commands: [] } };
  localStorage.setItem("kb.run", "3");
  await draw(<RunProvider><Which /></RunProvider>, { seeds: [{ key: ["runs"], data: [NEW, OLD] }] });
  expect(screen.getByTestId("which")).toHaveTextContent("Old run");
  await act(async () => { expect(pageOfRun("/activity?run=7")).toBe("/activity?symbol="); });
  await waitFor(() => expect(screen.getByTestId("which")).toHaveTextContent("New run")); expect(localStorage.getItem("kb.run")).toBeNull();
  await act(async () => { expect(pageOfRun("/activity?show=orders&run=3")).toBe("/activity?show=orders&symbol="); });
  await waitFor(() => expect(screen.getByTestId("which")).toHaveTextContent("Old run")); expect(localStorage.getItem("kb.run")).toBeNull(); // shown, not kept
  await act(async () => { expect(pageOfRun("/activity")).toBe("/activity?symbol="); }); // one from before the update names no run: the one in progress
  await waitFor(() => expect(screen.getByTestId("which")).toHaveTextContent("New run"));
  await act(async () => { expect([pageOfRun("/safety"), pageOfRun("/side/5"), pageOfRun("/")]).toEqual(["/safety", "/side/5", "/"]); });
  expect(screen.getByTestId("which")).toHaveTextContent("New run");
});
test("R8-APP-2: a run newer than the phone's list: the list is read again, then it is shown", async () => {
  mockNet.answers = { runs: [OLD], overview: overview(), book: null, health: { events: [], heartbeat: [], pending_commands: [] } };
  await draw(<RunProvider><Which /></RunProvider>, { seeds: [{ key: ["runs"], data: [OLD] }] });
  mockNet.answers.runs = [NEW, OLD]; localStorage.setItem("kb.run", "3");
  await act(async () => { pageOfRun("/activity?run=7"); });
  await waitFor(() => expect(screen.getByTestId("which")).toHaveTextContent("New run"));
});

// ---------------------------------------------------------------- R8-APP-3
test("R8-APP-3: a buy a pause held back says so once its close is over; never 'planned'", async () => {
  const o = { rule: "trend_momentum", fillsAt: "2026-12-23", symbol: "NEE", action: "buy" as const, sharesNow: 0, sharesTarget: 6, why: "rank", state: "planned" as const };
  await draw(<NextClose orders={[{ ...o, held: "entries blocked: the run is paused" }]} extra={[]} today="2026-12-23" />);
  expect(screen.getByText("not sent: buying was paused")).toBeTruthy(); expect(screen.queryByText("planned")).toBeNull();
});

// ---------------------------------------------------------------- R8-APP-5, -6
test("R8-APP-5: a run that moved to another level carries that level's name, and Settings says where it started", async () => {
  const own = { ...RUN, id: 7, level: "balanced", label: "Paper · Balanced · $10,000", amount_usd: 10_000, started_on: "2026-11-16", status: "running" } as typeof RUN;
  const o = { ...overview(), segments: [{ level: "balanced", from_session: "2026-11-16" }, { level: "aggressive", from_session: "2026-11-30" }] } as never;
  mockNet.answers = { runs: [own], overview: o, book: null, health: { events: [], heartbeat: [], pending_commands: [] } };
  const r = await draw(<RunProvider><Which /></RunProvider>, { seeds: [{ key: ["runs"], data: [own] }, { key: ["overview", 7], data: o }] });
  await waitFor(() => expect(screen.getByTestId("which")).toHaveTextContent("Paper · Hunter · $10,000")); await r.unmount();
  __route.params = { s: "runs" };
  await draw(<SettingsScreen />, { frame: makeFrame(o, own), seeds: known(null) });
  expect(screen.getByText(/^This run started on Mon 16 Nov with \$10,000\.00 at Balanced and moved to Hunter on Mon 30 Nov\. /)).toBeTruthy();
});
test("R9-APP-2: the engine has set the run's own level to the new one: still the true start, and the new level's name", async () => {
  const own = { ...RUN, id: 7, level: "aggressive", label: "Paper · Balanced · $10,000", amount_usd: 10_000, started_on: "2026-11-16", status: "running" } as typeof RUN;
  const o = { ...overview(), segments: [{ level: "balanced", from_session: "2026-11-14" }, { level: "aggressive", from_session: "2026-11-30" }] } as never;
  mockNet.answers = { runs: [own], overview: o, book: null, health: { events: [], heartbeat: [], pending_commands: [] } };
  const r = await draw(<RunProvider><Which /></RunProvider>, { seeds: [{ key: ["runs"], data: [own] }, { key: ["overview", 7], data: o }] });
  await waitFor(() => expect(screen.getByTestId("which")).toHaveTextContent("Paper · Hunter · $10,000")); await r.unmount();
  __route.params = { s: "runs" };
  await draw(<SettingsScreen />, { frame: makeFrame(o, own), seeds: known(null) });
  expect(screen.getByText(/^This run started on Mon 16 Nov with \$10,000\.00 at Balanced and moved to Hunter on Mon 30 Nov\. /)).toBeTruthy();
});
test("R8-APP-6: Closed before the first sale says nothing was sold yet", async () => {
  __route.params = { show: "closed" };
  await draw(<PortfolioScreen />, { frame: makeFrame(), seeds: [{ key: ["trades", RUN.id, 0], data: { total: 0, rows: [] } }, { key: ["md-sold", RUN.id, 50], data: [] }] });
  expect(screen.getByText("Nothing sold yet. A stock shows here once it is sold; what kaibo holds is under Open.")).toBeTruthy();
});
