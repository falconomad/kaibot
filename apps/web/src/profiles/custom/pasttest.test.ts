import { describe, expect, it, vi } from "vitest";
import type { ProfileTrial } from "./contract";
import { testWords } from "./usePastTest";

vi.mock("./profilesRpc", () => ({ profilesRpc: {} }));

const trial = (result: Partial<NonNullable<ProfileTrial["result"]>>, looks?: number): ProfileTrial => ({ version: 1, state: "did_not_pass", queued_at: "", finished_at: "", trial_id: "", looks,
  result: { label: "", tested_on: "", not_simulated: [], cagr_pct: 6.2, spy_same_amount_cagr_pct: 8, ...result } });

describe("the words of a test on past prices", () => {
  it("an older result reads as before", () => {
    expect(testWords(trial({}))).toEqual({ head: "Did not beat the S&P 500 on past prices", lines: ["+6.2% a year after costs; the same amount in the S&P 500 with dividends: +8.0%.",
      "One look at the past. It can be luck.", "You can still run it on paper."] });
  });

  it("says how it was tested, the fall, the range of the nearby numbers and how many looks", () => {
    const r = testWords(trial({ options: { years: "2", costs: "high", pot: 20000 }, max_drawdown_pct: 21.4, spy_same_amount_max_drawdown_pct: 18, trades: 1204,
      nearby: { tried: [{ setting: "max_names", value: 24 }], ran: 4, beat_spy: 1, cagr_pct: { lowest: -1.2, highest: 8.4 }, max_drawdown_pct: null } }, 5));
    expect(r.lines.slice(1, 5)).toEqual(["Tested with $20,000 and high trading costs.", "Largest fall −21.4%; the same amount in the S&P 500: −18.0%. Bought a stock 1,204 times.",
      "With slightly different numbers (4 tried): from −1.2% to +8.4% a year; 1 of 4 beat the S&P 500.", "5 setups of this rule have been tried so far. The more you try, the more often one looks good by luck."]);
    expect(r.lines.join(" ")).not.toMatch(/best|passed/i);
  });
});
