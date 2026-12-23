// The Custom wizard, the saved profile and the stock picker (#1409): every net starts on; saving with one off needs the
// typed words and is never left half sent; what is sent is what the web sends; a refusal comes back to its setting.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { BackHandler } from "react-native";
import { WizardScreen } from "../custom/WizardScreen";
import { DashboardScreen } from "../custom/DashboardScreen";
import caps from "../../tools/shots/profile_caps.json";
import { makeTheme } from "../theme";
import { RUN } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

const { router, __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ api: { runs: jest.fn(), book: jest.fn(async () => ({ session: "2026-12-10", positions: [], invested: 0, cash: 10000, equity: 10000 })), health: jest.fn(async () => ({ pending_commands: [] })), checkTicker: jest.fn(), runTickerCheck: jest.fn(async () => null), tickerLists: jest.fn(async () => null) }, optionalRpc: jest.fn() }));
const rpc = optionalRpc as jest.Mock, check = api.checkTicker as jest.Mock;
const saved = { id: 12, kind: "custom", name: "My tech mix", version: 3, settings: { level: "balanced", max_names: 12 }, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null, created_at: "2026-12-01T20:00:00Z", updated_at: "2026-12-01T20:00:00Z", versions: [] };
let answers: Record<string, unknown>;
beforeEach(() => {
  router.push.mockClear(); router.replace.mockClear(); __route.params = { id: "12" }; (api.runs as jest.Mock).mockResolvedValue([RUN]);
  answers = { kb_profile_capabilities: caps, kb_profile_get: saved, kb_profile_trials: [], kb_profile_save: { ...saved, version: 4, saved: true, level_change_queued: false } };
  rpc.mockReset(); rpc.mockImplementation(async (fn: string) => { const v = answers[fn]; if (v instanceof Error) throw v; return v ?? null; });
});
const press = async (name: string | RegExp) => { await fireEvent.press(await screen.findByRole("button", { name })); };
const sent = (fn: string) => rpc.mock.calls.filter((c) => c[0] === fn);
const wizard = () => draw(<WizardScreen />, { frame: makeFrame() }), page = () => draw(<DashboardScreen />, { frame: makeFrame() });

test("without the profiles on the server the page says so and offers nothing", async () => {
  answers.kb_profile_capabilities = null;
  await wizard();
  expect(await screen.findByText(/^Custom arrives with the next kaibo release/)).toBeTruthy();
  expect(screen.queryByTestId("save")).toBeNull();
});
test("Next is always allowed; every net on saves at once, with the settings only, and goes to the profile's page", async () => {
  await wizard();
  for (const next of ["Rule", "When to sell", "Limits", "Safety nets", "Review"]) await press(`Next: ${next}`);
  expect(await screen.findByText("Every safety net is on.")).toBeTruthy();
  await fireEvent.press(screen.getByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_id: null, p_kind: "custom", p_name: "Custom", p_base_version: null, p_confirm: null });
  await waitFor(() => expect(router.replace).toHaveBeenCalledWith({ pathname: "/profiles/custom/[id]", params: { id: "12", saved: "4" } }));
});
test("a net off: Save asks for the words; back leaves the question, nothing sent; typed, it is sent once and nothing closes it", async () => {
  await wizard();
  await fireEvent.press(await screen.findByRole("tab", { name: /Safety nets/ }));
  await fireEvent.press(await screen.findByRole("switch", { name: "Backup guard" }));
  expect(await screen.findByText(/^Net off\./)).toBeTruthy();
  await fireEvent.press(screen.getByRole("link", { name: "Skip to review" }));
  await fireEvent.press(await screen.findByTestId("save"));
  expect(await screen.findByText("Save with 1 safety net off?")).toBeTruthy();
  await press("Close"); // before anything is sent the question can be left
  await waitFor(() => expect(screen.queryByText("Save with 1 safety net off?")).toBeNull());
  await fireEvent.press(await screen.findByTestId("save"));
  expect(await screen.findByText("Save with 1 safety net off?")).toBeTruthy();
  expect(sent("kb_profile_save")).toHaveLength(0);
  const go = () => screen.getByRole("button", { name: "Save with 1 net off" });
  expect(go()).toBeDisabled();
  answers.kb_profile_save = new Promise(() => {});
  await fireEvent.changeText(screen.getByLabelText("Type turn off to confirm"), "turn off");
  await fireEvent.press(go());
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_confirm: "turn off", p_settings: { net_watchdog: false } });
  await waitFor(() => expect(screen.getByRole("button", { name: "Keep the nets on" })).toBeDisabled());
});
test("Android's back goes one step back, not out of the draft", async () => {
  const add = jest.spyOn(BackHandler, "addEventListener");
  await wizard();
  await press("Next: Rule");
  expect(await screen.findByText(/^Step 2 of 6/)).toBeTruthy();
  const back = add.mock.calls.filter((c) => c[0] === "hardwareBackPress").at(-1)![1] as () => boolean;
  await waitFor(() => { expect(back()).toBe(true); });
  expect(await screen.findByText(/^Step 1 of 6/)).toBeTruthy();
});
test("a number out of range says the range and is not taken", async () => {
  await wizard();
  await press("Next: Rule");
  await fireEvent.changeText(await screen.findByLabelText("How many stocks at most, the number"), "900");
  expect(await screen.findByRole("alert")).toHaveTextContent(/1.*50/);
  await fireEvent.press(screen.getByRole("tab", { name: /Review/ }));
  expect(await screen.findByText("30 stocks")).toBeTruthy();
});
test("only an accepted ticker can be added", async () => {
  check.mockResolvedValueOnce({ symbol: "PLTR", status: "accepted" }).mockResolvedValueOnce({ symbol: "ZZZZ", status: "refused", reason: "not a listed stock" });
  await wizard();
  await press(/^Use a list, or pick one by one/);
  await fireEvent.press(await screen.findByRole("tab", { name: "Pick stocks" }));
  for (const s of ["pltr", "zzzz"]) { await fireEvent.changeText(screen.getByLabelText("Find a stock"), s); await press("Check"); }
  await press("Add PLTR");
  expect(await screen.findByRole("button", { name: "Remove PLTR" })).toBeTruthy();
  expect(await screen.findByText(/not a listed stock/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add ZZZZ" })).toBeNull();
  await press("Done · 1 stock");
  expect(await screen.findByText("1 stock")).toBeTruthy();
  expect(screen.queryByText("497 stocks")).toBeNull();
});
test("the saved profile: a change is counted and saved as the next version; a refusal shows at its setting", async () => {
  await page();
  await press(/^How it buys/);
  await press("How many stocks at most: more");
  expect(await screen.findByLabelText("1 change · 0 nets off")).toBeTruthy();
  answers.kb_profile_save = Object.assign(new Error("max_names is too high"), { code: "22023", hint: "max_names", message: "max_names is too high" });
  await press("Review and save");
  await fireEvent.press(await screen.findByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(1));
  expect(sent("kb_profile_save")[0][1]).toMatchObject({ p_id: 12, p_base_version: 3, p_settings: { max_names: 13 } });
  expect((await screen.findAllByRole("alert")).length).toBeGreaterThan(0);
  await waitFor(() => expect(screen.queryByTestId("review-sheet")).toBeNull());
});
test("a test on past prices that did not pass blocks nothing", async () => {
  answers.kb_profile_trials = [{ version: 3, state: "failed", result: null }];
  answers.kb_side_run_list = [];
  await page();
  expect(await screen.findByText("Did not beat the S&P 500 on past prices")).toBeTruthy();
  await waitFor(() => expect(screen.getByTestId("start-run")).toBeEnabled());
});

test("a net off: the list keeps the plain surface; the amber is in the count, the badge and the words (owner, 22 Dec 2026)", async () => {
  answers.kb_profile_get = { ...saved, settings: { ...saved.settings, net_watchdog: false }, nets_off: ["net_watchdog"] };
  await page();
  expect(await screen.findByText("! 2 of 3 on")).toBeTruthy();
  expect(JSON.stringify(screen.getByLabelText("Safety nets").props.style)).toContain(makeTheme("dark").c.surface);
  expect(screen.getByText(/^Switched off\. Acts if kaibo goes quiet/)).toBeTruthy();
  expect(screen.getByText(/^Net off\./)).toBeTruthy();
  expect(screen.getByRole("switch", { name: "Emergency stops" })).toBeDisabled();
  await press(/^Last-resort stop\./);
  expect(screen.getByText(/^If kaibo has not checked in for 3 minutes/)).toBeTruthy();
  const names: string[] = []; const walk = (n: unknown) => { const x = n as { type?: string; children?: unknown[] } | null; if (x?.type) names.push(x.type); x?.children?.forEach(walk); };
  walk(screen.toJSON());
  expect(names.filter((n) => /LinearGradient/.test(n))).toHaveLength(0);
  expect(screen.getByText("Safety nets off \u00b7 1")).toBeTruthy();
});

test("W10-2: a save whose answer was lost keeps its key; stored, the page finds it by itself, and the next save starts from there", async () => {
  await page();
  await press(/^How it buys/);
  await press("How many stocks at most: more");
  answers.kb_profile_save = Object.assign(new TypeError("Network request failed"), { code: "" });
  await press("Review and save");
  await fireEvent.press(await screen.findByTestId("save"));
  expect(await screen.findByText(/^No answer came: the profile may already be saved\./)).toBeTruthy();
  await press("Review and save");
  await fireEvent.press(await screen.findByTestId("save"));
  await waitFor(() => expect(sent("kb_profile_save")).toHaveLength(2));
  const keys = sent("kb_profile_save").map((c) => c[1].p_idem);
  expect(keys[1]).toBe(keys[0]);
  // it was stored: the server answers the third press with the profile as it is, saved: false (migration 0103)
  answers.kb_profile_save = { ...saved, version: 4, settings: { ...saved.settings, max_names: 13 }, saved: false, level_change_queued: false };
  answers.kb_profile_get = { ...saved, version: 4, settings: { ...saved.settings, max_names: 13 } };
  await press("Review and save");
  await fireEvent.press(await screen.findByTestId("save"));
  expect(await screen.findByText(/^Version 4 saved/)).toBeTruthy();
  expect(sent("kb_profile_save")[2][1].p_idem).toBe(keys[0]);
});
test("W10-2: a new profile whose first save lost its answer, then changed on another device: opened without calling that version saved here", async () => {
  await wizard();
  answers.kb_profile_save = { ...saved, version: 5, settings: { ...saved.settings, max_names: 12 }, saved: false, level_change_queued: false };
  await fireEvent.press(await screen.findByRole("tab", { name: /Review/ }));
  await fireEvent.press(await screen.findByTestId("save"));
  await waitFor(() => expect(router.replace).toHaveBeenCalledWith({ pathname: "/profiles/custom/[id]", params: { id: "12" } }));
});
