import { describe, expect, it } from "vitest";
import { holding, runInProgress, startLabel, stocksWord } from "./startover";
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
});
