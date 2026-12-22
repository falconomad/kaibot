// The logo data the first screen needs, cut from the two data files at build time (vite.config.ts `logoData`), so the
// first load does not carry what only later pages read (size budget, lane sizeroom2, 14 Dec 2026):
// - symbols.json (scripts/sp500_names.py) names 500+ stocks with name, logo, industry and domain. A logo tile needs only
//   the logo and the domain, and only for the stocks that have one: `virtual:kb-logo-meta`. The company names
//   (lib/companies.ts) and the sectors (components/Book.tsx) read the whole file, in the lazy pages' chunks.
// - logo_colors.json (scripts/logo_colors.py) has an entry per stock; only a sampled or unreadable entry changes a tile,
//   and the first load takes those of the stocks above only: `virtual:kb-logo-tiles`.
// Both data files stay as they are, the one source; this file only picks from them. Node and browser safe (no imports).

/** One stock in symbols.json. */
export type SymbolMeta = { name: string; logo: string | null; industry: string | null; domain?: string | null };
/** What a logo tile reads of it: absent fields mean none. */
export type LogoMeta = { logo?: string; domain?: string };
/** Per logo, sampled at build time by scripts/logo_colors.py from one image, whose URL is `from`: the tile's colour,
 *  its padding in percent (0 = full-bleed, below 0 = drawn larger than the tile; lib/logotile.ts). `sampled: false`: not sampled. A colour is only ever used for
 *  the image it was sampled from. */
export type TileColours = { bg: string | null; pad: number; sampled: boolean; unreadable?: boolean; from?: string };

/** The logo and domain of every stock that has either; a stock with neither is left out (it reads as "none" either way). */
export function logoMeta(all: Record<string, SymbolMeta>): Record<string, LogoMeta> {
  const out: Record<string, LogoMeta> = {};
  for (const [s, m] of Object.entries(all)) {
    const e: LogoMeta = {};
    if (m.logo) e.logo = m.logo;
    if (m.domain) e.domain = m.domain;
    if (e.logo || e.domain) out[s] = e;
  }
  return out;
}

/** The entries a tile acts on: sampled (its colour) or unreadable (its image is skipped). The others are the same as
 *  no entry: the soft white tile until the browser has a colour. The phone app carries all of these. */
export function liveTiles(all: Record<string, TileColours>): Record<string, TileColours> {
  return Object.fromEntries(Object.entries(all).filter(([, t]) => t.sampled || t.unreadable));
}

/** The web's cut of those: only the stocks whose domain or logo is in the first load already (symbols.json), because all
 *  500 would not fit its size budget. For any other stock the browser reads the colour from the image itself. */
export function firstTiles(all: Record<string, TileColours>, symbols: Record<string, SymbolMeta>): Record<string, TileColours> {
  const meta = logoMeta(symbols);
  return Object.fromEntries(Object.entries(liveTiles(all)).filter(([s]) => s in meta));
}
