// #1943 (COLOURS.md v6, section 4): which hue and icon a group of stocks takes. Colour is a label, never a meaning: a theme
// takes its parent sector's hue, a saved list the hue of the sector most of its stocks are in (data/sector_lists.json).
// The classes are in components/hues.css.
import sectorFile from "../data/sector_lists.json";
import { SECTOR_PREFIX, isSectorKey, type SectorFile } from "./sectorlists";
import type { IconName } from "../components/HueIcon";

const SECTORS = (sectorFile as SectorFile).sectors;
export const SECTOR_ICON: Record<string, IconName> = { XLK: "chip", XLC: "antenna", XLY: "bag", XLP: "cart", XLV: "heart", XLF: "bank", XLI: "factory", XLE: "flame", XLU: "plug", XLRE: "building", XLB: "cube" };
const THEME: Record<string, [hue: string, icon: IconName]> = { hyperscalers: ["XLK", "cloud"], semiconductors: ["from", "chip"], big_tech: ["look", "spark"], software: ["XLK", "laptop"],
  media_telecom: ["XLC", "antenna"], consumer: ["XLY", "bag"], healthcare: ["XLV", "heart"], financials: ["XLF", "bank"], industrials: ["XLI", "factory"], energy: ["XLE", "flame"], defensives: ["XLP", "cart"] };

/** The sector most of these stocks are in (its fund's ticker), or null when none is in the file. */
export function mainSector(symbols: string[]): string | null {
  const have = new Set(symbols.map((s) => s.toUpperCase()));
  let best: string | null = null, most = 0;
  for (const [etf, s] of Object.entries(SECTORS)) {
    const n = s.symbols.filter((x) => have.has(x)).length;
    if (n > most) { most = n; best = etf; }
  }
  return best;
}
export const hueOf = (symbols: string[]): string => `hue-${mainSector(symbols) ?? "from"}`;

/** A theme's or a ready sector list's hue class and icon; a theme the dashboard does not know goes by its stocks. */
export function groupLook(key: string, symbols: string[]): { hue: string; icon: IconName } {
  const own = THEME[key];
  if (own) return { hue: `hue-${own[0]}`, icon: own[1] };
  const etf = isSectorKey(key) ? key.slice(SECTOR_PREFIX.length) : mainSector(symbols);
  return { hue: `hue-${etf && etf in SECTOR_ICON ? etf : "from"}`, icon: (etf && SECTOR_ICON[etf]) || "layers" };
}
