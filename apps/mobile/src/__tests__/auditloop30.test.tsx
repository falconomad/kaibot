// Audit loop, round 30, R30-APP-1: a buy that a limit holds back is said in Activity, and not promised before the orders (the website's:
// apps/web/src/auditloop30.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { HELD30 } from "../../../web/src/testkit.auditloop30";
import { ActivityScreen } from "../activity/ActivityScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

afterEach(() => { jest.useRealTimers(); });
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
type Node = string | null | { children: Node[] | null } | Node[];
const words = (n: Node): string => (n === null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : (n.children ?? []).map(words).join(" "));
const said = () => words(screen.toJSON() as Node).replace(/\s+/g, " ");
test.each(HELD30.map((c) => [c.name, c] as const))("Activity: %s", async (_n, c) => {
  jest.useFakeTimers({ now: new Date(c.now), doNotFake: ["setTimeout", "setInterval", "setImmediate", "clearTimeout", "clearInterval", "clearImmediate", "queueMicrotask", "nextTick", "requestAnimationFrame", "cancelAnimationFrame", "performance"] });
  const run = { ...RUN, id: 7, status: "running" } as typeof RUN;
  await draw(<ActivityScreen />, { frame: makeFrame({ ...overview(), run } as never, run), seeds: [{ key: ["md-plan", 7], data: c.plan }, { key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }] });
  expect(said()).toContain(c.line.charAt(0).toUpperCase() + c.line.slice(1));
  await fireEvent.press(screen.getByText(/^Decided:/)); for (const s of c.sheet) expect(said()).toContain(s);
  if (c.never) expect(said()).not.toMatch(c.never);
});
