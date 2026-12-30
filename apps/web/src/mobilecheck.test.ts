// The mobile check (scripts/mobile_check.py, `npm run check:mobile`) must answer the same whenever it runs. It once
// read the wall clock: Home hides the daily note during market hours (lib/engineevents.showNote), so the check's
// "the note card is there" failed on every run between 09:30 and 16:00 New York and passed at night. Its clock is now
// one of two fixed instants, for the browser and for the mock. This guards that from the source, as routes.test.ts
// guards main.tsx: the check itself needs a browser and is not part of `vitest run`.
import { describe, expect, it } from "vitest";
import check from "../scripts/mobile_check.py?raw";
import mock from "../scripts/stress_mock.py?raw";
import { splitLike } from "./lib/book";
import { marketHours } from "./lib/engineclock";
import { isToday, showNote } from "./lib/engineevents";

const instant = (name: string) => {
  const m = new RegExp(`^${name} = dt\\.datetime\\((\\d+), (\\d+), (\\d+), (\\d+), (\\d+), tzinfo=dt\\.UTC\\)`, "m").exec(check);
  if (!m) throw new Error(`mobile_check.py has no fixed instant ${name}`);
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]));
};
const etDay = (d: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(d);

describe("the mobile check does not depend on when it runs", () => {
  it("never reads the wall clock", () => {
    expect(check).not.toMatch(/datetime\.now\(|\.today\(\)|time\.time\(/);
    expect(mock).not.toMatch(/datetime\.now\(|\.today\(\)|time\.time\(/);
  });

  it("every page's clock is pinned, and every mock is built at an instant", () => {
    // one place makes a browser context, and it sets the clock
    expect(check.match(/browser\.new_context\(/g)).toHaveLength(1);
    expect(check).toMatch(/ctx = browser\.new_context\(\*\*kw\)\n\s+ctx\.clock\.set_fixed_time\(at\)/);
    // a mock with no instant falls back to the wall clock (mock_data.Mock)
    expect(check).not.toMatch(/Mock\("running"\)/);
  });

  it("OPEN is in market hours and CLOSED after the close of the same New York day, by the app's own rules", () => {
    const open = instant("OPEN"), closed = instant("CLOSED");
    expect(marketHours(open)).toBe(true);
    expect(marketHours(closed)).toBe(false);
    expect(etDay(closed)).toBe(etDay(open));
    // the mock's "today" is the date five hours before UTC: the same day as New York's at both instants
    for (const d of [open, closed]) expect(new Date(d.getTime() - 5 * 3_600_000).toISOString().slice(0, 10)).toBe(etDay(d));
    // so tonight's note shows after the close as "Today", and never while the market is open
    const tonight = { session: etDay(closed), text: "x", source: "model" as const, why: null };
    expect(showNote(tonight, closed)).toBe(true);
    expect(isToday(tonight, closed)).toBe(true);
    expect(showNote(tonight, open)).toBe(false);
  });

  it("the stress run covers the note at its worst: long, the template with its reason, and text with nowhere to break", () => {
    for (const name of ["long", "template", "token"]) expect(mock).toMatch(new RegExp(`"${name}": \\{`));
    expect(check).toMatch(/def stress_notes\(/);
    expect(check).toMatch(/\n {4}stress_notes\(browser, dist, metrics, fails\)/);
  });

  it("the stress run covers the live state (19 Nov 2026): the market open, /api/marks answered by the mock, long figures", () => {
    // the mock answers as api/marks.ts does, at the check's own instant, and only when asked to be live
    expect(mock).toMatch(/def marks\(self\) -> dict \| None:/);
    expect(mock).toMatch(/"available": True, "as_of": mock_data\.iso\(self\.now - dt\.timedelta\(seconds=4\)\), "positions": rows/);
    for (const field of ['"symbol"', '"qty"', '"price"', '"prev_close"']) expect(mock).toContain(field);
    // prices far from the close for the biggest holdings: a six-digit value and gain, a deep loss. None may look like a
    // split (R7-APP-4), or the page shows no live price at all and the run measures nothing (#2160)
    const live = JSON.parse(/\nLIVE = (\{.*\})/.exec(mock)![1]) as Record<string, number>;
    expect(Object.keys(live)).toEqual(expect.arrayContaining(["PLTRWW", "WMT", "CRM"]));
    expect(live.PLTRWW).toBeGreaterThan(1.7); expect(live.WMT).toBeLessThan(0.6);
    for (const [s, x] of Object.entries(live)) expect(splitLike(x, 1), s).toBe(false);
    expect(mock).toContain('LIVE_QTY = {"PLTRWW": 10}');
    // the check serves it, runs with the market open at all three phone widths, and is part of --stress
    expect(check).toMatch(/if p == "\/api\/marks" and marks and marks\(\):/);
    expect(check).toMatch(/def stress_live\(/);
    expect(check).toMatch(/for w, h in PHONES:\n {8}for name, path, live in \[\("home", "\/", True\), \("positions", "\/positions", True\), \("home-fallback", "\/", False\)\]:\n {12}ctx = context\(browser, OPEN,/);
    expect(check).toMatch(/StressMock\("running", OPEN, live=live\)/);
    expect(check).toMatch(/\n {4}stress_live\(browser, dist, metrics, fails\)/);
    // what it fails on: a freshness line while live (#604: a live figure says nothing), a late one's line off one line
    // or off the screen, a figure wider than its column, a row without today
    expect(check).toMatch(/\(st\["line"\] and \(st\["lines"\] != 1 or st\["over"\] or st\["size"\] != "13px"\)\) or st\["wide"\] or st\["heroOver"\] or st\["moving"\]/);
    expect(check).toMatch(/if live and \(st\["line"\] or st\["days"\] != want/);
  });
});

// Mobile audit (owner, 4 Dec 2026): no page may scroll sideways at 320 px. The browser check measures it every night
// (TINY); this keeps the size and its overflow rule in the check, and the header's room for it in the stylesheet.
import css from "./app.css?raw";

describe("320 px: no horizontal scroll on any page", () => {
  it("the check measures every route at 320 px and fails on a page wider than the screen", () => {
    expect(check).toMatch(/^TINY = \(320, 568\)$/m);
    expect(check).toMatch(/sizes = \[s for s in \[TINY, SMALLEST\] \+ PHONES \+ DESKTOP/);
    expect(check).toMatch(/if \(w, h\) == TINY:[^]*?if wide\["over"\]:\n\s+fails\.append/);
  });
  // below 360 px only (359, a token-lint breakpoint): at 360 the header keeps its 16 px sides and the 37.5 px logo
  it("under 360 px the header gives the trading chip its room: 12 px sides, a 4 px gap (--sp-1, D7-9)", () => {
    const tiny = /@media \(max-width: 359px\) \{\n([^]*?)\n\}/.exec(css)?.[1] ?? "";
    expect(css).not.toMatch(/@media \(max-width: 360px\) \{\n  header\.top \{ padding-left: 12px/);
    // D7-15: never less than the notch's inset either
    expect(tiny).toMatch(/header\.top \{ padding-left: max\(var\(--sp-3\), env\(safe-area-inset-left\)\); padding-right: max\(var\(--sp-3\), env\(safe-area-inset-right\)\); gap: var\(--sp-1\); \}/);
  });
  it("a loading placeholder is never wider than its column (the 320 px hero bar pushed the page 16 px wide)", () => {
    expect(css).toMatch(/\.sk \{ display: block; flex: 1 1 auto; min-width: 0; max-width: 100%;/);
  });
});
