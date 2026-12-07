// #1070: lib/extended.ts, the pure rules (the page itself: extended.dom.test.tsx).
import { describe, expect, it } from "vitest";
import { closeAt, extNow, printSession } from "./lib/extended";

describe("the calendar", () => {
  it("closeAt: 16:00 ET in winter and summer, 13:00 on an early close", () => {
    expect(new Date(closeAt("2026-12-07")).toISOString()).toBe("2026-12-07T21:00:00.000Z");
    expect(new Date(closeAt("2026-07-06")).toISOString()).toBe("2026-07-06T20:00:00.000Z");
    expect(new Date(closeAt("2026-12-24")).toISOString()).toBe("2026-12-24T18:00:00.000Z");
  });
  it("extNow: after hours start at an early close; no pre-market or after hours on a holiday", () => {
    expect(extNow(Date.parse("2026-12-24T18:30:00Z"))).toBe("after"); // 13:30 ET, early close
    expect(extNow(Date.parse("2026-12-25T13:00:00Z"))).toBeNull(); // Christmas 08:00 ET
    expect(extNow(Date.parse("2026-12-08T17:40:00Z"))).toBeNull(); // regular session
  });
  it("printSession: a regular-session print is not an extended one", () => {
    expect(printSession(Date.parse("2026-12-07T20:59:00Z"))).toBeNull();
    expect(printSession(Date.parse("2026-12-07T21:00:30Z"))).toBe("after");
    expect(printSession(Date.parse("2026-12-08T03:00:00Z"))).toBe("overnight");
  });
});
