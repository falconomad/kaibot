import { describe, expect, it } from "vitest";
import { about, aboutText, endLineNote, levelCardLines, levelFrom, levelOptionLines, nextWeekly, receiptText, ruleLines, sendClock } from "./rule";
import prereg from "../../../../docs/prereg/trend_momentum.md?raw";

const at = (iso: string) => Date.parse(iso);

describe("the rule card's five lines (docs/prereg/trend_momentum.md, not the audit's sketch)", () => {
  const lines = ruleLines("21:50 (15:50 ET)");
  it("five labels in the spec's order", () => {
    expect(lines.map((l) => l.label)).toEqual(["Picks from", "Looks for", "Holds", "Decides", "Stays out when"]);
  });
  it("each figure is the pre-registration's", () => {
    const all = lines.map((l) => l.text).join(" ");
    expect(all).toContain("90 trading days");
    expect(prereg).toMatch(/over the last 90 sessions/);
    expect(all).toContain("at least $5");
    expect(all).toContain("$50 million");
    expect(prereg).toMatch(/price >= \$5 and 20-day average dollar volume >= \$50M/);
    expect(all).toContain("up to 30 stocks");
    expect(prereg).toMatch(/at most 30 names/);
    expect(all).toContain("100-day average");
    expect(all).toContain("more than 15% in one day");
    expect(all).toContain("SPY is below its 200-day average: then it buys nothing new and keeps what it holds");
    expect(prereg).toMatch(/new buys only while SPY's close is above its 200-day simple average/);
    expect(all).not.toMatch(/past year|no market filter/i);
    expect(lines[3].text).toContain("Orders go out on Wednesday near the close: 21:50 (15:50 ET)");
  });
});

describe("levels in dollars", () => {
  it("about: the pot times the cap, rounded to the thousand", () => {
    expect(about(93_210, 100)).toBe(93_000);
    expect(about(93_210, 60)).toBe(56_000);
    expect(about(93_210, 30)).toBe(28_000);
    expect(aboutText(93_210, 30)).toBe("about $28,000");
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
