// Audit loop, round 13 on the phones (the web's: apps/web/src/auditloop13.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { shellFacts } from "@kaibot/shared/shellstate";
import { HomeScreen } from "../home/HomeScreen";
import { CurrentRuleScreen } from "../rules/CurrentRuleScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
beforeEach(() => { localStorage.clear(); __route.params = {}; __route.path = "/"; });
afterEach(() => { jest.useRealTimers(); });
type Node = string | null | { children: Node[] | null } | Node[];
const words = (n: Node): string => (n === null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : (n.children ?? []).map(words).join(" "));
const said = () => words(screen.toJSON() as Node).replace(/\s+/g, " ");

test.each([["2026-12-16T17:31:00Z", true], ["2026-12-16T17:31:00Z", false], ["2027-01-01T17:00:00Z", true]])("R13-APP-1: a lost connection is not an engine that is off: %s, this phone offline: %s", async (now, offline) => {
  jest.useFakeTimers({ now: new Date(now), doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] });
  const since = Date.parse(now) - 180_000, link = { offline, dbDown: !offline, since };
  const o = { ...overview(), heartbeat: [{ process: "engine", ts: new Date(since).toISOString(), detail: { state: "managing", trading_state: "active", entry_block: null } }] } as never;
  const base = makeFrame(o, RUN), facts = shellFacts({ run: RUN, o, book: undefined, link, stored: false, failed: false }), frame = { ...base, facts, ctx: { ...base.ctx, link, risk: facts.risk, red: facts.red, stops: facts.stops } };
  const home = await draw(<HomeScreen />, { frame });
  await fireEvent.press(screen.getByText(/unknown here, not off/));
  expect(said()).toContain("works on the Mac and does not need this device"); expect(said()).not.toMatch(/not running|run_engine|Start it/); await home.unmount();
  await draw(<CurrentRuleScreen />, { frame, seeds: [{ key: ["runProfile", RUN.id], data: { run_id: RUN.id, profile: null } }] });
  expect(said()).toContain("Connection lost: a change can't be sent until it is back."); expect(said()).not.toContain("is not running now");
});
