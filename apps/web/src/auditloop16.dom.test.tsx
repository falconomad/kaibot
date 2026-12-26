// @vitest-environment jsdom
// Audit loop, round 16 (the phones': apps/mobile/src/__tests__/auditloop16.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { parseBook } from "./lib/book";
import { flattenState } from "./lib/enginebeat";
import { experimentsFrom } from "./lib/experiment";
import { tenYearRow } from "./lib/rulesview";
import { busyBeat } from "./lib/safetychecks";
import { digest } from "./lib/sincelast";
import { serverNow } from "./lib/serverclock";
import { homeFacts } from "./lib/statusrows";
import { shellFacts } from "./lib/shellstate";
import { tradingState } from "./lib/tradingstate";
import { Tape } from "./pages/Activity";
import { Health as Safety } from "./pages/Safety";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { BUSY, CAUSES, ONE_STOCK, OVER, RESTARTED, type Raw, type Said, SINCE, STOPS, healthOf, raw } from "./testkit.auditloop16";
import SinceLastLook from "./components/SinceLastLook";
import { KEY } from "./lib/sincelast";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const press = async (name: RegExp) => { await act(async () => { ([...document.querySelectorAll("button")].find((b) => name.test(b.textContent ?? "")) as HTMLElement).click(); }); await settle(); };
const ROW: Record<string, RegExp> = { account: /^\s*Paper account/, books: /^\s*Records and broker/ };
const link = { offline: false, dbDown: false, since: null };

/** The header's line and Safety, drawn from one moment of the engine's own rows. */
async function draw(r: Raw, status: "running" | "paused" = "running") {
  at(r.now);
  const run = paperRun({ id: r.run, amount_usd: 10_000, status, started_on: "2026-12-07" }), h = healthOf(r) as never as { events: never[]; heartbeat: never[] };
  const o = { ...emptyOverview(run), heartbeat: h.heartbeat, halts_today: r.halts, pending_commands: r.pending ?? [] } as unknown as Overview, ts = tradingState(run, o, h.events, serverNow());
  const f = shellFacts({ run, o, book: r.kb_book ? parseBook(r.kb_book, r.run) : undefined, events: h.events, link, stored: false, failed: false });
  const home = JSON.stringify(homeFacts({ run, overview: o, risk: f.risk, engineLive: true, engine: null, book: r.kb_book ? parseBook(r.kb_book, r.run) : undefined, events: h.events } as never));
  await mount(<Safety />, { ctx: ctxFor(run, { overview: o, red: f.red, risk: f.risk, stops: f.stops, link }), seeds: [{ key: ["health"], data: h }, { key: ["runProfile", r.run], data: { run_id: r.run, profile: null } }] }); await settle();
  return { ts, f, home, top: (document.querySelector("main section, section")?.textContent ?? "").replace(/\s+/g, " ") };
}
async function says(s: Said) {
  const { ts, f, home } = await draw(s.raw, s.status);
  expect(ts).toMatchObject({ tone: s.tone, needsYou: s.needsYou }); expect(ts.reason).toBe(s.line);
  expect(f.dot === "breach").toBe(!!s.red); expect(f.red.length > 0).toBe(!!s.red);
  for (const t of s.page) expect(page()).toContain(t);
  if (s.never) expect(`${ts.label} ${ts.reason} ${page().split("Technical details")[0]} ${JSON.stringify(f.risk)} ${home}`).not.toMatch(s.never);
  if (s.sheet) { await press(ROW[s.sheet[0]]); for (const t of s.sheet[1]) expect(page()).toContain(t); if (s.sheet[2]) expect(page()).not.toMatch(s.sheet[2]); }
}
it.each(RESTARTED)("must fix 1: a halt of the morning, the engine started again: $name", says);
it.each(OVER)("must fix 2: Activity names the buys the rule's limit of orders left out: %s", async (_what, plan, row, sheet, never) => {
  at("2026-12-17T16:00:00Z"); const run = paperRun({ id: 3, amount_usd: 10_000, started_on: "2026-12-07" });
  await mount(<Tape />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["health"], data: { now: "2026-12-17T16:00:00Z", events: [], heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } },
    { key: ["md-plan", 3], data: plan }, { key: ["tape", 3], data: [], infinite: true }, { key: ["md-sold", 3, 50], data: [] }] }); await settle();
  expect(page()).toContain(row); if (never) expect(page()).not.toMatch(never);
  await press(/^\s*Decided|Decided:/); for (const t of sheet) expect(page()).toContain(t); if (never) expect(page()).not.toMatch(never);
});
it.each(ONE_STOCK)("R16-APP-5: $name", says);
it.each(BUSY)("R16-APP-1: $name", says);
it.each(["main", "fix"] as const)("R16-APP-1: a sale the engine is carrying out is not called sent and waiting to be picked up (%s)", (engine) => {
  const sale = raw("beat-flat", engine), o = { heartbeat: [sale.beat], pending_commands: sale.pending! } as never;
  expect(sale.pending!.map((p) => [p.kind, Date.parse(sale.beat.ts) - Date.parse(p.ts) < 30_000])).toEqual([["flatten_and_stop", true]]); // read less than 30 s ago
  expect(flattenState(o, Date.parse(sale.now))).toBe("waiting");
  // an engine that has not got to it yet: the same command beside its usual check-in
  expect(flattenState({ heartbeat: [raw("ga-short-drift", engine).beat], pending_commands: [{ ...sale.pending![0], ts: raw("ga-short-drift", engine).beat.ts }] } as never, Date.parse(raw("ga-short-drift", engine).now))).toBe("sent");
});
it("R16-APP-1: the Rule page's ten-year test while such a check-in is the newest", () => {
  const d = (e: "main" | "fix") => raw("beat-flat", e).beat.detail;
  expect(experimentsFrom(d("fix")).length).toBe(1); expect(experimentsFrom(d("main"))).toEqual([]);
  expect(tenYearRow(null, false, busyBeat(d("main")))).toMatchObject({ tone: "grey", title: "Ten-year test: not reported in this minute", sub: "The engine sends it again after this (now kaibo sells)" });
  expect(tenYearRow(null, false, busyBeat(raw("ga-short-drift", "main").beat.detail)).title).toBe("Ten-year test: not available yet");
});
it.each(CAUSES.flatMap((c) => (["main", "fix"] as const).map((e) => [...c, e] as const)))("R16-APP-2: since you last looked and Safety's log name the cause: %s (%s %o %o %o %s)", async (_what, name, lines, log, never, engine) => {
  const r = raw(name, engine), { lines: got } = digest(SINCE, healthOf(r).events as never, [], r.run);
  expect(got.map((l) => [l.text, l.tone])).toEqual(lines);
  await draw(r); for (const t of log) expect(page().split("Operations log")[1]).toContain(t);
  expect(`${got.map((l) => l.text).join(" ")} ${page().split("Operations log")[1]}`).not.toMatch(never);
});
const STOP_LINES = /Daily stop|paused buying|Run paused|Halt/;
it.each(STOPS.flatMap((c) => (["main", "fix"] as const).map((e) => [...c, e] as const)))("second pass, R3: since you last looked says the daily stop and the pause after three: %s (%s %i %o %s)", async (_what, name, since, lines, engine) => {
  const r = raw(name, engine), h = healthOf(r), { lines: got } = digest(since, h.events as never, [], r.run, h.halts);
  expect(got.filter((l) => STOP_LINES.test(l.text)).map((l) => [l.text, l.tone])).toEqual(lines);
  expect(got.filter((l) => STOP_LINES.test(l.text)).every((l) => l.to === "/safety")).toBe(true);
  // the card on Home, from kb_health's answer over the same rows
  at(r.now); localStorage.setItem(`${KEY}.${r.run}`, JSON.stringify({ at: since, prev: null }));
  const run = paperRun({ id: r.run, amount_usd: 10_000, started_on: "2026-12-07" });
  await mount(<SinceLastLook run={run} />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["health"], data: h }, { key: ["tape-since", r.run], data: [] }] }); await settle();
  for (const [t] of lines) expect(page()).toContain(t);
  if (lines.length) expect(page()).not.toContain("Run paused"); else expect(page()).not.toMatch(STOP_LINES);
});
it("second pass, R3: an engine that writes the `halt` event too says the stop once, and another run's stop is not this run's", () => {
  const r = raw("stops-one", "fix"), [h] = r.halts, since = Date.parse("2026-12-15T13:00:00Z");
  const both = digest(since, [{ type: "halt", ts: h.ts, run_id: r.run, payload: { kind: h.kind, reason: h.reason } }], [], r.run, r.halts);  // made by hand
  expect(both.lines.map((l) => l.text)).toEqual(["Halt: Daily stop: buying halted for today; the stop itself sells nothing"]);
  expect(digest(since, [], [], r.run + 1, r.halts).lines).toEqual([]);
  expect(digest(since, [], [], r.run, undefined).lines).toEqual([]);  // kb_health not read: no line, no error
});
