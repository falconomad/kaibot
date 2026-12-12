// #1328 (UI-10, audit 5 section 5.14): one date form, one clock form, shares spelled out, on every page.
import { describe, expect, it } from "vitest";
import { clock, dateWord, day, dateEt, shares, timeBoth } from "./fmt";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const now = new Date("2026-12-12T12:00:00Z");
describe("dates", () => {
  it("'Fri 11 Dec'; the year only when it is not this year", () => {
    expect(dateWord("2026-12-11", now)).toBe("Fri 11 Dec");
    expect(dateWord("2027-01-04", now)).toBe("Mon 4 Jan 2027");
    expect(dateWord("2025-12-31", now)).toBe("Wed 31 Dec 2025");
  });
  it("a timestamp is New York's day: 02:00 UTC on 10 Dec is still 9 Dec at the market", () => {
    expect(dateWord("2026-12-10T02:00:00Z", now)).toBe("Wed 9 Dec");
  });
  it("day() and dateEt() write the same form", () => {
    expect(day("2026-11-16")).toBe("Mon 16 Nov");
    expect(dateEt("2026-11-16T15:00:00Z")).toBe("Mon 16 Nov");
  });
  it("not a date: the text as it came, never 'Invalid Date'", () => {
    expect(dateWord("soon", now)).toBe("soon");
  });
});

describe("clock times", () => {
  it("the viewer's time first, then New York's", () => {
    expect(clock("2026-12-09T20:50:00Z", "Europe/Berlin")).toBe("21:50 (15:50 ET)");
    expect(clock("2026-12-09T20:50:00Z", "Asia/Tokyo")).toBe("05:50 (15:50 ET)");
    expect(clock("2026-07-09T19:50:00Z", "Europe/Berlin")).toBe("21:50 (15:50 ET)"); // summer: both zones shift
  });
  it("a viewer on New York's clock sees one time", () => {
    expect(clock("2026-12-09T20:50:00Z", "America/New_York")).toBe("15:50 ET");
    expect(clock("2026-12-09T20:50:00Z", "America/Toronto")).toBe("15:50 ET");
  });
  it("timeBoth is the same as clock (tests run in Berlin, vite.config.ts)", () => {
    expect(timeBoth("2026-12-09T20:50:00Z")).toBe("21:50 (15:50 ET)");
  });
  it("not a time: empty", () => { expect(clock("x", "Europe/Berlin")).toBe(""); });
});

describe("shares", () => {
  it("spelled out, singular for one", () => {
    expect(shares(1)).toBe("1 share");
    expect(shares(9)).toBe("9 shares");
    expect(shares(0.5)).toBe("0.5 shares");
  });
});

describe("no page formats a date by the browser's locale", () => {
  // en-GB and en-US browsers wrote "18/12/2026" and "12/18/2026" for the same day (the invite table)
  const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(f) && !/\.test\./.test(f) ? [p] : [];
  });
  it("no toLocaleDateString / toLocaleTimeString in pages and components", () => {
    const root = join(__dirname, "..");
    const bad = [...files(join(root, "pages")), ...files(join(root, "components"))]
      .filter((p) => /toLocale(Date|Time)String\(/.test(readFileSync(p, "utf8")));
    expect(bad).toEqual([]);
  });
});
