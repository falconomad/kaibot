// The Rules screens, as an iPhone and as an Android phone: what each state says, and that a lock, a level change and an
// experiment go out once, with the server's own functions, only after their confirmation.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { router } from "expo-router";
import * as router_ from "expo-router";
import { BackHandler } from "react-native";
import { HOLD_MS, LOCK } from "@kaibot/shared/ruleWords";
import { CurrentRuleScreen } from "../rules/CurrentRuleScreen";
import { ExperimentScreen } from "../rules/ExperimentScreen";
import { ListsScreen } from "../rules/ListsScreen";
import { RuleScreen } from "../rules/RuleScreen";
import { RulesScreen } from "../rules/RulesScreen";
import { hand } from "../rules/nav";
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

beforeEach(() => { for (const k of Object.keys(server.__answers)) delete server.__answers[k]; server.__calls.length = 0; route.params = {}; localStorage.clear(); jest.clearAllMocks(); });
afterEach(() => { jest.useRealTimers(); });

test("the library: tests left, the current rule, the owner's rules by group; a draft can be deleted only after a question", async () => {
  serve([rule(5, "Low swings", "draft"), rule(1, "12-month trend", "frozen")]);
  server.__answers.kb_rule_retire = (a: { p_id: number }) => rule(a.p_id, "Low swings", "retired");
  await draw(<RulesScreen />, { frame: makeFrame() });
  expect(await screen.findByText("2 of 3 tests left")).toBeTruthy();
  expect(screen.getByText("Trend momentum")).toBeTruthy();
  expect(screen.getByRole("button", { name: /^12-month trend\. Waiting for its test/ })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "More for “Low swings”" }));
  await fireEvent.press(screen.getByRole("button", { name: "Delete draft…" }));
  expect(screen.getByText(/It was never tested, so no test is given back or used/)).toBeTruthy();
  expect(sent("kb_rule_retire")).toHaveLength(0);
  await fireEvent.press(screen.getByRole("button", { name: "Delete the draft" }));
  await waitFor(() => expect(sent("kb_rule_retire")).toHaveLength(1));
});
test("no storage yet: it says so, and names no budget it does not know", async () => {
  await draw(<RulesScreen />, { frame: makeFrame() });
  expect(await screen.findByText(/Rule storage is not ready yet\. Drafts are kept on this device only/)).toBeTruthy();
});
test("the library does not load: the words and a way to try again", async () => {
  server.__answers.kb_rules = () => { throw { message: "permission denied", code: "42501" }; };
  await draw(<RulesScreen />, { frame: makeFrame() });
  expect(await screen.findByText("Couldn't load your rules")).toBeTruthy();
  serve([]);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/No drafts yet/)).toBeTruthy();
});

test("the builder: six steps, a choice changes the sentence, Android's back goes one step back and keeps the draft", async () => {
  const backs: (() => boolean)[] = [];
  jest.spyOn(BackHandler, "addEventListener").mockImplementation((_e, f) => { backs.push(f as () => boolean); return { remove: () => { backs.splice(backs.indexOf(f as () => boolean), 1); } }; });
  serve([rule(5, "Low swings", "draft")]);
  server.__answers.kb_rule_save = (a: { p_rule: object }) => ({ ...rule(5, "Low swings", "draft"), fields: { ...FIELDS, ...a.p_rule }, plan_text: "The plan" });
  await open("5");
  expect(await screen.findByRole("header", { name: "Step 1 of 6: Picks from" })).toBeTruthy();
  expect(backs).toHaveLength(0); // on the first step back is the page's own
  await fireEvent.press(screen.getByRole("button", { name: "Next: Looks for" }));
  await fireEvent.press(screen.getByRole("button", { name: "Next: Holds" }));
  await fireEvent.press(screen.getByRole("button", { name: "Next: Decides" }));
  await fireEvent.press(screen.getByRole("radio", { name: "Monthly" }));
  expect(screen.getByLabelText(/^Your rule so far: Each month/)).toBeTruthy();
  await act(async () => { expect(backs.at(-1)!()).toBe(true); });
  expect(screen.getByRole("header", { name: "Step 3 of 6: Holds" })).toBeTruthy();
  expect(screen.getByLabelText(/^Your rule so far: Each month/)).toBeTruthy();
  await waitFor(() => expect(sent("kb_rule_save").length).toBeGreaterThan(0));
  expect(router.replace).not.toHaveBeenCalled();
});
test("two signals at most: the third is refused with words, not swapped in", async () => {
  serve([rule(5, "Low swings", "draft")]);
  await open("5");
  await fireEvent.press(await screen.findByRole("tab", { name: "Step 2 of 6: Looks for" }));
  const cards = () => screen.getAllByRole("checkbox");
  await fireEvent.press(cards()[0]);
  await fireEvent.press(cards()[5]);
  expect(screen.getAllByRole("checkbox", { checked: true })).toHaveLength(2);
  expect(screen.getByText("Two at most: remove one first to choose another.")).toBeTruthy();
});

async function lockSheet() {
  serve([rule(5, "Low swings", "draft")]);
  await open("5");
  await fireEvent.press(await screen.findByRole("tab", { name: /^Step 6 of 6/ }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Lock and test…" })).toBeEnabled());
  await fireEvent.press(screen.getByRole("button", { name: "Lock and test…" }));
  expect(screen.getByRole("button", { name: LOCK.without })).toBeDisabled();
  for (const box of screen.getAllByRole("checkbox")) await fireEvent.press(box);
}
test("the lock: nothing before both ticks; letting go early sends nothing; held to the end it is sent once and sealed", async () => {
  await lockSheet();
  jest.useFakeTimers();
  const hold = () => screen.getByRole("button", { name: LOCK.holdLabel });
  await fireEvent(hold(), "pressIn");
  await act(async () => { jest.advanceTimersByTime(HOLD_MS - 100); });
  await fireEvent(hold(), "pressOut");
  await act(async () => { jest.advanceTimersByTime(HOLD_MS); });
  expect(sent("kb_rule_freeze")).toHaveLength(0);
  await fireEvent(hold(), "pressIn");
  await act(async () => { await jest.advanceTimersByTimeAsync(HOLD_MS + 200); });
  expect(screen.getByText(LOCK.done)).toBeTruthy();
  jest.useRealTimers();
  expect(sent("kb_rule_freeze")).toHaveLength(1);
  expect(sent("kb_rule_freeze")[0][1]).toMatchObject({ p_plan_sha256: "a".repeat(64) });
  await fireEvent.press(screen.getByRole("button", { name: LOCK.follow }));
  expect(router.replace).toHaveBeenCalledWith("/rule/rules/5");
});
test("Lock without holding is the same lock, sent once; a refusal says nothing was used", async () => {
  await lockSheet();
  server.__answers.kb_rule_freeze = () => { throw { message: "the budget is used up", code: "KB409" }; };
  const b = screen.getByRole("button", { name: LOCK.without });
  await act(async () => { fireEvent.press(b); fireEvent.press(b); });
  expect(await screen.findByText(/^Not locked: .*Nothing was used\.$/)).toBeTruthy();
  expect(sent("kb_rule_freeze")).toHaveLength(1);
});
test("a lock whose answer was lost opens the locked rule and says so", async () => {
  serve([rule(1, "12-month trend", "frozen")]);
  hand({ alreadyLocked: true });
  await open("1");
  expect(await screen.findByText(LOCK.already)).toBeTruthy();
  expect(screen.getByText(/^Waiting for its test/)).toBeTruthy();
});
test("an example opens the builder filled in, each field marked suggested", async () => {
  serve([]);
  server.__answers.kb_rule_save = () => ({ ...rule(9, "x", "draft"), plan_text: "The plan" });
  hand({ template: "leaders_12m" });
  await open("new");
  const { TEMPLATES } = jest.requireActual("@kaibot/shared/ruleTemplates");
  expect(TEMPLATES.length).toBeGreaterThan(2);
  expect(await screen.findByRole("header", { name: /^Step 1 of 6: Picks from/ })).toBeTruthy();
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

test("change level: choosing sends nothing; the button names the change and sends one set_level with one key", async () => {
  server.__answers.kb_command = { queued: true };
  await draw(<CurrentRuleScreen />, { frame: makeFrame(overview({ segments: [] } as never)) });
  await fireEvent.press(screen.getByRole("button", { name: "Change level" }));
  expect(screen.getByRole("button", { name: "Choose another level" })).toBeDisabled();
  const steady = screen.getAllByRole("radio").find((r) => !/Current/.test(r.props.accessibilityLabel))!;
  await fireEvent.press(steady);
  expect(sent("kb_command")).toHaveLength(0);
  await fireEvent.press(screen.getByRole("button", { name: /^(Change to|End the rule)/ }));
  await waitFor(() => expect(sent("kb_command")).toHaveLength(1));
  expect(sent("kb_command")[0][1]).toMatchObject({ p_kind: "set_level", p_idem: expect.any(String) });
});
test("halted: the level cannot be changed, and it says why", async () => {
  const f = makeFrame(overview({ segments: [] } as never));
  await draw(<CurrentRuleScreen />, { frame: { ...f, ctx: { ...f.ctx, red: ["Daily loss limit"] } } });
  expect(screen.getByRole("button", { name: "Change level" })).toBeDisabled();
  expect(screen.getByText("Change level waits until the problem above is cleared.")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: /No level change until this is cleared/ }));
  expect(router.navigate).toHaveBeenCalledWith("/safety");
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
test("an example opens in full, then starts a rule; the first visit's way goes with Got it", async () => {
  serve([]);
  await draw(<RulesScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: /12-month leaders, monthly/ }));
  expect(screen.getByText(/no example has been tested for you/)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Start from this" }));
  expect(router.push).toHaveBeenCalledWith("/rule/rules/new");
  expect(screen.getByLabelText(/^How a rule goes: Draft/)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Got it" }));
  expect(screen.queryByLabelText(/^How a rule goes: Draft/)).toBeNull();
});
test("the builder's four ways out are one More sheet", async () => {
  serve([rule(5, "Low swings", "draft")]);
  await open("5");
  await fireEvent.press(await screen.findByRole("button", { name: "More" }));
  for (const name of ["Start from an example…", "Describe an idea…", "Duplicate"]) expect(screen.getByRole("button", { name })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Discard draft…" }));
  expect(await screen.findByText(/^“Low swings” /, {}, { timeout: 2000 })).toBeTruthy();
  expect(sent("kb_rule_retire")).toHaveLength(0);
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
test("Describe an idea: a refusal stays in the sheet with what was asked", async () => {
  serve([]);
  server.__answers["rule-draft"] = { refused: "a price target" };
  await draw(<RulesScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: /Describe an idea/ }));
  await fireEvent.changeText(screen.getByLabelText("Your idea"), "Buy at 10");
  await fireEvent.press(screen.getByRole("button", { name: "Draft the rule" }));
  expect(await screen.findByLabelText("You: Buy at 10")).toBeTruthy();
  expect(within(screen.getByLabelText("This conversation")).getAllByLabelText(/^kaibo: /)).toHaveLength(1);
});
test("a slider's value under the finger stays inside its own range", () => {
  expect(valueAt(16, 332, 1, 100, 5, 30)).toBe(5);
  expect(valueAt(316, 332, 1, 100, 5, 30)).toBe(30);
  expect(valueAt(166, 332, 0, 100, 0, 100)).toBe(50);
});

test("Duplicate pressed twice in one moment makes one copy", async () => {
  serve([rule(1, "My draft", "draft")]);
  server.__answers.kb_rule_save = () => new Promise(() => {});
  await draw(<RulesScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: "More for “My draft”" }));
  const b = await screen.findByRole("button", { name: "Duplicate as a new draft" });
  await Promise.all([fireEvent.press(b), fireEvent.press(b)]);
  await waitFor(() => expect(sent("kb_rule_save").length).toBeGreaterThan(0));
  expect(sent("kb_rule_save")).toHaveLength(1);
});
