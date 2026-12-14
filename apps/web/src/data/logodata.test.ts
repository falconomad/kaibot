// The first screen's cut of the logo data (data/logodata.ts, vite.config.ts `logoData`; size budget, lane sizeroom2):
// a logo tile reads from the cut exactly what it read from the whole files.
import { describe, expect, it } from "vitest";
import symbols from "./symbols.json";
import tiles from "./logo_colors.json";
import META from "virtual:kb-logo-meta";
import TILES from "virtual:kb-logo-tiles";
import { type SymbolMeta, type TileColours, liveTiles, logoMeta } from "./logodata";
import { companyName } from "../lib/companies";

const ALL = symbols as Record<string, SymbolMeta>;
const ALL_TILES = tiles as Record<string, TileColours>;

describe("the logo data in the first load", () => {
  it("the build's modules are the cuts of the data files", () => {
    expect(META).toEqual(logoMeta(ALL));
    expect(TILES).toEqual(liveTiles(ALL_TILES));
  });
  it("every stock's logo and domain read the same from the cut as from symbols.json", () => {
    for (const [s, m] of Object.entries(ALL)) {
      expect(META[s]?.logo ?? null, s).toBe(m.logo || null);
      expect(META[s]?.domain ?? null, s).toBe(m.domain || null);
    }
    expect(Object.keys(META).length).toBeLessThan(Object.keys(ALL).length);   // the stocks with neither are left out
  });
  it("every tile reads the same colour, padding and unreadable mark from the cut", () => {
    for (const [s, t] of Object.entries(ALL_TILES)) {
      const c = TILES[s];
      expect(!!(c?.sampled && c.bg), s).toBe(!!(t.sampled && t.bg));
      if (t.sampled) expect(c, s).toEqual(t);
      expect(!!c?.unreadable, s).toBe(!!t.unreadable);
    }
    expect(liveTiles({ X: { bg: null, pad: 12, sampled: false, unreadable: true } })).toHaveProperty("X");
  });
  it("company names come from the whole file, else the ticker", () => {
    expect(companyName("AAPL")).toBe("Apple Inc.");
    expect(companyName("QQZZ")).toBe("QQZZ");
  });
});
