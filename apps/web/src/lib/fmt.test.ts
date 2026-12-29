// #1328 (UI-10, audit 5 section 5.14): one date form, one clock form, shares spelled out, on every page.
import { describe, expect, it, vi } from "vitest";
import { atClock, clock, dateWord, day, dateEt, shares, timeBoth } from "./fmt";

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

describe("the header's clock", () => {
  it("R26-APP-1: follows the device when its time zone changes with the page open", () => {
    const at = Date.parse("2026-12-15T17:35:00Z"), real = Intl.DateTimeFormat.prototype.resolvedOptions;
    let zone = "Europe/Berlin";
    vi.useFakeTimers({ now: at, toFake: ["Date"] });
    const spy = vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockImplementation(function (this: Intl.DateTimeFormat) {
      return { ...real.call(this), timeZone: zone };
    });
    try {
      expect(atClock(at)).toBe("18:35");
      zone = "America/New_York";
      expect(atClock(at)).toBe("12:35");
      // R61-PHONE-2: another day is the device's day, not New York's
      zone = "Europe/Berlin"; vi.setSystemTime(Date.parse("2027-01-04T17:31:00Z"));
      expect(atClock(Date.parse("2027-01-01T00:30:00Z"))).toBe("Fri 1 Jan, 01:30");
    } finally { spy.mockRestore(); vi.useRealTimers(); }
  });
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
  const src = import.meta.glob(["../pages/**/*.tsx", "../components/**/*.tsx", "!**/*.test.tsx"], { query: "?raw", import: "default", eager: true }) as Record<string, string>;
  it("no toLocaleDateString / toLocaleTimeString in pages and components", () => {
    expect(Object.keys(src).length).toBeGreaterThan(20);
    expect(Object.entries(src).filter(([, t]) => /toLocale(Date|Time)String\(/.test(t)).map(([p]) => p)).toEqual([]);
  });
});
