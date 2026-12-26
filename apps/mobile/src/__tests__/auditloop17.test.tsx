// Audit loop, round 17 on the phones: the same rows of the engine as the web's (apps/web/src/auditloop17.dom.test.tsx).
import { screen } from "@testing-library/react-native";
import { parseBook } from "@kaibot/shared/book";
import { homeFacts } from "@kaibot/shared/statusrows";
import { shellFacts } from "@kaibot/shared/shellstate";
import { tradingState } from "@kaibot/shared/tradingstate";
import { healthOf } from "../../../web/src/testkit.auditloop16";
import { BOOKS, PAUSED, type Raw17, both, raw17, runOf } from "../../../web/src/testkit.auditloop17";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { SafetyScreen } from "../safety/SafetyScreen";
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

function facts(r: Raw17) {
  at(r.now);
  const run = { ...RUN, ...runOf(r) } as typeof RUN, h = healthOf(r), book = parseBook(r.kb_book, r.run);
  const o = { ...overview(), run, heartbeat: h.heartbeat, halts_today: h.halts.filter((x) => (x as never as { session: string }).session === r.now.slice(0, 10)), pending_commands: r.pending ?? [] } as never;
  const f = shellFacts({ run, o, book, events: h.events as never, link, stored: false, failed: false }), base = makeFrame(o, run), ts = tradingState(run, o, h.events as never);
  return { run, h, f, book, ts, home: homeFacts({ run, overview: o, risk: f.risk, engineLive: f.chip.live, engine: f.chip, book, events: h.events } as never),
    frame: { ...base, facts: f, ts, ctx: { ...base.ctx, risk: f.risk, red: f.red, stops: f.stops } } };
}
const DISAGREE = /books and the broker disagree/;
test.each(both(BOOKS))("R17-APP-1: %s (%s %s %s)", async (_what, name, differ, engine) => {
  const x = facts(raw17(name, engine));
  expect(x.f.red.some((t) => DISAGREE.test(t))).toBe(differ);  // the phone's bar
  expect(x.home.some((h) => h.key === "book")).toBe(differ);
  await draw(<SafetyScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }] });
  expect(DISAGREE.test(said())).toBe(differ);
  await draw(<PortfolioScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }, { key: ["book", x.run.id], data: x.book }] });
  expect(screen.queryAllByTestId("book-checks").length > 0).toBe(differ);
});
test.each(both(PAUSED))("R17-APP-3: %s (%s, %s, %s, %s)", async (_what, name, line, needsYou, engine) => {
  const x = facts(raw17(name, engine));
  expect(x.ts).toMatchObject({ reason: line, needsYou, tone: needsYou ? "warn" : "calm" });
  await draw(<SafetyScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }] });
  if (name !== "three-same") expect(/Buying paused\s+Paused after three daily stops/i.test(said())).toBe(needsYou);  // on the day itself the halt stands first, as before
  else expect(said()).toMatch(/Halted\s+3 daily stops/);
});
