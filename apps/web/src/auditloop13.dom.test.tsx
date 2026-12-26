// @vitest-environment jsdom
// Audit loop, round 13 (the phones': apps/mobile/src/__tests__/auditloop13.test.tsx).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { shellFacts } from "./lib/shellstate";
import { homeFacts } from "./lib/statusrows";
import { Rule } from "./pages/Rule";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

const RUN = paperRun({ id: 7, amount_usd: 10_000, started_on: "2026-11-16" });
/** This screen three minutes after its last answer: the engine checked in until then. */
function seen(now: string, link: { offline: boolean; dbDown: boolean }) {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(now) });
  const last = Date.parse(now) - 180_000, o = { ...emptyOverview(RUN), heartbeat: [{ process: "engine", ts: new Date(last).toISOString(), detail: { state: "managing", trading_state: "active", entry_block: null } }] } as unknown as Overview;
  return { o, f: shellFacts({ run: RUN, o, book: undefined, link: { ...link, since: last }, stored: false, failed: false }) };
}
const off = (o: Overview, f: ReturnType<typeof seen>["f"]) => homeFacts({ run: RUN, overview: o, risk: undefined, engineLive: f.chip!.live, engine: f.chip!, book: undefined }).filter((r) => r.key === "off");
const OPEN = "2026-12-16T17:31:00Z", CLOSED = "2026-12-17T02:00:00Z", HOLIDAY = "2027-01-01T17:00:00Z";
it.each([[OPEN, true], [OPEN, false], [CLOSED, true], [HOLIDAY, true], [HOLIDAY, false]])("R13-APP-1: a lost connection is not an engine that is off: %s, this device offline: %s", (now, offline) => {
  const { o, f } = seen(now, { offline, dbDown: !offline }), rows = off(o, f), all = JSON.stringify(rows);
  expect(rows).toHaveLength(1);
  expect(rows[0]).toMatchObject({ title: "Connection lost", tone: "neutral" });
  expect(rows[0].text).toMatch(offline ? /^This device is offline since .*unknown here, not off/ : /^No answer from kaibo's database since .*unknown here, not off/);
  expect(all).not.toMatch(/not running|run_engine|market is open|Start it/);
});
it("R13-APP-1: with the connection there, an engine that stopped is still named, with what to do", () => {
  const { o, f } = seen(OPEN, { offline: false, dbDown: false }), rows = off(o, f);
  expect(rows[0].title).toBe("kaibo is not running"); expect(JSON.stringify(rows)).toContain("run_engine.sh");
});
it("R13-APP-1: Rule does not say it either", async () => {
  for (const offline of [true, false]) {
    const { o } = seen(OPEN, { offline, dbDown: false });
    await mount(<Rule />, { ctx: ctxFor(RUN, { overview: o, link: { offline, dbDown: false, since: Date.parse(OPEN) - 180_000 } }), seeds: [{ key: ["runProfile", 7], data: { run_id: 7, profile: null } }] });
    const page = (document.body.textContent ?? "").replace(/\s+/g, " ");
    if (offline) { expect(page).toContain("Connection lost: a change can't be sent until it is back."); expect(page).not.toContain("is not running now"); }
    else expect(page).toContain("is not running now; a change is picked up when it is back.");
    await unmount();
  }
});
