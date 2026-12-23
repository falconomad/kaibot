// A company tile's facts, with no DOM: where its logo can come from, the colour under it, and the tint and size of its
// initials when there is none. The web's components/StockBadge.tsx and the phone app's CompanyTile draw from this.
import meta from "virtual:kb-logo-meta";
import tiles from "virtual:kb-logo-tiles";
import { TICKER, tickerLogo } from "./logos";

/** Logo and domain per stock (the build's cut of symbols.json, data/logodata.ts): the names are not in the first load,
 *  they are in lib/companies.ts. */
export const META = meta;
/** Not sampled yet: a soft white tile, as most logos are drawn on. */
export const PENDING = { bg: "var(--grey-50)", pad: 12 };
/** The sampled or unreadable entries of logo_colors.json (the build's cut, data/logodata.ts); a stock not in it is not
 *  sampled. */
export const TILES = tiles;
export const TINTS = ["#1E3A5F", "#3A2E1A", "#1F3A2C", "#3B1E2A", "#2A2540", "#1C3540", "#3A2A22", "#26323F", "#2F2440", "#3A2228"];
/** The same ten hues for the light theme (#720), light enough for --ink initials (about 15:1): OKLCH lightness 0.91 at
 *  each dark tint's hue (docs/design/screens/light-theme-2026-11-26). Index for index with TINTS. */
export const LIGHT_TINTS = ["#CFE3FF", "#ECE0CC", "#CFE9DA", "#F8D7E3", "#E1DDFA", "#CEE6F1", "#EFDDD5", "#D6E3F0", "#E6DBF9", "#F4D9DF"];

/** Financial Modeling Prep's public logo images, no key (stakeholder, 18 Nov 2026): the third source. */
export const fmpLogo = (s: string) => `https://financialmodelingprep.com/image-stock/${encodeURIComponent(s.toUpperCase())}.png`;
/** The sources, in order (stakeholder, 18 Nov 2026): AllInvestView's tickerlogos for the company's domain, our list's
 *  Finnhub logo (unless it was found unreadable), FMP's; the initials when none loads. */
export function logoSources(symbol: string, domain: string | null): string[] {
  const own = META[symbol]?.logo;
  const unreadable = TILES[symbol]?.unreadable;
  const ticker = TICKER.test(symbol);
  return [ticker && domain ? tickerLogo(domain) : null, own && !unreadable ? own : null, ticker ? fmpLogo(symbol) : null]
    .filter((x): x is string => !!x);
}

/** A stock's tint, by its ticker: [dark theme, light theme]. */
export function tintOf(s: string): [string, string] {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return [TINTS[h % TINTS.length], LIGHT_TINTS[h % TINTS.length]];
}

/** Every tile is drawn 8% larger than the size it is given (stakeholder, 17 Nov 2026: "increase logo sizes in all
 *  screens up by 5-10%"), so call sites keep their sizes and the scale lives here. */
export const TILE_SCALE = 1.08;
export const scaled = (n: number) => Math.round(n * TILE_SCALE);

/** A tile's initials: how many letters, their size, and the tile's width. They fit inside the tile's curve (about 84% of
 *  its width, a bold capital about 0.72 of the size wide), at the 12 px minimum: four letters where they fit, else three;
 *  `whole`: the whole ticker, and a five-letter one makes the tile wider. */
export function initials(symbol: string, size: number, whole = false): { text: string; font: number; width: number } {
  const letters = symbol.replace(/\W/g, "");
  const fit = (n: number) => Math.min(Math.round(size * 0.3), Math.floor((size * 0.84) / (n * 0.72)));
  const n = whole ? letters.length : Math.min(letters.length, fit(4) >= 12 ? 4 : 3);
  return { text: letters.slice(0, n), font: Math.max(12, fit(n)), width: whole && letters.length > 4 ? Math.max(size, Math.ceil(letters.length * 9.2) + 6) : size };
}
