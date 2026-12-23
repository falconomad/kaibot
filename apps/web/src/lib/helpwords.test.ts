// Audit 8, W8-7: Help said the language model may hold back a buy; it only watches unless the engine says otherwise.
import { describe, expect, it } from "vitest";
import { newsMode, steps } from "./helpwords";
import { UNKNOWN_STOPS } from "./stopfacts";
import { NEWS } from "./safetyview";

const ev = (type: string, ts: string) => ({ id: 1, ts, type, payload: null }) as never;
const four = (mode?: ReturnType<typeof newsMode>) => { const s = steps(UNKNOWN_STOPS, mode)[3]; return [s.h, s.s, ...s.p].join(" "); };

describe("Help, step 4: the news check", () => {
  it("it only watches: no word of holding back or halving a buy, and the same as Safety says", () => {
    expect(NEWS.tag).toContain("watching only");
    expect(four()).toContain("only watches");
    expect(four()).not.toMatch(/may hold back|or halve it, nothing else/);
  });
  it("where the engine reports a review that acts, it says what that one may do", () => {
    expect(newsMode([ev("multi_day_review_shadow", "2026-12-21T13:00:00Z"), ev("multi_day_review", "2026-12-22T13:00:00Z")])).toBe("acts");
    expect(newsMode([ev("multi_day_review", "2026-12-21T13:00:00Z"), ev("multi_day_review_shadow", "2026-12-22T13:00:00Z")])).toBe("watches");
    expect(newsMode(undefined)).toBe("watches");
    expect(four("acts")).toMatch(/may hold back a buy or halve it/);
  });
});
