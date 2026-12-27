// Audit round 42: the Rules screens' lists and "Retire", with the real screens and stand-in answers of the server.
import { act, fireEvent, screen } from "@testing-library/react-native";
import * as router_ from "expo-router";
import { ListsScreen } from "../rules/ListsScreen";
import { RuleScreen } from "../rules/RuleScreen";
import { draw, makeFrame } from "../testkit/render";
import * as webapi from "../webapi";

type Answer = unknown | ((a: Record<string, unknown>) => unknown);
const server = webapi as unknown as { __answers: Record<string, Answer>; __calls: [string, Record<string, unknown>][] };
jest.mock("../webapi", () => {
  const core = jest.requireActual("../../../web/src/lib/apiCore");
  const answers: Record<string, unknown> = {}, calls: unknown[] = [];
  const call = async (fn: string, args: Record<string, unknown> = {}) => {
    calls.push([fn, args]);
    if (!(fn in answers)) return { data: null, error: { code: "PGRST202", message: "Could not find the function" } };
    try { const a = answers[fn]; return { data: typeof a === "function" ? await a(args) : a, error: null }; } catch (e) { return { data: null, error: e }; }
  };
  const rpc = core.rpcOn(call);
  return { __esModule: true, __answers: answers, __calls: calls, api: { ...core.makeApi(call), runTickerCheck: async () => null, stockSummary: async () => null },
    optionalRpc: (fn: string, a?: Record<string, unknown>) => core.optional(() => rpc(fn, a)), supa: { functions: { invoke: async () => ({ data: answers["rule-draft"] ?? null, error: null }) } } };
});
const route = (router_ as unknown as { __route: { path: string; params: Record<string, string> } }).__route;

const FIELDS = { universe: { kind: "sp500" }, signals: ["mom_12_1"], holds: { top: 30, keep_until_rank: 54 }, cadence: { every: "week", day: "tue" }, filter: "none", why: "Steady leaders keep leading." };
const rule = (id: number, name: string, state: string, over: object = {}) => ({ id, name, state, parent_id: null, fields: FIELDS, created_at: "2026-12-12T19:00:00Z", updated_at: "2026-12-12T19:00:00Z", frozen_at: state === "draft" ? null : "2026-12-12T20:00:00Z", retired_at: null,
  readback: null, plan_sha256: state === "draft" ? "a".repeat(64) : null, prereg_sha256: null, blocked_by: [], can_freeze: state === "draft", test: state === "draft" ? null : { state: "queued", idea_no: 1 }, result: null, ...over });
const BUDGET = { limit: 3, used: 1, left: 2, month: "2026-12", resets_on: "2027-01-01" };
const answer = (r: ReturnType<typeof rule>) => ({ rule: r, plan_text: "The plan", prereg_text: null, request: r.test, result: r.result, result_note: null });
function serve(rules: ReturnType<typeof rule>[]) {
  Object.assign(server.__answers, {
    kb_rules: () => ({ rules, budget: BUDGET, menu: null, lists: [{ id: 3, name: "Chips", size: 6 }], max_rules: 50 }),
    kb_rule_result: (a: { p_id: unknown }) => { const r = rules.find((x) => String(x.id) === String(a.p_id)); return r ? answer(r) : null; },
    kb_rule_freeze: (a: { p_id: unknown }) => { const r = rules.find((x) => String(x.id) === String(a.p_id))!; Object.assign(r, { state: "frozen", frozen_at: "2026-12-12T21:00:00Z", test: { state: "queued", idea_no: 7 } }); return { rule: r, request_id: 1, state: "queued", idea_no: 7, prereg_sha256: "d".repeat(64), budget: { ...BUDGET, left: 1 } }; },
    kb_ticker_lists: { max_tickers: 40, max_lists: 20, min_only: 5, lists: [{ name: "Chips", updated_at: "2026-12-10T10:00:00Z", symbols: ["NVDA", "AMD", "AVGO", "MU", "INTC", "QCOM"].map((symbol) => ({ symbol, status: "accepted", in_catalogue: true, reason: null, etf: null, name: null })) }] },
  });
}

beforeEach(() => { for (const k of Object.keys(server.__answers)) delete server.__answers[k]; server.__calls.length = 0; route.params = {}; localStorage.clear(); jest.clearAllMocks(); });

const RESULT = { verdict: "did_not_pass", marks: { s1_after_costs: true, s2_doubled_costs: true, s3_chance: null, s4_luck: false, s5_point_in_time: false }, after_costs_vs_spy: 1.1, doubled_costs_vs_spy: 0.2, luck_range: [-2, 4.1], exposure_pct: 82, window: { from: "2016-01-01", to: "2025-06-30" },
  deepest_fall: 18, spy_deepest_fall: 24, trades_week: 6, idea_no_user: 2, idea_no_programme: 31, holdout: { kept_unseen_from: "2025-07-01", final_check_used: false }, chart: Array.from({ length: 30 }, (_, i) => ({ date: `20${16 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}-01`, rule: 100 + i, spy_same_exposure: 100 + i * 0.8 })) };

const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
test("R42 a new list half typed, and the app is ended by the phone", async () => {
  serve([]); server.__answers.kb_check_ticker = (a: Record<string, unknown>) => ({ symbol: a.p_symbol, status: "accepted", in_catalogue: true, reason: null, name: null });
  const d = await draw(<ListsScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: "New list" }));
  await fireEvent.changeText(screen.getByLabelText("List name"), "Drinks");
  await fireEvent.changeText(screen.getByLabelText("Add stocks"), "KO, PEP, MCD, WMT, COST, ");
  await wait(200);
  const before = screen.queryAllByRole("button", { name: /^Remove / }).length;
  await d.unmount(); await wait(50); // ended: only what is stored on the phone is left
  route.params = {}; await draw(<ListsScreen />, { frame: makeFrame() }); await wait(200);
  const first = screen.queryByLabelText("List name") !== null;
  if (!first) await fireEvent.press(await screen.findByRole("button", { name: "New list" }));
  await wait(200);
  expect(screen.getByLabelText("List name").props.value).toBe("Drinks");
  expect(screen.queryAllByRole("button", { name: /^Remove / })).toHaveLength(before);
});
test("R42-WEB-1 on the phone: a list opened before, changed elsewhere, opened again", async () => {
  serve([]); const make = (syms: string[], at: string) => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: [{ name: "Chips", updated_at: at, symbols: syms.map((symbol) => ({ symbol, status: "accepted", in_catalogue: true, reason: null, etf: null, name: null })) }] });
  const five = ["NVDA", "AMD", "AVGO", "MU", "INTC"]; let saved: string[] | null = null;
  server.__answers.kb_ticker_lists = make(five, "2026-12-10T10:00:00Z"); server.__answers.kb_save_ticker_list = (a: Record<string, unknown>) => { saved = a.p_symbols as string[]; return { ok: true }; };
  const d = await draw(<ListsScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: /^Chips/ })); await wait(100);
  await fireEvent.press(screen.getByRole("link", { name: "Back to My lists" })); await wait(50);
  server.__answers.kb_ticker_lists = make([...five, "QCOM", "TXN"], "2026-12-11T10:00:00Z"); await act(async () => { await d.qc.invalidateQueries({ queryKey: ["tickerLists"] }); }); await wait(50);
  const row = screen.queryAllByText(/7 stocks/).length > 0;
  await fireEvent.press(screen.getByRole("button", { name: /^Chips/ })); await wait(100);
  const shown = screen.queryAllByRole("button", { name: /^Remove / }).length, b = screen.queryByRole("button", { name: "Save changes" });
  if (b) { await fireEvent.press(b); await wait(100); }
  expect([row, shown, b, saved]).toEqual([true, 7, null, null]);
});
type N = string | null | N[] | { type: string; children: N }; const words = (n: N): string => (n == null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : words(n.children));
const modals = (n: N): N[] => (n == null || typeof n === "string" ? [] : Array.isArray(n) ? n.flatMap(modals) : [...(n.type === "Modal" || n.type === "RCTModalHostView" ? [n] : []), ...modals(n.children)]);
test.each([["refused", { message: "a rule waiting for or in its test cannot be retired; wait for the result", code: "55000" }, false], ["lost, but done", { message: "Network request failed" }, true]])("R42 retiring, %s: the sheet says why, or it is gone", async (n, e, done) => {
  let state = "tested"; const make = () => rule(2, "Quality dip", state, { test: { state: "done", idea_no: 2 }, result: RESULT });
  serve([make()]);
  server.__answers.kb_rule_retire = () => { if (done) { state = "retired"; serve([make()]); } throw e; };
  route.params = { id: "2" }; await draw(<RuleScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: /^Retire…/ }));
  await fireEvent.press(screen.getByRole("button", { name: "Retire the rule" }));
  await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
  const sheet = modals(screen.toJSON() as N).map(words).join(" || "), all = words(screen.toJSON() as N);
  if (!done) { expect(sheet).toMatch(/Not done/); return; }
  expect(sheet).toBe(""); // done after all: nothing asks any more, and the page says Retired
  expect(all).toMatch(/^.{0,900}Retired/);
});
const accept = () => { server.__answers.kb_check_ticker = (a: Record<string, unknown>) => ({ symbol: a.p_symbol, status: a.p_symbol === "ZZZZ" ? "refused" : "accepted", in_catalogue: true, reason: a.p_symbol === "ZZZZ" ? "unknown" : null, name: null }); };
const tiles = () => screen.queryAllByRole("button", { name: /^Remove / }).map((b) => String(b.props.accessibilityLabel).slice(7));
const start = async () => { route.params = {}; const d = await draw(<ListsScreen />, { frame: makeFrame() }); await wait(150); return d; };
const type_ = async (name: string, syms: string) => { await fireEvent.press(await screen.findByRole("button", { name: "New list" })); await fireEvent.changeText(screen.getByLabelText("List name"), name); await fireEvent.changeText(screen.getByLabelText("Add stocks"), syms); await wait(200); };
const back = async () => { await fireEvent.press(screen.getByRole("link", { name: "Back to My lists" })); await wait(80); };
const kept = () => localStorage.getItem("kb.list-typed.v1");
test("P1: app ended; a saved list is looked at first, then New list", async () => {
  serve([]); accept(); const d = await start(); await type_("Drinks", "NVDA, AMD, KO, PEP, MCD, "); expect(tiles()).toHaveLength(5);
  await d.unmount(); await start();
  await fireEvent.press(await screen.findByRole("button", { name: /^Chips/ })); await wait(150); await back();
  await fireEvent.press(await screen.findByRole("button", { name: "New list" })); await wait(200);
 
  expect(tiles()).toEqual(["NVDA", "AMD", "KO", "PEP", "MCD"]);
});
test("P2: refused ticker, name in use, saved, not again", async () => {
  serve([]); accept(); server.__answers.kb_save_ticker_list = () => { return { ok: true }; };
  const d = await start(); await type_("Chips", "KO, ZZZZ, PEP, "); await fireEvent.press(screen.getByRole("button", { name: "Save list" })); await wait(150);
  expect(screen.queryAllByText(/already have a list/).length).toBe(1);
  await d.unmount(); const d2 = await start(); await fireEvent.press(await screen.findByRole("button", { name: "New list" })); await wait(200);
  expect(tiles().sort()).toEqual(["KO", "PEP", "ZZZZ"]);
  await fireEvent.changeText(screen.getByLabelText("List name"), "Drinks"); await fireEvent.press(screen.getByRole("button", { name: "Save list" })); await wait(200);
  expect(kept()).toBeNull(); await back(); await fireEvent.press(await screen.findByRole("button", { name: "New list" })); await wait(150);
  expect(tiles()).toEqual([]); void d2;
});
test("P3: forty stocks", async () => {
  serve([]); accept(); const syms = Array.from({ length: 40 }, (_, i) => `Q${String.fromCharCode(65 + Math.floor(i / 26))}${String.fromCharCode(65 + (i % 26))}`);
  const d = await start(); await type_("Many", syms.join(", ") + ", "); await d.unmount(); await start();
  await fireEvent.press(await screen.findByRole("button", { name: "New list" })); await wait(300); expect(tiles()).toHaveLength(40);
});
test("P4: forty typed, app ended, a saved list looked at first", async () => {
  serve([]); accept(); const syms = Array.from({ length: 40 }, (_, i) => `Q${String.fromCharCode(65 + Math.floor(i / 26))}${String.fromCharCode(65 + (i % 26))}`);
  const d = await start(); await type_("Many", syms.join(", ") + ", "); await d.unmount(); await start();
  await fireEvent.press(await screen.findByRole("button", { name: /^Chips/ })); await wait(150); await back();
  await fireEvent.press(await screen.findByRole("button", { name: "New list" })); await wait(300); expect(tiles()).toHaveLength(40);
});
