// Audit loop, round 23, R23-APP-1: a plan names no buy while everything is to be sold (the website's:
// apps/web/src/auditloop23.dom.test.tsx, with the plan card and the late decision, which both apps share).
import { fireEvent, screen } from "@testing-library/react-native";
import { DUE, EVENING, PLAN23, SAID } from "../../../web/src/testkit.auditloop23";
import { ActivityScreen } from "../activity/ActivityScreen";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { CurrentRuleScreen } from "../rules/CurrentRuleScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

beforeEach(() => { jest.useFakeTimers({ now: new Date(EVENING), doNotFake: ["setTimeout", "setInterval", "setImmediate", "clearTimeout", "clearInterval", "clearImmediate", "queueMicrotask", "nextTick", "requestAnimationFrame", "cancelAnimationFrame", "performance"] }); });
afterEach(() => { jest.useRealTimers(); });
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
type Node = string | null | { children: Node[] | null } | Node[];
const words = (n: Node): string => (n === null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : (n.children ?? []).map(words).join(" "));
const said = () => words(screen.toJSON() as Node).replace(/\s+/g, " ");
const open = (el: React.ReactElement, status: string, pending: readonly string[]) => {
  const run = { ...RUN, id: 7, status } as typeof RUN;
  const o = { ...overview(), run, heartbeat: [{ process: "engine", ts: EVENING, detail: DUE }], pending_commands: pending.map((kind) => ({ kind, ts: EVENING, payload: {} })) };
  return draw(el, { frame: makeFrame(o as never, run), seeds: [{ key: ["health"], data: { now: EVENING, events: [], heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } },
    { key: ["md-plan", 7], data: PLAN23() }, { key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }, { key: ["md-sold", 7, 50], data: [] }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }] });
};
test.each(SAID)("Activity on the evening's decision: %s", async (_what, status, pending, line, sheet, never) => {
  await open(<ActivityScreen />, status, pending);
  expect(said()).toContain(line.charAt(0).toUpperCase() + line.slice(1));
  await fireEvent.press(screen.getByText(/^Decided:/)); expect(said()).toContain(sheet); if (never) expect(said()).not.toMatch(/may buy|NEE|any orders/i);
});
test.each([["flatten_and_stop", "The sale of everything, as you asked."], ["new_run", "The sale of everything, for the new run."]])("the Rule page and Portfolio: %s", async (kind, words) => {
  await open(<CurrentRuleScreen />, "running", [kind]); expect(said()).toContain(words); expect(said()).not.toContain("any orders go out"); await screen.unmount();
  await open(<PortfolioScreen />, "running", [kind]); expect(said()).not.toMatch(/may buy|NEE/i);
});
test("without one the Rule page has the day of the orders", async () => { await open(<CurrentRuleScreen />, "running", []); expect(said()).toContain("any orders go out"); });
