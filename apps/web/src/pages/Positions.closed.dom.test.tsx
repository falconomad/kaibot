// @vitest-environment jsdom
// W6-24 (#1586): Closed showed only the newest 50 sold holdings, with no sign and no way to see older ones; and three
// pages shared one cache entry with different limits.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { Positions } from "./Positions";
import { SOLD_PAGE } from "../lib/portfolioview";
import { ctxFor, emptyOverview, paperRun } from "./testkit";

const rec = vi.hoisted(() => ({ closed: vi.fn(async (_run: number, limit: number) => Array.from({ length: Math.min(limit, 70) }, (_x, i) => ({
  rule: "trend_momentum", symbol: `S${i}`, opened_session: "2026-10-01", closed_session: `2026-12-${String(16 - Math.floor(i / 5)).padStart(2, "0")}`,
  qty: 2, avg_cost: 10, exit_px: 11, pnl_usd: 2, days_held: 30, reason: "rank" }))) }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (k === "bookClosed" ? rec.closed : k === "trades" ? async () => ({ total: 0, rows: [] }) : never) }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
const button = (t: RegExp) => all<HTMLButtonElement>("button").find((b) => t.test(b.textContent ?? ""));
const rows = () => all('[aria-label="Sold from the pot"] .lc-row').length;

beforeEach(() => { reducedMotionOn(); rec.closed.mockClear(); });
afterEach(async () => { await unmount(); });

describe("W6-24: Closed pages through every sold holding", () => {
  it("shows the newest 50, says so, and Show more asks for 50 more until all are there", async () => {
    // page map v6 (#1600): Closed is Portfolio's segment with its own address
    await mount(<Positions />, { path: "/positions?show=closed", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }) });
    await settle();
    expect(rows()).toBe(SOLD_PAGE);
    expect(document.body.textContent).toContain("The newest 50; older ones with");
    await activate(button(/Show 50 more/)!);
    await settle();
    expect(rec.closed.mock.calls.map((c) => c[1])).toEqual([50, 100]);
    expect(rows()).toBe(70);
    expect(button(/Show 50 more/)).toBeUndefined();
  });
  it("a read of the sold stocks that fails is said, with a way to try again; never \"Nothing sold yet\" (R43-PHONE-1)", async () => {
    rec.closed.mockRejectedValueOnce(new Error("Failed to fetch"));
    await mount(<Positions />, { path: "/positions?show=closed", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }) });
    await settle();
    expect(document.body.textContent).not.toContain("Nothing sold yet");
    await activate(button(/Try again/)!);
    await settle();
    expect(rows()).toBe(SOLD_PAGE);
  });
});
