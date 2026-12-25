// Audit loop, round 1, on the phones (the web's: apps/web/src/auditloop1.dom.test.tsx).
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { onlineManager } from "@tanstack/react-query";
import type { Capabilities } from "@kaibot/shared/profiles/custom/contract";
import { profilesRpc } from "@kaibot/shared/profiles/rpc";
import { useLevelChange } from "@kaibot/shared/useLevelChange";
import { ActivityScreen } from "../activity/ActivityScreen";
import { CurrentRuleScreen } from "../rules/CurrentRuleScreen";
import { SettingRow } from "../custom/rows";
import { RulesScreen } from "../rules/RulesScreen";
import { Controls } from "../safety/Controls";
import { SettingsScreen } from "../settings/SettingsScreen";
import allCaps from "../../tools/shots/builder_caps.json";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => {
  const never = jest.fn(() => new Promise(() => {}));
  return { api: { command: jest.fn(), commandResult: jest.fn(async () => ({ state: "unknown" })), overview: jest.fn(async () => { throw new Error("down"); }), book: jest.fn(async () => ({ session: "2026-12-10", positions: [{ symbol: "AAPL" }], invested: 100 })), bookClosed: jest.fn(async () => []), multidayPlan: jest.fn(async () => []), tape: jest.fn(async () => []),
    health: never, deadmanState: never, runs: never, llmBudget: never, summarySpend: never }, optionalRpc: jest.fn(async () => null) };
});
const OPEN = Date.parse("2026-12-10T15:30:00Z");
beforeEach(() => localStorage.clear());
afterEach(() => { jest.restoreAllMocks(); onlineManager.setOnline(true); });

test.each([[true, "The market is open: the orders go out now, within about 10 seconds."], [false, null]])("R1-PHONE-1: the question of the sale, connected: %s", async (on, words) => {
  jest.spyOn(Date, "now").mockReturnValue(OPEN); onlineManager.setOnline(on);
  const o = { ...overview(), heartbeat: [{ process: "engine", ts: new Date(OPEN - 5000).toISOString(), detail: { state: "running" } }] } as unknown as ReturnType<typeof overview>;
  await draw(<Controls run={RUN} overview={o} />, { frame: makeFrame(o, RUN, { online: on }), seeds: [{ key: ["overview", RUN.id], data: o }, { key: ["book", RUN.id], data: { session: "2026-12-09", positions: [{ symbol: "AAPL" }], invested: 100 } }] });
  await fireEvent.press(screen.getByRole("button", { name: "Sell everything and end the run…" }));
  if (words) expect(screen.getByText(words)).toBeTruthy();
  else { expect(screen.queryByText(/orders go out now/)).toBeNull(); expect(screen.getByText(/can't tell/)).toBeTruthy(); }
});

test("R1-PHONE-2: Activity says that it could not be read again, and offers it", async () => {
  const tape = api.tape as jest.Mock;
  tape.mockResolvedValueOnce([{ kind: "fill", ts: "2026-12-10T20:59:00Z", trade_id: 5, symbol: "NVDA", side: "sell", qty: 3, price: 150, exit_reason: "target", source: "intraday", pnl_usd: 38.2, strategy: "trend_momentum", coid: "x1" }]);
  const r = await draw(<ActivityScreen />, { frame: makeFrame() }), words = /^The activity can't be read again right now\. These are the rows read before\.$/;
  expect(await screen.findByRole("button", { name: /Sold NVDA/ })).toBeTruthy();
  expect(screen.queryByText(words)).toBeNull();
  tape.mockRejectedValue(new Error("statement timeout"));
  await act(async () => { await r.qc.refetchQueries({ queryKey: ["tape", RUN.id] }); });
  expect(await screen.findByText(words)).toBeTruthy();
  expect(screen.getByRole("button", { name: /Sold NVDA/ })).toBeTruthy();
  const before = tape.mock.calls.length;
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(tape.mock.calls.length).toBeGreaterThan(before);
  tape.mockResolvedValue([]);
});
test("R1-PHONE-2: with older rows loaded, the newest page that can't be read again is said too", async () => {
  const at = (i: number) => new Date(Date.parse("2026-12-10T20:59:00Z") - i * 60_000).toISOString(), tape = api.tape as jest.Mock;
  const rows = (from: number, n: number) => Array.from({ length: n }, (_, i) => ({ kind: "fill", ts: at(from + i), trade_id: from + i, symbol: "NVDA", side: "sell", qty: 3, price: 150, exit_reason: "target", source: "intraday", pnl_usd: 1, strategy: "trend_momentum", coid: `x${from + i}` }));
  let headFails = false;
  tape.mockImplementation(async (_run: number, n: number, before?: string) => { if (before) return rows(n, 3); if (headFails) throw new Error("statement timeout"); return rows(0, n); });
  const r = await draw(<ActivityScreen />, { frame: makeFrame() }), words = /^The activity can't be read again right now\./;
  await fireEvent.press(await screen.findByRole("button", { name: "Older" }));
  await waitFor(() => expect(r.qc.getQueryState(["tape-head", RUN.id])?.status).toBe("success"));
  expect(screen.queryByText(words)).toBeNull();
  headFails = true;
  await act(async () => { await r.qc.refetchQueries({ queryKey: ["tape-head", RUN.id] }); });
  expect(await screen.findByText(words)).toBeTruthy();
  tape.mockImplementation(async () => []);
});

test("R1-PHONE-3: one failed re-read keeps the saved rules on the page", async () => {
  jest.spyOn(profilesRpc, "capabilities").mockResolvedValue(null as never);
  const list = jest.spyOn(profilesRpc, "list").mockResolvedValue([{ id: 3, name: "Steady growers", kind: "custom", version: 2, active_run_id: null, nets_off: [], effective: { level: "balanced" }, current: { settings: {} } }] as never);
  const r = await draw(<RulesScreen />, { frame: makeFrame() });
  expect(await screen.findByText("Steady growers")).toBeTruthy();
  list.mockRejectedValue(new Error("statement timeout"));
  await act(async () => { await r.qc.refetchQueries({ queryKey: ["profiles"] }); await new Promise((x) => setTimeout(x, 50)); });
  expect(r.qc.getQueryState(["profiles"])?.status).toBe("error");
  expect(screen.getByText("Steady growers")).toBeTruthy();
  expect(screen.queryByText("Couldn't load your rules")).toBeNull();
});

test.each([["running", {}, "Running on paper"], ["ended", { status: "ended" }, "Ended"], ["a replay", { kind: "replay", status: "ended" }, "Replay"]])("R1-WEBSITE-2: Rules and the rule's own page name the state of the run: %s", async (_n, over, word) => {
  jest.spyOn(profilesRpc, "capabilities").mockResolvedValue(null as never); jest.spyOn(profilesRpc, "list").mockResolvedValue([] as never); jest.spyOn(profilesRpc, "runProfile").mockResolvedValue(null as never);
  const run = { ...RUN, ...over } as typeof RUN, frame = makeFrame(overview(), run);
  const rules = await draw(<RulesScreen />, { frame });
  expect(await screen.findByText("Trend momentum")).toBeTruthy();
  for (const w of ["Running on paper", "Ended", "Replay"]) expect(screen.queryAllByText(w)).toHaveLength(w === word ? 1 : 0);
  await rules.unmount();
  await draw(<CurrentRuleScreen />, { frame });
  expect(await screen.findByText("Trend momentum")).toBeTruthy();
  for (const w of ["Running on paper", "Ended", "Replay"]) expect(screen.queryAllByText(w)).toHaveLength(w === word ? 1 : 0);
});

test("a rule at its own end line has ended, and its record is not \"so far\", while the run goes on", async () => {
  jest.spyOn(profilesRpc, "runProfile").mockResolvedValue(null as never);
  const o = { ...overview(), heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { multi_day: { book: "ended", rules: {}, book_line: { run_id: RUN.id, equity: 7300, peak: 10_000, drawdown_pct: 27, end_pct: 27, ended: true } } } }] } as unknown as ReturnType<typeof overview>;
  await draw(<CurrentRuleScreen />, { frame: makeFrame(o) });
  expect(await screen.findByText("Ended")).toBeTruthy();
  expect(screen.getByText("On paper")).toBeTruthy(); expect(screen.queryByText("On paper so far")).toBeNull();
});

test("R1-WEBSITE-5: a run whose profile could not be read is not called kaibo default: header, menu, Settings", async () => {
  jest.spyOn(profilesRpc, "runProfile").mockRejectedValue(new Error("statement timeout")); jest.spyOn(profilesRpc, "capabilities").mockResolvedValue(null as never);
  jest.spyOn(profilesRpc, "list").mockResolvedValue([] as never); __route.params = { s: "runs" };
  const r = await draw(<SettingsScreen />, { frame: makeFrame() });
  await waitFor(() => expect(r.qc.getQueryState(["runProfile", RUN.id])?.status).toBe("error"));
  await fireEvent.press(await screen.findByRole("button", { name: `Run: Run ${RUN.id}. Change run` }));
  expect(await screen.findByRole("button", { name: new RegExp(`^Run ${RUN.id}, main run, shown`) })).toBeTruthy();
  expect(screen.getAllByText("running").length).toBeGreaterThan(0);
  expect(screen.queryByText(/^kaibo default/)).toBeNull();
  __route.params = {};
});

test("R1-DATABASE-2: a level that is saved but was not queued is not called sent", async () => {
  jest.spyOn(profilesRpc, "runProfile").mockResolvedValue({ run_id: RUN.id, profile: { id: 8, kind: "guided", name: "Guided", archived: false, started_version: 1, current_version: 2, pending: false, current: { settings: { level: "balanced" }, effective: {}, nets_off: [], market_filter_off: false } } } as never);
  jest.spyOn(profilesRpc, "list").mockResolvedValue([{ id: 8, kind: "guided", active_run_id: RUN.id }] as never);
  jest.spyOn(profilesRpc, "save").mockResolvedValue({ id: 8, saved: false, level_change_queued: false } as never);
  let x!: ReturnType<typeof useLevelChange>;
  const Use = () => { x = useLevelChange({ run: RUN, overview: overview(), offline: false, onSent: () => {} }); return null; };
  await draw(<Use />, { frame: makeFrame() });
  await act(async () => { x.cmd.mutate("aggressive"); });
  await waitFor(() => expect(x.failed).toMatch(/^Not sent: this level is saved in the rule, but the run is not at it\./));
  expect(x.receipt).toBeNull();
});

test.each([["weekly", /^Buys in 3 steps over 3 weeks/], ["monthly", /^On a decision day in the first 2 weeks after a weak market it buys only part\. Later it buys everything at once\.$/]])("R1-QUANT-4: Come back slowly, for a rule that decides %s", async (schedule, words) => {
  const caps = allCaps as unknown as Capabilities, f = caps.fields.find((x) => x.key === "market_come_back")!;
  await draw(<SettingRow f={f} ctx={{ caps, eff: { schedule, market_come_back: true }, base: null, busy: false, errors: {}, set: () => {}, invalid: () => {} }} />, { frame: makeFrame() });
  expect(screen.getByText(words)).toBeTruthy();
});
