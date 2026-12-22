// The logo data a tile needs, cut from the web's two data files as its build does (vite.config.ts `logoData`).
// This app has no first load to keep small, so it also takes the domain of every other stock whose logo was read for its
// colour (logo_colors.json `from`): the tile then shows that very image at once, without asking /api/logo-domain.
import colours from "../../web/src/data/logo_colors.json";
import symbols from "../../web/src/data/symbols.json";
import { type LogoMeta, type SymbolMeta, type TileColours, logoMeta } from "../../web/src/data/logodata";

const CDN = "https://cdn.tickerlogos.com/";   // lib/logos.ts TICKERLOGOS, which reads this file
const meta: Record<string, LogoMeta> = logoMeta(symbols as Record<string, SymbolMeta>);
for (const [s, t] of Object.entries(colours as unknown as Record<string, TileColours>))
  if (t.from?.startsWith(CDN) && !meta[s]?.domain) meta[s] = { ...meta[s], domain: t.from.slice(CDN.length) };
export default meta;
