// Audit loop, round 32 on the phones (the web's: apps/web/src/profiles/builder/builderkeeps.dom.test.tsx). R32-APP-1: saving a run end that
// the pot's fall has already passed ends the running paper run, and the review says so before it is saved.
import { screen } from "@testing-library/react-native";
import { forgetDrafts } from "@kaibot/shared/profiles/builder/drafts";
import { Held } from "../Held";
import { EditBuilderScreen } from "../builder/BuilderScreen";
import { RunProvider } from "../run";
import builderCaps from "../../tools/shots/builder_caps.json";
import { draw } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ api: { runs: jest.fn(async () => []), overview: jest.fn(), health: jest.fn(async () => ({ heartbeat: [], events: [], pending_commands: [] })), tickerLists: jest.fn(async () => null) }, optionalRpc: jest.fn(), supa: { functions: { invoke: jest.fn() } } }));
const rule = (active_run_id: number | null) => ({ id: 12, kind: "custom", name: "Mine", version: 1, settings: { level: "conservative" }, effective: {}, nets_off: [], market_filter_off: false, active_run_id, created_at: "2026-12-20T10:00:00Z", updated_at: "2026-12-20T10:00:00Z", versions: [] });
const ENDS = "The pot is 17.1% below its peak: with a run end of 13% kaibo ends the paper run in the next session and sells every stock.";
async function review(run: number | null, drawdown_pct: number) {
  const answers: Record<string, unknown> = { kb_profile_capabilities: { ...builderCaps, fields: builderCaps.fields.map((f) => ({ ...f, live: true })) }, kb_profile_list: [rule(run)], kb_profile_get: rule(run), kb_profile_trials: [], kb_side_run_list: [] };
  (optionalRpc as jest.Mock).mockImplementation(async (fn: string) => answers[fn] ?? null);
  (api.overview as jest.Mock).mockResolvedValue({ heartbeat: [{ process: "engine", detail: { multi_day: { book_line: { run_id: 9, equity: 82_900, peak: 100_000, drawdown_pct, end_pct: 27, ended: false } } } }] });
  __route.path = "/profiles/custom/12/edit"; __route.params = { id: "12", s: "review" };
  await draw(<RunProvider><Held><EditBuilderScreen /></Held></RunProvider>);
}
beforeEach(() => forgetDrafts());
afterEach(() => { __route.path = "/"; __route.params = {}; });

test("said, and Save says that it ends the run", async () => {
  await review(9, 17.1);
  expect(await screen.findByText(ENDS)).toBeTruthy(); expect(screen.getByTestId("save").props.accessibilityLabel).toBe("Save and end the run");
  expect(screen.getByText(/Its paper run takes the change from the next session\./)).toBeTruthy();
});
test.each([["a smaller fall", 9, 5], ["no run", null, 17.1]] as const)("%s: nothing of it", async (_n, run, fall) => {
  await review(run, fall);
  expect((await screen.findByTestId("save")).props.accessibilityLabel).toBe("Save rule"); expect(screen.queryByText(/ends the paper run/)).toBeNull();
  expect(!!screen.queryByText(/start it on the next page/)).toBe(run === null);
});
