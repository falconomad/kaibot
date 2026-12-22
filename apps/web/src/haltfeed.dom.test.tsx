// @vitest-environment jsdom
// #1525 (D6-4, A6-4), web half: Safety shows the trade-halt list's row from the heartbeat's `halts` block, and the
// news check's repeated failure in words.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, q, reducedMotionOn, unmount } from "./a11y/dom";
import type { Health as HealthResp } from "./lib/api";
import { Health } from "./pages/Safety";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: () => never }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
const health = (detail: Record<string, unknown>, o: Partial<HealthResp> = {}): HealthResp => ({
  now: new Date().toISOString(), halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] },
  heartbeat: [{ process: "engine", ts: new Date(Date.now() - 5_000).toISOString(), detail: { state: "managing", host: "mac", ...detail } as never }], ...o });
const start = async (h: HealthResp) => {
  await mount(<Health />, { ctx: ctxFor(run, { overview: { ...emptyOverview(run), heartbeat: h.heartbeat } }), seeds: [{ key: ["health"], data: h }] });
};
const text = (el: Element | null) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
/** A Safety check's tile (components/CheckTile): its button, and its sheet (turned over first when it passed). */
const tile = (name: RegExp) => all<HTMLButtonElement>(".ck > button.ck-flip").find((b) => name.test(b.textContent ?? ""));
const openTile = async (b: HTMLButtonElement) => {
  const more = () => b.parentElement!.querySelector<HTMLButtonElement>(".ck-more");
  if (!more()) { await activate(b); expect(b.getAttribute("aria-expanded")).toBe("true"); }
  await activate(more()!);
};
const feedRow = () => tile(/Trade-halt list/) ?? null;
const HALTS = { state: "alarm", known: false, why: "the feed has no pubDate", as_of: null, unknown_since: "2026-11-19T17:20:00+00:00",
  unknown_minutes: 19, last_known: "2026-11-19T17:00:00+00:00", skipped: 2, skipped_symbols: ["ABC.PR", "XYZ.U"], halted: 0,
  last_read: "2026-11-19T17:39:00+00:00", alarm_after_minutes: 10 };

beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("Safety: the trade-halt list", () => {
  it("an engine without the block shows no row", async () => {
    await start(health({}));
    expect(feedRow()).toBeNull();
  });
  it("with the block: a row with the list's state in words, the skipped symbols in its sheet", async () => {
    await start(health({ halts: HALTS }));
    const r = feedRow()!;
    expect(r).not.toBeNull();
    expect(text(r)).toMatch(/Cannot be read since .* · orders go ahead without this check|Not known now: .* is not running/);
    await openTile(r);
    expect(text(q('[role="dialog"]'))).toContain("2 items in the list were skipped");
    expect(text(q('[role="dialog"]'))).toContain("ABC.PR, XYZ.U");
  });
});

describe("Safety: the news check failing", () => {
  it("the operations log says it in words, and the news check row says it is failing", async () => {
    const ev = { type: "preopen_shadow_failing", ts: new Date(Date.now() - 60_000).toISOString(), run_id: null,
      payload: { strategy: "trend_momentum", session: "2026-11-19", failures_in_a_row: 3, error: "timeout", alarm: true, mode: "shadow", acted: false } };
    await start(health({}, { events: [ev] as never }));
    expect(document.body.textContent).toContain("News check failed 3 sessions in a row (watching only: no effect on trades)");
    const row = all<HTMLButtonElement>("button.ti-tile").find((b) => /News check/.test(b.textContent ?? ""));
    expect(text(row ?? null)).toContain("Failing: 3 sessions in a row");
  });
});
