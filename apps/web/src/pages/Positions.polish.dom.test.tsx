// @vitest-environment jsdom
// #1333 (UI-18, audit 5 sections 5.3 and 5.4): Positions, the stock sheet and Activity, polish.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, q, reducedMotionOn, unmount } from "../a11y/dom";
import type { TapeItem } from "../lib/api";
import { parseBook } from "../lib/book";
import { soldPct } from "../lib/multiday";
import { Positions } from "./Positions";
import { Tape } from "./Activity";
import { ctxFor, emptyOverview, paperRun } from "./testkit";
import { RAW_BOOK } from "./testkit-book";

vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: () => never }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
const norm = (el: Element | null | undefined) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const bookWithSector = () => {
  const b = parseBook(RAW_BOOK, 1)!;
  return { ...b, positions: b.positions.map((p) => (p.symbol === "AAPL" ? { ...p, sector: "XLP" } : p)) };
};

beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("#1333: the stock sheet", () => {
  it("says Weight (not 'Size, of the pot'), the sector's name (not XLP), and links to the stock's orders", async () => {
    await mount(<Positions />, { path: "/positions", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["book", 1], data: bookWithSector() }] });
    const row = all<HTMLButtonElement>(".pos-list button.lc-row").find((b) => b.querySelector("b")?.textContent === "Apple")!;
    await activate(row);
    const sheet = q('[role="dialog"]')!;
    const t = norm(sheet);
    expect(t).not.toContain("Size, of the pot");
    expect(t).toMatch(/Weight\s?\d+\.\d% of the pot/);
    expect(t).toContain("Consumer staples");
    expect(t).not.toMatch(/Sector\s?XLP/);
    const link = [...sheet.querySelectorAll("a")].find((a) => a.textContent?.startsWith("Orders for AAPL"))!;
    expect(link.getAttribute("href")).toBe("/activity?symbol=AAPL");
  });
  it("is a side panel on wide screens (the root carries the side class; CSS places it from 1,000 px)", async () => {
    await mount(<Positions />, { path: "/positions", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["book", 1], data: bookWithSector() }] });
    await activate(all<HTMLButtonElement>(".pos-list button.lc-row")[0]);
    expect(q(".sheet-root.side")).not.toBeNull();
  });
});

describe("#1333 a: a closed holding's result in $ and %", () => {
  it("the per cent is the result over what it cost; none when the shares or the cost were not booked", () => {
    expect(soldPct({ pnl: 446.69, qty: 8, avgCost: 245.27 })).toBeCloseTo(22.77, 2);
    expect(soldPct({ pnl: -17.35, qty: 140, avgCost: 28.5 })).toBeCloseTo(-0.435, 3);
    expect(soldPct({ pnl: 10, qty: 0, avgCost: 20 })).toBeNull();
    expect(soldPct({ pnl: null, qty: 3, avgCost: 20 })).toBeNull();
  });
});

type Fill = Extract<TapeItem, { kind: "fill" }>;
const fill = (o: Partial<Fill>): Fill => ({ kind: "fill", source: "multi_day", ts: "2026-12-09T20:59:57Z", side: "sell", qty: 1, venue_px: 1,
  shadow_px: null, fees: null, tag: null, symbol: "X", strategy: "trend_momentum", coid: "c", trade_id: null, exit_reason: "rank", pnl_usd: null, ...o });
const TAPE: TapeItem[] = [
  fill({ symbol: "PFE", qty: 76, venue_px: 28.38, coid: "kb1-trend_momentum-PFE-20261209-sell-1", ts: "2026-12-09T20:59:58Z" }),
  fill({ symbol: "BIIB", qty: 1, venue_px: 300.97, coid: "kb1-trend_momentum-BIIB-20261209-sell-1", exit_reason: "gap", ts: "2026-12-09T20:59:57Z" }),
];

describe("#1333 e: Activity for one stock (?symbol=)", () => {
  it("shows only that stock's rows, in the search field (S7-22), whose × clears the choice", async () => {
    const seeds = [{ key: ["tape", run.id], data: TAPE, infinite: true }, { key: ["health"], data: { now: "2026-12-10T15:00:00Z", heartbeat: [], halts: [], events: [],
      deadman: { armed: true, jobs: [], runs: [] }, pending_commands: [] } }];
    await mount(<Tape />, { path: "/activity?symbol=biib", route: "/activity", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds });
    const heads = () => all(".act-days .lc-words > b").map((b) => b.textContent);
    expect(heads()).toEqual(["Sold BIIB"]);
    expect(all<HTMLInputElement>('input[type="search"]')[0].value).toBe("BIIB");
    const chip = all<HTMLButtonElement>("button.act-search-x")[0];
    expect(chip.getAttribute("aria-label")).toBe("Only BIIB: show every stock");
    await activate(chip);
    expect(heads().sort()).toEqual(["Sold BIIB", "Sold PFE"]);
  });
});
