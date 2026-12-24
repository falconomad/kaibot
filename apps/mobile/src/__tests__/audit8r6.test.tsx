// Audit 8, round 6, on the phones: the web's own words (apps/web/src/audit8r6.dom.test.tsx) where the phone draws them itself.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { parseBook } from "@kaibot/shared/book";
import { signedMoney } from "@kaibot/shared/fmt";
import { forgetDrafts } from "@kaibot/shared/profiles/builder/drafts";
import { noNet } from "@kaibot/shared/signinwords";
import { stopFacts } from "@kaibot/shared/stopfacts";
import { NO_NET } from "../auth";
import { EditBuilderScreen } from "../builder/BuilderScreen";
import { SavedRuleScreen } from "../builder/SavedRuleScreen";
import { Headlines } from "../home/Notes";
import { HaltBody } from "../safety/HaltSheet";
import builderCaps from "../../tools/shots/builder_caps.json";
import { draw, makeFrame } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: new Proxy({ marketNews: jest.fn() } as Record<string, unknown>, { get: (t, k: string) => t[k] ?? never }), optionalRpc: jest.fn(async () => null),
  supa: { rpc: jest.fn(async () => ({ data: { items: [{ id: 7, symbols: ["GILD"], headline: "Gilead", source: "alpaca_benzinga", licence: "owner_only", created_at: new Date().toISOString() }] }, error: null })) } }; });
beforeEach(() => { forgetDrafts(); localStorage.clear(); __route.params = {}; });

test("before a run's first booked close no screen says that it held no stocks", async () => {
  const book = parseBook({ run_id: 1, session: null, mtm: null, positions: [], exposure: null, reconciled: null }, 1);
  const f = makeFrame();
  await draw(<HaltBody h={{ kind: "losses", reason: "x", ts: new Date().toISOString() }} />, { frame: { ...f, ctx: { ...f.ctx, stops: stopFacts(book) } } });
  expect(screen.getByText(/applies its limits by itself/)).toBeTruthy();
  expect(screen.queryByText(/held no stocks/)).toBeNull();
});

const late = { state: "stale", text: "Stale · 3 h old" } as const;
test("the main news just read: its source by name, and not marked by the engine's late poller", async () => {
  (api.marketNews as jest.Mock).mockResolvedValue({ available: true, as_of: new Date().toISOString(), items: [{ id: 1, symbols: ["TSLA"], headline: "Tesla opens a plant", from: "benzinga", url: null, created_at: new Date().toISOString() }] });
  await draw(<Headlines fresh={late} />);
  expect(await screen.findByText("Tesla opens a plant")).toBeTruthy();
  expect(screen.getByText(/^Benzinga · /)).toBeTruthy();
  expect(screen.queryByText(/Stale/)).toBeNull();
});
test("the engine's own headlines keep the poller's note", async () => {
  (api.marketNews as jest.Mock).mockResolvedValue(null);
  await draw(<Headlines fresh={late} />);
  expect(await screen.findByText("Gilead")).toBeTruthy();
  expect(screen.getByText(/Stale · 3 h old/)).toBeTruthy();
});
test("the phone's client answers the RPCs that the web's shared modules ask for", () => {
  expect(typeof jest.requireActual<{ supa: { rpc: unknown } }>("../webapi").supa.rpc).toBe("function");
});
test("no connection and an amount under half a cent: the web's words", () => {
  expect(NO_NET).toBe(noNet("phone")); expect(NO_NET).toBe("This phone is offline. Nothing was sent; try again when the connection is back.");
  expect(signedMoney(-0.004)).toBe("$0.00");
});
test("a stored setting the engine does not use: named on the rule's page and at Review, and not sent", async () => {
  const caps = { ...builderCaps, fields: builderCaps.fields.map((f) => ({ ...f, live: f.key !== "trailing_stop_pct" })) }, settings = { max_names: 12, trailing_stop_pct: 12 };
  const rule = { id: 12, kind: "custom", name: "Mine", version: 3, settings, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null, created_at: "2026-12-01T20:00:00Z", updated_at: "2026-12-01T20:00:00Z", versions: [] };
  const rpc = optionalRpc as jest.Mock;
  rpc.mockImplementation(async (fn: string) => ({ kb_profile_capabilities: caps, kb_profile_get: rule, kb_profile_list: [rule], kb_side_run_list: [], kb_profile_trials: [], kb_profile_save: { ...rule, version: 4, saved: true, level_change_queued: false } } as Record<string, unknown>)[fn] ?? null);
  __route.params = { id: "12" };
  const v = await draw(<SavedRuleScreen />, { frame: makeFrame() });
  expect(await screen.findByText("Stored with this rule, but kaibo does not use it yet: trailing stop 12%.")).toBeTruthy();
  expect(screen.queryByText(/12% below its high/)).toBeNull();
  await v.unmount();
  __route.params = { id: "12", s: "review" };
  await draw(<EditBuilderScreen />, { frame: makeFrame() });
  expect(await screen.findByText("Saving leaves out trailing stop 12%: kaibo does not use it yet. Set it again once kaibo does.")).toBeTruthy();
  await fireEvent.press(await screen.findByTestId("save"));
  await waitFor(() => expect(rpc.mock.calls.filter((c) => c[0] === "kb_profile_save")).toHaveLength(1));
  expect(rpc.mock.calls.find((c) => c[0] === "kb_profile_save")![1].p_settings).toEqual({ max_names: 12 });
});
