// @vitest-environment jsdom
// Audit loop, round 31: the evening of trims and price exits, in Activity and in Portfolio (the phones': apps/mobile/src/__tests__/auditloop31.test.tsx).
import { type ReactElement, act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { setYearClock } from "./lib/fmt";
import { Tape } from "./pages/Activity";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { CLOSE, TO_CLOSED, WHY, evening } from "./testkit.auditloop31";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const text = (e: Element | null) => (e?.textContent ?? "").replace(/\s+/g, " ");
const RUN = paperRun({ id: 7, amount_usd: 95_000, started_on: "2026-11-16", level: "balanced" });
async function open(el: ReactElement, w: ReturnType<typeof evening>, path = "/") {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(w.now) }); setYearClock(() => new Date());
  const overview = { ...emptyOverview(RUN), heartbeat: [{ process: "engine", ts: w.now, detail: { state: "managing", trading_state: "active", entry_block: null } }] } as unknown as Overview;
  await mount(el, { ctx: ctxFor(RUN, { overview }), seeds: w.seeds, path, route: path.split("?")[0] }); await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}

it.each(WHY)("R31-APP-2: %s, %s of %s: %s, under Closed: %s", async (at, symbol, sold, why, closed, change) => {
  await open(<Tape />, evening(at, change));
  // the row of that day: the rows stand under their day's header, newest first
  const rows = [...document.querySelectorAll("button")].filter((b) => text(b).startsWith(`Sold ${symbol}`)), days = [...new Set(evening(at).tape.filter((x) => x.symbol === symbol && x.side === "sell").map((x) => String(x.ts).slice(0, 10)))].sort().reverse();
  const row = rows[days.indexOf(sold)];
  expect(text(row)).toContain(` · ${why}`); expect(text(row)).not.toContain("· sold");
  await act(async () => row.click());
  const sheet = text(document.querySelector('[role="dialog"]'));
  expect(sheet).toContain(`Why it sold${why}`); expect(sheet.includes(TO_CLOSED)).toBe(closed);
});
it("R31-APP-2: Closed says why each holding was sold", async () => {
  await open(<Positions />, evening("exits.end"), "/positions?show=closed");
  const page = text(document.body);
  for (const [symbol, why] of [["KO", "longest time held"], ["V", "longest time held"], ["AMZN", "stop loss"], ["GOOGL", "longest time held"]]) expect(page).toMatch(new RegExp(`${symbol}(?:(?!shares).)*${why} · held`));
  expect(page).not.toMatch(/LLY|sold · held/);
});
it.each(CLOSE)("R31-APP-1: %s, the orders at the close of %s say what was sold and what was not", async (at, on, orders, change) => {
  await open(<Positions />, evening(at, change));
  const page = text(document.body), list = page.slice(page.indexOf(`At the close of ${on}`));
  for (const [symbol, line, tag] of orders) expect(list).toContain(`${symbol} ${line}${tag}`);
  expect(list).not.toMatch(/of -\d/);
});
