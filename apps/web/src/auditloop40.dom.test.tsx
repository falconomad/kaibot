// @vitest-environment jsdom
// Audit round 40: an open stock sheet follows its holding, and "Since you last looked" begins again when the page is looked at again.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { activate, all, client, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import SinceLastLook from "./components/SinceLastLook";
import { parseBook } from "./lib/book";
import { lookWords } from "./lib/sincelast";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { RAW_BOOK } from "./pages/testkit-book";

vi.mock("./lib/api", async () => { const kit = await import("./pages/testkit-api"); const never = () => new Promise<never>(() => {}); return { ...kit, api: new Proxy({}, { get: () => never }) }; });
const run = paperRun(), norm = (e: Element | null | undefined) => (e?.textContent ?? "").replace(/\s+/g, " ").trim();
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { vi.useRealTimers(); await unmount(); });

it("R40-PHONE-2: the open sheet shows the holding of the new close, and closes when it is sold whole", async () => {
  const b = parseBook(RAW_BOOK, 1)!, aapl = b.positions.find((p) => p.symbol === "AAPL")!;
  await mount(<Positions />, { path: "/positions", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["book", 1], data: b }] });
  await activate(all<HTMLButtonElement>(".pos-list button.lc-row").find((x) => x.querySelector("b")?.textContent === "Apple")!);
  const usd = (n: number) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }), sheet = () => norm(q('[role="dialog"]'));
  expect(sheet()).toContain(usd(aapl.qty * aapl.mark));
  const book = (positions: typeof b.positions) => doing(async () => { client.setQueryData(["book", 1], { ...b, positions }); await new Promise((r) => setTimeout(r, 30)); });
  await book(b.positions.map((p) => (p === aapl ? { ...p, mark: p.mark / 2 } : p)));
  expect(sheet()).toContain(usd((aapl.qty * aapl.mark) / 2));
  expect(sheet()).not.toContain(usd(aapl.qty * aapl.mark));
  await book(b.positions.filter((p) => p !== aapl));
  await settle(400);
  expect(q('[role="dialog"]')).toBeNull();
});

it("R40-PHONE-1: a page left open counts from the visit before, not from its first opening, and names the day", async () => {
  const H = 3_600_000, first = Date.parse("2026-12-07T14:00:00Z"), before = first - 72 * H;
  let now = first;
  vi.spyOn(Date, "now").mockImplementation(() => now);
  localStorage.setItem(`kb.lastLook.${run.id}`, JSON.stringify({ at: before, prev: null }));
  const fill = (symbol: string, at: number) => ({ kind: "fill", ts: new Date(at).toISOString(), symbol, side: "buy", qty: 5, px: 100, strategy: "trend_momentum", trade_id: 1, coid: symbol });
  await mount(<SinceLastLook run={run} />, { path: "/", route: "/", ctx: ctxFor(run, { overview: emptyOverview(run) }),
    seeds: [{ key: ["health"], data: { events: [], halts: [], heartbeat: [] } }, { key: ["tape-since", run.id], data: [fill("AAPL", first - 60 * H), fill("MSFT", first + 7 * H)] }] });
  const since = () => q(".since-card")?.getAttribute("data-since") ?? null, look = () => doing(() => { document.dispatchEvent(new Event("visibilitychange")); });
  expect(since()).toBe(new Date(before).toISOString());
  expect(norm(q("#since-h"))).toBe(`Since you last looked · ${lookWords(before)}`);
  now = first + 5 * 60_000; await look();
  expect(since()).toBe(new Date(before).toISOString()); // the same visit: what is being read stays
  now = first + 24 * H; await look();
  expect(since()).toBe(new Date(first).toISOString());
  now = first + 48 * H; await look();
  expect(since()).toBeNull(); // nothing since yesterday
  vi.restoreAllMocks();
});

it("the card (#724): the heading and the lines, each a link; the first visit ever records it and shows nothing", async () => {
  const at = Date.now() - 60_000, seeds = [{ key: ["health"], data: { events: [{ type: "halt", ts: new Date(at).toISOString(), run_id: run.id, payload: { kind: "daily_stop", reason: "r" } }], halts: [], heartbeat: [] } },
    { key: ["tape-since", run.id], data: [{ kind: "fill", ts: new Date(at).toISOString(), symbol: "NVDA", side: "sell", qty: 3, venue_px: 100, strategy: "trend_momentum", trade_id: 1, coid: "x" }] }];
  const show = () => mount(<SinceLastLook run={run} />, { path: "/", route: "/", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds });
  await show();
  expect(q(".since-card")).toBeNull();
  expect(JSON.parse(localStorage.getItem(`kb.lastLook.${run.id}`)!).prev).toBeNull();
  await unmount();
  localStorage.setItem(`kb.lastLook.${run.id}`, JSON.stringify({ at: at - 3_600_000 }));
  await show();
  expect(norm(q(".since-card"))).toContain("Halt: Daily stop: buying halted for today; the stop itself sells nothing");
  expect(norm(q(".since-card"))).toContain("Sold NVDA");
  expect(q(".since-row.red")).not.toBeNull();
  expect(q('.since-row[href^="/activity?show=orders&at="]')).not.toBeNull();
});

it("the day is the viewer's, as the clock beside it", () => {
  const at = Date.parse("2026-12-29T03:00:00Z");
  expect([lookWords(at, "Europe/Berlin"), lookWords(at, "America/New_York")]).toEqual(["Tue 29 Dec, 04:00 (22:00 ET)", "Mon 28 Dec, 22:00 ET"]);
});
