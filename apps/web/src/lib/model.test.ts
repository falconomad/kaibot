// W4-05 (#1188): the book's level limits the dashboard shows are config/profiles.yaml's (the engine enforces those).
import { describe, expect, it } from "vitest";
import { BOOK_LEVELS, LEVELS } from "./model";
import yaml from "../../../../config/profiles.yaml?raw";

const block = yaml.slice(yaml.indexOf("\nmulti_day:"), yaml.indexOf("\nintraday:"));
const num = (re: RegExp, s = block) => Number(re.exec(s)?.[1]);
const perLevel = (key: string) => {
  const m = new RegExp(`${key}: \\{conservative: (\\d+), balanced: (\\d+), aggressive: (\\d+)\\}`).exec(block);
  return m ? { conservative: +m[1], balanced: +m[2], aggressive: +m[3] } : null;
};
const level = (name: string) => new RegExp(`\\n    ${name}:[^\\n]*\\n((?:      [^\\n]*\\n)*)`).exec(block)?.[1] ?? "";

describe("BOOK_LEVELS mirrors config/profiles.yaml multi_day", () => {
  it("exposure cap and end per level, names, sector, cash, largest stock", () => {
    const cap = perLevel("max_exposure_pct"), retire = perLevel("retire_drawdown_pct");
    expect(cap && retire).toBeTruthy();
    const base = { names: num(/max_names: (\d+)/), sectorPct: num(/max_sector_pct: (\d+)/), cashPct: num(/min_cash_pct: (\d+)/) };
    for (const k of Object.keys(LEVELS) as (keyof typeof LEVELS)[]) {
      const lv = level(k);
      const name = num(/max_name_pct: (\d+)/, lv), end = num(/run_drawdown_end_pct: (\d+)/, lv);
      expect(BOOK_LEVELS[k], k).toEqual({ ...base, capPct: Math.min(cap![k], num(/max_gross_pct: (\d+)/)), namePct: name,
        endPct: Math.min(end, retire![k]) });
    }
  });
  it("the daily stop shown is the level's daily_stop_pct", () => {
    const stops = [...yaml.matchAll(/daily_stop_pct: ([\d.]+)/g)].map((m) => Number(m[1]));
    expect(stops).toEqual([LEVELS.conservative.stop, LEVELS.balanced.stop, LEVELS.aggressive.stop]);
  });
});
