// Audit loop, round 16 on the phones: the same rows of the engine as the web's (apps/web/src/auditloop16.dom.test.tsx).
import { screen } from "@testing-library/react-native";
import { shellFacts } from "@kaibot/shared/shellstate";
import { tradingState } from "@kaibot/shared/tradingstate";
import { RESTARTED, type Raw, type Said, healthOf } from "../../../web/src/testkit.auditloop16";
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

/** The phone's bar and its Safety screen, drawn from one moment of the engine's own rows. */
async function shown(r: Raw, status: "running" | "paused" = "running") {
  at(r.now);
  const run = { ...RUN, id: r.run, amount_usd: 10_000, status, started_on: "2026-12-07" } as typeof RUN, h = healthOf(r);
  const o = { ...overview(), run, heartbeat: h.heartbeat, halts_today: r.halts } as never, facts = shellFacts({ run, o, book: undefined, events: h.events as never, link, stored: false, failed: false });
  const base = makeFrame(o, run), frame = { ...base, facts, ctx: { ...base.ctx, risk: facts.risk, red: facts.red, stops: facts.stops } };
  await draw(<SafetyScreen />, { frame, seeds: [{ key: ["health"], data: h }] });
  return { ts: tradingState(run, o, h.events as never), facts };
}
async function says(s: Said) {
  const { ts, facts } = await shown(s.raw, s.status);
  expect(ts).toMatchObject({ tone: s.tone, needsYou: s.needsYou, reason: s.line });
  expect(facts.red.length > 0).toBe(!!s.red);
  for (const t of s.page) expect(said()).toContain(t);
  if (s.never) expect(`${said().split("Technical details")[0]} ${JSON.stringify(facts.risk)}`).not.toMatch(s.never);
}
test.each(RESTARTED)("must fix 1: a halt of the morning, the engine started again: $name", says);
