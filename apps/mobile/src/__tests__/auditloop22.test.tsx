// Audit loop, round 22 (the web's: apps/web/src/auditloop22.dom.test.tsx). R22-APP-2: the pages an account without a run can
// open, inside the app's own frame, also while the list of runs is not read.
import { fireEvent, screen } from "@testing-library/react-native";
import type { ReactNode } from "react";
import { Dimensions } from "react-native";
import type { ProfileField } from "@kaibot/shared/profiles/custom/contract";
import { forgetDrafts } from "@kaibot/shared/profiles/builder/drafts";
import { Held } from "../Held";
import { EditBuilderScreen, NewBuilderScreen } from "../builder/BuilderScreen";
import { SavedRuleScreen } from "../builder/SavedRuleScreen";
import { ValueSlider } from "../custom/rows";
import { StartScreen } from "../profiles/StartScreen";
import { RunProvider } from "../run";
import builderCaps from "../../tools/shots/builder_caps.json";
import { draw } from "../testkit/render";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { api, optionalRpc } from "../webapi";

const { router, __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ api: { runs: jest.fn(), health: jest.fn(async () => ({ heartbeat: [], events: [], pending_commands: [] })), tickerLists: jest.fn(async () => null) }, optionalRpc: jest.fn(), supa: { functions: { invoke: jest.fn() } } }));
const RULE = { id: 12, kind: "custom", name: "Mine", version: 1, settings: {}, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null, created_at: "2026-12-20T10:00:00Z", updated_at: "2026-12-20T10:00:00Z", versions: [] };
const answers: Record<string, unknown> = { kb_profile_capabilities: { ...builderCaps, fields: builderCaps.fields.map((f) => ({ ...f, live: true })) }, kb_profile_list: [RULE], kb_profile_get: RULE, kb_profile_trials: [], kb_side_run_list: [] };
const runs = api.runs as jest.Mock;
const open = async (path: string, params: Record<string, string>, page: ReactNode) => { __route.path = path; __route.params = params; await draw(<RunProvider><Held>{page}</Held></RunProvider>); };
beforeEach(() => { forgetDrafts(); Object.values(router).forEach((f) => (f as jest.Mock).mockClear()); router.canGoBack.mockReturnValue(true); (optionalRpc as jest.Mock).mockImplementation(async (fn: string) => answers[fn] ?? null); });
afterEach(() => { __route.path = "/"; __route.params = {}; });

const LIST: [string, () => void][] = [["no run", () => runs.mockResolvedValue([])], ["a list that could not be read", () => runs.mockRejectedValue(new Error("boom"))], ["a list that has not answered", () => runs.mockReturnValue(new Promise(() => {}))]];
describe.each(LIST)("%s", (_name, set) => {
  beforeEach(set);
  test("the saved rule's page opens, and so does its start", async () => {
    await open("/profiles/custom/12", { id: "12", saved: "1" }, <SavedRuleScreen />);
    expect(await screen.findByText("Not running · version 1")).toBeTruthy();
    await fireEvent.press(screen.getByRole("button", { name: "Start on paper" })); expect(await screen.findByTestId("start-run")).toBeTruthy();
  });
  test("the builder opens, new and on a saved rule", async () => {
    await open("/profiles/custom", { d: "k1" }, <NewBuilderScreen />); expect(await screen.findByTestId("builder")).toBeTruthy(); await screen.unmount();
    await open("/profiles/custom/12/edit", { id: "12" }, <EditBuilderScreen />); expect(await screen.findByTestId("builder")).toBeTruthy();
  });
});
test("a list that could not be read is said on the start page, not \"no run\"", async () => {
  runs.mockRejectedValue(new Error("boom")); await open("/start", {}, <StartScreen />);
  expect(await screen.findByRole("button", { name: /again/i })).toBeTruthy(); expect(screen.queryByText("Start your first paper run")).toBeNull();
});
describe("Back at the builder's first step", () => {
  const back = async () => { await open("/profiles/custom", { d: "k1" }, <NewBuilderScreen />); await fireEvent.press(await screen.findByRole("button", { name: "Back" })); };
  test("without a run: the start page it came from, not a second one over the builder, which Back would leave for the builder again", async () => {
    runs.mockResolvedValue([]); await back(); expect(router.dismissTo).toHaveBeenCalledWith("/start"); expect(router.navigate).not.toHaveBeenCalled();
  });
  test("the list of runs could not be read: Rules, as with a run", async () => { runs.mockRejectedValue(new Error("boom")); await back(); expect(router.dismissTo).toHaveBeenCalledWith("/rule/rules"); });
});
describe("a sheet's two arrows and its title", () => {
  afterEach(() => jest.restoreAllMocks());
  test.each([[390, true], [402, true], [420, true], [430, false]])("%s px wide: on a line of their own: %s", async (width, under) => {
    jest.spyOn(Dimensions, "get").mockReturnValue({ width, height: 850, scale: 3, fontScale: 1 });
    await draw(<Sheet open onClose={() => {}} title="Constellation Energy" nav={{ prev: () => {}, next: () => {} }}><T>x</T></Sheet>);
    const names = screen.getAllByRole("button").map((b) => b.props.accessibilityLabel).filter((n) => n === "Next" || n === "Close").slice(-2);
    expect(names).toEqual(under ? ["Close", "Next"] : ["Next", "Close"]);
  });
});
test.each([["check_jump_max", 12.5, "12.5%"], ["max_name_pct", 12, "12% of the pot"], ["max_names", 30, "30 names"]])("the builder's slider says its unit once: %s", async (key, value, words) => {
  const f = { key, type: "number", label: "x", min: 1, max: 50, step: 0.5, unit: key === "max_names" ? "names" : "%" } as unknown as ProfileField;
  await draw(<ValueSlider f={f} value={value} disabled={false} put={() => {}} bad={() => {}} colour="red" />);
  expect(screen.getByRole("adjustable").props.accessibilityValue.text).toBe(words);
});
