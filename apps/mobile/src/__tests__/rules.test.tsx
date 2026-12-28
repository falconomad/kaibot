// The Rules screens, as an iPhone and as an Android phone: what each state says, and that a level change and an
// experiment go out once, with the server's own functions, only after their confirmation.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { router } from "expo-router";
import * as router_ from "expo-router";
import { BackHandler } from "react-native";
import { drafts, forgetDrafts, keepDraft } from "@kaibot/shared/profiles/builder/drafts";
import { CurrentRuleScreen } from "../rules/CurrentRuleScreen";
import { ExperimentScreen } from "../rules/ExperimentScreen";
import { ListsScreen } from "../rules/ListsScreen";
import { RuleScreen } from "../rules/RuleScreen";
import { RulesScreen } from "../rules/RulesScreen";
import builderCaps from "../../tools/shots/builder_caps.json";
import { overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { valueAt } from "../ui/Slider";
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
const sent = (fn: string) => server.__calls.filter(([f]) => f === fn);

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
const open = (id: string, ui = <RuleScreen />) => { route.params = { id }; return draw(ui, { frame: makeFrame() }); };

beforeEach(() => { for (const k of Object.keys(server.__answers)) delete server.__answers[k]; server.__calls.length = 0; route.params = {}; localStorage.clear(); forgetDrafts(); jest.clearAllMocks(); });
afterEach(() => { jest.useRealTimers(); });

const mine = (over = {}) => ({ id: 12, kind: "custom", name: "My tech mix", version: 3, settings: {}, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null, created_at: "2026-12-01T20:00:00Z", updated_at: "2026-12-01T20:00:00Z", ...over });
test("the Rules page: what runs, New rule, unfinished rules first, saved rules, old cards with Use, stock lists", async () => {
  serve([rule(5, "Low swings", "draft"), rule(1, "12-month trend", "frozen")]);
  server.__answers.kb_profile_list = [mine()]; server.__answers.kb_side_run_list = [];
  keepDraft({ key: "half", id: null, base: null, name: "Half-built idea", settings: {}, step: "market", seen: 4 });
  await draw(<RulesScreen />, { frame: makeFrame() });
  expect(await screen.findByText("My tech mix")).toBeTruthy();
  expect(screen.getByText("Trend momentum")).toBeTruthy();
  expect(screen.getByText("Not finished: 4 of 12 steps")).toBeTruthy();
  expect(screen.getByText("Not running · version 3")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "New rule" }));
  expect(router.push).toHaveBeenLastCalledWith("/rule/rules/new");
  await fireEvent.press(await screen.findByRole("button", { name: "Use Low swings for a new rule" }));
  expect(router.push).toHaveBeenLastCalledWith("/rule/rules/new?card=5");
  await fireEvent.press(screen.getByRole("button", { name: "More for Half-built idea" }));
  expect(await screen.findByText("Delete Half-built idea?")).toBeTruthy();
  expect(drafts()).toHaveLength(1); // nothing before the answer
  await fireEvent.press(screen.getByRole("button", { name: "Delete it" }));
  await waitFor(() => expect(drafts()).toHaveLength(0));
  expect(await screen.findByText("Chips")).toBeTruthy();
});
test("nothing yet: it says what New rule does, and offers a list", async () => {
  serve([]);
  server.__answers.kb_ticker_lists = { max_tickers: 40, max_lists: 20, min_only: 5, lists: [] };
  server.__answers.kb_rules = { rules: [], budget: BUDGET, menu: null, lists: [], max_rules: 50 };
  server.__answers.kb_profile_list = [];
  await draw(<RulesScreen />, { frame: makeFrame() });
  expect(await screen.findByText(/^None yet\. New rule takes you through it in 12 short steps/)).toBeTruthy();
  expect(await screen.findByText("Make a list")).toBeTruthy();
  expect(screen.queryByText("My old rule cards")).toBeNull();
});
test("the old cards do not load: the words and a way to try again", async () => {
  server.__answers.kb_rules = () => { throw { message: "permission denied", code: "42501" }; };
  await draw(<RulesScreen />, { frame: makeFrame() });
  expect(await screen.findByText("Couldn't load your old rule cards and stock lists")).toBeTruthy();
  serve([rule(5, "Low swings", "draft")]);
  await fireEvent.press(screen.getAllByRole("button", { name: "Try again" }).at(-1)!);
  expect(await screen.findByRole("button", { name: "Use Low swings for a new rule" })).toBeTruthy();
});
test("an old card that was never tested opens as a new rule; a tested one keeps its page and can be used", async () => {
  serve([rule(5, "Low swings", "draft"), rule(2, "Quality dip", "tested", { test: { state: "done", idea_no: 2 }, result: RESULT })]);
  await open("5");
  await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/rule/rules/new?card=5"));
  await open("2");
  await fireEvent.press(await screen.findByRole("button", { name: /^Use in a new rule/ }));
  expect(router.push).toHaveBeenLastCalledWith("/rule/rules/new?card=2");
});

const RESULT = { verdict: "did_not_pass", marks: { s1_after_costs: true, s2_doubled_costs: true, s3_chance: null, s4_luck: false, s5_point_in_time: false }, after_costs_vs_spy: 1.1, doubled_costs_vs_spy: 0.2, luck_range: [-2, 4.1], exposure_pct: 82, window: { from: "2016-01-01", to: "2025-06-30" },
  deepest_fall: 18, spy_deepest_fall: 24, trades_week: 6, idea_no_user: 2, idea_no_programme: 31, holdout: { kept_unseen_from: "2025-07-01", final_check_used: false }, chart: Array.from({ length: 30 }, (_, i) => ({ date: `20${16 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}-01`, rule: 100 + i, spy_same_exposure: 100 + i * 0.8 })) };
test("a result: the verdict first, the five marks in words (one not judged), and no way to an experiment", async () => {
  serve([rule(2, "Quality dip", "tested", { test: { state: "done", idea_no: 2 }, result: RESULT })]);
  await open("2");
  expect(await screen.findByText("Did not pass")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull(); // a result, not an alarm
  expect(screen.getByText("2 of 5 met")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Against random picks: not judged" }));
  expect(screen.getByText(/This test could not judge it\./)).toBeTruthy();
  expect(screen.getByLabelText(/^From 100 at the start: the rule ends at 129/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Run as a paper experiment/ })).toBeNull();
});
test("retiring asks first and is sent once", async () => {
  serve([rule(2, "Quality dip", "tested", { test: { state: "done", idea_no: 2 }, result: RESULT })]);
  server.__answers.kb_rule_retire = () => rule(2, "Quality dip", "retired");
  await open("2");
  await fireEvent.press(await screen.findByRole("button", { name: /^Retire…/ }));
  expect(sent("kb_rule_retire")).toHaveLength(0);
  await fireEvent.press(screen.getByRole("button", { name: "Retire the rule" }));
  await waitFor(() => expect(sent("kb_rule_retire")).toHaveLength(1));
});
test("a rule that is not saved here, and one that cannot be read", async () => {
  serve([]);
  await open("44");
  expect(await screen.findByText("Rule not found")).toBeTruthy();
  server.__answers.kb_rule_result = () => { throw { message: "boom", code: "XX000" }; };
  await open("45");
  expect(await screen.findByText(/Couldn't load this rule\. kaibo keeps trading\./)).toBeTruthy();
});

test("the paper experiment: off is said first, the tick comes before the request, a retry keeps the key", async () => {
  serve([rule(3, "Calm leaders", "tested", { test: { state: "done", idea_no: 3 }, result: { ...RESULT, verdict: "passed" } })]);
  let n = 0;
  server.__answers.kb_rule_experiment_start = () => { if (!n++) throw { message: "timeout", code: "XX000" }; return { id: 1 }; };
  await open("3", <ExperimentScreen />);
  expect(await screen.findByText(/^Paper experiments are not switched on yet/)).toBeTruthy();
  const go = () => screen.getByRole("button", { name: "Request it" });
  expect(go()).toBeDisabled();
  await fireEvent.press(screen.getByRole("checkbox"));
  await fireEvent.press(go());
  await waitFor(() => expect(server.__calls.filter(([f]) => /experiment/.test(f))).toHaveLength(1));
  await waitFor(() => expect(go()).toBeEnabled());
  await fireEvent.press(go());
  await waitFor(() => expect(server.__calls.filter(([f]) => /experiment/.test(f))).toHaveLength(2));
  const [a, b] = server.__calls.filter(([f]) => /experiment/.test(f)).map(([, x]) => Object.entries(x).find(([k]) => /idem/.test(k))![1]);
  expect(a).toBe(b);
});

test("the paper experiment, a lost answer: it may have arrived, and the rule is read again", async () => {
  serve([rule(3, "Calm leaders", "tested", { test: { state: "done", idea_no: 3 }, result: { ...RESULT, verdict: "passed" } })]);
  server.__answers.kb_rule_start_experiment = () => { throw LOST; };
  await open("3", <ExperimentScreen />);
  await fireEvent.press(await screen.findByRole("checkbox"));
  const reads = sent("kb_rule_result").length;
  await fireEvent.press(screen.getByRole("button", { name: "Request it" }));
  expect(await screen.findByText(MAYBE)).toBeTruthy();
  await waitFor(() => expect(sent("kb_rule_result")).toHaveLength(reads + 1));
});
test("change level: choosing sends nothing; the button names the change and sends one set_level with one key", async () => {
  server.__answers.kb_command = { queued: true };
  await draw(<CurrentRuleScreen />, { frame: makeFrame(overview({ segments: [] } as never)) });
  await fireEvent.press(await screen.findByRole("button", { name: "Change level" }));
  expect(screen.getByRole("button", { name: "Choose another level" })).toBeDisabled();
  const steady = screen.getAllByRole("radio").find((r) => !/Current/.test(r.props.accessibilityLabel))!;
  await fireEvent.press(steady);
  expect(sent("kb_command")).toHaveLength(0);
  await fireEvent.press(screen.getByRole("button", { name: /^(Change to|End the rule)/ }));
  await waitFor(() => expect(sent("kb_command")).toHaveLength(1));
  expect(sent("kb_command")[0][1]).toMatchObject({ p_kind: "set_level", p_idem: expect.any(String) });
});
const LOST = { message: "TypeError: Network request failed", code: "" }, MAYBE = "No answer came, and it may have arrived: check what is shown here before you try again.";
test.each([["lost", LOST, MAYBE], ["refused", { message: "this run has ended", code: "55000" }, "Not sent: this run has ended."]])("change level, %s: \"not sent\" only when the server refused", async (_n, e, words) => {
  server.__answers.kb_command = () => { throw e; };
  await draw(<CurrentRuleScreen />, { frame: makeFrame(overview({ segments: [] } as never)) });
  await fireEvent.press(await screen.findByRole("button", { name: "Change level" }));
  await fireEvent.press(screen.getAllByRole("radio").find((r) => !/Current/.test(r.props.accessibilityLabel))!);
  await fireEvent.press(screen.getByRole("button", { name: /^(Change to|End the rule)/ }));
  expect(await screen.findByText(words)).toBeTruthy();
});
test.each([["lost", LOST, MAYBE, 2], ["refused", { message: "a retired rule stays retired", code: "55000" }, "Not done: a retired rule stays retired.", 1]])("retiring, %s", async (_n, e, words, reads) => {
  serve([rule(2, "Quality dip", "tested", { test: { state: "done", idea_no: 2 }, result: RESULT })]);
  server.__answers.kb_rule_retire = () => { throw e; };
  await open("2");
  await fireEvent.press(await screen.findByRole("button", { name: /^Retire…/ }));
  await fireEvent.press(screen.getByRole("button", { name: "Retire the rule" }));
  expect(await screen.findByText(words)).toBeTruthy();
  await waitFor(() => expect(sent("kb_rule_result")).toHaveLength(reads));
});
test("halted: the level cannot be changed, and it says why", async () => {
  const f = makeFrame(overview({ segments: [] } as never));
  await draw(<CurrentRuleScreen />, { frame: { ...f, ctx: { ...f.ctx, red: ["Daily loss limit"] } } });
  expect(await screen.findByRole("button", { name: "Change level" })).toBeDisabled();
  expect(screen.getByText("Change level waits until the problem above is cleared.")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: /No level change until this is cleared/ }));
  expect(router.dismissTo).toHaveBeenCalledWith("/safety");
});

test("My lists: a removed ticker can be put back, a save sends the accepted ones, deleting asks first", async () => {
  serve([]);
  server.__answers.kb_save_ticker_list = (a: { p_name: string; p_symbols: string[] }) => ({ ok: true, name: a.p_name, symbols: a.p_symbols });
  route.params = { list: "Chips" };
  await draw(<ListsScreen />, { frame: makeFrame() });
  expect(await screen.findByRole("header", { name: "Chips" })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Remove AMD" }));
  expect(screen.getByText("Removed AMD")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Undo" }));
  expect(screen.getByRole("button", { name: "Remove AMD" })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Remove AMD" }));
  await fireEvent.press(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(sent("kb_save_ticker_list")).toHaveLength(1));
  expect(sent("kb_save_ticker_list")[0][1]).toEqual({ p_name: "Chips", p_symbols: ["NVDA", "AVGO", "MU", "INTC", "QCOM"] });
  await fireEvent.press(screen.getByRole("link", { name: "Delete list" }));
  expect(sent("kb_delete_ticker_list")).toHaveLength(0);
  expect(screen.getByText(/^Delete “Chips”\?/)).toBeTruthy();
});
test("My lists: a row opens its editor; Android's back and the link return to the lists", async () => {
  const backs: (() => boolean)[] = [];
  jest.spyOn(BackHandler, "addEventListener").mockImplementation((_e, f) => { backs.push(f as () => boolean); return { remove: () => { backs.splice(backs.indexOf(f as () => boolean), 1); } }; });
  serve([]);
  await draw(<ListsScreen />, { frame: makeFrame() });
  const row = () => screen.findByRole("button", { name: "Chips. 6 stocks · ready for a rule (up to 6)" });
  await fireEvent.press(await row());
  expect(await screen.findByRole("header", { name: "Chips" })).toBeTruthy();
  expect(screen.getByText("6 of 40 tickers")).toBeTruthy();
  await act(async () => { expect(backs.at(-1)!()).toBe(true); });
  expect(await row()).toBeTruthy();
  expect(backs).toHaveLength(0);
  // saved under a new name, then another list: the editor follows the save, and later the owner, not the last save
  server.__answers.kb_save_ticker_list = (a: { p_name: string; p_symbols: string[] }) => { const l = server.__answers.kb_ticker_lists as { lists: object[] };
    server.__answers.kb_ticker_lists = { ...l, lists: [...l.lists, { name: a.p_name, updated_at: null, symbols: a.p_symbols }] }; return { ok: true }; };
  await fireEvent.press(await row());
  await fireEvent.changeText(await screen.findByLabelText("List name"), "Chips two");
  await fireEvent.press(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("header", { name: "Chips two" })).toBeTruthy();
  await fireEvent.press(screen.getByRole("link", { name: "Back to My lists" }));
  await fireEvent.press(await row());
  expect(await screen.findByRole("header", { name: "Chips" })).toBeTruthy();
  expect(screen.queryByText("Saved.")).toBeNull();
  await fireEvent.press(screen.getByRole("link", { name: "Back to My lists" }));
  await fireEvent.press(screen.getByRole("button", { name: "New list" }));
  expect(await screen.findByText("0 of 40 tickers")).toBeTruthy();
  await fireEvent.press(screen.getByRole("link", { name: "Back to My lists" }));
  expect(await row()).toBeTruthy();
});
test("Themes: a tap opens the stocks, the arrows go to the next group, a pick shows the save", async () => {
  serve([]);
  server.__answers.kb_check_ticker = (a: { p_symbol: string }) => ({ symbol: a.p_symbol, status: "accepted", reason: null, etf: null, in_catalogue: true, name: null });
  route.params = { themes: "1" };
  await draw(<ListsScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: /^Hyperscalers/ }));
  expect(screen.getByLabelText(/^Hyperscalers\. .* 1 of \d+$/)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Next theme" }));
  expect(screen.getByLabelText(/^Semiconductors\. .* 2 of \d+$/)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Add to my pick" }));
  expect(await screen.findByText(/^Saves 6 checked stocks as/)).toBeTruthy();
});
test("a slider's value under the finger stays inside its own range", () => {
  expect(valueAt(16, 332, 1, 100, 5, 30)).toBe(5);
  expect(valueAt(316, 332, 1, 100, 5, 30)).toBe(30);
  expect(valueAt(166, 332, 0, 100, 0, 100)).toBe(50);
});

describe("audit 8 round 12: whose rule the current rule's page describes", () => {
  const ran = (kind: string, settings: object, off = false) => ({ run_id: 7, profile: { id: 8, kind, name: "Calm risers", archived: false, started_version: 1, current_version: 2, pending: true, current: { settings, effective: settings, nets_off: [], market_filter_off: off } } });
  const beat = (rule: object) => ({ heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "trading", multi_day: { book: "open", rules: { own_rule: { retired: false, exit: "target_list", ...rule } } } } }] });
  test("until it is known, a skeleton and nothing of the standard rule", async () => {
    server.__answers.kb_run_profile = () => new Promise(() => {});
    await draw(<CurrentRuleScreen />, { frame: makeFrame() });
    expect(screen.getByLabelText("Loading the rule")).toBeTruthy();
    for (const s of ["Trend momentum", "Up to 30", "Evidence", "Other rules tested", "What kaibo decides, not you"]) expect(screen.queryByText(s)).toBeNull();
  });
  test("a Custom run: its own name, steps and limits, a way to its own page, and the level can still be changed", async () => {
    server.__answers.kb_profile_capabilities = builderCaps;
    server.__answers.kb_run_profile = ran("custom", { rule: "own_rule", schedule: "monthly", max_names: 12, max_name_pct: 15, run_end_pct: 30 });
    await draw(<CurrentRuleScreen />, { frame: makeFrame(overview({ segments: [], ...beat({ rhythm: "monthly", next_fill: "2099-01-07" }) } as never)) });
    expect(await screen.findByRole("header", { name: "Calm risers" })).toBeTruthy();
    for (const s of ["Up to 12", "Monthly", "Stop loss", "Its record", /^No stock above 15% · no sector above \d+%$/]) expect(screen.getByText(s)).toBeTruthy();
    expect(screen.getByText(/^Wed 7 Jan 2099/)).toBeTruthy();
    for (const s of ["Trend momentum", "Weekly", "Ideas tested", "Other rules tested", "What kaibo decides, not you"]) expect(screen.queryByText(s)).toBeNull();
    await fireEvent.press(screen.getByRole("button", { name: "Change level" }));
    expect(screen.getAllByText("No stock above 15%. Ends the rule at 30% below the peak.")).toHaveLength(3);
    await fireEvent.press(screen.getByRole("link", { name: /^Its own page/ }));
    expect(router.push).toHaveBeenCalledWith("/profiles/custom/8");
  });
  test("Flexible with the market filter off claims no filter", async () => {
    server.__answers.kb_run_profile = ran("flexible", { market_filter: false }, true);
    await draw(<CurrentRuleScreen />, { frame: makeFrame() });
    expect(await screen.findByRole("header", { name: "Trend momentum" })).toBeTruthy();
    expect(screen.getByText(/^Off in this run/)).toBeTruthy(); expect(screen.queryByText(/buys nothing new, keeps/)).toBeNull();
  });
});
describe("audit 8 round 12: a list saved late", () => {
  /** The save waits until `answer`; the list is stored then. */
  const held = () => { let go = () => {}; const wait = new Promise<void>((r) => { go = r; });
    server.__answers.kb_check_ticker = (a: { p_symbol: string }) => ({ symbol: a.p_symbol, status: "accepted", reason: null, etf: null, in_catalogue: true, name: null });
    server.__answers.kb_save_ticker_list = async (a: { p_name: string; p_symbols: string[] }) => { await wait; const l = server.__answers.kb_ticker_lists as { lists: object[] };
      server.__answers.kb_ticker_lists = { ...l, lists: [...l.lists, { name: a.p_name, updated_at: null, symbols: a.p_symbols }] }; return { ok: true }; };
    return () => act(async () => { go(); await new Promise((r) => setTimeout(r, 30)); }); };
  const row = (n: string) => screen.findByRole("button", { name: new RegExp(`^${n}\\. `) });
  test("a theme's list opens only while the themes are still looked at", async () => {
    serve([]); const answer = held(); route.params = { themes: "1" };
    await draw(<ListsScreen />, { frame: makeFrame() });
    await fireEvent.press(await screen.findByRole("button", { name: /^Hyperscalers/ }));
    await fireEvent.press(screen.getByRole("button", { name: "Add to my pick" }));
    await fireEvent.press(screen.getByRole("button", { name: "Done" }));
    await fireEvent.press(await screen.findByRole("button", { name: "Save as a list" }));
    await fireEvent.press(screen.getByRole("tab", { name: "My lists" }));
    await fireEvent.press(await row("Chips"));
    await answer();
    expect(sent("kb_save_ticker_list")).toHaveLength(1);
    expect(screen.getByRole("header", { name: "Chips" })).toBeTruthy();
  });
  test("renamed, left, changed before the save landed: the list of the old name opens as it is", async () => {
    serve([]); const answer = held();
    await draw(<ListsScreen />, { frame: makeFrame() });
    await fireEvent.press(await row("Chips"));
    await fireEvent.changeText(await screen.findByLabelText("List name"), "Chips two");
    await fireEvent.press(screen.getByRole("button", { name: "Save changes" }));
    await fireEvent.changeText(screen.getByLabelText("List name"), "Chips three");
    await fireEvent.press(screen.getByRole("link", { name: "Back to My lists" }));
    await answer();
    await fireEvent.press(await row("Chips"));
    expect(screen.getByLabelText("List name").props.value).toBe("Chips");
  });
});
test("R4-APP-4: a rule whose test could not run can be retired; nothing says that a result is coming or kept", async () => {
  const x = { test: { state: "could_not_run", idea_no: 2, finished_at: "2026-12-11T12:00:00Z" }, result: { missing: "prices for CRWV" } };
  serve([rule(2, "Quality dip", "tested", x), rule(3, "Old dip", "retired", x)]);
  await open("2");
  expect(await screen.findByRole("button", { name: /^Retire….*It stays in Retired$/ })).toBeTruthy();
  expect(screen.queryByText(/once its result is in|with its result|^Tested /)).toBeNull();
  await open("3");
  expect(await screen.findByText("Its test could not run. Missing: prices for CRWV.")).toBeTruthy();
  expect(screen.queryByText(/kept below|In numbers|Kept unseen|final check|^Tested /)).toBeNull();
});
describe("audit loop, round 33 (the web's: listsearch.dom.test.tsx)", () => {
  const WHY = "kaibo does not trade CRWV: a rule takes S&P 500 stocks only, one share class of each company. Take it off: a rule with it cannot be saved.";
  const mixed = { max_tickers: 40, max_lists: 20, min_only: 5, lists: [{ name: "Chips", updated_at: null, symbols: ["NVDA", "AMD", "AVGO", "MU", "INTC", "CRWV"].map((symbol) => ({ symbol, status: "accepted", etf: "XLK", in_catalogue: true, reason: null })) }] };
  test("R33-APP-1: a list with a stock no rule can have is not ready, and says which", async () => {
    serve([]); server.__answers.kb_ticker_lists = mixed;
    await draw(<ListsScreen />, { frame: makeFrame() });
    await fireEvent.press(await screen.findByRole("button", { name: "Chips. 6 stocks · take 1 off for a rule" }));
    expect(await screen.findByText(WHY)).toBeTruthy(); expect(screen.getByText("6 accepted · take 1 off for a rule")).toBeTruthy();
    await fireEvent.press(screen.getByRole("button", { name: "Remove CRWV" }));
    expect(screen.queryByText(WHY)).toBeNull(); expect(screen.getByText("5 accepted · a rule from it can hold up to 5")).toBeTruthy();
  });
  test("R33-APP-3: a list whose read failed is not called deleted; Try again opens it", async () => {
    serve([]); server.__answers.kb_ticker_lists = () => { throw { code: "57014", message: "canceling statement due to statement timeout" }; };
    route.params = { list: "Chips" }; await draw(<ListsScreen />, { frame: makeFrame() });
    expect(await screen.findByText("Couldn't load your saved lists", {}, { timeout: 4000 })).toBeTruthy(); expect(screen.queryByText("This list is not saved here")).toBeNull();
    server.__answers.kb_ticker_lists = mixed; await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("6 of 40 tickers")).toBeTruthy();
  });
});
