// F1 (#1911): the one source of the profiles' setting and safety-net words (profiles_v1.md section 2).
import { describe, expect, it } from "vitest";
import { ALWAYS_ON, GROUPS, ROWS, SHIELDS, netsOffNames, rowOf } from "./safetynets";
import { BOOK_LEVELS } from "./model";
import { bannedWords } from "./words";

describe("lib/safetynets", () => {
  it("five groups in the approved order, then Always on with nine rows", () => {
    expect(GROUPS.map((g) => g.title)).toEqual(["Which stocks", "How it buys", "When it sells", "Limits", "Safety nets"]);
    expect(GROUPS.map((g) => g.rows.length)).toEqual([1, 5, 3, 7, 5]);
    expect(ALWAYS_ON).toHaveLength(9);
    expect(ALWAYS_ON.at(-1)).toBe("Your Stop and sell button");
  });

  it("12 shields: the market filter and every net that is at work", () => {
    expect(SHIELDS).toHaveLength(12);
    expect(SHIELDS.map((s) => s.key)).not.toContain("net_failsafe_stops"); // places nothing for either rule (#1539)
    expect(SHIELDS.map((s) => s.key)).toEqual(expect.arrayContaining(["market_filter", "run_end_pct", "net_deadman", "daily_loss_pct", "trend_exit"]));
    for (const s of SHIELDS) expect(s.risk, s.key).toBeTruthy();
  });

  it("the level's numbers come from BOOK_LEVELS", () => {
    for (const l of ["conservative", "balanced", "aggressive"] as const) {
      expect(rowOf("max_exposure_pct")!.value(l)).toBe(`${BOOK_LEVELS[l].capPct}%`);
      expect(rowOf("max_name_pct")!.value(l)).toBe(`${BOOK_LEVELS[l].namePct}%`);
      expect(rowOf("run_end_pct")!.value(l)).toBe(`${BOOK_LEVELS[l].endPct}% below peak`);
      expect(rowOf("daily_loss_pct")!.value(l)).toBe({ conservative: "0.75%", balanced: "1.5%", aggressive: "3%" }[l]);
    }
  });

  it("the names of the nets that are off, in order; unknown keys counted", () => {
    expect(netsOffNames(["net_auto_halts", "net_failsafe_stops"])).toEqual(["Emergency stops", "Automatic halts"]);
    expect(netsOffNames(["market_filter", "zzz"])).toEqual(["Market filter", "another setting"]);
  });

  it("no word of the content guide's never list", () => {
    const all = ROWS.flatMap((r) => [r.name, r.sentence, r.value("balanced"), r.risk ?? ""]).concat(ALWAYS_ON).join(". ");
    expect(bannedWords(`<p>${all}</p>`)).toEqual([]);
  });
});
