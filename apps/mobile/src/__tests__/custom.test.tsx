// The one rule builder, the saved rule and New rule (the web's builder dom tests): every net starts on; saving with one off
// needs the typed words and is never left half sent; what is sent is what the web sends; a refusal comes back to its step; what
// the engine does not read yet is drawn and closed; a draft stays on the phone.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { useEffect, useState } from "react";
import { BackHandler } from "react-native";
import { SOON } from "@kaibot/shared/profiles/custom/rowstate";
import { draftOf, type Draft, drafts, forgetDrafts, keepDraft } from "@kaibot/shared/profiles/builder/drafts";
import { EditBuilderScreen, NewBuilderScreen } from "../builder/BuilderScreen";
import { NewRuleScreen } from "../builder/NewRuleScreen";
import { SavedRuleScreen } from "../builder/SavedRuleScreen";
import builderCaps from "../../tools/shots/builder_caps.json";
import nowCaps from "../../tools/shots/profile_caps.json";
import { RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

const { router, __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ api: { runs: jest.fn(), book: jest.fn(async () => ({ session: "2026-12-10", positions: [], invested: 0, cash: 10000, equity: 10000 })), health: jest.fn(async () => ({ pending_commands: [] })), checkTicker: jest.fn(async (symbol: string) => ({ symbol, status: "accepted", in_catalogue: true })), runTickerCheck: jest.fn(async () => null), tickerLists: jest.fn(async () => null), saveTickerList: jest.fn(async () => ({ ok: true })) },
  optionalRpc: jest.fn(), supa: { functions: { invoke: jest.fn(async () => ({ data: null, error: null })) } } }));
const rpc = optionalRpc as jest.Mock;
/** Every setting of the builder is live. */
const allCaps = { ...builderCaps, fields: builderCaps.fields.map((f) => ({ ...f, live: true })) };
const saved = { id: 12, kind: "custom", name: "My tech mix", version: 3, settings: { level: "balanced", max_names: 12 }, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null, created_at: "2026-12-01T20:00:00Z", updated_at: "2026-12-01T20:00:00Z",
  versions: [{ version: 3, created_at: "2026-12-01T20:00:00Z", settings: { level: "balanced", max_names: 12 }, nets_off: [] }, { version: 2, created_at: "2026-11-30T20:00:00Z", settings: { level: "balanced", max_names: 15 }, nets_off: [] }] };
let answers: Record<string, unknown>, moved = () => {};
beforeEach(() => {
  jest.clearAllMocks(); localStorage.clear(); forgetDrafts();
  router.setParams.mockImplementation(step); __route.params = {}; (api.runs as jest.Mock).mockResolvedValue([RUN]);
  answers = { kb_profile_capabilities: allCaps, kb_profile_get: saved, kb_profile_list: [saved], kb_side_run_list: [], kb_profile_trials: [], kb_profile_save: { ...saved, version: 4, saved: true, level_change_queued: false } };
  rpc.mockReset(); rpc.mockImplementation(async (fn: string) => { const v = answers[fn]; if (v instanceof Error) throw v; return v ?? null; });
});
const press = async (name: string | RegExp) => { await fireEvent.press(await screen.findByRole("button", { name })); };
const sent = (fn: string) => rpc.mock.calls.filter((c) => c[0] === fn);
const step = (p: Record<string, string>) => { __route.params = Object.fromEntries(Object.entries({ ...__route.params, ...p }).filter(([, v]) => v !== undefined)); moved(); };
/** The address bar of the router: a step the builder puts there is what it reads next. */
function At({ of: Page }: { of: () => React.ReactNode }) {
  const [, turn] = useState(0);
  useEffect(() => { moved = () => turn((n) => n + 1); });
  return <Page />;
}
const at = (of: () => React.ReactNode, params: Record<string, string>) => { __route.params = params; return draw(<At of={of} />, { frame: makeFrame() }); };
const build = (s?: string, more = {}) => at(NewBuilderScreen, { d: "k1", ...(s ? { s } : {}), ...more });
const edit = (s: string) => at(EditBuilderScreen, { id: "12", s }), page = (more = {}) => at(SavedRuleScreen, { id: "12", ...more });
const draft = (over: Partial<Draft> = {}) => keepDraft({ key: "k1", id: null, base: null, name: "Calm risers", settings: {}, step: "stocks", seen: 1, ...over });
const STEP_NAMES = ["Signals", "Checks", "Market", "Buying", "Size", "Stop loss", "Take profit", "Loss limits", "Safety nets", "Test", "Review"];

test("without the profiles on the server the page says so and offers nothing", async () => {
  answers.kb_profile_capabilities = null;
  await build();
  expect(await screen.findByText(/arrives with the next kaibo release/)).toBeTruthy();
  expect(screen.queryByTestId("save")).toBeNull();
});
test("a new rule without a draft in the address gets one", async () => {
  await at(NewBuilderScreen, {});
  expect(router.replace).toHaveBeenCalledWith(expect.stringMatching(/^\/profiles\/custom\?d=/));
});
test("Next is always allowed through all twelve steps; Save sends the settings only and opens the rule's page", async () => {
  await build();
  for (let i = 0; i < STEP_NAMES.length; i++) {
    expect(await screen.findByRole("button", { name: `Step ${i + 1} of 12` })).toBeTruthy();
    const next = screen.getByRole("button", { name: /^Next: / });
    expect(next).toBeEnabled();
    await fireEvent.press(next);
  }
  expect(await screen.findByRole("button", { name: "Step 12 of 12" })).toBeTruthy();
  expect(screen.getByText("All safety nets on")).toBeTruthy();
  await fireEvent.press(screen.getByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_id: null, p_kind: "custom", p_name: expect.any(String), p_base_version: null, p_confirm: null });
  await waitFor(() => expect(router.dismissTo).toHaveBeenCalledWith({ pathname: "/profiles/custom/[id]", params: { id: "12", saved: "4" } }));
  expect(drafts()).toHaveLength(0);
});
test("a net off: Save asks for the words; back leaves the question, nothing sent; typed, it is sent once and nothing closes it", async () => {
  await build("nets");
  await fireEvent.press(await screen.findByRole("switch", { name: "Backup guard" }));
  expect(await screen.findByText("1 safety net off")).toBeTruthy();
  await act(async () => { router.setParams({ s: "review" }); });
  await fireEvent.press(await screen.findByTestId("save"));
  expect(await screen.findByText("Save with 1 safety net off?")).toBeTruthy();
  await press("Close"); // before anything is sent the question can be left
  await waitFor(() => expect(screen.queryByText("Save with 1 safety net off?")).toBeNull());
  await fireEvent.press(await screen.findByTestId("save"));
  expect(await screen.findByText("Save with 1 safety net off?")).toBeTruthy();
  expect(sent("kb_profile_save")).toHaveLength(0);
  const send = () => screen.getByRole("button", { name: "Save with 1 net off" });
  expect(send()).toBeDisabled();
  answers.kb_profile_save = new Promise(() => {});
  await fireEvent.changeText(screen.getByLabelText("Type turn off to confirm"), "turn off");
  await fireEvent.press(send());
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_confirm: "turn off", p_settings: { net_watchdog: false } });
  await waitFor(() => expect(screen.getByRole("button", { name: "Keep the nets on" })).toBeDisabled());
});
test("Android's back goes one step back, and out of the first step to Rules; the draft stays on the phone", async () => {
  const add = jest.spyOn(BackHandler, "addEventListener");
  const back = () => add.mock.calls.filter((c) => c[0] === "hardwareBackPress").at(-1)![1] as () => boolean;
  await build("checks");
  expect(await screen.findByRole("button", { name: "Step 3 of 12" })).toBeTruthy();
  await act(async () => { expect(back()()).toBe(true); });
  expect(await screen.findByRole("button", { name: "Step 2 of 12" })).toBeTruthy();
  await press("Back");
  expect(await screen.findByRole("button", { name: "Step 1 of 12" })).toBeTruthy();
  await act(async () => { expect(back()()).toBe(true); });
  expect(router.dismissTo).toHaveBeenCalledWith("/rule/rules");
  expect(drafts()[0]).toMatchObject({ key: "k1", step: "stocks", id: null });
});
test("All steps: every step with what it says now; a tap opens one, the button goes back to the step it came from", async () => {
  await build("size");
  await press("Step 6 of 12");
  expect(await screen.findByRole("header", { name: "All steps" })).toBeTruthy();
  for (const part of STEP_NAMES) expect(screen.getByRole("button", { name: new RegExp(`^${part}\\. `) })).toBeTruthy();
  await press("All steps");
  expect(await screen.findByRole("button", { name: "Step 6 of 12" })).toBeTruthy();
  await press("Step 6 of 12");
  await fireEvent.press(await screen.findByRole("link", { name: "Back to Rules" }));
  expect(router.dismissTo).toHaveBeenCalledWith("/rule/rules");
  await press(/^Stop loss\. /);
  expect(await screen.findByRole("button", { name: "Step 7 of 12" })).toBeTruthy();
});
test("an unfinished rule opens with its name and settings", async () => {
  draft({ settings: { max_names: 7 }, step: "review", seen: 12 }); forgetDrafts();
  await build("review");
  expect(await screen.findByLabelText("Name")).toHaveProp("value", "Calm risers");
  await fireEvent.press(screen.getByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_name: "Calm risers", p_settings: { max_names: 7 } });
});
it("a number typed key by key and out of range at the end: the one from before stays, not a piece of it", async () => {
  await build("size");
  const box = "How many stocks at most, the number";
  await screen.findByLabelText(box);
  for (const v of ["9", "90", "900"]) await fireEvent.changeText(screen.getByLabelText(box), v);
  expect(screen.getByLabelText(box).props.value).toBe("900"); expect(draftOf("k1")?.settings.max_names).toBe(30);
  await fireEvent.changeText(screen.getByLabelText(box), "12"); expect(draftOf("k1")?.settings.max_names).toBe(12);
});
it("how bold it is stands on Size", async () => { await build("size"); expect(await screen.findByText("How bold")).toBeTruthy(); });
test("a number out of range says the range and is not taken", async () => {
  await build("size");
  await fireEvent.changeText(await screen.findByLabelText("How many stocks at most, the number"), "900");
  expect(await screen.findByRole("alert")).toHaveTextContent(/1.*50/);
  await act(async () => { router.setParams({ s: "review" }); });
  await fireEvent.press(await screen.findByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1].p_settings).not.toHaveProperty("max_names");
});
test("Add a signal: up to three, the fourth is refused; back at the step each has its share", async () => {
  await build("signals");
  await press("Add a signal");
  const boxes = () => screen.getAllByRole("checkbox"), on = () => boxes().filter((b) => b.props.accessibilityState.checked).length;
  expect(await screen.findByRole("header", { name: "Add a signal" })).toBeTruthy();
  expect(on()).toBe(1);
  for (let i = 0; i < 2; i++) await fireEvent.press(boxes().find((b) => !b.props.accessibilityState.checked)!);
  expect(on()).toBe(3);
  expect(screen.getByText("Three is the most. Take one out to add another.")).toBeTruthy();
  for (const b of boxes().filter((x) => !x.props.accessibilityState.checked)) expect(b).toBeDisabled();
  await press("Use 3 signals");
  expect(await screen.findAllByRole("button", { name: /^Remove / })).toHaveLength(3);
});
test("stocks: a stock left out goes into the settings; a new list is found by a company's name", async () => {
  await build("stocks");
  await press("Add a stock never to buy");
  await fireEvent.changeText(await screen.findByLabelText("Leave out a stock or company"), "apple");
  await fireEvent.press((await screen.findAllByRole("button", { name: "Leave out AAPL" }))[0]); // the search's; the sector's logo below says the same
  expect(await screen.findByRole("button", { name: "Put back AAPL" })).toBeTruthy();
  expect(drafts()[0].settings).toMatchObject({ universe_exclude: ["AAPL"] });
  await fireEvent.press(await screen.findByRole("radio", { name: /^Make a new list/ }));
  await fireEvent.changeText(await screen.findByLabelText("Search a stock or company"), "nvidia");
  await press("Add NVDA");
  expect(await screen.findByRole("button", { name: /^Take out NVDA/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Save list and use it" })).toBeDisabled(); // five at least
});
test("what the engine does not read yet is drawn, closed, and says when it arrives", async () => {
  answers.kb_profile_capabilities = nowCaps;
  await build("stop");
  expect((await screen.findAllByText(new RegExp(SOON))).length).toBeGreaterThan(0);
  for (const s of screen.getAllByRole("radio")) if (!s.props.accessibilityState.checked) expect(s).toBeDisabled();
  expect(SOON).toBe("arrives with the next kaibo release");
  expect(screen.getByRole("button", { name: /^Next: / })).toBeEnabled();
});
test("a saved rule changed: the next version is sent; a refusal opens the step of its setting", async () => {
  await edit("size");
  await press("How many stocks at most: more");
  answers.kb_profile_save = Object.assign(new Error("max_names is too high"), { code: "22023", hint: "max_names" });
  await act(async () => { router.setParams({ s: "review" }); });
  await fireEvent.press(await screen.findByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_id: 12, p_base_version: 3, p_settings: { max_names: 13 } });
  expect(await screen.findByRole("button", { name: "Step 6 of 12" })).toBeTruthy();
  expect(screen.getAllByRole("alert").length).toBeGreaterThan(0);
  expect(drafts()[0]).toMatchObject({ key: "rule-12", base: 3 });
});
test("W10-2: a save whose answer was lost keeps its key; stored, the next press goes on as after a normal save", async () => {
  await edit("size");
  await press("How many stocks at most: more");
  await act(async () => { router.setParams({ s: "review" }); });
  answers.kb_profile_save = Object.assign(new TypeError("Network request failed"), { code: "" });
  await fireEvent.press(await screen.findByTestId("save"));
  expect(await screen.findByText(/^No answer came: the profile may already be saved\./)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(2));
  const stored = { ...saved, version: 4, settings: { ...saved.settings, max_names: 13 } };
  answers.kb_profile_save = { ...stored, saved: false, level_change_queued: false }; answers.kb_profile_get = stored;
  await waitFor(() => expect(screen.getByTestId("save")).toBeEnabled());
  await fireEvent.press(screen.getByTestId("save"));
  await waitFor(() => expect(router.dismissTo).toHaveBeenCalledWith({ pathname: "/profiles/custom/[id]", params: { id: "12", saved: "4" } }));
  expect(new Set(sent("kb_profile_save").map((c) => c[1].p_idem)).size).toBe(1);
});

test("the saved rule: a test that did not pass blocks nothing; Start on paper opens the start question", async () => {
  answers.kb_profile_trials = [{ version: 3, state: "failed", result: null }];
  await page({ saved: "3" });
  expect(await screen.findByText("Did not beat the S&P 500 on past prices")).toBeTruthy();
  expect(screen.getByText(/^Version 3 saved/)).toBeTruthy();
  await press("Start on paper");
  await waitFor(() => expect(screen.getByTestId("pot")).toBeTruthy());
  expect(sent("kb_side_run_start")).toHaveLength(0);
});
test("the saved rule: edit, copy, and Go back to an earlier version, which saves nothing by itself", async () => {
  await page();
  expect(await screen.findByText(/^Not running · version 3/)).toBeTruthy(); // R4-APP-5: it may have run before
  await press("Edit");
  expect(router.push).toHaveBeenLastCalledWith("/profiles/custom/12/edit");
  await press("Go back to version 2");
  expect(router.push).toHaveBeenLastCalledWith("/profiles/custom/12/edit?s=review");
  expect(drafts()[0]).toMatchObject({ key: "rule-12", id: 12, base: 3, settings: { max_names: 15 }, step: "review" });
  await press("Copy");
  expect(router.push).toHaveBeenLastCalledWith(expect.stringMatching(/^\/profiles\/custom\?d=.*&s=stocks$/));
  expect(drafts()[0]).toMatchObject({ id: null, base: null, name: "My tech mix copy", settings: { max_names: 12 } });
  expect(sent("kb_profile_save")).toHaveLength(0);
});
test("the saved rule: deleting asks first; a rule that runs cannot be deleted or started again", async () => {
  answers.kb_profile_delete = { ok: true };
  await page();
  await waitFor(() => expect(screen.getByRole("button", { name: "Delete rule" })).toBeEnabled());
  await press("Delete rule");
  expect(sent("kb_profile_delete")).toHaveLength(0);
  await fireEvent.press((await screen.findAllByRole("button", { name: "Delete rule" })).at(-1)!);
  await waitFor(() => expect(sent("kb_profile_delete")).toHaveLength(1));
});
test("the saved rule in use: no start, no delete, and why", async () => {
  answers.kb_profile_get = { ...saved, active_run_id: 5 }; answers.kb_profile_list = [{ ...saved, active_run_id: 5 }];
  await page();
  expect(await screen.findByText(/^Your main run uses it\./)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Delete rule" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Start on paper" })).toBeNull();
});
test("New rule: an idea with only figures needs no drafter; the stop is the one that was typed", async () => {
  await at(NewRuleScreen, {});
  expect(await screen.findByRole("button", { name: "Fill in the steps for me" })).toBeDisabled();
  await fireEvent.changeText(screen.getByLabelText("Say your idea in a sentence"), "sell if one drops 8%");
  await press("Fill in the steps for me");
  await waitFor(() => expect(router.replace).toHaveBeenCalledWith(expect.stringMatching(/^\/profiles\/custom\?d=.*&s=stocks$/)));
  expect(drafts()[0].settings).toEqual({ stop_loss_pct: 8 });
  expect(sent("kb_profile_save")).toHaveLength(0);
});
test("New rule from a list: every start keeps that list (R2-APP-7)", async () => {
  answers.kb_rules = { budget: { limit: 3, used: 0, left: 3 }, rules: [], lists: [{ id: 7, name: "Prop2", size: 29, usable: true }] };
  for (const [names, more] of [[[/^Trend momentum/], {}], [[/^A ready example/, /^Calm/], { enter_top_pct: 50 }]] as const) {
    const page = await at(NewRuleScreen, { list: "Prop2" });
    expect(await screen.findByText("Start with your list Prop2")).toBeTruthy();
    for (const n of names) await press(n);
    expect(drafts()[0].settings).toMatchObject({ universe: "list", universe_list_id: 7, ...more });
    await page.unmount();
  }
});
test("W10-2: a new rule whose first save lost its answer, then changed on another device: opened without calling that version saved here", async () => {
  await at(NewBuilderScreen, { d: "x", s: "review" });
  answers.kb_profile_save = { ...saved, version: 5, settings: { ...saved.settings, max_names: 12 }, saved: false, level_change_queued: false };
  await fireEvent.press(await screen.findByTestId("save"));
  await waitFor(() => expect(router.dismissTo).toHaveBeenCalledWith({ pathname: "/profiles/custom/[id]", params: { id: "12" } }));
});
test("the saved rule: the test's own months are drawn beside the same amount in the S&P 500, when the test sent them", async () => {
  const curve = ["2017-01-03", "2017-01-31", "2017-02-28", "2018-01-31"].map((date, i) => ({ date, rule: 100 + i * 5, spy_same_amount: 100 + i * 2 }));
  answers.kb_profile_trials = [{ version: 3, state: "passed", result: { cagr_pct: 8, spy_same_amount_cagr_pct: 6, curve } }];
  await page();
  expect(await screen.findByText("The test, month by month")).toBeTruthy();
});
describe("the owner is on another tab when the answer comes: nothing pulls them back, and the page goes on when they return", () => {
  const later = (fn: string, value: unknown) => { let go = () => {}; answers[fn] = new Promise((r) => { go = () => r(value); }); return () => act(async () => { go(); await new Promise((r) => setTimeout(r, 20)); }); };
  afterEach(() => { __route.focused = true; });
  test("Save rule: stored and its draft is gone at once; the rule's page opens on the return", async () => {
    draft(); await build("review");
    const answer = later("kb_profile_save", { ...saved, version: 4, saved: true, level_change_queued: false });
    await fireEvent.press(await screen.findByTestId("save"));
    __route.focused = false; await answer();
    expect(sent("kb_profile_save")).toHaveLength(1); expect(drafts()).toHaveLength(0); expect(router.dismissTo).not.toHaveBeenCalled();
    await act(async () => { __route.focus(); });
    expect(router.dismissTo).toHaveBeenCalledTimes(1);
  });
  test("Fill in the steps for me", async () => {
    const invoke = jest.requireMock("../webapi").supa.functions.invoke as jest.Mock; let go = () => {};
    invoke.mockImplementationOnce(() => new Promise((r) => { go = () => r({ data: null, error: null }); }));
    await at(NewRuleScreen, {});
    await fireEvent.changeText(await screen.findByLabelText("Say your idea in a sentence"), "Steady risers, sell if one drops 8%");
    await press("Fill in the steps for me");
    __route.focused = false; await act(async () => { go(); await new Promise((r) => setTimeout(r, 20)); });
    expect(router.replace).not.toHaveBeenCalled(); expect(drafts()).toHaveLength(0);
    await act(async () => { __route.focus(); });
    expect(router.replace).toHaveBeenCalledWith(expect.stringMatching(/^\/profiles\/custom\?d=/));
  });
});

test("R2-QUANT-3: the test page and the saved rule say that stocks without a known sector are left out, only with chosen sectors", async () => {
  const LINE = "Stocks whose sector is not known in the past data are left out of the test.";
  answers.kb_profile_trials = [{ version: 3, state: "passed", result: { cagr_pct: 8, spy_same_amount_cagr_pct: 6 } }];
  for (const [settings, said] of [[{ universe: "sectors", universe_sectors: ["XLK"] }, 1], [{}, 0]] as const) {
    answers.kb_profile_get = { ...saved, settings };
    const p = await page();
    await screen.findByText("Beat the S&P 500 on past prices");
    expect(screen.queryAllByText(LINE)).toHaveLength(said);
    await p.unmount(); forgetDrafts();
    const e = await edit("test");
    await screen.findByText("Trading costs in the test");
    expect(screen.queryAllByText(LINE)).toHaveLength(said);
    await e.unmount(); forgetDrafts();
  }
});
