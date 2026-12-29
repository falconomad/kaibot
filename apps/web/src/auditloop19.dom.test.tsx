// @vitest-environment jsdom
// Audit loop, round 19 (the phones': apps/mobile/src/__tests__/auditloop19.test.tsx).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { booksCleared } from "./lib/accountread";
import { parseBook } from "./lib/book";
import { shellFacts } from "./lib/shellstate";
import { BookSheet } from "./pages/Positions";
import { emptyOverview, paperRun } from "./pages/testkit";
import { healthOf } from "./testkit.auditloop16";
import { ENGINES, type Raw17, raw17, runOf } from "./testkit.auditloop17";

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

// R19 remark (a): made by hand from the engine's own rows: the same check-in, of another run
const of = (r: Raw17, run: number | null, inBook = true): Raw17 => { const d = r.beat.detail as { multi_day: { book_line?: object } }, { book_line, ...md } = d.multi_day;
  return { ...r, beat: { ...r.beat, detail: { ...r.beat.detail, run_id: run ?? undefined, multi_day: inBook ? { ...md, book_line: { ...book_line, run_id: run ?? r.run + 1 } } : md } } } as Raw17; };
const clears = (r: Raw17) => { const now = Date.parse(r.now); return booksCleared(parseBook(r.kb_book, r.run).reconciled, r.beat, r.events, now, r.run); };
it.each(ENGINES)("R19, remark: only the shown run's own comparison clears its last close (%s)", (engine) => {
  const r = raw17("split-fixed", engine), detail = r.beat.detail as { run_id: number };
  expect(detail.run_id).toBe(r.run); expect(clears(r)).toBe(true);     // in a session the engine's check-in names its run
  expect(clears(of(r, r.run + 1))).toBe(false);                          // a newer run's
  expect(clears(of(r, null))).toBe(false);                               // outside a session only the book's line names it
  expect(clears(of(r, null, false))).toBe(true);                         // a check-in that names no run: as before
  const n = raw17("fee-night", engine); expect((n.beat.detail as { run_id?: number }).run_id).toBeUndefined(); expect(clears(n)).toBe(true);
  expect(clears(of(n, n.run + 1))).toBe(true);                           // what the owner accepted in the run shown does not hang on the newer one
  // the frame's red bar and Safety
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(r.now) });
  const red = (x: Raw17) => { const run = paperRun(runOf(x)), o = { ...emptyOverview(run), heartbeat: [x.beat] } as never;
    return shellFacts({ run, o, book: parseBook(x.kb_book, x.run), events: healthOf(x).events as never, link: { offline: false, dbDown: false, since: null }, stored: false, failed: false }).red.some((t) => /books and the broker disagree/.test(t)); };
  expect([red(r), red(of(r, r.run + 1))]).toEqual([false, true]);
});
