// R10-APP-1: a buy of Wed 16 Dec that did not go out, tried again at the close of Thu 17 and Fri 18 Dec: what Portfolio and Activity say of
// it at every moment, one table over (what became of it) x (when). The rows are the engine's own: it ran that week on SimBroker, its
// rows went through the database's functions with 0124, and each moment is what the page's calls answered (lib/carried.week.fixture.json, cut to
// the two stocks). On Wednesday every run is paused at 15:46 ET. The phones' test reads the same file (apps/mobile auditloop10).
import { afterEach, describe, expect, it, vi } from "vitest";
import { MOMENTS, SAID, type When, momentOf, seedsOf } from "./lib/carried.week.testkit";
import { Tape } from "./pages/Activity";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun, render, text } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
afterEach(() => { vi.useRealTimers(); });

const pages = (v: string, w: When, older = false) => {
  const m = momentOf(v, w); vi.useFakeTimers({ now: new Date(m.now), toFake: ["Date"] });
  const run = paperRun({ id: 3, status: m.status as "running", started_on: "2026-12-07" });
  const overview = { ...emptyOverview(run), ledger: m.ledger, heartbeat: [{ process: "engine", ts: m.now, detail: { state: "idle", trading_state: m.block ? "reducing_only" : "active", entry_block: m.block } }] } as never;
  const o = { ctx: ctxFor(run, { overview }), seeds: seedsOf(m, older) };
  const list = text(render(<Positions />, o)), i = list.indexOf("At the close of");
  return { list: i < 0 ? "" : list.slice(i), activity: text(render(<Tape />, o)) };
};

describe.each(Object.entries(SAID))("%s", (v, said) => {
  it.each(MOMENTS)("%s", (w) => {
    const p = pages(v, w), [xom, nee, plan] = said[w]!;
    for (const [s, words] of [["XOM", xom], ["NEE", nee]] as const) {
      if (words) expect(p.list).toContain(`${s} ${words}`);
      else expect(p.list).not.toContain(s);
    }
    expect(p.activity).toContain(`Last plan (Wed 16 Dec): ${plan}`);
    // never both: gone out and held back, bought and still open
    if (/not sent|not filled/.test(xom + nee) && !/sent again/.test(xom + nee)) expect(p.list).not.toContain("sent again at today's close");
  });
});
it("a database before 0124 has no record of a try: only what the book and this moment tell", () => {
  const OLD: [string, When, string, string][] = [
    ["all", "Thu 15:52", "XOM Buy 5 shares · carried from Wed 16 Dec, bought at today's close filled", "2 of 2 buys filled"],
    ["none", "Thu 15:52", "XOM Buy 5 shares · carried from Wed 16 Dec, sent again at today's close carried", "0 of 2 buys filled, 2 carried into today's close"],
    ["paused", "Thu 15:52", "XOM Buy 5 shares · carried from Wed 16 Dec not filled so far", "0 of 2 buys filled, rest not filled"],
    ["halted", "Thu 15:56", "XOM Buy 5 shares · carried from Wed 16 Dec not filled so far", "0 of 2 buys filled, rest not filled"],
    ["paused", "Thu 20:30", "XOM Buy 5 shares · carried from Wed 16 Dec not filled", "0 of 2 buys filled, rest not filled"],
  ];
  for (const [v, w, row, plan] of OLD) { const p = pages(v, w, true); expect(p.list, `${v} ${w}`).toContain(row); expect(p.activity, `${v} ${w}`).toContain(`Last plan (Wed 16 Dec): ${plan}`); }
  expect(pages("ended", "Thu 16:30", true).list).toBe(""); // sold in full since: nobody can say whether it was bought first
});
