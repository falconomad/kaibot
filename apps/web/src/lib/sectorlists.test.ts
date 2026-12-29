import { describe, expect, it } from "vitest";
import file from "../data/sector_lists.json";
import themes from "../data/themes.json";
import { LIST_MIN } from "./rules";
import { pickHint, readySectors, sectorMeta, withSectors, type SectorFile } from "./sectorlists";

describe("C7-7 (#1615): ready lists by sector", () => {
  const all = readySectors(file as SectorFile);
  it("has the 11 GICS sectors of the S&P 500, each stock once across sectors, names only", () => {
    expect(all).toHaveLength(11);
    const syms = all.flatMap((s) => s.symbols);
    expect(new Set(syms).size).toBe(syms.length);
    expect(syms.length).toBeGreaterThan(480);
    for (const s of syms) expect(s).toMatch(/^[A-Z]{1,5}([.][A-Z])?$/);
    expect(JSON.stringify(file)).not.toMatch(/price|weight|return|cap|%/i);
  });
  it("holds exactly the stocks the server takes in a list (kaibot.profile_stock), so no sector is refused (R2-APP-2)", () => {
    const server = new Set<string>();
    for (const [f, text] of Object.entries(import.meta.glob<string>("../../../../migrations/*.sql", { query: "?raw", import: "default", eager: true }))) {
      const sql = text.replace(/--.*$/gm, "");
      expect(sql, f).not.toMatch(/(delete from|update|truncate)\s+kaibot\.profile_stock/i); // then read it here as well
      for (const m of sql.matchAll(/insert into kaibot\.profile_stock[^;]*;/g)) for (const s of m[0].matchAll(/'([A-Z.]+)'/g)) server.add(s[1]);
    }
    expect(server.size).toBe(500);
    expect(all.flatMap((s) => s.symbols).sort()).toEqual([...server].sort());
  });
  it("a sector that fits a list (40) is offered; at least five are enough for a rule on their own", () => {
    const ok = all.filter((s) => s.fits && s.symbols.length >= LIST_MIN);
    expect(ok.length).toBeGreaterThanOrEqual(5);
    expect(all.filter((s) => !s.fits).every((s) => s.symbols.length > 40)).toBe(true);
    const merged = withSectors({ a: { label: "A", symbols: ["X"] } }, all);
    expect(Object.keys(merged).filter((k) => k.startsWith("sector:"))).toHaveLength(all.filter((s) => s.fits).length);
  });
  it("says each count, and why a big sector cannot be a list", () => {
    const big = all.find((s) => !s.fits)!;
    expect(sectorMeta(big, 20)).toBe(`${big.symbols.length} stocks: more than a list holds (40)`);
    expect(sectorMeta({ key: "sector:X", label: "X", symbols: Array(30).fill("A"), fits: true }, 20)).toBe("30 stocks · enough for a rule");
    expect(sectorMeta({ key: "sector:X", label: "X", symbols: Array(19).fill("A"), fits: true }, 20)).toBe("19 stocks · a rule needs 20");
  });
  it("the hint gives the real number of themes needed", () => {
    expect(pickHint(themes as never, 20)).toBe("Pick a sector, or one or more themes. A rule needs at least 20 stocks: a sector marked “enough for a rule” has them on its own; a theme holds at most 9, so it takes 3 or more themes together.");
  });
});
