// Lane web8: the audit 5 polish items it built (#1332, #1334, #1335) and their pure helpers.
import { describe, expect, it, vi } from "vitest";
import { movers } from "./lib/holdrows";
import { hasDates } from "./components/UpcomingEarnings";
import { parseUpcoming } from "./lib/earnings";
import { runStateSentence } from "./pages/Settings";
import { paperRun } from "./pages/testkit";
import liveSrc from "./pages/Home.tsx?raw";
import lowSrc from "./components/HomeLow.tsx?raw";
import healthSrc from "./pages/Safety.tsx?raw";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const row = (symbol: string, day: number | null) => ({ symbol, day });

describe("#1332 b: the day's biggest movers", () => {
  it("the biggest rise and the biggest fall, then the next largest move, shown up to down", () => {
    const rows = [row("A", 0.2), row("B", -3), row("C", 1.5), row("D", -0.1), row("E", 2.5)];
    expect(movers(rows)!.map((r) => r.symbol)).toEqual(["E", "C", "B"]);
  });
  it("a red day: the three largest falls", () => {
    expect(movers([row("A", -1), row("B", -3), row("C", -2), row("D", -0.5)])!.map((r) => r.symbol)).toEqual(["A", "C", "B"]);
  });
  it("no live day change for every row, or few rows: null (the largest holdings show)", () => {
    expect(movers([row("A", 1), row("B", null), row("C", 2), row("D", 3)])).toBeNull();
    expect(movers([row("A", 1), row("B", 2)])).toBeNull();
  });
});

describe("#1332 a: the earnings card only with a date", () => {
  const data = parseUpcoming({ today: "2026-11-27", fetched_at: "2026-11-27T01:00:05Z",
    items: [{ symbol: "MSFT", report_date: "2026-12-02", days_until: 5 }] })!;
  it("a held stock that reports soon: shown; none, or never fetched: not", () => {
    expect(hasDates(data, ["MSFT"])).toBe(true);
    expect(hasDates({ ...data, items: [] }, ["MSFT"])).toBe(false);
    expect(hasDates({ ...data, fetchedAt: null }, ["MSFT"])).toBe(false);
  });
  it("Home reserves no space for it on a first visit", () => {
    expect(liveSrc).not.toMatch(/<Reserve id="lines"|earningsBase/); // the notices come in order (components/Reserve InOrder)
  });
});

describe("#1332 c d e: Home's first screen and Details", () => {
  it("no raw S&P 500 lead on the first screen; the rule's limits and How kaibo decides are rows; two columns", () => {
    expect(liveSrc).toContain('{vsSame === null && <span className="muted desk-only">{vsSpyText(vsSpy, spyAt, true, end?.spyGap)}</span>}');
    expect(liveSrc).not.toContain('id="rules-h"');
    expect(lowSrc).toMatch(/<ul className="rows home-detail-rows">/);
    expect(liveSrc).toContain('<div className="home-cols">');
  });
});

describe("#1334 b: Safety's Today row is the weekly decision", () => {
  it("no 'Today's scan' row; the scan card sits in Technical details", () => {
    expect(healthSrc).not.toContain('<SheetRow head="Today\'s scan"');
    expect(healthSrc).toContain('<SheetRow head={view.decision.head}');
  });
});

describe("#1335 a: this run in two sentences", () => {
  it("running, paused, ended, with or without a level change", () => {
    const run = paperRun({ status: "running", started_on: "2026-11-16" });
    expect(runStateSentence(run, null)).toBe("It is running; no level change is scheduled.");
    expect(runStateSentence({ ...run, status: "paused" }, { level: "balanced", from: "2026-12-21" })).toMatch(/^It is paused: no new buys; it moves to Balanced from Mon 21 Dec\.$/);
    expect(runStateSentence({ ...run, status: "ended", end_reason: "stopped by you" }, null)).toBe("It is ended (stopped by you), and its record is read-only.");
  });
});
