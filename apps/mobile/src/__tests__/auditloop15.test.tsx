// Audit loop, round 15 on the phones: the same tables as the web's (apps/web/src/auditloop15.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { shellFacts } from "@kaibot/shared/shellstate";
import { ACCOUNT, COPY, HALT_LINE, LEFT, NOW, PAUSES, POTS, SENDING, type Said, UNREAD, healthOf } from "../../../web/src/testkit.auditloop15";
import { HaltBody } from "../safety/HaltSheet";
import { ActivityScreen } from "../activity/ActivityScreen";
import { SafetyScreen } from "../safety/SafetyScreen";
import { StartFooter } from "../profiles/StartFooter";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
beforeEach(() => { localStorage.clear(); __route.params = {}; __route.path = "/"; });
afterEach(() => { jest.useRealTimers(); });
type Node = string | null | { children: Node[] | null } | Node[];
const words = (n: Node): string => (n === null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : (n.children ?? []).map(words).join(" "));
const said = () => words(screen.toJSON() as Node).replace(/\s+/g, " ");
const at = (iso: string) => jest.useFakeTimers({ now: new Date(iso), doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] });
const link = { offline: false, dbDown: false, since: null };

async function says(s: Said) {
  at(NOW);
  const run = { ...RUN, id: 7, amount_usd: 10_000, status: s.status ?? "running" } as typeof RUN, h = healthOf(s);
  const o = { ...overview(), run, heartbeat: h.heartbeat, halts_today: s.halts ?? [] } as never, facts = shellFacts({ run, o, book: undefined, events: h.events as never, link, stored: false, failed: false });
  const base = makeFrame(o, run), frame = { ...base, facts, ctx: { ...base.ctx, risk: facts.risk, red: facts.red, stops: facts.stops } };
  await draw(<SafetyScreen />, { frame, seeds: [{ key: ["health"], data: h }] });
  for (const t of s.page) expect(said()).toContain(t);
  if (s.never) expect(said()).not.toMatch(s.never);
  if (s.sheet) { await fireEvent.press(screen.getByTestId(`check-${s.sheet[0]}`)); expect(said()).toContain(s.sheet[1]); if (s.sheet[2]) expect(said()).not.toMatch(s.sheet[2]); }
}
test.each(UNREAD)("R15-APP-1: $name", says);
test.each(COPY)("R15-APP-2: $name", says);
test.each(HALT_LINE)("R15-APP-2: the phone's halt sheet about %s", async (kind, line) => {
  at(NOW); await draw(<HaltBody h={{ kind, reason: "x", ts: NOW }} />, { frame: makeFrame() });
  expect(said().includes("in force")).toBe(line !== "Note");
});
test.each(ACCOUNT)("R15-APP-3: $name", says);
test.each(SENDING)("R15-APP-5: $name", async (s) => { await says({ ...s, page: s.page.filter((x) => x !== "Sending orders") }); });
test.each(PAUSES)("R15-APP-4: $name", says);
test.each(LEFT)("R15-APP-4, R15-APP-6: Activity says why nothing was bought: %s", async (_what, plan, row, sheet) => {
  at("2026-12-17T16:00:00Z"); const run = { ...RUN, id: 7 } as typeof RUN;
  await draw(<ActivityScreen />, { frame: makeFrame({ ...overview(), run } as never, run), seeds: [{ key: ["health"], data: { now: NOW, events: [], heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } },
    { key: ["md-plan", 7], data: plan }, { key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }, { key: ["md-sold", 7, 50], data: [] }] });
  expect(said()).toContain(row); await fireEvent.press(screen.getByText(/^Decided:/));
  for (const t of sheet) expect(said()).toContain(t); if (!sheet.length) expect(said()).not.toMatch(/Not bought|paused buying/);
});
const start = (amount: number) => ({ amount, setAmount: () => {}, current: null, held: null, since: false, fresh: true, book: { data: null, isPending: false }, unread: false, waiting: null, sideLive: false, runsKnown: true, runs: { isError: false }, start: { isPending: false, isError: false, error: null } }) as never;
test.each(POTS)("R15-APP-6: the line under the pot: %s %o $%d", async (kind, settings, pot, line) => {
  await draw(<StartFooter s={start(pot)} intent={{ kind, settings } as never} />);
  if (line) expect(said()).toContain(line); else expect(said()).not.toContain("small pot");
});
