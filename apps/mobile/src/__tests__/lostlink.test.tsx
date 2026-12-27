// R13-APP-1, second look, on the phones: a dropped `lost` fails here (the web's: apps/web/src/lostlink.dom.test.tsx).
import { act, cleanup, fireEvent, screen } from "@testing-library/react-native";
import { shellFacts } from "@kaibot/shared/shellstate";
import * as level from "@kaibot/shared/useLevelChange";
import { LINKS, LOST_AT, STARTS, lostHealth } from "../../../web/src/testkit.lostlink";
import { HomeScreen } from "../home/HomeScreen";
import { StartScreen } from "../profiles/StartScreen";
import { CurrentRuleScreen } from "../rules/CurrentRuleScreen";
import { SafetyScreen } from "../safety/SafetyScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
jest.mock("@kaibot/shared/useLevelChange", () => { const real = jest.requireActual("@kaibot/shared/useLevelChange"); return { ...real, useLevelChange: jest.fn(real.useLevelChange) }; });
beforeEach(() => { localStorage.clear(); __route.params = {}; __route.path = "/";
  jest.useFakeTimers({ now: new Date(LOST_AT), doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] }); });
let kept: { clear: () => void } | null = null; // answers kept for an hour hold a timer that long
afterEach(async () => { await cleanup(); kept?.clear(); kept = null; jest.useRealTimers(); });
type Node = string | null | { children: Node[] | null } | Node[];
const words = (n: Node): string => (n === null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : (n.children ?? []).map(words).join(" "));
const said = () => words(screen.toJSON() as Node).replace(/\s+/g, " ");
const PROFILE = { key: ["runProfile", 7], data: { run_id: 7, profile: null } };
function frame(link: (typeof LINKS)[number]["link"], over: object = {}, more: object = {}) {
  const run = { ...RUN, id: 7, ...over } as typeof RUN, o = { ...overview(), run, heartbeat: lostHealth().heartbeat, ...more } as never, facts = shellFacts({ run, o, book: undefined, link, stored: false, failed: false }), base = makeFrame(o, run);
  return { ...base, facts, ctx: { ...base.ctx, link, risk: facts.risk, red: facts.red, stops: facts.stops } };
}

test.each(LINKS)("Safety, both sheets: $name", async ({ link, lost }) => {
  await draw(<SafetyScreen />, { frame: frame(link), seeds: [{ key: ["health"], data: lostHealth() }, PROFILE] });
  await fireEvent.press(screen.getByTestId("check-feed"));
  expect(said().includes("so whether the list is being read is not known here")).toBe(lost); expect(said().includes("is not running, so the list is not being read")).toBe(!lost);
  await fireEvent.press(screen.getByTestId("check-books"));
  expect(said().includes("gets no news of kaibo now, so nothing can be accepted")).toBe(lost); expect(said().includes("Start it, then come back")).toBe(!lost);
});
test("Safety, the same sheet from the log under Technical details", async () => {
  const h = { ...lostHealth(), events: [{ type: "multi_day_error", ts: lostHealth().now, run_id: 7, payload: { step: "broker_payload" } }] };
  const { qc } = await draw(<SafetyScreen />, { frame: frame(LINKS[0].link), seeds: [{ key: ["health"], data: h }, PROFILE] }); kept = qc;
  await fireEvent.press(screen.getByTestId("technical")); await fireEvent.press(screen.getByText("Check the records"));
  expect(said()).toContain("gets no news of kaibo now, so nothing can be accepted"); expect(said()).not.toContain("Start it, then come back");
});
test.each(LINKS)("Rule: $name", async ({ link, lost, rule }) => {
  await draw(<CurrentRuleScreen />, { frame: frame(link), seeds: [PROFILE] });
  expect(said()).toContain(rule); if (lost) expect(said()).not.toMatch(/is not running now|When kaibo is back/);
  expect((level.useLevelChange as jest.Mock).mock.calls.at(-1)[0]).toMatchObject({ offline: true, lost });
});
test("the first run: an answer older than a check-in may be says nothing about the engine", async () => {
  const waits = (age: number) => ({ heartbeat: [{ process: "engine", ts: new Date(Date.now() - age).toISOString(), detail: { state: "idle" } }], pending_commands: [{ kind: "new_run", ts: new Date(Date.now() - age).toISOString() }] });
  const { qc } = await draw(<StartScreen />, { seeds: [{ key: ["runs"], data: [] }, { key: ["profileCaps"], data: null }, { key: ["profiles"], data: [] }, { key: ["health"], data: waits(100_000) }] });
  expect(said()).toContain("The engine is not running now.");
  await act(async () => { qc.setQueryData(["health"], waits(100_001), { updatedAt: Date.now() - 100_000 }); });
  expect(await screen.findByText(/This page can't see right now/)).toBeTruthy();
  expect(said()).toContain("This page can't see right now whether the engine is running."); expect(said()).not.toContain("The engine is not running now");
});
test.each(STARTS)("Home's banner: $name", async ({ link, status, pending, says, never }) => {
  await draw(<HomeScreen />, { frame: frame(link, { amount_usd: 5_000, status }, { pending_commands: pending }) });
  expect(said()).toContain(says); expect(said()).not.toMatch(never);
});
