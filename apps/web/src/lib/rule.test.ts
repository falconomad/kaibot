import { describe, expect, it } from "vitest";
import { backWord, about, aboutText, endLineNote, levelCardLines, levelFrom, levelOptionLines, nextOrders, nextWeekly, receiptText, sendClock } from "./rule";

const at = (iso: string) => Date.parse(iso);

describe("levels in dollars", () => {
  it("about: the pot times the cap, rounded to the thousand", () => {
    expect(about(93_210, 100)).toBe(93_000);
    expect(about(93_210, 60)).toBe(56_000);
    expect(about(93_210, 30)).toBe(28_000);
    expect(aboutText(93_210, 30)).toBe("about $28,000");
  });
  it("R25-APP-1: a small pot has finer steps, so the figure is never off by more than a twentieth", () => {
    expect([30, 60, 100].map((c) => about(1_000, c))).toEqual([300, 600, 1_000]); // it said "about $0" and "about $1,000"
    expect([30, 60, 100].map((c) => about(1_500, c))).toEqual([450, 900, 1_500]);
    expect([30, 60, 100].map((c) => about(5_000, c))).toEqual([1_500, 3_000, 5_000]);
    expect([30, 60, 100].map((c) => about(100_000, c))).toEqual([30_000, 60_000, 100_000]);
    expect(aboutText(1_037.42, 30)).toBe("about $310"); expect(aboutText(4_812.6, 60)).toBe("about $2,900");
    for (let pot = 700; pot < 120_000; pot = pot * 1.01) for (const c of [20, 30, 60, 100]) expect(Math.abs(about(pot, c) / (pot * c / 100) - 1)).toBeLessThanOrEqual(0.05);
    expect(levelCardLines("conservative", 1_000).invested).toBe("Up to 30% of the pot in stocks (about $300)");
    expect(levelOptionLines("balanced", 1_000)[0]).toBe("Up to 60% of the pot in stocks (about $600).");
  });
  it("the level card at Hunter, the engine's end line winning", () => {
    expect(levelCardLines("aggressive", 93_210, 27)).toEqual({ invested: "Up to 100% of the pot in stocks (about $93,000)",
      caps: "No stock above 20% · no sector above 40%", end: "kaibo ends this rule if the pot falls 27% below its peak." });
    expect(levelCardLines("balanced", null).invested).toBe("Up to 60% of the pot in stocks");
  });
  it("the sheet's lines", () => {
    expect(levelOptionLines("conservative", 93_210)).toEqual(["Up to 30% of the pot in stocks (about $28,000).",
      "No stock above 10%. Ends the rule at 13% below the peak."]);
  });
  it("the end-line note only when the new line is closer than twice the fall", () => {
    expect(endLineNote(3.2, "conservative")).toBeNull();
    expect(endLineNote(9.5, "conservative")).toBe("The pot is 9.5% below its peak. At Steady the rule would end at 13%.");
    expect(endLineNote(null, "conservative")).toBeNull();
  });
});

describe("dates", () => {
  it("a level applies from the next open: today before 09:30 ET, else the next trading day; the heartbeat's next_open wins", () => {
    expect(levelFrom(at("2026-12-11T13:00:00Z"))).toBe("2026-12-11"); // Fri 08:00 ET
    expect(levelFrom(at("2026-12-11T16:00:00Z"))).toBe("2026-12-14"); // Fri 11:00 ET -> Mon
    expect(levelFrom(at("2026-12-24T20:00:00Z"))).toBe("2026-12-28"); // Christmas skipped
    expect(levelFrom(at("2026-12-11T16:00:00Z"), "2026-12-15T14:30:00Z")).toBe("2026-12-15");
  });
  const days = (from: string, n: number) => { const out: string[] = []; let t = Date.parse(`${from}T12:00:00Z`);
    while (out.length < n) { const d = new Date(t).toISOString().slice(0, 10); const w = new Date(t).getUTCDay();
      if (w > 0 && w < 6 && d !== "2026-12-25" && d !== "2027-01-01") out.push(d); t += 86_400_000; } return out; };
  it("the next weekly orders: Wednesday, decided after Tuesday's close", () => {
    expect(nextWeekly(at("2026-12-12T17:00:00Z"), days("2026-12-14", 10))).toEqual({ decide: "2026-12-15", send: "2026-12-16" });
  });
  it("Wednesday after the send window: next week", () => {
    expect(nextWeekly(at("2026-12-16T21:30:00Z"), days("2026-12-16", 10))).toEqual({ decide: "2026-12-22", send: "2026-12-23" });
  });
  it("W10-3: Thursday of a week whose Wednesday is over is not that week's order day, also when the list starts today", () => {
    const next = { decide: "2026-12-29", send: "2026-12-30" };
    expect(nextWeekly(at("2026-12-24T12:00:00Z"), days("2026-12-24", 10).filter((d) => d !== "2026-12-25"))).toEqual(next); // before the open of the short day
    expect(nextWeekly(at("2026-12-23T22:00:00Z"), days("2026-12-24", 10).filter((d) => d !== "2026-12-25"))).toEqual(next); // Wednesday evening, by the next open
    // a week whose Wednesday was a holiday: Thursday is the day
    expect(nextWeekly(at("2027-01-01T12:00:00Z"), days("2027-01-04", 10))).toEqual({ decide: "2027-01-05", send: "2027-01-06" });
  });
  it("a Wednesday without a session moves the orders to Thursday", () => {
    const s = days("2026-12-28", 10).filter((d) => d !== "2026-12-30");
    expect(nextWeekly(at("2026-12-28T15:00:00Z"), s)).toEqual({ decide: "2026-12-29", send: "2026-12-31" });
  });
  it("the send clock follows the day's summer or winter time", () => {
    expect(sendClock("2026-12-16", "Europe/Berlin")).toBe("21:50 (15:50 ET)");
    expect(sendClock("2026-12-16", "America/New_York")).toBe("15:50 ET");
    expect(sendClock("2026-12-24", "Europe/Berlin")).toBe("18:50 (12:50 ET)"); // early close
  });
});

describe("the receipt", () => {
  it("in the spec's words", () => {
    expect(receiptText("sent", "15:41", null)).toBe("Sent at 15:41. Waiting for kaibo to pick it up.");
    expect(receiptText("applied", "15:41", "Hunter today · Balanced from Mon 14 Dec")).toBe("Done at 15:41. Hunter today · Balanced from Mon 14 Dec.");
    expect(receiptText("offline", "15:41", null)).toBe("Sent at 15:41. kaibo is not running; it picks this up when it is back.");
  });
});

// #1338 follow-up: the sheet's words from Backend's answer on #1353 (no forced sale; the red line ends the rule)
import { endsRule, holdingsEffect } from "./rule";
describe("level change effects (#1353)", () => {
  it("past the new end line, the note says the rule ends in the next session and sells every stock", () => {
    expect(endsRule(15, "conservative")).toBe(true);
    expect(endsRule(12.9, "conservative")).toBe(false);
    expect(endsRule(null, "conservative")).toBe(false);
    expect(endLineNote(15, "conservative")).toBe("The pot is 15% below its peak: at Steady kaibo ends this rule in the next session and sells every stock.");
  });
  it("lowering keeps the stocks and only stops buys; raising gives room for buys", () => {
    expect(holdingsEffect("aggressive", "conservative")).toMatch(/keeps the stocks it holds and sells them only as the rule says/);
    expect(holdingsEffect("aggressive", "conservative")).toMatch(/next resize week/);
    expect(holdingsEffect("conservative", "balanced")).toMatch(/more room for buys from the next weekly orders/);
    expect(holdingsEffect("balanced", "balanced")).not.toMatch(/not available/);
  });
});

describe("R36-APP-1: what comes first when kaibo is back", () => {
  const md = (state: string, fill_session: string, next_fill?: string) => ({ rules: { trend_momentum: { next_fill, standing: { state, fill_session } } } }), at = (iso: string) => Date.parse(iso);
  const WED = { decide: "2026-12-29", send: "2026-12-30" }, NEXT = { decide: "2027-01-05", send: "2027-01-06" };
  it.each([["on the day of the orders", WED, "2026-12-30T17:00:00Z", md("due", "2026-12-30"), "any orders already decided go out"], ["the day after, still down", NEXT, "2026-12-31T17:00:00Z", md("due", "2026-12-30"), "any orders already decided go out"],
    ["down since before the decision", WED, "2026-12-30T17:00:00Z", md("met", "2026-12-23"), "next decision Tue 29 Dec"], ["down until the next decision's day is over", NEXT, "2027-01-06T14:00:00Z", md("due", "2026-12-30"), "next decision Tue 5 Jan"],
    ["nothing reported", WED, "2026-12-29T17:00:00Z", null, "next decision Tue 29 Dec"]] as const)("%s", (_n, next, now, multiDay, says) => {
    expect(backWord(next, at(now), multiDay)).toMatch(new RegExp(`^When kaibo is back: ${says}`));
  });
  it("once the decision after the reported one was missed too, that one comes first, and never the old orders again (QA of round 36)", () => {
    const days = ["2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08", "2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14", "2027-01-19", "2027-01-20"];
    const says = (iso: string, d: unknown) => { const now = at(iso); return backWord(nextOrders(now, days.filter((x) => x >= iso.slice(0, 10)), d, true)!, now, d).replace("When kaibo is back: ", ""); };
    const due = md("due", "2026-12-30", "2027-01-06"), old = "any orders already decided go out.", missed = "a decision it missed comes first, if it is not too old.";
    for (const t of ["2026-12-30T17:00:00Z", "2026-12-30T21:30:00Z", "2027-01-05T20:50:00Z"]) expect(says(t, due)).toBe(old);
    for (const t of ["2027-01-05T21:05:00Z", "2027-01-06T20:56:00Z"]) expect(says(t, due)).toMatch(/^next decision Tue 5 Jan/);
    for (const t of ["2027-01-06T20:58:00Z", "2027-01-07T15:00:00Z", "2027-01-11T15:00:00Z", "2027-01-14T15:00:00Z"]) expect(says(t, due)).toBe(missed);
    expect(says("2027-01-05T15:00:00Z", md("met", "2026-12-23", "2026-12-30"))).toBe(missed); // down since before Tuesday's decision
  });
});
