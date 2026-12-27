// @vitest-environment jsdom
// Audit loop, round 13 (the phones': apps/mobile/src/__tests__/auditloop13.test.tsx).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { shellFacts } from "./lib/shellstate";
import { blockDetail } from "./lib/blockdetail";
import { blockWords, engineBlock } from "./lib/entryblock";
import { haltFeedFrom, haltFeedView } from "./lib/haltfeed";
import { homeView } from "./lib/homeview";
import { receiptText } from "./lib/rule";
import { homeFacts } from "./lib/statusrows";
import { ReconcileAccept } from "./components/ReconcileAccept";
import { reconcileFrom } from "./lib/reconcile";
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
it("R13-APP-1: a database that answers with an error is named so, not a lost connection", () => {
  const { o } = seen(OPEN, { offline: false, dbDown: true }), f = shellFacts({ run: RUN, o, book: undefined, link: { offline: false, dbDown: true, answered: true, since: Date.parse(OPEN) - 180_000 }, stored: false, failed: true });
  const [r] = off(o, f); expect(r.title).toBe("State unknown"); expect(r.text).toMatch(/^kaibo's database answered with an error/i); expect(r.text).not.toContain("State unknown");
});
it("R13-APP-1: the last visit's figures say nothing about the engine until the first answer", () => {
  const { o } = seen(OPEN, { offline: false, dbDown: false });
  const view = (stored: boolean) => homeView({ run: RUN, runs: [RUN], overview: o, book: undefined, series: undefined, marks: null, stored, range: "ALL", watching: true, pricesAt: null, link: { offline: false, dbDown: false, since: null } });
  const rows = (stored: boolean) => { const c = view(stored).chip; return homeFacts({ run: RUN, overview: o, risk: undefined, engineLive: c.live, engine: c, book: undefined }).filter((r) => r.key === "off"); };
  expect(rows(true)).toEqual([]); expect(rows(false)[0].title).toBe("kaibo is not running");
});
it("R13-APP-1: accepting a difference and the trade-halt list do not call the engine off either", async () => {
  const recon = reconcileFrom({ reconcile: { ok: false, ts: "2026-12-16T17:20:00Z", diffs: [{ kind: "quantity", symbol: "AAA", offset: -1, ledger: 5, broker: 4 }] } })!;
  for (const lost of [true, false]) {
    await mount(<ReconcileAccept state={recon} engineLive={false} lost={lost} waiting={false} />, { ctx: ctxFor(RUN, { overview: emptyOverview(RUN) }), seeds: [] });
    const page = document.body.textContent ?? ""; await unmount();
    expect(page.includes("Start it, then come back")).toBe(!lost); expect(page.includes("gets no news of kaibo now")).toBe(lost);
  }
  const feed = haltFeedFrom({ halts: { state: "ok", last_known: "2026-12-16T17:20:00Z", last_read: "2026-12-16T17:20:00Z" } })!;
  expect(JSON.stringify(haltFeedView(feed, false, true))).not.toContain("not running"); expect(JSON.stringify(haltFeedView(feed, false))).toContain("is not running");
  expect(receiptText("sent", "18:31", null)).toBe("Sent at 18:31. Waiting for kaibo to pick it up.");
});
it.each([["the price of AMZN moved by a split's factor and no split is booked: the daily loss stop does not count it, no new buys", true], ["no fresh price for AAA, BBB: the daily loss stop cannot see them, no new buys", true],
  ["broker positions unreadable (TimeoutError: ): no new buys", false]])("R14-APP-1: a price in doubt is not called a broker that can't be read: %s", (why, price) => {
  const b = engineBlock({ trading_state: "reducing_only", entry_block: "positions_unread", entry_block_why: why });
  expect(blockWords(b)).toBe(price ? "a held stock's price or split is in doubt" : "can't read the broker's positions");
  if (price) expect(blockDetail(b)).toBeNull();
});
