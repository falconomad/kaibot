// @vitest-environment jsdom
// Audit loop, round 15 (the phones': apps/mobile/src/__tests__/auditloop15.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { sheetOf, viewOf } from "./lib/activityview";
import { nextAction } from "./lib/nextaction";
import { eventText } from "./lib/safetyview";
import { serverNow } from "./lib/serverclock";
import { digest } from "./lib/sincelast";
import { shellFacts } from "./lib/shellstate";
import { tradingState } from "./lib/tradingstate";
import { Tape } from "./pages/Activity";
import { Health as Safety } from "./pages/Safety";
import { StartFooter } from "./profiles/StartFooter";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { ACCOUNT, COPY, HALT_LINE, LEFT, NEXT, NOW, PAUSES, POTS, SENDING, type Said, UNREAD, healthOf } from "./testkit.auditloop15";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const link = { offline: false, dbDown: false, since: null };
const press = async (name: RegExp) => { await act(async () => { ([...document.querySelectorAll("button")].find((b) => name.test(b.textContent ?? "")) as HTMLElement).click(); }); await settle(); };
const ROW: Record<string, RegExp> = { account: /^\s*Paper account/, books: /^\s*Records and broker/ };

/** What the header, Home's strip and Safety say of one check-in. */
async function says(s: Said) {
  at(NOW);
  const run = paperRun({ id: 7, amount_usd: 10_000, status: s.status ?? "running", started_on: "2026-12-07" }), h = healthOf(s) as never as { events: never[]; heartbeat: never[] };
  const o = { ...emptyOverview(run), heartbeat: h.heartbeat, halts_today: s.halts ?? [] } as unknown as Overview, ts = tradingState(run, o, h.events, serverNow());
  const f = shellFacts({ run, o, book: undefined, events: h.events, link, stored: false, failed: false });
  expect(ts).toMatchObject({ tone: s.tone, needsYou: s.needsYou }); expect(ts.reason).toBe(s.line);
  expect(f.dot === "breach").toBe(!!s.red); expect(f.red.length > 0).toBe(!!s.red);
  await mount(<Safety />, { ctx: ctxFor(run, { overview: o, red: f.red, risk: f.risk, stops: f.stops, link }), seeds: [{ key: ["health"], data: h }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }] }); await settle();
  for (const t of s.page) expect(page()).toContain(t);
  if (s.never) expect(page() + JSON.stringify(f.risk)).not.toMatch(s.never);
  if (s.sheet) { await press(ROW[s.sheet[0]]); expect(page()).toContain(s.sheet[1]); if (s.sheet[2]) expect(page()).not.toMatch(s.sheet[2]); }
}
it.each(UNREAD)("R15-APP-1: $name", says);
it.each(COPY)("R15-APP-2: $name", says);
it.each(HALT_LINE)("R15-APP-2: Activity and the log about %s", (kind, line, title) => {
  const h = { kind, reason: "x", ts: NOW }, r = { kind: "halt", h, ts: NOW } as never;
  expect(viewOf(r).line).toBe(line); expect(sheetOf(r).title).toBe(title);
  expect(eventText({ type: "halt", ts: NOW, run_id: 7, payload: { kind, reason: "x" } } as never).startsWith("Halt: ")).toBe(line !== "Note");
});
it("R15-APP-2: since your last visit: the note is one line of its own and takes no halt's place", () => {
  const e = (kind: string, ts: string) => ({ type: "halt", ts, run_id: 7, payload: { kind, reason: "x" } });
  const { lines } = digest(Date.parse("2026-12-16T10:00:00Z"), [e("drift", "2026-12-16T14:00:00Z"), e("replica_conflict", "2026-12-16T15:00:00Z")] as never, [], 7);
  expect(lines.map((l) => [l.text, l.tone])).toEqual([["Halt: Positions differ from the broker: buying halted", "red"], ["The dashboard's copy differs from kaibo's record: trading goes on", "warn"]]);
});
it.each(ACCOUNT)("R15-APP-3: $name", says);
it.each(SENDING)("R15-APP-5: $name", says);
it.each(PAUSES)("R15-APP-4: $name", says);
it("R15-APP-4: Home does not say that the held buys are sent again", () => {
  const line = (entry_block: string | null) => nextAction({ run: { kind: "paper", status: "running" }, engine: { live: true, asleep: false }, now: Date.parse(NEXT.now), tz: "America/New_York",
    detail: { state: "managing", trading_state: "active", entry_block, entry_block_why: entry_block && "week loss: 1% or more, no buys for the rest of the week", multi_day: { book: "running", rules: NEXT.standing } } });
  expect(line(null)).toBe("Next: 2 short buys sent again today at 15:50 ET"); expect(line("rule_pause")).toBe(NEXT.said);
});
it.each(LEFT)("R15-APP-4, R15-APP-6: Activity says why nothing was bought: %s", async (_what, plan, row, sheet) => {
  at("2026-12-17T16:00:00Z"); const run = paperRun({ id: 7, amount_usd: 10_000, started_on: "2026-12-07" });
  await mount(<Tape />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["health"], data: { now: NOW, events: [], heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } },
    { key: ["md-plan", 7], data: plan }, { key: ["tape", 7], data: [], infinite: true }, { key: ["md-sold", 7, 50], data: [] }] }); await settle();
  expect(page()).toContain(row); if (!sheet.length) expect(page()).not.toMatch(/too dear|paused buying/);
  await press(/^\s*Decided|Decided:/); for (const t of sheet) expect(page()).toContain(t); if (!sheet.length) expect(page()).not.toMatch(/Not bought|paused buying/);
});
const start = (amount: number) => ({ amount, setAmount: () => {}, current: null, held: null, since: false, fresh: true, book: { data: null, isPending: false }, unread: false, waiting: null, sideLive: false, runsKnown: true, runs: { isError: false }, start: { isPending: false, isError: false, error: null } }) as never;
it.each(POTS)("R15-APP-6: the line under the pot: %s %o $%d", async (kind, settings, pot, line) => {
  await mount(<StartFooter s={start(pot)} intent={{ kind, settings } as never} />, {});
  if (line) expect(page()).toContain(line); else expect(page()).not.toContain("small pot");
});
