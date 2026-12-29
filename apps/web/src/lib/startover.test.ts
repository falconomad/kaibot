import { describe, expect, it } from "vitest";
import { holding, noHoldings } from "./startover";
import { runInProgress, startLabel, stocksWord, tradedSince } from "./startrun";
import { parseBook } from "./book";
import { paperRun, replayRun } from "../pages/testkit";
import { RAW_BOOK, RAW_EMPTY_BOOK } from "../pages/testkit-book";

describe("#1319 start over: the run a new run would end", () => {
  it("a paper run that is scheduled, running, paused or halted is in progress; ended, stopped and replays are not", () => {
    for (const status of ["scheduled", "running", "paused", "halted", "something new"]) expect(runInProgress([paperRun({ status })])?.status).toBe(status);
    for (const status of ["ended", "stopped"]) expect(runInProgress([paperRun({ status })])).toBeNull();
    expect(runInProgress([replayRun({ status: "running" })])).toBeNull();
    expect(runInProgress(undefined)).toBeNull();
    expect(runInProgress([])).toBeNull();
  });
  it("what it holds: the count of stocks, their value and the pot", () => {
    expect(holding(parseBook(RAW_BOOK, 1))).toEqual({ stocks: 4, invested: 3051.7, pot: 4500.4 });
  });
  it("#1971: no booked close, no answer, or money in stocks beside an empty list is not known, never no stocks", () => {
    expect(holding(parseBook(RAW_EMPTY_BOOK, 1))).toBeNull();
    expect(holding(parseBook(null, 1))).toBeNull();
    expect(holding(parseBook({ ...RAW_BOOK, positions: [] }, 1))).toBeNull();
    // a booked close with everything in cash really holds nothing
    expect(holding(parseBook({ ...RAW_BOOK, positions: [], mtm: { equity: 5000, cash: 5000, invested: 0 } }, 1))).toEqual({ stocks: 0, invested: 0, pot: 5000 });
  });
  it("the last button names what happens; with no run in progress it stays as it was", () => {
    expect(startLabel(null, false)).toBe("Start paper run");
    expect(startLabel({ stocks: 24, invested: 83007, pot: 93184 }, true)).toBe("Sell 24 stocks and start the new run");
    expect(startLabel({ stocks: 1, invested: 10, pot: 20 }, true)).toBe("Sell 1 stock and start the new run");
    expect(startLabel({ stocks: 0, invested: 0, pot: 20 }, true)).toBe("End this run and start the new one");
    expect(stocksWord(2)).toBe("2 stocks");
  });
  it("#1971: the last booked close is not now: from the next session's send window until its close is booked", () => {
    const at = (iso: string, session = "2026-12-15") => tradedSince(session, new Date(iso));
    expect(at("2026-12-15T22:00:00Z")).toBe(false); // the same evening, booked
    expect(at("2026-12-16T15:00:00Z")).toBe(false); // Wed 10:00 ET: nothing is bought before 15:50
    expect(at("2026-12-16T20:49:00Z")).toBe(false);
    expect(at("2026-12-16T20:50:00Z")).toBe(true); // Wed 15:50 ET: today's orders go out
    expect(at("2026-12-17T14:00:00Z")).toBe(true); // Thu morning and Wed's close still not booked
    expect(at("2026-12-20T18:00:00Z", "2026-12-18")).toBe(false); // a weekend after Friday's close
    expect(at("2026-12-24T17:50:00Z", "2026-12-23")).toBe(true); // Christmas Eve closes at 13:00 ET: orders at 12:50
    expect(at("2026-12-25T20:55:00Z", "2026-12-24")).toBe(false); // a holiday
    expect(at("2027-03-01T15:00:00Z")).toBe(true); // an engine off for weeks
    expect(tradedSince(null, new Date())).toBe(false);
    expect(startLabel({ stocks: 24, invested: 1, pot: 1 }, true, true)).toBe("Sell everything and start the new run");
  });
  it("#1971: an empty list is 'no stocks' only for a booked close; loading, failed and before the first close are not", () => {
    const cash = parseBook({ ...RAW_BOOK, positions: [], mtm: { equity: 5000, cash: 5000, invested: 0 } }, 1);
    expect(noHoldings(cash, false)).toEqual({ title: "No stocks at the last close", line: "Stocks bought since then show here once the next close is booked." });
    expect(noHoldings(cash, false, false).line).toBe(""); // a run that is over buys nothing
    expect(noHoldings(undefined, false)).toEqual({ title: "Holdings", line: "Loading the holdings…" });
    expect(noHoldings(undefined, true).line).toBe("kaibo can't read the holdings right now.");
    expect(noHoldings(parseBook(RAW_EMPTY_BOOK, 1), false).line).toBe("The stocks kaibo buys show here once this run's first close is booked.");
    expect(noHoldings(parseBook({ ...RAW_BOOK, positions: [] }, 1), false).line).toBe("kaibo can't read the holdings right now."); // money in stocks, no list
  });
});
