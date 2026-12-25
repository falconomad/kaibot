// @vitest-environment jsdom
// Audit loop, round 3 (the phones': apps/mobile/src/__tests__/auditloop3.test.tsx).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { InstallApp } from "./components/InstallApp";
import { vsSameText } from "./lib/marks";
import { parseSold, soldPct } from "./lib/multiday";
import { soldLine } from "./lib/portfolioview";
import { type Order, comparison, contributions } from "./lib/results";
import { useHelpedHurt } from "./lib/useResults";
import { NotOwner } from "./pages/SignIn";
import { firstNumbers } from "./profiles/side";

vi.mock("./lib/api", async () => import("./pages/testkit-api"));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

it("R3-APP-9: Settings says what is shown without a connection", async () => {
  await mount(<InstallApp />, {});
  expect(page()).toContain("Opened without a connection, it shows the last visit's figures with their time, if they are less than a day old, and says that it is offline.");
  expect(page()).not.toMatch(/never shows old|live data only/);
});

it.each([[0], [0.4], [-0.99], [1], [-1], [25]])("R3-APP-4: Home and Results call the same gap level (%s)", (d) => {
  const level = /^Level with the same amount in SPY/;
  expect(level.test(vsSameText(d, "none"))).toBe(level.test(comparison(d, 0)!));
  if (level.test(comparison(d, 0)!)) expect([vsSameText(d, "none"), vsSameText(d, "close"), vsSameText(d, "none", false)]).toEqual(["Level with the same amount in SPY", "Level with the same amount in SPY at last close", "Level with the same amount in SPY"]);
});

it("R3-APP-5: the server is back while the device counts as online: asked again by itself, and only while the check failed", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const retry = vi.fn();
  await mount(<NotOwner failed error={new TypeError("Failed to fetch")} retry={() => retry()} />);
  expect(page()).toContain("This screen tries again when the connection is back.");
  vi.advanceTimersByTime(15_000); expect(retry).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(30_000); expect(retry).toHaveBeenCalledTimes(3);
  await unmount(); vi.advanceTimersByTime(60_000); expect(retry).toHaveBeenCalledTimes(3);
  await mount(<NotOwner failed={false} retry={() => retry()} />);
  vi.advanceTimersByTime(60_000); expect(retry).toHaveBeenCalledTimes(3);
});

// JPM: bought at $300, $3.00 paid while held, sold at $293.15 (the auditor's figures)
const JPM = { rule: "trend_momentum", symbol: "JPM", opened_session: "2026-11-18", closed_session: "2026-12-09", qty: 1, avg_cost: 300, exit_px: 293.15, pnl_usd: -6.85, dividends: 3, days_held: 21, reason: "rank" };
const order = (side: "buy" | "sell", avgPx: number, session: string): Order => ({ key: side, session, side, symbol: "JPM", qty: 1, avgPx, pnl: null, reason: null, stop: false });
const held = { rule: "r", symbol: "JPM", qty: 1, avgCost: 300, mark: 301, priced: true, opened: null, dividends: 2, stop: null } as never;
it("R3-APP-1: a sold stock keeps the dividends it was paid", () => {
  const [x] = parseSold([JPM]);
  expect([x.pnl, x.dividends]).toEqual([-3.85, 3]); expect(soldPct(x)).toBeCloseTo(-1.283, 2); expect(soldLine(x)).toMatch(/\$3\.00 of it dividends$/);
  expect(parseSold([{ ...JPM, pnl_usd: null }])[0].pnl).toBeNull(); expect(soldLine(parseSold([{ ...JPM, dividends: 0 }])[0])).not.toContain("dividends");
  const end = { session: "2026-12-10", positions: [] };
  expect(contributions(null, end, [order("buy", 300, "2026-11-18"), order("sell", 293.15, "2026-12-09")], [x])[0].usd).toBe(-3.85);
  // a period that began while it was held: only what was paid in it
  expect(contributions({ positions: [held] }, end, [order("sell", 293.15, "2026-12-09")], [x])[0].usd).toBe(-6.85);
  // sold after the latest booked close: not in it yet
  expect(contributions(null, { session: "2026-12-08", positions: [held] }, [order("buy", 300, "2026-11-18")], [x])[0].usd).toBe(3);
});
it.each([[parseSold([JPM]), "The stocks, with their dividends, add up to ▼ −$3.85; the pot changed ▲ +$5.00. The rest is cash and costs."],
  [null, "The stocks add up to ▼ −$6.85; the pot changed ▲ +$5.00. The rest is cash, costs and the dividends of stocks sold."]])("R3-APP-1: what the rest is", async (sold, words) => {
  const pt = { session: "2026-12-10", pot: 10_005 } as never, r = { period: { key: "run", pts: [{ session: "2026-11-18" } as never, pt], prev: null } as never, orders: [order("buy", 300, "2026-11-18"), order("sell", 293.15, "2026-12-09")],
    book: { isError: false, data: { session: "2026-12-10", positions: [] } } as never, orderQ: { isError: false } as never, fig: { potUsd: 5 }, sold, soldLoading: false };
  function H() { const h = useHelpedHurt(1, r); return <p>{h.state === "ready" ? h.rest : h.state}</p>; }
  await mount(<H />, {});
  expect(page()).toBe(words);
});

it.each([
  ["Thu 17 Dec, during the session: not that evening", "2026-12-17T17:31:00Z", "2026-12-17T18:00:00Z", "First numbers after Fri 18 Dec"],
  ["before the open: that evening", "2026-12-17T14:29:00Z", "2026-12-17T14:40:00Z", "First numbers after Thu 17 Dec"],
  ["exactly at the open: the next one", "2026-12-17T14:30:00Z", "2026-12-17T14:40:00Z", "First numbers after Fri 18 Dec"],
  ["Friday after the open: Monday", "2026-12-18T17:00:00Z", "2026-12-19T17:00:00Z", "First numbers after Mon 21 Dec"],
  ["Christmas Eve after the open: over the holiday", "2026-12-24T17:00:00Z", "2026-12-25T17:00:00Z", "First numbers after Mon 28 Dec"],
  ["that day is past and none came", "2026-12-17T17:31:00Z", "2026-12-21T17:00:00Z", "No numbers yet"],
])("R3-APP-7: %s", (_n, created_at, now, words) => {
  expect(firstNumbers({ last_session: null, status: "active", created_at }, Date.parse(now))).toBe(words);
  expect(firstNumbers({ last_session: null, status: "stopped", created_at }, Date.parse(now))).toBe("No numbers: it ended before its first evening");
  expect(firstNumbers({ last_session: "2026-12-18", status: "active", created_at }, Date.parse(now))).toBeNull();
});
