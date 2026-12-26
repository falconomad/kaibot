// Audit loop, round 18 on the phones: the same rows of the engine as the web's (apps/web/src/auditloop18.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { parseBook } from "@kaibot/shared/book";
import { homeFacts } from "@kaibot/shared/statusrows";
import { shellFacts } from "@kaibot/shared/shellstate";
import { tradingState } from "@kaibot/shared/tradingstate";
import { healthOf } from "../../../web/src/testkit.auditloop16";
import { type Raw17, both, reenableOf, runOf } from "../../../web/src/testkit.auditloop17";
import { CLOSE_ROW, CLOSE_SHEET, LONG, OVER, PASSED, THEN, going, raw18, without } from "../../../web/src/testkit.auditloop18";
import { SinceLastLook } from "../home/Notes";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { CurrentRuleScreen } from "../rules/CurrentRuleScreen";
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
  const o = { ...overview(), run, heartbeat: h.heartbeat, halts_today: h.halts.filter((x) => (x as never as { session: string }).session === r.now.slice(0, 10)), pending_commands: [] } as never;
  const f = shellFacts({ run, o, book, events: h.events as never, link, stored: false, failed: false }), base = makeFrame(o, run), ts = tradingState(run, o, h.events as never);
  const seeds = [{ key: ["health"], data: h }, { key: ["book", run.id], data: book }, { key: ["runProfile", run.id], data: { run_id: run.id, profile: null } }];
  return { run, h, f, book, ts, seeds, home: homeFacts({ run, overview: o, risk: f.risk, engineLive: f.chip.live, engine: f.chip, book, events: h.events } as never),
    frame: { ...base, facts: f, ts, ctx: { ...base.ctx, risk: f.risk, red: f.red, close: f.close, stops: f.stops } } };
}
const DISAGREE = /books and the broker disagree/;

test.each(both(LONG))("R18-APP-1: what the owner accepted is no alarm: %s (%s %s)", async (_what, name, engine) => {
  const r = raw18(name, engine), x = facts(r);
  expect(x.f.red).toEqual([]); expect(x.home.some((h) => h.key === "book")).toBe(false);  // the phone's bar, and Home
  await draw(<SafetyScreen />, { frame: x.frame, seeds: x.seeds }); expect(said()).toContain("They match"); expect(said()).not.toMatch(DISAGREE);
  await draw(<PortfolioScreen />, { frame: x.frame, seeds: x.seeds }); expect(screen.queryAllByTestId("book-checks")).toHaveLength(0);
  const look = () => localStorage.setItem(`kb.lastLook.${r.run}`, JSON.stringify({ at: Date.parse(r.now) - 22 * 3_600_000, prev: null })), seeds = [...x.seeds, { key: ["tape-since", r.run], data: [] }];
  look(); await draw(<SinceLastLook run={x.run} />, { frame: x.frame, seeds }); expect(said()).toContain("by what you accepted");
  look(); await draw(<SinceLastLook run={x.run} />, { frame: { ...x.frame, ctx: { ...x.frame.ctx, close: undefined, filling: true } }, seeds }); expect(said()).not.toContain("differ");
  if (name === "accepted-long") expect(facts(without(r)).f.red.some((t) => DISAGREE.test(t))).toBe(true);  // a database without 0129: as before
});
test.each(both([["the Mac asleep that night", "2027-01-22T03:00:00+00:00"], ["off while the market is open", "2027-01-22T17:00:00+00:00"]] as const))("R18-APP-1: what the owner accepted is no alarm while kaibo is not running either: %s (%s %s)", async (_what, now, engine) => {
  const x = facts({ ...raw18("accepted-long", engine), now });
  expect(x.f.red.some((t) => DISAGREE.test(t))).toBe(false); expect(x.home.some((h) => h.key === "book")).toBe(false); expect(x.home.some((h) => h.key === "off")).toBe(true);
  await draw(<SafetyScreen />, { frame: x.frame, seeds: x.seeds }); expect(said()).not.toMatch(/disagree|difference at the last close|They differ/);
  await draw(<PortfolioScreen />, { frame: x.frame, seeds: x.seeds }); expect(screen.queryAllByTestId("book-checks")).toHaveLength(0);
});
test.each(both(OVER))("R18-APP-2: a run whose book ended buys again only in a new run: %s (%s %s %s)", async (_what, name, retired, engine) => {
  const r = going(raw18(name, engine)), x = facts(r);
  await draw(<SafetyScreen />, { frame: x.frame, seeds: x.seeds }); expect(said()).toContain(PASSED(retired)); expect(said()).not.toContain("Close to the pot's end line");
  if (retired) { await fireEvent.press(screen.getByText("This run buys nothing")); expect(said()).toContain(reenableOf(r)); expect(said()).toContain(THEN); }
  await draw(<CurrentRuleScreen />, { frame: x.frame, seeds: x.seeds });
  expect(said()).toContain(retired ? `Safety has the line to add. ${THEN}` : "Start a new paper run in Settings"); expect(said()).toContain("Ended at its end line");
});
test.each(both([["the evening", "first-evening"], ["the next day", "first-evening-day"]] as const))("R18-APP-3: until kaibo compares again, the close's difference is what Safety says: %s (%s %s)", async (_what, name, engine) => {
  const x = facts(raw18(name, engine)), night = name === "first-evening";
  await draw(<SafetyScreen />, { frame: x.frame, seeds: x.seeds }); expect(said()).toContain(night ? CLOSE_ROW : "1 difference · new buys stopped"); expect(said()).not.toContain("They match");
  await fireEvent.press(screen.getByText("Records and broker"));
  if (night) { for (const t of CLOSE_SHEET) expect(said()).toContain(t); expect(said()).not.toMatch(/account agree|new buys are stopped|Accept the difference/); }
  else { expect(said()).toContain("Accept the difference"); expect(said()).not.toContain("At the last close"); }
});
