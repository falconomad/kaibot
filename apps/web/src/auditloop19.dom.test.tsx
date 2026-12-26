// @vitest-environment jsdom
// Audit loop, round 19 (the phones': apps/mobile/src/__tests__/auditloop19.test.tsx).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { parseBook } from "./lib/book";
import { BookSheet } from "./pages/Positions";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

/** The finding's stock: bought at $100 on 18 Nov and at more on a later day, so the book has $106.92 for each share. */
const raw = { run_id: 7, session: "2026-12-04", mtm: { cash: 1, invested: 1, equity: 2 }, positions: [{ rule: "trend_momentum", symbol: "KO", qty: 26, avg_cost: 106.92, mark: 112, last: 112, opened_session: "2026-11-18", dividends: 0, stop: null, stop_state: "none_by_design" }] };
const closes = ["2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-12-03", "2026-12-04"].map((session, i) => ({ session, close: [99, 100, 101, 103, 111, 112][i], sma100: 95 }));

it("R19-APP-2: the chart names the day of the first buy and the average, and its point is that day's close", async () => {
  const b = parseBook(raw, 7);
  await mount(<BookSheet o={{ symbol: "KO", p: b.positions[0] }} b={b} exp={null} exits={{ trend_momentum: "target_list" }} />, { seeds: [{ key: ["price-history", "KO"], data: { points: closes } }, { key: ["stockSummary", "KO"], data: null }] });
  const svg = document.querySelector(".pricechart svg")!;
  expect(svg.textContent).toContain("First bought 18 Nov · average $106.92"); expect(svg.textContent).not.toMatch(/(^|[^t] )Bought/);
  expect(svg.getAttribute("aria-label")).toBe("Price $112.00 at the last close, 100-day average $95.00; first bought 18 Nov, average $106.92");
  const dot = svg.querySelector("[data-mark] circle")!, line = [...svg.querySelectorAll("path")].at(-1)!.getAttribute("d")!;
  expect(line.split(/[ML]/)[2]).toBe(`${Number(dot.getAttribute("cx")).toFixed(1)},${Number(dot.getAttribute("cy")).toFixed(1)}`);  // $100, on the line
});
