// #1328 (UI-10): the engine's template note in plain words on the web, until daily_note.py writes them itself.
import { describe, expect, it } from "vitest";
import { noteWords } from "../lib/notewords";

describe("the daily note's words", () => {
  it("the recorded note of 11 Dec: the rule's plain name, 'Pot', two decimals", () => {
    expect(noteWords("trend_momentum: no trades today. Holding 24 stocks. Book: equity $93,184.17 at the last close, cash $10,177.2."))
      .toBe("Trend momentum: no trades today. Holding 24 stocks. Pot $93,184.17 at the last close, cash $10,177.20.");
  });
  it("whole dollars get their cents; a figure that already has two decimals, or a share count, is left alone", () => {
    expect(noteWords("Book: equity $95,000 at the last close, cash $1,450.")).toBe("Pot $95,000.00 at the last close, cash $1,450.00.");
    expect(noteWords("trend_momentum: bought 4 AAPL, 2 MSFT. Holding 6 stocks.")).toBe("Trend momentum: bought 4 AAPL, 2 MSFT. Holding 6 stocks.");
    expect(noteWords("kaibo bought 7 stocks at the close for $12.50 each.")).toBe("kaibo bought 7 stocks at the close for $12.50 each.");
  });
  it("a code later in the text is mapped too, when it starts a sentence", () => {
    expect(noteWords("trend_momentum: no trades today. mom_12_1_band: sold 3 XOM.")).toMatch(/^Trend momentum: no trades today\. .+: sold 3 XOM\.$/);
    expect(noteWords("mom_12_1_band: sold 3 XOM.")).not.toContain("mom_12_1_band");
  });
});
