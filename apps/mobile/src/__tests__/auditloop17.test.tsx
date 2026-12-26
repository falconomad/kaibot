// Audit loop, round 17 on the phones: the same rows of the engine as the web's (apps/web/src/auditloop17.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { parseBook } from "@kaibot/shared/book";
import { homeFacts } from "@kaibot/shared/statusrows";
import { shellFacts } from "@kaibot/shared/shellstate";
import { digest } from "@kaibot/shared/sincelast";
import { tradingState } from "@kaibot/shared/tradingstate";
import { healthOf } from "../../../web/src/testkit.auditloop16";
import { UNCHECKED, UNJUDGED, withAlarm, BOOKS, CLOSES, ENDED_WORDS, HEALS, PAUSED, RETIRED, type Raw17, bookLines, both, healStory, raw17, reenableOf, runOf } from "../../../web/src/testkit.auditloop17";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import type { ProfileStart } from "@kaibot/shared/profiles/useStart";
import { eventText } from "@kaibot/shared/safetyview";
import { StartFooter } from "../profiles/StartFooter";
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
test.each(both(RETIRED))("R17-APP-2: %s (%s, %s, %s)", async (_what, name, line, engine) => {
  const r = raw17(name, engine), x = facts({ ...r, status: "running", beat: { ...r.beat, detail: { ...r.beat.detail, entry_block: null, entry_block_why: null, trading_state: "active" } } });
  if (name !== "retired-old") expect(x.ts).toMatchObject({ kind: "selling_only", reason: line, tone: "warn", needsYou: true });
  await draw(<SafetyScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] });
  expect(said()).toContain("Trend momentum is retired · needs you");
  await fireEvent.press(screen.getByText("This run buys nothing"));
  for (const t of ["A new run does not switch it back on.", reenableOf(r)]) expect(said()).toContain(t);
  await draw(<CurrentRuleScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }, { key: ["runProfile", x.run.id], data: { run_id: x.run.id, profile: null } }] });
  expect(said()).toContain("This rule is retired: it buys nothing, in this run or a new one"); expect(said()).not.toMatch(/Running on paper|Start a new paper run/);
  if (name !== "retired-old") expect(x.h.events.filter((e) => e.type === "multi_day_no_decision").map((e) => eventText(e as never))[0]).toBe("Trend momentum is retired: it buys nothing until you switch it back on");
});
test.each(both([["before any run", "retired-old"], ["over a new run", "retired-new"]] as const))("R17-APP-2: the start sheet says it before a main run starts: %s (%s, %s)", async (_what, name, engine) => {
  const s = (beat: Raw17["beat"]) => ({ caps: { data: null }, profilesLive: true, sideLive: false, runs: { isError: false, data: [] }, runsKnown: true, current: undefined, book: { isPending: false }, held: null, since: false, fresh: false, unread: false,
    health: { data: { heartbeat: [beat] } }, waiting: null, amount: 10_000, setAmount: () => {}, start: { isPending: false, isError: false, error: null, mutateAsync: async () => {} } }) as unknown as ProfileStart;
  await draw(<StartFooter s={s(raw17(name, engine).beat)} intent={{ kind: "default", settings: {} }} />);
  expect(said()).toContain("Trend momentum is retired: this run will buy nothing until you switch it back on at the Mac. Safety has the line to add.");
  await draw(<StartFooter s={s(raw17("split-fixed", engine).beat)} intent={{ kind: "default", settings: {} }} />); expect(said()).not.toMatch(/retired/);
});
test.each(both(CLOSES))("R17-APP-4: %s (%s, %s, %s, %s)", async (_what, name, line, never, engine) => {
  const r = raw17(name, engine), x = facts(r), since = Date.parse(name.startsWith("split") ? "2026-12-07T05:00:00Z" : "2026-12-16T17:00:00Z");
  const lines = bookLines(digest(since, r.events as never, [], r.run, [], r.beat.detail).lines);
  expect(lines).toContain(line); expect(lines.filter((s) => never.test(s))).toEqual([]);
  await draw(<SafetyScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }] });
  await fireEvent.press(screen.getByTestId("technical")); const all = screen.queryByText(/^Show all/); if (all) await fireEvent.press(all);
  expect(screen.getAllByText(line.replace(/^\w+ | \(\d+ times\)$/g, "")).length).toBeGreaterThan(0);
});
test.each(both(HEALS))("R17-APP-4: accepted on 15 Dec, there again at the close of 16 Dec: %s (%s, %j, %s, %s)", async (_what, late, ended, alarm, engine) => {
  const r = healStory(engine, late, ended), x = facts(r);
  const lines = bookLines(digest(Date.parse("2026-12-16T14:00:00Z"), r.events as never, [], r.run, [], r.beat.detail).lines);
  expect(lines).toContain(alarm ? "red Books differ from the broker" : "warn Books differ from the broker by what you accepted");
  expect(lines.join()).not.toContain(ENDED_WORDS);  // calm: the log only
  expect(x.f.red.some((t) => DISAGREE.test(t))).toBe(alarm);
  await draw(<SafetyScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }] });
  expect(DISAGREE.test(said())).toBe(alarm);
  await fireEvent.press(screen.getByTestId("technical")); const all = screen.queryByText(/^Show all/); if (all) await fireEvent.press(all);
  expect(screen.queryAllByText(ENDED_WORDS).length).toBe(ended ? 1 : 0);
  expect(screen.queryAllByText("Books differ from the broker").length > 0).toBe(alarm || late);  // late: at the close of the 15th nobody had accepted it
});

test.each(["stop_split", "stop_unseen"] as const)("R17-QA-3: a stop that could not be judged two evenings in a row needs the owner (%s)", async (name) => {
  const r = withAlarm(raw17("split-fixed", "fix"), name), x = facts(r);
  expect(bookLines(digest(Date.parse(r.now) - 7_200_000, r.events as never, [], r.run, [], r.beat.detail).lines)).toContain(`red ${UNJUDGED} (KO)`);
  await draw(<SafetyScreen />, { frame: x.frame, seeds: [{ key: ["health"], data: x.h }] });
  expect(said()).toMatch(/Heads up\s+A stop loss or take profit could not be checked\./); expect(said()).toMatch(/KO · evening of \w+ \d Mar 2023 · needs you/);
  await fireEvent.press(screen.getByText("A stop loss or take profit could not be checked")); expect(said()).toContain("look at the price of KO yourself");
});
test("R17-QA-3: a run that ended unchecked is said on its own run", async () => {
  const r = withAlarm(raw17("split-fixed", "fix"), "unread"), x = facts(r), line = "A run ended before a merger or spin-off could be checked", ended = { ...x.run, status: "stopped" as const }, next = { ...x.run, id: 99 };
  expect(eventText(x.h.events.find((e) => e.type === "run_ended_unchecked") as never)).toBe(UNCHECKED);
  const show = async (ctx: object) => { await draw(<SafetyScreen />, { frame: { ...x.frame, ctx: { ...x.frame.ctx, ...ctx } }, seeds: [{ key: ["health"], data: x.h }] }); return said(); };
  expect(await show({ run: next })).not.toContain(line); expect(await show({ run: next, viewed: ended })).toContain("The run the other pages show, ");
  expect(await show({ run: ended })).toContain(line); await fireEvent.press(screen.getByText(line)); expect(said()).toContain("Still in its books: 23 B.");
});
